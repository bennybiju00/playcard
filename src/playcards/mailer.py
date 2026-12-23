"""Sending email. Locally we save emails as files; in production a real provider sends them."""

import json
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

from playcards import config


@dataclass
class Attachment:
    filename: str
    content: bytes
    content_type: str


@dataclass
class Email:
    to: str
    subject: str
    html: str
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[Attachment] = field(default_factory=list)


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


class OutboxMailer:
    """Writes each email to data/outbox so you can open it in a browser. Nothing leaves your laptop."""

    def __init__(self, folder=None):
        self.folder = folder or config.OUTBOX_DIR

    def send(self, email: Email) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{re.sub(r'[^a-z0-9]+', '-', email.to.lower())}"
        meta = json.dumps({"to": email.to, "subject": email.subject, "headers": email.headers})
        (self.folder / f"{name}.html").write_text(f"<!-- {meta} -->\n{email.html}", encoding="utf-8")
        for attachment in email.attachments:
            (self.folder / f"{name}-{attachment.filename}").write_bytes(attachment.content)


def get_mailer() -> Mailer:
    if config.MAILER == "outbox":
        return OutboxMailer()
    raise ValueError(f"Unknown MAILER {config.MAILER!r}")
