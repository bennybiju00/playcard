"""The website: sign up, confirm, unsubscribe, read past issues."""

import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from playcards import config, schedule, subscriptions
from playcards.db import Issue, Status, Subscriber, make_sessionmaker
from playcards.mailer import MailError, Mailer, get_mailer
from playcards.newsletter.review import approve, review_html
from playcards.tracks import ACTIVE_TRACKS, TRACKS

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")  # Escapes HTML by default
check_email = TypeAdapter(EmailStr)
logger = logging.getLogger(__name__)
COOKIE = "playcards_subscriber"


def remember(response: Response, token: str) -> Response:
    """Lets this browser open its own settings. Only set by a link we emailed, so it proves ownership."""
    response.set_cookie(COOKIE, token, max_age=365 * 24 * 3600, httponly=True,  # Scripts cannot read it
                        secure=config.BASE_URL.startswith("https://"),
                        samesite="lax")  # Other websites cannot submit our forms with it
    return response


def forget(response: Response) -> Response:
    response.delete_cookie(COOKIE)
    return response


def create_app(sessions: sessionmaker | None = None, mailer: Mailer | None = None) -> FastAPI:
    """Building the app in a function lets tests pass in a test database and a fake mailer."""
    app = FastAPI(title="Playcards", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    sessions = sessions or make_sessionmaker()
    mailer = mailer or get_mailer()

    def db():
        with sessions() as session:
            yield session

    def page(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
        context.setdefault("remembered", COOKIE in request.cookies)
        # Pages can be personal, so no shared cache may keep one and show it to someone else
        return templates.TemplateResponse(request, name, context, status_code=status_code,
                                          headers={"Cache-Control": "private, no-store"})

    def current(request: Request, session: Session) -> Subscriber | None:
        """The active subscriber this browser belongs to, if any."""
        token = request.cookies.get(COOKIE)
        subscriber = subscriptions.find(session, token) if token else None
        return subscriber if subscriber and subscriber.status == Status.ACTIVE else None

    def latest_issue(session: Session) -> Issue | None:
        return session.scalar(select(Issue).where(Issue.approved_at.is_not(None))
                              .order_by(Issue.issue_date.desc(), Issue.id.desc()).limit(1))

    def published(session: Session, issue_id: int) -> Issue:
        """Unapproved issues give the same 404 as missing ones, so nobody can tell one is waiting."""
        issue = session.get(Issue, issue_id)
        if issue is None or issue.approved_at is None:
            raise HTTPException(404)
        return issue

    def in_review(session: Session, token: str) -> Issue:
        issue = session.scalar(select(Issue).where(Issue.review_token == token))
        if issue is None:
            raise HTTPException(404)
        return issue

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, session: Session = Depends(db)):
        subscriber = current(request, session)
        return page(request, "index.html", tracks=ACTIVE_TRACKS, latest=latest_issue(session),
                    subscriber=subscriber, remembered=subscriber is not None)

    @app.post("/subscribe", response_class=HTMLResponse)
    def subscribe(request: Request, email: str = Form(), track: str = Form(),
                  session: Session = Depends(db)):
        try:
            check_email.validate_python(email)
            subscriptions.subscribe(session, mailer, email, track)
        except (ValidationError, ValueError):
            return page(request, "index.html", 400, tracks=ACTIVE_TRACKS, latest=latest_issue(session),
                        email=email, chosen_track=track,  # Keep what they typed so they can correct it
                        error="That email address doesn't look right. Check it and try again.")
        except (MailError, OSError):  # OSError: the outbox mailer could not write its file
            logger.exception("Could not send a confirmation email")
            return page(request, "index.html", 503, tracks=ACTIVE_TRACKS, latest=latest_issue(session),
                        email=email, chosen_track=track,
                        error="We couldn't send your confirmation email. Please try again in a few minutes.")
        # Same reply whether or not they were already subscribed: we never reveal who is on the list
        return page(request, "message.html", kind="inbox", title="Check your inbox",
                    message=f"If {email.strip().lower()} isn't subscribed yet, we sent it a confirmation link.",
                    steps=["Open the email from Playcards",
                           "Click \"Confirm my subscription\"",
                           "Your first issue arrives at 12 noon IST"],
                    hint="Can't find it? Look in your spam or promotions folder. "
                         "Already subscribed? You're all set: use the settings link in any issue "
                         "to manage your subscription.")

    @app.get("/confirm/{token}", response_class=HTMLResponse)
    def confirm(request: Request, token: str, session: Session = Depends(db)):
        subscriber = subscriptions.confirm(session, token)
        if subscriber is None or subscriber.status != Status.ACTIVE:
            return page(request, "message.html", 404, kind="error", title="Link not valid",
                        message="This link has expired or is not valid. Try signing up again.")
        return remember(page(request, "message.html", kind="success", title="You're subscribed", remembered=True,
                    message=f"The {TRACKS[subscriber.track].name} newsletter will arrive every day at 12 noon IST.",
                    hint="Tip: add our address to your contacts so the email never lands in spam.",
                    latest=latest_issue(session)), token)

    @app.get("/settings", response_class=HTMLResponse)
    def settings(request: Request, session: Session = Depends(db)):
        subscriber = current(request, session)
        if subscriber is None:
            return forget(page(request, "message.html", kind="inbox", title="Open your settings", remembered=False,
                               message="Use the \"Subscription settings\" link at the bottom of any Playcards email.",
                               hint="We don't use passwords. The link in your email proves the subscription is yours."))
        return page(request, "settings.html", subscriber=subscriber, track=TRACKS[subscriber.track])

    @app.get("/settings/{token}")
    def open_settings(token: str, session: Session = Depends(db)):
        """The link in emails. Redirects so the secret token does not stay in the address bar."""
        response = RedirectResponse("/settings", status_code=303)
        return remember(response, token) if subscriptions.find(session, token) else response

    @app.post("/settings/unsubscribe", response_class=HTMLResponse)
    def unsubscribe_here(request: Request, session: Session = Depends(db)):
        subscriber = current(request, session)
        if subscriber is None:
            return RedirectResponse("/settings", status_code=303)
        subscriptions.unsubscribe(session, subscriber.token)
        return unsubscribed(request)

    @app.post("/settings/forget")
    def forget_browser():
        return forget(RedirectResponse("/", status_code=303))

    def unsubscribed(request: Request) -> Response:
        return forget(page(request, "message.html", kind="bye", title="You're unsubscribed", remembered=False,
                           message="You won't get any more emails from us. Changed your mind? "
                                   "You can sign up again any time."))

    @app.get("/unsubscribe/{token}", response_class=HTMLResponse)
    def unsubscribe_page(request: Request, token: str):
        # Only a page with a button: email scanners open links, and a GET must never unsubscribe anyone
        return page(request, "unsubscribe.html", token=token)

    @app.post("/unsubscribe/{token}", response_class=HTMLResponse)
    def unsubscribe(request: Request, token: str, session: Session = Depends(db)):
        # Also used by email apps' one-click "Unsubscribe" button (the List-Unsubscribe header)
        if subscriptions.unsubscribe(session, token) is None:
            return page(request, "message.html", 404, kind="error", title="Link not valid",
                        message="This link is not valid.")
        return unsubscribed(request)

    @app.get("/issues", response_class=HTMLResponse)
    def archive(request: Request, session: Session = Depends(db)):
        issues = session.scalars(select(Issue).where(Issue.approved_at.is_not(None))
                                 .order_by(Issue.issue_date.desc()).limit(60)).all()
        return page(request, "issues.html", issues=issues, tracks=TRACKS)

    @app.get("/issues/{issue_id}", response_class=HTMLResponse)
    def read_issue(issue_id: int, session: Session = Depends(db)):
        issue = published(session, issue_id)
        return HTMLResponse(issue.html)  # Built by our renderer, which escapes all AI-written text

    @app.get("/issues/{issue_id}/diagram.png")
    def diagram(issue_id: int, session: Session = Depends(db)):
        issue = published(session, issue_id)
        # Email apps fetch this image every time an email is opened: let them cache it
        return Response(issue.diagram_png, media_type="image/png",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get("/issues/{issue_id}/study-guide.pdf")
    def study_guide(issue_id: int, session: Session = Depends(db)):
        issue = published(session, issue_id)
        return Response(issue.pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="playcards-{issue.issue_date}.pdf"'})

    @app.get("/review/{token}", response_class=HTMLResponse)
    def review(token: str, session: Session = Depends(db)):
        # Only shows a button: email scanners open links, and a GET must never approve anything
        issue = in_review(session, token)
        action = ("<b>Approved.</b>" if issue.approved_at else
                  f'<form method="post" action="/review/{token}" style="margin:0">'
                  '<b>Not approved yet.</b> Check the stories, lesson and sources first. '
                  '<button style="font-size:16px;padding:10px 18px;margin-left:8px">Approve</button></form>')
        banner = ('<div style="position:sticky;top:0;background:#fff4d6;padding:16px 20px;'
                  f'font-family:Arial,sans-serif">{action}</div>')
        return HTMLResponse(review_html(issue, banner), headers={"Cache-Control": "private, no-store"})

    @app.post("/review/{token}", response_class=HTMLResponse)
    def approve_issue(request: Request, token: str, session: Session = Depends(db)):
        issue = in_review(session, token)
        approve(session, issue)
        emailed = schedule.will_be_emailed(issue.issue_date, schedule.now_ist())
        return page(request, "message.html", kind="success", title="Approved", latest=issue,
                    message="It's on the website now. " + (
                        "Subscribers get it at 12 noon IST, or within about an hour if noon has passed."
                        if emailed else "It's too late to email this one, so it's only on the website."))

    @app.get("/review/{token}/diagram.png")
    def review_diagram(token: str, session: Session = Depends(db)):
        return Response(in_review(session, token).diagram_png, media_type="image/png",
                        headers={"Cache-Control": "private, no-store"})

    @app.get("/healthz")
    def health(session: Session = Depends(db)):
        # Cloud Run and uptime monitors call this to check the app and its database are working
        session.execute(text("select 1"))
        return {"ok": True}

    return app
