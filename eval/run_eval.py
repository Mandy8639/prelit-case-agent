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
    hot = [c for c in cases if c["expected"]["portal_flaky"] or c["expected"]["portal_pages"] >= 3]
    rest = [c for c in cases if c not in hot][::10]
    return (hot + rest)[:20]

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    ds = load_dataset(args.dataset)
    srv = portal_server.serve(args.dataset, 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{port}"
    subset = portal_subset(ds.cases)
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
        for case in ds.cases:
            exp = case["expected"]
            # candidate
            run = pipe.run_case(case, portal_url=base_url if case["id"] in subset_ids else None)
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
    srv.shutdown()
    n = len(ds.cases)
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
              "candidate_failures": failures, "routing_observability": stages}
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({"baseline": report["baseline"], "candidate": report["candidate"]}, indent=1))
    print(f"failures: {len(failures)} -> {args.out}")

if __name__ == "__main__":
    main()
