from __future__ import annotations

import asyncio
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class ParsedDocument:
    text: str
    metadata: dict[str, object]


class DocumentParser(Protocol):
    name: str

    def supports(self, *, filename: str, content_type: str) -> bool: ...

    async def parse(self, *, data: bytes, filename: str, content_type: str) -> ParsedDocument: ...


class PlainTextParser:
    name = "builtin-text"

    def supports(self, *, filename: str, content_type: str) -> bool:
        suffix = Path(filename).suffix.lower()
        return suffix in {".txt", ".md", ".markdown", ".csv"} or content_type.startswith(
            "text/plain"
        )

    async def parse(self, *, data: bytes, filename: str, content_type: str) -> ParsedDocument:
        del filename, content_type
        return ParsedDocument(
            text=data.decode("utf-8", errors="replace"), metadata={"parser": self.name}
        )


class HtmlParser:
    name = "builtin-html"

    def supports(self, *, filename: str, content_type: str) -> bool:
        return Path(filename).suffix.lower() in {".html", ".htm"} or "html" in content_type

    async def parse(self, *, data: bytes, filename: str, content_type: str) -> ParsedDocument:
        del filename, content_type
        soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "html.parser")
        return ParsedDocument(
            text=soup.get_text("\n\n"),
            metadata={"parser": self.name, "title": soup.title.string if soup.title else None},
        )


class DoclingParser:
    name = "docling"

    def supports(self, *, filename: str, content_type: str) -> bool:
        del filename, content_type
        return True

    async def parse(self, *, data: bytes, filename: str, content_type: str) -> ParsedDocument:
        suffix = Path(filename).suffix.lower()
        try:
            from docling.document_converter import DocumentConverter
        except ImportError as exc:
            raise RuntimeError(
                f"{suffix or content_type} parsing requires the optional 'ingestion' dependency"
            ) from exc
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as source:
            source.write(data)
            source.flush()
            result = await asyncio.to_thread(DocumentConverter().convert, source.name)
        return ParsedDocument(
            text=result.document.export_to_markdown(), metadata={"parser": self.name}
        )


_parsers: list[DocumentParser] = [PlainTextParser(), HtmlParser(), DoclingParser()]


def register_document_parser(parser: DocumentParser, *, prepend: bool = True) -> None:
    global _parsers
    _parsers = [registered for registered in _parsers if registered.name != parser.name]
    if prepend:
        _parsers.insert(0, parser)
    else:
        _parsers.append(parser)


async def parse_document(data: bytes, filename: str, content_type: str) -> ParsedDocument:
    for parser in _parsers:
        if parser.supports(filename=filename, content_type=content_type):
            return await parser.parse(data=data, filename=filename, content_type=content_type)
    raise RuntimeError(f"No document parser supports {filename or content_type}")
