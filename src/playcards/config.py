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
OUTBOX_DIR = Path(os.environ.get("OUTBOX_DIR", "data/outbox"))
