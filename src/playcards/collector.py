"""Stage 1: fetch recent articles. Plain code, with no LLM involved."""

import asyncio
import calendar
import hashlib
import html
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx

from playcards.models import Article, CollectionResult, Source, SourceFailure

MAX_SUMMARY_CHARS = 2000
HEADERS = {"User-Agent": "playcards/0.1 (RSS reader)"}


def clean_text(raw: str) -> str:
    """Remove HTML tags and extra whitespace. Every character costs LLM tokens later."""
    without_tags = re.sub(r"<[^>]+>", " ", raw)
    return " ".join(html.unescape(without_tags).split())


def canonical_url(url: str) -> str:
    """Drop tracking parameters so one story has exactly one URL."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def parse_feed(
    content: bytes, source: Source, since: datetime, until: datetime, limit: int
) -> list[Article]:
    """Turn raw feed bytes into the newest articles between `since` and `until`."""
    feed = feedparser.parse(content)
    if not feed.entries:
        raise ValueError("feed has no entries")

    articles = {}
    for entry in feed.entries:
        date = entry.get("published_parsed") or entry.get("updated_parsed")
        link, title = entry.get("link", ""), clean_text(entry.get("title", ""))
        if not date or not title or not link.startswith(("https://", "http://")):
            continue

        published = datetime.fromtimestamp(calendar.timegm(date), UTC)
        if not since <= published <= until:
            continue

        url = canonical_url(link)
        article_id = hashlib.sha256(url.encode()).hexdigest()[:12]
        articles[article_id] = Article(
            id=article_id,
            title=title,
            url=url,
            source=source.name,
            kind=source.kind,
            published=published,
            summary=clean_text(entry.get("summary", ""))[:MAX_SUMMARY_CHARS],
        )
    return sorted(articles.values(), key=lambda a: a.published, reverse=True)[:limit]


async def collect(
    sources: list[Source],
    days: int = 3,
    per_source: int = 10,
    transport: httpx.AsyncBaseTransport | None = None,  # Lets tests fake the network
) -> CollectionResult:
    """Fetch all sources at once. One broken source never stops the others."""
    now = datetime.now(UTC)
    since = now - timedelta(days=days)

    async with httpx.AsyncClient(
        headers=HEADERS, timeout=20, follow_redirects=True, transport=transport
    ) as client:

        async def fetch(source: Source) -> list[Article] | SourceFailure:
            try:
                response = await client.get(source.url)
                response.raise_for_status()
                return parse_feed(response.content, source, since, now, per_source)
            except (httpx.HTTPError, ValueError) as error:
                return SourceFailure(source=source.name, error=f"{type(error).__name__}: {error}")

        results = await asyncio.gather(*(fetch(source) for source in sources))

    articles = {a.id: a for r in results if isinstance(r, list) for a in r}
    return CollectionResult(
        collected_at=now,
        articles=sorted(articles.values(), key=lambda a: a.published, reverse=True),
        failures=[r for r in results if isinstance(r, SourceFailure)],
    )
