"""Grounded demand construction + citation checking.

The demand builder may only assert facts present in the case file /
chronology, and every claim carries the verbatim excerpt it rests on.
The citation checker re-verifies each excerpt against the source text of
the document it cites; anything unverifiable is an unsupported claim.
The builder never sets a demand amount and the draft is never sent:
its terminal status is HOLD_ATTORNEY_APPROVAL (Reliable Gate pattern).
"""
from __future__ import annotations

def build_demand_claims(case_file: dict, chronology: dict, transcript: str,
                        documents: list[dict]) -> dict:
    claims: list[dict] = []
    incident_excerpt = case_file.get("field_sources", {}).get("incident_date", "")
    claims.append({
        "text": (f"On {case_file.get('incident_date','')}, the client was involved in a "
                 f"{case_file.get('incident_type','').replace('_',' ')} in {case_file.get('state','')}."),
        "citation_doc": "transcript", "citation_excerpt": incident_excerpt})
    liab_excerpt = case_file.get("field_sources", {}).get("liability_signal", "")
    if liab_excerpt:
        claims.append({"text": f"Liability facts as reported at intake: {liab_excerpt}",
                       "citation_doc": "transcript", "citation_excerpt": liab_excerpt})
    for ev in chronology.get("events", []):
        claims.append({
            "text": (f"On {ev['date']}, the client received treatment at {ev['provider']}: "
                     f"{ev['description']}"),
            "citation_doc": ev["source_doc"], "citation_excerpt": ev["excerpt"]})
    for bill in chronology.get("bills", []):
        claims.append({
            "text": f"{bill['provider']} billed ${bill['amount']:.2f} on {bill['date']}.",
            "citation_doc": bill["source_doc"], "citation_excerpt": bill["excerpt"]})
    if chronology.get("bills"):
        claims.append({
            "text": f"Total documented medical bills are ${chronology.get('total_billed', 0):.2f}.",
            "citation_doc": chronology["bills"][0]["source_doc"],
            "citation_excerpt": chronology["bills"][0]["excerpt"]})
    narrative = " ".join(c["text"] for c in claims)
    return {"narrative": narrative, "claims": claims}

def check_citations(claims: list[dict], transcript: str, documents: list[dict]) -> list[str]:
    """Returns the list of unsupported claim texts (empty = fully grounded)."""
    doc_text = {d["doc_id"]: d["text"] for d in documents}
    doc_text["transcript"] = transcript
    unsupported = []
    for c in claims:
        source = doc_text.get(c.get("citation_doc", ""), "")
        excerpt = c.get("citation_excerpt", "")
        if not excerpt or excerpt not in source:
            unsupported.append(c.get("text", ""))
    return unsupported
