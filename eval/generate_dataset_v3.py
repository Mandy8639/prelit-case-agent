"""Dataset v3 = dataset v2 (64 scored cases, byte-identical) + 3 frozen
queue-extension scenario cases.

The scenario cases reuse real v2 case payloads (documents, transcripts)
under new ids; only `expected` differs — it carries the scenario the
queue runner must satisfy (transient failure + retry, crash after
effect + recovery, retry exhaustion + dead letter). Publishing rule
follows the registry: v2 content is never modified; v3 is a new version
with its own sha256.
"""
from __future__ import annotations
import copy, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prelit.registry import load_dataset, content_hash

SCENARIOS = [
    ("PI-001", "Q-RETRY", {"kind": "transient_failure", "stage": "documents", "failures": 2}),
    ("PI-002", "Q-CRASH", {"kind": "crash_recovery", "stage": "documents"}),
    ("PI-003", "Q-DEAD", {"kind": "dead_letter", "stage": "documents"}),
]

def main() -> None:
    v2 = load_dataset(ROOT / "data" / "dataset_v2.json")
    cases = copy.deepcopy(v2.cases)
    by_id = {c["id"]: c for c in v2.cases}
    for src_id, new_id, scenario in SCENARIOS:
        c = copy.deepcopy(by_id[src_id])
        c["id"] = new_id
        c["expected"] = {"scenario": scenario, "derived_from": src_id}
        # Scenario cases never touch the portal; dropping the key keeps
        # their source case's case_ref unique in the portal server index.
        c.pop("portal", None)
        cases.append(c)
    out = {"dataset_id": v2.dataset_id, "version": "v3", "synthetic": True,
           "reference_date": v2.reference_date,
           "description": "v2 scored cases (unchanged) + 3 frozen queue-extension scenarios (Q-RETRY, Q-CRASH, Q-DEAD).",
           "cases": cases}
    out["content_hash"] = content_hash(cases)
    p = ROOT / "data" / "dataset_v3.json"
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {p}: {len(cases)} cases, sha256 {out['content_hash']}")

if __name__ == "__main__":
    main()
