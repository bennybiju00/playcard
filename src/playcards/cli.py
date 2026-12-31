"""Command line entry point. Run `uv run playcards --help` to see the commands."""

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from playcards.collector import collect
from playcards.llm import DEFAULT_MODEL, with_fallback
from playcards.models import CollectionResult
from playcards.sources import SOURCES

ARTICLES = Path("data/articles.json")
SNAPSHOTS = Path("evals/snapshots")  # Full page text from news sites: kept out of git
LABELS = Path("evals/labels")


def main() -> None:
    # Windows terminals may not default to UTF-8, and headlines contain such characters
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(".env"))
    model_default = os.environ.get("PLAYCARDS_MODEL", DEFAULT_MODEL)

    parser = argparse.ArgumentParser(prog="playcards")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("collect", help="fetch recent AI news")
    p.add_argument("--days", type=int, default=3)

    p = commands.add_parser("scout", help="pick new technologies from collected news")
    p.add_argument("--model", default=model_default)

    commands.add_parser("snapshot", help="freeze collected articles and pages for evals")

    p = commands.add_parser("label", help="label a snapshot by hand")
    p.add_argument("snapshot", type=Path)
    p.add_argument("--restart", action="store_true", help="start over; old labels are kept as a backup")

    p = commands.add_parser("eval-scout", help="score the Scout against your labels")
    p.add_argument("snapshot", type=Path)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--model", default=model_default)

    p = commands.add_parser("daily", help="write today's issue and email it to the reviewer")
    p.add_argument("--track", default="ai-engineer")
    p.add_argument("--model", default=model_default)

    p = commands.add_parser("send", help="send today's issue, if approved; waits until noon IST")
    p.add_argument("--track", default="ai-engineer")

    commands.add_parser("init-db", help="create the database tables")
    p = commands.add_parser("web", help="run the website locally")
    p.add_argument("--port", type=int, default=8080)

    args = parser.parse_args()
    {
        "daily": lambda: daily_command(args.track, args.model),
        "send": lambda: send_command(args.track),
        "init-db": init_db_command,
        "web": lambda: web_command(args.port),
        "collect": lambda: collect_command(args.days),
        "scout": lambda: scout_command(args.model),
        "snapshot": snapshot_command,
        "label": lambda: label_command(args.snapshot, args.restart),
        "eval-scout": lambda: eval_command(args.snapshot, args.runs, args.model),
    }[args.command]()


def collect_command(days: int) -> None:
    result = asyncio.run(collect(SOURCES, days=days))
    ARTICLES.parent.mkdir(parents=True, exist_ok=True)
    ARTICLES.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    counts = Counter(article.source for article in result.articles)
    failed = {failure.source: failure.error for failure in result.failures}
    for source in SOURCES:
        status = f"FAILED: {failed[source.name]}" if source.name in failed else counts[source.name]
        print(f"{source.name:24} {status}")
    print(f"\n{len(result.articles)} articles saved to {ARTICLES}")
    if not result.articles:
        sys.exit("No articles collected")


def load_articles():
    return CollectionResult.model_validate_json(ARTICLES.read_text(encoding="utf-8")).articles


def scout_command(model: str) -> None:
    from playcards.scout import run_scout

    from playcards.factcheck import check_report

    articles = load_articles()

    def scout_then_check(client, m):
        scout = run_scout(client, m, articles)
        checked, details, _ = check_report(client, m, scout.output, articles)
        return scout, checked, details

    model, (result, checked, details) = with_fallback(model, scout_then_check)

    for detail in details:
        if not detail["approved"]:
            print(f"Fact-checker rejected: {detail['title']} (rules {detail['failed_rules']})")
    Path("data/briefs.json").write_text(checked.model_dump_json(indent=2), encoding="utf-8")
    if not checked.briefs:
        print("\nNothing buildable today.")
    for brief in checked.briefs:
        print(f"\n[{brief.category}] {brief.title}\n  What: {brief.what_it_is}\n  POC:  {brief.poc_idea}")
    print(
        f"\n{model}: Scout took {result.steps} steps, {result.seconds}s, "
        f"{result.input_tokens:,} input + {result.output_tokens:,} output tokens. Traces in traces/"
    )


def snapshot_command() -> None:
    from playcards.evals import make_snapshot, save_json

    snapshot = make_snapshot(load_articles())
    path = SNAPSHOTS / f"{snapshot.created}.json"
    save_json(path, snapshot.model_dump(mode="json"))
    print(f"{len(snapshot.articles)} articles, {len(snapshot.pages)} pages saved to {path}")
    print(f"Next: uv run playcards label {path.as_posix()}")


def labels_path(snapshot_path: Path) -> Path:
    return LABELS / snapshot_path.name


QUESTION = "Could a student install this or try it for free THIS WEEK, and build a small demo with it?"

LABEL_GUIDE = f"""You are writing the answer key that the Scout agent will be marked against.

For each article, answer one question:

    {QUESTION}

  y = yes: a new model, library or tool you could pip install, download or get a free API key for
  n = no:  news, opinion, politics, lawsuits, business, or tech that needs special access, a GPU or payment

Most articles are news, so expect mostly n. Only about 1 in 10 should be y.
The full rules:
"""


def label_command(snapshot_path: Path, restart: bool) -> None:
    from playcards.evals import Snapshot, save_json
    from playcards.scout import BUILDABLE_RULES

    snapshot = Snapshot.model_validate_json(snapshot_path.read_text(encoding="utf-8"))
    path = labels_path(snapshot_path)
    if restart and path.exists():
        backup = path.with_suffix(".old.json")
        path.replace(backup)
        print(f"Old labels moved to {backup}\n")
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    labels = saved.get("labels", {})

    print(LABEL_GUIDE + BUILDABLE_RULES + "\n")
    print("Keys: y = yes, n = no, s = skip for now, q = quit (answers so far are saved)\n")
    todo = [a for a in snapshot.articles if a.id not in labels]
    if not todo:
        print("Everything is already labelled. Add --restart to start over.")
    for number, article in enumerate(todo, start=1):
        print(f"\n--- {number}/{len(todo)}  {article.source} ({article.kind})")
        print(f"{article.title}\n{article.summary[:400]}\n{article.url}")
        answer = ""
        while answer not in {"y", "n", "s", "q"}:
            answer = input(f"{QUESTION} [y/n/s/q] > ").strip().lower()
        if answer == "q":
            break
        if answer in {"y", "n"}:
            labels[article.id] = answer
            save_json(path, {"rules": BUILDABLE_RULES, "labels": labels})  # Saved after every answer

    count = Counter(labels.values())
    print(f"\n{len(labels)}/{len(snapshot.articles)} labelled ({count['y']} yes, {count['n']} no) in {path}")
    if len(labels) >= 10 and count["y"] > len(labels) / 2:
        # A sanity check on the answer key itself: labels need quality control too
        print("Warning: more than half are yes. Check that you are answering the question above, "
              "not 'is this about AI?'.")


def eval_command(snapshot_path: Path, runs: int, model: str) -> None:
    from playcards.evals import Snapshot, eval_scout, save_json

    snapshot = Snapshot.model_validate_json(snapshot_path.read_text(encoding="utf-8"))
    path = labels_path(snapshot_path)
    if not path.exists():
        sys.exit(f"No labels yet. Run: uv run playcards label {snapshot_path.as_posix()}")
    labels = json.loads(path.read_text(encoding="utf-8"))["labels"]

    model, report = with_fallback(model, lambda client, m: eval_scout(client, m, snapshot, labels, runs))
    out = Path("evals/results") / f"{time.strftime('%Y%m%d-%H%M%S')}-scout.json"
    save_json(out, report)

    print(f"model {report['model']}, {report['runs']} runs, {report['failed_runs']} failed, "
          f"avg {report['avg_tokens']} tokens per run\n")
    print(f"{'':16}{'precision':>10}{'spread':>8}{'recall@3':>10}{'right':>7}{'wrong':>7}")
    for stage in ("scout_only", "after_factcheck"):
        r = report[stage]
        print(f"{stage:16}{str(r['precision']):>10}{str(r['precision_spread']):>8}"
              f"{str(r['recall_at_3']):>10}{r['correct_picks']:>7}{r['wrong_picks']:>7}")
    for number, result in enumerate(report["results"], start=1):
        if result.get("failed"):
            print(f"\nrun {number}: FAILED")
            continue
        print(f"\nrun {number}:")
        for detail in result["factcheck"]:
            mark = "kept    " if detail["approved"] else f"REJECTED rules {detail['failed_rules']}"
            print(f"  {mark}  {detail['title']}")
            for quote in detail["evidence"]:
                print(f"            evidence: \"{quote[:150]}\"")
    print(f"\nFull results in {out}")


def init_db_command() -> None:
    from playcards.db import create_tables, make_sessionmaker

    create_tables(make_sessionmaker())
    print("Tables created")


def web_command(port: int) -> None:
    import uvicorn

    # --reload restarts the server when you save a file: handy while developing
    uvicorn.run("playcards.web:create_app", factory=True, host="127.0.0.1", port=port, reload=True)


def daily_command(track_slug: str, model: str) -> None:
    from playcards import schedule
    from playcards.db import make_sessionmaker
    from playcards.mailer import get_mailer
    from playcards.newsletter.daily import run_daily
    from playcards.tracks import TRACKS

    run_daily(make_sessionmaker(), get_mailer(), lambda run: with_fallback(model, run),
              TRACKS[track_slug], schedule.today())


def send_command(track_slug: str) -> None:
    from playcards import schedule
    from playcards.db import make_sessionmaker
    from playcards.mailer import get_mailer
    from playcards.newsletter.daily import send_today
    from playcards.tracks import TRACKS

    day = schedule.today()
    wait = schedule.seconds_until_send(schedule.now_ist())
    if wait:
        print(f"Waiting {wait / 60:.0f} minutes for noon IST", flush=True)
        time.sleep(wait)
    # The pause keeps us under Resend's limit on requests per second
    if failed := send_today(make_sessionmaker(), get_mailer(), TRACKS[track_slug], day, pause=0.6):
        sys.exit(f"{failed} emails failed; the next run tries them again")  # Marks the job red on GitHub
