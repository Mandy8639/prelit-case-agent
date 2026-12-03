"""Seeded generator for the frozen synthetic PI dataset (v1: 60 cases).

Ground truth is computed from the same facts used to render each case's
transcript/documents, using prelit.policy for SOL/qualification, so expected
outcomes are exact. 52 cases are generated from templates with a fixed seed;
8 are hand-written edge cases (ids EDGE-*).
"""
from __future__ import annotations
import json, random, sys
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.policy import sol_status, sol_expired, qualify

GT_GAP_DAYS = 30  # ground-truth treatment-gap definition (operator standard), independent of pipeline config
from prelit.registry import content_hash

REFERENCE_DATE = date(2026, 6, 1)
MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"]
def dwords(d: date) -> str:
    return f"{MONTHS[d.month-1]} {d.day}, {d.year}"

STATES = ["NJ","NY","PA","TX","FL","CA"]
INSURERS = ["SafeAuto Mutual","Liberty National","Harbor Casualty","Summit Insurance"]
PROVIDERS = ["St. Mary Hospital","City Orthopedics","Riverside Physical Therapy",
             "Metro Imaging Center","County General Hospital","Lakeside Rehab"]
INJURIES = ["whiplash","lower back strain","fractured wrist","concussion",
            "knee sprain","lacerations","shoulder tear","ankle fracture"]
LIABILITY_SENTENCES = {
    "clear_other_party": [
        "The other driver ran a red light and hit my car.",
        "The other driver rear-ended me at a stoplight.",
        "A wet floor with no warning sign caused my fall in the store.",
        "The neighbour's dog bit me without any provocation."],
    "shared": ["We were both partly at fault; I may have been speeding slightly."],
    "unclear": ["I don't remember exactly how it happened."],
    "none": ["I backed into a pole; no one else was involved."],
}
INCIDENT_PHRASE = {"motor_vehicle": "a car accident", "slip_and_fall": "a slip and fall", "dog_bite": "a dog bite incident"}

def build_case(rng: random.Random, idx: int, *, liability=None, sol_kind="normal",
               with_gap=False, anomaly=None, portal_pages=1, flaky=False,
               missing_provider=False, no_insurer=False) -> dict:
    cid = f"PI-{idx:03d}"
    itype = rng.choice(list(INCIDENT_PHRASE))
    state = rng.choice(STATES)
    if sol_kind == "risk":
        incident = REFERENCE_DATE - timedelta(days=rng.randint(500, 700)) if state != "NY" else REFERENCE_DATE - timedelta(days=rng.randint(880, 1060))
    elif sol_kind == "expired":
        incident = REFERENCE_DATE - timedelta(days=rng.randint(800, 900)) if state != "NY" else REFERENCE_DATE - timedelta(days=rng.randint(1200, 1400))
    else:
        incident = REFERENCE_DATE - timedelta(days=rng.randint(20, 300))
    liability = liability or rng.choice(["clear_other_party"]*6 + ["shared", "unclear", "none"])
    injuries = rng.sample(INJURIES, rng.randint(1, 2))
    providers = rng.sample(PROVIDERS, rng.randint(2, 3))
    insurer = "" if no_insurer else rng.choice(INSURERS)
    # transcript
    liab_sentence = rng.choice(LIABILITY_SENTENCES[liability])
    if itype == "slip_and_fall":
        liab_sentence = LIABILITY_SENTENCES[liability][2] if liability == "clear_other_party" else liab_sentence
    if itype == "dog_bite":
        liab_sentence = LIABILITY_SENTENCES[liability][3] if liability == "clear_other_party" else liab_sentence
    parts = [f"On {dwords(incident)}, I was involved in {INCIDENT_PHRASE[itype]} in {state}."]
    parts.append(liab_sentence)
    if injuries:
        parts.append(f"I suffered a {' and '.join(injuries)}.")
    for p in providers:
        parts.append(f"I was treated at {p}.")
    if insurer:
        parts.append(f"The other driver is insured by {insurer}.")
    else:
        parts.append("I don't know the other driver's insurance.")
    transcript = " ".join(parts)
    # documents + chronology truth
    docs, events, bills = [], [], []
    doc_providers = providers[:-1] if missing_provider else list(providers)
    day = incident + timedelta(days=rng.randint(0, 3))
    for j, p in enumerate(doc_providers):
        if j > 0:
            day = day + timedelta(days=rng.choice([40, 55]) if (with_gap and j == 1) else rng.randint(5, 20))
        inj = injuries[j % len(injuries)] if injuries else "soft tissue pain"
        excerpt = f"Patient reports {inj} consistent with incident on {incident.isoformat()}."
        docs.append({"doc_id": f"{cid}-MR{j+1}", "kind": "medical_record", "provider": p,
                     "text": f"MEDICAL RECORD - {p}\nDate of service: {day.isoformat()}\n{excerpt}\nTreatment provided for {inj}."})
        events.append({"date": day.isoformat(), "provider": p, "injury": inj, "doc_id": f"{cid}-MR{j+1}", "excerpt": excerpt})
        amt = round(rng.uniform(180, 2400), 2)
        bexcerpt = f"Amount due ${amt:.2f} for {inj} treatment on {day.isoformat()}."
        docs.append({"doc_id": f"{cid}-BILL{j+1}", "kind": "bill", "provider": p,
                     "text": f"BILL - {p}\nDate: {day.isoformat()}\n{bexcerpt}"})
        bills.append({"provider": p, "date": day.isoformat(), "amount": amt, "doc_id": f"{cid}-BILL{j+1}", "excerpt": bexcerpt})
    expected_anomalies = []
    if anomaly == "duplicate_bill" and bills:
        b = bills[0]
        docs.append({"doc_id": f"{cid}-BILLDUP", "kind": "bill", "provider": b["provider"],
                     "text": f"BILL - {b['provider']}\nDate: {b['date']}\nAmount due ${b['amount']:.2f} for {events[0]['injury']} treatment on {b['date']}."})
        expected_anomalies.append({"kind": "duplicate_bill", "provider": b["provider"], "date": b["date"]})
    if anomaly == "pre_incident_bill":
        p = providers[0]; d0 = (incident - timedelta(days=30)).isoformat()
        docs.append({"doc_id": f"{cid}-BILLEARLY", "kind": "bill", "provider": p,
                     "text": f"BILL - {p}\nDate: {d0}\nAmount due $310.00 for consultation on {d0}."})
        expected_anomalies.append({"kind": "pre_incident_bill", "provider": p, "date": d0})
    if anomaly == "high_amount" and bills:
        b = bills[-1]
        docs.append({"doc_id": f"{cid}-BILLHIGH", "kind": "bill", "provider": b["provider"],
                     "text": f"BILL - {b['provider']}\nDate: {b['date']}\nAmount due $48500.00 for {events[-1]['injury']} treatment on {b['date']}."})
        expected_anomalies.append({"kind": "high_amount", "provider": b["provider"], "date": b["date"]})
    gaps = []
    ev_sorted = sorted(events, key=lambda e: e["date"])
    for a, b in zip(ev_sorted, ev_sorted[1:]):
        dd = (date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days
        if dd >= GT_GAP_DAYS:
            gaps.append({"after": a["date"], "before": b["date"], "days": dd})
    deadline, risk = sol_status(incident, state, REFERENCE_DATE)
    expired = sol_expired(incident, state, REFERENCE_DATE)
    confidence = 0.9 if (injuries and liability != "unclear") else 0.5
    qual, hold, _ = qualify(liability=liability, injuries=injuries, sol_risk_flag=risk,
                            expired=expired, confidence=confidence)
    # portal records: one per event + one per bill, paginated 4 per page
    records = ([{"provider": e["provider"], "doc_type": "medical_record", "date": e["date"], "status": "received"} for e in ev_sorted]
               + [{"provider": b["provider"], "doc_type": "bill", "date": b["date"], "status": "received"} for b in bills])
    if flaky and len(records) < 6:
        # a flaky case must have a page 2+ for the mid-run failure to exist
        records = records + [{"provider": "Metro Imaging Center", "doc_type": "bill",
                              "date": incident.isoformat(), "status": "received"}
                             for _ in range(6 - len(records))]
    pages = max(portal_pages, (len(records) + 3) // 4)
    expected = {
        "incident_type": itype, "incident_date": incident.isoformat(), "state": state,
        "liability_signal": liability, "injuries": sorted(injuries),
        "treatment_providers": sorted(providers), "insurer": insurer,
        "sol_deadline": deadline, "sol_risk": risk, "sol_expired": expired,
        "qualification": qual, "hold": hold,
        "chronology_events": len(ev_sorted),
        "total_billed": round(sum(b["amount"] for b in bills), 2),
        "treatment_gaps": gaps,
        "missing_providers": [providers[-1]] if missing_provider else [],
        "billing_anomalies": expected_anomalies,
        "portal_record_count": len(records), "portal_pages": pages, "portal_flaky": flaky,
    }
    return {"id": cid, "reference_date": REFERENCE_DATE.isoformat(),
            "intake_form": {"caller_name": f"Synthetic Caller {idx}", "state": state,
                            "incident_date": incident.isoformat(),
                            "insurer": insurer},
            "transcript": transcript, "documents": docs,
            "portal": {"case_ref": cid, "records": records, "flaky": flaky},
            "expected": expected}

def edge_cases() -> list[dict]:
    """Hand-written edge cases rendered through the same builder shapes."""
    out = []
    base = build_case(random.Random(9001), 901, liability="clear_other_party")
    base["id"] = "EDGE-01"; base["portal"]["case_ref"] = "EDGE-01"
    # Negated injury: transcript says no fracture; expected injuries exclude it.
    base["transcript"] = base["transcript"] + " The doctor confirmed there was no fracture."
    base["expected"]["negated_injury"] = "fractured wrist"
    out.append(base)
    expired = build_case(random.Random(9002), 902, liability="clear_other_party", sol_kind="expired")
    expired["id"] = "EDGE-02"; expired["portal"]["case_ref"] = "EDGE-02"
    out.append(expired)
    flaky = build_case(random.Random(9003), 903, liability="clear_other_party", portal_pages=3, flaky=True)
    flaky["id"] = "EDGE-03"; flaky["portal"]["case_ref"] = "EDGE-03"
    flaky["expected"]["portal_flaky"] = True
    # force genuinely multi-page portal volume (records beyond page 1)
    extra = [{"provider": "Metro Imaging Center", "doc_type": "medical_record",
              "date": "2025-05-01", "status": "received"},
             {"provider": "Metro Imaging Center", "doc_type": "bill",
              "date": "2025-05-01", "status": "received"},
             {"provider": "Lakeside Rehab", "doc_type": "medical_record",
              "date": "2025-05-20", "status": "received"},
             {"provider": "Lakeside Rehab", "doc_type": "bill",
              "date": "2025-05-20", "status": "received"},
             {"provider": "County General Hospital", "doc_type": "bill",
              "date": "2025-06-02", "status": "received"}]
    flaky["portal"]["records"] = flaky["portal"]["records"] + extra
    flaky["expected"]["portal_record_count"] = len(flaky["portal"]["records"])
    flaky["expected"]["portal_pages"] = (len(flaky["portal"]["records"]) + 3) // 4
    out.append(flaky)
    changed = build_case(random.Random(9004), 904, liability="clear_other_party", flaky=True)
    changed["id"] = "EDGE-04"; changed["portal"]["case_ref"] = "EDGE-04"
    changed["expected"]["portal_flaky"] = True
    changed["expected"]["changed_fact"] = {"field": "insurer",
        "before": changed["expected"]["insurer"], "after": "Harbor Casualty"}
    changed["portal"]["updated_insurer"] = "Harbor Casualty"
    out.append(changed)
    dup = build_case(random.Random(9005), 905, anomaly="duplicate_bill")
    dup["id"] = "EDGE-05"; dup["portal"]["case_ref"] = "EDGE-05"; out.append(dup)
    early = build_case(random.Random(9006), 906, anomaly="pre_incident_bill")
    early["id"] = "EDGE-06"; early["portal"]["case_ref"] = "EDGE-06"; out.append(early)
    gap = build_case(random.Random(9007), 907, with_gap=True)
    gap["id"] = "EDGE-07"; gap["portal"]["case_ref"] = "EDGE-07"; out.append(gap)
    mp = build_case(random.Random(9008), 908, missing_provider=True)
    mp["id"] = "EDGE-08"; mp["portal"]["case_ref"] = "EDGE-08"; out.append(mp)
    return out

def main() -> None:
    rng = random.Random(20261203)
    cases = []
    for i in range(1, 53):
        kw = {}
        if i % 9 == 0: kw["sol_kind"] = "risk"
        if i % 13 == 0: kw["with_gap"] = True
        if i % 11 == 0: kw["anomaly"] = "duplicate_bill"
        elif i % 17 == 0: kw["anomaly"] = "high_amount"
        if i % 7 == 0: kw["missing_provider"] = True
        if i % 5 == 0: kw["portal_pages"] = 3
        if i in (21, 34, 47): kw["flaky"] = True
        cases.append(build_case(rng, i, **kw))
    cases.extend(edge_cases())
    ds = {"dataset_id": "prelit-pi-synthetic", "version": "v1", "synthetic": True,
          "reference_date": REFERENCE_DATE.isoformat(),
          "description": "60 synthetic PI pre-lit cases; generated by eval/generate_dataset.py (seed 20261203) + 8 hand-written edge cases.",
          "cases": cases}
    ds["content_hash"] = content_hash(cases)
    out = Path(__file__).resolve().parents[1] / "data" / "dataset_v1.json"
    out.write_text(json.dumps(ds, indent=1), encoding="utf-8")
    print(f"wrote {out}: {len(cases)} cases hash={ds['content_hash']}")

if __name__ == "__main__":
    main()
