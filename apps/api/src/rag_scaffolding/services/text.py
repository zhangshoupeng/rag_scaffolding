import re
from dataclasses import dataclass
from typing import Protocol

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u9fff]|[^\s]", re.UNICODE)
CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")


def tokens(text: str) -> list[str]:
    return [token for token in TOKEN_PATTERN.findall(text.lower()) if token.strip()]


def lexical_tokens(text: str) -> list[str]:
    raw = tokens(text)
    output: list[str] = []
    cjk_run: list[str] = []
    for token in raw:
        if CJK_PATTERN.fullmatch(token):
            cjk_run.append(token)
            output.append(token)
            if len(cjk_run) >= 2:
                output.append("".join(cjk_run[-2:]))
        else:
            cjk_run.clear()
            output.append(token)
    return output


def search_tokens(text: str) -> str:
    return " ".join(lexical_tokens(text))


@dataclass(frozen=True)
class TextChunk:
    ordinal: int
    content: str
    parent_content: str
    token_count: int
    section: str | None
    page_number: int | None


@dataclass(frozen=True)
class _TokenSpan:
    value: str
    start: int
    end: int
    section: str | None


class ChunkingStrategy(Protocol):
    def chunk(self, text: str, *, chunk_size: int, overlap: int) -> list[TextChunk]: ...


class TokenWindowChunkingStrategy:
    def chunk(self, text: str, *, chunk_size: int, overlap: int) -> list[TextChunk]:
        return _token_window_chunks(text, chunk_size=chunk_size, overlap=overlap)


_chunking_strategies: dict[str, ChunkingStrategy] = {"token_window": TokenWindowChunkingStrategy()}


def register_chunking_strategy(name: str, strategy: ChunkingStrategy) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError(
            "Chunking strategy name must use lowercase letters, digits, and underscores"
        )
    _chunking_strategies[name] = strategy


def resolve_chunking_strategy(name: str) -> ChunkingStrategy:
    try:
        return _chunking_strategies[name]
    except KeyError as exc:
        raise ValueError(f"Unknown chunking strategy: {name}") from exc


def chunk_text(text: str, *, chunk_size: int = 512, overlap: int = 80) -> list[TextChunk]:
    return resolve_chunking_strategy("token_window").chunk(
        text, chunk_size=chunk_size, overlap=overlap
    )


def _token_window_chunks(text: str, *, chunk_size: int, overlap: int) -> list[TextChunk]:
    units: list[_TokenSpan] = []
    current_section: str | None = None
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("#") or (
            stripped and len(stripped) < 100 and stripped.endswith(("：", ":"))
        ):
            current_section = stripped.lstrip("# ")
        for match in TOKEN_PATTERN.finditer(line.lower()):
            units.append(
                _TokenSpan(
                    value=match.group(),
                    start=offset + match.start(),
                    end=offset + match.end(),
                    section=current_section,
                )
            )
        offset += len(line)
    if not units:
        return []
    result: list[TextChunk] = []
    start = 0
    ordinal = 0
    step = max(1, chunk_size - overlap)
    while start < len(units):
        window = units[start : start + chunk_size]
        parent_start = max(0, start - chunk_size)
        parent_end = min(len(units), start + chunk_size * 2)
        content = text[window[0].start : window[-1].end].strip()
        parent_window = units[parent_start:parent_end]
        parent = text[parent_window[0].start : parent_window[-1].end].strip()
        section = next((item.section for item in reversed(window) if item.section), None)
        result.append(TextChunk(ordinal, content, parent, len(window), section, None))
        ordinal += 1
        start += step
    return result
