"""Sending email. Locally we save emails as files; in production a real provider sends them."""

import base64
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Protocol

import httpx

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


class MailError(RuntimeError):
    """An email could not be sent."""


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


class ResendMailer:
    """Really sends email, through Resend's web API."""

    URL = "https://api.resend.com/emails"
    ATTEMPTS = 3

    def __init__(self, api_key: str, sender: str, client: httpx.Client | None = None, sleep=time.sleep):
        self.api_key, self.sender, self.sleep = api_key, sender, sleep
        self.client = client or httpx.Client(timeout=10)

    def send(self, email: Email) -> None:
        body = {"from": self.sender, "to": [email.to], "subject": email.subject, "html": email.html}
        if email.headers:
            body["headers"] = email.headers
        if email.attachments:  # JSON can only hold text, so files are encoded as base64
            body["attachments"] = [{"filename": a.filename, "content": base64.b64encode(a.content).decode()}
                                   for a in email.attachments]
        # Same key on every retry: if the first try did arrive, Resend does not send it twice
        headers = {"Authorization": f"Bearer {self.api_key}", "Idempotency-Key": str(uuid.uuid4())}

        for attempt in range(1, self.ATTEMPTS + 1):
            wait = attempt
            try:
                response = self.client.post(self.URL, json=body, headers=headers)
            except httpx.TransportError as error:
                problem, temporary = type(error).__name__, True
            else:
                if response.is_success:
                    return
                try:
                    details = response.json()
                except ValueError:
                    details = {}
                name = details.get("name", "")
                problem = f"{response.status_code} {name}: {details.get('message', '')}"
                # Retrying fixes "too fast" and server trouble, but not a used-up quota or a bad key
                temporary = (response.status_code >= 500
                             or name in {"rate_limit_exceeded", "concurrent_idempotent_requests"})
                retry_after = response.headers.get("retry-after", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), 5)
            if not temporary or attempt == self.ATTEMPTS:
                raise MailError(f"Resend: {problem}")
            self.sleep(wait)


def get_mailer() -> Mailer:
    if config.MAILER == "resend":
        if not config.RESEND_API_KEY:
            raise ValueError("MAILER is resend, but RESEND_API_KEY is not set")
        return ResendMailer(config.RESEND_API_KEY, config.MAIL_FROM)
    if config.MAILER == "outbox":
        return OutboxMailer()
    raise ValueError(f"Unknown MAILER {config.MAILER!r}")
