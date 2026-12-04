"""The agent-memory command as a real process."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import psycopg

BASE_ENV = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_MEMORY_")}


def agent_memory(*args: str, env: dict[str, str], **kw) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-m", "agent_memory", *args],
        env={**BASE_ENV, **env},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **kw,
    )


def test_serve_exits_with_every_configuration_problem():
    proc = agent_memory("serve", env={})
    _, err = proc.communicate(timeout=30)

    assert proc.returncode == 2
    for name in (
        "AGENT_MEMORY_DATABASE_URL",
        "AGENT_MEMORY_OAUTH_ISSUER",
        "AGENT_MEMORY_PUBLIC_URL",
    ):
        assert name in err


def test_migrate_applies_the_schema(empty_database):
    proc = agent_memory("migrate", env={"AGENT_MEMORY_DATABASE_URL": empty_database})
    _, err = proc.communicate(timeout=60)

    assert proc.returncode == 0, err
    assert "applied 1 migration" in err
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT count(*) FROM profile").fetchone()[0] == 2


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _env(database: str, port: int, **overrides: str) -> dict[str, str]:
    return {
        "AGENT_MEMORY_DATABASE_URL": database,
        "AGENT_MEMORY_EMBEDDINGS_URL": "http://127.0.0.1:9/v1",
        "AGENT_MEMORY_EMBEDDINGS_API_KEY": "unused",
        "AGENT_MEMORY_PUBLIC_URL": f"http://127.0.0.1:{port}",
        "AGENT_MEMORY_OAUTH_ISSUER": "http://127.0.0.1:9",
        "AGENT_MEMORY_OAUTH_JWKS_URI": "http://127.0.0.1:9/oauth2/jwks",
        "AGENT_MEMORY_ALLOWED_SUBJECTS": "owner",
        "AGENT_MEMORY_PORT": str(port),
        **overrides,
    }


def test_serve_starts_and_answers_healthz(database):
    port = _free_port()
    proc = agent_memory("serve", env=_env(database, port))
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as r:
                    assert json.loads(r.read()) == {"status": "ok"}
                    break
            except OSError:
                assert proc.poll() is None, proc.communicate()[1]
                assert time.monotonic() < deadline
                time.sleep(0.1)
    finally:
        proc.terminate()
        proc.communicate(timeout=30)


def test_serve_refuses_to_start_without_gitleaks(database):
    port = _free_port()
    proc = agent_memory(
        "serve", env=_env(database, port, AGENT_MEMORY_GITLEAKS_BIN="/nonexistent/gitleaks")
    )
    _, err = proc.communicate(timeout=30)

    assert proc.returncode == 3
    assert "every write would be rejected" in err
