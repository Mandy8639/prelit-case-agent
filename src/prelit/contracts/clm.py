"""CLM integration seam: an adapter interface plus a mock implementation.

The seam is the point (connecting review output to the systems customers
already use). The mock keeps contract metadata in memory, holds no real
data, and calls no external service. Its one hard rule: it accepts an
APPROVED redline only. Pushing a held or rejected proposal raises, so the
approval gate cannot be bypassed by going through the integration layer.
Pushes are idempotency-keyed: re-pushing the same approved redline returns
the original receipt instead of storing a duplicate.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from .approval import ApprovalBook, ApprovalError, idempotency_key

class CLMAdapter(ABC):
    """What a real CLM connector would have to provide."""

    @abstractmethod
    def list_contracts(self) -> list[dict]:
        """Contract metadata records (no document bodies)."""

    @abstractmethod
    def get_contract(self, contract_id: str) -> dict:
        """One metadata record, or raise KeyError."""

    @abstractmethod
    def push_approved_redline(self, contract_id: str, proposal: dict,
                              book: ApprovalBook) -> dict:
        """Store an approved redline and return a receipt."""

class MockCLMAdapter(CLMAdapter):
    """In-memory stand-in. Clearly a mock; synthetic metadata only."""

    def __init__(self, contracts: list[dict]):
        self._meta = {c["id"]: {"contract_id": c["id"], "kind": c["kind"],
                                "title": c["title"], "parties": c["parties"],
                                "effective_date": c["effective_date"],
                                "status": "active"} for c in contracts}
        self._redlines: dict[str, dict] = {}   # idempotency key -> receipt

    def list_contracts(self) -> list[dict]:
        return [self._meta[k] for k in sorted(self._meta)]

    def get_contract(self, contract_id: str) -> dict:
        if contract_id not in self._meta:
            raise KeyError(f"unknown contract {contract_id}")
        return self._meta[contract_id]

    def push_approved_redline(self, contract_id: str, proposal: dict,
                              book: ApprovalBook) -> dict:
        if contract_id not in self._meta:
            raise KeyError(f"unknown contract {contract_id}")
        if not book.is_approved(proposal["proposal_id"]):
            raise ApprovalError(
                f"refusing to push unapproved redline {proposal['proposal_id']}: "
                f"status is {book.get(proposal['proposal_id'])['status']}")
        key = idempotency_key(contract_id, proposal["proposal_id"],
                              proposal["suggested_text"])
        if key in self._redlines:
            return self._redlines[key]  # idempotent replay: original receipt
        receipt = {"receipt_id": f"mock-clm-{key[:12]}", "contract_id": contract_id,
                   "proposal_id": proposal["proposal_id"],
                   "idempotency_key": key, "stored": True}
        self._redlines[key] = receipt
        return receipt

    def stored_redlines(self) -> list[dict]:
        return list(self._redlines.values())
