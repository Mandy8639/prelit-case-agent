"""Operator review + eval flywheel.

Human verdicts are stored SEPARATELY from automated verdicts (JSONL file,
one verdict per line). A reviewed failure can be converted into a candidate
eval case; publishing those cases bumps the dataset version (v1 -> v2)
with a fresh sha256 hash. Nothing here edits a registered version in place.
"""
from __future__ import annotations
import json
from pathlib import Path
from .registry import Dataset, content_hash

def load_reviews(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

def store_human_verdict(path: str | Path, verdict: dict) -> dict:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(verdict) + "\n")
    return verdict

def propose_eval_case(source_case: dict, failure: dict, suffix: str = "R1") -> dict:
    """Convert one reviewed failure into a candidate eval case (clone with new id)."""
    case = json.loads(json.dumps(source_case))
    case["id"] = f"{source_case['id']}-{suffix}"
    case["portal"]["case_ref"] = case["id"]
    for doc in case["documents"]:
        doc["doc_id"] = doc["doc_id"].replace(source_case["id"], case["id"])
    case["derived_from"] = {"case_id": source_case["id"], "failure": failure}
    return case

def build_next_version(dataset: Dataset, new_cases: list[dict], new_version: str) -> Dataset:
    cases = list(dataset.cases) + new_cases
    return Dataset(dataset.dataset_id, new_version, cases, dataset.synthetic,
                   dataset.reference_date, content_hash(cases))
