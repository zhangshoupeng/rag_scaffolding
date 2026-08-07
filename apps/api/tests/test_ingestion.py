import sys
from types import SimpleNamespace

import pytest

from rag_scaffolding import worker
from rag_scaffolding.services import ingestion
from rag_scaffolding.services.parsers import ParsedDocument, register_document_parser


async def test_clamav_receives_a_binary_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"document bytes"

    class Scanner:
        def __init__(self, host: str, port: int) -> None:
            assert (host, port) == ("clamav", 3310)

        def instream(self, stream: object) -> dict[str, tuple[str, None]]:
            assert stream.read() == payload  # type: ignore[attr-defined]
            return {"stream": ("OK", None)}

    monkeypatch.setitem(sys.modules, "clamd", SimpleNamespace(ClamdNetworkSocket=Scanner))
    monkeypatch.setattr(
        ingestion,
        "get_settings",
        lambda: SimpleNamespace(clamav_host="clamav", clamav_port=3310),
    )

    await ingestion._scan(payload)


async def test_custom_document_parser_can_be_registered() -> None:
    class CustomParser:
        name = "custom-test"

        def supports(self, *, filename: str, content_type: str) -> bool:
            del content_type
            return filename.endswith(".acme")

        async def parse(self, *, data: bytes, filename: str, content_type: str) -> ParsedDocument:
            del filename, content_type
            return ParsedDocument(data.decode().upper(), {"parser": self.name})

    register_document_parser(CustomParser())
    text, metadata = await ingestion.parse_document(b"custom", "document.acme", "application/acme")
    assert text == "CUSTOM"
    assert metadata == {"parser": "custom-test"}


async def test_worker_disposes_connections_before_task_loop_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    async def process(job_id: str) -> None:
        events.append(f"process:{job_id}")

    class Engine:
        async def dispose(self) -> None:
            events.append("dispose")

    monkeypatch.setattr(worker, "process_ingestion", process)
    monkeypatch.setattr(worker, "engine", Engine())

    await worker._run_ingestion("job-1")

    assert events == ["process:job-1", "dispose"]
