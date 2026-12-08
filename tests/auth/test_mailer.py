import pytest

from src.auth import mailer


class _FakeTransac:
    def __init__(self):
        self.calls = []

    def send_transac_email(self, **kwargs):
        self.calls.append(kwargs)


class _FakeClient:
    def __init__(self):
        self.transactional_emails = _FakeTransac()


@pytest.fixture
def fake_client(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(mailer, "_client", client)
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:8050")
    monkeypatch.setenv("BREVO_TEMPLATE_VERIFY_ID", "11")
    monkeypatch.setenv("BREVO_TEMPLATE_RESET_ID", "22")
    monkeypatch.setenv("MAIL_FROM", "noreply@colibre")
    monkeypatch.setenv("MAIL_FROM_NAME", "colibre")
    return client


def test_send_verification_email(fake_client):
    mailer.send_verification_email("a@b.c", "TOKEN123")
    calls = fake_client.transactional_emails.calls
    assert len(calls) == 1
    call = calls[0]
    assert call["template_id"] == 11
    assert call["to"][0].email == "a@b.c"
    assert call["sender"].email == "noreply@colibre"
    assert "/auth/verify-email?token=TOKEN123" in call["params"]["link"]
    assert call["headers"] == {"X-Sib-Sandbox": "drop"}  # DEVELOPMENT=true en tests


def test_mail_suppress_send_true_forces_sandbox_even_outside_development(
    fake_client, monkeypatch
):
    monkeypatch.setattr(mailer, "DEVELOPMENT", False)
    monkeypatch.setenv("MAIL_SUPPRESS_SEND", "true")
    mailer.send_verification_email("a@b.c", "TOKEN123")
    call = fake_client.transactional_emails.calls[0]
    assert call["headers"] == {"X-Sib-Sandbox": "drop"}


def test_mail_suppress_send_false_disables_sandbox_even_in_development(
    fake_client, monkeypatch
):
    monkeypatch.setattr(mailer, "DEVELOPMENT", True)
    monkeypatch.setenv("MAIL_SUPPRESS_SEND", "false")
    mailer.send_verification_email("a@b.c", "TOKEN123")
    call = fake_client.transactional_emails.calls[0]
    assert call["headers"] is None


def test_send_reset_email(fake_client):
    mailer.send_reset_email("a@b.c", "RESET456")
    calls = fake_client.transactional_emails.calls
    assert len(calls) == 1
    call = calls[0]
    assert call["template_id"] == 22
    assert "reinitialiser-mot-de-passe?token=RESET456" in call["params"]["link"]


def test_init_mailer_builds_client(monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    monkeypatch.setattr(mailer, "_client", None)
    mailer.init_mailer()
    assert mailer._client is not None


def test_send_without_init_raises(monkeypatch):
    monkeypatch.setattr(mailer, "_client", None)
    monkeypatch.setenv("BREVO_TEMPLATE_VERIFY_ID", "11")
    with pytest.raises(AssertionError):
        mailer.send_verification_email("a@b.c", "TOKEN123")


def test_send_email_change_email(fake_client):
    mailer.send_email_change_email("new@example.fr", "tok123")

    calls = fake_client.transactional_emails.calls
    assert len(calls) == 1
    call = calls[0]
    assert call["template_id"] == 11
    assert call["to"][0].email == "new@example.fr"
    assert "/auth/confirm-email-change?token=tok123" in call["params"]["link"]


def test_send_html(fake_client):
    mailer.send_html("a@b.c", "Objet", "<p>Corps</p>", "Corps")
    call = fake_client.transactional_emails.calls[0]
    assert call["subject"] == "Objet"
    assert call["html_content"] == "<p>Corps</p>"
    assert call["text_content"] == "Corps"
    assert call["to"][0].email == "a@b.c"
    assert call["sender"].email == "noreply@colibre"
    assert "template_id" not in call
    assert call["headers"] == {"X-Sib-Sandbox": "drop"}  # DEVELOPMENT=true en tests
