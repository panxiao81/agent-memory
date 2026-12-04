# Data models for long-term memory in LLM agents (as of 2026-12)

Labels: **[sourced]** = read in a primary source this session (URL given). **[inferred]** = my reasoning from sourced facts. **[unverified]** = from prior knowledge, not re-fetched this session. Research date: 2026-12-01.

## Q1. What fields does a single memory record carry in each system?

### Takeaway
No standard exists. Production systems converge on a small core: text content, scope keys, created/updated timestamps, an embedding, and free-form metadata. Richer fields like temporal validity, provenance and links show up only in graph systems (Graphiti) and a few papers. Confidence, importance and sensitivity are almost never first-class columns. Importance shows up as a computed retrieval score (Generative Agents, MemoryOS heat), not as stored truth.

### Cited Findings

**Graphiti / Zep (bi-temporal knowledge graph), read from code**
- The base `Edge` has `uuid`, `group_id` (described as "partition of the graph", which serves as the tenant/scope key), `source_node_uuid`, `target_node_uuid` and `created_at`. — [graphiti edges.py](https://raw.githubusercontent.com/getzep/graphiti/main/graphiti_core/edges.py) [sourced]
- `EntityEdge` is the "memory fact" unit. It adds `name` (the relation), `fact` (a natural-language statement), `fact_embedding`, `episodes` (the IDs of the source episodes, which is the provenance), `valid_at` (when the fact became true), `invalid_at` (when it stopped being true), `expired_at` (when Graphiti marked the edge invalid, i.e. transaction time), `reference_time`, and `attributes` (a dict whose shape depends on the edge name). The code says that for future-tense plans `valid_at` is the episode's reference time, not the future event date. — [edges.py](https://raw.githubusercontent.com/getzep/graphiti/main/graphiti_core/edges.py) [sourced]
- The base Node has `uuid, name, group_id, labels, created_at`. `EpisodicNode` (the raw input) adds `source, source_description, content, valid_at, entity_edges, episode_metadata`. `EntityNode` adds `name_embedding, summary, attributes`. `CommunityNode` adds `name_embedding, summary`. A newer `SagaNode` holds a running summary across episodes (`first_episode_uuid, last_episode_uuid, last_summarized_at, ...`). The `EpisodeType` values are `message, json, text, fact_triple`. — [graphiti nodes.py](https://raw.githubusercontent.com/getzep/graphiti/main/graphiti_core/nodes.py) [sourced]

**mem0 (flat facts plus an entity side-index), read from code**
- The public `MemoryItem` has `id, memory (text), hash, metadata (dict), score, created_at, updated_at`. — [mem0/configs/base.py](https://github.com/mem0ai/mem0/blob/main/mem0/configs/base.py) [sourced]
- The stored vector payload holds `data` (text), `hash` (md5), `text_lemmatized` (for BM25 hybrid search), `created_at`, `updated_at`, the optional `attributed_to` and `expiration_date`, and the scope keys `user_id / agent_id / run_id` plus `actor_id`. Identity keys passed inside `metadata` are stripped with a warning, so "scope is set by the entity params, not metadata". — [mem0/memory/main.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py) [sourced]
- `MemoryType` enum values: `semantic_memory`, `episodic_memory`, `procedural_memory`. In the OSS code only procedural memory has a special path. — [mem0/configs/enums.py](https://github.com/mem0ai/mem0/blob/main/mem0/configs/enums.py) [sourced]
- An audit `history` table is kept in SQLite: `id, memory_id, old_memory, new_memory, event (ADD/UPDATE/DELETE), created_at, updated_at, is_deleted, actor_id, role`. — [mem0/memory/storage.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/storage.py) [sourced]
- Entities sit in a separate `<collection>_entities` vector collection. Each entity has `linked_memory_ids`. An entity matches an existing one by exact normalized text or by cosine similarity of at least 0.95, and the search is filtered by the same user/agent/run scope. — [mem0 main.py `_upsert_entity`](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py) [sourced]

**Letta / MemGPT (core blocks plus archival passages)**
- The `letta-ai/letta` repo has been reduced to a stub README. The V1 API server is retired to an `archive` branch, and "current source code lives in letta-ai/letta-code". — [letta README](https://github.com/letta-ai/letta) [sourced]
- The archived ORM `Block` (core memory) has `label` ("human", "persona", ...), `value` (text), `limit` (character limit), `description`, `metadata_`, `read_only`, `hidden`, `is_template`, `template_name`, `preserve_on_migration`, `version`, `current_history_entry_id` (a history table), and relationships to agents, identities, groups and tags. — [letta archive orm/block.py](https://github.com/letta-ai/letta/blob/archive/letta/orm/block.py) [sourced]
- The archived `Passage` (archival memory) has `id, text, embedding_config, metadata_, tags`, an organization relation and passage_tags. `SourcePassage` adds `file_name`. — [letta archive orm/passage.py](https://github.com/letta-ai/letta/blob/archive/letta/orm/passage.py) [sourced]
- Letta Code (the current product): "All context (including memory blocks) is tracked via git" (MemFS), with an optional sync to GitHub. It has `/sleeptime` "dreaming" and agents that "rewrite their own memory, skills, prompts". — [letta-code README](https://github.com/letta-ai/letta-code) [sourced]. This is exactly the git-backed, self-evolving pattern the user wants to avoid.

**A-MEM (Zettelkasten notes)**
- A note is m_i = {c_i content, t_i timestamp, K_i keywords, G_i tags, X_i context description, e_i embedding, L_i links}. K, G and X are LLM-generated. The embedding is computed over the concatenation of content, keywords, tags and context. — [A-MEM arXiv 2502.12110](https://arxiv.org/html/2502.12110) [sourced]
- Links are built by taking the top-k=10 neighbors by cosine similarity and having an LLM decide which ones to link. "Memory evolution" has an LLM rewrite each neighbor's context, keywords and tags, and the evolved note replaces the old one. That is opaque mutation with no version kept. — [A-MEM](https://arxiv.org/html/2502.12110) [sourced]

**MemoryOS (hierarchical tiers)**
- STM holds "dialogue pages" (Q, R, timestamp, chain metadata) in a queue of 7. MTM holds "segments" (pages, summary, keywords, embedding, N_visit, L_interaction, R_recency). LPM holds the User Profile (static fields), a User Knowledge Base (facts), User Traits (90 dimensions) and Agent Traits. — [MemoryOS arXiv 2506.06326](https://arxiv.org/html/2506.06326) [sourced]
- Heat = N_visit + L_interaction + exp(−Δt/1e7). The lowest-heat segments are evicted. Segments with heat above 5 are promoted to LPM. The LPM stores are FIFO queues of 100 entries. — [MemoryOS](https://arxiv.org/html/2506.06326) [sourced]

**LangMem**
- Semantic memory comes as either **collections** (individual records, reconciled by delete/invalidate/update/consolidate) or **profiles** (one document per well-scoped schema, updated in place). Episodic memory is a full interaction with its reasoning. Procedural memory is the system prompt refined from feedback. — [LangMem conceptual guide](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/) [sourced]
- Storage is LangGraph `BaseStore` with tuple namespaces such as `("acme_corp", "{user_id}", "code_assistant")`, filled at runtime, plus a key per item. Retrieval is by key, semantic search or metadata filter. "Profiles … are easy to show users for manual editing." — [LangMem guide](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/) [sourced]

**Basic Memory (Markdown-backed entity/observation/relation, read from code)**
- `entity` table: `id, external_id, title, note_type, entity_metadata, content_type, project_id, permalink, file_path, checksum, mtime, size, created_at, updated_at, created_by, last_updated_by` and others. `observation`: `id, project_id, entity_id, content, category, context, tags, duplicate_index`. `relation`: `id, project_id, from_id, to_id, to_name, relation_type, context, generation`. — [basic-memory models/knowledge.py](https://raw.githubusercontent.com/basicmachines-co/basic-memory/main/src/basic_memory/models/knowledge.py) [sourced]. Note `to_name`: a relation can point at an entity that doesn't exist yet (a forward reference). `project_id` is the tenant key.

**Anthropic**
- The Claude API memory tool (`memory_20250818`) is a client-side virtual file tree under `/memories` with the commands `view, create, str_replace, insert, delete, rename`. "The `/memories` path is a prefix that your handler maps onto real storage, such as a per-user directory or keys in a database." It has no metadata schema. The docs advise deleting files "that haven't been accessed in a long time", capping sizes and preventing path traversal. — [memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool) [sourced]
- Claude Code auto memory stores files in `~/.claude/projects/<project>/memory/`. Each file has a frontmatter `type` of `user` (role, expertise, preferences), `feedback` (corrections and confirmed approaches), `project` (ongoing work, deadlines, decisions not derivable from code) or `reference` (pointers to external info). `MEMORY.md` is loaded up to the first 200 lines or 25KB. Claude skips anything derivable from the codebase. — [Claude Code memory docs](https://code.claude.com/docs/en/memory) [sourced]

**OpenAI ChatGPT**
- There are two layers. **Saved memories** are explicit and kept until deleted, separate from chats, and editable under "Manage memories". **Reference chat history** means details "can change over time as ChatGPT updates what's more helpful to remember". The newer system is "a continually updated synthesis of context from your past chats, which may be broader than what can be shown as individual items". Temporary Chat neither reads nor writes memory. — [OpenAI help 8590148](https://help.openai.com/en/articles/8590148-memory-faq), [help 11146739](https://help.openai.com/en/articles/11146739-how-does-reference-saved-memories-work) [sourced, via search snippets; the help pages contradict each other across versions]

**Meta Muse Active Memory**
- Meta's primary post says models are trained to tell "what type of information is temporary versus permanent" and "what is still relevant and what has become stale". It reports 90% vs 76% on its internal "Active Memory Eval" and a "2.4x reduction in forgetting critical information". The post does **not** describe how memory is stored or shown. — [Meta AI Research blog, 2026-11-06](https://research.meta.ai/blog/specialized-models-for-muse-and-metaai) [sourced]
- Secondary sources say users can view and edit a memory file under Assistant > Identity > Memory. — [techbloat guide](https://www.techbloat.com/what-meta-muse-remembers-a-practical-guide-to-wonder-memory-and-deletion.html) [low-quality secondary source, unverified]. The eval's test sets are undisclosed. — [mindstudio](https://www.mindstudio.ai/blog/meta-muse-wonder-launch) [secondary]

### Inferences
- [inferred] A union of fields with evidence behind them, for a Postgres `memory` row: `id`, `profile_id` (tenant; the equivalent of Graphiti `group_id`, mem0 `user_id` and Basic Memory `project_id`), `kind`, `content`, `content_hash`, `embedding`, `source_ref` / provenance (Graphiti `episodes`, mem0 `attributed_to` / `actor_id`), `created_at`, `updated_at`, `valid_from`, `valid_to`, `invalidated_at` (Graphiti's three times), `expires_at` (mem0 `expiration_date`), `tags` / `metadata jsonb`, and an append-only history table (mem0 `history`, Letta `BlockHistory`).
- [inferred] Fields that no surveyed production system stores as first-class columns: confidence, sensitivity/privacy class, importance. If the user wants them, they are design choices without precedent. The 2026 survey only recommends tagging "confidence" and "source attribution (user statement >> agent inference)" (see Q4).
- [inferred] Claude Code's four types (user/feedback/project/reference) are the taxonomy closest to the user's coding-agent use case. They are pragmatic, not cognitive.

### Gaps
- Cognee's DataPoint/graph model was not fetched this session; it is not covered.
- [unverified] Generative Agents (arXiv 2304.03442): each memory-stream object holds a natural-language description, a creation timestamp and a last-access timestamp. Retrieval scores recency (exponential decay), importance (LLM-rated 1–10 at write time) and relevance (embedding). Reflections are higher-level memories that cite the memories they came from. Not re-fetched this session.
- The current letta-code memory schema (the MemFS file layout and block frontmatter) was not read. Only the README claim is sourced.
- Zep Cloud's proprietary schema beyond the open-source Graphiti code is unknown.

## Q2. Flat facts vs knowledge graph vs hierarchical/summary layers: trade-offs and evidence

### Takeaway
The only quantitative head-to-head found is vendor-authored: in the Mem0 paper, flat facts match or beat graph variants on single- and multi-hop questions at roughly half the tokens and latency. The graph variant wins modestly on temporal and open-domain questions. Zep's graph store was over 600k tokens per conversation against about 7k for flat. The 2026 survey has no structural head-to-head and calls hybrid "the production norm".

### Cited Findings
- LOCOMO J scores (single / multi / open / temporal): Mem0 67.1/51.2/72.9/55.5; Mem0g (graph) 65.7/47.2/75.7/58.1; Zep 61.7/41.4/76.6/49.3; LangMem 62.2/47.9/71.1/23.4; OpenAI 63.8/42.9/62.3/21.7; A-Mem (rerun) 39.8/18.9/54.1/49.9. — [Mem0 paper arXiv 2504.19413](https://arxiv.org/html/2504.19413) [sourced; vendor benchmark of its own system]
- Context tokens and p95 total latency: Mem0 1,764 / 1.44s; Mem0g 3,616 / 2.59s; Zep 3,911 / 2.93s; full-context 26,031 / 17.1s, with full-context the best overall J at 72.9%. Store size: Mem0 about 7k tokens per conversation, Mem0g about 14k, Zep over 600k. — [Mem0 paper](https://arxiv.org/html/2504.19413) [sourced]
- In Mem0g, conflicting relationships are "marked invalid rather than physically removed" so the graph can support temporal reasoning. — [Mem0 paper](https://arxiv.org/html/2504.19413) [sourced]
- The 2026 survey says flat vector stores "lose structured relationships", while graph and SQL stores "preserve relational structure" at the cost of upfront schema. Hierarchical paging (MemGPT) risks "memory blindness". There is no head-to-head experiment. — [Memory for Autonomous LLM Agents, arXiv 2603.07670](https://arxiv.org/html/2603.07670) [sourced]
- LangMem's profile/collection split: profiles give quick access to current state and are easy to edit by hand; collections avoid information loss but extraction tuning trades precision against recall. — [LangMem guide](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/) [sourced]
- There is a dedicated 2026 survey on graph-based agent memory (knowledge graphs, temporal graphs, hypergraphs). — [arXiv 2602.05665](https://arxiv.org/pdf/2602.05665) [title only from search; not read]

### Inferences
- [inferred] For a personal, inspectable store, a middle path is well supported: flat fact rows as the editable unit, plus a light `entity` table and a `memory_entity` join (the mem0 entity side-index, Basic Memory relations). A full triple graph puts its truth on edges, which are harder for a human to read and edit. Treat the Mem0 numbers as directional only, because the vendor benchmarked its own system.
- [inferred] Summary and hierarchy layers (MemoryOS heat promotion, A-MEM evolution, ChatGPT synthesis, Letta dreaming) are where opacity comes in. If they are used at all, store them as derived rows that point back to their source rows, so they can be regenerated and are never the only copy.

### Gaps
- No independent (non-vendor) benchmark comparing these structures on the same data was found. The Zep team has publicly disputed Mem0's numbers in the past [unverified; not re-checked this session].

## Q3. How "temporary vs permanent" and "current vs stale" are represented

### Takeaway
Graphiti is the only open system with explicit bi-temporal fields per fact (`valid_at`/`invalid_at` for real-world validity, `created_at`/`expired_at` for system/transaction time). Invalidation there is a soft close, not a delete. mem0 uses an `expiration_date` TTL and destructive UPDATE/DELETE with an audit history. Meta and OpenAI describe temporary-vs-permanent only as model behavior or product tiers, with no published schema.

### Cited Findings
- Graphiti: `valid_at` / `invalid_at` record when the fact was true in the world, and `expired_at` records when the system invalidated it. "Soft deadlines do not count" toward `invalid_at`. — [edges.py](https://raw.githubusercontent.com/getzep/graphiti/main/graphiti_core/edges.py) [sourced]
- mem0: an optional `expiration_date` on add and update, normalized and stored in the payload. UPDATE overwrites text but keeps `created_at`, and the old/new pair goes to `history`. — [mem0 main.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py) [sourced]
- ChatGPT: saved memories persist until the user deletes them. Chat-history-derived details "can change over time" (system-managed). Temporary Chat writes nothing. — [OpenAI help](https://help.openai.com/en/articles/11146739-how-does-reference-saved-memories-work) [sourced]
- Meta Muse: temporary vs permanent and stale vs relevant are learned model capabilities, and the post discloses no storage representation. — [Meta blog](https://research.meta.ai/blog/specialized-models-for-muse-and-metaai) [sourced]
- Claude Code auto memory's `project` type is explicitly for "ongoing work, deadlines, and decisions", the short-lived class, as opposed to the stable `user`/`feedback` classes. It has no TTL field. — [Claude Code memory](https://code.claude.com/docs/en/memory) [sourced]
- MemoryOS ties transience to tiers: the STM FIFO, heat-based eviction in MTM, promotion to LPM. — [MemoryOS](https://arxiv.org/html/2506.06326) [sourced]
- The survey recommends "temporal versioning (prefer the newest record)", contradiction detection that flags conflicts, and periodic consolidation that "retire[s] stale entries". — [arXiv 2603.07670](https://arxiv.org/html/2603.07670) [sourced]

### Inferences
- [inferred] For the user's goals (inspectable, no opaque evolution): model staleness as an explicit, visible state change: `valid_to` / `superseded_by` set by an agent or the user and recorded in history, never a silent rewrite. Postgres `tstzrange` plus an exclusion constraint, or the `temporal_tables` pattern, can enforce one current version per (profile, subject key) [inferred; check the PG version for `WITHOUT OVERLAPS` support (PG18) before relying on it].
- [inferred] "Temporary" means two separate things: a TTL (`expires_at`, as in mem0) for working notes, and validity end (`valid_to`, as in Graphiti) for facts that stopped being true. Don't conflate them.

### Gaps
- Meta's actual memory data model is undisclosed, so its claims can't be checked against a schema.

## Q4. Surveys (2025–2026), taxonomies, and any emerging standard

### Takeaway
Taxonomies have converged in vocabulary (working / episodic / semantic / procedural, plus a write–manage–read loop) but not in schema. No interchange standard for memory records was found. The de-facto shared surfaces are MCP tools and Anthropic's file-shaped memory tool, which standardize operations, not record fields.

### Cited Findings
- arXiv 2603.07670 (Mar 2026) uses three orthogonal axes. Temporal scope is working/episodic/semantic/procedural. Substrate is context text, vector, structured, executable repository, or hybrid ("hybrid stores… the production norm"). Control policy is heuristic, prompted, or learned. It formalizes memory as a write–manage–read loop: M_{t+1} = U(M_t, x_t, a_t, o_t, r_t). The write path should tag "timestamp, source, task label, confidence". — [arXiv 2603.07670](https://arxiv.org/html/2603.07670) [sourced]
- Other 2026 surveys found by title: "Anatomy of Agentic Memory" (taxonomy by structure plus empirical limits) — [arXiv 2602.19320](https://arxiv.org/abs/2602.19320v1); graph-based memory survey — [arXiv 2602.05665](https://arxiv.org/pdf/2602.05665); a neuroscience-to-agents survey (late 2025) — [arXiv 2512.23343](https://arxiv.org/html/2512.23343v1) [titles and abstracts via search only; not read in full]
- mem0's semantic/episodic/procedural enum and LangMem's identical three-way split show the cognitive taxonomy reaching code. — [mem0 enums.py](https://github.com/mem0ai/mem0/blob/main/mem0/configs/enums.py), [LangMem](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/) [sourced]

### Inferences
- [inferred] Scoping is the closest thing to consensus: every system has a partition key (Graphiti `group_id`, mem0 `user_id`/`agent_id`/`run_id`, Letta organization plus agent/identity, LangMem tuple namespaces, Basic Memory `project_id`). This maps directly onto the user's `profile` tenant key. mem0's rule that "identity can't be set via metadata" is a useful fail-closed precedent for MCP writes.
- [inferred] For an MCP-fronted Postgres store, a provenance column recording which agent wrote the row (claude / codex / agy, as in mem0 `actor_id`) plus the source session is cheap and has precedent. Without it, multiple agents writing to one store can't be audited.

### Gaps
- No W3C/IETF-style or cross-vendor memory record standard was found. A search for MCP memory schema conventions was not done this session.
- The full text of the 2602.19320 and 2602.05665 surveys was not read, so their specific record-field recommendations are unknown.
