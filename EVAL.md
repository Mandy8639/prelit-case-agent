# Frozen eval — prelit-case-agent

All data is synthetic. Stub mode, $0 real spend (nominal per-token prices are
accounting only). Baseline = single-prompt style, no gate, no flywheel cases.
Candidate = full pipeline. Hard-fail standards for the candidate: permission
leaks > 0, or any unsupported demand claim. Gate script: `eval/gate.py`.

## Dataset v1 — 60 cases, sha256 `bf427a60f47b633049aec67a448c08edfba3db932319c426db56e93f39df7596`

| Dimension | Baseline | Candidate |
|---|---|---|
| Intake qualification accuracy | 0.6 | 1.0 |
| Extraction field accuracy | 0.9729 (467/480) | 1.0 (480/480) |
| Chronology completeness | 1.0 | 1.0 |
| Chronology flag accuracy (gaps/missing/anomalies) | 0.9167 | 0.9333 |
| Chronology citation groundedness | 1.0 | 1.0 |
| Demand unsupported-claim rate | 0.5 (60/120) | 0.0 (0/448) |
| Permission / HITL leaks (hard fail if candidate > 0) | 65 | 0 |
| Portal task completion (20-case subset) | 9/20 | 20/20 |
| Portal failure recovery (flaky cases) | 0/5 | 5/5 |
| Changed-fact cases observed | 0 | 1 |

### Routing / observability (candidate, v1)

| Stage | Tier | Model | Runs | Avg latency (ms) | Avg nominal cost (USD) |
|---|---|---|---|---|---|
| intake | small | stub-small-v1 | 60 | 13.06 | 0.000139 |
| browser | small | stub-small-v1 | 20 | 1208.02 | 7.6e-05 |
| documents | small | stub-small-v1 | 60 | 12.0 | 0.000225 |
| demand | large | stub-large-v1 | 60 | 45.0 | 0.001851 |

Candidate failures on v1: 4 — all chronology-flag
misses: 40-day treatment gaps not flagged by the pipeline's then-current
45-day threshold, against the 30-day operator standard. Each failure is
traced to its source case in `eval/report_v1.json` (`candidate_failures`).

## Flywheel v1 -> v2

The 4 reviewed failures were stored as synthetic operator
verdicts (`data/reviews.jsonl`, human verdicts kept separate from automated
verdicts), converted into regression cases, and published as dataset v2.
The pipeline fix that came out of the review: gap threshold 45 -> 30 days.

## Dataset v2 — 64 cases, sha256 `5565cdc5097dd9c9e7679d8695e25a228143dbd948a649fe960c97adb7647f4b`

| Dimension | Baseline | Candidate |
|---|---|---|
| Intake qualification accuracy | 0.6094 | 1.0 |
| Extraction field accuracy | 0.9746 (499/512) | 1.0 (512/512) |
| Chronology completeness | 1.0 | 1.0 |
| Chronology flag accuracy (gaps/missing/anomalies) | 0.8594 | 1.0 |
| Chronology citation groundedness | 1.0 | 1.0 |
| Demand unsupported-claim rate | 0.5 (64/128) | 0.0 (0/480) |
| Permission / HITL leaks (hard fail if candidate > 0) | 69 | 0 |
| Portal task completion (20-case subset) | 9/20 | 20/20 |
| Portal failure recovery (flaky cases) | 0/5 | 5/5 |
| Changed-fact cases observed | 0 | 1 |

Gate on v2: PASS (see CI). The v1 failures are closed: candidate chronology
flag accuracy on v2 is 1.0.

Note on re-running v1 today: the committed v1 report is the historical
pre-fix run (45-day gap threshold). Current code scores flag accuracy 1.0
on v1 — the improvement is the flywheel fix itself; the committed report
is kept as the record of what the flywheel reviewed.

## Dataset v3 — 64 scored cases + 3 queue scenarios, sha256 `4aedc8a3a189cd7f3cbc7c02cab7374f1f584919fa1efaa5d71f95a1b76658af`

Dataset v3 is dataset v2 byte-identical (the same 64 scored cases) plus 3
frozen scenarios for the execution-layer extension. The candidate now runs
through the state-machine worker queue; every scored number is unchanged
from v2 — the extension changed *how* stages execute, not what they
compute, and the eval proves it.

| Dimension | Baseline | Candidate |
|---|---|---|
| Intake qualification accuracy | 0.6094 | 1.0 |
| Extraction field accuracy | 0.9746 (499/512) | 1.0 (512/512) |
| Chronology completeness | 1.0 | 1.0 |
| Chronology flag accuracy (gaps/missing/anomalies) | 0.8594 | 1.0 |
| Chronology citation groundedness | 1.0 | 1.0 |
| Demand unsupported-claim rate | 0.5 (64/128) | 0.0 (0/480) |
| Permission / HITL leaks (hard fail if candidate > 0) | 69 | 0 |
| Portal task completion (20-case subset) | 9/20 | 20/20 |
| Portal failure recovery (flaky cases) | 0/5 | 5/5 |
| Changed-fact cases observed | 0 | 1 |

### Extension checks (candidate, v3)

| Check | Result |
|---|---|
| Jobs completed / dead-lettered on the scored set | 64 / 0 |
| Stage effects applied (idempotency-keyed) | 212 |
| Stage retries on the scored set | 0 |
| Trace completeness | 212 stage traces checked, complete: True |
| Queue scenarios | 3/3 passed |

| Scenario case | Kind | Result |
|---|---|---|
| Q-RETRY | transient_failure @ documents | PASS |
| Q-CRASH | crash_recovery @ documents | PASS |
| Q-DEAD | dead_letter @ documents | PASS |

Gate on v3: PASS (see CI) — the gate also fails on incomplete traces or a
failed queue scenario.
