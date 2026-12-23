"""The website: sign up, confirm, unsubscribe, read past issues."""

from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from playcards import subscriptions
from playcards.db import Issue, Status, make_sessionmaker
from playcards.mailer import Mailer, get_mailer
from playcards.tracks import ACTIVE_TRACKS, TRACKS

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")  # Escapes HTML by default
check_email = TypeAdapter(EmailStr)


def create_app(sessions: sessionmaker | None = None, mailer: Mailer | None = None) -> FastAPI:
    """Building the app in a function lets tests pass in a test database and a fake mailer."""
    app = FastAPI(title="Playcards", docs_url=None, redoc_url=None)
    sessions = sessions or make_sessionmaker()
    mailer = mailer or get_mailer()

    def db():
        with sessions() as session:
            yield session

    def page(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
        return templates.TemplateResponse(request, name, context, status_code=status_code)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return page(request, "index.html", tracks=ACTIVE_TRACKS)

    @app.post("/subscribe", response_class=HTMLResponse)
    def subscribe(request: Request, email: str = Form(), track: str = Form(),
                  session: Session = Depends(db)):
        try:
            check_email.validate_python(email)
            subscriptions.subscribe(session, mailer, email, track)
        except (ValidationError, ValueError):
            return page(request, "index.html", 400, tracks=ACTIVE_TRACKS,
                        error="Please enter a valid email address and pick a track.")
        # Same reply whether or not they were already subscribed: we never reveal who is on the list
        return page(request, "message.html", title="Check your inbox",
                    message="We sent you a link. Click it to confirm your subscription.")

    @app.get("/confirm/{token}", response_class=HTMLResponse)
    def confirm(request: Request, token: str, session: Session = Depends(db)):
        subscriber = subscriptions.confirm(session, token)
        if subscriber is None or subscriber.status != Status.ACTIVE:
            return page(request, "message.html", 404, title="Link not valid",
                        message="This link is not valid. Try signing up again.")
        return page(request, "message.html", title="You're subscribed",
                    message=f"The {TRACKS[subscriber.track].name} newsletter will arrive every morning.")

    @app.get("/unsubscribe/{token}", response_class=HTMLResponse)
    def unsubscribe_page(request: Request, token: str):
        # Only a page with a button: email scanners open links, and a GET must never unsubscribe anyone
        return page(request, "unsubscribe.html", token=token)

    @app.post("/unsubscribe/{token}", response_class=HTMLResponse)
    def unsubscribe(request: Request, token: str, session: Session = Depends(db)):
        # Also used by email apps' one-click "Unsubscribe" button (the List-Unsubscribe header)
        if subscriptions.unsubscribe(session, token) is None:
            return page(request, "message.html", 404, title="Link not valid",
                        message="This link is not valid.")
        return page(request, "message.html", title="Unsubscribed",
                    message="You will not get any more emails from us.")

    @app.get("/issues", response_class=HTMLResponse)
    def archive(request: Request, session: Session = Depends(db)):
        issues = session.scalars(select(Issue).order_by(Issue.issue_date.desc()).limit(60)).all()
        return page(request, "issues.html", issues=issues, tracks=TRACKS)

    @app.get("/issues/{issue_id}", response_class=HTMLResponse)
    def read_issue(issue_id: int, session: Session = Depends(db)):
        issue = session.get(Issue, issue_id)
        if issue is None:
            raise HTTPException(404)
        return HTMLResponse(issue.html)  # Built by our renderer, which escapes all AI-written text

    @app.get("/healthz")
    def health(session: Session = Depends(db)):
        # Cloud Run and uptime monitors call this to check the app and its database are working
        session.execute(text("select 1"))
        return {"ok": True}

    return app
