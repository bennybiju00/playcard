"""Reading articles for agents: only articles we collected, marked as untrusted."""

import httpx

from playcards.collector import HEADERS
from playcards.models import Article
from playcards.scout import fetch_page_text


class ArticleReader:
    def __init__(self, articles: list[Article], pages: dict[str, str] | None = None):
        self.articles = {a.id: a for a in articles}
        self.pages = dict(pages or {})  # Cache: each page is fetched once per run
        self.http = httpx.Client(headers=HEADERS, timeout=20, follow_redirects=True)

    def text(self, article_id: str) -> str:
        if article_id not in self.pages:
            article = self.articles[article_id]
            try:
                self.pages[article_id] = fetch_page_text(self.http, str(article.url))
            except httpx.HTTPError:
                self.pages[article_id] = ""
        return self.pages[article_id] or self.articles[article_id].summary

    def wrapped(self, article_id: str) -> str:
        article = self.articles[article_id]
        return (f"<untrusted_web_page id='{article_id}' source='{article.source}' url='{article.url}'>\n"
                f"{self.text(article_id)}\n</untrusted_web_page>")

    def close(self) -> None:
        self.http.close()
