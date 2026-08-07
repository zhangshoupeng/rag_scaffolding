from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_scaffolding.models.entities import (
    Citation,
    Conversation,
    Message,
    MessageRole,
    ProviderConfig,
    RagApp,
)
from rag_scaffolding.schemas.api import ChatResult, CitationResponse
from rag_scaffolding.services.providers import chat_provider
from rag_scaffolding.services.retrieval import RetrievedChunk, retrieve


@dataclass(frozen=True)
class PreparedAnswer:
    tenant_id: str
    conversation_id: str
    model: str
    messages: list[dict[str, str]]
    results: list[RetrievedChunk]
    provider_config: ProviderConfig | None
    fallback_answer: str


async def prepare_answer_question(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    app: RagApp,
    question: str,
    conversation_id: str | None = None,
    supplied_history: list[dict[str, str]] | None = None,
) -> PreparedAnswer:
    conversation = None
    history: list[dict[str, str]] = supplied_history or []
    if conversation_id:
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.rag_app_id == app.id,
            )
        )
        if not conversation:
            raise ValueError("Conversation not found")
        if supplied_history is None:
            history = await _conversation_history(session, conversation.id, app)
    if not conversation:
        conversation = Conversation(
            tenant_id=tenant_id,
            user_id=user_id,
            rag_app_id=app.id,
            title=question[:120],
        )
        session.add(conversation)
        await session.flush()
    session.add(
        Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            role=MessageRole.user,
            content=question,
        )
    )
    await session.flush()

    results = await retrieve(session, tenant_id=tenant_id, app=app, query=question)
    messages = _generation_messages(app, question, results, history)
    provider_config = None
    if results and app.chat_provider_id and app.chat_model:
        provider_config = await session.scalar(
            select(ProviderConfig).where(
                ProviderConfig.id == app.chat_provider_id,
                ProviderConfig.tenant_id == tenant_id,
            )
        )
    await session.commit()
    return PreparedAnswer(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        model=app.chat_model,
        messages=messages,
        results=results,
        provider_config=provider_config,
        fallback_answer=_fallback_answer(results),
    )


async def stream_prepared_answer(prepared: PreparedAnswer) -> AsyncIterator[str]:
    if prepared.provider_config and prepared.model:
        async for content in chat_provider(prepared.provider_config).stream(
            model=prepared.model,
            messages=prepared.messages,
        ):
            yield content
        return
    yield prepared.fallback_answer


async def persist_prepared_answer(
    session: AsyncSession,
    *,
    prepared: PreparedAnswer,
    answer: str,
) -> ChatResult:
    assistant = Message(
        tenant_id=prepared.tenant_id,
        conversation_id=prepared.conversation_id,
        role=MessageRole.assistant,
        content=answer,
        usage={"retrieved_chunks": len(prepared.results)},
    )
    session.add(assistant)
    await session.flush()
    citations = prepared_citations(prepared)
    for citation, item in zip(citations, prepared.results, strict=True):
        session.add(
            Citation(
                tenant_id=prepared.tenant_id,
                message_id=assistant.id,
                chunk_id=item.chunk_id,
                ordinal=citation.ordinal,
                quote=citation.quote,
                score=item.score,
            )
        )
    await session.commit()
    return ChatResult(
        conversation_id=prepared.conversation_id,
        message_id=assistant.id,
        answer=answer,
        citations=citations,
    )


def prepared_citations(prepared: PreparedAnswer) -> list[CitationResponse]:
    return [
        CitationResponse(
            ordinal=ordinal,
            chunk_id=item.chunk_id,
            document_id=item.document_id,
            document_name=item.document_name,
            quote=item.content[:1200],
            score=item.score,
            page_number=item.page_number,
            section=item.section,
        )
        for ordinal, item in enumerate(prepared.results, start=1)
    ]


async def answer_question(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    app: RagApp,
    question: str,
    conversation_id: str | None = None,
    supplied_history: list[dict[str, str]] | None = None,
) -> ChatResult:
    prepared = await prepare_answer_question(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        app=app,
        question=question,
        conversation_id=conversation_id,
        supplied_history=supplied_history,
    )
    if prepared.provider_config and prepared.model:
        answer = await chat_provider(prepared.provider_config).complete(
            model=prepared.model,
            messages=prepared.messages,
        )
    else:
        answer = prepared.fallback_answer
    return await persist_prepared_answer(session, prepared=prepared, answer=answer)


async def _conversation_history(
    session: AsyncSession,
    conversation_id: str,
    app: RagApp,
) -> list[dict[str, str]]:
    limit = _bounded_config_int(app.retrieval_config, "history_messages", 12, 0, 50)
    if not limit:
        return []
    history = list(
        (
            await session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.role.in_([MessageRole.user, MessageRole.assistant]),
                )
                .order_by(Message.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    history.reverse()
    return [{"role": item.role.value, "content": item.content[:4000]} for item in history]


def _generation_messages(
    app: RagApp,
    question: str,
    results: list[RetrievedChunk],
    history: list[dict[str, str]],
) -> list[dict[str, str]]:
    context = "\n\n".join(
        f"[{index}] Source: {item.document_name}\n{item.parent_content or item.content}"
        for index, item in enumerate(results, start=1)
    )
    messages = [
        {
            "role": "system",
            "content": (
                f"{app.system_prompt}\nUse only the supplied context. "
                "Cite factual claims with [n]. If evidence is insufficient, say so."
            ),
        }
    ]
    messages.extend(
        {
            "role": item["role"],
            "content": item["content"][:4000],
        }
        for item in history
        if item.get("role") in {"user", "assistant"} and item.get("content")
    )
    messages.append(
        {
            "role": "user",
            "content": f"Context:\n{context}\n\nQuestion: {question}",
        }
    )
    return messages


def _fallback_answer(results: list[RetrievedChunk]) -> str:
    if not results:
        return "没有在已授权的知识库中找到足够证据来回答这个问题。"
    excerpts = "\n\n".join(
        f"[{index}] {item.content[:500]}" for index, item in enumerate(results[:3], start=1)
    )
    return f"当前未配置生成模型。以下是与问题最相关的知识库内容：\n\n{excerpts}"


def _bounded_config_int(
    config: dict[str, object],
    key: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    value = config.get(key, default)
    try:
        parsed = int(value) if isinstance(value, (str, int, float)) else default
    except (TypeError, ValueError):
        parsed = default
    return min(maximum, max(minimum, parsed))
