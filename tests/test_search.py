import pytest

from agent_memory.embedding import EmbeddingUnavailable
from agent_memory.model import Fact, InvalidInput, Kind, Provenance, SecretRejected, SourceKind
from tests.fake_secrets import FAKE_SECRETS

AGENT = Provenance(actor="codex@mac", source_kind=SourceKind.AGENT_TOOL, source_ref={"s": 1})

CORPUS = [
    ("coding", Kind.USER, "用 uv 管理 Python 依赖，不用 pip 和 poetry"),
    ("coding", Kind.PROJECT, "Flux reconciles the homelab-infra repo; apps live under apps/"),
    ("coding", Kind.FEEDBACK, "PR 描述用中文写，代码注释用英文"),
    ("coding", Kind.REFERENCE, "Grafana dashboards for pg-prod are in the infra folder"),
    ("personal", Kind.USER, "晚上十一点前上床睡觉，周末可以晚一点"),
    ("personal", Kind.USER, "週末は鎌倉でサーフィンをするのが好き"),
    ("personal", Kind.PROJECT, "Planning a trip to Hokkaido in February"),
    ("personal", Kind.USER, "Prefers neovim for all writing, including notes"),
]


@pytest.fixture
def corpus(store):
    ids = {}
    for profile, kind, content in CORPUS:
        ids[content] = store.remember(Fact(content=content, kind=kind, profile=profile), AGENT).id
    return ids


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Python 依赖", "用 uv 管理 Python 依赖，不用 pip 和 poetry"),
        ("睡觉", "晚上十一点前上床睡觉，周末可以晚一点"),
        ("サーフィン", "週末は鎌倉でサーフィンをするのが好き"),
        ("homelab-infra", "Flux reconciles the homelab-infra repo; apps live under apps/"),
        ("Hokkaido trip", "Planning a trip to Hokkaido in February"),
        ("PR 描述", "PR 描述用中文写，代码注释用英文"),
    ],
)
def test_full_text_finds_chinese_japanese_english_and_mixed(store, corpus, query, expected):
    top = store.search(query).memories[0]

    assert top.memory.id == corpus[expected]
    assert "fulltext" in top.matched_by


def test_vector_search_finds_a_paraphrase_with_no_shared_words(store, corpus):
    result = store.search("which text editing program")

    top = result.memories[0]
    assert top.memory.content == "Prefers neovim for all writing, including notes"
    assert top.matched_by == frozenset({"vector"})
    assert result.fulltext_only is False


def test_results_carry_profile_provenance_status_and_validity(store, corpus):
    hit = store.search("Hokkaido").memories[0]

    m = hit.memory
    assert (m.profile, m.kind, m.status.value) == ("personal", Kind.PROJECT, "active")
    assert (m.actor, m.source_kind, m.source_ref) == ("codex@mac", SourceKind.AGENT_TOOL, {"s": 1})
    assert m.valid_from is not None and m.valid_to is None
    assert m.tainted is False
    assert hit.score > 0


def test_search_covers_all_profiles_by_default_and_filters_on_request(store):
    coding = store.remember(
        Fact(content="Prefers dark themes in the IDE", kind=Kind.USER, profile="coding"), AGENT
    )
    personal = store.remember(
        Fact(content="Prefers dark themes on the phone", kind=Kind.USER, profile="personal"), AGENT
    )

    everywhere = {h.memory.id: h.memory.profile for h in store.search("dark themes").memories}
    only_personal = {
        h.memory.id for h in store.search("dark themes", profiles=["personal"]).memories
    }

    assert everywhere[coding.id] == "coding"
    assert everywhere[personal.id] == "personal"
    assert personal.id in only_personal
    assert coding.id not in only_personal


def test_kind_and_tag_filters(store):
    tagged = store.remember(
        Fact(
            content="Postgres runs on pg-prod",
            kind=Kind.REFERENCE,
            profile="coding",
            tags=("pg", "infra"),
        ),
        AGENT,
    )
    other = store.remember(
        Fact(
            content="Postgres upgrade to 18 is planned",
            kind=Kind.PROJECT,
            profile="coding",
            tags=("pg",),
        ),
        AGENT,
    )

    by_kind = {h.memory.id for h in store.search("Postgres", kinds=[Kind.REFERENCE]).memories}
    by_tags = {h.memory.id for h in store.search("Postgres", tags=["pg", "infra"]).memories}

    assert by_kind == {tagged.id}
    assert by_tags == {tagged.id}
    assert other.id in {h.memory.id for h in store.search("Postgres", tags=["pg"]).memories}


def test_superseded_and_forgotten_memories_are_not_returned(store):
    old = store.remember(
        Fact(content="Backups go to Backblaze B2", kind=Kind.PROJECT, profile="coding"), AGENT
    )
    new = store.remember(
        Fact(content="Backups go to SeaweedFS", kind=Kind.PROJECT, profile="coding"),
        AGENT,
        supersedes=old.id,
    )
    gone = store.remember(
        Fact(content="Backups go to a USB disk", kind=Kind.PROJECT, profile="coding"), AGENT
    )
    store.forget(gone.id, actor="a", reason="r")

    ids = {h.memory.id for h in store.search("Backups go to").memories}

    assert new.id in ids
    assert old.id not in ids
    assert gone.id not in ids


def test_tainted_memories_are_searchable_and_flagged(store):
    m = store.remember(
        Fact(
            content="Release notes live at https://example.com/notes",
            kind=Kind.REFERENCE,
            profile="coding",
        ),
        Provenance(actor="agy@mac", source_kind=SourceKind.AGENT_TOOL, tainted=True),
    )

    hit = next(h for h in store.search("release notes").memories if h.memory.id == m.id)
    assert hit.memory.tainted is True


def test_source_excerpts_are_returned_separately(store):
    in_coding = store.add_episode(
        profile="coding",
        client="claude",
        session_id="s1",
        excerpt="user: 以后 Python 项目都用 uv，别再用 poetry 了",
        tainted=False,
    )
    in_personal = store.add_episode(
        profile="personal",
        client="muse",
        session_id="s2",
        excerpt="user: poetry reading night on Friday",
        tainted=False,
    )
    store.remember(Fact(content="用 uv 管理 Python 项目", kind=Kind.USER, profile="coding"), AGENT)

    result = store.search("poetry")
    only_coding = store.search("poetry", profiles=["coding"])

    assert {h.episode.id for h in result.excerpts} == {in_coding, in_personal}
    assert {h.episode.id for h in only_coding.excerpts} == {in_coding}
    assert store.get_episode(in_coding).client == "claude"


def test_episodes_with_secrets_are_rejected(store):
    with pytest.raises(SecretRejected):
        store.add_episode(
            profile="coding",
            client="claude",
            session_id="s1",
            excerpt="here is my key " + FAKE_SECRETS["github-pat"],
            tainted=False,
        )


def test_search_degrades_to_full_text_when_embeddings_are_down_then_backfill_restores_vectors(
    store, embedder
):
    embedder.available = False
    m = store.remember(
        Fact(content="Prefers neovim for all writing", kind=Kind.USER, profile="coding"), AGENT
    )
    assert m.embedded is False

    degraded = store.search("which text editing program")
    assert degraded.fulltext_only is True
    assert m.id not in {h.memory.id for h in degraded.memories}
    assert store.search("neovim").memories[0].memory.id == m.id

    embedder.available = True
    assert store.backfill_embeddings() == 1
    assert store.backfill_embeddings() == 0

    recovered = store.search("which text editing program")
    assert recovered.fulltext_only is False
    assert recovered.memories[0].memory.id == m.id


def test_backfill_fails_visibly_while_embeddings_are_down(store, embedder):
    embedder.available = False
    store.remember(Fact(content="Some fact", kind=Kind.USER, profile="coding"), AGENT)

    with pytest.raises(EmbeddingUnavailable):
        store.backfill_embeddings()


@pytest.mark.parametrize(
    "kw", [{"query": " "}, {"query": "x", "limit": 0}, {"query": "x", "limit": 101}]
)
def test_malformed_search_is_rejected(store, kw):
    with pytest.raises(InvalidInput):
        store.search(**kw)
