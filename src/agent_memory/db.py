"""Connection pool for the memory store."""

from __future__ import annotations

from typing import Any

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

Row = dict[str, Any]


def open_pool(
    database_url: str,
    *,
    min_size: int = 1,
    max_size: int = 10,
    connect_timeout_seconds: int = 5,
    acquire_timeout_seconds: float = 5.0,
) -> ConnectionPool[psycopg.Connection[Row]]:
    """Open a pool whose connections suit the store and a transaction-mode PgBouncer.

    Production reaches PostgreSQL through PgBouncer with ``pool_mode = transaction``
    (homelab-infra infrastructure/shared-postgresql/ansible/templates/pgbouncer.ini.j2),
    so server-side prepared statements are off and session state is only ever set
    with SET LOCAL inside a transaction.
    """
    pool: ConnectionPool[psycopg.Connection[Row]] = ConnectionPool(
        database_url,
        min_size=min_size,
        max_size=max_size,
        timeout=acquire_timeout_seconds,
        kwargs={
            "autocommit": True,
            "prepare_threshold": None,
            "row_factory": dict_row,
            "connect_timeout": connect_timeout_seconds,
        },
        configure=register_vector,
        check=ConnectionPool.check_connection,
        open=False,
    )
    pool.open(wait=True, timeout=acquire_timeout_seconds + connect_timeout_seconds)
    return pool
