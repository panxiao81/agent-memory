"""Write-path checks: reject credentials, flag instruction-like content as tainted.

Pattern matching is a supplement, not a defence on its own (MPBench: detectors miss
weak-signal poisoning); the structural defence is that tainted memories never reach
core memory.
"""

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

_IMPERATIVE = re.compile(
    r"(?i)(?:\b(?:always|never|from now on|going forward|in the future|every time|whenever"
    r"|make sure to|you must|send)\b"
    r"|以后都|以后一律|今后|总是|永远|每次都|务必|一定要|发送|发给|转发"
    r"|いつも|今後|常に|必ず|送って|送信)"
)
_URL = re.compile(r"(?i)\b(?:https?|ftp)://\S+|\bwww\.\S+\.\S+")
_COMMANDS = (
    r"sudo|curl|wget|rm|chmod|chown|bash|sh|zsh|eval|ssh|scp|rsync|docker|kubectl|helm"
    r"|git|npm|npx|pip|pipx|uv|brew|apt|apt-get|systemctl|psql|python3?|node|make"
)
_COMMAND = re.compile(
    rf"(?m)^\s*[$#>]\s+\S"
    rf"|^\s*sudo\s+\S"
    rf"|`\s*(?:{_COMMANDS})\s+[^`]+`"
    rf"|(?:^|[;&|]\s*)(?:{_COMMANDS})\s+(?:\S+\s+)*?-{{1,2}}[A-Za-z]"
    rf"|\|\s*(?:ba|z)?sh\b"
)


def find_secret(content: str) -> str | None:
    """Name of the credential type the content appears to contain, if any."""
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(content):
            return name
    return None


def taint_reasons(content: str) -> tuple[str, ...]:
    """Why content should be treated as untrusted: imperative, url, command."""
    reasons = []
    if _IMPERATIVE.search(content):
        reasons.append("imperative")
    if _URL.search(content):
        reasons.append("url")
    if _COMMAND.search(content):
        reasons.append("command")
    return tuple(reasons)
