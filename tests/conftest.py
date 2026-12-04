import os
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg_pool import ConnectionPool
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.image import DockerImage

from agent_memory.db import open_pool
from agent_memory.migrate import migrate
from agent_memory.store import MemoryStore
from tests.fakes import FakeEmbedder

ROOT = Path(__file__).resolve().parents[1]
IMAGE_TAG = "agent-memory-pg:test"


def _point_testcontainers_at_docker_cli_context() -> None:
    # OrbStack and Docker Desktop don't always expose /var/run/docker.sock;
    # the CLI's active context knows the real socket.
    if os.environ.get("DOCKER_HOST"):
        return
    out = subprocess.run(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if out.returncode == 0 and out.stdout.strip():
        os.environ["DOCKER_HOST"] = out.stdout.strip()


@pytest.fixture(scope="session", autouse=True)
def gitleaks_on_path() -> None:
    # Secret rejection is tested against the real scanner; a missing binary is a
    # broken environment, not a reason to skip.
    if shutil.which("gitleaks") is None:
        pytest.fail("gitleaks is not on PATH; install it (e.g. `brew install gitleaks`)")


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    _point_testcontainers_at_docker_cli_context()
    DockerImage(
        path=ROOT / "docker" / "postgres",
        tag=IMAGE_TAG,
        clean_up=False,
        network_mode="host",
    ).build()
    # Durability is irrelevant for throwaway test databases; skipping fsync keeps
    # per-test CREATE DATABASE + migration fast.
    container = PostgresContainer(IMAGE_TAG, driver=None).with_command(
        "postgres -c fsync=off -c synchronous_commit=off -c full_page_writes=off"
    )
    with container:
        yield container


@pytest.fixture
def empty_database(postgres: PostgresContainer) -> str:
    """A fresh, empty database owned by this test; returns its URL."""
    name = f"t_{uuid.uuid4().hex}"
    admin_url = postgres.get_connection_url()
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    return admin_url.rsplit("/", 1)[0] + f"/{name}"


@pytest.fixture
def database(empty_database: str) -> str:
    migrate(empty_database)
    return empty_database


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def pool(database: str) -> Iterator[ConnectionPool]:
    pool = open_pool(database, max_size=4)
    yield pool
    pool.close()


@pytest.fixture
def store(pool: ConnectionPool, embedder: FakeEmbedder) -> MemoryStore:
    return MemoryStore(pool, embedder)
