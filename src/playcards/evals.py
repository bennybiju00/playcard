"""Offline eval for the Scout: score its picks against human labels on a frozen snapshot."""

import json
import statistics
import time
from pathlib import Path

import httpx
from pydantic import BaseModel

from playcards.agent import AgentFailed
from playcards.collector import HEADERS
from playcards.models import Article
from playcards.scout import ScoutReport, fetch_page_text, run_scout


class Snapshot(BaseModel):
    """Articles plus their page text, frozen. Live pages change; an eval must not."""

    created: str
    articles: list[Article]
    pages: dict[str, str]


def make_snapshot(articles: list[Article]) -> Snapshot:
    pages = {}
    with httpx.Client(headers=HEADERS, timeout=20, follow_redirects=True) as http:
        for article in articles:
            try:
                pages[article.id] = fetch_page_text(http, str(article.url))
            except httpx.HTTPError:
                pass  # The agent sees the same "could not fetch" it would see live
    return Snapshot(created=time.strftime("%Y-%m-%d"), articles=articles, pages=pages)


def score_run(report: ScoutReport, labels: dict[str, str]) -> dict:
    """A pick is correct if any article it cites is labelled y; wrong if all are labelled n."""
    correct = wrong = unlabelled = 0
    for brief in report.briefs:
        found = [labels.get(i) for i in brief.article_ids]
        if "y" in found:
            correct += 1
        elif all(label == "n" for label in found):
            wrong += 1
        else:
            unlabelled += 1
    judged = correct + wrong
    available = sum(label == "y" for label in labels.values())
    return {
        "picks": len(report.briefs),
        "correct": correct,
        "wrong": wrong,
        "unlabelled": unlabelled,
        # Of the picks we can judge, how many were right?
        "precision": correct / judged if judged else None,
        # Of the best possible number of picks (max 3), how many did it find?
        "recall_at_3": correct / min(3, available) if available else None,
        # On a day with nothing buildable, the right answer is no picks
        "correct_empty": (available == 0 and not report.briefs) if available == 0 else None,
    }


def mean(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return round(statistics.mean(values), 2) if values else None


def eval_scout(client, model: str, snapshot: Snapshot, labels: dict[str, str], runs: int) -> dict:
    """Run several times: the same prompt can give different answers each run."""
    results = []
    for _ in range(runs):
        try:
            result = run_scout(client, model, snapshot.articles, pages=snapshot.pages)
            results.append({**score_run(result.output, labels), "steps": result.steps,
                            "seconds": result.seconds, "input_tokens": result.input_tokens,
                            "output_tokens": result.output_tokens,
                            "picked": [b.title for b in result.output.briefs]})
        except AgentFailed:
            results.append({"failed": True})

    finished = [r for r in results if not r.get("failed")]
    precisions = [r["precision"] for r in finished if r["precision"] is not None]
    return {
        "model": model,
        "snapshot": snapshot.created,
        "runs": runs,
        "failed_runs": len(results) - len(finished),
        "precision": mean(precisions),
        # How much the score moves between runs. Large spread = small changes are noise
        "precision_spread": round(max(precisions) - min(precisions), 2) if precisions else None,
        "recall_at_3": mean([r["recall_at_3"] for r in finished]),
        "unlabelled_picks": sum(r["unlabelled"] for r in finished),
        "avg_steps": mean([r["steps"] for r in finished]),
        "avg_seconds": mean([r["seconds"] for r in finished]),
        "avg_input_tokens": mean([r["input_tokens"] for r in finished]),
        "results": results,
    }


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
