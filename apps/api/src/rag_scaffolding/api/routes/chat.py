import json
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from starlette.responses import Response

from rag_scaffolding.api.dependencies import ChatDep, PrincipalDep, SessionDep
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
from rag_scaffolding.services.chat import answer_question

router = APIRouter(tags=["chat"])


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
    principal: ChatDep,
) -> StreamingResponse:
    app = await _app_by_id(session, principal, payload.app_id)
    try:
        result = await answer_question(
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
        yield _sse("retrieval", {"citations": [item.model_dump() for item in result.citations]})
        for word in result.answer.split(" "):
            yield _sse("token", {"content": word + " "})
        yield _sse(
            "done",
            {"conversation_id": result.conversation_id, "message_id": result.message_id},
        )

    return StreamingResponse(events(), media_type="text/event-stream")


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def openai_chat_completion(
    payload: OpenAIChatRequest,
    session: SessionDep,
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
    result = await answer_question(
        session,
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        app=app,
        question=question,
    )
    completion_id = f"chatcmpl-{result.message_id}"
    created = int(time.time())
    if not payload.stream:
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

    async def chunks() -> AsyncIterator[str]:
        for word in result.answer.split(" "):
            body = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": payload.model,
                "choices": [{"index": 0, "delta": {"content": word + " "}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(body, ensure_ascii=False)}\n\n"
        final = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": payload.model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        yield f"data: {json.dumps(final)}\n\ndata: [DONE]\n\n"

    return StreamingResponse(chunks(), media_type="text/event-stream")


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
