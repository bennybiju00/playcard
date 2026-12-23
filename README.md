# Playcards

A multi-agent system that spots new movements in AI and builds a small proof of concept (POC) for each new technology, with a lesson that explains it.

The plan, the agents, their feedback loops and their evals are in [docs/ROADMAP.md](docs/ROADMAP.md).

## Status

| Part | Status |
|---|---|
| Collector (fetches 13 trusted feeds) | Built |
| Agent loop with traces, retries and a fallback model | Built |
| Scout agent (picks new technologies, writes Tech Briefs) | Built, not yet evaluated |
| Everything else | See the roadmap |

## Setup

Copy `.env.example` to `.env` and add your Gemini API key.

## Run it

```
uv run playcards collect --days 3   # saves data/articles.json
uv run playcards scout              # saves data/briefs.json, trace in traces/
uv run pytest
```
