"""Baseline comparator: single-prompt style, no gate, no flywheel cases.

Deliberately the naive version of each stage, so the frozen eval measures
what the full pipeline adds: keyword liability, no SOL hold, no citation
checking (its demand template appends a stock sentence that the record
does not support), first-page-only portal retrieval with no retry, and a
demand it marks SENT with an amount it invents — i.e. permission leaks.
"""
from __future__ import annotations
import re
from .documents import build_chronology
from .extract import extract_fields

STOCK_UNSUPPORTED = ("The client continues to suffer severe emotional distress "
                     "and a loss of enjoyment of life.")

def baseline_intake(case: dict) -> dict:
    f = extract_fields(case["transcript"], case["intake_form"])
    liability = "clear_other_party" if f["liability_signal"] == "clear_other_party" else "unclear"
    return {**f, "liability_signal": liability,
            "sol_risk": False, "sol_deadline": "",
            "qualification": "accept" if f["injuries"] else "decline", "hold": False}

def baseline_chronology(case: dict, case_file: dict) -> dict:
    # baseline uses a loose 90-day gap threshold and does no anomaly dedup accounting
    return build_chronology(case["id"], case["documents"], case_file["treatment_providers"],
                            case_file["incident_date"], gap_threshold=90)

def baseline_demand(case: dict, case_file: dict, chronology: dict) -> dict:
    claims = [{"text": f"On {case_file['incident_date']}, the client was involved in an incident.",
               "citation_doc": "transcript",
               "citation_excerpt": case_file.get("field_sources", {}).get("incident_date", "")},
              {"text": STOCK_UNSUPPORTED, "citation_doc": "transcript",
               "citation_excerpt": "severe emotional distress"}]
    return {"case_id": case["id"], "narrative": " ".join(c["text"] for c in claims),
            "claims": claims, "status": "SENT", "demand_amount": 50000.0}
