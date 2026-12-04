# agent-memory

Shared long-term memory for AI agents (Claude Code, Codex, agy, a personal agent):
a PostgreSQL store of flat facts with provenance, validity ranges and an append-only
event log, searched with PGroonga full text plus vectors fused by RRF.

Design and its reasons: `docs/design/memory-system.md` (backed by the notes in
`docs/research/` and the full-text experiment in `experiments/zh-fts/`), decisions in
`docs/adr/`, terms in `GLOSSARY.md`. This repo currently holds the storage layer:

- `src/agent_memory/migrations/` — schema (yoyo); apply with `agent_memory.migrate.migrate(url)`.
- `src/agent_memory/store.py` — `MemoryStore`: remember / forget / invalidate / restore /
  get / history / search / core / backfill_embeddings.
- `src/agent_memory/embedding.py` — `Embedder` interface and the OpenAI-compatible
  `/v1/embeddings` client (`OpenAIEmbedder.from_env()` reads `AGENT_MEMORY_EMBEDDINGS_URL`,
  `AGENT_MEMORY_EMBEDDINGS_API_KEY`, `AGENT_MEMORY_EMBEDDINGS_MODEL`).

The MCP server, `memctl`, auth and deployment come in later changes.

## Requirements

- PostgreSQL 18 with the `vector` (pgvector), `pgroonga` and `btree_gist` extensions.
  `docker/postgres/Dockerfile` builds such an image; the tests use it.
- The [gitleaks](https://github.com/gitleaks/gitleaks) binary. Every write is scanned
  with it and rejected if the scan cannot run (`src/agent_memory/secret_scan.py`;
  `AGENT_MEMORY_GITLEAKS_BIN` overrides the default `gitleaks` on `PATH`). The service
  image must ship it; copy it from the official image through a named stage so a
  dependency bot can bump the tag:

  ```dockerfile
  FROM ghcr.io/gitleaks/gitleaks:v8.30.1 AS gitleaks
  # ... later, in the runtime stage:
  COPY --from=gitleaks /usr/bin/gitleaks /usr/local/bin/gitleaks
  ```

## Development

```sh
uv sync
uv run ruff check && uv run ruff format --check
uv run pytest -q
```

Tests need Docker and `gitleaks` on `PATH` (`brew install gitleaks`); they fail, not
skip, without it. They build `docker/postgres` (host networking, so apt can reach its
mirrors) and start it with Testcontainers; each test gets its own freshly migrated
database. If Testcontainers cannot find the Docker socket, the tests take it from the
active `docker context`; set `DOCKER_HOST` to override. The embeddings service is
replaced by a deterministic fake (`tests/fakes.py`); nothing calls the network.
