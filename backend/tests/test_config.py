import pytest
from pydantic import ValidationError

from news2alert.config import Settings


def test_defaults_are_live_and_local(monkeypatch):
    monkeypatch.delenv("DATA_MODE", raising=False)
    s = Settings(_env_file=None)
    assert (s.data_mode, s.namespace, s.site_address) == ("real", "real", "http://localhost:3000")


def test_a_site_for_others_needs_sign_in():
    with pytest.raises(ValidationError, match="SIGN_IN"):
        Settings(_env_file=None, site_address="https://news2alert.example")
    assert Settings(_env_file=None, site_address="https://news2alert.example", sign_in=True)


def test_unknown_data_mode_is_refused():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_mode="live-ish")


def test_database_password_is_not_printed():
    s = Settings(_env_file=None, database_url="postgresql://u:hunter2@db/x")
    assert "hunter2" not in repr(s)


def test_an_error_never_shows_a_secret():
    with pytest.raises(ValueError) as wrong:
        Settings(
            _env_file=None, site_address="https://a.example", sign_in=False, telegram_bot_token="12345:SECRETSECRET"
        )
    assert "SECRET" not in str(wrong.value) and "12345" not in str(wrong.value)
