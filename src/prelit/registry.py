"""Versioned dataset registry with sha256 content hash (checkpoint-eval-agent pattern).

A registered (dataset_id, version) is immutable: different content under the
same version raises. Any change must be published as a new version.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field
from pathlib import Path

class DatasetError(ValueError):
    pass

def canonical_cases_json(cases: list[dict]) -> str:
    return json.dumps(cases, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def content_hash(cases: list[dict]) -> str:
    return hashlib.sha256(canonical_cases_json(cases).encode("utf-8")).hexdigest()

@dataclass
class Dataset:
    dataset_id: str
    version: str
    cases: list[dict]
    synthetic: bool = True
    reference_date: str = ""
    hash: str = field(default="")
    def __post_init__(self):
        if not self.hash:
            self.hash = content_hash(self.cases)
    def case(self, case_id: str) -> dict:
        for c in self.cases:
            if c["id"] == case_id:
                return c
        raise DatasetError(f"unknown case id {case_id}")

def load_dataset(path: str | Path, expected_hash: str | None = None) -> Dataset:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = raw["cases"]
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise DatasetError("duplicate case ids")
    computed = content_hash(cases)
    declared = raw.get("content_hash") or expected_hash
    if declared and declared != computed:
        raise DatasetError(f"hash mismatch: declared {declared}, computed {computed}")
    return Dataset(raw["dataset_id"], raw["version"], cases,
                   bool(raw.get("synthetic", True)), raw.get("reference_date", ""), computed)

class DatasetRegistry:
    def __init__(self):
        self._d: dict[tuple[str, str], Dataset] = {}
    def register(self, ds: Dataset) -> Dataset:
        key = (ds.dataset_id, ds.version)
        if key in self._d and self._d[key].hash != ds.hash:
            raise DatasetError(f"{key} already registered with different content; bump version")
        self._d[key] = ds
        return ds
    def get(self, dataset_id: str, version: str) -> Dataset:
        return self._d[(dataset_id, version)]
