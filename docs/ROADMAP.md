# Playcards roadmap

**Goal:** spot new movements in AI, and for each new technology, build and explain a small working proof of concept (POC).

## Architecture

Two teams of agents. Plain code passes work between them, so every hand-off is predictable and testable.

```
                         Orchestrator (code)
                 ┌───────────────┴────────────────┐
           SCOUT TEAM                       BUILDER TEAM
   Collector (code: feeds)          Planner   (designs a tiny POC)
   Scout     (picks new tech)  ──▶  Coder     (writes it)
   Reader    (reads full pages)     Runner    (code: runs it in a Docker sandbox)
   Fact-checker (verifies claims)   Reviewer  (judges it, sends it back)
                │                   Teacher   (lesson + postcard)
          Tech Brief  ─────────────────▶ │
          (contract)                 POC + lesson ──▶ Website
```

The **Tech Brief** is the contract between the teams. Each team can be built, tested and improved on its own.

## Feedback loops

| Loop | Where | Stops when |
|---|---|---|
| Think → act → observe | Inside every agent | It submits an answer, or hits its step limit |
| Validation retry | Agent output fails its schema | Valid output, or 3 tries |
| Fact-check | Fact-checker → Scout | Claims supported, or the brief is dropped |
| Fix loop | Runner errors → Coder | Code runs and tests pass, or N attempts |
| Evaluator-optimizer | Reviewer → Coder / Teacher | Rubric passes, or N rounds |
| Human feedback | Readers rate pages | Ratings become new eval cases |
| Development loop | Evals → you change prompts | Scores stop improving |

Every loop has a limit. An agent that is not limited can loop forever and spend your money.

## Evals for each agent

| Agent | What we measure | How |
|---|---|---|
| Collector | Sources working, no bad links | Unit tests (done) and source health |
| Scout | Does it pick real new tech? (precision and recall) | A labelled set of real articles you mark yourself |
| Reader / Scout | Is the brief faithful to the article? | An LLM judge with a strict rubric, checked against your labels |
| Fact-checker | Does it catch false claims? | Plant known false claims and count how many it catches |
| Planner | Is the POC small, safe and buildable? | Rubric judge |
| Coder + Runner | Does the code run? | Execution: tests pass, and attempts needed to get there |
| Teacher | Is it correct, clear and at the right level? | Rubric judge and your own ratings |
| Whole system | Success rate, cost per POC, time, tool errors | Traces from every run |

**Offline evals** run on fixed data before a change ships. **Online evals** watch real traffic after it ships. A change that lowers the offline score does not ship.

## Phases

| # | Phase | What you learn |
|---|---|---|
| 0 | Collector | Pipelines, contracts, handling failure (done) |
| 1 | Agent loop + Scout | Tool calling, loops, traces, untrusted input |
| 2 | Golden dataset + Scout eval | Labelling, precision and recall, regression testing |
| 3 | Reader + Fact-checker | Grounding, citations, LLM-as-judge |
| 4 | Builder team + Docker sandbox | Code agents, safe execution, fix loops |
| 5 | Teacher + Reviewer | Evaluator-optimizer, rubrics |
| 6 | Orchestrator + evals in CI | Multi-agent hand-offs, automated quality gates |
| 7 | Deploy v1: GitHub Actions + Pages | Scheduled batch jobs, secrets, static hosting |
| 8 | Deploy v2: API + queue + workers | Multiple users, rate limits, tracing dashboards, load tests, cost limits |
| 9 | Rebuild one team with a framework | What frameworks save you, and what they hide |

## Rules that apply everywhere

- **Web pages are untrusted.** A page can contain instructions aimed at our agents (prompt injection), so tools mark page text as data, and agents can only fetch URLs we collected.
- **Generated code never runs on your machine directly.** It runs in a Docker container with no network access and limits on time and memory.
- **Every run is traced:** each step, tool call, token count and duration.
