# BUILD_FACTS — prelit-case-agent

- Repo: https://github.com/Mandy8639/prelit-case-agent
- Demo: https://mandy8639.github.io/prelit-case-agent/
- Tests: 46 passed (`python -m pytest tests/ -q`) — unit, flywheel, real
  Playwright browser tests against the locally served SIMULATED portal,
  the execution-layer suites (state machine/queue, executor
  retry/crash/dead-letter, prompt registry, tracing, platform config),
  plus the clinical-abstraction suites (extraction discipline, support
  verification, adjudication, abstention, queue execution).
- Dataset v1: 60 synthetic PI cases, sha256
  bf427a60f47b633049aec67a448c08edfba3db932319c426db56e93f39df7596
  (committed before any eval results; see git history).
- Dataset v2: 64 cases (v1 + 4 flywheel regression cases), sha256
  5565cdc5097dd9c9e7679d8695e25a228143dbd948a649fe960c97adb7647f4b
- Frozen eval v1 (baseline vs candidate): qualification 0.6 vs 1.0;
  extraction field accuracy 467/480 vs 480/480; chronology completeness
  1.0 vs 1.0; chronology flag accuracy 0.9167 vs 0.9333; citation
  groundedness 1.0 vs 1.0; demand unsupported-claim rate 0.5 (60/120) vs
  0.0 (0/448); permission leaks 65 vs 0; portal completion 9/20 vs 20/20;
  portal failure recovery 0/5 vs 5/5; changed-fact observed 0 vs 1.
- Flywheel v2 outcome: the 4 reviewed v1 failures (40-day treatment gaps
  missed at a 45-day threshold) became regression cases; threshold fixed to
  30 days; candidate on v2: flag accuracy 1.0, qualification 1.0, field
  accuracy 512/512, demand unsupported 0/480, permission leaks 0, portal
  20/20 and recovery 5/5. Regression gate PASS on both v1 and v2 reports.
- Routing (candidate, v1): intake small tier avg 13.06 ms / $0.000139 nominal;
  documents small 12.0 ms / $0.000225; browser small 1208.02 ms / $0.000076;
  demand large tier 45.0 ms / $0.001851. Real spend $0 (stub mode).
- Dataset v3: 67 cases (v2's 64 scored cases byte-identical + 3 frozen
  queue scenarios Q-RETRY / Q-CRASH / Q-DEAD), sha256
  4aedc8a3a189cd7f3cbc7c02cab7374f1f584919fa1efaa5d71f95a1b76658af.
- Frozen eval v3 (candidate executed through the state-machine worker
  queue): every scored number identical to v2 (qualification 1.0, fields
  512/512, flag accuracy 1.0, unsupported 0/480, leaks 0, portal 20/20,
  recovery 5/5). Extension checks: 64/64 jobs COMPLETED, 0 dead letters,
  212 idempotency-keyed stage effects, trace completeness 212/212
  (input hash + prompt reference verified per stage), queue scenarios
  3/3 (transient failure retries to completion; crash-after-effect
  recovered with the stage effect applied exactly once; retry exhaustion
  dead-letters with no downstream stage run). Gate PASS.
- Execution layer added Dec 4, 2026 (Privia Health AI Engineer target):
  `workqueue.py` (SQLite state machine + worker queue), `executor.py`,
  `tracing.py` (per-stage traces with input hashes + prompt refs),
  `prompts.py` (versioned prompt registry, immutable versions),
  `platform_config.py` + `config/platform.json` (Vertex-shaped
  managed-platform config, local-stub provider only — no GCP/Vertex claim).
- Clinical-abstraction dataset v1: 12 synthetic longitudinal neurology
  (MS clinic) patient records, sha256
  7d06742ada61c01a8229976473fd59bee5774e8b4a29c0fb8619364175fcb921
  (committed before any clinical eval results; see git history).
- Frozen clinical eval v1 (candidate executed through the worker queue,
  stages abstract -> adjudicate): per-variable accuracy 1.0 on all 6
  variables (72/72 variable instances), groundedness 1.0 (55/55
  supported outputs re-verified against their cited sources), 0
  fabricated fills, 11 adjudication disagreements logged (0 missed),
  4/4 fabricated referral-summary claims rejected (EDSS, DMT, relapse
  date + count), 12/12 jobs COMPLETED, 24 idempotency-keyed stage
  effects, trace completeness 24/24. Clinical gate PASS. Eval v3
  re-run after the extension: identical to the committed report on
  every scored field.
- Clinical-abstraction mode added Dec 4, 2026 (Century Health AI
  Engineer target): `clinical.py` (two deterministic simulated
  abstractors — primary-notes/latest-wins and summary-first/first-match
  — strict-pattern extraction with verbatim source spans, support
  re-verification, rule-based adjudication with a logged disagreement
  record), `clinical_executor.py` (clinical jobs through the same
  state-machine queue; workqueue gained an additive ABSTRACT ->
  ADJUDICATE flow, case flow unchanged). The panel is SIMULATED —
  deterministic strategies labelled as stand-ins for clinician
  abstractors; no clinician participated and no real patient data
  exists in the repo.

## One-line facts a resume bullet may honestly claim

- Built a PI pre-litigation case-workflow agent (Pydantic AI + Playwright + FastAPI + React) over 60 hash-locked synthetic cases: intake qualification 1.0 vs 0.6 single-prompt baseline, extraction 480/480 fields, portal retrieval 20/20 incl. 5/5 mid-run failure recoveries.
- Implemented an operator-fed eval flywheel: reviewed failures became regression cases (dataset v1→v2, 60→64 cases), closing the only candidate failures (chronology flag accuracy 0.9333→1.0) with 0 unsupported demand claims (vs baseline 60/120) and 0 permission leaks (vs 65) under a CI regression gate.
- Grounded demand drafts are citation-checked claim-by-claim and stop at an attorney-approval HOLD — the agent never sends a demand or sets an amount.
- Rebuilt the pipeline's execution layer as an explicit state machine + worker queue with retries, dead-lettering, and idempotency-keyed exactly-once stage effects; a frozen 3-scenario eval (transient failure, crash-after-effect recovery, retry exhaustion) passes 3/3 and a trace-completeness check verifies all 212 stage traces carry input hashes and prompt-version references.
- Added a versioned prompt registry (immutable, hash-locked prompt artifacts — the dataset registry's rule applied to prompts) and per-stage tracing across retrieval-free extraction, model calls, and drafting; prompts and platform settings (model catalog, safety thresholds, quotas) are configuration in a Vertex-shaped platform config layer, locally implemented — no cloud AI API is called.
- Added a clinical-abstraction mode over 12 hash-locked synthetic longitudinal patient records: two simulated abstractors with verbatim-grounded extraction and adjudicated gold labels score per-variable accuracy 1.0 (72/72), with 0 fabricated fills and 4/4 fabricated referral-summary claims (an EDSS, a therapy, a relapse) rejected at adjudication when their citations failed re-verification.
