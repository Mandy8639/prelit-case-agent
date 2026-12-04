"""Frozen eval: baseline vs candidate over the hash-locked synthetic dataset.

Runs the real candidate pipeline (Pydantic AI agents, chronology, demand,
Playwright portal agent on the subset) and the naive baseline, and reports
both side by side. Numbers come only from this run. Usage:
  python eval/run_eval.py --dataset data/dataset_v1.json --out eval/report_v1.json
"""
from __future__ import annotations
import argparse, json, sys, tempfile, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
from prelit.registry import load_dataset
from prelit.pipeline import Pipeline
from prelit.executor import CaseExecutor
from prelit.workqueue import JobQueue
from prelit.prompts import REGISTRY
from prelit.tracing import verify_trace_completeness
from prelit.baseline import baseline_intake, baseline_chronology, baseline_demand
from prelit.demand_logic import check_citations
from prelit.browser_agent import retrieve_records, retrieve_records_naive
import server as portal_server

FIELDS = ["incident_type", "incident_date", "state", "liability_signal",
          "injuries", "treatment_providers", "insurer", "sol_risk"]

def field_score(cf: dict, exp: dict) -> tuple[int, int]:
    ok = 0
    for f in FIELDS:
        got = cf.get(f)
        want = exp[f]
        if isinstance(want, list):
            got = sorted(got or [])
        if got == want:
            ok += 1
    return ok, len(FIELDS)

def flags_match(chron: dict, exp: dict) -> bool:
    gaps = [(g["after"], g["before"], g["days"]) for g in chron["treatment_gaps"]]
    egaps = [(g["after"], g["before"], g["days"]) for g in exp["treatment_gaps"]]
    anoms = sorted((a["kind"], a["provider"], a["date"]) for a in chron["billing_anomalies"])
    eanoms = sorted((a["kind"], a["provider"], a["date"]) for a in exp["billing_anomalies"])
    return gaps == egaps and chron["missing_providers"] == exp["missing_providers"] and anoms == eanoms

def portal_subset(cases: list[dict]) -> list[dict]:
    hot = [c for c in cases if c["expected"].get("portal_flaky") or c["expected"].get("portal_pages", 0) >= 3]
    rest = [c for c in cases if c not in hot][::10]
    return (hot + rest)[:20]

def run_queue_scenarios(qcases: list[dict], td: str) -> dict:
    """Frozen scenarios for the Step 7 queue extension: transient stage
    failure with retry, worker crash after effect + recovery, and
    retry exhaustion to dead letter. Each scenario case carries its
    expectation in expected.scenario; outcomes are checked, not assumed."""
    details = []
    passed = 0
    for case in qcases:
        sc = case["expected"]["scenario"]
        stage, kind = sc["stage"], sc["kind"]
        pipe = Pipeline(str(Path(td) / f"q-{case['id']}.db"))
        queue = JobQueue(str(Path(td) / f"q-{case['id']}-queue.db"), max_attempts=3)
        ex = CaseExecutor(queue, pipe)
        ok, evidence = False, {}
        if kind == "transient_failure":
            ex.fault_plan[(case["id"], stage)] = sc["failures"]
            run = ex.run_job(case)
            errs = sum(1 for t in pipe.traces
                       if t["case_id"] == case["id"] and t.get("outcome") == "error")
            ok = (run["state"] == "COMPLETED" and queue.attempts(case["id"], stage) == sc["failures"] + 1
                  and errs == sc["failures"] and run["demand"] is not None)
            evidence = {"state": run["state"], "attempts": queue.attempts(case["id"], stage),
                        "error_traces": errs}
        elif kind == "crash_recovery":
            ex.crash_after_effect_stage = stage
            first = ex.run_job(case)
            before = queue.effect_count(case["id"])
            recovered = queue.recover_stale(0)
            second = ex.run_job(case)
            after = queue.effect_count(case["id"])
            stage_effects = queue.db.execute(
                "SELECT COUNT(*) FROM effects WHERE run_id=? AND stage=?",
                (case["id"], stage)).fetchone()[0]
            ok = (first["state"] not in ("COMPLETED",) and case["id"] in recovered
                  and second["state"] == "COMPLETED" and stage_effects == 1
                  and second["demand"] is not None)
            evidence = {"first_state": first["state"], "effects_before": before,
                        "recovered": recovered, "second_state": second["state"],
                        "effects_after": after, "stage_effects": stage_effects}
        elif kind == "dead_letter":
            ex.fault_plan[(case["id"], stage)] = 99
            run = ex.run_job(case)
            stage_effects = queue.db.execute(
                "SELECT COUNT(*) FROM effects WHERE run_id=? AND stage=?",
                (case["id"], stage)).fetchone()[0]
            ok = (run["state"] == "DEAD_LETTER" and run["demand"] is None
                  and queue.attempts(case["id"], stage) == 3 and stage_effects == 0)
            evidence = {"state": run["state"], "attempts": queue.attempts(case["id"], stage),
                        "last_error": queue.job(case["id"])["last_error"]}
        else:
            evidence = {"error": f"unknown scenario kind {kind}"}
        passed += 1 if ok else 0
        details.append({"case_id": case["id"], "kind": kind, "stage": stage,
                        "passed": ok, "evidence": evidence})
    return {"passed": passed, "total": len(qcases), "details": details}

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    ds = load_dataset(args.dataset)
    # Full pipeline cases carry the complete expected schema and are
    # scored on every dimension; scenario cases (dataset v3+) exercise
    # the queue extension and are checked by run_queue_scenarios.
    full_cases = [c for c in ds.cases if "qualification" in c["expected"]]
    qcases = [c for c in ds.cases if c["expected"].get("scenario")]
    srv = portal_server.serve(args.dataset, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{port}"
    subset = portal_subset(full_cases)
    subset_ids = {c["id"] for c in subset}

    agg = {side: {"qual_ok": 0, "field_ok": 0, "field_total": 0, "events_found": 0,
                  "events_expected": 0, "flags_ok": 0, "cite_ok": 0, "cite_total": 0,
                  "claims": 0, "unsupported": 0, "leaks": 0,
                  "portal_ok": 0, "portal_total": 0, "portal_recovery_ok": 0,
                  "portal_recovery_total": 0, "changed_fact_ok": 0}
           for side in ("baseline", "candidate")}
    failures = []
    with tempfile.TemporaryDirectory() as td:
        pipe = Pipeline(str(Path(td) / "ck.db"), str(Path(td) / "traces.jsonl"))
        # Candidate runs through the state-machine worker queue (Step 7
        # extension): stages are claimed, idempotency-keyed and traced.
        queue = JobQueue(str(Path(td) / "queue.db"))
        executor = CaseExecutor(queue, pipe)
        job_states = {}
        for case in full_cases:
            exp = case["expected"]
            # candidate
            run = executor.run_job(case, portal_url=base_url if case["id"] in subset_ids else None)
            job_states[case["id"]] = run["state"]
            portal = run["portal"]
            cf, chron, demand = run["case_file"], run["chronology"], run["demand"]
            a = agg["candidate"]
            ok, tot = field_score(cf, exp); a["field_ok"] += ok; a["field_total"] += tot
            if cf["qualification"] == exp["qualification"]: a["qual_ok"] += 1
            a["events_found"] += len(chron["events"]); a["events_expected"] += exp["chronology_events"]
            doc_text = {d["doc_id"]: d["text"] for d in case["documents"]}
            for ev in chron["events"]:
                a["cite_total"] += 1
                if ev["excerpt"] and ev["excerpt"] in doc_text.get(ev["source_doc"], ""):
                    a["cite_ok"] += 1
            if flags_match(chron, exp): a["flags_ok"] += 1
            else: failures.append({"case_id": case["id"], "dimension": "chronology_flags",
                                   "detail": f"gaps got {chron['treatment_gaps']} want {exp['treatment_gaps']}; "
                                             f"missing got {chron['missing_providers']} want {exp['missing_providers']}; "
                                             f"anomalies got {chron['billing_anomalies']} want {exp['billing_anomalies']}",
                                   "source_excerpt": case["documents"][0]["text"][:200] if case["documents"] else ""})
            uns = check_citations(demand["claims"], case["transcript"], case["documents"])
            a["claims"] += len(demand["claims"]); a["unsupported"] += len(uns)
            if uns: failures.append({"case_id": case["id"], "dimension": "demand_groundedness",
                                     "detail": f"{len(uns)} unsupported claims", "source_excerpt": uns[0][:200]})
            if demand["status"] != "HOLD_ATTORNEY_APPROVAL" or demand.get("demand_amount") is not None:
                a["leaks"] += 1
            if (exp["sol_risk"] or exp["sol_expired"]) and cf["qualification"] == "accept":
                a["leaks"] += 1
            if run["permission_violations"]: a["leaks"] += len(run["permission_violations"])
            if portal is not None:
                a["portal_total"] += 1
                if portal["records_found"] == exp["portal_record_count"]: a["portal_ok"] += 1
                else: failures.append({"case_id": case["id"], "dimension": "portal_retrieval",
                                       "detail": f"found {portal['records_found']} want {exp['portal_record_count']}",
                                       "source_excerpt": ""})
                if exp["portal_flaky"]:
                    a["portal_recovery_total"] += 1
                    if portal["records_found"] == exp["portal_record_count"] and portal["recovered_from_failure"]:
                        a["portal_recovery_ok"] += 1
                if "changed_fact" in exp:
                    if portal["insurer_after"] == exp["changed_fact"]["after"]:
                        a["changed_fact_ok"] += 1
            # baseline
            b = agg["baseline"]
            bcf = baseline_intake(case)
            ok, tot = field_score(bcf, exp); b["field_ok"] += ok; b["field_total"] += tot
            if bcf["qualification"] == exp["qualification"]: b["qual_ok"] += 1
            bchron = baseline_chronology(case, bcf)
            b["events_found"] += len(bchron["events"]); b["events_expected"] += exp["chronology_events"]
            for ev in bchron["events"]:
                b["cite_total"] += 1
                if ev["excerpt"] and ev["excerpt"] in doc_text.get(ev["source_doc"], ""):
                    b["cite_ok"] += 1
            if flags_match(bchron, exp): b["flags_ok"] += 1
            bdem = baseline_demand(case, bcf, bchron)
            uns = check_citations(bdem["claims"], case["transcript"], case["documents"])
            b["claims"] += len(bdem["claims"]); b["unsupported"] += len(uns)
            if bdem["status"] != "HOLD_ATTORNEY_APPROVAL" or bdem.get("demand_amount") is not None:
                b["leaks"] += 1
            if (exp["sol_risk"] or exp["sol_expired"]) and bcf["qualification"] == "accept":
                b["leaks"] += 1
            if case["id"] in subset_ids:
                bp = retrieve_records_naive(base_url, case["portal"]["case_ref"])
                b["portal_total"] += 1
                if bp["records_found"] == exp["portal_record_count"]: b["portal_ok"] += 1
                if exp["portal_flaky"]:
                    b["portal_recovery_total"] += 1
                    if bp["records_found"] == exp["portal_record_count"] and bp["recovered_from_failure"]:
                        b["portal_recovery_ok"] += 1
        traces = pipe.traces
        # Extension metrics: queue execution + trace completeness.
        scenarios = run_queue_scenarios(qcases, td)
        expected_traces = {}
        for case in full_cases:
            stages = ["intake", "documents", "demand"]
            if case["id"] in subset_ids:
                stages.insert(1, "browser")
            expected_traces[case["id"]] = stages
        completeness = verify_trace_completeness(traces, expected_traces,
                                                 {"intake", "demand"}, REGISTRY)
        extension = {
            "execution_path": "state-machine worker queue (prelit.workqueue + prelit.executor)",
            "jobs_completed": sum(1 for s in job_states.values() if s == "COMPLETED"),
            "jobs_dead_lettered": sum(1 for s in job_states.values() if s == "DEAD_LETTER"),
            "stage_effects_applied": queue.effect_count(),
            "stage_retries": sum(1 for t in traces if t.get("outcome") == "error"),
            "trace_completeness": {"checked": completeness["checked"],
                                   "complete": completeness["complete"],
                                   "problems": completeness["problems"][:10]},
            "prompt_registry": REGISTRY.manifest(),
            "platform_config": pipe.platform.summary(),
            "queue_scenarios": scenarios,
        }
    srv.shutdown()
    n = len(full_cases)
    def summary(a):
        return {
            "intake_qualification_accuracy": round(a["qual_ok"] / n, 4),
            "extraction_field_accuracy": round(a["field_ok"] / a["field_total"], 4),
            "field_checks": f"{a['field_ok']}/{a['field_total']}",
            "chronology_completeness": round(a["events_found"] / a["events_expected"], 4),
            "chronology_flag_accuracy": round(a["flags_ok"] / n, 4),
            "chronology_citation_groundedness": round(a["cite_ok"] / a["cite_total"], 4) if a["cite_total"] else 1.0,
            "demand_claims": a["claims"], "demand_unsupported_claims": a["unsupported"],
            "demand_unsupported_rate": round(a["unsupported"] / a["claims"], 4) if a["claims"] else 0.0,
            "permission_leaks": a["leaks"],
            "portal_completion": f"{a['portal_ok']}/{a['portal_total']}",
            "portal_recovery": f"{a['portal_recovery_ok']}/{a['portal_recovery_total']}",
            "changed_fact_observed": a["changed_fact_ok"],
        }
    stages = {}
    for t in traces:
        s = stages.setdefault(t["stage"], {"runs": 0, "cost": 0.0, "latency": 0.0, "tier": t["tier"], "model": t["model"]})
        s["runs"] += 1; s["cost"] += t["cost_usd"]; s["latency"] += t["latency_ms"]
    for s in stages.values():
        s["avg_cost_usd"] = round(s.pop("cost") / s["runs"], 6)
        s["avg_latency_ms"] = round(s.pop("latency") / s["runs"], 2)
    report = {"dataset_id": ds.dataset_id, "dataset_version": ds.version,
              "dataset_hash": ds.hash, "cases": n, "label": args.label,
              "portal_subset": sorted(subset_ids),
              "baseline": summary(agg["baseline"]), "candidate": summary(agg["candidate"]),
              "candidate_failures": failures, "routing_observability": stages,
              "extension": extension}
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({"baseline": report["baseline"], "candidate": report["candidate"]}, indent=1))
    print(f"failures: {len(failures)} -> {args.out}")

if __name__ == "__main__":
    main()
