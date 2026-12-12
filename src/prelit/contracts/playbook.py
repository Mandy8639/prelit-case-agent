"""Customer playbook: standard positions per clause type, as data.

The playbook is a versioned, hash-locked artifact (same discipline as the
dataset registry): loading verifies the sha256 of the rule payload, and a
playbook whose content changed under the same version raises instead of
silently reviewing against different positions.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from pathlib import Path
from ..registry import content_hash

class PlaybookError(ValueError):
    pass

def playbook_payload(pb: dict) -> dict:
    return {k: pb[k] for k in ("rules", "standard_language",
                               "allowed_governing_law", "standard_governing_law")}

@dataclass
class Playbook:
    playbook_id: str
    version: str
    customer: str
    allowed_governing_law: list[str]
    standard_governing_law: str
    rules: list[dict]
    standard_language: dict[str, str]
    hash: str = field(default="")
    def rule(self, rule_id: str) -> dict:
        for r in self.rules:
            if r["rule_id"] == rule_id:
                return r
        raise PlaybookError(f"unknown rule {rule_id}")
    def rules_for(self, clause_type: str) -> list[dict]:
        return [r for r in self.rules if r["clause_type"] == clause_type]

def load_playbook(path: str | Path) -> Playbook:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    computed = content_hash([playbook_payload(raw)])
    declared = raw.get("content_hash")
    if declared and declared != computed:
        raise PlaybookError(f"playbook hash mismatch: declared {declared}, computed {computed}")
    return Playbook(raw["playbook_id"], raw["version"], raw.get("customer", ""),
                    raw["allowed_governing_law"], raw["standard_governing_law"],
                    raw["rules"], raw["standard_language"], computed)
