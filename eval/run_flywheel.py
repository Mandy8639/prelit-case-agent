"""Eval flywheel: reviewed candidate failures -> new eval cases -> dataset v2.

Reads the v1 report's candidate failures, stores a synthetic operator
verdict per failure (human verdicts live separately from automated ones),
converts each reviewed failure into a candidate eval case, and publishes
dataset v2 with a fresh hash. The operator note on every failure here is
the same finding: a 40-day treatment gap the pipeline's 45-day threshold
missed against the 30-day operator standard.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.registry import load_dataset, content_hash
from prelit.reviews import store_human_verdict, propose_eval_case, build_next_version

ROOT = Path(__file__).resolve().parents[1]

def main() -> None:
    report = json.loads((ROOT / "eval" / "report_v1.json").read_text())
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    reviews_path = ROOT / "data" / "reviews.jsonl"
    new_cases = []
    log = []
    for i, failure in enumerate(report["candidate_failures"]):
        verdict = {"case_id": failure["case_id"], "dimension": failure["dimension"],
                   "verdict": "disagree", "reviewer": "synthetic-operator",
                   "note": "Operator review: 40-day treatment gap missed; operator standard flags gaps at >=30 days.",
                   "automated_verdict": "pass", "failure_detail": failure["detail"]}
        store_human_verdict(reviews_path, verdict)
        case = propose_eval_case(ds.case(failure["case_id"]), failure, suffix=f"R{i+1}")
        new_cases.append(case)
        log.append({"source_case": failure["case_id"], "new_case": case["id"],
                    "dimension": failure["dimension"]})
    v2 = build_next_version(ds, new_cases, "v2")
    out = {"dataset_id": v2.dataset_id, "version": "v2", "synthetic": True,
           "reference_date": v2.reference_date,
           "description": "v1 + regression cases derived from operator-reviewed v1 candidate failures (see eval/flywheel_log.json).",
           "cases": v2.cases, "content_hash": v2.hash}
    (ROOT / "data" / "dataset_v2.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (ROOT / "eval" / "flywheel_log.json").write_text(json.dumps(
        {"from_version": "v1", "to_version": "v2", "v1_hash": ds.hash, "v2_hash": v2.hash,
         "derived": log,
         "fix": "pipeline gap threshold 45 -> 30 days (prelit.policy.GAP_THRESHOLD_DAYS) per operator standard"},
        indent=1), encoding="utf-8")
    print(f"v2: {len(v2.cases)} cases hash={v2.hash} derived={len(new_cases)}")

if __name__ == "__main__":
    main()
