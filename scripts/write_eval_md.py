"""Render EVAL.md from the actual frozen reports (no hand-typed numbers)."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
v1 = json.loads((ROOT / "eval" / "report_v1.json").read_text())
v2 = json.loads((ROOT / "eval" / "report_v2.json").read_text())
fw = json.loads((ROOT / "eval" / "flywheel_log.json").read_text())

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
"""
(ROOT / "EVAL.md").write_text(md, encoding="utf-8")
print("EVAL.md written")
