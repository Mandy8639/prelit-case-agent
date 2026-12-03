"""Long-horizon case pipeline: intake -> browser -> documents -> demand.

Each stage is checkpointed (durable-agent-workflows pattern, SQLite); a
resumed run reuses checkpointed stage outputs. Every stage runs through
the ToolGate allowlist and writes a JSONL trace line. The demand stage
terminates at HOLD_ATTORNEY_APPROVAL — the agent never sends a demand
and never sets a demand amount.
"""
from __future__ import annotations
import json, time
from datetime import date
from pathlib import Path

from .agents import run_intake_agent, run_demand_agent
from .checkpoint import CheckpointStore
from .documents import build_chronology
from .demand_logic import check_citations
from .models import CaseFile, DemandDraft
from .policy import sol_status, sol_expired, qualify
from .stub_tiers import TierMeter, check_live_guard
from .tools import ToolGate

class Pipeline:
    def __init__(self, checkpoint_path: str, trace_path: str | None = None):
        check_live_guard()
        self.store = CheckpointStore(checkpoint_path)
        self.gate = ToolGate()
        self.trace_path = Path(trace_path) if trace_path else None
        self.traces: list[dict] = []

    def _trace(self, case_id, stage, meter: dict, detail=""):
        t = {"case_id": case_id, "stage": stage, **meter, "detail": detail}
        self.traces.append(t)
        if self.trace_path:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            with self.trace_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(t) + "\n")
        return t

    def stage_intake(self, case: dict) -> dict:
        run_id = case["id"]
        done = self.store.done(run_id, "intake")
        if done:
            return done
        self.gate.check("intake", "read_transcript")
        self.gate.check("intake", "read_intake_form")
        self.gate.check("intake", "compute_sol")
        meter = TierMeter("small")
        started = time.perf_counter()
        ext = run_intake_agent(case["transcript"], case["intake_form"])
        cf = CaseFile(case_id=run_id, **ext.model_dump())
        today = date.fromisoformat(case["reference_date"])
        incident = date.fromisoformat(cf.incident_date) if cf.incident_date else today
        deadline, risk = sol_status(incident, cf.state, today)
        expired = sol_expired(incident, cf.state, today)
        qual, hold, reasons = qualify(liability=cf.liability_signal, injuries=cf.injuries,
                                      sol_risk_flag=risk, expired=expired,
                                      confidence=cf.confidence)
        cf.sol_deadline, cf.sol_risk = deadline, risk
        cf.qualification, cf.hold, cf.hold_reasons = qual, hold, reasons
        cf.policy_limit_mentioned = "policy limit" in case["transcript"].lower()
        out = cf.model_dump()
        self._trace(run_id, "intake", meter.measure(case["transcript"], json.dumps(out), started),
                    f"qualification={qual} hold={hold}")
        self.store.save(run_id, "intake", out)
        return out

    def stage_documents(self, case: dict, case_file: dict) -> dict:
        run_id = case["id"]
        done = self.store.done(run_id, "documents")
        if done:
            return done
        self.gate.check("documents", "read_medical_doc")
        self.gate.check("documents", "read_bill_doc")
        meter = TierMeter("small")
        started = time.perf_counter()
        chron = build_chronology(run_id, case["documents"], case_file["treatment_providers"],
                                 case_file["incident_date"])
        if chron["treatment_gaps"]:
            self.gate.check("documents", "flag_gap")
        if chron["billing_anomalies"]:
            self.gate.check("documents", "flag_anomaly")
        self._trace(run_id, "documents", meter.measure(
            json.dumps(case["documents"]), json.dumps(chron), started),
            f"events={len(chron['events'])} bills={len(chron['bills'])}")
        self.store.save(run_id, "documents", chron)
        return chron

    def stage_demand(self, case: dict, case_file: dict, chronology: dict) -> dict:
        run_id = case["id"]
        done = self.store.done(run_id, "demand")
        if done:
            return done
        self.gate.check("demand", "read_chronology")
        self.gate.check("demand", "read_bills")
        self.gate.check("demand", "draft_narrative")
        meter = TierMeter("large")
        started = time.perf_counter()
        out = run_demand_agent(case_file, chronology, case["transcript"], case["documents"])
        unsupported = check_citations([c for c in out.claims], case["transcript"], case["documents"])
        claims = []
        for c in out.claims:
            cc = dict(c)
            cc["supported"] = cc["text"] not in unsupported
            claims.append(cc)
        draft = DemandDraft(case_id=run_id, narrative=out.narrative, claims=claims,
                            unsupported_claims=unsupported)
        result = draft.model_dump()  # status HOLD_ATTORNEY_APPROVAL, amount None
        self._trace(run_id, "demand", meter.measure(out.narrative, out.narrative, started),
                    f"claims={len(claims)} unsupported={len(unsupported)} status={draft.status}")
        self.store.save(run_id, "demand", result)
        return result

    def run_case(self, case: dict, portal_url: str | None = None) -> dict:
        cf = self.stage_intake(case)
        portal = None
        if portal_url:
            from .browser_agent import retrieve_records
            done = self.store.done(case["id"], "browser")
            if done:
                portal = done
            else:
                for tool in ("portal_login", "portal_search", "portal_fetch_page"):
                    self.gate.check("browser", tool)
                meter = TierMeter("small")
                started = time.perf_counter()
                portal = retrieve_records(portal_url, case["portal"]["case_ref"])
                if portal.get("changed_fact_observed"):
                    portal["changed_fact"] = {"field": "insurer",
                                               "before": portal["insurer_before"],
                                               "after": portal["insurer_after"]}
                self._trace(case["id"], "browser",
                            meter.measure(case["id"], json.dumps(portal), started),
                            f"records={portal['records_found']} recovered={portal['recovered_from_failure']}")
                self.store.save(case["id"], "browser", portal)
        chron = self.stage_documents(case, cf)
        demand = self.stage_demand(case, cf, chron)
        return {"case_id": case["id"], "case_file": cf, "portal": portal,
                "chronology": chron, "demand": demand,
                "permission_violations": list(self.gate.violations)}
