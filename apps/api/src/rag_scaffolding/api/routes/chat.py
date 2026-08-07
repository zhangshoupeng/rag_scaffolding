import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from starlette.responses import Response

from rag_scaffolding.api.dependencies import ChatDep, PrincipalDep, SessionDep, SettingsDep
from rag_scaffolding.models.entities import (
    Chunk,
    Citation,
    Conversation,
    Document,
    Message,
    RagApp,
)
from rag_scaffolding.schemas.api import ChatRequest, OpenAIChatRequest
from rag_scaffolding.services.access import can_access_app
from rag_scaffolding.services.chat import (
    answer_question,
    persist_prepared_answer,
    prepare_answer_question,
    prepared_citations,
    stream_prepared_answer,
)
from rag_scaffolding.services.quotas import enforce_chat_rate_limit

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)


async def _app_by_id(session: SessionDep, principal: PrincipalDep, app_id: str) -> RagApp:
    app = await session.scalar(
        select(RagApp).where(RagApp.id == app_id, RagApp.tenant_id == principal.tenant_id)
    )
    if not app or not await can_access_app(session, principal, app):
        raise HTTPException(status_code=404, detail="RAG app not found")
    return app


@router.post("/chat")
async def native_chat(
    payload: ChatRequest,
    session: SessionDep,
    settings: SettingsDep,
    principal: ChatDep,
) -> StreamingResponse:
    app = await _app_by_id(session, principal, payload.app_id)
    await enforce_chat_rate_limit(settings, tenant_id=principal.tenant_id)
    try:
        prepared = await prepare_answer_question(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            app=app,
            question=payload.message,
            conversation_id=payload.conversation_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def events() -> AsyncIterator[str]:
        citations = prepared_citations(prepared)
        yield _sse("retrieval", {"citations": [item.model_dump() for item in citations]})
        answer_parts: list[str] = []
        try:
            async for content in stream_prepared_answer(prepared):
                answer_parts.append(content)
                yield _sse("token", {"content": content})
            answer = "".join(answer_parts)
            if not answer:
                raise RuntimeError("Chat provider returned an empty response")
            result = await persist_prepared_answer(session, prepared=prepared, answer=answer)
            yield _sse(
                "done",
                {"conversation_id": result.conversation_id, "message_id": result.message_id},
            )
        except asyncio.CancelledError:
            await session.rollback()
            raise
        except Exception:
            await session.rollback()
            logger.exception(
                "chat_stream_failed",
                extra={"tenant_id": principal.tenant_id, "app_id": app.id},
            )
            yield _sse("error", {"message": "回答生成失败，请稍后重试"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def openai_chat_completion(
    payload: OpenAIChatRequest,
    session: SessionDep,
    settings: SettingsDep,
    principal: ChatDep,
) -> Response:
    app = await session.scalar(
        select(RagApp).where(
            RagApp.slug == payload.model,
            RagApp.tenant_id == principal.tenant_id,
            RagApp.published.is_(True),
        )
    )
    if not app or not await can_access_app(session, principal, app):
        raise HTTPException(status_code=404, detail="Published RAG app not found")
    question = next(
        (message.content for message in reversed(payload.messages) if message.role.value == "user"),
        None,
    )
    if not question:
        raise HTTPException(status_code=400, detail="A user message is required")
    await enforce_chat_rate_limit(settings, tenant_id=principal.tenant_id)
    last_user_index = max(
        index for index, message in enumerate(payload.messages) if message.role.value == "user"
    )
    supplied_history = [
        {"role": message.role.value, "content": message.content}
        for message in payload.messages[max(0, last_user_index - 50) : last_user_index]
        if message.role.value in {"user", "assistant"}
    ]
    created = int(time.time())
    if not payload.stream:
        result = await answer_question(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            app=app,
            question=question,
            supplied_history=supplied_history,
        )
        completion_id = f"chatcmpl-{result.message_id}"
        return JSONResponse(
            {
                "id": completion_id,
                "object": "chat.completion",
                "created": created,
                "model": payload.model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": result.answer},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "rag_message_id": result.message_id,
            }
        )

    prepared = await prepare_answer_question(
        session,
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        app=app,
        question=question,
        supplied_history=supplied_history,
    )
    completion_id = f"chatcmpl-{uuid.uuid4().hex}"

    async def chunks() -> AsyncIterator[str]:
        answer_parts: list[str] = []
        try:
            async for content in stream_prepared_answer(prepared):
                answer_parts.append(content)
                body = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": payload.model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": content},
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(body, ensure_ascii=False)}\n\n"
            answer = "".join(answer_parts)
            if not answer:
                raise RuntimeError("Chat provider returned an empty response")
            await persist_prepared_answer(session, prepared=prepared, answer=answer)
            final = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": payload.model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(final)}\n\ndata: [DONE]\n\n"
        except asyncio.CancelledError:
            await session.rollback()
            raise
        except Exception:
            await session.rollback()
            logger.exception(
                "openai_chat_stream_failed",
                extra={"tenant_id": principal.tenant_id, "app_id": app.id},
            )
            error = {"error": {"message": "Chat generation failed", "type": "server_error"}}
            yield f"data: {json.dumps(error)}\n\ndata: [DONE]\n\n"

    return StreamingResponse(
        chunks(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/messages/{message_id}/citations")
async def message_citations(
    message_id: str, session: SessionDep, principal: PrincipalDep
) -> list[dict[str, object]]:
    rows = (
        await session.execute(
            select(Citation, Chunk, Document)
            .join(Chunk, Chunk.id == Citation.chunk_id)
            .join(Document, Document.active_version_id == Chunk.document_version_id)
            .join(Message, Message.id == Citation.message_id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Citation.message_id == message_id, Citation.tenant_id == principal.tenant_id)
            .where(Conversation.user_id == principal.user_id)
            .order_by(Citation.ordinal)
        )
    ).all()
    return [
        {
            "ordinal": citation.ordinal,
            "chunk_id": chunk.id,
            "document_id": document.id,
            "document_name": document.name,
            "quote": citation.quote,
            "score": citation.score,
            "page_number": chunk.page_number,
            "section": chunk.section,
        }
        for citation, chunk, document in rows
    ]
