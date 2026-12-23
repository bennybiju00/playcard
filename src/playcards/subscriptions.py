"""Subscribe, confirm and unsubscribe. Kept apart from the website so the rules are easy to test."""

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from playcards import config
from playcards.db import Status, Subscriber, now
from playcards.mailer import Email, Mailer
from playcards.tracks import TRACKS


def subscribe(session: Session, mailer: Mailer, email: str, track: str) -> None:
    """Always behaves the same from the outside, so the site never reveals who is subscribed."""
    email = email.strip().lower()
    if track not in TRACKS or not TRACKS[track].active:
        raise ValueError("Unknown track")

    subscriber = session.scalar(select(Subscriber).where(Subscriber.email == email))
    if subscriber is None:
        subscriber = Subscriber(email=email, track=track, token=secrets.token_urlsafe(32))
        session.add(subscriber)
    elif subscriber.status == Status.ACTIVE:
        session.commit()
        return  # Already subscribed: send nothing, so nobody can spam them through our form
    else:
        subscriber.track = track
        subscriber.status = Status.PENDING
    session.commit()

    # Double opt-in: nothing is sent until the owner of the address clicks this link
    link = f"{config.BASE_URL}/confirm/{subscriber.token}"
    mailer.send(Email(
        to=email,
        subject="Confirm your Playcards subscription",
        html=f"<p>Click to start getting the {TRACKS[track].name} newsletter:</p>"
             f'<p><a href="{link}">Confirm my subscription</a></p>'
             "<p>If you did not sign up, ignore this email and nothing will happen.</p>",
    ))


def find(session: Session, token: str) -> Subscriber | None:
    return session.scalar(select(Subscriber).where(Subscriber.token == token))


def confirm(session: Session, token: str) -> Subscriber | None:
    subscriber = find(session, token)
    if subscriber and subscriber.status == Status.PENDING:
        subscriber.status = Status.ACTIVE
        subscriber.confirmed_at = now()
        session.commit()
    return subscriber


def unsubscribe(session: Session, token: str) -> Subscriber | None:
    subscriber = find(session, token)
    if subscriber and subscriber.status != Status.UNSUBSCRIBED:
        subscriber.status = Status.UNSUBSCRIBED
        subscriber.unsubscribed_at = now()
        session.commit()
    return subscriber
