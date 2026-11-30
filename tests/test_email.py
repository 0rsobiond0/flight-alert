from datetime import datetime, timezone
from decimal import Decimal

import pytest

from flight_alert.notify import EmailClient


def test_email_dry_run_does_not_send():
    client = EmailClient("smtp.gmail.com", 587, "user@example.com", "password", "dest@example.com")
    assert client.send("Offerta trovata", dry_run=True) is None


def test_email_error_does_not_expose_password():
    import smtplib

    class FailingSMTP:
        def __init__(self, *a, **k):
            raise smtplib.SMTPException("connection refused")

    client = EmailClient("smtp.example.com", 587, "user@example.com", "secret-password", "dest@example.com")
    with pytest.raises(RuntimeError) as exc:
        client.send("test", dry_run=False, _smtp_class=FailingSMTP)
    assert "secret-password" not in str(exc.value)


def test_email_missing_credentials_raises():
    client = EmailClient(None, 587, None, None, None)
    with pytest.raises(ValueError, match="EMAIL"):
        client.send("test", dry_run=False)
