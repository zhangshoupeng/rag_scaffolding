import hashlib
import math
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol, cast

import httpx
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam

from rag_scaffolding.core.config import get_settings
from rag_scaffolding.core.security import SecretCipher
from rag_scaffolding.models.entities import ProviderConfig


class ChatProvider(Protocol):
    async def complete(self, *, model: str, messages: list[dict[str, str]]) -> str: ...
    def stream(self, *, model: str, messages: list[dict[str, str]]) -> AsyncIterator[str]: ...


class EmbeddingProvider(Protocol):
    async def embed(
        self, *, model: str, texts: Sequence[str], dimensions: int
    ) -> list[list[float]]: ...


class RerankProvider(Protocol):
    async def rerank(
        self, *, model: str, query: str, documents: Sequence[str], top_n: int
    ) -> list[tuple[int, float]]: ...


def _api_key(config: ProviderConfig) -> str:
    if not config.api_key_encrypted:
        return "not-required"
    return SecretCipher(get_settings()).decrypt(config.api_key_encrypted)


class OpenAICompatibleProvider:
    def __init__(self, config: ProviderConfig) -> None:
        self.client = AsyncOpenAI(api_key=_api_key(config), base_url=config.base_url)

    async def complete(self, *, model: str, messages: list[dict[str, str]]) -> str:
        typed_messages = cast(list[ChatCompletionMessageParam], messages)
        result = await self.client.chat.completions.create(model=model, messages=typed_messages)
        return result.choices[0].message.content or ""

    async def stream(self, *, model: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        typed_messages = cast(list[ChatCompletionMessageParam], messages)
        stream = await self.client.chat.completions.create(
            model=model,
            messages=typed_messages,
            stream=True,
        )
        async for chunk in stream:
            content = chunk.choices[0].delta.content
            if content:
                yield content

    async def embed(
        self, *, model: str, texts: Sequence[str], dimensions: int
    ) -> list[list[float]]:
        kwargs: dict[str, object] = {"model": model, "input": list(texts)}
        if dimensions:
            kwargs["dimensions"] = dimensions
        result = await self.client.embeddings.create(**kwargs)  # type: ignore[arg-type]
        return [item.embedding for item in sorted(result.data, key=lambda item: item.index)]


class HttpRerankProvider:
    def __init__(self, config: ProviderConfig) -> None:
        self.base_url = config.base_url.rstrip("/")
        self.api_key = _api_key(config)

    async def rerank(
        self, *, model: str, query: str, documents: Sequence[str], top_n: int
    ) -> list[tuple[int, float]]:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{self.base_url}/rerank",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": model, "query": query, "documents": list(documents), "top_n": top_n},
            )
            response.raise_for_status()
            payload = response.json()
        results = payload.get("results", payload.get("data", []))
        return [
            (int(item["index"]), float(item.get("relevance_score", item.get("score", 0))))
            for item in results
        ]


class LocalHashEmbeddingProvider:
    """Deterministic development embedding; never presented as a quality model."""

    async def embed(
        self, *, model: str, texts: Sequence[str], dimensions: int
    ) -> list[list[float]]:
        return [hash_embedding(text, dimensions or 384) for text in texts]


def hash_embedding(text: str, dimensions: int) -> list[float]:
    vector = [0.0] * dimensions
    words = text.lower().split()
    if not words:
        words = [text]
    for word in words:
        digest = hashlib.blake2b(word.encode(), digest_size=16).digest()
        index = int.from_bytes(digest[:8], "big") % dimensions
        sign = 1 if digest[8] & 1 else -1
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1
    return [value / norm for value in vector]


@dataclass
class ExtractiveChatProvider:
    answer: str

    async def complete(self, *, model: str, messages: list[dict[str, str]]) -> str:
        return self.answer

    async def stream(self, *, model: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        for token in self.answer.split(" "):
            yield token + " "


def chat_provider(config: ProviderConfig) -> OpenAICompatibleProvider:
    if config.provider_type != "openai_compatible":
        raise ValueError("Provider does not support chat")
    return OpenAICompatibleProvider(config)


def embedding_provider(config: ProviderConfig | None) -> EmbeddingProvider:
    if config is None:
        return LocalHashEmbeddingProvider()
    if config.provider_type != "openai_compatible":
        raise ValueError("Provider does not support embeddings")
    return OpenAICompatibleProvider(config)


def rerank_provider(config: ProviderConfig) -> RerankProvider:
    if config.provider_type == "http_rerank":
        return HttpRerankProvider(config)
    return HttpRerankProvider(config)
