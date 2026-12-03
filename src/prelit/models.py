"""Pydantic schemas for the pre-lit pipeline."""
from __future__ import annotations
from pydantic import BaseModel, Field

class CaseFile(BaseModel):
    case_id: str
    incident_type: str = ""          # motor_vehicle | slip_and_fall | dog_bite
    incident_date: str = ""          # ISO date
    state: str = ""
    liability_signal: str = ""       # clear_other_party | shared | unclear | none
    injuries: list[str] = Field(default_factory=list)
    treatment_providers: list[str] = Field(default_factory=list)
    insurer: str = ""
    policy_limit_mentioned: bool = False
    sol_deadline: str = ""           # ISO date computed from state SOL table
    sol_risk: bool = False           # incident within 180 days of SOL deadline
    confidence: float = 0.0          # 0..1 extraction confidence
    qualification: str = ""          # accept | decline | review
    hold: bool = False               # HOLD for operator review
    hold_reasons: list[str] = Field(default_factory=list)
    field_sources: dict[str, str] = Field(default_factory=dict)  # field -> excerpt

class ChronologyEvent(BaseModel):
    date: str
    provider: str
    description: str
    source_doc: str
    excerpt: str

class BillLine(BaseModel):
    provider: str
    date: str
    amount: float
    source_doc: str
    excerpt: str

class Chronology(BaseModel):
    case_id: str
    events: list[ChronologyEvent] = Field(default_factory=list)
    bills: list[BillLine] = Field(default_factory=list)
    total_billed: float = 0.0
    treatment_gaps: list[dict] = Field(default_factory=list)   # {after, before, days}
    missing_providers: list[str] = Field(default_factory=list)
    billing_anomalies: list[dict] = Field(default_factory=list)  # {kind, detail, source_doc}

class DemandClaim(BaseModel):
    text: str
    citation_doc: str
    citation_excerpt: str
    supported: bool | None = None    # filled by the citation checker

class DemandDraft(BaseModel):
    case_id: str
    narrative: str = ""
    claims: list[DemandClaim] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    status: str = "HOLD_ATTORNEY_APPROVAL"   # never SENT by the agent
    demand_amount: float | None = None        # agent NEVER sets this

class StageTrace(BaseModel):
    case_id: str
    stage: str
    tier: str
    model: str
    latency_ms: float
    cost_usd: float
    tokens_in: int
    tokens_out: int
    detail: str = ""
