import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx

from playcards.collector import canonical_url, clean_text, collect
from playcards.models import Source, SourceKind

GOOD = Source(name="Good", url="https://good.test/feed", kind=SourceKind.LAB)
BROKEN = Source(name="Broken", url="https://broken.test/feed", kind=SourceKind.LAB)


def item(title: str, link: str, age_days: float) -> str:
    date = format_datetime(datetime.now(UTC) - timedelta(days=age_days))
    return f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate></item>"


def run(*items: str, sources: list[Source] = [GOOD], **options):
    body = f'<rss version="2.0"><channel>{"".join(items)}</channel></rss>'

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "broken.test":
            return httpx.Response(500)
        return httpx.Response(200, text=body)

    return asyncio.run(collect(sources, transport=httpx.MockTransport(respond), **options))


def test_clean_text_removes_html():
    assert clean_text("<p>Fast &amp;\n <b>small</b></p>") == "Fast & small"


def test_canonical_url_drops_tracking_but_keeps_real_parameters():
    assert canonical_url("https://a.test/x?id=7&utm_source=rss#top") == "https://a.test/x?id=7"


def test_old_and_future_articles_are_skipped():
    result = run(
        item("New", "https://a.test/new", 1),
        item("Old", "https://a.test/old", 30),
        item("Future", "https://a.test/future", -2),
    )
    assert [a.title for a in result.articles] == ["New"]


def test_same_story_with_tracking_link_appears_once():
    result = run(
        item("Story", "https://a.test/s", 1),
        item("Story", "https://a.test/s?utm_source=rss", 1),
    )
    assert len(result.articles) == 1


def test_unsafe_links_are_skipped():
    assert run(item("Bad", "javascript:alert(1)", 1)).articles == []


def test_limit_keeps_the_newest():
    result = run(
        item("Older", "https://a.test/1", 2), item("Newer", "https://a.test/2", 1), per_source=1
    )
    assert [a.title for a in result.articles] == ["Newer"]


def test_one_broken_source_does_not_stop_the_others():
    result = run(item("Story", "https://a.test/s", 1), sources=[BROKEN, GOOD])
    assert len(result.articles) == 1
    assert [f.source for f in result.failures] == ["Broken"]
