import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from agent_memory.model import (
    Conflict,
    Fact,
    InvalidInput,
    Kind,
    NotFound,
    Op,
    Provenance,
    SourceKind,
    Status,
)

AGENT = Provenance(actor="codex@mac", source_kind=SourceKind.AGENT_TOOL)


def remember(store, content, **kw):
    fact = Fact(content=content, kind=kw.pop("kind", Kind.PROJECT), profile="coding", **kw)
    return store.remember(fact, AGENT)


def found(store, query, **kw):
    return {h.memory.id for h in store.search(query, **kw).memories}


def test_forget_hides_a_memory_and_restore_brings_it_back(store):
    m = remember(store, "The NAS backup target is restic on SeaweedFS")
    assert m.id in found(store, "restic backup")

    forget = store.forget(m.id, actor="claude@mac", reason="user asked")

    assert forget.op is Op.FORGET
    assert store.get(m.id).memory.status is Status.FORGOTTEN
    assert m.id not in found(store, "restic backup")

    (restore,) = store.restore(forget.id, actor="claude@mac", reason="undo")

    assert restore.op is Op.RESTORE
    assert restore.restores == forget.id
    record = store.get(m.id)
    assert record.memory.status is Status.ACTIVE
    assert record.memory.retired_at is None
    assert [e.op for e in record.events] == [Op.CREATE, Op.FORGET, Op.RESTORE]
    assert m.id in found(store, "restic backup")


def test_a_restore_can_itself_be_restored(store):
    m = remember(store, "Grafana runs on the ayatori cluster")
    forget = store.forget(m.id, actor="a", reason="r")
    (restore,) = store.restore(forget.id, actor="a", reason="undo")

    store.restore(restore.id, actor="a", reason="redo the forget")

    assert store.get(m.id).memory.status is Status.FORGOTTEN


def test_restoring_a_batch_undoes_a_supersede_in_reverse_order(store):
    old = remember(store, "Editor is vim", subject_key="pref.editor")
    new = remember(store, "Editor is helix", subject_key="pref.editor")

    undone = store.restore(new.batch_id, actor="claude@mac", reason="wrong")

    assert [e.memory_id for e in undone] == [new.id, old.id]
    assert len({e.batch_id for e in undone}) == 1
    assert store.get(new.id).memory.status is Status.FORGOTTEN
    restored_old = store.get(old.id).memory
    assert restored_old.status is Status.ACTIVE
    assert restored_old.valid_to is None
    assert restored_old.retired_at is None
    assert found(store, "editor vim") & {old.id, new.id} == {old.id}


def test_restoring_a_whole_cleanup_batch(store):
    a = remember(store, "Old note about kube-vip")
    b = remember(store, "Old note about metallb")
    cleanup = uuid4()
    store.forget(a.id, actor="cleanup", reason="stale", batch_id=cleanup)
    store.forget(b.id, actor="cleanup", reason="stale", batch_id=cleanup)

    undone = store.restore(cleanup, actor="claude@mac", reason="cleanup was wrong")

    assert {e.memory_id for e in undone} == {a.id, b.id}
    assert store.get(a.id).memory.status is Status.ACTIVE
    assert store.get(b.id).memory.status is Status.ACTIVE


def test_restore_refuses_to_give_a_subject_two_current_values(store):
    remember(store, "Editor is vim", subject_key="pref.editor")
    remember(store, "Editor is helix", subject_key="pref.editor")
    supersede = next(e for e in store.history() if e.op is Op.SUPERSEDE)

    with pytest.raises(Conflict, match="two current values"):
        store.restore(supersede.id, actor="a", reason="r")


def test_restore_refuses_when_the_memory_changed_after_the_event(store):
    m = remember(store, "Ceph pool is replicated x3")
    forget = store.forget(m.id, actor="a", reason="r")
    store.restore(forget.id, actor="a", reason="undo")

    with pytest.raises(Conflict, match="changed after"):
        store.restore(forget.id, actor="a", reason="undo again")


def test_restore_of_unknown_event_or_batch(store):
    with pytest.raises(NotFound):
        store.restore(999_999, actor="a", reason="r")
    with pytest.raises(NotFound):
        store.restore(uuid4(), actor="a", reason="r")


def test_forgetting_twice_is_rejected(store):
    m = remember(store, "Temporary fact")
    store.forget(m.id, actor="a", reason="r")

    with pytest.raises(InvalidInput, match="not active"):
        store.forget(m.id, actor="a", reason="again")
    with pytest.raises(NotFound):
        store.forget(uuid4(), actor="a", reason="r")


def test_invalidate_closes_validity_and_as_of_still_sees_the_past(store):
    start = datetime.now(UTC) - timedelta(days=60)
    end = datetime.now(UTC) - timedelta(days=10)
    m = remember(store, "Working on the iam-login OAuth PR", valid_from=start)

    event = store.invalidate(m.id, end, actor="claude@mac", reason="PR merged")

    assert event.op is Op.INVALIDATE
    memory = store.get(m.id).memory
    assert memory.status is Status.ACTIVE
    assert memory.valid_to == end
    assert m.id not in found(store, "iam-login OAuth")
    assert m.id in found(store, "iam-login OAuth", as_of=end - timedelta(days=1))
    assert m.id not in found(store, "iam-login OAuth", as_of=start - timedelta(days=1))


def test_invalidate_rejects_an_end_before_the_start(store):
    m = remember(store, "Some project fact")

    with pytest.raises(InvalidInput, match="not after"):
        store.invalidate(m.id, datetime(2000, 1, 1, tzinfo=UTC), actor="a", reason="r")


def test_invalidate_can_be_restored(store):
    m = remember(store, "Rack has two UPS units")
    event = store.invalidate(m.id, datetime.now(UTC), actor="a", reason="one died")

    store.restore(event.id, actor="a", reason="it was fine")

    assert store.get(m.id).memory.valid_to is None


def test_expired_memories_are_hidden_from_search(store):
    m = remember(
        store,
        "Scratch note: the rebuild of node pve3 is in progress",
        expires_at=datetime.now(UTC) + timedelta(seconds=1.5),
    )
    assert m.id in found(store, "rebuild pve3")

    time.sleep(2)

    assert m.id not in found(store, "rebuild pve3")
    assert store.get(m.id).memory.status is Status.ACTIVE


def test_history_filters_by_actor_batch_and_time(store):
    before = datetime.now(UTC)
    a = remember(store, "Fact A")
    b = store.remember(
        Fact(content="Fact B", kind=Kind.USER, profile="personal"),
        Provenance(actor="muse@phone", source_kind=SourceKind.USER_EXPLICIT),
    )

    assert [e.memory_id for e in store.history()] == [b.id, a.id]
    assert [e.memory_id for e in store.history(actor="muse@phone")] == [b.id]
    assert [e.memory_id for e in store.history(batch_id=a.batch_id)] == [a.id]
    assert store.history(since=before + timedelta(hours=1)) == ()
    assert len(store.history(since=before)) == 2


def test_event_log_is_append_only(store, database):
    import psycopg

    remember(store, "Fact")
    with psycopg.connect(database) as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE memory_event SET reason = 'rewritten'")
