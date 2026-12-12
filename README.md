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

## Execution layer (extension)

The pipeline stages also run as jobs in an explicit **state machine +
worker queue** (`src/prelit/workqueue.py`, `src/prelit/executor.py`):

- **State machine** — a job's state names its last completed stage
  (QUEUED → INTAKE → BROWSER → DOCUMENTS → COMPLETED); illegal
  transitions raise instead of corrupting the run.
- **Retries + dead letter** — a failing stage retries up to a recorded
  attempt budget, then the job dead-letters with the last error attached.
- **Exactly-once stage effects** — every stage execution is keyed by an
  idempotency key (run + stage + sha256 of the stage input); a worker
  that crashes after applying an effect but before recording completion
  is recovered by re-claiming the stage, which adopts the recorded
  effect instead of re-executing. Frozen proof: dataset v3 scenarios
  Q-RETRY (transient failure ×2 → completes on attempt 3), Q-CRASH
  (crash after effect → recovered, stage effect count stays 1), Q-DEAD
  (retries exhausted → DEAD_LETTER, no downstream stage runs).
- **Per-stage tracing** (`src/prelit/tracing.py`) — every stage emits a
  trace record with the sha256 of its input, the provider/model/config
  identity, latency/cost accounting, and — for prompt stages — the exact
  prompt artifact reference. The v3 eval verifies trace completeness:
  exactly one successful, fully-attributed trace per stage per case
  (212/212 on the scored set).
- **Prompt-version registry** (`src/prelit/prompts.py`) — prompts are
  versioned repo artifacts with content hashes; re-registering a version
  with different text raises (the dataset registry's immutability rule
  applied to prompts). Agents render the registered current version.
- **Platform config layer** (`src/prelit/platform_config.py`,
  `config/platform.json`) — the managed-platform *shape* as data: a
  model catalog (endpoint, capabilities, quotas), agent composition
  (model + prompt + tools per stage), safety thresholds, a grounding
  requirement, and a vector-index config — validated on load. The only
  provider implemented is `local-stub` (the deterministic tiers above).
  This emulates how a managed platform like Vertex AI is *consumed*
  (configuration over wiring); **no GCP/Vertex API is called and no
  Vertex AI production use is claimed** — see Honest non-coverage.

## Contract-intelligence layer (extension)

A second document mode in the same repo (`src/prelit/contracts/`), built
on the same discipline as the case pipeline: grounded extraction, an
approval hold on anything that would change a document, and a frozen,
hash-locked eval. The subject matter is contracts: how an agreement moves
through a customer's organization, checked against the positions that
customer has standardized.

- **Synthetic corpus + playbook** - 6 hand-authored contracts (MSA, NDA,
  DPA; invented companies only) and one fictional customer's playbook:
  standard positions per clause type (liability cap basis, confidentiality
  survival, governing law, termination notice, breach notification,
  sub-processor notice, mutual indemnity), each rule carrying its own
  severity. Both are hash-locked artifacts (`data/contracts_v1.json`,
  `data/playbook_v1.json`).
- **Playbook-driven clause review** - contracts are segmented into
  clauses, classified by type, and checked rule by rule. Every deviation
  flag carries a verbatim citation from the contract text: the sentence
  that triggered the rule, or the full clause when the deviation is an
  absence.
- **Redline suggestions behind the approval hold** - each deviation gets
  a proposed replacement (the playbook's standard language for that
  clause type) in the HELD state. The only path to a redlined document
  is a recorded human approval in the ApprovalBook; rendering with zero
  approvals returns the contract unchanged, and a second decision on the
  same proposal raises.
- **Deviation + obligation roll-up** - per contract: deviations by
  severity, and obligations extracted as (who, what, when) triples from
  commitment sentences with an explicit trigger or deadline; plus a
  portfolio roll-up across the set.
- **Mock CLM seam** - a `CLMAdapter` interface with an in-memory mock
  implementation: it serves contract metadata and accepts approved
  redlines only (a held push raises), with idempotency-keyed receipts.
  It is a mock: no real CLM, no external calls, synthetic metadata only.
  The seam is the deliverable, not a claimed integration.
- **Frozen eval** - labels were hand-written and hash-locked before the
  engine ran (45 clauses, 10 planted deviations, 10 expected redlines,
  16 obligations). Results: clause extraction P/R 1.0/1.0, deviation
  detection P/R 1.0/1.0, 0 false flags on the 2 clean contracts,
  citations verified 10/10, redline appropriateness 10/10, obligation
  P/R 1.0/1.0, approval gate 0 unapproved applies. Full tables, the one
  engine bug found and fixed during the run, and the known v1 limits:
  `EVAL.md`, `eval/report_contracts_v1.json`. The dashboard carries a
  contract-review view fed by the same frozen snapshot.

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
.venv/bin/python -m pytest tests/ -q            # 32 tests incl. real Playwright runs
.venv/bin/python eval/run_eval.py --dataset data/dataset_v1.json --out eval/report_v1.json
.venv/bin/python eval/run_eval.py --dataset data/dataset_v3.json --out eval/report_v3.json
.venv/bin/python eval/gate.py eval/report_v3.json
.venv/bin/python eval/run_contract_eval.py --out eval/report_contracts_v1.json
.venv/bin/python eval/contract_gate.py eval/report_contracts_v1.json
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

Dataset v3 (sha256
`4aedc8a3a189cd7f3cbc7c02cab7374f1f584919fa1efaa5d71f95a1b76658af`) is v2
byte-identical on the scored cases, plus 3 frozen queue scenarios. On v3
the candidate executes through the state-machine worker queue and every
scored number is unchanged from v2 (512/512 fields, flag accuracy 1.0, 0
unsupported, 0 leaks, portal 20/20 + 5/5); the extension checks pass:
64/64 jobs completed, 212 stage effects, trace completeness 212/212,
queue scenarios 3/3. Gate PASS. See `EVAL.md`, `eval/report_v3.json`.

## Honest non-coverage

- **Real telephony / streaming voice** — intake is transcript-only; no live
  calls, no real-time voice agent.
- **Temporal** — checkpointing is hand-rolled (SQLite), named as such.
- **Django** — the backend is FastAPI.
- **AWS** — no AWS deployment; the demo is GitHub Pages + local runs.
- **GCP / Vertex AI** — the platform config layer emulates the
  managed-platform shape locally (model catalog, agent composition,
  safety settings, vector-index config). No Google Cloud service, Vertex
  AI API, or cloud SDK is used anywhere in this repo; nothing here is
  GCP production experience.
- **UiPath / Document AI / Gemini Studio** — never used. The document
  intelligence here is this repo's own structured extraction over
  synthetic documents, and the portal automation is Playwright against
  the bundled simulated portal.
- **Message brokers (Pub/Sub / Redis / RabbitMQ)** — the worker queue is
  SQLite-backed, in-process, single-host. It implements the
  queue/state-machine semantics (claim, retry, dead-letter, idempotent
  effects) without any broker, and claims none.
- **LangSmith / OpenTelemetry / Arize Phoenix** — not used. Observability
  is this repo's own per-stage trace records (input hashes, prompt
  versions, provider identity), exported as JSONL.
- **GitLab / MySQL** — version control here is GitHub; the stores are
  SQLite. (The author's Text-to-SQL project covers PostgreSQL/pgvector.)
- **Production healthcare employment / real patient data** — the medical
  records and bills are synthetic documents inside synthetic PI cases;
  no real healthcare system or patient data is touched.
- **Real CMS integrations** (Filevine / Smokeball / Litify) — the portal is a
  bundled simulation owned by this repo.
- **Real case data** — every case, document, and operator review is
  synthetic, including the flywheel's reviews.
- **Legal sufficiency** — groundedness is checked against the synthetic
  record only; no claim that any draft is a legally sufficient demand, and
  the SOL table is a simplified synthetic-data policy, not legal advice.
- **Contract layer limits** - the contract checkers are deterministic
  pattern rules over one synthetic corpus format (numbered headings on
  the clause line); missing-clause detection, word-level redlines, and
  spelled-out-only durations are out of scope in v1 (full list in
  `EVAL.md`). No real contract, playbook, or CLM is involved anywhere in
  the contract layer.
