# agent-memory

Shared long-term memory for AI agents (Claude Code, Codex, agy, a personal agent):
a PostgreSQL store of flat facts with provenance, validity ranges and an append-only
event log, searched with PGroonga full text plus vectors fused by RRF.

Design and its reasons: `docs/design/memory-system.md` (backed by the notes in
`docs/research/` and the full-text experiment in `experiments/zh-fts/`), decisions in
`docs/adr/`, terms in `GLOSSARY.md`. This repo holds:

- `src/agent_memory/server.py` — the MCP server (streamable HTTP at `/mcp`), an OAuth
  resource server for iam-login tokens (`auth.py`), plus unauthenticated `/healthz`.
- `src/agent_memory/store.py` — `MemoryStore`, the domain operations behind the tools.
- `src/agent_memory/migrations/` — schema (yoyo).

`memctl`, deployment and cleanup come in later changes.

## Running

```sh
agent-memory migrate   # AGENT_MEMORY_DATABASE_URL; connect directly, not through PgBouncer
agent-memory serve
```

`serve` reads its configuration from the environment (`src/agent_memory/settings.py`
lists every variable and exits naming whatever is missing): database URL, embeddings
endpoint and key, the public base URL (the MCP resource is that URL plus `/mcp`), the
OAuth issuer and JWKS URI, and the token `sub` values allowed to use the service.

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
