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
from playcards.factcheck import check_report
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
    """Run several times: the same prompt can give different answers each run.

    Each run is scored twice, before and after the Fact-checker, so we can see what it adds.
    """
    results = []
    for _ in range(runs):
        try:
            scout = run_scout(client, model, snapshot.articles, pages=snapshot.pages)
            checked, details, check_tokens = check_report(
                client, model, scout.output, snapshot.articles, snapshot.pages)
            results.append({
                "before": score_run(scout.output, labels),
                "after": score_run(checked, labels),
                "picked": [b.title for b in scout.output.briefs],
                "factcheck": details,
                "steps": scout.steps,
                "seconds": scout.seconds,
                "tokens": scout.input_tokens + scout.output_tokens + check_tokens,
            })
        except AgentFailed:
            results.append({"failed": True})

    finished = [r for r in results if not r.get("failed")]

    def summary(stage: str) -> dict:
        precisions = [r[stage]["precision"] for r in finished if r[stage]["precision"] is not None]
        return {
            "precision": mean(precisions),
            # How much the score moves between runs. Large spread = small changes are noise
            "precision_spread": round(max(precisions) - min(precisions), 2) if precisions else None,
            "recall_at_3": mean([r[stage]["recall_at_3"] for r in finished]),
            "wrong_picks": sum(r[stage]["wrong"] for r in finished),
            "correct_picks": sum(r[stage]["correct"] for r in finished),
        }

    return {
        "model": model,
        "snapshot": snapshot.created,
        "runs": runs,
        "failed_runs": len(results) - len(finished),
        "scout_only": summary("before"),
        "after_factcheck": summary("after"),
        "avg_tokens": mean([r["tokens"] for r in finished]),
        "results": results,
    }


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
