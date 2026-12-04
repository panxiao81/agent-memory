# Postgres-backed multi-tenant agent memory over MCP: implementation options (as of 2026-12-01)

Labels: **[sourced]** = read in this session at the URL given; **[measured]** = GitHub API query run 2026-12-01; **[inferred]** = reasoning from sourced facts; **[memory]** = from prior knowledge, not re-checked this session.

Repo health snapshot [measured, `gh api repos/<r>` on 2026-12-01]:

| Repo | Stars | Last push | License | Open issues | Latest release | Note |
|---|---|---|---|---|---|---|
| mem0ai/mem0 | 69.8k | 2026-11-27 | Apache-2.0 | 1048 | ts-v3.3.1 (2026-09-25) | OpenMemory removed from monorepo 2026-07-29 |
| topoteretes/cognee | 33.8k | 2026-11-30 | Apache-2.0 | 1154 | v1.6.11 (2026-11-26) | |
| getzep/graphiti | 33.2k | 2026-12-01 | Apache-2.0 | 579 | mcp-v1.1.5 (2026-11-24) | |
| letta-ai/letta | 25.6k | 2026-10-18 | Apache-2.0 | (issues on, 1 open) | 0.16.8 (2026-05-14) | README: source moved to letta-ai/letta-code |
| letta-ai/letta-code | 3.9k | 2026-12-01 | Apache-2.0 | | | |
| basicmachines-co/basic-memory | 4.8k | 2026-12-01 | AGPL-3.0 | 88 | v1.0.0 (2026-10-29) | |
| timescale/pgai | 5.8k | 2026-05-27 | PostgreSQL | 44 | | **archived** |
| pgvector/pgvector | 23.9k | 2026-11-30 | PostgreSQL-style (NOASSERTION in API) | 23 | 0.8.7 | |
| paradedb/paradedb | 9.6k | 2026-12-01 | AGPL-3.0 | 274 | v0.27.1 (2026-11-24) | |
| apache/age | 5.0k | 2026-11-23 | Apache-2.0 | 281 | PG18/v1.8.0-rc0 (2026-07-09) | |
| supabase/mcp | 3.0k | 2026-11-30 | Apache-2.0 | 117 | | DB-admin MCP, not memory |

Smaller Postgres+pgvector+MCP memory servers from GitHub search "memory mcp postgres pgvector" [measured]: atomicstrata/atomicmemory (441★), dnotitia/akb (169★), ogham-mcp/ogham-mcp (120★, MIT), MihaiBuilds/memory-vault (68★, MIT), hsuanshao/TeamAgentMemory (39★), jj-valentine/cerebellum (37★). None evaluated in depth.

## Existing memory servers/libraries with Postgres backend and MCP

### Takeaway
No mature project offers everything you want at once: Postgres-only storage, an MCP endpoint, real per-tenant auth, and no paid API. Basic Memory comes closest for a Postgres-backed MCP server with local embeddings. The mem0 self-hosted server has the best tenant scoping (user_id/agent_id/run_id) and auth, but it calls an LLM to extract memories and no longer ships an official MCP server. Graphiti's MCP server explicitly has no auth and doesn't use Postgres. Cognee runs on Postgres only in a "demo" mode. pgai is archived.

### Cited Findings
- **mem0 / OpenMemory.** OpenMemory was removed from the mem0 monorepo by commit "chore: remove OpenMemory from the monorepo (#6530)" on 2026-07-29. Docs references were removed earlier, in #4520 (2026-03-25) [measured, `gh api search/commits`]. `openmemory/` now returns 404 [measured]. The surviving self-hosted `server/` uses the `pgvector/pgvector:pg17` image (PostgreSQL 17, pgvector 0.8.0). Its setup says "at minimum set POSTGRES_PASSWORD and OPENAI_API_KEY". "Auth is enabled by default", with `AUTH_DISABLED=true` meant for local dev only. The dashboard lists every `user_id`, `agent_id` and `run_id` that owns memories, and deleting an entity cascade-deletes its memories — [mem0 server/README.md](https://github.com/mem0ai/mem0/blob/main/server/README.md) [sourced via gh]. Its library API scopes search with `filters={"user_id": ...}` — [mem0 README](https://github.com/mem0ai/mem0) [sourced]. Third-party MCP wrappers exist, e.g. one that configures mem0 with pgvector and Ollama and defaults `user_id` to "default" — [glama Hroerkr/mem0mcp](https://glama.ai/mcp/servers/@Hroerkr/mem0mcp/blob/d3b891e690226f09d84d6cad9f679625a7bcae34/src/server.py), [elvismdev/mem0-mcp-selfhosted](https://raw.githubusercontent.com/elvismdev/mem0-mcp-selfhosted/main/README.md) (Qdrant + Ollama bge-m3) [sourced via search snippets only].
- **Basic Memory.** It supports SQLite (default) and Postgres, and its tests run on both (`just test-postgres` uses testcontainers). Search is "hybrid full-text + vector ranking with FastEmbed embeddings, on SQLite or Postgres", with an optional local FastEmbed cross-encoder reranker. It uses FastMCP 3.0 with tool annotations and is licensed AGPL-3.0 — [basic-memory README](https://github.com/basicmachines-co/basic-memory) [sourced via gh]. The Postgres backend requires pgvector even when Milvus stores the vectors, and it is configured with `BASIC_MEMORY_DATABASE_BACKEND`/`BASIC_MEMORY_DATABASE_URL` (asyncpg URL) — [Basic Memory docs: Postgres and Milvus](https://docs.basicmemory.com/local/postgres-and-milvus) [sourced via search summary]. Its data model is Markdown files plus an index, with "projects" as namespaces [sourced: README "per-project cloud routing"].
- **Graphiti MCP server.** The README says it "is a reference implementation. Do not use the server as a production deployment. The server has no authentication, no authorization, and no prompt-injection protection… Any caller can read, change, or delete all graph data." Its backends are FalkorDB (default) and Neo4j, not Postgres. It supports `group_id` filtering for namespacing. It needs an OpenAI API key or another provider, and Ollama works as an OpenAI-compatible endpoint with a dummy key — [graphiti mcp_server/README.md](https://github.com/getzep/graphiti/tree/main/mcp_server) [sourced via gh].
- **Cognee.** "Runs locally for free — no API key required" for the bundled sample, and it supports local Ollama models including embeddings. Since 1.0 the whole memory layer can run on one Postgres instance, but "Using Postgres as a graph store is currently released as a demo feature. The production-ready version is available as a licensed product." The API defaults to multi-tenant mode, where every `/api/v1` call needs an authenticated user. The MCP default port is 8001 — [cognee README](https://github.com/topoteretes/cognee) [sourced via gh].
- **Letta.** "The current source code lives in letta-ai/letta-code"; the old `letta-ai/letta` repo's last release was 0.16.8 (2026-05-14) — [letta README](https://github.com/letta-ai/letta) [sourced via gh, measured].
- **pgai (Timescale).** The repo is archived [measured].
- **Supabase MCP** (`supabase/mcp`) is a database/project admin MCP server, not a memory server [measured: repo description not read in detail; classification is **inferred**].

### Inferences
- [inferred] Every candidate except Basic Memory treats tenancy as a *parameter* (`user_id`, `group_id`, project) chosen by the caller, not something bound to an authenticated identity. If you used one, you would still need to put an auth gateway in front that injects or forces the tenant key. That is the core of what you want to build.
- [inferred] mem0 and Graphiti call an LLM on write to extract facts or entities. A local LLM via Ollama can do this, but it adds latency and quality risk. Basic Memory and a hand-rolled store avoid any LLM on the write path.
- [inferred] AGPL (Basic Memory, ParadeDB) is fine for personal homelab use. It only matters if you redistribute the software or offer it as a network service to others.

### Gaps
- I didn't check whether Basic Memory's streamable-HTTP mode has any built-in auth beyond the cloud product (WorkOS AuthKit is mentioned for its cloud). Not verified.
- Test coverage and CI health per project were not measured beyond badges.
- Letta's Postgres usage in letta-code was not checked.

## Postgres building blocks

### Takeaway
pgvector 0.8.x (HNSW plus iterative scans), Postgres full-text search or ParadeDB BM25 merged with RRF, plain tables for graph edges, `tstzrange` validity with PG18 `WITHOUT OVERLAPS` temporal keys, and RLS keyed on a session GUC cover all your needs without exotic extensions. pgvector's own guidance recommends partitioning or partial indexes per tenant for ANN recall isolation.

### Cited Findings
- pgvector's latest version is 0.8.7. HNSW has a better speed/recall trade-off but slower builds and more memory, and it can be built on an empty table. IVFFlat builds faster and uses less memory, but it must be built after data exists (lists ≈ rows/1000 up to 1M rows). — [pgvector README](https://github.com/pgvector/pgvector) [sourced]
- Filters apply *after* the ANN scan. With default `hnsw.ef_search=40` and a 10%-selective filter, only about 4 rows come back. `SET hnsw.iterative_scan = strict_order|relaxed_order` fixes this, bounded by `hnsw.max_scan_tuples` (20,000 default). Tenancy guidance: use a partial index for a few distinct values and partitioning for many. Because "a shared approximate index lets one tenant's vectors affect another's recall", use list partitioning or separate tables. — [pgvector README](https://github.com/pgvector/pgvector) [sourced]
- Index dimension limits: `vector` ≤2,000, `halfvec` ≤4,000, `bit` ≤64,000, `sparsevec` ≤1,000 non-zero elements. Storage goes up to 16,000 dims. Hybrid search pairs pgvector with `tsquery`/`ts_rank_cd`, merged with Reciprocal Rank Fusion or a cross-encoder. — [pgvector README](https://github.com/pgvector/pgvector) [sourced]
- ParadeDB `pg_search` on PG18: add it to `shared_preload_libraries` and run `CREATE EXTENSION pg_search CASCADE;` (CASCADE also enables pgvector in Postgres.app). A Docker image is `paradedb/paradedb:latest`. — [ParadeDB install docs](https://www.paradedb.com/docs/documentation/getting-started/install) [sourced]. License AGPL-3.0 [measured].
- Temporal keys: `PRIMARY KEY (id, valid_at WITHOUT OVERLAPS)` behaves like `EXCLUDE USING GIST (id WITH =, valid_at WITH &&)`. The column must be a range or multirange, empty ranges are rejected, and `btree_gist` is "the expected way" to include non-range columns. `FOREIGN KEY (..., PERIOD col)` requires the referent to cover the whole period. RESTRICT/CASCADE/SET NULL/SET DEFAULT are not supported for temporal FKs. The PG18 CREATE TABLE page doesn't mention system-versioned (`SYSTEM_TIME`) tables. — [PostgreSQL 18 CREATE TABLE](https://www.postgresql.org/docs/18/sql-createtable.html) [sourced]
- Apache AGE is Apache-2.0, last pushed 2026-11-23, with the PG18 release still at `v1.8.0-rc0` (2026-07-09) [measured].
- mem0's server pins `pgvector/pgvector:pg17` and has moved off the archived `ankane/pgvector` image — [mem0 server README](https://github.com/mem0ai/mem0/blob/main/server/README.md) [sourced]. This shows the official image is the de facto standard.

### Inferences
- [memory] RLS: `ALTER TABLE … ENABLE ROW LEVEL SECURITY` plus `FORCE ROW LEVEL SECURITY` (so the table owner is also subject to it), and a policy such as `USING (profile_id = current_setting('app.profile_id')::uuid)` set per transaction with `SET LOCAL`/`set_config(..., true)`. Superusers and `BYPASSRLS` roles skip policies, so the app must connect as a non-owner, non-bypass role. With a pooler (PgBouncer transaction mode), set the GUC transaction-locally. Docs: https://www.postgresql.org/docs/current/ddl-rowsecurity.html (not re-read this session).
- [inferred] Recommended layering: the interface (MCP server) derives `profile` from the authenticated principal, never from a tool argument. RLS is the defense-in-depth backstop, so a bug in a query builder fails closed. App-level `WHERE profile_id=$1` alone has no backstop.
- [inferred] Tenant count is tiny (a handful of profiles), so `PARTITION BY LIST (profile_id)` with one HNSW index per partition is cheap. It fixes the recall-coupling issue pgvector warns about and makes per-profile export or drop trivial.
- [inferred] Graph: at personal scale, an `edges(src, dst, rel, valid tstzrange, profile_id)` table with recursive CTEs is simpler than AGE. AGE is still an RC on PG18 and adds a Cypher dialect.
- [inferred] Bi-temporal: `valid tstzrange` (world time) via `WITHOUT OVERLAPS`, plus `recorded tstzrange` or an append-only history table filled by trigger (transaction time). PG18 has no native system versioning, so the transaction-time half needs triggers or the [memory] `temporal_tables`/`periods` extensions.
- [inferred] Built-in `tsvector` is enough for BM25-ish ranking at small scale. ParadeDB adds real BM25 but brings AGPL and `shared_preload_libraries` operational cost on CloudNativePG.

### Gaps
- I didn't fetch the RLS docs page, the PG18 release notes confirming temporal constraints are new in 18 [memory: they are], or ParadeDB's hybrid-search docs.
- CloudNativePG image support for pg_search/pgvector on PG18 was not checked.

## Embeddings without paid APIs

### Takeaway
Run Ollama or HF TEI locally. EmbeddingGemma (~300M) and Qwen3-Embedding-0.6B are the current quality-per-size sweet spot. nomic-embed-text (137M) is the smallest acceptable default. Benchmark on your own memories before committing, because dimension choice fixes the column type.

### Cited Findings
- EmbeddingGemma claims the #1 rank on the MTEB multilingual, English and code leaderboards among models under 500M parameters — [EmbeddingGemma paper, arXiv 2509.20354](https://arxiv.org/pdf/2509.20354) [sourced via search snippet].
- Qwen3-Embedding (0.6B/4B/8B) has its 8B model at the top of the multilingual MTEB leaderboard at release (70.58), and the 0.6B is Apache-2.0 — [Qwen3 Embedding paper, arXiv 2506.05176](https://arxiv.org/pdf/2506.05176); [morphllm Ollama embedding roundup](https://www.morphllm.com/ollama-embedding-models) [sourced via search snippets; secondary sources disagree on model file sizes, e.g. 8B listed at 4.7 GB vs 17 GB].
- nomic-embed-text is 137M params, a ~274 MB download, with 8,192-token context. mxbai-embed-large is ~670 MB with 512 tokens, and bge-m3 is ~1.2 GB with 8,192 tokens — [d-central local embedding models](https://d-central.tech/local-embedding-models/), [localaimaster](https://localaimaster.com/blog/best-ollama-embedding-models) [sourced via search snippets; secondary blogs].
- Basic Memory ships local embeddings via FastEmbed (ONNX, no server) — [basic-memory README](https://github.com/basicmachines-co/basic-memory) [sourced].

### Inferences
- [inferred] Qwen3-Embedding and EmbeddingGemma support Matryoshka truncation [memory], so you can store `halfvec(768)` or smaller and stay under pgvector's 2,000/4,000-dim index limits.
- [inferred] Store `embedding_model` and `dim` per row (or per partition) so a model swap becomes a background re-embed instead of a schema change.

### Gaps
- No primary MTEB leaderboard numbers were fetched. The scores above come from papers' own claims and secondary blogs, and the MTEB tracks differ.

## MCP authorization and client-to-profile mapping

### Takeaway
The MCP 2025-11-25 spec makes the MCP server an OAuth 2.1 resource server. It must serve RFC 9728 Protected Resource Metadata, validate token audience (RFC 8707), and never pass tokens through. All three CLIs support remote streamable-HTTP servers with both static bearer headers and OAuth. Two ways to bind a profile: (a) per-profile static bearer tokens, the simplest option and well supported by all three CLIs (Codex's `bearer_token_env_var`, Claude Code's `headers` and `headersHelper`, Antigravity's `headers`); (b) OAuth via an in-tailnet IdP such as tsidp, with the profile carried as a scope or audience claim.

### Cited Findings
- Spec: authorization is OPTIONAL. HTTP transports SHOULD conform, and stdio SHOULD NOT (use environment credentials instead). Servers MUST implement RFC 9728 PRM with `authorization_servers`. Clients SHOULD support Client ID Metadata Documents and MAY support DCR (kept "for backwards compatibility"). Clients MUST send the `resource` parameter (RFC 8707). Servers MUST validate the audience and "MUST NOT accept or transit any other tokens". Insufficient scope → 403 with `WWW-Authenticate: Bearer error="insufficient_scope", scope=…` for step-up. PKCE S256 is mandatory, and clients must refuse if `code_challenge_methods_supported` is absent. Tokens are never sent in the query string. — [MCP Authorization 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) [sourced]
- Claude Code: `claude mcp add --transport http <name> <url> --header "Authorization: Bearer …"`. OAuth runs through `/mcp` or `claude mcp login <name> [--no-browser]`, and tokens are stored and refreshed automatically. `--callback-port`, `--client-id` and `--client-secret` cover pre-registered clients. `headersHelper` runs a command on every connection to generate headers. `.mcp.json` expands `${VAR}`/`${VAR:-default}` in `url` and `headers`. If a static `Authorization` header is rejected, Claude Code does not fall back to OAuth. Common credential variables such as `ANTHROPIC_API_KEY` read as empty in remote headers. — [Claude Code MCP docs](https://code.claude.com/docs/en/mcp) [sourced; page truncated before full `headersHelper` and `--client-id` details]
- Codex CLI: `[mcp_servers.<name>]` takes `url`, `bearer_token_env_var`, `http_headers`, `env_http_headers`, `http_headers_helper`, and `auth = "oauth"|"chatgpt"`. OAuth runs through `codex mcp login <name> [--no-browser] [--scopes …] [--oauth-client-registration cimd|dcr]`, and pre-registered clients use `--oauth-client-id`/`--oauth-client-secret` or `[mcp_servers.x.oauth] client_id, callback_url, callback_port`. No mTLS or client-certificate option is documented. — [Codex MCP docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) [sourced]
- Antigravity (agy): the global config is `~/.gemini/config/mcp_config.json` and the workspace config is `.agents/mcp_config.json`. Remote servers use `serverUrl` (legacy `url`/`httpUrl` are not supported) plus a `headers` object. OAuth works without extra config if the server supports DCR, or via an `oauth` object with `clientId`/`clientSecret`. — [Antigravity MCP docs](https://antigravity.google/docs/mcp?tab=cli) [sourced via search summary only; the summary itself warns the `serverUrl` rule came from the IDE pages, so verify for the CLI].
- tsidp (Tailscale) is an OIDC/OAuth IdP inside the tailnet that uses Tailscale node and user identity. Its README says it supports the endpoints the MCP authorization spec requires, including DCR, and it ships `examples/mcp-server` and `examples/mcp-gateway` (audience-checked token introspection). The repo is labelled experimental, with breaking changes possible. Tailscale also shows an identity-aware MCP server that checks Tailscale identity directly, with no OAuth. — [tailscale/tsidp](https://github.com/tailscale/tsidp), [Tailscale DCR for MCP blog](https://tailscale.com/blog/dynamic-client-registration-dcr-for-mcp-ai), [tsidp docs](https://tailscale.com/docs/features/tsidp) [sourced via search summary; repos not opened].

### Inferences
- [inferred] Simplest robust design for one user with several CLIs: one MCP endpoint per profile (e.g. `/mcp/coding`, `/mcp/personal`, which the spec allows as distinct canonical resource URIs), each needing a bearer token whose audience is that exact URI. The profile then follows from the resource, so tokens cannot cross profiles by construction (fail closed).
- [inferred] Token issuance without full OAuth: store per-profile tokens in OpenBao and inject them into the CLI environment (Codex `bearer_token_env_var`, Claude `${VAR}` in headers or a `headersHelper` that calls `bao kv get`). Short-lived tokens via a helper are possible in Claude Code (`headersHelper`) and Codex (`http_headers_helper`). Antigravity appears limited to static headers or OAuth [inferred from sourced summary].
- [inferred] SPIFFE/mTLS: none of the three CLIs documents client certificates for MCP. SPIRE identity therefore fits server-side workloads (MCP server → Postgres via an X.509-SVID cert auth, or the MCP server running behind a mesh) rather than CLI → server. An agent running in-cluster could exchange a JWT-SVID for an access token at the AS, but that is custom work.
- [inferred] Tailscale identity alone (WhoIs on the tailnet peer) identifies the *user and device*, not the *profile*. One device runs both coding and personal agents, so you still need a profile-scoped credential or a profile-scoped endpoint.

### Gaps
- Whether Antigravity CLI supports `headersHelper`-style dynamic headers or CIMD was not verified.
- Claude Code CIMD support and the full `headersHelper` schema were not read (page truncated).
- tsidp support for RFC 8707 `resource` → `aud` mapping and per-resource scopes was not verified in its source.
- No source found on SPIFFE-authenticated MCP clients.
