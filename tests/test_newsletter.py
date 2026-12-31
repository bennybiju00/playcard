from datetime import date

import pytest

from playcards.db import Delivery, Issue, Status, Subscriber
from playcards.models import Article
from playcards.newsletter.content import IssueContent
from playcards.newsletter.daily import RunLog, save_issue, send_issue
from playcards.newsletter.render import draw_diagram, render_html
from playcards.newsletter.review import FOOTER, approve
from playcards.tracks import TRACKS

TRACK = TRACKS["ai-engineer"]
ARTICLE = Article(id="a1", title="New model", url="https://lab.test/post", source="Lab", kind="lab",
                  published="2026-12-22T00:00:00Z", summary="")
CONTENT = IssueContent.model_validate({
    "subject": "Speculative decoding <explained>",
    "intro": "Two stories today.",
    "stories": [{"headline": "<script>alert(1)</script>", "summary": "A small model drafts tokens.",
                 "why_it_matters": "Faster apps.", "key_terms": [{"term": "Token", "meaning": "A word piece."}],
                 "article_ids": ["a1"]}],
    "lesson": {"title": "Drafting", "explanation": "Step one.\nStep two.", "analogy": "A junior writer.",
               "diagram": {"title": "How it works", "steps": ["Draft", "Check", "Keep"]},
               "try_it": "Run two models.", "article_ids": ["a1"]},
    "quick_hits": [],
})


class FakeMailer:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    def send(self, email):
        if email.to in self.fail_for:
            raise RuntimeError("mailbox does not exist")
        self.sent.append(email)


def test_ai_text_is_escaped_and_links_come_from_our_data():
    page = render_html(CONTENT, TRACK, date(2026, 12, 23), {"a1": ARTICLE}, "https://x/d.png", "https://x/1")
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert 'href="https://lab.test/post"' in page
    assert FOOTER in page  # Placeholder for each subscriber's unsubscribe link


def test_diagram_is_a_png():
    assert draw_diagram(CONTENT.lesson.diagram).startswith(b"\x89PNG")


@pytest.fixture
def issue_and_people(sessions):
    with sessions() as session:
        for email, status in [("a@x.test", Status.ACTIVE), ("b@x.test", Status.ACTIVE),
                              ("pending@x.test", Status.PENDING), ("gone@x.test", Status.UNSUBSCRIBED)]:
            session.add(Subscriber(email=email, track="ai-engineer", status=status, token=f"t-{email}"))
        session.commit()
        issue = save_issue(session, TRACK, date(2026, 12, 23), CONTENT, [ARTICLE])
        approve(session, issue)
    return issue


def test_sends_only_to_active_subscribers_with_their_own_unsubscribe_link(sessions, issue_and_people):
    mailer = FakeMailer()
    with sessions() as session:
        issue = session.get(Issue, issue_and_people.id)
        assert issue.pdf.startswith(b"%PDF")
        send_issue(session, mailer, issue, RunLog())

    assert sorted(e.to for e in mailer.sent) == ["a@x.test", "b@x.test"]
    email = next(e for e in mailer.sent if e.to == "a@x.test")
    assert "/unsubscribe/t-a@x.test" in email.html and "t-b@x.test" not in email.html
    assert "/settings/t-a@x.test" in email.html
    assert email.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert email.attachments[0].content.startswith(b"%PDF")


def test_running_twice_sends_nothing_twice(sessions, issue_and_people):
    mailer = FakeMailer()
    with sessions() as session:
        issue = session.get(Issue, issue_and_people.id)
        send_issue(session, mailer, issue, RunLog())
        send_issue(session, mailer, issue, RunLog())  # The job restarted
    assert len(mailer.sent) == 2


def test_a_failed_send_is_retried_next_run(sessions, issue_and_people):
    with sessions() as session:
        issue = session.get(Issue, issue_and_people.id)
        send_issue(session, FakeMailer(fail_for={"b@x.test"}), issue, RunLog())
        assert session.query(Delivery).count() == 1  # Only the successful one is recorded
        retry = FakeMailer()
        send_issue(session, retry, issue, RunLog())
    assert [e.to for e in retry.sent] == ["b@x.test"]


def test_website_serves_issue_diagram_and_pdf(sessions, issue_and_people):
    from fastapi.testclient import TestClient

    from playcards.web import create_app

    client = TestClient(create_app(sessions, FakeMailer()))
    issue_id = issue_and_people.id
    assert "Speculative decoding" in client.get(f"/issues/{issue_id}").text
    assert client.get(f"/issues/{issue_id}/diagram.png").headers["content-type"] == "image/png"
    assert client.get(f"/issues/{issue_id}/study-guide.pdf").content.startswith(b"%PDF")


def test_each_key_term_is_explained_only_once():
    from playcards.newsletter.content import Story
    from playcards.newsletter.daily import dedupe_terms

    story = {"headline": "h", "summary": "s", "why_it_matters": "w", "article_ids": ["a1"]}
    first = Story(**story, key_terms=[{"term": "KV cache", "meaning": "m"}])
    second = Story(**story, key_terms=[{"term": "kv cache", "meaning": "m"}, {"term": "RAG", "meaning": "m"}])
    assert [t.term for s in dedupe_terms([first, second]) for t in s.key_terms] == ["KV cache", "RAG"]
