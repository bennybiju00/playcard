"""Tracks are the newsletters people can subscribe to. One issue is written per track per day."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    slug: str
    name: str
    audience: str  # Tells the writing agents who they are writing for
    active: bool = True


TRACKS = {
    t.slug: t
    for t in [
        Track("ai-engineer", "AI Engineer",
              "Software engineers who build products with LLMs: agents, RAG, evals, deployment."),
        Track("ml-engineer", "ML Engineer",
              "Engineers who train, fine-tune and serve models.", active=False),
        Track("gtm-engineer", "GTM Engineer",
              "Go-to-market engineers who automate sales and marketing with AI.", active=False),
    ]
}

ACTIVE_TRACKS = [t for t in TRACKS.values() if t.active]
