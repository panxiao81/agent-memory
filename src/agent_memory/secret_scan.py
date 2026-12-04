"""Reject credentials before they are stored, using the gitleaks CLI.

gitleaks (https://github.com/gitleaks/gitleaks) carries a maintained rule set with
entropy checks and allowlists; we run it per write on stdin. Any failure to get a
clean verdict rejects the write: a secret must never be stored because the scanner
was missing or slow.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile

from agent_memory.model import MemoryStoreError, SecretRejected

log = logging.getLogger(__name__)

_FINDINGS_EXIT_CODE = 2


class SecretScanUnavailable(MemoryStoreError):
    """The scan did not complete, so the write was rejected. Safe to retry."""


class GitleaksScanner:
    def __init__(self, binary: str = "gitleaks", *, timeout_seconds: float = 5.0) -> None:
        self.binary = binary
        self._timeout = timeout_seconds
        # gitleaks reads .gitleaks.toml / .gitleaksignore from its working directory and
        # GITLEAKS_CONFIG* from the environment; give it neither so only the built-in
        # rules apply.
        self._workdir = tempfile.mkdtemp(prefix="agent-memory-gitleaks-")
        self._env = {k: v for k, v in os.environ.items() if not k.startswith("GITLEAKS")}

    @classmethod
    def from_env(cls) -> GitleaksScanner:
        """AGENT_MEMORY_GITLEAKS_BIN overrides the binary (default: gitleaks on PATH)."""
        return cls(os.environ.get("AGENT_MEMORY_GITLEAKS_BIN", "gitleaks"))

    def check(self, *texts: str) -> None:
        """Raise SecretRejected naming the matched rule ids (never the matched text),
        or SecretScanUnavailable if gitleaks could not give a verdict."""
        rule_ids = self.scan("\n".join(t for t in texts if t))
        if rule_ids:
            raise SecretRejected(
                f"content looks like it contains a credential (gitleaks rules: "
                f"{', '.join(rule_ids)}); credentials are never stored"
            )

    def scan(self, text: str) -> tuple[str, ...]:
        """Sorted ids of the gitleaks rules that matched ``text``."""
        command = [
            self.binary,
            "stdin",
            "--no-banner",
            "--no-color",
            "--log-level",
            "error",
            "--redact",
            # Content is untrusted: an inline "gitleaks:allow" must not exempt it.
            "--ignore-gitleaks-allow",
            "--gitleaks-ignore-path",
            self._workdir,
            "--exit-code",
            str(_FINDINGS_EXIT_CODE),
            "--report-format",
            "json",
            "--report-path",
            "-",
        ]
        try:
            done = subprocess.run(
                command,
                input=text,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                cwd=self._workdir,
                env=self._env,
                check=False,
            )
        except FileNotFoundError as e:
            raise self._unavailable(f"binary {self.binary!r} not found") from e
        except subprocess.TimeoutExpired as e:
            raise self._unavailable(f"timed out after {self._timeout}s") from e
        except OSError as e:
            raise self._unavailable(f"could not run {self.binary!r}: {e}") from e

        if done.returncode not in (0, _FINDINGS_EXIT_CODE):
            raise self._unavailable(f"exit {done.returncode}: {done.stderr.strip()[:300]}")
        try:
            findings = json.loads(done.stdout)
            rule_ids = tuple(sorted({str(f["RuleID"]) for f in findings}))
        except (ValueError, TypeError, KeyError) as e:
            raise self._unavailable(f"unreadable report: {e!r}") from e
        if bool(rule_ids) != (done.returncode == _FINDINGS_EXIT_CODE):
            raise self._unavailable(
                f"exit {done.returncode} disagrees with {len(rule_ids)} reported findings"
            )
        return rule_ids

    def _unavailable(self, detail: str) -> SecretScanUnavailable:
        log.error("secret scan failed, rejecting write: %s", detail)
        return SecretScanUnavailable(f"secret scan failed ({detail}); write rejected")
