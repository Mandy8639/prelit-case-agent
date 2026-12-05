"""Frozen clinical-abstraction eval: every patient record runs through
the state-machine worker queue (abstract -> adjudicate) and the
adjudicated output is scored against the hash-locked gold: per-variable
cohort accuracy, groundedness re-verified independently, abstention
correctness, fabricated fills, adjudication-log completeness, and
fabricated-support catches. Numbers come only from this run. Usage:
  python eval/run_clinical_eval.py --dataset data/clinical_v1.json \
      --out eval/clinical_report_v1.json
"""
from __future__ import annotations
import argparse, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.registry import load_dataset
from prelit.pipeline import Pipeline
from prelit.clinical import score_cohort, PANEL_NOTICE
from prelit.clinical_executor import ClinicalExecutor
from prelit.prompts import REGISTRY
from prelit.tracing import verify_trace_completeness
from prelit.workqueue import JobQueue


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    ds = load_dataset(args.dataset)
    results: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as td:
        pipe = Pipeline(str(Path(td) / "ck.db"), str(Path(td) / "traces.jsonl"))
        queue = JobQueue(str(Path(td) / "queue.db"))
        executor = ClinicalExecutor(queue, pipe)
        job_states = {}
        for case in ds.cases:
            run = executor.run_job(case)
            job_states[case["id"]] = run["state"]
            results[case["id"]] = run["result"]
        traces = pipe.traces
        expected_traces = {c["id"]: ["abstract", "adjudicate"] for c in ds.cases}
        completeness = verify_trace_completeness(traces, expected_traces,
                                                 set(), REGISTRY)
        extension = {
            "execution_path": "state-machine worker queue (prelit.workqueue + prelit.clinical_executor)",
            "jobs_completed": sum(1 for s in job_states.values() if s == "COMPLETED"),
            "jobs_dead_lettered": sum(1 for s in job_states.values() if s == "DEAD_LETTER"),
            "stage_effects_applied": queue.effect_count(),
            "stage_retries": sum(1 for t in traces if t.get("outcome") == "error"),
            "trace_completeness": {"checked": completeness["checked"],
                                   "complete": completeness["complete"],
                                   "problems": completeness["problems"][:10]},
        }
    cohort = score_cohort(ds.cases, results)
    report = {"dataset_id": ds.dataset_id, "dataset_version": ds.version,
              "dataset_hash": ds.hash, "cases": len(ds.cases), "label": args.label,
              "panel": PANEL_NOTICE,
              "cohort": cohort, "extension": extension,
              "per_case": {cid: {"variables": r["variables"],
                                 "adjudication_log": r["adjudication_log"]}
                           for cid, r in results.items()}}
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({"cohort": cohort, "extension": extension}, indent=1))
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
