"""The two daily jobs.

Morning: collect → curate → write → fact-check (with one revision) → render → save → ask for approval.
Noon: send, but only what a person approved.
"""

import asyncio
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from playcards import config
from playcards.agent import AgentResult
from playcards.collector import collect
from playcards.db import Delivery, Issue, Status, Subscriber
from playcards.mailer import Attachment, Email, Mailer
from playcards.models import Article
from playcards.newsletter.content import IssueContent
from playcards.newsletter.curator import run_curator
from playcards.newsletter.grounding import run_grounding
from playcards.newsletter.reading import ArticleReader
from playcards.newsletter.render import draw_diagram, render_html, render_pdf
from playcards.newsletter.review import FOOTER, request_review
from playcards.newsletter.writer import run_writer
from playcards.sources import SOURCES
from playcards.tracks import Track


@dataclass
class RunLog:
    """What happened, for the console now and for monitoring later."""

    steps: list[str] = field(default_factory=list)
    tokens: dict[str, int] = field(default_factory=dict)

    def agent(self, name: str, result: AgentResult) -> None:
        self.tokens[name] = self.tokens.get(name, 0) + result.input_tokens + result.output_tokens
        self.note(f"{name}: {result.steps} steps, {result.seconds}s")

    def note(self, line: str) -> None:
        # Job logs are public on GitHub, and provider errors can quote someone's address
        line = re.sub(r"[^\s@<>()]+@[^\s@<>()]+", "[email]", line)
        self.steps.append(line)
        print(line, flush=True)


def write_issue(client, model: str, track: Track, articles: list[Article], log: RunLog,
                pages: dict[str, str] | None = None) -> IssueContent:
    reader = ArticleReader(articles, pages)
    try:
        curated = run_curator(client, model, track, reader)
        log.agent("curator", curated)
        selection = curated.output

        written = run_writer(client, model, track, selection, reader)
        log.agent("writer", written)
        draft = written.output

        problems = check_stories(client, model, draft, reader, log)
        if problems:
            log.note(f"Fact-checker found {sum(map(len, problems.values()))} unsupported claims; "
                     "sending them back to the Writer")
            revised = run_writer(client, model, track, selection, reader,
                                 revision=(draft, [c for claims in problems.values() for c in claims]))
            log.agent("writer", revised)
            draft = revised.output
            problems = check_stories(client, model, draft, reader, log)

        # Stories still failing after one revision are dropped, never sent
        kept = [s for i, s in enumerate(draft.stories) if i not in problems]
        for i in problems:
            log.note(f"Dropped story: {draft.stories[i].headline}")
        if not kept:
            raise RuntimeError("Every story failed fact-checking; not publishing today")
        return draft.model_copy(update={"stories": dedupe_terms(kept)})
    finally:
        reader.close()


def dedupe_terms(stories: list) -> list:
    """Code, not the prompt, guarantees each term is explained once: prompts are requests, code is a rule."""
    seen, result = set(), []
    for story in stories:
        terms = [t for t in story.key_terms if t.term.lower() not in seen]
        seen |= {t.term.lower() for t in terms}
        result.append(story.model_copy(update={"key_terms": terms}))
    return result


def check_stories(client, model, content: IssueContent, reader, log) -> dict[int, list[str]]:
    problems = {}
    for i, story in enumerate(content.stories):
        result = run_grounding(client, model, story, reader)
        log.agent("grounding", result)
        if result.output.problems:
            problems[i] = result.output.problems
    return problems


def save_issue(session: Session, track: Track, day: date, content: IssueContent,
               articles: list[Article]) -> Issue:
    by_id = {a.id: a for a in articles}
    diagram = draw_diagram(content.lesson.diagram)
    issue = Issue(track=track.slug, issue_date=day, subject=content.subject, html="",
                  content=content.model_dump_json(), diagram_png=diagram,
                  review_token=secrets.token_urlsafe(32),
                  pdf=render_pdf(content, track, day, by_id, diagram))
    session.add(issue)
    session.flush()  # Gets the issue its id, needed for the image and web links
    base = f"{config.BASE_URL}/issues/{issue.id}"
    issue.html = render_html(content, track, day, by_id, f"{base}/diagram.png", base)
    session.commit()
    return issue


def footer(token: str) -> str:
    link = f"{config.BASE_URL}/unsubscribe/{token}"
    settings = f"{config.BASE_URL}/settings/{token}"
    return (f'<p style="font-size:12px;color:#6e6e73;margin-top:24px">You get this because you '
            f'subscribed to Playcards. <a href="{settings}" style="color:#6e6e73">Subscription settings</a> · '
            f'<a href="{link}" style="color:#6e6e73">Unsubscribe</a></p>')


def send_issue(session: Session, mailer: Mailer, issue: Issue, log: RunLog, pause: float = 0) -> int:
    """Returns how many sends failed. Sends to every active subscriber of the track who has not had this issue yet.

    Safe to run again after a crash: the deliveries table remembers who already got it.
    """
    if issue.approved_at is None:  # Checked here, at the last step, so no caller can skip it
        raise PermissionError(f"Issue {issue.id} is not approved")
    already = select(Delivery.subscriber_id).where(Delivery.issue_id == issue.id)
    subscribers = session.scalars(select(Subscriber).where(
        Subscriber.track == issue.track, Subscriber.status == Status.ACTIVE,
        Subscriber.id.not_in(already))).all()

    sent = failed = 0
    pdf = Attachment(f"playcards-{issue.issue_date}.pdf", issue.pdf, "application/pdf")
    for subscriber in subscribers:
        # Record first, then send. A crash in between means one person misses one email,
        # which is better than everyone getting it twice ("at most once" delivery)
        try:
            session.add(Delivery(issue_id=issue.id, subscriber_id=subscriber.id))
            session.commit()
        except IntegrityError:
            session.rollback()  # Another run is sending to this person right now
            continue
        unsubscribe = f"{config.BASE_URL}/unsubscribe/{subscriber.token}"
        try:
            mailer.send(Email(
                to=subscriber.email, subject=issue.subject,
                html=issue.html.replace(FOOTER, footer(subscriber.token)),
                # Lets Gmail and others show their own one-click "Unsubscribe" button
                headers={"List-Unsubscribe": f"<{unsubscribe}>",
                         "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
                attachments=[pdf]))
            sent += 1
        except Exception as error:  # One bad address must not stop everyone else's email
            session.query(Delivery).filter_by(issue_id=issue.id, subscriber_id=subscriber.id).delete()
            session.commit()
            failed += 1
            log.note(f"Could not send to subscriber {subscriber.id}: {error}")
        if pause:
            time.sleep(pause)  # Stay under the email provider's rate limit
    log.note(f"Sent to {sent} of {len(subscribers)} subscribers")
    return failed


def find_issue(session: Session, track: Track, day: date) -> Issue | None:
    return session.scalar(select(Issue).where(Issue.track == track.slug, Issue.issue_date == day))


def already_covered(session: Session, track: Track, issues: int = 7) -> set[str]:
    """Articles readers have already had. We collect two days of news daily, so stories would repeat."""
    recent = session.scalars(select(Issue.content).where(
        Issue.track == track.slug, Issue.approved_at.is_not(None))
        .order_by(Issue.issue_date.desc()).limit(issues))
    covered = set()
    for saved in recent:
        content = IssueContent.model_validate_json(saved)
        covered |= {i for story in content.stories for i in story.article_ids}
        covered |= {hit.article_id for hit in content.quick_hits}
    return covered


def run_daily(sessions, mailer: Mailer, client_runner, track: Track, day: date,
              days_of_news: int = 2) -> Issue:
    """Writes today's issue and asks for approval. client_runner(fn) runs fn(client, model) with the fallback."""
    if not config.REVIEW_EMAIL:  # Checked first, before paying for an issue nobody can approve
        raise ValueError("REVIEW_EMAIL is not set")
    log = RunLog()
    with sessions() as session:
        issue = find_issue(session, track, day)
        if issue:
            log.note(f"Issue for {track.name} on {day} already exists; skipping generation")
        else:
            news = asyncio.run(collect(SOURCES, days=days_of_news))
            covered = already_covered(session, track)
            articles = [a for a in news.articles if a.id not in covered]
            log.note(f"Collected {len(articles)} new articles, {len(news.failures)} sources failed")
            if not articles:
                raise RuntimeError("No new articles today")
            model, content = client_runner(lambda client, m: write_issue(client, m, track, articles, log))
            issue = save_issue(session, track, day, content, articles)
            log.note(f"Saved issue {issue.id} ({model}, {sum(log.tokens.values()):,} tokens: {log.tokens})")
        if issue.approved_at is None:
            request_review(mailer, issue)
            log.note("Asked the reviewer for approval")
        return issue


def send_today(sessions, mailer: Mailer, track: Track, day: date, pause: float = 0) -> int:
    """Sends the day's issue if it was approved. Returns how many sends failed."""
    log = RunLog()
    with sessions() as session:
        issue = find_issue(session, track, day)
        if issue is None or issue.approved_at is None:
            log.note(f"No approved issue for {track.name} on {day}; nothing sent")
            return 0
        return send_issue(session, mailer, issue, log, pause)
