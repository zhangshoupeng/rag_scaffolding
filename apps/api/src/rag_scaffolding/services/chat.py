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


async def answer_question(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    app: RagApp,
    question: str,
    conversation_id: str | None = None,
) -> ChatResult:
    conversation = None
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
    answer = await _generate_answer(session, tenant_id, app, question, results)
    assistant = Message(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        role=MessageRole.assistant,
        content=answer,
        usage={"retrieved_chunks": len(results)},
    )
    session.add(assistant)
    await session.flush()
    citations: list[CitationResponse] = []
    for ordinal, item in enumerate(results, start=1):
        quote = item.content[:1200]
        session.add(
            Citation(
                tenant_id=tenant_id,
                message_id=assistant.id,
                chunk_id=item.chunk_id,
                ordinal=ordinal,
                quote=quote,
                score=item.score,
            )
        )
        citations.append(
            CitationResponse(
                ordinal=ordinal,
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                document_name=item.document_name,
                quote=quote,
                score=item.score,
                page_number=item.page_number,
                section=item.section,
            )
        )
    await session.commit()
    return ChatResult(
        conversation_id=conversation.id,
        message_id=assistant.id,
        answer=answer,
        citations=citations,
    )


async def _generate_answer(
    session: AsyncSession,
    tenant_id: str,
    app: RagApp,
    question: str,
    results: list[RetrievedChunk],
) -> str:
    if not results:
        return "没有在已授权的知识库中找到足够证据来回答这个问题。"
    context = "\n\n".join(
        f"[{index}] Source: {item.document_name}\n{item.parent_content or item.content}"
        for index, item in enumerate(results, start=1)
    )
    if app.chat_provider_id and app.chat_model:
        provider_config = await session.scalar(
            select(ProviderConfig).where(
                ProviderConfig.id == app.chat_provider_id,
                ProviderConfig.tenant_id == tenant_id,
            )
        )
        if provider_config:
            return await chat_provider(provider_config).complete(
                model=app.chat_model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"{app.system_prompt}\nUse only the supplied context. "
                            "Cite factual claims with [n]. If evidence is insufficient, say so."
                        ),
                    },
                    {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
                ],
            )
    excerpts = "\n\n".join(
        f"[{index}] {item.content[:500]}" for index, item in enumerate(results[:3], start=1)
    )
    return f"当前未配置生成模型。以下是与问题最相关的知识库内容：\n\n{excerpts}"
