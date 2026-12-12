"""Human-approval hold for redline proposals (the repo's HOLD pattern).

Every proposal starts HELD_FOR_APPROVAL. The only way a proposal changes a
document is: a human records an approval in the ApprovalBook, and then
render_redlined applies exactly the approved proposals. Nothing in the
review engine can approve, and render_redlined with zero approvals returns
the contract text unchanged. Decisions are recorded with who made them;
human verdicts live in the book, never mixed into the proposals themselves
beyond their status field.
"""
from __future__ import annotations
import hashlib, json
from .review import HELD

APPROVED = "APPROVED"
REJECTED = "REJECTED"

class ApprovalError(PermissionError):
    pass

class ApprovalBook:
    def __init__(self):
        self._proposals: dict[str, dict] = {}
        self._decisions: list[dict] = []

    def add(self, proposal: dict) -> dict:
        p = dict(proposal)
        p.setdefault("status", HELD)
        self._proposals[p["proposal_id"]] = p
        return p

    def add_review(self, review: dict) -> list[dict]:
        return [self.add(p) for p in review["proposals"]]

    def get(self, proposal_id: str) -> dict:
        if proposal_id not in self._proposals:
            raise ApprovalError(f"unknown proposal {proposal_id}")
        return self._proposals[proposal_id]

    def _decide(self, proposal_id: str, status: str, decided_by: str) -> dict:
        p = self.get(proposal_id)
        if p["status"] != HELD:
            raise ApprovalError(f"proposal {proposal_id} already decided: {p['status']}")
        p["status"] = status
        self._decisions.append({"proposal_id": proposal_id, "status": status,
                                "decided_by": decided_by})
        return p

    def approve(self, proposal_id: str, decided_by: str) -> dict:
        return self._decide(proposal_id, APPROVED, decided_by)

    def reject(self, proposal_id: str, decided_by: str) -> dict:
        return self._decide(proposal_id, REJECTED, decided_by)

    def is_approved(self, proposal_id: str) -> bool:
        p = self._proposals.get(proposal_id)
        return bool(p) and p["status"] == APPROVED

    def decisions(self) -> list[dict]:
        return list(self._decisions)

    def held(self) -> list[dict]:
        return [p for p in self._proposals.values() if p["status"] == HELD]

def render_redlined(contract: dict, clauses: list[dict], book: ApprovalBook) -> dict:
    """Apply APPROVED proposals only; held or rejected proposals change nothing.

    An approved proposal replaces its clause's body with the playbook
    standard language for that clause type, keeping the section number and
    heading. Returns the new text plus the applied and not-applied ids.
    """
    text = contract["text"]
    by_index = {c["index"]: c for c in clauses}
    applied, not_applied = [], []
    proposals = [p for p in book._proposals.values()
                 if p["contract_id"] == contract["id"]]
    for p in sorted(proposals, key=lambda p: -len(by_index[p["clause_index"]]["span"])):
        clause = by_index[p["clause_index"]]
        if p["status"] == APPROVED:
            replacement = (f"{clause['index']}. {clause['heading']}. "
                           f"{p['suggested_text']}")
            text = text.replace(clause["span"], replacement, 1)
            applied.append(p["proposal_id"])
        else:
            not_applied.append(p["proposal_id"])
    return {"contract_id": contract["id"], "text": text,
            "applied": applied, "not_applied": not_applied}

def idempotency_key(contract_id: str, proposal_id: str, suggested_text: str) -> str:
    raw = json.dumps([contract_id, proposal_id, suggested_text], sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
