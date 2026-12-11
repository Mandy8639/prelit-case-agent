"""FastAPI backend: eval report, case runs, operator reviews."""
from __future__ import annotations
import json, os, tempfile, threading
from pathlib import Path
from fastapi import FastAPI
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "data" / "dataset_v1.json"
REVIEWS = ROOT / "data" / "reviews.jsonl"

app = FastAPI(title="prelit-case-agent")

def _dataset():
    from .registry import load_dataset
    return load_dataset(DATASET)

@app.get("/api/health")
def health():
    return {"ok": True, "mode": "stub", "synthetic": True}

@app.get("/api/eval")
def eval_report():
    out = {}
    for name in ("report_v1.json", "report_v2.json", "report_v3.json"):
        p = ROOT / "eval" / name
        if p.exists():
            out[name.replace("report_", "").replace(".json", "")] = json.loads(p.read_text())
    return out

@app.get("/api/underwriting")
def underwriting():
    from .registry import load_dataset
    from .underwriting import build_packet
    out = {}
    report = ROOT / "eval" / "underwriting_report_v1.json"
    if report.exists():
        out["report"] = json.loads(report.read_text())
    ds = load_dataset(ROOT / "data" / "underwriting_v1.json")
    samples = {}
    for cid in ("U-01", "U-02"):
        case = ds.case(cid)
        samples[cid] = build_packet(case["application"], case["statements"])
    out["samples"] = samples
    return out

@app.get("/api/prompts")
def prompts():
    from .prompts import REGISTRY
    return {"prompts": REGISTRY.manifest()}

@app.get("/api/platform")
def platform():
    from .platform_config import default_config
    cfg = default_config()
    return {**cfg.summary(), "safety": cfg.safety, "quotas": cfg.quotas,
            "models_detail": {mid: {"endpoint": m.endpoint, "tier": m.tier,
                                    "capabilities": m.capabilities, "quota": m.quota}
                              for mid, m in cfg.models.items()},
            "note": "Local emulation of the managed-platform config pattern; "
                    "no cloud AI API is called."}

@app.get("/api/cases")
def cases():
    ds = _dataset()
    return {"dataset_id": ds.dataset_id, "version": ds.version, "hash": ds.hash,
            "cases": [{"id": c["id"], "expected_qualification": c["expected"]["qualification"]}
                      for c in ds.cases]}

class RunRequest(BaseModel):
    case_id: str

@app.post("/api/run")
def run(req: RunRequest):
    from .pipeline import Pipeline
    ds = _dataset()
    case = ds.case(req.case_id)
    with tempfile.TemporaryDirectory() as td:
        pipe = Pipeline(str(Path(td) / "ck.db"), str(Path(td) / "traces.jsonl"))
        result = pipe.run_case(case)
        result["traces"] = pipe.traces
        return result

class Verdict(BaseModel):
    case_id: str
    dimension: str
    verdict: str  # agree | disagree
    note: str = ""

@app.post("/api/reviews")
def add_review(v: Verdict):
    from .reviews import store_human_verdict
    return store_human_verdict(REVIEWS, v.model_dump())

@app.get("/api/reviews")
def list_reviews():
    from .reviews import load_reviews
    return {"reviews": load_reviews(REVIEWS)}
