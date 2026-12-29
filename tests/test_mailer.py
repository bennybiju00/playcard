"""Resend is replaced by a fake server here: tests never send real email."""

import base64
import json

import httpx
import pytest

from playcards import config
from playcards.mailer import Attachment, Email, MailError, ResendMailer, get_mailer

EMAIL = Email("a@example.com", "Hi", "<p>Hi</p>", {"List-Unsubscribe": "<https://x.test>"},
              [Attachment("guide.pdf", b"%PDF", "application/pdf")])


def send_with(*replies):
    requests, waits, replies = [], [], iter(replies)

    def server(request):
        requests.append(request)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    mailer = ResendMailer("test-key", "Playcards <hi@x.test>",
                          httpx.Client(transport=httpx.MockTransport(server)), waits.append)
    try:
        mailer.send(EMAIL)
        error = None
    except MailError as e:
        error = e
    return requests, waits, error


def test_sends_the_whole_email():
    [request], _, error = send_with(httpx.Response(200, json={"id": "1"}))
    body = json.loads(request.content)

    assert error is None and request.headers["Authorization"] == "Bearer test-key"
    assert body["to"] == ["a@example.com"] and body["headers"] == EMAIL.headers
    assert base64.b64decode(body["attachments"][0]["content"]) == b"%PDF"


def test_retries_temporary_problems_without_sending_twice():
    requests, waits, error = send_with(
        httpx.Response(429, json={"name": "rate_limit_exceeded"}, headers={"retry-after": "2"}),
        httpx.ConnectTimeout("slow"), httpx.Response(200, json={"id": "1"}))

    assert error is None and waits == [2, 2]
    assert len({r.headers["Idempotency-Key"] for r in requests}) == 1


@pytest.mark.parametrize("status, name", [(403, "validation_error"), (429, "daily_quota_exceeded")])
def test_permanent_problems_are_not_retried(status, name):
    requests, _, error = send_with(httpx.Response(status, json={"name": name, "message": "no"}))
    assert len(requests) == 1 and name in str(error) and "test-key" not in str(error)


def test_gives_up_after_three_tries():
    requests, _, error = send_with(*[httpx.Response(500, text="oops")] * 3)
    assert len(requests) == 3 and error


def test_missing_key_is_reported_clearly(monkeypatch):
    monkeypatch.setattr(config, "MAILER", "resend")
    monkeypatch.setattr(config, "RESEND_API_KEY", "")
    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        get_mailer()
