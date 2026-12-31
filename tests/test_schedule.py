"""The approval gate and the noon schedule."""

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from playcards import config
from playcards.db import Delivery, Issue, Status, Subscriber, create_tables
from playcards.models import CollectionResult
from playcards.newsletter import daily
from playcards.newsletter.daily import RunLog, run_daily, save_issue, send_issue, send_today
from playcards.newsletter.review import approve
from playcards.schedule import IST, seconds_until_send, will_be_emailed
from playcards.web import create_app
from tests.test_newsletter import ARTICLE, CONTENT, TRACK, FakeMailer

DAY = date(2026, 12, 30)


@pytest.fixture
def draft(sessions):
    """An unapproved issue and one active subscriber."""
    with sessions() as session:
        session.add(Subscriber(email="a@x.test", track="ai-engineer", status=Status.ACTIVE, token="t-a"))
        return save_issue(session, TRACK, DAY, CONTENT, [ARTICLE])


def test_unapproved_issue_is_never_sent(sessions, draft):
    mailer = FakeMailer()
    assert send_today(sessions, mailer, TRACK, DAY) == 0
    with sessions() as session:
        with pytest.raises(PermissionError):  # Even when called directly
            send_issue(session, mailer, session.get(Issue, draft.id), RunLog())
        assert session.query(Delivery).count() == 0
    assert mailer.sent == []


def test_unapproved_issue_is_not_on_the_website(sessions, draft):
    client = TestClient(create_app(sessions, FakeMailer()))
    for path in ("", "/diagram.png", "/study-guide.pdf"):
        assert client.get(f"/issues/{draft.id}{path}").status_code == 404
    for path in ("/", "/issues"):
        assert "Speculative decoding" not in client.get(path).text


def test_only_the_button_approves_and_then_it_is_sent_once(sessions, draft):
    client, mailer = TestClient(create_app(sessions, FakeMailer())), FakeMailer()
    link = f"/review/{draft.review_token}"
    page = client.get(link)  # What an email scanner does
    assert "Not approved yet" in page.text and f"{link}/diagram.png" in page.text
    assert client.get(f"{link}/diagram.png").content.startswith(b"\x89PNG")
    send_today(sessions, mailer, TRACK, DAY)
    assert mailer.sent == []

    assert client.post(link).status_code == 200
    assert client.get(f"/issues/{draft.id}").status_code == 200
    send_today(sessions, mailer, TRACK, DAY)
    send_today(sessions, mailer, TRACK, DAY)  # The hourly catch-up run
    assert [e.to for e in mailer.sent] == ["a@x.test"]
    assert draft.review_token not in mailer.sent[0].html
    assert client.post("/review/wrong").status_code == 404


def test_an_old_approved_issue_is_not_sent_the_next_day(sessions, draft):
    with sessions() as session:
        approve(session, session.get(Issue, draft.id))
    mailer = FakeMailer()
    send_today(sessions, mailer, TRACK, date(2026, 12, 31))
    assert mailer.sent == []


def test_failed_sends_are_reported(sessions, draft):
    with sessions() as session:
        approve(session, session.get(Issue, draft.id))
    assert send_today(sessions, FakeMailer(fail_for={"a@x.test"}), TRACK, DAY) == 1


def test_daily_writes_once_and_emails_only_the_reviewer(sessions, monkeypatch, capsys):
    async def news(sources, days):
        return CollectionResult(collected_at=datetime.now(IST), articles=[ARTICLE], failures=[])

    monkeypatch.setattr(daily, "collect", news)
    monkeypatch.setattr(config, "REVIEW_EMAIL", "me@x.test")
    with sessions() as session:
        session.add(Subscriber(email="a@x.test", track="ai-engineer", status=Status.ACTIVE, token="t-a"))
        session.commit()
    written, mailer = [], FakeMailer()

    def writer(run):
        written.append(1)
        return "fake-model", CONTENT

    issue = run_daily(sessions, mailer, writer, TRACK, DAY)
    run_daily(sessions, mailer, writer, TRACK, DAY)  # The backup run: a reminder, not a second issue
    assert len(written) == 1 and [e.to for e in mailer.sent] == ["me@x.test"] * 2
    assert f"/review/{issue.review_token}" in mailer.sent[0].html
    assert issue.review_token not in capsys.readouterr().out  # GitHub logs are public

    with sessions() as session:
        approve(session, session.get(Issue, issue.id))
    with pytest.raises(RuntimeError, match="No new articles"):  # Readers already had this one
        run_daily(sessions, mailer, writer, TRACK, date(2026, 12, 31))


def test_daily_stops_early_without_a_reviewer(monkeypatch):
    monkeypatch.setattr(config, "REVIEW_EMAIL", "")
    with pytest.raises(ValueError, match="REVIEW_EMAIL"):
        run_daily(None, None, None, TRACK, DAY)


def test_logs_hide_email_addresses():
    log = RunLog()
    log.note("Resend: 403 only send to your own address (person@example.com).")
    assert "person" not in log.steps[0] and "[email]" in log.steps[0]


def test_noon_in_india():
    assert seconds_until_send(datetime(2026, 12, 30, 11, 37, tzinfo=IST)) == 23 * 60
    assert seconds_until_send(datetime(2026, 12, 30, 13, 7, tzinfo=IST)) == 0
    assert will_be_emailed(DAY, datetime(2026, 12, 30, 14, 0, tzinfo=IST))
    assert not will_be_emailed(DAY, datetime(2026, 12, 30, 18, 0, tzinfo=IST))
    assert not will_be_emailed(DAY, datetime(2026, 12, 31, 9, 0, tzinfo=IST))


def test_init_db_upgrades_an_older_database(sessions):
    engine = sessions.kw["bind"]
    with engine.begin() as connection:
        connection.execute(text("alter table issues drop column approved_at, drop column review_token"))
    create_tables(sessions)
    create_tables(sessions)  # Running it again changes nothing
    assert {"approved_at", "review_token"} <= {c["name"] for c in inspect(engine).get_columns("issues")}
    assert len(inspect(engine).get_unique_constraints("issues")) == 2
