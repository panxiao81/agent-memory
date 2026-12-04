"""OAuth resource-server side: which access tokens may use the service, and who wrote what.

iam-login issues RS256 JWT access tokens whose ``aud`` is the RFC 8707 resource the
client asked for, with a ``client_id`` claim (a URL for CIMD clients) and ``sub`` set
to the user's stable UUID.
"""

from __future__ import annotations

import logging

from fastmcp.server.auth import AccessToken
from fastmcp.server.auth.providers.jwt import JWTVerifier

log = logging.getLogger(__name__)


class OwnerTokenVerifier(JWTVerifier):
    """JWTVerifier (signature, issuer, audience, expiry) plus the checks it leaves optional:
    ``exp`` and ``client_id`` must be present and ``sub`` must be an allowed owner."""

    def __init__(
        self, *, jwks_uri: str, issuer: str, audience: str, allowed_subjects: frozenset[str]
    ) -> None:
        if not allowed_subjects:
            raise ValueError("allowed_subjects must not be empty")
        super().__init__(jwks_uri=jwks_uri, issuer=issuer, audience=audience, algorithm="RS256")
        self._allowed_subjects = allowed_subjects

    async def load_access_token(self, token: str) -> AccessToken | None:
        access = await super().load_access_token(token)
        if access is None:
            return None
        claims = access.claims
        if not isinstance(claims.get("exp"), int | float):
            problem = "no exp claim"
        elif not isinstance(claims.get("client_id"), str) or not claims["client_id"]:
            problem = "no client_id claim"
        elif claims.get("sub") not in self._allowed_subjects:
            problem = "subject is not an allowed owner"
        else:
            return access
        log.warning(
            "access token rejected: %s (client_id=%r, sub=%r)",
            problem,
            claims.get("client_id"),
            claims.get("sub"),
        )
        return None


def actor_of(access: AccessToken) -> str:
    """The writer recorded on memories and events: ``<client_id>|<sub>``."""
    return f"{access.claims['client_id']}|{access.claims['sub']}"
