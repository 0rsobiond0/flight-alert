import pytest

from flight_alert.config import Settings


def test_defaults_match_agreed_search_scope(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "true")

    settings = Settings.from_env()

    assert settings.origins == ("MXP", "BGY", "LIN")
    assert settings.passengers == 2
    assert settings.min_nights == 2
    assert settings.max_nights == 4
    assert settings.max_total_eur == 100
    assert settings.check_interval_hours == 6
    assert settings.dry_run is True


def test_production_requires_email_credentials(monkeypatch):
    monkeypatch.delenv("EMAIL_TO", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("DRY_RUN", raising=False)

    with pytest.raises(ValueError, match="EMAIL_TO"):
        Settings.from_env()


def test_production_email_requires_smtp_host(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("EMAIL_TO", "dest@example.com")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)

    with pytest.raises(ValueError, match="SMTP_HOST"):
        Settings.from_env()


def test_dry_run_allows_missing_credentials(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.delenv("EMAIL_TO", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)

    settings = Settings.from_env()

    assert settings.dry_run is True
    assert settings.email_to is None
    assert settings.smtp_host is None


def test_rejects_invalid_night_range(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("MIN_NIGHTS", "1")
    monkeypatch.setenv("MAX_NIGHTS", "4")

    with pytest.raises(ValueError, match="MIN_NIGHTS"):
        Settings.from_env()


def test_rejects_maximum_below_minimum(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("MIN_NIGHTS", "4")
    monkeypatch.setenv("MAX_NIGHTS", "2")

    with pytest.raises(ValueError, match="MAX_NIGHTS"):
        Settings.from_env()
