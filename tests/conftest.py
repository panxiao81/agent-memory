import os
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.image import DockerImage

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


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    _point_testcontainers_at_docker_cli_context()
    DockerImage(
        path=ROOT / "docker" / "postgres",
        tag=IMAGE_TAG,
        clean_up=False,
        network_mode="host",
    ).build()
    with PostgresContainer(IMAGE_TAG, driver=None) as container:
        yield container


@pytest.fixture
def empty_database(postgres: PostgresContainer) -> str:
    """A fresh, empty database owned by this test; returns its URL."""
    name = f"t_{uuid.uuid4().hex}"
    admin_url = postgres.get_connection_url()
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    return admin_url.rsplit("/", 1)[0] + f"/{name}"
