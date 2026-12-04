"""Text embeddings: a small interface plus a client for OpenAI-compatible /v1/embeddings."""

from __future__ import annotations

import os
from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol

import openai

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


class OpenAIEmbedder:
    """Client for an OpenAI-compatible /v1/embeddings; retries and backoff come from the SDK."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str = DEFAULT_MODEL,
        *,
        query_prompt: str = QWEN3_QUERY_PROMPT,
        timeout: float = 10.0,
        max_retries: int = 2,
    ) -> None:
        self._model = model
        self._query_prompt = query_prompt
        # Explicit base_url/api_key so OPENAI_* variables in the environment never redirect us;
        # explicit timeout because the SDK default is 10 minutes.
        self._client = openai.OpenAI(
            base_url=base_url, api_key=api_key, timeout=timeout, max_retries=max_retries
        )

    @classmethod
    def from_env(cls) -> OpenAIEmbedder:
        """AGENT_MEMORY_EMBEDDINGS_URL (…/v1), _API_KEY, and optional _MODEL."""
        url = os.environ.get("AGENT_MEMORY_EMBEDDINGS_URL")
        key = os.environ.get("AGENT_MEMORY_EMBEDDINGS_API_KEY")
        if not url or not key:
            raise ValueError("AGENT_MEMORY_EMBEDDINGS_URL and _API_KEY must be set")
        return cls(
            base_url=url,
            api_key=key,
            model=os.environ.get("AGENT_MEMORY_EMBEDDINGS_MODEL", DEFAULT_MODEL),
        )

    @property
    def model(self) -> str:
        return self._model

    @property
    def base_url(self) -> str:
        return str(self._client.base_url)

    def close(self) -> None:
        self._client.close()

    def embed(self, texts: Sequence[str], purpose: Purpose) -> list[list[float]]:
        if not texts:
            return []
        inputs = (
            [self._query_prompt + t for t in texts] if purpose is Purpose.QUERY else list(texts)
        )
        try:
            response = self._client.embeddings.create(
                model=self._model, input=inputs, encoding_format="float"
            )
        except openai.APIError as e:
            raise EmbeddingUnavailable(f"{self.base_url}: {type(e).__name__}: {e}") from e
        try:
            vectors = [list(d.embedding) for d in sorted(response.data, key=lambda d: d.index)]
        except (TypeError, AttributeError) as e:
            raise EmbeddingUnavailable(f"malformed embeddings response: {e!r}") from e
        if len(vectors) != len(texts):
            raise EmbeddingUnavailable(f"expected {len(texts)} vectors, got {len(vectors)}")
        for v in vectors:
            if len(v) != DIMENSIONS:
                raise EmbeddingUnavailable(f"expected {DIMENSIONS} dimensions, got {len(v)}")
        return vectors
