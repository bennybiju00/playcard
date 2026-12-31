"""Database tables and connection."""

import enum
from datetime import UTC, date, datetime

from sqlalchemy import (Date, DateTime, Enum, ForeignKey, LargeBinary, String, Text,
                        UniqueConstraint, create_engine, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from playcards import config


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Status(enum.StrEnum):
    PENDING = "pending"  # Signed up, has not clicked the confirmation link yet
    ACTIVE = "active"
    UNSUBSCRIBED = "unsubscribed"


class Subscriber(Base):
    __tablename__ = "subscribers"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    track: Mapped[str] = mapped_column(String(50))
    status: Mapped[Status] = mapped_column(Enum(Status, native_enum=False), default=Status.PENDING)
    # A long random secret in every link we email. Whoever has it controls this subscription
    token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Issue(Base):
    __tablename__ = "issues"
    # At most one issue per track per day, even if the daily job runs twice
    __table_args__ = (UniqueConstraint("track", "issue_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    track: Mapped[str] = mapped_column(String(50))
    issue_date: Mapped[date] = mapped_column(Date)
    subject: Mapped[str] = mapped_column(String(300))
    html: Mapped[str] = mapped_column(Text)  # Web version, without anyone's unsubscribe link
    content: Mapped[str] = mapped_column(Text)  # The agents' structured output, as JSON
    # Stored in the database, not on disk: cloud servers lose their files on every restart
    diagram_png: Mapped[bytes] = mapped_column(LargeBinary)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    # Empty until a person approves it. Until then it is not on the website and cannot be sent
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A secret, like a subscriber's token: whoever has it can read and approve this issue
    review_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Delivery(Base):
    __tablename__ = "deliveries"
    # Idempotency: if sending crashes and restarts, nobody gets the same issue twice
    __table_args__ = (UniqueConstraint("issue_id", "subscriber_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("issues.id"))
    subscriber_id: Mapped[int] = mapped_column(ForeignKey("subscribers.id"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def make_sessionmaker(url: str = "") -> sessionmaker:
    # pool_pre_ping checks a connection still works before using it: cloud databases close idle ones
    engine = create_engine(url or config.DATABASE_URL, pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)


def create_tables(sessions: sessionmaker) -> None:
    engine = sessions.kw["bind"]
    Base.metadata.create_all(engine)  # Only creates missing tables; it never changes existing ones
    with engine.begin() as connection:  # So columns added later need this. Safe to run again
        connection.execute(text("alter table issues add column if not exists approved_at timestamptz"))
        connection.execute(text("alter table issues add column if not exists review_token varchar(64) unique"))
