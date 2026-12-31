"""When things happen. Everything is in Indian time, so an "issue date" means the reader's date."""

from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving, so a fixed offset is enough
SEND_AT = time(12, 0)
LAST_SEND = time(17, 30)  # The hourly catch-up runs in .github/workflows/send.yml stop after this


def now_ist() -> datetime:
    return datetime.now(IST)


def today() -> date:
    return now_ist().date()


def seconds_until_send(at: datetime) -> float:
    """0 once it is noon or later."""
    return max(0.0, (datetime.combine(at.date(), SEND_AT, IST) - at).total_seconds())


def will_be_emailed(issue_date: date, at: datetime) -> bool:
    """Whether an issue approved at this moment still goes out today."""
    return issue_date == at.date() and at.time() < LAST_SEND
