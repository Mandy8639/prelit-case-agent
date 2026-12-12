"""Build the dashboard's static snapshot: frozen eval reports + 2 sample case runs."""
from __future__ import annotations
import json, sys, tempfile, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "portal"))
from prelit.registry import load_dataset
from prelit.contracts.playbook import load_playbook
from prelit.contracts.review import review_contract, build_rollup
from prelit.pipeline import Pipeline
from prelit.executor import CaseExecutor
from prelit.workqueue import JobQueue
from prelit.prompts import REGISTRY
from prelit.platform_config import default_config
import server as portal_server

def main() -> None:
    v1 = json.loads((ROOT / "eval" / "report_v1.json").read_text())
    v2 = json.loads((ROOT / "eval" / "report_v2.json").read_text())
    v3 = json.loads((ROOT / "eval" / "report_v3.json").read_text())
    flywheel = json.loads((ROOT / "eval" / "flywheel_log.json").read_text())
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    srv = portal_server.serve(str(ROOT / "data" / "dataset_v1.json"), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    samples = []
    queue_run = None
    with tempfile.TemporaryDirectory() as td:
        pipe = Pipeline(str(Path(td) / "ck.db"))
        for cid in ("PI-001", "EDGE-03"):
            case = ds.case(cid)
            run = pipe.run_case(case, portal_url=url)
            run["traces"] = [t for t in pipe.traces if t["case_id"] == cid]
            run["transcript"] = case["transcript"]
            samples.append(run)
        # One sample executed through the state-machine worker queue,
        # with its transition log, for the dashboard's execution panel.
        qpipe = Pipeline(str(Path(td) / "q-ck.db"))
        queue = JobQueue(str(Path(td) / "queue.db"))
        executor = CaseExecutor(queue, qpipe)
        case = ds.case("PI-001")
        run = executor.run_job(case, portal_url=url)
        queue_run = {"case_id": "PI-001", "final_state": run["state"],
                     "transitions": queue.transitions("PI-001"),
                     "traces": [t for t in qpipe.traces if t["case_id"] == "PI-001"],
                     "effects_applied": queue.effect_count("PI-001")}
    srv.shutdown()
    # Contract-intelligence layer: frozen eval report + full review output.
    creport = json.loads((ROOT / "eval" / "report_contracts_v1.json").read_text())
    pb = load_playbook(ROOT / "data" / "playbook_v1.json")
    cds = load_dataset(ROOT / "data" / "contracts_v1.json")
    creviews = [review_contract(c, pb) for c in cds.cases]
    contracts_snap = {
        "report": creport,
        "reviews": [{"contract_id": r["contract_id"], "kind": r["kind"],
                     "title": r["title"], "parties": r["parties"],
                     "clauses_reviewed": len(r["clauses"]),
                     "deviations": r["deviations"],
                     "proposals_held": len(r["proposals"]),
                     "obligations": r["obligations"]} for r in creviews],
        "rollup": build_rollup(creviews)}
    snap = {"eval_v1": v1, "eval_v2": v2, "eval_v3": v3, "flywheel": flywheel,
            "contracts": contracts_snap,
            "sample_runs": samples, "queue_run": queue_run,
            "extension": {"prompt_registry": REGISTRY.manifest(),
                          "platform": default_config().summary(),
                          "v3_extension": v3.get("extension", {})}}
    out = ROOT / "frontend" / "public" / "snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    print(f"snapshot -> {out} ({out.stat().st_size} bytes)")

if __name__ == "__main__":
    main()
