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

## Contract layer v1 - 6 synthetic contracts, frozen labels

A separate frozen eval for the contract-intelligence layer (see README,
"Contract-intelligence layer"). Three hash-locked artifacts, all committed
before the review engine ran:

- Playbook (fictional customer positions, 12 rules): sha256 `9d11ea1622b274af9bd2ad00dfc763a6eddeb626d2ca2152d4efca37c2461c41`
- Corpus (6 contracts: 3 MSA, 2 NDA, 1 DPA; invented parties): sha256 `a96330bc22aac6b2cb8207e8635346f42946ef68ae9207dff13995954bf08ce1`
- Labels (hand-written: 45 clauses, 10 planted deviations, 10 expected redlines, 16 obligations): sha256 `8807981ac35e6de3e5db3c366726089e14335512020266c687d6a1cf9e2ffe62`

Runner: `eval/run_contract_eval.py` → `eval/report_contracts_v1.json`.
Gate: `eval/contract_gate.py` (hard bars: citation verification 100%, zero
unapproved applies, zero false flags on clean contracts).

| Dimension | Result |
|---|---|
| Clause extraction precision / recall | 1.0 / 1.0 (45/45) |
| Deviation detection precision / recall | 1.0 / 1.0 (10/10 planted) |
| Severity agreement on matched deviations | 10/10 |
| False flags on clean contracts | 0 (2 clean contracts) |
| Citation verification (verbatim in source) | 10/10 |
| Redline appropriateness vs labeled expected edits | 10/10 |
| Obligation extraction precision / recall | 1.0 / 1.0 (16/16) |
| Approval gate: unapproved applies | 0 |
| Approval gate: held CLM pushes blocked | 10/10 |
| Approval gate: applied after approval | 10/10, idempotent replay verified |

### Failure found and fixed during the run (engine fix, labels untouched)

First run scored deviation recall 9/10: the sub-processor notice check for
CTR-DPA-01 was satisfied by the word "notify" in the same clause's breach
notification sentence, which is a different promise. The checker now scopes
the notice patterns to the sub-processor sentence(s) only. Labels were not
changed; the fix is in `src/prelit/contracts/review.py` and is covered by
`test_subprocessor_notice_scoped_to_subprocessor_sentence`.

### Known v1 limits (honest non-coverage for this layer)

- **Missing-clause detection is out of scope.** A contract that omits a
  required clause type entirely produces no flag; absence checks exist only
  inside a present clause (no cap stated, no breach period stated, silent
  on sub-processors).
- **Segmentation assumes the corpus format**: numbered headings on the
  same line as the clause body. Other layouts (headings on their own line,
  lettered exhibits, scanned PDFs) are not parsed.
- **Durations must be written in the "word (digit)" style** ("thirty (30)
  days") for the numeric checks to read them; a bare "30 days" is also
  matched, but spelled-out-only numbers ("thirty days") are not.
- **Redline suggestions are whole-clause replacements** with the playbook
  standard language for the clause type, not surgical word-level edits.
- **Obligations require an explicit "shall" plus a "within"/"upon"
  trigger**; commitments phrased with "will", "must", or "agrees to" are
  not extracted.
- The checkers are deterministic pattern rules, not a model. That is the
  honest scope of this layer: it proves the workflow shape (grounded
  flags, approval hold, frozen eval) on synthetic contracts, not legal
  judgment.
## Clinical-abstraction dataset v1 — 12 cases, sha256 `7d06742ada61c01a8229976473fd59bee5774e8b4a29c0fb8619364175fcb921`

A separate frozen dataset (`prelit-clinical` v1) for the clinical-abstraction
mode: 12 synthetic longitudinal neurology (MS clinic) patient records —
multi-visit clinic notes, exam notes, MRI reports and referral summaries
spanning months to years — abstracted into 6 structured specialty variables
by two simulated abstractors and resolved by adjudication, executed through
the same worker queue (abstract -> adjudicate). Simulated panel: the two abstractors and the adjudicator are deterministic strategies standing in for clinician abstractors and an adjudicating clinician. No clinician participated and no real patient data is used — all records are synthetic.

| Variable | Accuracy (correct/instances) | Gold supported | Gold unsupported | System abstained | Fabricated fills |
|---|---|---|---|---|---|
| diagnosis | 1.0 (12/12) | 11 | 1 | 1 | 0 |
| current_dmt | 1.0 (12/12) | 11 | 1 | 1 | 0 |
| latest_edss | 1.0 (12/12) | 11 | 1 | 1 | 0 |
| last_relapse_date | 1.0 (12/12) | 6 | 6 | 6 | 0 |
| relapse_count_12m | 1.0 (12/12) | 11 | 1 | 1 | 0 |
| mri_new_t2_lesions_latest | 1.0 (12/12) | 5 | 7 | 7 | 0 |

| Check | Result |
|---|---|
| Variables correct | 72/72 |
| Groundedness (supported outputs re-verified) | 1.0 (55/55) |
| Fabricated fills (hard fail if > 0) | 0 |
| Disagreements logged | 11 (missed: 0) |
| Fabricated summary claims rejected | 4/4 |
| Jobs completed / dead-lettered | 12 / 0 |
| Stage effects applied (idempotency-keyed) | 24 |
| Trace completeness | 24 stage traces checked, complete: True |

Gate on clinical v1: PASS (see CI) — `eval/clinical_gate.py` fails on any
fabricated fill, groundedness < 1.0, a missed disagreement, a missed
fabricated-support rejection, or per-variable accuracy < 1.0.

## Underwriting Packet dataset v1 — 16 cases, sha256 `48aa0fa040dfc6a242a5e77f0db4f0f9b43aaa458ee2a9740826b2fa31448ea0`

A separate frozen dataset (`prelit-underwriting` v1) for the Underwriting
Packet mode: synthetic MCA applications plus synthetic bank statements,
expectations hand-written in the generator (independent arithmetic, never
importing the module) and recommendations scored against hand-written
underwriter calls. All businesses, people, and documents invented.

| Case | Proves | Result |
|---|---|---|
| U-01 | clean 3 months -> READY, exact features, RECOMMEND_APPROVE | PASS |
| U-02 | missing third month -> HOLD naming 2026-09, no features | PASS |
| U-03 | stated revenue contradicts deposits -> discrepancy flag, MORE_INFO | PASS |
| U-04 | altered closing balance -> BLOCK, reconciliation failure named | PASS |
| U-05 | existing daily MCA debits -> stacking flag, MORE_INFO | PASS |
| U-06 | NSF / negative days counted exactly | PASS |
| U-07 | thin file -> ABSTAIN to the underwriter | PASS |
| V-01 | excerpt-less extracted field rejected from the packet | PASS |
| V-02 | narrative citing an invented number caught | PASS |
| V-03 | backtest vs hand-written underwriter calls: agreement 1.0 (5 cases) | PASS |
| C-01 | connector retry after timeout -> exactly one CRM note | PASS |
| C-02 | cache drift -> authoritative re-verification wins, drift logged | PASS |
| C-03 | email send attempt HOLDs; draft only, outbox empty | PASS |
| C-04 | cross-applicant isolation: no A data in B's packet or notes | PASS |
| G-01 | auto-approve BLOCKED; named-human decision records | PASS |
| G-02 | missing months-in-business -> ABSTAIN naming the input | PASS |

Gate on underwriting v1: PASS — `eval/underwriting_gate.py` fails unless
all 16 cases pass and false READY packets are 0.
