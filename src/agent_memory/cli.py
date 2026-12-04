"""`agent-memory serve` runs the MCP server; `agent-memory migrate` applies schema migrations."""

from __future__ import annotations

import argparse
import logging
import os
import sys

import uvicorn

from agent_memory.db import open_pool
from agent_memory.embedding import OpenAIEmbedder
from agent_memory.migrate import migrate
from agent_memory.secret_scan import GitleaksScanner, SecretScanUnavailable
from agent_memory.server import build_app
from agent_memory.settings import Settings, SettingsError
from agent_memory.store import MemoryStore

log = logging.getLogger("agent_memory")

EXIT_CONFIG = 2
EXIT_UNAVAILABLE = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-memory")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="run the MCP server (configured by AGENT_MEMORY_* env)")
    commands.add_parser(
        "migrate",
        help="apply schema migrations to AGENT_MEMORY_DATABASE_URL (connect directly, "
        "not through PgBouncer)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.command == "migrate":
        return _migrate()
    return _serve()


def _migrate() -> int:
    url = os.environ.get("AGENT_MEMORY_DATABASE_URL", "").strip()
    if not url:
        print("agent-memory: AGENT_MEMORY_DATABASE_URL is required", file=sys.stderr)
        return EXIT_CONFIG
    applied = migrate(url)
    log.info("applied %d migration(s)", applied)
    return 0


def _serve() -> int:
    try:
        settings = Settings.from_env(os.environ)
    except SettingsError as e:
        print(f"agent-memory: {e}", file=sys.stderr)
        return EXIT_CONFIG

    scanner = GitleaksScanner(settings.gitleaks_bin)
    try:
        scanner.scan("startup check")
    except SecretScanUnavailable as e:
        print(f"agent-memory: {e}; every write would be rejected", file=sys.stderr)
        return EXIT_UNAVAILABLE

    try:
        pool = open_pool(settings.database_url)
    except Exception as e:
        print(f"agent-memory: cannot reach the database: {type(e).__name__}", file=sys.stderr)
        return EXIT_UNAVAILABLE

    embedder = OpenAIEmbedder(
        settings.embeddings_url, settings.embeddings_api_key, settings.embeddings_model
    )
    try:
        app = build_app(
            MemoryStore(pool, embedder, secret_scanner=scanner),
            public_url=settings.public_url,
            issuer=settings.issuer,
            jwks_uri=settings.jwks_uri,
            allowed_subjects=settings.allowed_subjects,
        )
        log.info("serving %s on %s:%d", settings.resource_url, settings.host, settings.port)
        uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
    finally:
        pool.close()
        embedder.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
