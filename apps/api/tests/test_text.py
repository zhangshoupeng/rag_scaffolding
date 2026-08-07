from rag_scaffolding.services.retrieval import RetrievedChunk, _rrf
from rag_scaffolding.services.text import (
    TextChunk,
    chunk_text,
    register_chunking_strategy,
    resolve_chunking_strategy,
    search_tokens,
)


def result(chunk_id: str, score: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_id="doc",
        document_name="Guide",
        content="content",
        parent_content=None,
        page_number=None,
        section=None,
        score=score,
    )


def test_chinese_tokenization_and_overlapping_chunks() -> None:
    tokenized = search_tokens("企业知识检索 RAG-v2")
    assert "企业" in tokenized
    assert "rag" in tokenized
    chunks = chunk_text("# 标题\n\n" + "企业知识平台。" * 100, chunk_size=40, overlap=10)
    assert len(chunks) > 2
    assert chunks[0].section == "标题"
    assert chunks[1].parent_content
    assert "企业企业" not in chunks[0].content
    assert "企业知识平台。企业知识平台。" in chunks[0].content


def test_rrf_rewards_items_returned_by_both_retrievers() -> None:
    combined = _rrf([result("dense-only", 0.9), result("both", 0.7)], [result("both", 0.8)])
    assert combined[0].chunk_id == "both"
    assert combined[0].dense_score == 0.7
    assert combined[0].lexical_score == 0.8


def test_custom_chunking_strategy_can_be_registered() -> None:
    class WholeDocumentStrategy:
        def chunk(self, text: str, *, chunk_size: int, overlap: int) -> list[TextChunk]:
            del chunk_size, overlap
            return [TextChunk(0, text, text, 1, "custom", None)]

    register_chunking_strategy("whole_document_test", WholeDocumentStrategy())
    chunks = resolve_chunking_strategy("whole_document_test").chunk(
        "custom content", chunk_size=512, overlap=80
    )
    assert chunks[0].content == "custom content"
    assert chunks[0].section == "custom"
