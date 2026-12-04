"""Text embeddings: a small interface plus a client for OpenAI-compatible /v1/embeddings."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

DIMENSIONS = 1024
"""Must match memory_embedding.embedding halfvec(1024)."""

DEFAULT_MODEL = "qwen3-embedding-0.6b"

# Qwen3-Embedding's sentence-transformers "query" prompt
# (config_sentence_transformers.json); experiments/zh-fts measured with it.
QWEN3_QUERY_PROMPT = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
)


class Purpose(StrEnum):
    QUERY = "query"
    DOCUMENT = "document"


class EmbeddingUnavailable(Exception):
    """The embedder could not produce vectors; callers degrade to full-text search."""


class Embedder(Protocol):
    @property
    def model(self) -> str: ...

    def embed(self, texts: Sequence[str], purpose: Purpose) -> list[list[float]]:
        """One DIMENSIONS-long vector per text, in order. Raises EmbeddingUnavailable."""
        ...


_RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})


class HttpEmbedder:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        *,
        query_prompt: str = QWEN3_QUERY_PROMPT,
        timeout: httpx.Timeout | None = None,
        attempts: int = 3,
        backoff_seconds: float = 0.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be >= 1")
        self.base_url = base_url.rstrip("/")
        self._model = model
        self._query_prompt = query_prompt
        self._attempts = attempts
        self._backoff = backoff_seconds
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(
            headers=headers,
            timeout=timeout or httpx.Timeout(10.0, connect=3.0),
            transport=transport,
        )

    @classmethod
    def from_env(cls) -> HttpEmbedder:
        """AGENT_MEMORY_EMBEDDINGS_URL (…/v1), _API_KEY, and optional _MODEL."""
        url = os.environ.get("AGENT_MEMORY_EMBEDDINGS_URL")
        if not url:
            raise ValueError("AGENT_MEMORY_EMBEDDINGS_URL is not set")
        return cls(
            base_url=url,
            api_key=os.environ.get("AGENT_MEMORY_EMBEDDINGS_API_KEY"),
            model=os.environ.get("AGENT_MEMORY_EMBEDDINGS_MODEL", DEFAULT_MODEL),
        )

    @property
    def model(self) -> str:
        return self._model

    def close(self) -> None:
        self._client.close()

    def embed(self, texts: Sequence[str], purpose: Purpose) -> list[list[float]]:
        if not texts:
            return []
        inputs = (
            [self._query_prompt + t for t in texts] if purpose is Purpose.QUERY else list(texts)
        )
        body = self._post({"model": self._model, "input": inputs})
        return _parse_vectors(body, expected=len(texts))

    def _post(self, payload: dict) -> object:
        url = f"{self.base_url}/embeddings"
        last_error = ""
        for attempt in range(1, self._attempts + 1):
            try:
                response = self._client.post(url, json=payload)
            except httpx.TransportError as e:
                last_error = f"{type(e).__name__}: {e}"
            else:
                if response.is_success:
                    try:
                        return response.json()
                    except ValueError as e:
                        raise EmbeddingUnavailable(f"{url}: response is not JSON") from e
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code not in _RETRYABLE_STATUS:
                    break
            if attempt < self._attempts:
                log.warning(
                    "embeddings attempt %d/%d failed (%s); retrying",
                    attempt,
                    self._attempts,
                    last_error,
                )
                time.sleep(self._backoff * 2 ** (attempt - 1))
        raise EmbeddingUnavailable(f"{url}: {last_error}")


def _parse_vectors(body: object, expected: int) -> list[list[float]]:
    try:
        data = sorted(body["data"], key=lambda d: d["index"])  # type: ignore[index]
        vectors = [[float(x) for x in d["embedding"]] for d in data]
    except (TypeError, KeyError, ValueError) as e:
        raise EmbeddingUnavailable(f"malformed embeddings response: {e!r}") from e
    if len(vectors) != expected:
        raise EmbeddingUnavailable(f"expected {expected} vectors, got {len(vectors)}")
    for v in vectors:
        if len(v) != DIMENSIONS:
            raise EmbeddingUnavailable(f"expected {DIMENSIONS} dimensions, got {len(v)}")
    return vectors
