"""Domain types for the memory store. Terms follow the research GLOSSARY.md."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

MAX_CONTENT_CHARS = 2000


class Kind(StrEnum):
    USER = "user"
    FEEDBACK = "feedback"
    PROJECT = "project"
    REFERENCE = "reference"


class Status(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    FORGOTTEN = "forgotten"


class SourceKind(StrEnum):
    USER_EXPLICIT = "user_explicit"
    AGENT_TOOL = "agent_tool"
    EXTRACTION = "extraction"
    CONSOLIDATION = "consolidation"
    IMPORT = "import"

    @property
    def rank(self) -> int:
        """Trust order: user_explicit > agent_tool > extraction = consolidation > import."""
        return _SOURCE_RANK[self]


_SOURCE_RANK = {
    SourceKind.USER_EXPLICIT: 3,
    SourceKind.AGENT_TOOL: 2,
    SourceKind.EXTRACTION: 1,
    SourceKind.CONSOLIDATION: 1,
    SourceKind.IMPORT: 0,
}


class Op(StrEnum):
    CREATE = "create"
    SUPERSEDE = "supersede"
    INVALIDATE = "invalidate"
    FORGET = "forget"
    EXPIRE = "expire"
    RESTORE = "restore"


class MemoryStoreError(Exception):
    """Base class for errors a caller can act on."""


class InvalidInput(MemoryStoreError, ValueError):
    pass


class SecretRejected(InvalidInput):
    """Content looks like a credential; it is never stored."""


class NotFound(MemoryStoreError, LookupError):
    pass


class Conflict(MemoryStoreError):
    """The change would contradict the current state (e.g. two current values for a subject)."""


@dataclass(frozen=True)
class Fact:
    """What the model asks to remember."""

    content: str
    kind: Kind
    profile: str
    subject_key: str | None = None
    tags: tuple[str, ...] = ()
    pinned: bool = False
    valid_from: datetime | None = None
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", Kind(self.kind))
        object.__setattr__(self, "content", self.content.strip())
        object.__setattr__(self, "tags", tuple(dict.fromkeys(t.strip() for t in self.tags)))
        if not self.content:
            raise InvalidInput("content is empty")
        if len(self.content) > MAX_CONTENT_CHARS:
            raise InvalidInput(f"content is {len(self.content)} chars; max {MAX_CONTENT_CHARS}")
        if not self.profile:
            raise InvalidInput("profile is required")
        if self.subject_key is not None and not self.subject_key.strip():
            raise InvalidInput("subject_key, when given, must not be blank")
        if any(not t for t in self.tags):
            raise InvalidInput("tags must not be blank")
        for name in ("valid_from", "expires_at"):
            value = getattr(self, name)
            if value is not None and value.tzinfo is None:
                raise InvalidInput(f"{name} must be timezone-aware")


@dataclass(frozen=True)
class Provenance:
    """Where a memory came from. Set by the server from the credential and call path.

    ``tainted`` is declared by the model when the content came from untrusted input
    (web, mail, files, tool output). It is irreversible: a memory that supersedes a
    tainted one is tainted too.
    """

    actor: str
    source_kind: SourceKind
    source_ref: Mapping[str, Any] = field(default_factory=dict)
    tainted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_kind", SourceKind(self.source_kind))
        if not self.actor:
            raise InvalidInput("actor is required")


@dataclass(frozen=True)
class Memory:
    id: UUID
    profile: str
    kind: Kind
    subject_key: str | None
    content: str
    tags: tuple[str, ...]
    pinned: bool
    status: Status
    valid_from: datetime | None
    valid_to: datetime | None
    expires_at: datetime | None
    created_at: datetime
    retired_at: datetime | None
    supersedes: UUID | None
    source_kind: SourceKind
    source_ref: Mapping[str, Any]
    actor: str
    tainted: bool


@dataclass(frozen=True)
class Event:
    id: int
    memory_id: UUID
    op: Op
    batch_id: UUID | None
    actor: str
    reason: str | None
    before: Mapping[str, Any] | None
    after: Mapping[str, Any] | None
    restores: int | None
    at: datetime
    overrides_stronger_source: bool = False
    """A supersede where the retired memory had a more trusted source than its replacement."""


@dataclass(frozen=True)
class MemoryHit:
    memory: Memory
    score: float
    matched_by: frozenset[str]


@dataclass(frozen=True)
class Episode:
    id: UUID
    profile: str
    client: str
    session_id: str
    at: datetime
    excerpt: str
    tainted: bool


@dataclass(frozen=True)
class EpisodeHit:
    episode: Episode
    score: float


@dataclass(frozen=True)
class SearchResult:
    memories: tuple[MemoryHit, ...]
    """Distilled facts."""
    excerpts: tuple[EpisodeHit, ...]
    """Source excerpts: the conversation passages facts were written from."""
    fulltext_only: bool
    """True when embeddings were unavailable and vector search was skipped."""


@dataclass(frozen=True)
class Remembered:
    id: UUID
    batch_id: UUID
    superseded: tuple[UUID, ...]
    tainted: bool
    embedded: bool
    similar: tuple[MemoryHit, ...]
    """Closest existing active memories, so the caller can decide to supersede instead."""


@dataclass(frozen=True)
class MemoryRecord:
    memory: Memory
    events: tuple[Event, ...]


@dataclass(frozen=True)
class TopicIndex:
    profile: str
    kinds: Mapping[Kind, int]
    tags: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class CoreMemory:
    pinned: tuple[Memory, ...]
    topics: TopicIndex
