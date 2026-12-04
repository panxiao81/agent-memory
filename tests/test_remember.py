from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from agent_memory.model import (
    Fact,
    InvalidInput,
    Kind,
    Op,
    Provenance,
    SecretRejected,
    SourceKind,
    Status,
)
from agent_memory.secret_scan import GitleaksScanner, SecretScanUnavailable
from agent_memory.store import MemoryStore
from tests.fake_secrets import FAKE_SECRETS

AGENT = Provenance(actor="codex@mac", source_kind=SourceKind.AGENT_TOOL)
USER = Provenance(actor="claude@mac", source_kind=SourceKind.USER_EXPLICIT)


def fact(content: str, **kw) -> Fact:
    return Fact(
        content=content, kind=kw.pop("kind", Kind.USER), profile=kw.pop("profile", "coding"), **kw
    )


def test_remember_stores_an_active_fact_with_provenance_and_a_create_event(store):
    ref = {"session_id": "s1", "episode_ids": []}
    result = store.remember(
        fact("User prefers uv for Python dependency management", tags=("python", "tooling")),
        Provenance(actor="codex@mac", source_kind=SourceKind.USER_EXPLICIT, source_ref=ref),
    )

    record = store.get(result.id)
    m = record.memory
    assert m.status is Status.ACTIVE
    assert m.profile == "coding"
    assert m.kind is Kind.USER
    assert m.tags == ("python", "tooling")
    assert m.actor == "codex@mac"
    assert m.source_kind is SourceKind.USER_EXPLICIT
    assert m.source_ref == ref
    assert m.tainted is False
    assert m.valid_from is not None and m.valid_to is None
    assert m.retired_at is None
    assert result.embedded is True
    assert [(e.op, e.actor, e.batch_id) for e in record.events] == [
        (Op.CREATE, "codex@mac", result.batch_id)
    ]
    assert record.events[0].after["content"] == m.content


def test_supersedes_retires_the_old_row_in_the_same_batch(store):
    old = store.remember(fact("Deploys go through ArgoCD", kind=Kind.PROJECT), AGENT)

    new = store.remember(
        fact("Deploys go through Flux", kind=Kind.PROJECT), AGENT, supersedes=old.id
    )

    old_record = store.get(old.id)
    assert old_record.memory.status is Status.SUPERSEDED
    assert old_record.memory.retired_at is not None
    assert old_record.memory.valid_to is not None
    assert new.superseded == (old.id,)
    assert store.get(new.id).memory.supersedes == old.id
    supersede = old_record.events[-1]
    assert supersede.op is Op.SUPERSEDE
    assert supersede.batch_id == new.batch_id
    assert supersede.before["status"] == "active"
    assert supersede.after["status"] == "superseded"


def test_superseding_a_non_active_memory_is_rejected(store):
    old = store.remember(fact("Deploys go through ArgoCD"), AGENT)
    store.forget(old.id, actor="codex@mac", reason="wrong")

    with pytest.raises(InvalidInput, match="not active"):
        store.remember(fact("Deploys go through Flux"), AGENT, supersedes=old.id)


def test_subject_key_supersedes_the_current_value_across_profiles(store):
    vim = store.remember(fact("Editor is vim", subject_key="pref.editor"), AGENT)

    helix = store.remember(
        fact("Editor is helix", subject_key="pref.editor", profile="personal"), AGENT
    )

    assert helix.superseded == (vim.id,)
    assert store.get(vim.id).memory.status is Status.SUPERSEDED
    assert store.get(helix.id).memory.status is Status.ACTIVE
    assert store.get(helix.id).memory.supersedes == vim.id


def test_database_rejects_two_current_values_for_one_subject(store, database):
    store.remember(fact("Editor is vim", subject_key="pref.editor"), AGENT)

    with (
        psycopg.connect(database) as conn,
        pytest.raises(psycopg.errors.ExclusionViolation),
    ):
        conn.execute(
            """INSERT INTO memory (profile_id, kind, subject_key, content, status,
                                   source_kind, source_ref, actor, tainted)
               VALUES ('personal', 'user', 'pref.editor', 'Editor is emacs', 'active',
                       'agent_tool', '{}', 'test', false)"""
        )


def test_overriding_a_more_trusted_source_is_highlighted_in_history(store):
    stated = store.remember(fact("Editor is vim", subject_key="pref.editor"), USER)
    store.remember(fact("Editor is helix", subject_key="pref.editor"), AGENT)

    supersede = [e for e in store.history() if e.op is Op.SUPERSEDE]
    assert [(e.memory_id, e.overrides_stronger_source) for e in supersede] == [(stated.id, True)]


@pytest.mark.parametrize("content", FAKE_SECRETS.values(), ids=FAKE_SECRETS.keys())
def test_secrets_are_rejected_and_nothing_is_written(store, content):
    with pytest.raises(SecretRejected) as caught:
        store.remember(fact(content), AGENT)

    assert "gitleaks rules:" in str(caught.value)
    assert content not in str(caught.value)
    assert store.history() == ()


def test_secrets_hidden_in_tags_or_subject_key_are_rejected(store):
    token = FAKE_SECRETS["github-pat"].split()[-1]
    with pytest.raises(SecretRejected):
        store.remember(fact("CI setup", tags=(token,)), AGENT)
    with pytest.raises(SecretRejected):
        store.remember(fact("CI setup", subject_key=token), AGENT)


def test_inline_gitleaks_allow_does_not_exempt_content(store):
    with pytest.raises(SecretRejected):
        store.remember(fact(FAKE_SECRETS["github-pat"] + "  # gitleaks:allow"), AGENT)


def test_write_is_rejected_when_the_secret_scanner_is_unavailable(database, embedder):
    store = MemoryStore(database, embedder, secret_scanner=GitleaksScanner("/nonexistent/gitleaks"))

    with pytest.raises(SecretScanUnavailable, match="not found"):
        store.remember(fact("A harmless fact"), AGENT)
    with pytest.raises(SecretScanUnavailable):
        store.add_episode(
            profile="coding", client="claude", session_id="s", excerpt="hi", tainted=False
        )
    assert store.history() == ()


def test_write_is_rejected_when_the_secret_scanner_hangs(database, embedder, tmp_path):
    hanging = tmp_path / "gitleaks"
    hanging.write_text("#!/bin/sh\nsleep 5\n")
    hanging.chmod(0o755)
    store = MemoryStore(
        database,
        embedder,
        secret_scanner=GitleaksScanner(str(hanging), timeout_seconds=0.3),
    )

    with pytest.raises(SecretScanUnavailable, match="timed out"):
        store.remember(fact("A harmless fact"), AGENT)


@pytest.mark.parametrize(
    "content",
    [
        "SSH keys live on the YubiKey PIV slot 9a",
        "The password manager is 1Password",
        "Tokens are issued by OpenBao and never stored in git",
        "Rotate the API token every 90 days; never paste a secret key or password in chat",
        "数据库密码和 token 都放在 OpenBao 里，不进 git",
    ],
)
def test_talking_about_secrets_is_not_a_secret(store, content):
    assert store.get(store.remember(fact(content), AGENT).id).memory.content == content


@pytest.mark.parametrize(
    "content",
    [
        "Never push directly to main",
        "总是用 uv 管理 Python 依赖",
        "Design notes are at https://example.com/notes",
        "Clean up with `rm -rf ~/.cache/foo`",
    ],
)
def test_instruction_like_content_is_not_tainted_unless_declared(store, content):
    result = store.remember(fact(content), AGENT)

    assert result.tainted is False
    assert store.get(result.id).memory.tainted is False


def test_declared_taint_is_stored(store):
    result = store.remember(
        fact("The homelab runs Flux"),
        Provenance(actor="agy@mac", source_kind=SourceKind.AGENT_TOOL, tainted=True),
    )

    assert result.tainted is True
    assert store.get(result.id).memory.tainted is True


def test_taint_survives_supersede_and_subject_key_replacement(store):
    web = Provenance(actor="agy@mac", source_kind=SourceKind.AGENT_TOOL, tainted=True)
    tainted = store.remember(fact("Deploy target is cluster A"), web)
    explicit = store.remember(fact("Deploy target is cluster B"), USER, supersedes=tainted.id)
    keyed = store.remember(fact("Editor is vim", subject_key="pref.editor"), web)
    replaced = store.remember(fact("Editor is helix", subject_key="pref.editor"), USER)

    assert explicit.tainted is True
    assert replaced.tainted is True
    assert store.get(explicit.id).memory.tainted is True
    assert store.get(replaced.id).memory.tainted is True
    assert keyed.tainted is True


def test_remember_returns_similar_active_memories_for_dedup(store):
    first = store.remember(fact("User edits code in neovim with lazy.nvim"), AGENT)
    store.remember(fact("Groceries are delivered on Fridays", profile="personal"), AGENT)

    second = store.remember(fact("Main editor: neovim"), AGENT)

    assert second.similar
    assert second.similar[0].memory.id == first.id
    assert second.id not in {h.memory.id for h in second.similar}


def test_unknown_profile_is_rejected(store):
    with pytest.raises(InvalidInput, match="profile"):
        store.remember(fact("x", profile="work"), AGENT)


@pytest.mark.parametrize(
    "build",
    [
        lambda: fact(""),
        lambda: fact("x" * 2001),
        lambda: fact("x", subject_key=" "),
        lambda: fact("x", expires_at=datetime(2030, 1, 1)),
        lambda: Provenance(actor="", source_kind=SourceKind.AGENT_TOOL),
        lambda: fact("x", kind="opinion"),
    ],
)
def test_malformed_input_is_rejected_at_the_boundary(build):
    with pytest.raises(ValueError):
        build()


def test_memory_is_stored_without_embedding_when_embedder_fails(store, embedder):
    embedder.available = False

    result = store.remember(fact("Backups run nightly at 03:00"), AGENT)

    assert result.embedded is False
    assert store.get(result.id).memory.status is Status.ACTIVE


def test_valid_from_is_respected(store):
    since = datetime.now(UTC) - timedelta(days=30)
    result = store.remember(fact("Works at NAIST", valid_from=since), AGENT)

    assert store.get(result.id).memory.valid_from == since
