"""Settings come from environment variables: .env on your laptop, Secret Manager in the cloud.

The same code runs in both places; only the settings differ.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(".env"))

DATABASE_URL = os.environ.get("DATABASE_URL", "")
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080").rstrip("/")
MAILER = os.environ.get("MAILER", "outbox")
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
# Resend's test sender only delivers to your own Resend account's address
MAIL_FROM = (os.environ.get("MAIL_FROM") or "Playcards <onboarding@resend.dev>").strip()
# Who gets each new issue first, to approve it
REVIEW_EMAIL = os.environ.get("REVIEW_EMAIL", "").strip()
OUTBOX_DIR = Path(os.environ.get("OUTBOX_DIR", "data/outbox"))
