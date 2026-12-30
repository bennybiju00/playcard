import re

import pytest
from fastapi.testclient import TestClient

from playcards.db import Status, Subscriber
from playcards.mailer import MailError
from playcards.web import create_app


class FakeMailer:
    def __init__(self):
        self.sent = []

    def send(self, email):
        self.sent.append(email)


@pytest.fixture
def app(sessions):
    mailer = FakeMailer()
    return TestClient(create_app(sessions, mailer)), mailer, sessions


def token_from(email) -> str:
    return re.search(r"/confirm/([\w-]+)", email.html).group(1)


def status_of(sessions, address):
    with sessions() as session:
        return session.query(Subscriber).filter_by(email=address).one().status


def test_signup_needs_confirmation_before_it_is_active(app):
    client, mailer, sessions = app
    response = client.post("/subscribe", data={"email": "Ana@Example.com ", "track": "ai-engineer"})

    assert response.status_code == 200 and "Check your inbox" in response.text
    assert status_of(sessions, "ana@example.com") == Status.PENDING  # Stored in lowercase
    client.get(f"/confirm/{token_from(mailer.sent[0])}")
    assert status_of(sessions, "ana@example.com") == Status.ACTIVE


def test_signing_up_twice_does_not_reveal_or_spam(app):
    client, mailer, _ = app
    client.post("/subscribe", data={"email": "a@example.com", "track": "ai-engineer"})
    client.get(f"/confirm/{token_from(mailer.sent[0])}")
    again = client.post("/subscribe", data={"email": "a@example.com", "track": "ai-engineer"})

    assert "Check your inbox" in again.text  # Same reply as a new sign-up
    assert len(mailer.sent) == 1  # No second email to someone already subscribed


def test_opening_the_unsubscribe_link_does_not_unsubscribe(app):
    client, mailer, sessions = app
    client.post("/subscribe", data={"email": "a@example.com", "track": "ai-engineer"})
    token = token_from(mailer.sent[0])
    client.get(f"/confirm/{token}")

    client.get(f"/unsubscribe/{token}")  # What an email security scanner does
    assert status_of(sessions, "a@example.com") == Status.ACTIVE
    client.post(f"/unsubscribe/{token}")  # A person pressing the button
    assert status_of(sessions, "a@example.com") == Status.UNSUBSCRIBED


@pytest.mark.parametrize("data", [
    {"email": "not-an-email", "track": "ai-engineer"},
    {"email": "a@example.com", "track": "ml-engineer"},  # Not open yet
    {"email": "a@example.com", "track": "made-up"},
])
def test_bad_signups_are_refused(app, data):
    client, mailer, _ = app
    assert client.post("/subscribe", data=data).status_code == 400
    assert mailer.sent == []


def test_wrong_token_is_rejected(app):
    client, _, _ = app
    assert client.get("/confirm/not-a-real-token").status_code == 404
    assert client.post("/unsubscribe/not-a-real-token").status_code == 404


def test_health_check_reaches_the_database(app):
    client, _, _ = app
    assert client.get("/healthz").json() == {"ok": True}


def test_landing_page_and_its_assets_load(app):
    client, _, _ = app
    page = client.get("/")
    assert page.status_code == 200 and 'action="/subscribe#hero-form"' in page.text
    assert client.get("/static/landing.js").status_code == 200
    assert client.get("/static/landing.css").status_code == 200


def test_a_mistyped_email_stays_in_the_form_and_is_escaped(app):
    client, _, _ = app
    page = client.post("/subscribe", data={"email": 'ana@"><script>', "track": "ai-engineer"})

    assert page.status_code == 400 and 'aria-invalid="true"' in page.text
    assert "ana@" in page.text and "<script>\"" not in page.text and 'ana@"><script>' not in page.text


def test_a_failed_email_shows_a_message_and_can_be_retried(app, monkeypatch):
    client, mailer, sessions = app
    data = {"email": "a@example.com", "track": "ai-engineer"}

    def fail(email):
        raise MailError("Resend: 500")

    with monkeypatch.context() as patch:
        patch.setattr(mailer, "send", fail)
        response = client.post("/subscribe", data=data)
    assert response.status_code == 503 and "couldn&#39;t send" in response.text
    assert client.post("/subscribe", data=data).status_code == 200
    client.get(f"/confirm/{token_from(mailer.sent[0])}")
    assert status_of(sessions, "a@example.com") == Status.ACTIVE


def subscribe_and_confirm(client, mailer, email):
    client.post("/subscribe", data={"email": email, "track": "ai-engineer"})
    token = token_from(mailer.sent[-1])
    client.get(f"/confirm/{token}")
    return token


def test_a_subscriber_sees_settings_instead_of_the_form(app):
    client, mailer, sessions = app
    assert 'action="/subscribe' in client.get("/").text
    token = subscribe_and_confirm(client, mailer, "a@example.com")

    home = client.get("/")
    assert 'action="/subscribe' not in home.text and "a@example.com" in home.text
    assert "no-store" in home.headers["cache-control"]  # Never cached and shown to someone else
    assert "a@example.com" in client.get("/settings").text and token not in client.get("/settings").text

    assert "unsubscribed" in client.post("/settings/unsubscribe").text
    assert status_of(sessions, "a@example.com") == Status.UNSUBSCRIBED
    assert 'action="/subscribe' in client.get("/").text


def test_people_only_ever_see_and_change_their_own_subscription(app):
    ana, mailer, sessions = app
    ben, stranger = TestClient(ana.app), TestClient(ana.app)
    subscribe_and_confirm(ana, mailer, "ana@example.com")
    subscribe_and_confirm(ben, mailer, "ben@example.com")

    assert "ben@example.com" in ben.get("/settings").text and "ana@example.com" not in ben.get("/settings").text
    assert "@example.com" not in stranger.get("/settings").text
    stranger.post("/settings/unsubscribe")
    ben.post("/settings/unsubscribe")
    assert status_of(sessions, "ana@example.com") == Status.ACTIVE
    assert status_of(sessions, "ben@example.com") == Status.UNSUBSCRIBED


def test_settings_link_in_an_email_hides_its_token_and_changes_nothing(app):
    client, mailer, sessions = app
    token = subscribe_and_confirm(client, mailer, "a@example.com")
    new_phone = TestClient(client.app)
    page = new_phone.get(f"/settings/{token}")

    assert page.url.path == "/settings" and "a@example.com" in page.text
    cookie = TestClient(client.app).get(f"/settings/{token}", follow_redirects=False).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert status_of(sessions, "a@example.com") == Status.ACTIVE
    new_phone.post("/settings/forget")
    assert "a@example.com" not in new_phone.get("/settings").text
    assert "set-cookie" not in new_phone.get("/settings/made-up", follow_redirects=False).headers
