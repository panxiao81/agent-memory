import psycopg

from agent_memory.migrate import migrate


def test_migrate_creates_schema_with_seeded_profiles_and_is_idempotent(empty_database):
    assert migrate(empty_database) == 1
    assert migrate(empty_database) == 0

    with psycopg.connect(empty_database) as conn:
        profiles = conn.execute("SELECT id FROM profile ORDER BY id").fetchall()
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            ).fetchall()
        }
        extensions = {r[0] for r in conn.execute("SELECT extname FROM pg_extension").fetchall()}

    assert profiles == [("coding",), ("personal",)]
    assert {"profile", "episode", "memory", "memory_embedding", "memory_event"} <= tables
    assert {"vector", "pgroonga", "btree_gist"} <= extensions
