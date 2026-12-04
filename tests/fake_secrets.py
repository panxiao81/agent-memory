"""Format-valid but fake credentials, assembled at runtime so the repository itself
holds no literal token a scanner would flag."""

import base64
import json
import random
import string

_ALNUM = string.ascii_letters + string.digits
_B64 = _ALNUM + "+/"
_DASH = "-" * 5


def _rnd(seed: int, n: int, alphabet: str = _ALNUM) -> str:
    r = random.Random(seed)
    return "".join(r.choice(alphabet) for _ in range(n))


def _pem(label: str) -> str:
    body = "\n".join(_rnd(i, 64, _B64) for i in range(6))
    return f"{_DASH}BEGIN {label}{_DASH}\n{body}\n{_DASH}END {label}{_DASH}"


def _jwt() -> str:
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    header = part({"alg": "HS256", "typ": "JWT"})
    claims = part({"sub": "1234567890", "iat": 1516239022})
    return f"{header}.{claims}.{_rnd(9, 43, _ALNUM + '_-')}"


FAKE_SECRETS: dict[str, str] = {
    "openssh-private-key": _pem("OPENSSH PRIVATE " + "KEY"),
    "rsa-private-key": _pem("RSA PRIVATE " + "KEY"),
    "github-pat": "the deploy token is " + "ghp_" + _rnd(1, 36),
    "github-fine-grained-pat": "github_pat_" + _rnd(2, 22) + "_" + _rnd(3, 59),
    "aws-access-key": "AWS key " + "AKIA" + _rnd(4, 16, string.ascii_uppercase + "234567"),
    "openai-key": "OPENAI_API_KEY=" + "sk-proj-" + _rnd(5, 74) + "T3BlbkFJ" + _rnd(6, 74),
    "anthropic-key": "key " + "sk-ant-api03-" + _rnd(7, 93, _ALNUM + "_-") + "AA",
    "slack-bot-token": "slack "
    + "xoxb-"
    + _rnd(8, 12, string.digits)
    + "-"
    + _rnd(10, 13, string.digits)
    + "-"
    + _rnd(11, 24),
    "vault-token": "bao token " + "hvs." + _rnd(12, 90, _ALNUM + "_-"),
    "jwt": _jwt(),
    "generic-assignment": 'db_password = "' + _rnd(13, 20) + '"',
}
