"""The memory store: write, retire, undo and hybrid-search memories in PostgreSQL.

Content is never edited in place. A change inserts a new row and retires the old one;
every state change appends a memory_event carrying before/after state, which is what
``restore`` replays backwards.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg
from pgvector import HalfVector
from psycopg import sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from agent_memory.embedding import Embedder, EmbeddingUnavailable, Purpose
from agent_memory.model import (
    Conflict,
    CoreMemory,
    Episode,
    EpisodeHit,
    Event,
    Fact,
    InvalidInput,
    Kind,
    Memory,
    MemoryHit,
    MemoryRecord,
    NotFound,
    Op,
    Provenance,
    Remembered,
    SearchResult,
    SourceKind,
    Status,
    TopicIndex,
)
from agent_memory.secret_scan import GitleaksScanner

log = logging.getLogger(__name__)

RRF_K = 60
CANDIDATES = 50
SIMILAR_ON_REMEMBER = 3
MAX_SEARCH_LIMIT = 100
TOPIC_TAGS = 30
MAX_PINNED_IN_CORE = 200

Row = dict[str, Any]
Conn = psycopg.Connection[Row]


class MemoryStore:
    def __init__(
        self,
        pool: ConnectionPool[Conn],
        embedder: Embedder,
        *,
        statement_timeout_ms: int = 10_000,
        secret_scanner: GitleaksScanner | None = None,
    ) -> None:
        """``pool`` comes from ``agent_memory.db.open_pool``; the caller owns and closes it."""
        self._pool = pool
        self._secrets = secret_scanner or GitleaksScanner()
        self._embedder = embedder
        self._statement_timeout = statement_timeout_ms

    # -- writes ---------------------------------------------------------------

    def remember(
        self,
        fact: Fact,
        provenance: Provenance,
        *,
        supersedes: UUID | None = None,
        batch_id: UUID | None = None,
    ) -> Remembered:
        """Store a new active memory, retiring ``supersedes`` and the current value of
        ``fact.subject_key`` (in any profile) in the same transaction."""
        self._secrets.check(fact.content, *fact.tags, fact.subject_key or "")
        vector = self._embed_or_none([fact.content], Purpose.DOCUMENT)
        batch = batch_id or uuid4()

        with self._transaction() as conn:
            _require_profile(conn, fact.profile)
            new_id: UUID = conn.execute("SELECT uuidv7() AS id").fetchone()["id"]
            to_retire = _lock_rows_to_supersede(conn, supersedes, fact.subject_key)
            # Taint is one-way: replacing a tainted memory must not launder it.
            tainted = provenance.tainted
            for old_id in to_retire:
                before = _fetch_memory_row(conn, old_id)
                tainted = tainted or before["tainted"]
                after = conn.execute(
                    """
                    UPDATE memory
                       SET status = 'superseded', retired_at = now(),
                           valid = tstzrange(lower(valid), LEAST(
                               coalesce(upper(valid), 'infinity'),
                               GREATEST(lower(valid), coalesce(%(at)s, now()))))
                     WHERE id = %(id)s
                 RETURNING *
                    """,
                    {"id": old_id, "at": fact.valid_from},
                ).fetchone()
                _append_event(
                    conn,
                    old_id,
                    Op.SUPERSEDE,
                    batch,
                    provenance.actor,
                    reason=f"superseded by {new_id}",
                    before=_state(before),
                    after={**_state(after), "superseded_by": str(new_id)},
                )
            try:
                row = conn.execute(
                    """
                    INSERT INTO memory (id, profile_id, kind, subject_key, content, tags, pinned,
                                        status, valid, expires_at, supersedes, source_kind,
                                        source_ref, actor, tainted)
                    VALUES (%(id)s, %(profile)s, %(kind)s, %(subject_key)s, %(content)s,
                            %(tags)s, %(pinned)s, 'active',
                            tstzrange(coalesce(%(valid_from)s, now()), NULL),
                            %(expires_at)s, %(supersedes)s, %(source_kind)s, %(source_ref)s,
                            %(actor)s, %(tainted)s)
                    RETURNING *
                    """,
                    {
                        "id": new_id,
                        "profile": fact.profile,
                        "kind": fact.kind.value,
                        "subject_key": fact.subject_key,
                        "content": fact.content,
                        "tags": list(fact.tags),
                        "pinned": fact.pinned,
                        "valid_from": fact.valid_from,
                        "expires_at": fact.expires_at,
                        "supersedes": supersedes or (to_retire[0] if to_retire else None),
                        "source_kind": provenance.source_kind.value,
                        "source_ref": Jsonb(dict(provenance.source_ref)),
                        "actor": provenance.actor,
                        "tainted": tainted,
                    },
                ).fetchone()
            except psycopg.errors.ExclusionViolation as e:
                raise Conflict(
                    f"subject_key {fact.subject_key!r} already has a current value"
                ) from e
            _append_event(conn, new_id, Op.CREATE, batch, provenance.actor, after=_snapshot(row))
            if vector is not None:
                _store_embedding(conn, new_id, self._embedder.model, vector[0])
            similar = self._memory_candidates(
                conn,
                text=fact.content,
                vector=vector[0] if vector else None,
                filters=_Filters(exclude=(new_id,)),
                limit=SIMILAR_ON_REMEMBER,
            )

        return Remembered(
            id=new_id,
            batch_id=batch,
            superseded=tuple(to_retire),
            tainted=tainted,
            embedded=vector is not None,
            similar=similar,
        )

    def forget(
        self, memory_id: UUID, *, actor: str, reason: str, batch_id: UUID | None = None
    ) -> Event:
        """Mark an active memory forgotten: out of search and core, recoverable by restore."""
        with self._transaction() as conn:
            before = _lock_active(conn, memory_id)
            after = conn.execute(
                "UPDATE memory SET status = 'forgotten', retired_at = now() "
                "WHERE id = %s RETURNING *",
                [memory_id],
            ).fetchone()
            return _append_event(
                conn,
                memory_id,
                Op.FORGET,
                batch_id or uuid4(),
                actor,
                reason=reason,
                before=_state(before),
                after=_state(after),
            )

    def invalidate(
        self,
        memory_id: UUID,
        valid_to: datetime,
        *,
        actor: str,
        reason: str,
        batch_id: UUID | None = None,
    ) -> Event:
        """Close the validity range: the fact stopped holding at ``valid_to``.

        The memory stays active, so ``search(as_of=...)`` before ``valid_to`` still finds it.
        """
        if valid_to.tzinfo is None:
            raise InvalidInput("valid_to must be timezone-aware")
        with self._transaction() as conn:
            before = _lock_active(conn, memory_id)
            if valid_to <= before["valid"].lower:
                raise InvalidInput(
                    f"valid_to {valid_to.isoformat()} is not after valid_from "
                    f"{before['valid'].lower.isoformat()}"
                )
            after = conn.execute(
                "UPDATE memory SET valid = tstzrange(lower(valid), %s) WHERE id = %s RETURNING *",
                [valid_to, memory_id],
            ).fetchone()
            return _append_event(
                conn,
                memory_id,
                Op.INVALIDATE,
                batch_id or uuid4(),
                actor,
                reason=reason,
                before=_state(before),
                after=_state(after),
            )

    def restore(self, target: int | UUID, *, actor: str, reason: str) -> tuple[Event, ...]:
        """Undo one event (``int`` event id) or a whole batch (``UUID`` batch id).

        A batch is undone newest event first. Each undo is itself a ``restore`` event,
        all sharing a fresh batch id, so a restore can be restored. Refuses with
        Conflict if a memory changed after the event being undone, or if undoing would
        give a subject_key two current values.
        """
        batch = uuid4()
        with self._transaction() as conn:
            if isinstance(target, UUID):
                rows = conn.execute(
                    "SELECT * FROM memory_event WHERE batch_id = %s ORDER BY id DESC", [target]
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM memory_event WHERE id = %s", [target]).fetchall()
            if not rows:
                raise NotFound(f"no events for {target}")
            undone = []
            for event in rows:
                current = conn.execute(
                    "SELECT * FROM memory WHERE id = %s FOR UPDATE", [event["memory_id"]]
                ).fetchone()
                current_state = _State.from_row(current)
                if current_state != _State.from_json(event["after"]):
                    raise Conflict(
                        f"memory {event['memory_id']} changed after event {event['id']}; "
                        "restore the later events first"
                    )
                target_state = (
                    _State.from_json(event["before"])
                    if event["before"] is not None
                    else current_state.with_status(Status.FORGOTTEN)
                )
                try:
                    with conn.transaction():
                        after = conn.execute(
                            """
                            UPDATE memory
                               SET status = %(status)s,
                                   valid = tstzrange(%(valid_from)s, %(valid_to)s),
                                   retired_at = CASE WHEN %(retire)s THEN now()
                                                     ELSE %(retired_at)s END
                             WHERE id = %(id)s
                         RETURNING *
                            """,
                            {
                                "id": event["memory_id"],
                                "status": target_state.status.value,
                                "valid_from": target_state.valid_from,
                                "valid_to": target_state.valid_to,
                                "retire": target_state.status is not Status.ACTIVE
                                and target_state.retired_at is None,
                                "retired_at": target_state.retired_at,
                            },
                        ).fetchone()
                except psycopg.errors.ExclusionViolation as e:
                    raise Conflict(
                        f"restoring memory {event['memory_id']} would give subject_key "
                        f"{current['subject_key']!r} two current values"
                    ) from e
                undone.append(
                    _append_event(
                        conn,
                        event["memory_id"],
                        Op.RESTORE,
                        batch,
                        actor,
                        reason=reason,
                        before=_state(current),
                        after=_state(after),
                        restores=event["id"],
                    )
                )
            return tuple(undone)

    def add_episode(
        self,
        *,
        profile: str,
        client: str,
        session_id: str,
        excerpt: str,
        tainted: bool,
        at: datetime | None = None,
    ) -> UUID:
        """Store the conversation excerpt a memory was written from (its source_ref)."""
        excerpt = excerpt.strip()
        if not excerpt:
            raise InvalidInput("excerpt is empty")
        if at is not None and at.tzinfo is None:
            raise InvalidInput("at must be timezone-aware")
        self._secrets.check(excerpt)
        with self._transaction() as conn:
            _require_profile(conn, profile)
            return conn.execute(
                """INSERT INTO episode (profile_id, client, session_id, at, excerpt, tainted)
                   VALUES (%s, %s, %s, coalesce(%s, now()), %s, %s) RETURNING id""",
                [profile, client, session_id, at, excerpt, tainted],
            ).fetchone()["id"]

    def backfill_embeddings(self, batch_size: int = 32) -> int:
        """Embed memories that have no vector for the current model; returns how many.

        Raises EmbeddingUnavailable if the embedder is still down.
        """
        filled = 0
        while True:
            with self._transaction() as conn:
                rows = conn.execute(
                    """SELECT m.id, m.content FROM memory m
                        WHERE NOT EXISTS (SELECT 1 FROM memory_embedding e
                                           WHERE e.memory_id = m.id AND e.model = %s)
                        ORDER BY m.created_at, m.id
                        LIMIT %s""",
                    [self._embedder.model, batch_size],
                ).fetchall()
            if not rows:
                return filled
            vectors = self._embedder.embed([r["content"] for r in rows], Purpose.DOCUMENT)
            with self._transaction() as conn:
                for r, v in zip(rows, vectors, strict=True):
                    _store_embedding(conn, r["id"], self._embedder.model, v)
            filled += len(rows)

    # -- reads ----------------------------------------------------------------

    def get(self, memory_id: UUID) -> MemoryRecord:
        with self._transaction() as conn:
            row = _fetch_memory_row(conn, memory_id)
            events = _query_events(conn, sql.SQL("e.memory_id = %(id)s"), {"id": memory_id})
        return MemoryRecord(memory=_memory(row), events=tuple(reversed(events)))

    def get_episode(self, episode_id: UUID) -> Episode:
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM episode WHERE id = %s", [episode_id]).fetchone()
        if row is None:
            raise NotFound(f"episode {episode_id} not found")
        return _episode(row)

    def history(
        self,
        *,
        since: datetime | None = None,
        actor: str | None = None,
        batch_id: UUID | None = None,
        limit: int = 100,
    ) -> tuple[Event, ...]:
        """Recent state changes, newest first."""
        conditions = [sql.SQL("true")]
        params: dict[str, Any] = {"limit": limit}
        if since is not None:
            conditions.append(sql.SQL("e.at >= %(since)s"))
            params["since"] = since
        if actor is not None:
            conditions.append(sql.SQL("e.actor = %(actor)s"))
            params["actor"] = actor
        if batch_id is not None:
            conditions.append(sql.SQL("e.batch_id = %(batch_id)s"))
            params["batch_id"] = batch_id
        with self._transaction() as conn:
            return tuple(_query_events(conn, sql.SQL(" AND ").join(conditions), params))

    def search(
        self,
        query: str,
        *,
        profiles: Sequence[str] | None = None,
        kinds: Sequence[Kind] | None = None,
        tags: Sequence[str] | None = None,
        as_of: datetime | None = None,
        limit: int = 10,
    ) -> SearchResult:
        """Hybrid full-text + vector search over current memories, plus source excerpts.

        Searches every profile unless ``profiles`` is given. ``tags`` must all be present.
        ``as_of`` is a point in valid time (default now); expiry is always judged at now.
        """
        query = query.strip()
        if not query:
            raise InvalidInput("query is empty")
        if not 1 <= limit <= MAX_SEARCH_LIMIT:
            raise InvalidInput(f"limit must be between 1 and {MAX_SEARCH_LIMIT}")
        if as_of is not None and as_of.tzinfo is None:
            raise InvalidInput("as_of must be timezone-aware")
        filters = _Filters(
            profiles=tuple(profiles) if profiles is not None else None,
            kinds=tuple(Kind(k) for k in kinds) if kinds is not None else None,
            tags=tuple(tags) if tags is not None else None,
            as_of=as_of,
        )
        vector = self._embed_or_none([query], Purpose.QUERY)
        with self._transaction() as conn:
            memories = self._memory_candidates(
                conn,
                text=query,
                vector=vector[0] if vector else None,
                filters=filters,
                limit=limit,
            )
            excerpts = _episode_candidates(conn, query, filters, limit)
        return SearchResult(memories=memories, excerpts=excerpts, fulltext_only=vector is None)

    def core(self, profile: str) -> CoreMemory:
        """Core memory for a session in ``profile``: trusted pinned memories from every
        profile, plus a topic index (counts by kind and tag) of this profile."""
        current = sql.SQL(
            "m.status = 'active' AND NOT m.tainted AND m.valid @> now() "
            "AND (m.expires_at IS NULL OR m.expires_at > now())"
        )
        with self._transaction() as conn:
            _require_profile(conn, profile)
            pinned = conn.execute(
                sql.SQL(
                    "SELECT * FROM memory m WHERE m.pinned AND {current} "
                    "ORDER BY m.profile_id, m.kind, m.created_at LIMIT %(cap)s"
                ).format(current=current),
                {"cap": MAX_PINNED_IN_CORE},
            ).fetchall()
            kinds = conn.execute(
                sql.SQL(
                    "SELECT m.kind, count(*) AS n FROM memory m "
                    "WHERE m.profile_id = %(p)s AND {current} GROUP BY m.kind"
                ).format(current=current),
                {"p": profile},
            ).fetchall()
            tags = conn.execute(
                sql.SQL(
                    "SELECT tag, count(*) AS n FROM memory m, unnest(m.tags) AS tag "
                    "WHERE m.profile_id = %(p)s AND {current} "
                    "GROUP BY tag ORDER BY n DESC, tag LIMIT %(cap)s"
                ).format(current=current),
                {"p": profile, "cap": TOPIC_TAGS},
            ).fetchall()
        return CoreMemory(
            pinned=tuple(_memory(r) for r in pinned),
            topics=TopicIndex(
                profile=profile,
                kinds={Kind(r["kind"]): r["n"] for r in kinds},
                tags=tuple((r["tag"], r["n"]) for r in tags),
            ),
        )

    def ping(self, timeout_seconds: float = 3.0) -> None:
        """Raise if the database cannot answer within roughly ``timeout_seconds``."""
        with self._pool.connection(timeout=timeout_seconds) as conn:
            conn.execute(
                "SELECT set_config('statement_timeout', %s, false)",
                [str(int(timeout_seconds * 1000))],
            )
            conn.execute("SELECT 1")
            conn.execute("RESET statement_timeout")

    # -- internals ------------------------------------------------------------

    @contextmanager
    def _transaction(self) -> Iterator[Conn]:
        with self._pool.connection() as conn, conn.transaction():
            # set_config(..., true) is SET LOCAL: safe behind a transaction-mode pooler.
            conn.execute(
                "SELECT set_config('statement_timeout', %s, true)",
                [str(self._statement_timeout)],
            )
            yield conn

    def _embed_or_none(self, texts: list[str], purpose: Purpose) -> list[list[float]] | None:
        try:
            return self._embedder.embed(texts, purpose)
        except EmbeddingUnavailable as e:
            log.warning(
                "embeddings unavailable (model %s, %s); continuing without vectors: %s",
                self._embedder.model,
                purpose.value,
                e,
            )
            return None

    def _memory_candidates(
        self,
        conn: Conn,
        *,
        text: str,
        vector: list[float] | None,
        filters: _Filters,
        limit: int,
    ) -> tuple[MemoryHit, ...]:
        where, params = filters.memory_sql()
        params |= {
            "text": text,
            "candidates": CANDIDATES,
            "rrf_k": RRF_K,
            "limit": limit,
            "model": self._embedder.model,
        }
        if vector is None:
            vector_cte = sql.SQL("SELECT NULL::uuid AS id, NULL::bigint AS rank WHERE false")
        else:
            params["vector"] = HalfVector(vector)
            vector_cte = sql.SQL(
                """
                SELECT id, row_number() OVER (ORDER BY distance, id) AS rank FROM (
                    SELECT m.id, e.embedding <=> %(vector)s AS distance
                      FROM memory_embedding e JOIN memory m ON m.id = e.memory_id
                     WHERE e.model = %(model)s AND {where}
                     ORDER BY e.embedding <=> %(vector)s
                     LIMIT %(candidates)s) v
                """
            ).format(where=where)
        _tune_for_candidate_search(conn)
        rows = conn.execute(
            sql.SQL(
                """
                WITH matches AS MATERIALIZED (
                    SELECT id, pgroonga_score(tableoid, ctid) AS score
                      FROM memory
                     WHERE content &@* %(text)s
                ),
                fulltext AS (
                    SELECT id, row_number() OVER (ORDER BY score DESC, id) AS rank FROM (
                        SELECT m.id, x.score
                          FROM matches x JOIN memory m ON m.id = x.id
                         WHERE {where}
                         ORDER BY x.score DESC, m.id
                         LIMIT %(candidates)s) f
                ),
                vector AS ({vector_cte}),
                fused AS (
                    SELECT id, sum(1.0 / (%(rrf_k)s + rank)) AS score,
                           array_agg(source ORDER BY source) AS matched_by
                      FROM (SELECT id, rank, 'fulltext' AS source FROM fulltext
                            UNION ALL
                            SELECT id, rank, 'vector' AS source FROM vector) c
                     GROUP BY id
                )
                SELECT m.*, f.score AS _score, f.matched_by AS _matched_by
                  FROM fused f JOIN memory m ON m.id = f.id
                 ORDER BY f.score DESC, m.id
                 LIMIT %(limit)s
                """
            ).format(where=where, vector_cte=vector_cte),
            params,
        ).fetchall()
        return tuple(
            MemoryHit(
                memory=_memory(r), score=float(r["_score"]), matched_by=frozenset(r["_matched_by"])
            )
            for r in rows
        )


@dataclass(frozen=True)
class _Filters:
    profiles: tuple[str, ...] | None = None
    kinds: tuple[Kind, ...] | None = None
    tags: tuple[str, ...] | None = None
    as_of: datetime | None = None
    exclude: tuple[UUID, ...] = ()

    def memory_sql(self) -> tuple[sql.Composable, dict[str, Any]]:
        return (
            sql.SQL(
                """m.status = 'active'
                   AND m.valid @> coalesce(%(as_of)s::timestamptz, now())
                   AND (m.expires_at IS NULL OR m.expires_at > now())
                   AND (%(profiles)s::text[] IS NULL OR m.profile_id = ANY(%(profiles)s))
                   AND (%(kinds)s::text[] IS NULL OR m.kind::text = ANY(%(kinds)s))
                   AND (%(tags)s::text[] IS NULL OR m.tags @> %(tags)s::text[])
                   AND NOT (m.id = ANY(%(exclude)s::uuid[]))"""
            ),
            {
                "as_of": self.as_of,
                "profiles": list(self.profiles) if self.profiles is not None else None,
                "kinds": [k.value for k in self.kinds] if self.kinds is not None else None,
                "tags": list(self.tags) if self.tags is not None else None,
                "exclude": list(self.exclude),
            },
        )


def _tune_for_candidate_search(conn: Conn) -> None:
    # PGroonga's similar search (&@*) and pgroonga_score() work only under a plain
    # PGroonga index scan, which the planner may skip on small tables; callers also
    # keep &@* alone in a MATERIALIZED CTE so no other index can be picked.
    # HNSW returns at most ef_search rows and filters after the scan, so widen it and
    # let it iterate until enough rows pass the filter.
    conn.execute(
        """SELECT set_config('enable_seqscan', 'off', true),
                  set_config('enable_bitmapscan', 'off', true),
                  set_config('hnsw.ef_search', %s, true),
                  set_config('hnsw.iterative_scan', 'relaxed_order', true)""",
        [str(CANDIDATES * 2)],
    )


def _episode_candidates(
    conn: Conn, query: str, filters: _Filters, limit: int
) -> tuple[EpisodeHit, ...]:
    _tune_for_candidate_search(conn)
    rows = conn.execute(
        """
        WITH matches AS MATERIALIZED (
            SELECT id, pgroonga_score(tableoid, ctid) AS score
              FROM episode
             WHERE excerpt &@* %(query)s
        )
        SELECT *, row_number() OVER (ORDER BY score DESC, id) AS rank FROM (
            SELECT ep.*, x.score
              FROM matches x JOIN episode ep ON ep.id = x.id
             WHERE ep.at <= coalesce(%(as_of)s::timestamptz, now())
               AND (%(profiles)s::text[] IS NULL OR ep.profile_id = ANY(%(profiles)s))
             ORDER BY score DESC, ep.id
             LIMIT %(limit)s) s
        ORDER BY rank
        """,
        {
            "query": query,
            "as_of": filters.as_of,
            "profiles": list(filters.profiles) if filters.profiles is not None else None,
            "limit": limit,
        },
    ).fetchall()
    return tuple(EpisodeHit(episode=_episode(r), score=1.0 / (RRF_K + r["rank"])) for r in rows)


@dataclass(frozen=True)
class _State:
    """The mutable part of a memory row; what events record and restore replays."""

    status: Status
    valid_from: datetime
    valid_to: datetime | None
    retired_at: datetime | None

    @classmethod
    def from_row(cls, row: Row) -> _State:
        return cls(Status(row["status"]), row["valid"].lower, row["valid"].upper, row["retired_at"])

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> _State:
        valid_from, valid_to = data["valid"]
        return cls(
            Status(data["status"]),
            datetime.fromisoformat(valid_from),
            datetime.fromisoformat(valid_to) if valid_to else None,
            datetime.fromisoformat(data["retired_at"]) if data["retired_at"] else None,
        )

    def with_status(self, status: Status) -> _State:
        return _State(status, self.valid_from, self.valid_to, None)


def _state(row: Row) -> dict[str, Any]:
    valid = row["valid"]
    return {
        "status": row["status"],
        "valid": [_iso(valid.lower), _iso(valid.upper)],
        "retired_at": _iso(row["retired_at"]),
    }


def _snapshot(row: Row) -> dict[str, Any]:
    return {
        **_state(row),
        "profile": row["profile_id"],
        "kind": row["kind"],
        "subject_key": row["subject_key"],
        "content": row["content"],
        "tags": row["tags"],
        "pinned": row["pinned"],
        "expires_at": _iso(row["expires_at"]),
        "supersedes": str(row["supersedes"]) if row["supersedes"] else None,
        "source_kind": row["source_kind"],
        "tainted": row["tainted"],
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _require_profile(conn: Conn, profile: str) -> None:
    if conn.execute("SELECT 1 FROM profile WHERE id = %s", [profile]).fetchone() is None:
        known = [r["id"] for r in conn.execute("SELECT id FROM profile ORDER BY id")]
        raise InvalidInput(f"unknown profile {profile!r}; known: {', '.join(known)}")


def _fetch_memory_row(conn: Conn, memory_id: UUID) -> Row:
    row = conn.execute("SELECT * FROM memory WHERE id = %s", [memory_id]).fetchone()
    if row is None:
        raise NotFound(f"memory {memory_id} not found")
    return row


def _lock_active(conn: Conn, memory_id: UUID) -> Row:
    row = conn.execute("SELECT * FROM memory WHERE id = %s FOR UPDATE", [memory_id]).fetchone()
    if row is None:
        raise NotFound(f"memory {memory_id} not found")
    if row["status"] != Status.ACTIVE:
        raise InvalidInput(f"memory {memory_id} is not active (status {row['status']})")
    return row


def _lock_rows_to_supersede(
    conn: Conn, supersedes: UUID | None, subject_key: str | None
) -> list[UUID]:
    ids: list[UUID] = []
    if supersedes is not None:
        ids.append(_lock_active(conn, supersedes)["id"])
    if subject_key is not None:
        for r in conn.execute(
            "SELECT id FROM memory WHERE subject_key = %s AND status = 'active' "
            "ORDER BY created_at FOR UPDATE",
            [subject_key],
        ):
            if r["id"] not in ids:
                ids.append(r["id"])
    return ids


def _store_embedding(conn: Conn, memory_id: UUID, model: str, vector: list[float]) -> None:
    conn.execute(
        """INSERT INTO memory_embedding (memory_id, model, embedding) VALUES (%s, %s, %s)
           ON CONFLICT (memory_id, model) DO UPDATE SET embedding = EXCLUDED.embedding""",
        [memory_id, model, HalfVector(vector)],
    )


def _append_event(
    conn: Conn,
    memory_id: UUID,
    op: Op,
    batch_id: UUID,
    actor: str,
    *,
    reason: str | None = None,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    restores: int | None = None,
) -> Event:
    row = conn.execute(
        """INSERT INTO memory_event (memory_id, op, batch_id, actor, reason, before, after,
                                     restores)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        [
            memory_id,
            op.value,
            batch_id,
            actor,
            reason,
            Jsonb(before) if before is not None else None,
            Jsonb(after) if after is not None else None,
            restores,
        ],
    ).fetchone()
    return _event(row, overrides_stronger_source=False)


def _query_events(conn: Conn, where: sql.Composable, params: dict[str, Any]) -> list[Event]:
    params = {"limit": 1000} | params
    rows = conn.execute(
        sql.SQL(
            """
            SELECT e.*, old.source_kind AS _old_source, new.source_kind AS _new_source
              FROM memory_event e
              JOIN memory old ON old.id = e.memory_id
              LEFT JOIN memory new
                ON e.op = 'supersede' AND new.id = (e.after ->> 'superseded_by')::uuid
             WHERE {where}
             ORDER BY e.id DESC
             LIMIT %(limit)s
            """
        ).format(where=where),
        params,
    ).fetchall()
    return [
        _event(
            r,
            overrides_stronger_source=r["_new_source"] is not None
            and SourceKind(r["_old_source"]).rank > SourceKind(r["_new_source"]).rank,
        )
        for r in rows
    ]


def _event(row: Row, *, overrides_stronger_source: bool) -> Event:
    return Event(
        id=row["id"],
        memory_id=row["memory_id"],
        op=Op(row["op"]),
        batch_id=row["batch_id"],
        actor=row["actor"],
        reason=row["reason"],
        before=row["before"],
        after=row["after"],
        restores=row["restores"],
        at=row["at"],
        overrides_stronger_source=overrides_stronger_source,
    )


def _memory(row: Row) -> Memory:
    return Memory(
        id=row["id"],
        profile=row["profile_id"],
        kind=Kind(row["kind"]),
        subject_key=row["subject_key"],
        content=row["content"],
        tags=tuple(row["tags"]),
        pinned=row["pinned"],
        status=Status(row["status"]),
        valid_from=row["valid"].lower,
        valid_to=row["valid"].upper,
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        retired_at=row["retired_at"],
        supersedes=row["supersedes"],
        source_kind=SourceKind(row["source_kind"]),
        source_ref=row["source_ref"],
        actor=row["actor"],
        tainted=row["tainted"],
    )


def _episode(row: Row) -> Episode:
    return Episode(
        id=row["id"],
        profile=row["profile_id"],
        client=row["client"],
        session_id=row["session_id"],
        at=row["at"],
        excerpt=row["excerpt"],
        tainted=row["tainted"],
    )
