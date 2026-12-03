"""Deterministic field extraction from intake transcript + form.

This is the behaviour behind the small-tier stub model: in live mode an LLM
would do this job; in stub mode the same Pydantic AI agent runs with a
FunctionModel whose function is this extractor, so the pipeline, schemas,
retries and tracing are identical — only the model implementation differs.
"""
from __future__ import annotations
import json, re
from datetime import date

MONTHS = {m: i + 1 for i, m in enumerate(
    ["January","February","March","April","May","June","July","August",
     "September","October","November","December"])}
PROVIDERS = ["St. Mary Hospital","City Orthopedics","Riverside Physical Therapy",
             "Metro Imaging Center","County General Hospital","Lakeside Rehab"]
INJURIES = ["whiplash","lower back strain","fractured wrist","concussion",
            "knee sprain","lacerations","shoulder tear","ankle fracture"]
INSURERS = ["SafeAuto Mutual","Liberty National","Harbor Casualty","Summit Insurance"]
PHRASE_TYPE = {"a car accident": "motor_vehicle", "a slip and fall": "slip_and_fall",
               "a dog bite incident": "dog_bite"}
LIABILITY_PATTERNS = [
    ("clear_other_party", r"ran a red light|rear-ended me|wet floor with no warning sign|dog bit me without"),
    ("shared", r"both partly at fault"),
    ("unclear", r"don't remember exactly"),
    ("none", r"no one else was involved"),
]

def _excerpt(text: str, needle: str) -> str:
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if needle.lower() in sent.lower():
            return sent.strip()
    return ""

def extract_fields(transcript: str, form: dict) -> dict:
    out: dict = {"field_sources": {}}
    m = re.search(r"On ([A-Z][a-z]+) (\d{1,2}), (\d{4})", transcript)
    if m:
        out["incident_date"] = date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))).isoformat()
        out["field_sources"]["incident_date"] = _excerpt(transcript, m.group(0))
    else:
        out["incident_date"] = form.get("incident_date", "")
    out["incident_type"] = ""
    for phrase, t in PHRASE_TYPE.items():
        if phrase in transcript:
            out["incident_type"] = t
            out["field_sources"]["incident_type"] = _excerpt(transcript, phrase)
            break
    ms = re.search(r"in ([A-Z]{2})\.", transcript)
    out["state"] = ms.group(1) if ms else form.get("state", "")
    out["liability_signal"] = "unclear"
    for label, pat in LIABILITY_PATTERNS:
        hit = re.search(pat, transcript, re.I)
        if hit:
            out["liability_signal"] = label
            out["field_sources"]["liability_signal"] = _excerpt(transcript, hit.group(0))
            break
    out["injuries"] = sorted(i for i in INJURIES if i in transcript)
    if out["injuries"]:
        out["field_sources"]["injuries"] = _excerpt(transcript, out["injuries"][0])
    out["treatment_providers"] = sorted(p for p in PROVIDERS if f"treated at {p}" in transcript)
    mi = re.search(r"insured by ([A-Z][A-Za-z ]+?)\.", transcript)
    out["insurer"] = mi.group(1).strip() if mi and mi.group(1).strip() in INSURERS else ""
    if out["insurer"]:
        out["field_sources"]["insurer"] = _excerpt(transcript, "insured by")
    out["confidence"] = 0.9 if (out["injuries"] and out["liability_signal"] != "unclear") else 0.5
    return out

def parse_payload(prompt: str) -> dict:
    """The stub model receives the case as a JSON payload in the prompt."""
    start = prompt.find("{")
    return json.loads(prompt[start:]) if start >= 0 else {}
