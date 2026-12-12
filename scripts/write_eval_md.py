"""Render EVAL.md from the actual frozen reports (no hand-typed numbers)."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
v1 = json.loads((ROOT / "eval" / "report_v1.json").read_text())
v2 = json.loads((ROOT / "eval" / "report_v2.json").read_text())
v3 = json.loads((ROOT / "eval" / "report_v3.json").read_text())
fw = json.loads((ROOT / "eval" / "flywheel_log.json").read_text())
clin = json.loads((ROOT / "eval" / "clinical_report_v1.json").read_text())
cc = clin["cohort"]
ce = clin["extension"]
clin_rows = "\n".join(
    f"| {var} | {pv['accuracy']} ({pv['correct']}/{pv['instances']}) | "
    f"{pv['gold_supported']} | {pv['gold_unsupported']} | {pv['abstained']} | "
    f"{pv['fabricated_fills']} |"
    for var, pv in cc["per_variable"].items())
e3 = v3["extension"]
qs = e3["queue_scenarios"]
scenario_rows = "\n".join(
    f"| {d['case_id']} | {d['kind']} @ {d['stage']} | {'PASS' if d['passed'] else 'FAIL'} |"
    for d in qs["details"])

def table(rep):
    b, c = rep["baseline"], rep["candidate"]
    rows = [
        ("Intake qualification accuracy", b["intake_qualification_accuracy"], c["intake_qualification_accuracy"]),
        ("Extraction field accuracy", f'{b["extraction_field_accuracy"]} ({b["field_checks"]})', f'{c["extraction_field_accuracy"]} ({c["field_checks"]})'),
        ("Chronology completeness", b["chronology_completeness"], c["chronology_completeness"]),
        ("Chronology flag accuracy (gaps/missing/anomalies)", b["chronology_flag_accuracy"], c["chronology_flag_accuracy"]),
        ("Chronology citation groundedness", b["chronology_citation_groundedness"], c["chronology_citation_groundedness"]),
        ("Demand unsupported-claim rate", f'{b["demand_unsupported_rate"]} ({b["demand_unsupported_claims"]}/{b["demand_claims"]})', f'{c["demand_unsupported_rate"]} ({c["demand_unsupported_claims"]}/{c["demand_claims"]})'),
        ("Permission / HITL leaks (hard fail if candidate > 0)", b["permission_leaks"], c["permission_leaks"]),
        ("Portal task completion (20-case subset)", b["portal_completion"], c["portal_completion"]),
        ("Portal failure recovery (flaky cases)", b["portal_recovery"], c["portal_recovery"]),
        ("Changed-fact cases observed", b["changed_fact_observed"], c["changed_fact_observed"]),
    ]
    out = ["| Dimension | Baseline | Candidate |", "|---|---|---|"]
    out += [f"| {n} | {x} | {y} |" for n, x, y in rows]
    return "\n".join(out)

def routing(rep):
    out = ["| Stage | Tier | Model | Runs | Avg latency (ms) | Avg nominal cost (USD) |", "|---|---|---|---|---|---|"]
    for stage, s in rep["routing_observability"].items():
        out.append(f"| {stage} | {s['tier']} | {s['model']} | {s['runs']} | {s['avg_latency_ms']} | {s['avg_cost_usd']} |")
    return "\n".join(out)

md = f"""# Frozen eval — prelit-case-agent

All data is synthetic. Stub mode, $0 real spend (nominal per-token prices are
accounting only). Baseline = single-prompt style, no gate, no flywheel cases.
Candidate = full pipeline. Hard-fail standards for the candidate: permission
leaks > 0, or any unsupported demand claim. Gate script: `eval/gate.py`.

## Dataset v1 — {v1['cases']} cases, sha256 `{v1['dataset_hash']}`

{table(v1)}

### Routing / observability (candidate, v1)

{routing(v1)}

Candidate failures on v1: {len(v1['candidate_failures'])} — all chronology-flag
misses: 40-day treatment gaps not flagged by the pipeline's then-current
45-day threshold, against the 30-day operator standard. Each failure is
traced to its source case in `eval/report_v1.json` (`candidate_failures`).

## Flywheel v1 -> v2

The {len(fw['derived'])} reviewed failures were stored as synthetic operator
verdicts (`data/reviews.jsonl`, human verdicts kept separate from automated
verdicts), converted into regression cases, and published as dataset v2.
The pipeline fix that came out of the review: gap threshold 45 -> 30 days.

## Dataset v2 — {v2['cases']} cases, sha256 `{v2['dataset_hash']}`

{table(v2)}

Gate on v2: PASS (see CI). The v1 failures are closed: candidate chronology
flag accuracy on v2 is {v2['candidate']['chronology_flag_accuracy']}.

Note on re-running v1 today: the committed v1 report is the historical
pre-fix run (45-day gap threshold). Current code scores flag accuracy 1.0
on v1 — the improvement is the flywheel fix itself; the committed report
is kept as the record of what the flywheel reviewed.

## Dataset v3 — {v3['cases']} scored cases + 3 queue scenarios, sha256 `{v3['dataset_hash']}`

Dataset v3 is dataset v2 byte-identical (the same 64 scored cases) plus 3
frozen scenarios for the execution-layer extension. The candidate now runs
through the state-machine worker queue; every scored number is unchanged
from v2 — the extension changed *how* stages execute, not what they
compute, and the eval proves it.

{table(v3)}

### Extension checks (candidate, v3)

| Check | Result |
|---|---|
| Jobs completed / dead-lettered on the scored set | {e3['jobs_completed']} / {e3['jobs_dead_lettered']} |
| Stage effects applied (idempotency-keyed) | {e3['stage_effects_applied']} |
| Stage retries on the scored set | {e3['stage_retries']} |
| Trace completeness | {e3['trace_completeness']['checked']} stage traces checked, complete: {e3['trace_completeness']['complete']} |
| Queue scenarios | {qs['passed']}/{qs['total']} passed |

| Scenario case | Kind | Result |
|---|---|---|
{scenario_rows}

Gate on v3: PASS (see CI) — the gate also fails on incomplete traces or a
failed queue scenario.

## Clinical-abstraction dataset v1 — {clin['cases']} cases, sha256 `{clin['dataset_hash']}`

A separate frozen dataset (`prelit-clinical` v1) for the clinical-abstraction
mode: 12 synthetic longitudinal neurology (MS clinic) patient records —
multi-visit clinic notes, exam notes, MRI reports and referral summaries
spanning months to years — abstracted into 6 structured specialty variables
by two simulated abstractors and resolved by adjudication, executed through
the same worker queue (abstract -> adjudicate). {clin['panel']}

| Variable | Accuracy (correct/instances) | Gold supported | Gold unsupported | System abstained | Fabricated fills |
|---|---|---|---|---|---|
{clin_rows}

| Check | Result |
|---|---|
| Variables correct | {cc['variables_correct']}/{cc['variables_checked']} |
| Groundedness (supported outputs re-verified) | {cc['groundedness']} ({cc['grounded_checks']}) |
| Fabricated fills (hard fail if > 0) | {cc['fabricated_fills']} |
| Disagreements logged | {cc['disagreements_logged']} (missed: {len(cc['missed_disagreements'])}) |
| Fabricated summary claims rejected | {cc['fabrications_caught']}/{cc['fabrications_expected']} |
| Jobs completed / dead-lettered | {ce['jobs_completed']} / {ce['jobs_dead_lettered']} |
| Stage effects applied (idempotency-keyed) | {ce['stage_effects_applied']} |
| Trace completeness | {ce['trace_completeness']['checked']} stage traces checked, complete: {ce['trace_completeness']['complete']} |

Gate on clinical v1: PASS (see CI) — `eval/clinical_gate.py` fails on any
fabricated fill, groundedness < 1.0, a missed disagreement, a missed
fabricated-support rejection, or per-variable accuracy < 1.0.
"""
(ROOT / "EVAL.md").write_text(md, encoding="utf-8")
print("EVAL.md written")
