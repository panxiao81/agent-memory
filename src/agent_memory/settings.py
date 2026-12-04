"""Service configuration, parsed once from the environment at startup."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from agent_memory.embedding import DEFAULT_MODEL

MCP_PATH = "/mcp"


class SettingsError(Exception):
    """Configuration is missing or invalid; the message lists every problem."""


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    embeddings_url: str
    embeddings_api_key: str = field(repr=False)
    embeddings_model: str
    public_url: str
    """Where clients reach this service, without the /mcp path (RFC 9728 base URL)."""
    issuer: str
    jwks_uri: str
    allowed_subjects: frozenset[str]
    """Token ``sub`` values allowed to use the service (the owner's iam-login user id)."""
    gitleaks_bin: str
    host: str
    port: int

    @property
    def resource_url(self) -> str:
        """The MCP endpoint URL; access tokens must carry it as audience (RFC 8707)."""
        return self.public_url + MCP_PATH

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        problems: list[str] = []

        def required(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                problems.append(f"{name} is required")
            return value

        def url(name: str, value: str) -> str:
            if value:
                parts = urlsplit(value)
                if parts.scheme not in ("http", "https") or not parts.netloc:
                    problems.append(f"{name} must be an http(s) URL")
                elif parts.query or parts.fragment:
                    problems.append(f"{name} must not have a query or fragment")
            return value

        database_url = required("AGENT_MEMORY_DATABASE_URL")
        embeddings_url = url("AGENT_MEMORY_EMBEDDINGS_URL", required("AGENT_MEMORY_EMBEDDINGS_URL"))
        embeddings_api_key = required("AGENT_MEMORY_EMBEDDINGS_API_KEY")
        public_url = url("AGENT_MEMORY_PUBLIC_URL", required("AGENT_MEMORY_PUBLIC_URL"))
        if public_url.rstrip("/") != public_url or public_url.endswith(MCP_PATH):
            problems.append(
                "AGENT_MEMORY_PUBLIC_URL must be the base URL, "
                f"without a trailing slash or {MCP_PATH}"
            )
        issuer = url("AGENT_MEMORY_OAUTH_ISSUER", required("AGENT_MEMORY_OAUTH_ISSUER"))
        jwks_uri = url("AGENT_MEMORY_OAUTH_JWKS_URI", required("AGENT_MEMORY_OAUTH_JWKS_URI"))
        subjects = frozenset(
            s.strip() for s in env.get("AGENT_MEMORY_ALLOWED_SUBJECTS", "").split(",") if s.strip()
        )
        if not subjects:
            problems.append(
                "AGENT_MEMORY_ALLOWED_SUBJECTS is required (comma-separated sub values)"
            )
        port_text = env.get("AGENT_MEMORY_PORT", "8000").strip()
        port = int(port_text) if port_text.isdigit() else 0
        if not 0 < port < 65536:
            problems.append("AGENT_MEMORY_PORT must be a TCP port number")

        if problems:
            raise SettingsError("invalid configuration:\n  " + "\n  ".join(problems))
        return cls(
            database_url=database_url,
            embeddings_url=embeddings_url,
            embeddings_api_key=embeddings_api_key,
            embeddings_model=env.get("AGENT_MEMORY_EMBEDDINGS_MODEL", "").strip() or DEFAULT_MODEL,
            public_url=public_url,
            issuer=issuer,
            jwks_uri=jwks_uri,
            allowed_subjects=subjects,
            gitleaks_bin=env.get("AGENT_MEMORY_GITLEAKS_BIN", "").strip() or "gitleaks",
            host=env.get("AGENT_MEMORY_HOST", "").strip() or "127.0.0.1",
            port=port,
        )
