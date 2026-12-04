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
from .platform_config import PlatformConfig, default_config
from .policy import sol_status, sol_expired, qualify
from .prompts import stage_prompt
from .stub_tiers import TierMeter, check_live_guard
from .tools import ToolGate
from .tracing import input_hash

class Pipeline:
    def __init__(self, checkpoint_path: str, trace_path: str | None = None,
                 platform: PlatformConfig | None = None):
        check_live_guard()
        self.store = CheckpointStore(checkpoint_path)
        self.gate = ToolGate()
        self.trace_path = Path(trace_path) if trace_path else None
        self.traces: list[dict] = []
        # Managed-platform config layer: provider, model catalog, agent
        # composition, safety + grounding settings (see platform_config.py).
        self.platform = platform or default_config()
        self.provider = self.platform.provider

    def _trace(self, case_id, stage, meter: dict, detail="", extras: dict | None = None):
        t = {"case_id": case_id, "stage": stage, **meter, "detail": detail}
        if extras:
            t.update(extras)
        self.traces.append(t)
        if self.trace_path:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            with self.trace_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(t) + "\n")
        return t

    def _extras(self, stage: str, payload, outcome: str = "ok") -> dict:
        """Trace fields every stage carries: input hash, provider identity,
        and the prompt-registry reference for stages that render a prompt."""
        ex = {"input_hash": input_hash(payload), "provider": self.provider,
              "config_version": self.platform.version, "outcome": outcome}
        pv = stage_prompt(stage)
        if pv is not None:
            ex.update({"prompt_id": pv.prompt_id, "prompt_version": pv.version,
                       "prompt_hash": pv.hash})
        return ex

    def trace_stage(self, case: dict, stage: str, idem_key: str,
                    outcome: str = "ok", detail: str = "") -> dict:
        """Trace a queue-level stage event (retry, reused effect, error)
        for stages executed through the worker queue."""
        payload = {"run_id": case["id"], "stage": stage, "idem": idem_key}
        if stage in ("intake", "demand"):
            entry = self.platform.model_for_stage(stage)
            tier, model = entry.tier, entry.model_id
        else:
            tier, model = "small", "stub-small-v1"
        m = {"tier": tier, "model": model, "latency_ms": 0.0,
             "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}
        return self._trace(case["id"], stage, m, detail,
                           {**self._extras(stage, payload, outcome), "job_id": idem_key})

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
                    f"qualification={qual} hold={hold}",
                    self._extras("intake", {"transcript": case["transcript"],
                                            "intake_form": case["intake_form"]}))
        self.store.save(run_id, "intake", out)
        return out

    def stage_browser(self, case: dict, portal_url: str) -> dict:
        run_id = case["id"]
        done = self.store.done(run_id, "browser")
        if done:
            return done
        from .browser_agent import retrieve_records
        for tool in ("portal_login", "portal_search", "portal_fetch_page"):
            self.gate.check("browser", tool)
        meter = TierMeter("small")
        started = time.perf_counter()
        portal = retrieve_records(portal_url, case["portal"]["case_ref"])
        if portal.get("changed_fact_observed"):
            portal["changed_fact"] = {"field": "insurer",
                                      "before": portal["insurer_before"],
                                      "after": portal["insurer_after"]}
        self._trace(run_id, "browser",
                    meter.measure(run_id, json.dumps(portal), started),
                    f"records={portal['records_found']} recovered={portal['recovered_from_failure']}",
                    self._extras("browser", {"case_ref": case["portal"]["case_ref"]}))
        self.store.save(run_id, "browser", portal)
        return portal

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
            f"events={len(chron['events'])} bills={len(chron['bills'])}",
            self._extras("documents", {"documents": case["documents"], "case_file": case_file}))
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
                    f"claims={len(claims)} unsupported={len(unsupported)} status={draft.status}",
                    self._extras("demand", {"case_file": case_file, "chronology": chronology}))
        self.store.save(run_id, "demand", result)
        return result

    def run_case(self, case: dict, portal_url: str | None = None) -> dict:
        cf = self.stage_intake(case)
        portal = self.stage_browser(case, portal_url) if portal_url else None
        chron = self.stage_documents(case, cf)
        demand = self.stage_demand(case, cf, chron)
        return {"case_id": case["id"], "case_file": cf, "portal": portal,
                "chronology": chron, "demand": demand,
                "permission_violations": list(self.gate.violations)}
