import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_SECRET_KEY, LOCALHOST_ORIGIN_REGEX, Settings

STRONG_KEY = "a" * 64
PROD_OK = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": STRONG_KEY,
    "DATABASE_URL": "postgresql://user:pass@db.example.test:5432/dietmate",
    "CORS_ORIGINS": "https://dietmate.vercel.app",
    "GOOGLE_API_KEY": "test-key",
}


def make_settings(monkeypatch, **env):
    """Settings dari environment saja (tanpa membaca backend/.env milik developer)."""
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_development_allows_defaults_and_any_localhost_port(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    settings = make_settings(monkeypatch)
    assert settings.SECRET_KEY == DEFAULT_SECRET_KEY
    assert settings.effective_cors_origin_regex == LOCALHOST_ORIGIN_REGEX


def test_production_accepts_safe_config(monkeypatch):
    settings = make_settings(monkeypatch, **PROD_OK)
    assert settings.CORS_ORIGINS == ["https://dietmate.vercel.app"]
    assert settings.effective_cors_origin_regex is None  # localhost tidak lagi diizinkan


@pytest.mark.parametrize(
    "override, message",
    [
        ({"SECRET_KEY": DEFAULT_SECRET_KEY}, "SECRET_KEY"),
        ({"SECRET_KEY": "pendek"}, "SECRET_KEY"),
        ({"DATABASE_URL": ""}, "DATABASE_URL"),
        ({"GOOGLE_API_KEY": ""}, "GOOGLE_API_KEY"),
        ({"CORS_ORIGINS": "*"}, '"\\*"'),
        ({"CORS_ORIGINS": "[]"}, "CORS_ORIGINS harus berisi"),
    ],
)
def test_production_rejects_unsafe_config(monkeypatch, override, message):
    with pytest.raises(ValidationError, match=message):
        make_settings(monkeypatch, **{**PROD_OK, **override})


@pytest.mark.parametrize(
    "raw",
    [
        "https://dietmate.vercel.app/, http://localhost:3000",
        '["https://dietmate.vercel.app", "http://localhost:3000"]',
    ],
)
def test_cors_origins_accept_comma_or_json_and_strip_trailing_slash(monkeypatch, raw):
    settings = make_settings(monkeypatch, CORS_ORIGINS=raw)
    assert settings.CORS_ORIGINS == ["https://dietmate.vercel.app", "http://localhost:3000"]


def test_custom_origin_regex_for_vercel_previews(monkeypatch):
    settings = make_settings(monkeypatch, **PROD_OK, CORS_ORIGIN_REGEX=r"https://dietmate-.*\.vercel\.app")
    assert settings.effective_cors_origin_regex == r"https://dietmate-.*\.vercel\.app"


def test_app_cors_allows_dev_localhost_port_but_not_other_sites(client):
    allowed = client.options(
        "/health",
        headers={"Origin": "http://localhost:3001", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3001"

    blocked = client.options(
        "/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in blocked.headers


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("postgres://u:p@ep-x.neon.tech/db?sslmode=require", "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"),
        ("  postgresql://u:p@localhost/db  ", "postgresql://u:p@localhost/db"),
    ],
)
def test_database_url_is_normalized_for_sqlalchemy(monkeypatch, raw, expected):
    assert make_settings(monkeypatch, DATABASE_URL=raw).effective_database_url == expected
