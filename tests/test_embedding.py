import json

import pytest
from pytest_httpserver import HTTPServer
from werkzeug import Request, Response

from agent_memory.embedding import DIMENSIONS, EmbeddingUnavailable, OpenAIEmbedder, Purpose


def _vectors(n: int) -> list[dict]:
    return [
        {"object": "embedding", "index": i, "embedding": [float(i)] * DIMENSIONS}
        for i in reversed(range(n))
    ]


def _ok(n: int) -> dict:
    return {
        "object": "list",
        "data": _vectors(n),
        "model": "qwen3-embedding-0.6b",
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


def _embedder(httpserver: HTTPServer, **kw) -> OpenAIEmbedder:
    return OpenAIEmbedder(base_url=httpserver.url_for("/v1"), api_key="k", timeout=2.0, **kw)


def _sequence(*responses: Response):
    calls: list[Request] = []

    def handler(request: Request) -> Response:
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    return handler, calls


def _json(status: int, body: object) -> Response:
    return Response(json.dumps(body), status=status, content_type="application/json")


def test_posts_openai_compatible_request_and_orders_by_index(httpserver: HTTPServer):
    handler, calls = _sequence(_json(200, _ok(2)))
    httpserver.expect_request("/v1/embeddings", method="POST").respond_with_handler(handler)

    vectors = _embedder(httpserver).embed(["a", "b"], Purpose.DOCUMENT)

    assert [v[0] for v in vectors] == [0.0, 1.0]
    assert calls[0].headers["Authorization"] == "Bearer k"
    body = json.loads(calls[0].data)
    assert body["model"] == "qwen3-embedding-0.6b"
    assert body["input"] == ["a", "b"]
    assert body["encoding_format"] == "float"


def test_queries_carry_the_retrieval_instruction_and_documents_do_not(httpserver: HTTPServer):
    handler, calls = _sequence(_json(200, _ok(1)))
    httpserver.expect_request("/v1/embeddings").respond_with_handler(handler)
    embedder = _embedder(httpserver)

    embedder.embed(["editor"], Purpose.QUERY)
    embedder.embed(["editor"], Purpose.DOCUMENT)

    inputs = [json.loads(c.data)["input"][0] for c in calls]
    assert inputs[0].startswith("Instruct: ") and inputs[0].endswith("\nQuery:editor")
    assert inputs[1] == "editor"


def test_retries_transient_failures_then_succeeds(httpserver: HTTPServer):
    handler, calls = _sequence(_json(503, {}), _json(429, {}), _json(200, _ok(1)))
    httpserver.expect_request("/v1/embeddings").respond_with_handler(handler)

    assert len(_embedder(httpserver, max_retries=2).embed(["x"], Purpose.DOCUMENT)) == 1
    assert len(calls) == 3


def test_gives_up_after_bounded_retries(httpserver: HTTPServer):
    handler, calls = _sequence(_json(502, {"error": "down"}))
    httpserver.expect_request("/v1/embeddings").respond_with_handler(handler)

    with pytest.raises(EmbeddingUnavailable, match="502"):
        _embedder(httpserver, max_retries=2).embed(["x"], Purpose.DOCUMENT)
    assert len(calls) == 3


def test_does_not_retry_client_errors(httpserver: HTTPServer):
    handler, calls = _sequence(_json(401, {"error": "bad key"}))
    httpserver.expect_request("/v1/embeddings").respond_with_handler(handler)

    with pytest.raises(EmbeddingUnavailable, match="401"):
        _embedder(httpserver, max_retries=2).embed(["x"], Purpose.DOCUMENT)
    assert len(calls) == 1


def test_unreachable_service_is_unavailable():
    embedder = OpenAIEmbedder(base_url="http://127.0.0.1:9/v1", api_key="k", max_retries=0)

    with pytest.raises(EmbeddingUnavailable, match="APIConnectionError"):
        embedder.embed(["x"], Purpose.DOCUMENT)


@pytest.mark.parametrize(
    "data",
    [
        [{"object": "embedding", "index": 0, "embedding": [0.1] * (DIMENSIONS - 1)}],
        [],
    ],
)
def test_rejects_wrong_shaped_responses(httpserver: HTTPServer, data):
    body = {**_ok(1), "data": data}
    httpserver.expect_request("/v1/embeddings").respond_with_json(body)

    with pytest.raises(EmbeddingUnavailable):
        _embedder(httpserver).embed(["x"], Purpose.DOCUMENT)


def test_from_env_reads_url_model_and_key(monkeypatch):
    monkeypatch.setenv("AGENT_MEMORY_EMBEDDINGS_URL", "https://ai.example/v1")
    monkeypatch.setenv("AGENT_MEMORY_EMBEDDINGS_API_KEY", "secret")
    monkeypatch.delenv("AGENT_MEMORY_EMBEDDINGS_MODEL", raising=False)

    embedder = OpenAIEmbedder.from_env()

    assert embedder.model == "qwen3-embedding-0.6b"
    assert embedder.base_url.rstrip("/") == "https://ai.example/v1"


def test_from_env_requires_a_key(monkeypatch):
    monkeypatch.setenv("AGENT_MEMORY_EMBEDDINGS_URL", "https://ai.example/v1")
    monkeypatch.delenv("AGENT_MEMORY_EMBEDDINGS_API_KEY", raising=False)

    with pytest.raises(ValueError):
        OpenAIEmbedder.from_env()


def test_rejects_a_body_that_is_not_an_embeddings_list(httpserver: HTTPServer):
    httpserver.expect_request("/v1/embeddings").respond_with_json({"unexpected": True})

    with pytest.raises(EmbeddingUnavailable):
        _embedder(httpserver).embed(["x"], Purpose.DOCUMENT)
