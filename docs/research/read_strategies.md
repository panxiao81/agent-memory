# Read and retrieval strategies for long-term agent memory (as of Dec 2026)

Labels: **[sourced]** = read at the linked URL during this research (2026-12-01). **[inferred]** = my reasoning from sourced facts. **[unverified]** = from prior knowledge, not re-read this session. All vendor numbers are self-reported unless stated otherwise.

## 1. What to load every session vs retrieve on demand (core/profile memory)

### Takeaway
Production systems keep the always-loaded part small and index-like: a few KB to about 25 KB. Details are fetched on demand. Claude Code caps its index at 200 lines/25 KB, and Letta blocks are per-block character-limited. The evidence that bulk preloading hurts comes from docs and design guidance, not from controlled experiments: "longer files consume more context and reduce adherence."

### Cited Findings
- Claude Code auto memory: "the first 200 lines or 25KB of `MEMORY.md`, whichever comes first, load at session start." MEMORY.md is an "index, one line per memory," and topic files are *not* loaded at startup; "Claude reads them on demand using its standard file tools." When the index nears the limit, Claude Code reminds Claude to "keep one line per entry, move detail into topic files, and merge or drop stale entries." Anything past the limit "is dropped on the next load." [sourced] — [Claude Code memory docs](https://code.claude.com/docs/en/memory)
- Claude Code CLAUDE.md guidance: "target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce adherence." `@imports` "don't reduce its context cost." Path-scoped rules and skills load only when relevant. [sourced] — [Claude Code memory docs](https://code.claude.com/docs/en/memory)
- Letta memory blocks (core memory) are "always visible - no retrieval needed," prepended to the prompt in an XML-like format. Each block has `label`, `description`, `value`, and a `limit` in characters. The doc examples use 4000–6000 chars. Blocks can be **shared across agents** and marked `read_only`. Agents edit them via built-in memory tools, guided by the block `description`. Direct value set = full replace, last write wins. [sourced] — [Letta memory blocks](https://docs.letta.com/guides/agents/memory-blocks)
- Letta default block limit: older docs say 2,000 chars for human/persona blocks, and the API reference says 5000 by default. The sources are inconsistent, so the default depends on version. [sourced via search snippets, not page-verified] — [Letta docs](https://docs.letta.com/guides/core-concepts/memory/memory-blocks/index.md), [Letta API blocks](https://docs.letta.com/api/resources/agents/subresources/blocks)
- ChatGPT has two sources: "saved memories" (explicit, always available) and "reference chat history" (insights gathered from past chats, "not stored as a complete record"). OpenAI tells users to "use saved memories for anything you want it to always remember." Temporary chats neither read nor write memory. [sourced via search snippets of help center] — [OpenAI help: reference saved memories](https://help.openai.com/en/articles/11146739-how-does-reference-saved-memories-work), [Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq)
- OpenAI does not publish a size cap for saved memories. [gap, see below]

### Inferences
- [inferred] The pattern that converges across Claude Code, Letta and ChatGPT has two tiers. (a) A small always-loaded tier holds identity/profile, standing preferences and an *index/pointers* of what exists. (b) A larger tier is reached through a tool or file read. For a CLI-agent MCP setup, the session-start hook should inject roughly ≤2–6 KB per profile: profile facts, active preferences/rules, and a one-line-per-topic index. The agent should pull the rest via an MCP `search` tool.
- [inferred] Letta's per-block `description` and `read_only` flag, plus shared blocks, map naturally onto multi-tenant rows. Possible schema: profile_id, block label, description, value, limit, read_only.

### Gaps
- No controlled benchmark found that varies the *size of the always-loaded core* and measures recall/adherence. The "reduce adherence" claim is Anthropic guidance, not a published experiment.
- ChatGPT's saved-memory capacity and how "chat history" is selected/injected are not documented publicly in detail.

## 2. Which retrieval methods work best

### Takeaway
The strongest recent independent evidence (Oct 2026) says **naive retrieval over raw history is a very strong baseline**: dense or hybrid search, optionally two-round or reranked. Many elaborate memory systems (graph, hierarchical, trained-policy) score *below* it. Systems that beat it do so by combining raw-chunk retrieval with extracted facts, or by letting the agent search iteratively. Hybrid scoring (dense + BM25 + entity) is the common denominator of current top vendor systems.

### Cited Findings
- **Memory Tax (UIUC/Tsinghua et al., arXiv 2610.34073, 25 Oct 2026):** The study ran 11 open-source memory systems (A-Mem, MemOS, SimpleMem, MemoryOS, LightMem, OpenViking, HippoRAG2, MAGMA, PlugMem, Mem-T, Memory-R2) on 3 backbones, with retrieval budgets aligned. On LongMemEval-s with GPT-5.6-luna: Full Context 84.0, RAG 1-round 82.0, **RAG 2-round 90.0**, Gold Context 92.8. All memory systems scored 63.0–84.0, i.e., 6–27 points below RAG-2rd. With Qwen3.6-27B: RAG-2rd 81.4 vs memory systems 58.8–79.4. "Many dedicated memory systems underperform naive RAG in many cases, indicating a negative net value." Causes: information loss at construction, for example OpenViking had no memory unit for 38% of sampled facts and SimpleMem partially lost 27.6%. Another cause is reduced accessibility, where evidence is "fragmented across multiple memory units, diluted ... or rephrased," and lower query–evidence similarity. Memory systems were also more backbone-sensitive. [sourced] — [arXiv 2610.34073](https://arxiv.org/abs/2610.34073)
  - Caveats: academic authors, not a vendor. Mem0/Zep/Letta *commercial* systems were not in the table. The judge was Qwen3.6-27B. Only 20%/10% subsets were used for PersonaMem-v2/MINT-Eval.
  - Their proposed fix: "retrieve from source history alongside normal memory retrieval and jointly rerank them before QA," a "lightweight path back to the source history," which gave "consistent improvements" (Table 4). [sourced] — same.
  - Benchmark headroom: an "IDF-keyword" lexical baseline gets >50% on some benchmarks and RAG-Hybrid gets ~70%. RAG-Hybrid with Qwen3.6-27B scored LongMemEval-s 77.6, LoCoMo 75.3, MemoryAgentBench 64.8, LongMemEval-m 64.4, MINT-Eval 28.6. [sourced] — same.
- **"Is Complex Agentic Memory Always Needed? Naive RAG Is Stronger Than We Thought" (arXiv 2610.30755, 22 Oct 2026):** Raw-RAG (dense retrieval + reranking over raw history) "ranks first ... in 6 of 7 benchmark-model settings" on LoCoMo, LongMemEval, MEME and MemoryAgentBench, beating the best agentic memory system by 0.13–5.53 points. "Even with full access to transformed memory stores, systems trail raw evidence." [sourced, abstract only] — [arXiv 2610.30755](https://arxiv.org/abs/2610.30755)
- **Redis Agent Memory Benchmark report (21 Sep 2026; vendor, but it reproduces competitors on a common GPT-4o backbone and the official GPT-4o judge, LongMemEval-s 500 Q):**
  - "Remis" is hybrid chunk RAG: topic-shift chunking, then dense + BM25 fused as 0.7·cosine + 0.3·BM25, with neighbor-chunk expansion and no LLM at ingest. It scored 83.4%.
  - "Instruct" is LLM fact extraction with create/update/delete.
  - **Both combined in one labeled context block ("Conversation excerpts" + "Extracted memories"), with no router and no reranker: 86.5%**, the top reproduced result. The combination "matches or beats both on every type," and verbatim assistant recall went from 72% to 100%.
  - Plain RAG k=20 scored 61.5%.
  - [sourced] — [Redis report](https://redis.io/agent-memory-benchmark-report/)
- **Mem0 new algorithm (Apr 2026, updated Sep 2026; vendor self-report on its managed platform):** It runs semantic similarity, keyword matching (with verb-form normalization) and entity matching in parallel, then fuses by rank. Extraction is a single-pass ADD-only LLM call with no UPDATE/DELETE. [sourced] — [Mem0 blog](https://mem0.ai/blog/mem0-the-token-efficient-memory-algorithm)
- **Agentic/iterative search (Letta, Aug 2025, vendor):** The full LoCoMo history went into one file, and a GPT-4o-mini agent got `grep`, `search_files`, `open`, `close`. It was forced to search until it answered and reached **74.0%**, vs Mem0's reported best graph variant 68.5%. Letta's argument is that agents rewrite queries and search repeatedly ("Calvin motivation setbacks"), and that "whether an agent will be able to effectively use a retrieval tool" matters more than the mechanism. Agents use familiar filesystem tools more reliably due to coding post-training. [sourced] — [Letta blog](https://www.letta.com/blog/benchmarking-ai-agent-memory)
- Two-round retrieval adds 4–8 points over one-round in the Memory Tax table, for example 82.0 → 90.0 on LongMemEval-s with GPT-5.6-luna. That is the cheapest form of iterative/agentic retrieval. [sourced] — [arXiv 2610.34073](https://arxiv.org/abs/2610.34073)
- MemoryAgentBench (arXiv 2507.05257) covers four competencies: accurate retrieval, test-time learning, long-range understanding, and conflict resolution/selective forgetting. Per community/dataset-card summaries, RAG (even BM25) is strong on accurate retrieval, raising K from 2 to 10 lifts BM25 from 49.5% to 61%, and RAG and memory agents are weak on long-range understanding (whole-document) and conflict resolution (~60% single-hop with GPT-4o). [sourced via search snippets; numbers not verified against the paper] — [MemoryAgentBench](https://arxiv.org/html/2507.05257v3), [HF dataset card](https://huggingface.co/datasets/Robin076/MemoryAgentBench/blob/main/README.md)
- Generative Agents (Park et al. 2023) retrieval score = weighted sum of recency (exponential decay), importance (LLM-rated 1–10) and relevance (embedding cosine). [unverified this session; the abstract does not state the formula] — [arXiv 2304.03442](https://arxiv.org/abs/2304.03442)
- Zep/Graphiti: Zep's corrected LoCoMo score is 75.14% (see §3). Redis lists Zep/Graphiti at 71.2% on LongMemEval with gpt-4o, reported rather than reproduced. Graphiti combines semantic, BM25 and graph-traversal search over a temporal knowledge graph with validity intervals. [score sourced from Redis/Zep pages; the method description is unverified] — [Redis report](https://redis.io/agent-memory-benchmark-report/), [Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)
- Graph-based systems in the independent Memory Tax study (HippoRAG2, MAGMA, PlugMem) did not beat RAG-2rd on LongMemEval-s (−3 to −20 points). [sourced] — [arXiv 2610.34073](https://arxiv.org/abs/2610.34073)

### Inferences
- [inferred] For a Postgres store, the evidence-backed default is **hybrid retrieval: pgvector cosine + Postgres full-text/BM25-style rank, fused by weighted sum or RRF, plus an entity/tag filter**. That covers what Mem0, Redis and Memory Tax's RAG-Hybrid have in common. Retrieval should return *both* extracted facts and pointers or snippets of the raw source episode, following the Redis combined result and the Memory Tax "path back to source." Never discard raw history in favor of only distilled facts.
- [inferred] Temporal validity (valid_from/valid_to, superseded_by) matters for knowledge-update questions, a category LoCoMo never tested. It is cheap to add as a SQL filter. No independent number isolates its benefit.
- [inferred] Rerankers help (Raw-RAG used dense + rerank), but Redis reached its top score without one. Treat a reranker as an optional second stage to measure, not a requirement.
- [inferred] Graph traversal has no independent evidence of net benefit for personal-assistant QA in 2026. Defer it unless multi-hop entity questions dominate real usage.

### Gaps
- No independent head-to-head of vector-only vs BM25-only vs hybrid on the *same* memory store with the *same* reader was found. Redis gives no per-component ablation, and the Memory Tax appendix (Table 8, ablations) was not fully read.
- Recency/importance weighting (Generative Agents style) has no 2026 benchmark evidence in the sources read.
- Query rewriting is supported only by Letta's anecdote and the 2-round RAG gains, with no isolated ablation.

## 3. Benchmarks, reported scores, and disputes

### Takeaway
Headline scores (90%+ on LoCoMo/LongMemEval) are mostly self-reported with different backbones, judges and configs, and they reproduce poorly. Redis found reproduced results differing by +3 to −28 points. LoCoMo is short (16–26K tokens, so full context fits) and untested on knowledge updates. LongMemEval-s is "retrieval-friendly" with limited headroom. BEAM (1M/10M tokens) and LongMemEval-V2 are the harder successors.

### Cited Findings
- **Mem0 paper (Apr 2025)** claims a 26% relative LLM-judge improvement over OpenAI memory, "91% lower p95 latency" and ">90% token cost" savings vs full context on LoCoMo. [sourced, abstract] — [arXiv 2504.19413](https://arxiv.org/abs/2504.19413)
- **Zep rebuttal (6 May 2025)** says Mem0 misconfigured Zep: both speakers were assigned the user role, timestamps were placed in text instead of `created_at`, and searches ran sequentially. Corrected Zep LoCoMo J = **75.14% ± 0.17** vs Mem0's reported 65.99%. Mem0 Graph 68.44, Mem0 Base 66.88, **GPT-4o-mini full context 72.90**. p95 search latency: Zep 0.632 s, Mem0 Graph 0.657 s, Mem0 Base 0.200 s. LoCoMo critiques: conversations of only 16K–26K tokens, so full context beats memory, no knowledge-update questions, an unusable category 5, BLIP caption errors, wrong speaker attributions, and ambiguous questions. [sourced] — [Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)
- Counter-dispute: Zep's earlier 84% LoCoMo claim was challenged in a GitHub issue reportedly filed by Mem0's CTO. The allegation is that adversarial category 5 was dropped from the denominator while its correct answers stayed in the numerator, and a re-run gave 58.44%. [sourced via secondary/aggregator snippets only, primary issue not read] — [Atlan summary](https://atlan.com/know/zep-vs-mem0/), [DEV: claimed vs observed](https://dev.to/gaurav_dadhich/the-state-of-ai-memory-in-2026-claimed-vs-observed-1n94)
- **Mem0 2026 self-report:**
  - LoCoMo 71.4 → **92.5**, with a mean of 6,956 tokens/query.
  - LongMemEval 67.8 → **94.4**, with a mean of 6,787 tokens/query.
  - BEAM 1M **64.1** and BEAM 10M **48.6**. On BEAM 10M, temporal reasoning drops to 16.3 and multi-session reasoning to 26.1.
  - Caveats: the scores come from the managed platform with "proprietary optimizations" that the OSS SDK may not match. Backbone and judge are not stated, with a ±1 point judge CI. Full context is cited only as "25,000+ tokens per query," not measured.
  - Mirrors list different numbers (91.6/94.8/93.4).
  - [sourced] — [Mem0 blog](https://mem0.ai/blog/mem0-the-token-efficient-memory-algorithm), [Mem0 research](https://mem0.ai/research-3)
- **Redis reproduction table** (GPT-4o reader, official judge, LongMemEval-s):

  | System | Reported (%) | Reproduced (%) |
  |---|---|---|
  | OMEGA (GPT-4.1) | 95.4 | not reproduced |
  | PwC Chronos | 92.6 | not reproduced |
  | Oracle | 93.8 | 86.0 (gpt-5.5) / 78.1 (gpt-4o) |
  | Mastra Observational Memory | 84.2 | 84.2 |
  | Emergence-fast | 82.4 | 81.3 |
  | Supermemory | 81.6 | not reproduced |
  | AWS AgentCore | 73.6 | 77.0 |
  | Zep/Graphiti | 71.2 | not reproduced |
  | Google Vertex Memory Bank | ~70 | **42.4** |
  | Mem0 (older) | 49.0 | not reproduced |

  Vertex's shortfall was attributed to an extractor that keeps stable persona facts and misses "one-off details, counts, and dates." Redis's own conclusion is to measure under your own conditions. Some table cells on the page appear corrupted. [sourced] — [Redis report](https://redis.io/agent-memory-benchmark-report/)
- Letta's filesystem agent scored 74.0% on LoCoMo with GPT-4o-mini, and Letta says "current memory benchmarks may not be very meaningful." [sourced] — [Letta blog](https://www.letta.com/blog/benchmarking-ai-agent-memory)
- Memory Tax: LongMemEval is "relatively retrieval-friendly," so naive RAG solves most queries and benchmarks leave "limited headroom for heavy memory." The authors recommend always reporting a naive-RAG baseline. [sourced] — [arXiv 2610.34073](https://arxiv.org/abs/2610.34073)
- Other 2026 self-reported claims: Agent Zero Memory reports 95.60% on LongMemEval, Mastra 94.87, Hindsight 91.40. Maximem Synap reports 92.0%, with multi-session reasoning at 75.2. None were independently reproduced. [sourced via search snippets] — [Agent Zero Memory arXiv 2608.29606](https://arxiv.org/pdf/2608.29606)
- LongMemEval-V2 (2605.12493) extends the evaluation to web-agent "experienced colleague" settings. "Can Agent Memory Systems Track Evolving State?" (2608.19652, StateMem) reports Mem0 at 0.566/0.594 vs StateMem 0.580/0.656 under a shared setup. [sourced via search snippets only] — [LongMemEval-V2](https://arxiv.org/pdf/2605.12493), [StateMem](https://arxiv.org/pdf/2608.19652)
- Independent commentary calls AI memory "the most-benchmarked, least-reproduced category." [sourced, opinion piece] — [DEV](https://dev.to/gaurav_dadhich/the-state-of-ai-memory-in-2026-claimed-vs-observed-1n94)

### Inferences
- [inferred] Treat any vendor score as an upper bound for its own config. Mastra OM, Emergence and AgentCore reproduced within a few points, Oracle lost 8, and Vertex lost 28.
- [inferred] Full-context baselines are competitive whenever history fits in the window: 72.9 vs 68.4 on LoCoMo per Zep, and 84.0 on LongMemEval-s with GPT-5.6 per Memory Tax. They lose at scale, as the BEAM 10M numbers show even for Mem0. A personal agent memory across years of CLI sessions will exceed any window, so retrieval is needed, but benchmarks below ~100K tokens say little about that regime.
- [inferred] The user should build a small private eval from their own sessions, with a naive hybrid-RAG baseline, before adding extraction, graph or rerank layers. This follows the Memory Tax and Redis recommendations.

### Gaps
- No independent 2026 reproduction of Mem0's 92.5/94.4 was found. Redis lists only an older Mem0 49.0 (reported), and the Memory Tax study did not include Mem0/Zep/Letta.
- No independent full-paper read of the MemoryAgentBench or BEAM per-system tables was done.
- The primary GitHub issue for the Zep 84% → 58.44% dispute was not read.

## 4. Push (auto-inject) vs pull (agent calls a search tool)

### Takeaway
Shipping products use **both**: push a small fixed core every session (Claude Code MEMORY.md, Letta blocks, ChatGPT saved memories) and pull details on demand through tools. Evidence favoring pull comes from Letta's agentic-search result and the 2-round RAG gains. The main risk of pull is that the agent never calls the tool. No controlled push-vs-pull experiment was found.

### Cited Findings
- Claude Code pushes the MEMORY.md index (≤200 lines/25 KB) at start and *pulls* topic files with ordinary Read tools "when it needs the information." Skills and path-scoped rules are loaded lazily to save context. [sourced] — [Claude Code memory docs](https://code.claude.com/docs/en/memory)
- Letta pushes core memory blocks every turn ("no retrieval needed") and leaves the rest to tools. Agent tool use is shaped by block descriptions. [sourced] — [Letta memory blocks](https://docs.letta.com/guides/agents/memory-blocks)
- Pull with iteration is strong. Letta's agent beat Mem0's single-shot retrieval (74.0 vs 68.5) but needed **tool rules forcing it to search before answering**. That implies unforced agents may skip retrieval. [sourced, with the implication inferred] — [Letta blog](https://www.letta.com/blog/benchmarking-ai-agent-memory)
- Push-style single-call retrieval (Redis Remis+Instruct: one retrieval, one answer call, no router) achieved the top reproduced LongMemEval score at 1.78 s query latency. [sourced] — [Redis report](https://redis.io/agent-memory-benchmark-report/)

### Inferences
- [inferred] For CLI agents behind MCP, a hybrid works:
  1. A **SessionStart push** of profile core + index, a few KB.
  2. Optionally a **per-prompt push** of the top-k hybrid hits above a score threshold, which avoids relying on the model to remember to call the tool but costs tokens on every prompt.
  3. A **pull** `memory_search` tool for iterative or reformulated queries.

  Claude Code supports both hooks (SessionStart/UserPromptSubmit). Codex/agy hook support differs and should be checked separately.
- [inferred] Pull alone risks silent misses. Mitigate with tool descriptions that state when to search, with the pushed index listing topics so the model knows something exists, or with forced-search rules like Letta's.

### Gaps
- No published A/B of per-prompt auto-injection vs tool-call retrieval on accuracy or token cost was found.

## 5. Token and latency costs

### Takeaway
Retrieval-based memory typically puts about 2–7K tokens per query in context. Full context is 25K+ on these benchmarks and grows without bound in real use. Query latency for retrieval services is about 0.2–4.6 s. Ingest-time LLM extraction is the expensive part, from minutes per example down to none for pure RAG.

### Cited Findings
- Mem0 2026: ~6.7–7.0K tokens/query at top-200, with a top-50 cut at ~1.7K tokens on its research page. Full context is stated as 25K+. [sourced] — [Mem0 blog](https://mem0.ai/blog/mem0-the-token-efficient-memory-algorithm), [Mem0 research](https://mem0.ai/research-3)
- Redis costs at about 5 queries per session:

  | System | Ingest | Query latency | Cost per session |
  |---|---|---|---|
  | Remis+Instruct | 247.8 s per example | 1.78 s | $0.070 |
  | Remis (hybrid RAG only, no LLM) | 1.4 s per session | 3.5 s | $0.107 |
  | Mastra OM | 187.8 s | 4.12 s | $0.365 |
  | Emergence | 8.78 s | 4.6 s | $0.249 |
  | AgentCore | server-side | 1.99 s | $0.023 |
  | Vertex | 937.5 s | 1.35 s | $0.020 |

  "Query cost dominates total cost." [sourced] — [Redis report](https://redis.io/agent-memory-benchmark-report/)
- p95 search latency per Zep: Zep 0.632 s, Mem0 Graph 0.657 s, Mem0 Base 0.200 s. [sourced] — [Zep blog](https://www.getzep.com/blog/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/)
- Memory Tax: many memory systems underperform RAG "despite substantially higher costs." Its Figure 1 plots accuracy vs token cost, and numbers were not extracted. [sourced] — [arXiv 2610.34073](https://arxiv.org/abs/2610.34073)
- Claude Code: "Longer files consume more context," and imports don't reduce cost. [sourced] — [Claude Code memory docs](https://code.claude.com/docs/en/memory)

### Inferences
- [inferred] For a Postgres+MCP setup, pgvector + full-text in a single SQL query should run in tens of milliseconds at personal scale, so the reader LLM's tokens dominate cost. Budget about 1–3K tokens for pushed context and about 2–7K per pulled search result set.
- [inferred] Adding LLM extraction at write time is the main cost lever. Redis shows it adds about 3 points over hybrid RAG (83.4 → 86.5) at high ingest cost, so it can be deferred or done asynchronously.

### Gaps
- No measured token cost of the Claude Code / ChatGPT injected memory in typical use.
- Per-system token numbers from the Memory Tax Figure 1 were not extracted.
