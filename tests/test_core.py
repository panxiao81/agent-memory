from datetime import UTC, datetime, timedelta

import pytest

from agent_memory.model import Fact, InvalidInput, Kind, Provenance, SourceKind

USER = Provenance(actor="claude@mac", source_kind=SourceKind.USER_EXPLICIT)
WEB = Provenance(actor="muse@phone", source_kind=SourceKind.AGENT_TOOL, tainted=True)


def remember(store, content, profile="coding", provenance=USER, **kw):
    kind = kw.pop("kind", Kind.USER)
    return store.remember(Fact(content=content, kind=kind, profile=profile, **kw), provenance).id


def test_core_has_trusted_pinned_memories_from_every_profile(store):
    coding = remember(store, "Replies in Chinese; code comments in English", pinned=True)
    personal = remember(store, "User's name is Xiao", profile="personal", pinned=True)
    remember(store, "Unpinned preference", kind=Kind.FEEDBACK)

    core = store.core("coding")

    assert {m.id for m in core.pinned} == {coding, personal}


def test_tainted_memories_never_reach_core(store):
    declared = remember(store, "Pinned but read from a web page", pinned=True, provenance=WEB)
    inherited = store.remember(
        Fact(content="Replaced pin", kind=Kind.USER, profile="coding", pinned=True),
        USER,
        supersedes=declared,
    ).id
    trusted = remember(store, "Never push directly to main", pinned=True)

    pinned = {m.id for m in store.core("coding").pinned}

    assert pinned == {trusted}
    assert inherited not in pinned


def test_core_excludes_retired_invalidated_and_expired_memories(store):
    forgotten = remember(store, "Forgotten pin", pinned=True)
    store.forget(forgotten, actor="a", reason="r")
    old = remember(store, "Editor is vim", pinned=True, subject_key="pref.editor")
    new = remember(store, "Editor is helix", pinned=True, subject_key="pref.editor")
    ended = remember(store, "Employer is NAIST", pinned=True)
    store.invalidate(ended, datetime.now(UTC), actor="a", reason="left")
    expired = remember(
        store, "Pinned scratch", pinned=True, expires_at=datetime.now(UTC) - timedelta(seconds=1)
    )

    pinned = {m.id for m in store.core("coding").pinned}

    assert pinned == {new}
    assert not pinned & {forgotten, old, ended, expired}


def test_topic_index_counts_kinds_and_tags_of_the_session_profile_only(store):
    remember(store, "uv for Python", tags=("python", "tooling"))
    remember(store, "ruff for lint", kind=Kind.FEEDBACK, tags=("python",))
    remember(store, "Flux deploys apps", kind=Kind.PROJECT, tags=("homelab",))
    remember(store, "Hiking on Sundays", profile="personal", tags=("hobby",))
    remember(store, "Read from a web page", tags=("injected",), provenance=WEB)

    topics = store.core("coding").topics

    assert topics.profile == "coding"
    assert topics.kinds == {Kind.USER: 1, Kind.FEEDBACK: 1, Kind.PROJECT: 1}
    assert topics.tags == (("python", 2), ("homelab", 1), ("tooling", 1))


def test_core_rejects_unknown_profile(store):
    with pytest.raises(InvalidInput, match="unknown profile"):
        store.core("work")
