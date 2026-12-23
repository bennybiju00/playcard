"""The data shapes that agents pass to each other."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, HttpUrl


class SourceKind(StrEnum):
    """What a source can be trusted for. The fact-checker will rely on this."""

    LAB = "lab"  # Authoritative on what it released, biased about how good it is
    JOURNALISM = "journalism"  # Independent, but second-hand
    RESEARCH = "research"  # Detailed, but arXiv papers are not peer reviewed


class Source(BaseModel):
    name: str
    url: str
    kind: SourceKind


class Article(BaseModel):
    id: str  # Derived from the URL, so the same story always gets the same id
    title: str
    url: HttpUrl
    source: str
    kind: SourceKind
    published: datetime
    summary: str


class SourceFailure(BaseModel):
    source: str
    error: str


class CollectionResult(BaseModel):
    collected_at: datetime
    articles: list[Article]
    failures: list[SourceFailure]
