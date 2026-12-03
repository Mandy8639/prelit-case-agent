"""Build the dashboard's static snapshot: frozen eval reports + 2 sample case runs."""
from __future__ import annotations
import json, sys, tempfile, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "portal"))
from prelit.registry import load_dataset
from prelit.pipeline import Pipeline
import server as portal_server

def main() -> None:
    v1 = json.loads((ROOT / "eval" / "report_v1.json").read_text())
    v2 = json.loads((ROOT / "eval" / "report_v2.json").read_text())
    flywheel = json.loads((ROOT / "eval" / "flywheel_log.json").read_text())
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    srv = portal_server.serve(str(ROOT / "data" / "dataset_v1.json"), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    samples = []
    with tempfile.TemporaryDirectory() as td:
        pipe = Pipeline(str(Path(td) / "ck.db"))
        for cid in ("PI-001", "EDGE-03"):
            case = ds.case(cid)
            run = pipe.run_case(case, portal_url=url)
            run["traces"] = [t for t in pipe.traces if t["case_id"] == cid]
            run["transcript"] = case["transcript"]
            samples.append(run)
    srv.shutdown()
    snap = {"eval_v1": v1, "eval_v2": v2, "flywheel": flywheel, "sample_runs": samples}
    out = ROOT / "frontend" / "public" / "snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    print(f"snapshot -> {out} ({out.stat().st_size} bytes)")

if __name__ == "__main__":
    main()
