"""Document agent: synthetic medical records/bills -> chronology + bill summary.

Deterministic parsing with source citations on every event and bill.
Flags treatment gaps (>= threshold days between services), providers named
at intake with no records, and billing anomalies (duplicate bill, bill dated
before the incident, single bill above the outlier threshold).
"""
from __future__ import annotations
import re
from datetime import date
from .policy import GAP_THRESHOLD_DAYS

HIGH_AMOUNT = 10000.0

def build_chronology(case_id: str, documents: list[dict], intake_providers: list[str],
                     incident_date: str, gap_threshold: int = GAP_THRESHOLD_DAYS) -> dict:
    events, raw_bills = [], []
    for doc in documents:
        text = doc["text"]
        if doc["kind"] == "medical_record":
            mdate = re.search(r"Date of service: (\d{4}-\d{2}-\d{2})", text)
            mex = re.search(r"(Patient reports .+? consistent with incident on [\d-]+\.)", text)
            provider = doc.get("provider", "")
            if mdate:
                events.append({"date": mdate.group(1), "provider": provider,
                               "description": mex.group(1) if mex else "Treatment visit.",
                               "source_doc": doc["doc_id"],
                               "excerpt": mex.group(1) if mex else ""})
        elif doc["kind"] == "bill":
            mdate = re.search(r"Date: (\d{4}-\d{2}-\d{2})", text)
            mamt = re.search(r"Amount due \$([\d,]+\.\d{2})", text)
            mex = re.search(r"(Amount due \$[\d,]+\.\d{2} for .+)", text)
            if mdate and mamt:
                raw_bills.append({"provider": doc.get("provider", ""), "date": mdate.group(1),
                                  "amount": float(mamt.group(1).replace(",", "")),
                                  "source_doc": doc["doc_id"],
                                  "excerpt": mex.group(1) if mex else ""})
    events.sort(key=lambda e: e["date"])
    anomalies, seen, bills = [], set(), []
    for b in raw_bills:
        key = (b["provider"], b["date"], b["amount"])
        if key in seen:
            anomalies.append({"kind": "duplicate_bill", "provider": b["provider"], "date": b["date"]})
            continue
        seen.add(key)
        if incident_date and b["date"] < incident_date:
            anomalies.append({"kind": "pre_incident_bill", "provider": b["provider"], "date": b["date"]})
            continue
        if b["amount"] > HIGH_AMOUNT:
            anomalies.append({"kind": "high_amount", "provider": b["provider"], "date": b["date"]})
            continue
        bills.append(b)
    gaps = []
    for a, b in zip(events, events[1:]):
        days = (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days
        if days >= gap_threshold:
            gaps.append({"after": a["date"], "before": b["date"], "days": days})
    documented = {e["provider"] for e in events}
    missing = sorted(p for p in intake_providers if p not in documented)
    return {"case_id": case_id, "events": events, "bills": bills,
            "total_billed": round(sum(b["amount"] for b in bills), 2),
            "treatment_gaps": gaps, "missing_providers": missing,
            "billing_anomalies": anomalies}
