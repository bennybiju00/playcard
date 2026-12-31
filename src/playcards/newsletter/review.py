"""A person approves every issue before readers see it.

Kept apart from the agents, so the website can use it without loading any AI libraries.
"""

from sqlalchemy.orm import Session

from playcards import config
from playcards.db import Issue, now
from playcards.mailer import Attachment, Email, Mailer

BODY = '<body style="margin:0;background:#ffffff">'  # The review banner goes right after this
FOOTER = "<!--FOOTER-->"  # Replaced per subscriber with their own unsubscribe link


def review_html(issue: Issue, banner: str) -> str:
    """The issue as readers will see it, with a banner on top.

    Its image and links point at the review pages, because the public ones do not exist until approval.
    """
    public, private = f"{config.BASE_URL}/issues/{issue.id}", f"{config.BASE_URL}/review/{issue.review_token}"
    return (issue.html.replace(f'"{public}', f'"{private}').replace(FOOTER, "")
            .replace(BODY, BODY + banner, 1))


def request_review(mailer: Mailer, issue: Issue) -> None:
    link = f"{config.BASE_URL}/review/{issue.review_token}"
    banner = (f'<div style="background:#fff4d6;padding:16px 20px;font-family:Arial,sans-serif;font-size:15px">'
              f'<b>Waiting for your approval.</b> Nobody else has this yet. If you do nothing, it is not sent.<br>'
              f'<a href="{link}">Review and approve</a></div>')
    mailer.send(Email(
        to=config.REVIEW_EMAIL, subject=f"[Approve] {issue.subject}", html=review_html(issue, banner),
        attachments=[Attachment(f"playcards-{issue.issue_date}.pdf", issue.pdf, "application/pdf")]))


def approve(session: Session, issue: Issue) -> None:
    if issue.approved_at is None:
        issue.approved_at = now()
        session.commit()
