import json

import httpx
import pytest

from agent_memory.embedding import (
    DIMENSIONS,
    EmbeddingUnavailable,
    HttpEmbedder,
    Purpose,
)


def _vectors(n: int) -> list[dict]:
    return [{"index": i, "embedding": [float(i)] * DIMENSIONS} for i in reversed(range(n))]


def _embedder(handler, **kw) -> HttpEmbedder:
    return HttpEmbedder(
        base_url="https://embeddings.test/v1",
        api_key="k",
        transport=httpx.MockTransport(handler),
        backoff_seconds=0,
        **kw,
    )


def test_posts_openai_compatible_request_and_orders_by_index():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": _vectors(2)})

    vectors = _embedder(handler).embed(["a", "b"], Purpose.DOCUMENT)

    assert [v[0] for v in vectors] == [0.0, 1.0]
    request = seen[0]
    assert request.url == "https://embeddings.test/v1/embeddings"
    assert request.headers["authorization"] == "Bearer k"
    assert json.loads(request.content) == {"model": "qwen3-embedding-0.6b", "input": ["a", "b"]}


def test_queries_carry_the_retrieval_instruction_and_documents_do_not():
    inputs = []

    def handler(request: httpx.Request) -> httpx.Response:
        inputs.extend(json.loads(request.content)["input"])
        return httpx.Response(200, json={"data": _vectors(1)})

    embedder = _embedder(handler)
    embedder.embed(["editor"], Purpose.QUERY)
    embedder.embed(["editor"], Purpose.DOCUMENT)

    assert inputs[0].startswith("Instruct: ") and inputs[0].endswith("\nQuery:editor")
    assert inputs[1] == "editor"


def test_retries_transient_failures_then_succeeds():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        if len(calls) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"data": _vectors(1)})

    assert len(_embedder(handler, attempts=3).embed(["x"], Purpose.DOCUMENT)) == 1
    assert len(calls) == 3


def test_gives_up_after_bounded_attempts():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(502)

    with pytest.raises(EmbeddingUnavailable, match="502"):
        _embedder(handler, attempts=3).embed(["x"], Purpose.DOCUMENT)
    assert len(calls) == 3


def test_does_not_retry_client_errors():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401, json={"error": "bad key"})

    with pytest.raises(EmbeddingUnavailable, match="401"):
        _embedder(handler, attempts=3).embed(["x"], Purpose.DOCUMENT)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"data": [{"index": 0, "embedding": [0.1] * (DIMENSIONS - 1)}]},
        {"data": []},
        {"unexpected": True},
    ],
)
def test_rejects_malformed_responses(body):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(EmbeddingUnavailable):
        _embedder(handler).embed(["x"], Purpose.DOCUMENT)


def test_from_env_reads_url_model_and_key(monkeypatch):
    monkeypatch.setenv("AGENT_MEMORY_EMBEDDINGS_URL", "https://ai.example/v1")
    monkeypatch.setenv("AGENT_MEMORY_EMBEDDINGS_API_KEY", "secret")
    monkeypatch.delenv("AGENT_MEMORY_EMBEDDINGS_MODEL", raising=False)

    embedder = HttpEmbedder.from_env()

    assert embedder.model == "qwen3-embedding-0.6b"
    assert embedder.base_url == "https://ai.example/v1"
