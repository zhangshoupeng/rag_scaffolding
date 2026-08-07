import base64
from collections.abc import Mapping

import httpx

from rag_scaffolding.services.vector_stores.base import VectorStoreError


class HttpVectorStore:
    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str | None,
        config: Mapping[str, object],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key
        self.config = dict(config)
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        auth_type = str(self.config.get("auth_type", "bearer"))
        if auth_type == "api-key":
            return {"api-key": self.api_key}
        if auth_type == "basic":
            encoded = base64.b64encode(self.api_key.encode()).decode()
            return {"Authorization": f"Basic {encoded}"}
        return {"Authorization": f"Bearer {self.api_key}"}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: object | None = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        allow_not_found: bool = False,
    ) -> httpx.Response:
        merged_headers = {**self._headers(), **dict(headers or {})}
        raw_timeout = self.config.get("timeout_seconds", 30)
        timeout = float(raw_timeout) if isinstance(raw_timeout, (int, float, str)) else 30.0
        async with httpx.AsyncClient(transport=self.transport, timeout=timeout) as client:
            response = await client.request(
                method,
                f"{self.endpoint}{path}",
                json=json,
                content=content,
                headers=merged_headers,
            )
        if allow_not_found and response.status_code == 404:
            return response
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = response.text[:500]
            raise VectorStoreError(
                f"Vector backend returned HTTP {response.status_code}: {detail}"
            ) from exc
        return response
