# Write policies for long-term memory in LLM agents (as of Dec 2026)

Scope: how systems decide what to write, update, consolidate, forget, and review, for a multi-tenant (profile = tenant key) PostgreSQL + MCP memory used by several CLI agents. Labels: **sourced** (URL inline), **inferred** (my reasoning from sourced facts), **guessed** (no source). Fetch failures are listed under Gaps.

## 1. Extraction: when is memory written, and how noisy is each trigger?

### Takeaway
Production systems use three write triggers, often combined: (a) an agent tool call made during the task (Claude memory tool, ChatGPT "remember", Letta self-editing), (b) background extraction after or between turns (mem0, Zep/Graphiti, OpenClaw/Letta "dreaming"), (c) an explicit user command. The best poisoning study we have shows that the more permissive the write policy, the higher the attack success. Nobody publishes clean precision/noise numbers per trigger type.

### Cited Findings
- **Agent-initiated (Claude memory tool):** the tool runs client-side. Claude requests file operations (`view`, `create`, `str_replace`, `insert`, `delete`, `rename`) under `/memories`, and the application executes them against storage it chooses, such as "keys in a database". When the tool is enabled the API injects this system prompt: "ALWAYS VIEW YOUR MEMORY DIRECTORY BEFORE DOING ANYTHING ELSE… record status / progress / thoughts etc in your memory". Anthropic recommends scoping prompts ("Only write down information relevant to <topic>") and adding a "keep organized / do not create new files unless necessary" instruction if memory gets cluttered. — [Claude memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool) (sourced)
- **Claude memory tool, sensitive data:** "Claude usually refuses to write sensitive information to memory files. For stronger guarantees, add validation that strips sensitive data before your handler writes the file." — [Claude memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool) (sourced)
- **Background extraction (mem0):** for each new message pair, an LLM uses a rolling conversation summary plus recent messages to extract candidate "salient facts". An update phase then decides what to do with each candidate (see §2). — [Mem0 paper, arXiv 2504.19413](https://arxiv.org/html/2504.19413v1) (sourced)
- **Background extraction (Zep/Graphiti):** episodes are ingested, and entities and fact-edges are extracted and deduplicated by an LLM after embedding and full-text candidate retrieval. — [Zep paper, arXiv 2501.13956](https://arxiv.org/html/2501.13956v1) (sourced)
- **ChatGPT:** two layers. "Saved memories" come from explicit requests or are saved automatically "where that behavior is available". "Reference chat history" is derived from past chats, and its contents "can change as ChatGPT updates what it finds useful". Temporary chats neither create nor update memories. — [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq) (sourced)
- **Claude.ai consumer memory:** off by default. It is organized by Topics in Settings > Memory and can be viewed and edited. Each project has a separate memory space. Incognito chats are not saved to memory, and a reset is permanent. — [Claude support: What is memory](https://support.claude.com/en/articles/11817273-what-is-memory-and-how-does-claude-use-it), [Anthropic news](https://www.anthropic.com/news/memory) (sourced)
- **Write channels taxonomy (2026):** C1 explicit instruction-executed write; C2 system-prompt-driven write (the agent judges relevance); C3 compaction-driven write (triggered when context or session limits are hit); C4 experience-to-procedure write (task becomes a skill). Listed vulnerabilities include V-P1 "under-specified write policy", V-P2 "compaction without source filtering", V-S1 "no write-path validation" and V-S5 "self-improvement as amplification". — [From Untrusted Input to Trusted Memory, arXiv 2606.04329](https://arxiv.org/html/2606.04329) (sourced)
- **Measured: policy permissiveness drives poisoning.** On MPBench, OpenClaw averaged 34.25% attack success rate (ASR) and HERMES averaged 66.67%. The authors attribute HERMES's higher rate to "a more permissive write policy, a lower compaction threshold, and automatic memory injection into the system prompt at session start". Compaction-driven poisoning reached 85.17% ASR on HERMES. — [arXiv 2606.04329](https://arxiv.org/html/2606.04329) (sourced)
- **Mem0 v3 change:** a DeepWiki summary says the newer add pipeline dropped automated UPDATE/DELETE during add, so those events come mainly from explicit calls. — [DeepWiki mem0 memory operations](https://deepwiki.com/mem0ai/mem0/3.3-memory-operations) (sourced, third-party, **unverified** against official docs)

### Inferences
- Compaction-time writes (C3) and "the agent decides what's relevant" writes (C2) have the weakest provenance. They are the highest-risk channels, and they are the ones a background extractor uses. (inferred from 2606.04329)
- For the user's design, a reasonable default is: an explicit user command or an agent tool call auto-applies at high trust. Background extraction writes to a *proposed* state, not to active memory. (inferred)
- The Claude memory tool is a file-CRUD interface with no built-in semantics for conflict, provenance or review. All write policy lives in the handler, which here is the MCP server. (inferred from the docs)

### Gaps
- No primary source gives precision/recall of extracted memories (noise rate) for agent-tool versus background extraction. Mem0/Zep report downstream QA accuracy only.
- LangMem's conceptual guide ("hot path" vs "background" memory formation) could not be fetched (two attempts failed). Its trade-off claims are unsourced here.

## 2. Update and conflict resolution

### Takeaway
There are two families. **Destructive LLM-decided ops** (mem0 ADD/UPDATE/DELETE/NOOP, A-MEM in-place "evolution", Letta/Claude self-editing) are cheap and compact but lose history. **Non-destructive temporal invalidation** (Graphiti's bi-temporal edges, Mem0g's "mark invalid") keeps the old fact with timestamps. For reviewable, reversible memory, invalidation plus an append-only history is the established pattern.

### Cited Findings
- **mem0 update phase:** for each candidate fact, similar memories are retrieved and an LLM, through a tool call, picks ADD (new), UPDATE (augment), DELETE (contradicted) or NOOP. — [Mem0 paper](https://arxiv.org/html/2504.19413v1) (sourced)
- **Mem0g (graph variant):** a conflict detector flags conflicting relationships, and an LLM resolver marks obsolete ones "as invalid rather than physically removing them" to keep temporal reasoning possible. — [Mem0 paper](https://arxiv.org/html/2504.19413v1) (sourced)
- **mem0 LOCOMO, measured (LLM-as-judge J):** full-context 72.90%, Mem0g 68.44%, Mem0 66.88%, Zep 65.99%, LangMem 58.10%, OpenAI 52.90%. p95 latency: Mem0 1.44s, Mem0g 2.59s, Zep 2.93s, full-context 17.1s, LangMem 60.4s. Memory footprint per conversation: Mem0 about 7k tokens, Mem0g about 14k, Zep over 600k. These are vendor-authored numbers. — [Mem0 paper](https://arxiv.org/html/2504.19413v1) (sourced; vendor benchmark)
- **Graphiti/Zep bi-temporal model:** each edge has t_valid/t_invalid (event timeline) and t'_created/t'_expired (ingestion timeline). When an LLM finds a temporally overlapping contradiction, the old edge's t_invalid is set to the new edge's t_valid. Graphiti "consistently prioritizes new information". Edge dedup is restricted to edges between the same entity pair. — [Zep paper](https://arxiv.org/html/2501.13956v1) (sourced)
- **Zep measured:** on LongMemEval with gpt-4o, Zep scored 71.2% versus full-context 60.2%, with latency 2.58s versus 28.9s and about 1.6k versus 115k context tokens. Zep *declined* on single-session-assistant questions (−9.06% / −17.7%). DMR gains were described as marginal (94.8% vs MemGPT 93.4%). — [Zep paper](https://arxiv.org/html/2501.13956v1) (sourced; vendor benchmark)
- **A-MEM memory evolution:** for each neighbor of a new note, an LLM produces an evolved version that "replaces the original memory", rewriting its context, keywords and tags in place. No versioning or rollback is described. "Merge"/"prune" actions appear in the prompt but are not defined in the method. Results are single-run with no error bars. — [A-MEM, arXiv 2502.12110](https://arxiv.org/html/2502.12110) (sourced)
- **mem0 expiration:** `expiration_date` hides a memory after the date without deleting it. The default is no expiry, and `null` makes a memory permanent again. — [mem0 docs: expiration date](https://docs.mem0.ai/platform/features/expiration-date) (sourced)
- **mem0 history:** every ADD/UPDATE/DELETE writes a history record with an event field. — [DeepWiki mem0 history/audit](https://deepwiki.com/mem0ai/mem0/5.4-history-and-audit-trails) (sourced, third-party; official endpoint not confirmed)

### Reported failure modes
- **Wrong overwrite or last-writer-wins:** Graphiti's policy of always preferring new information means a wrong new fact silently invalidates a correct old one. Mem0's DELETE removes the contradicted memory. (inferred from the sourced policies above)
- **Drift by rewriting:** A-MEM's in-place evolution can propagate a single LLM error to neighbors, and the authors note that different LLMs produce different descriptions and links. — [A-MEM](https://arxiv.org/html/2502.12110) (sourced limitation; drift itself inferred)
- **Memory poisoning:** see §5.
- **Duplicates:** all systems dedupe with embedding plus LLM judgment (Graphiti entity dedup uses 1024-d cosine plus full-text plus LLM) — [Zep paper](https://arxiv.org/html/2501.13956v1). I found no measured duplicate rate. (gap)

### Inferences
- For PostgreSQL, the Graphiti model maps directly to columns: `valid_from`, `valid_to`, `recorded_at`, `superseded_at`, `superseded_by`. "Update" becomes insert-new plus invalidate-old, never an UPDATE in place. This gives diffs and undo for free. (inferred)
- Resolving conflicts by recency alone is unsafe for user-stated preferences. Prefer source rank first (user explicit > agent tool > background extraction), then recency. (inferred)

### Gaps
- Letta core-memory self-editing docs were not fetched directly. The Letta docs page fetched describes Letta Code "dreaming" with git-backed MemFS (§3). Older MemGPT-style `core_memory_replace` behavior is not re-verified here.
- No independent, non-vendor benchmark comparing mem0, Zep and Letta was found in this pass. The LOCOMO and LongMemEval numbers above are each vendor's own.

## 3. Consolidation and forgetting

### Takeaway
"Dreaming" or sleep-time consolidation is now mainstream (Letta, OpenClaw). The good implementations gate promotion with thresholds and provenance filters, snapshot before rewriting, and fall back to append-only when validation fails. Forgetting is mostly expiry or hiding (soft) plus user-initiated delete. Vendors keep deleted-memory logs for up to 30 days.

### Cited Findings
- **Sleep-time compute paper:** precomputing before queries arrive cut test-time compute about 5x at equal accuracy, raised accuracy by up to 13% (Stateful GSM-Symbolic) and 18% (Stateful AIME), and lowered cost per query 2.5x when amortized over related queries. Gains correlate with how predictable the queries are. — [Lin et al., arXiv 2504.13171](https://arxiv.org/abs/2504.13171) (sourced; abstract only)
- **Letta "dreaming" (current docs):** background subagents review recent conversations and extract lessons, triggered after N completed steps or on compaction. Memory is a git-backed filesystem (MemFS), so changes are committed and tracked, and the workflow backs up the repo before large reorganizations. The optional "Agent reviews before applying" setting uses a second background conversation to review proposed updates, which costs extra tokens and **does not ask the human**. — [Letta docs: sleeptime](https://docs.letta.com/guides/agents/architectures/sleeptime) (sourced)
- **OpenClaw dreaming (memory-core):** enabled by default and run by a daily cron (`0 3 * * *`). Three phases: Light (sort and dedupe) and REM (themes and reflections) never write `MEMORY.md`. Only Deep promotes. Deep ranking weights: relevance 0.30, frequency 0.24, query diversity 0.15, recency 0.15, multi-day consolidation 0.10, conceptual richness 0.06. Candidates must pass `minScore`, `minRecallCount` and `minUniqueQueries` together. — [OpenClaw docs: dreaming](https://docs.openclaw.ai/concepts/dreaming) (sourced)
- **OpenClaw model-driven consolidation safeguards:** candidates with `untrusted` or `system` provenance are removed before the prompt is built. The model returns only add, merge or supersede *decisions*, not prose. A rewrite is accepted only if it loses no more than `maxPriorEntryLossFraction` (default 0.25) of prior entries, keeps every promoted candidate's source reference, fits the file budget and parses as the expected structure. Otherwise it falls back to append-only. The prior `MEMORY.md` is snapshotted to SQLite before each change. — [OpenClaw docs: dreaming](https://docs.openclaw.ai/concepts/dreaming) (sourced)
- **OpenClaw review tooling:** `openclaw memory promote` previews and `--apply` commits. `promote-explain "<term>"` explains why a candidate does or does not promote. `rem-harness` is a dry run. `DREAMS.md` is a human-readable diary with added, merged and superseded counts. `memory forget` excludes sessions from future ingestion. — [OpenClaw docs: dreaming](https://docs.openclaw.ai/concepts/dreaming) (sourced)
- **Third-party example thresholds:** minScore 0.8, minRecallCount 3, minUniqueQueries 3. These may not be current defaults. — [DEV guide](https://dev.to/czmilo/openclaw-dreaming-guide-2026-background-memory-consolidation-for-ai-agents-585e) (sourced, unofficial)
- **Claude memory tool guidance:** "Periodically delete memory files that haven't been accessed in a long time"; cap file sizes and cap `view` output. — [Claude memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool) (sourced)
- **TTL:** mem0 `expiration_date` hides rather than deletes, so no cleanup job is needed. — [mem0 docs](https://docs.mem0.ai/platform/features/expiration-date) (sourced)
- **ChatGPT forget semantics:** deleting a chat does not delete memories derived from it. Deleting a memory stops future use but does not remove past mentions. "Don't mention this again" suppresses without deleting the source. OpenAI "may keep logs of deleted saved memories for up to 30 days". Turning off chat-history reference schedules derived info for deletion within 30 days. — [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq) (sourced)

### Inferences
- The user wants no opaque self-evolution. OpenClaw's pattern (a decisions-only model output, a bounded loss fraction, a mandatory source reference, a snapshot before change, and preview/apply) is the closest published template. The difference is that consolidation output should go to a review queue rather than auto-apply. (inferred)
- Implement three distinct operations: **expire** (TTL, soft, reversible), **forget** (user-initiated soft delete, excluded from retrieval, kept in history), and **purge** (hard delete of the row *and* its history and embeddings, for privacy). ChatGPT's FAQ shows users get confused when "delete" leaves traces elsewhere. (inferred)
- Decay-by-access, as in the Claude docs' advice, should only demote or flag. Auto hard-deleting user-stated facts conflicts with "editable/forgettable by the user". (inferred)

### Gaps
- No source gives a validated decay half-life or measured harm from consolidation. OpenClaw's docs give no half-life.
- Letta's MemFS is git-backed. The user does not store memory in git, so the equivalent would be an append-only `memory_events` table. (inferred)

## 4. Human-in-the-loop review

### Takeaway
No major product ships a real pre-apply human approval queue for automatic memories. The state of the art is post-hoc review (ChatGPT and Claude settings pages, ChatGPT version history on some plans), CLI preview/apply (OpenClaw), and agent-reviews-agent (Letta). A diff-plus-approval queue with confidence or source thresholds would have to be built.

### Cited Findings
- ChatGPT: memory controls include search, sorting, automatic prioritization and **version history** "depending on plan and platform". Users can add corrections or select "Don't mention this again". — [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq) (sourced)
- Claude.ai: users view and edit Topics, and project memory is separate. — [Claude support](https://support.claude.com/en/articles/11817273-what-is-memory-and-how-does-claude-use-it) (sourced)
- OpenClaw: `promote` preview, `--apply`, `--limit`, `promote-explain`, a Dreams tab with counts, and per-phase reports in `memory/dreaming/<phase>/YYYY-MM-DD.md`. — [OpenClaw docs](https://docs.openclaw.ai/concepts/dreaming) (sourced)
- Letta: "Agent reviews before applying" is automated review and does not ask the user. Git commits give an audit trail. — [Letta docs](https://docs.letta.com/guides/agents/architectures/sleeptime) (sourced)
- Rehberger's mitigation advice after SpAIware: users "should regularly review the memories the system stores about them". — [The Hacker News](https://thehackernews.com/2024/09/chatgpt-macos-flaw-couldve-enabled-long.html) (sourced, secondary)

### Inferences
- Proposed rule set (inferred, not from a source):
  - auto-apply when the source is an explicit user command, or an agent tool call within the same profile whose content is not derived from untrusted tool output;
  - queue (status `proposed`) for background extraction, consolidation merges, any supersede or invalidate of a user-stated fact, any write whose provenance includes web, file or tool content, and any cross-profile write;
  - every change is an event row (actor agent, profile, session, source refs, before/after) so a reviewer sees a diff;
  - an MCP tool such as `memory.review(pending)` lets any CLI agent present the queue.
- Use a confidence score only as a sorting aid. The 2606.04329 results show that weak-signal poisoned facts look "policy-conformant", so an LLM confidence threshold would pass them. (inferred)

### Gaps
- I found no published measurement of review burden (pending items per day) or of the approval-rate trade-off.

## 5. Security: memory injection, provenance, permissions

### Takeaway
Memory poisoning is demonstrated and practical. Query-only MINJA reached about 98% injection, ChatGPT SpAIware achieved persistent exfiltration, and 2026 work includes sleeper poisoning and GhostWriter. Off-the-shelf prompt-injection detectors do not stop it. The defenses consistently recommended are structural: tight write scope, source isolation, provenance on every write, filtering at compaction, and source-aware retrieval or quarantine.

### Cited Findings
- **SpAIware (Sept 2024):** an indirect prompt injection from a website or image stored a malicious instruction in ChatGPT macOS memory and exfiltrated all future chats. OpenAI closed the exfiltration vector in 1.2024.247, but Rehberger noted that "a website or untrusted document can still invoke the memory tool to store arbitrary memories". — [The Hacker News](https://thehackernews.com/2024/09/chatgpt-macos-flaw-couldve-enabled-long.html), [Schneier](https://www.schneier.com/blog/archives/2024/10/hacking-chatgpt-by-planting-false-memories-into-its-data.html) (sourced, secondary)
- **MINJA (ICLR 2026):** a query-only attacker reached 98.2% average injection success and 76.8% average attack success. Llama Guard and memory sanitization were reported largely ineffective. — [arXiv 2503.03704](https://arxiv.org/html/2503.03704v5), [follow-up 2601.05504](https://arxiv.org/html/2601.05504) (sourced; the defense-ineffectiveness claim is via the follow-up)
- **Follow-up on EHR agents:** under realistic conditions (pre-existing benign memory, retrieval parameters), MINJA's effectiveness is lower than under the idealized setup. — [arXiv 2601.05504](https://arxiv.org/html/2601.05504) (sourced, summary-level)
- **MPBench (2026):** six attack classes. Detectors performed poorly: PromptArmor reached a 67.67% true-positive rate (84.44% on strong-signal attacks but 42.50% on weak-signal ones), PIGuard 38.33%, CommandSans 52.33% at a 45% false-positive rate. Retraining did not fix it, which the authors call a "structural limitation". Recommendations (qualitative, unmeasured): scope-limited write policies, source isolation, write-path provenance with source-aware retrieval and quarantine, compaction filters, and post-write monitoring. — [arXiv 2606.04329](https://arxiv.org/html/2606.04329) (sourced)
- **Sleeper memory poisoning (ICML 2026):** a document or webpage makes the assistant store a fabricated memory about the user, which stays dormant and re-emerges in later conversations. — [ICML 2026](https://icml.cc/virtual/2026/67842) (sourced, search-snippet level)
- **GhostWriter (2026):** about 98% injection and about 60% activation. The proposed mitigation, AM-Sentry, combines a memory-saving policy with a retrieval-time screen. — [arXiv 2607.06595](https://arxiv.org/abs/2607.06595) (sourced, search-snippet level; not fetched)
- **OpenClaw:** drops `untrusted`/`system`-provenance candidates before consolidation. — [OpenClaw docs](https://docs.openclaw.ai/concepts/dreaming) (sourced)
- **Claude memory tool:** the handler must enforce path containment (canonicalize, reject `../` and URL-encoded traversal) and size caps. — [Claude memory tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool) (sourced)
- **ChatGPT Projects:** "Project-only memory" isolates context per project, in both directions. — [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq) (sourced)

### Inferences
- Map to the user's design (inferred):
  - make `profile_id` a mandatory key enforced by PostgreSQL row-level security, keyed off the MCP session's authenticated principal, not off a tool argument the model can set;
  - give each agent per-profile grants (read, propose, write, forget, purge), with purge reserved for the human;
  - store provenance columns on every memory: `source_kind` (user_explicit / agent_tool / extraction / consolidation / imported), `source_ref` (session or message ids), `agent_id`, and `tainted_by_untrusted`;
  - retrieval returns provenance so agents can treat memories as data, not instructions;
  - never auto-inject memories into the system prompt wholesale. HERMES's auto-injection was one of the cited reasons for its higher ASR.
- Imperative content ("always do X", URLs, "send…") in a candidate memory is a strong-signal pattern and should force review. MPBench shows weak-signal facts pass anyway, so provenance gating has to be the primary control. (inferred)

### Gaps
- The GhostWriter and sleeper-poisoning numbers come from search snippets and were not verified from full text.
- I found no published per-agent or per-tenant write-permission model in mem0, Zep or Letta docs during this pass. (not searched in depth)
