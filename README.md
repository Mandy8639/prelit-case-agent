# prelit-case-agent

A personal-injury **pre-litigation case-workflow agent** on fully synthetic
cases, mirroring the pipeline a pre-lit operations platform runs: intake
qualification, records retrieval from a provider portal, medical chronology
building, grounded demand drafting behind an attorney-approval hold — and an
**operator-fed eval flywheel** that turns reviewed failures into new frozen
eval cases. Built for the Finch Legal MTS, Applied AI target. Not affiliated
with Finch. All data is synthetic; no real case or client data anywhere.

## Live demo

https://mandy8639.github.io/prelit-case-agent/ — the React dashboard served
from GitHub Pages (`main` branch, `/docs`), running entirely in the browser
from a frozen snapshot of the real eval results plus two full sample case
runs. No backend needed; when the FastAPI API is reachable the same data is
available under `/api/eval`.

## Pipeline (one long-horizon case run, checkpointed per stage)

1. **Intake** — a Pydantic AI agent extracts a structured case file
   (incident, liability signal, injuries, providers, insurer, SOL deadline /
   risk) from an intake-call *transcript* + intake form, plus a qualification
   recommendation. Low-confidence, liability-unclear/shared, or SOL-risk cases
   **HOLD** for operator review.
2. **Browser agent** — a Playwright (Python) agent drives the **bundled mock
   provider portal shipped in this repo** (`portal/server.py`, clearly
   labelled SIMULATED): form login with session state, case search,
   pagination, a mid-run portal failure with retry/recovery, and re-reading
   the case summary afterwards so **changed case facts** are observed.
3. **Document agent** — synthetic medical records/bills → structured
   chronology + bill summary, every event and bill carrying a verbatim source
   excerpt; flags treatment gaps, missing providers, and billing anomalies
   (duplicate bills, pre-incident bills, outlier amounts).
4. **Demand draft** — a Pydantic AI agent (large tier) drafts the narrative
   **only** from the chronology + bills; every factual claim is
   citation-checked against its source excerpt. The draft's terminal status
   is `HOLD_ATTORNEY_APPROVAL`: the agent **never sends a demand and never
   sets a demand amount** (Reliable Gate pattern).
5. **Eval flywheel (centrepiece)** — operator review stores human verdicts
   separately from automated verdicts; reviewed failures are converted into
   new candidate eval cases, the dataset version bumps (v1 → v2) with a new
   sha256 hash, and a baseline-vs-candidate regression gate re-runs in CI
   (checkpoint-eval-agent patterns: versioned registry, hash-locked datasets,
   failures traced to source excerpts).
6. **Routing + observability** — two-tier routing (small stub tier for
   extraction/browser/documents, large stub tier for demand drafting) with
   per-stage latency / nominal cost / quality measured on the eval set;
   JSONL traces per case run.

Checkpoint/resume per stage follows the durable-agent-workflows pattern
(SQLite checkpoint store; a resumed run never re-runs a checkpointed stage).

## Stack — what is actually in the code

- **Pydantic AI** — real `pydantic_ai.Agent` objects (`src/prelit/agents.py`)
  for intake extraction and demand drafting, run in stub mode on
  `FunctionModel` implementations backed by deterministic extractors/builders,
  so the full agent machinery (structured output validation, tool-call
  protocol) executes offline at $0.
- **Playwright** — real Chromium automation of the bundled portal
  (`src/prelit/browser_agent.py`), exercised by tests and the frozen eval.
- **FastAPI** backend (`src/prelit/api.py`), **React/TypeScript** dashboard
  (Vite, `base: "./"`).
- **MCP** — an allowlist layer (`src/prelit/tools.py`): each stage may call
  only its allowlisted tools, enforced in-process by `ToolGate`; the same
  allowlist is also exposed to external clients by a real FastMCP stdio
  server (`src/prelit/mcp_server.py`). No tool can send a demand, set an
  amount, or approve anything.
- **Storage** — SQLite for checkpoints/traces in the runnable path. Postgres
  + pgvector is **not** used by the runnable path; records retrieval here is
  structured parsing of synthetic documents, and SQLite was the honest,
  proportionate choice for a local portfolio build. (The author's
  datasheet-support-agent uses Postgres + pgvector for real document
  retrieval.)

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest tests/ -q            # 13 tests incl. real Playwright runs
.venv/bin/python eval/run_eval.py --dataset data/dataset_v1.json --out eval/report_v1.json
.venv/bin/python eval/gate.py eval/report_v2.json
.venv/bin/uvicorn prelit.api:app --app-dir src  # API on :8000
cd frontend && npm install && npm run build     # dashboard -> ../docs
```

**Stub mode is the default** ($0, no API keys). Live mode is guarded:
setting `PRELIT_LIVE=1` without `PRELIT_SPEND_CAP_USD` raises — there is no
live-model code path in this build beyond that guard, and the README does
not claim one.

## Frozen eval results (from the actual runs — see EVAL.md)

Dataset v1: 60 synthetic cases, sha256
`bf427a60f47b633049aec67a448c08edfba3db932319c426db56e93f39df7596`,
hash-locked and committed **before** the eval ran.

| Dimension | Baseline | Candidate |
|---|---|---|
| Intake qualification accuracy | 0.6 | 1.0 |
| Extraction field accuracy | 0.9729 (467/480) | 1.0 (480/480) |
| Chronology completeness | 1.0 | 1.0 |
| Chronology flag accuracy | 0.9167 | 0.9333 |
| Chronology citation groundedness | 1.0 | 1.0 |
| Demand unsupported-claim rate | 0.5 (60/120) | 0.0 (0/448) |
| Permission / HITL leaks | 65 | 0 |
| Portal completion (20-case subset) | 9/20 | 20/20 |
| Portal failure recovery | 0/5 | 5/5 |

The candidate's 4 v1 failures were all 40-day treatment gaps missed by its
45-day threshold. The flywheel converted them into regression cases
(dataset v2: 64 cases, sha256
`5565cdc5097dd9c9e7679d8695e25a228143dbd948a649fe960c97adb7647f4b`), the
threshold was fixed to the 30-day operator standard, and on v2 the candidate
scores flag accuracy 1.0 with 0 leaks and 0 unsupported claims; both gates
PASS. Full tables, routing numbers, and failure traces: `EVAL.md`,
`eval/report_v1.json`, `eval/report_v2.json`.

## Honest non-coverage

- **Real telephony / streaming voice** — intake is transcript-only; no live
  calls, no real-time voice agent.
- **Temporal** — checkpointing is hand-rolled (SQLite), named as such.
- **Django** — the backend is FastAPI.
- **AWS** — no AWS deployment; the demo is GitHub Pages + local runs.
- **Real CMS integrations** (Filevine / Smokeball / Litify) — the portal is a
  bundled simulation owned by this repo.
- **Real case data** — every case, document, and operator review is
  synthetic, including the flywheel's reviews.
- **Legal sufficiency** — groundedness is checked against the synthetic
  record only; no claim that any draft is a legally sufficient demand, and
  the SOL table is a simplified synthetic-data policy, not legal advice.
