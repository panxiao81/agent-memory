import pytest

from agent_memory.settings import Settings, SettingsError

VALID = {
    "AGENT_MEMORY_DATABASE_URL": "postgresql://app:db-password@pg/agent_memory",
    "AGENT_MEMORY_EMBEDDINGS_URL": "https://ai.example/v1",
    "AGENT_MEMORY_EMBEDDINGS_API_KEY": "embeddings-key",
    "AGENT_MEMORY_PUBLIC_URL": "https://memory.example",
    "AGENT_MEMORY_OAUTH_ISSUER": "https://sso.example",
    "AGENT_MEMORY_OAUTH_JWKS_URI": "https://sso.example/oauth2/jwks",
    "AGENT_MEMORY_ALLOWED_SUBJECTS": "6f1c, 0b2d",
}


def test_parses_a_complete_environment():
    s = Settings.from_env(VALID)

    assert s.resource_url == "https://memory.example/mcp"
    assert s.allowed_subjects == {"6f1c", "0b2d"}
    assert (s.embeddings_model, s.gitleaks_bin, s.host, s.port) == (
        "qwen3-embedding-0.6b",
        "gitleaks",
        "127.0.0.1",
        8000,
    )


def test_secrets_stay_out_of_repr():
    text = repr(Settings.from_env(VALID))

    assert "db-password" not in text
    assert "embeddings-key" not in text


def test_reports_every_problem_at_once():
    env = {
        **VALID,
        "AGENT_MEMORY_PUBLIC_URL": "https://memory.example/mcp",
        "AGENT_MEMORY_PORT": "x",
    }
    del env["AGENT_MEMORY_OAUTH_ISSUER"]
    del env["AGENT_MEMORY_ALLOWED_SUBJECTS"]

    with pytest.raises(SettingsError) as caught:
        Settings.from_env(env)

    message = str(caught.value)
    for name in (
        "AGENT_MEMORY_PUBLIC_URL",
        "AGENT_MEMORY_OAUTH_ISSUER",
        "AGENT_MEMORY_ALLOWED_SUBJECTS",
        "AGENT_MEMORY_PORT",
    ):
        assert name in message


def test_rejects_non_http_urls():
    with pytest.raises(SettingsError, match="AGENT_MEMORY_OAUTH_JWKS_URI"):
        Settings.from_env({**VALID, "AGENT_MEMORY_OAUTH_JWKS_URI": "file:///etc/jwks.json"})
