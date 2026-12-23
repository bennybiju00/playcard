import runpy
from pathlib import Path

from fastapi.testclient import TestClient

from playcards import config


def test_vercel_entrypoint_serves_the_site(sessions, database_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", database_url)
    monkeypatch.setattr(config, "MAILER", "outbox")
    monkeypatch.setattr(config, "OUTBOX_DIR", tmp_path)
    app = runpy.run_path(str(Path(__file__).parents[1] / "src" / "main.py"))["app"]
    client = TestClient(app)
    for path in ("/", "/healthz", "/static/pages.css"):
        assert client.get(path).status_code == 200
