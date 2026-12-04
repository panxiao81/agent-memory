"""Write-path check: reject content that looks like a credential."""

from __future__ import annotations

import re

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern))
    for name, pattern in (
        ("private key", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
        ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
        ("GitHub token", r"\bgithub_pat_[A-Za-z0-9_]{40,}"),
        ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        ("API key", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}"),
        ("Slack token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
        ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
        ("Stripe key", r"\b[rs]k_live_[A-Za-z0-9]{16,}"),
        ("OpenBao/Vault token", r"\bhv[sbr]\.[A-Za-z0-9_-]{24,}"),
        ("JWT", r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{16,}"),
        (
            "credential assignment",
            r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)"
            r"\b[\"']?\s*[:=]\s*[\"']?[^\s\"']{12,}",
        ),
    )
)


def find_secret(content: str) -> str | None:
    """Name of the credential type the content appears to contain, if any."""
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(content):
            return name
    return None
