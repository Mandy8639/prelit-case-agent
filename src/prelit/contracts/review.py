"""Playbook-driven clause review: deviation flags, redline proposals, obligations.

Deterministic checkers, one per playbook rule. Every deviation flag carries
a verbatim citation: the sentence that triggered the rule, or the full
clause span when the deviation is an absence (there is no smaller honest
span for something that is not there). Redline proposals are only ever
proposals: they are created in the HELD state and applied nowhere in this
module (see approval.py for the only path that applies one).
"""
from __future__ import annotations
import re
from .playbook import Playbook
from .segment import segment_contract

HELD = "HELD_FOR_APPROVAL"

def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

def _sentence_with(clause_text: str, needle: str) -> str:
    low = needle.lower()
    for s in _sentences(clause_text):
        if low in s.lower():
            return s
    return clause_text

def _dev(clause: dict, rule: dict, citation: str) -> dict:
    return {"clause_index": clause["index"], "clause_type": clause["clause_type"],
            "rule_id": rule["rule_id"], "severity": rule["severity"],
            "description": rule["description"], "citation": citation}

# --- individual rule checkers: (clause, rule, playbook) -> deviation | None

def _check_no_perpetual(clause, rule, pb):
    if re.search(rule["pattern"], clause["span"], re.I):
        return _dev(clause, rule, _sentence_with(clause["span"], "perpetu"))
    return None

def _check_confidentiality_term(clause, rule, pb):
    text = clause["span"]
    perpetual = pb.rule("confidentiality.no_perpetual")
    if re.search(perpetual["pattern"], text, re.I):
        return None  # the perpetual rule already flags this clause
    m = re.search(r"\((\d+)\)\s*years|(\d+)\s+years", text)
    if not m:
        if rule["rule_id"] == "confidentiality.term_missing":
            return _dev(clause, rule, text)
        return None
    years = int(m.group(1) or m.group(2))
    if rule["rule_id"] == "confidentiality.term_max_5y" and years > rule["max_years"]:
        return _dev(clause, rule, _sentence_with(text, "years"))
    return None

def _check_no_uncapped(clause, rule, pb):
    if re.search(rule["pattern"], clause["span"], re.I):
        return _dev(clause, rule, _sentence_with(clause["span"], "unlimited"))
    return None

def _check_cap_basis(clause, rule, pb):
    text = clause["span"]
    if "shall not exceed" not in text.lower():
        return None  # no cap stated: cap_missing (or no_uncapped) covers it
    basis = (re.search(r"fees paid[^.]{0,90}twelve \(12\) months", text, re.I)
             or re.search(r"twelve \(12\) months[^.]{0,60}fees", text, re.I))
    if not basis:
        return _dev(clause, rule, _sentence_with(text, "shall not exceed"))
    return None

def _check_cap_missing(clause, rule, pb):
    text = clause["span"].lower()
    if "shall not exceed" not in text and "unlimited" not in text:
        return _dev(clause, rule, clause["span"])
    return None

def _check_mutual(clause, rule, pb):
    text = clause["span"].lower()
    if any(p in text for p in rule["patterns"]):
        return None
    return _dev(clause, rule, _sentence_with(clause["span"], "indemnify"))

def _check_governing_law(clause, rule, pb):
    m = re.search(r"laws of the State of (New York|[A-Z][a-z]+(?: [A-Z][a-z]+)?)",
                  clause["span"])
    if not m:
        return None
    if m.group(1) not in pb.allowed_governing_law:
        return _dev(clause, rule, _sentence_with(clause["span"], "State of " + m.group(1)))
    return None

def _check_notice_min(clause, rule, pb):
    text = clause["span"]
    found = []
    for s in _sentences(text):
        if "notice" not in s.lower():
            continue
        for m in re.finditer(r"\((\d+)\)\s*days'\s*(?:prior written\s*)?notice"
                             r"|(\d+)\s*days'\s*(?:prior written\s*)?notice", s):
            found.append((int(m.group(1) or m.group(2)), s))
    if not found:
        return None
    days, sentence = min(found, key=lambda t: t[0])
    if days < rule["min_days"]:
        return _dev(clause, rule, sentence)
    return None

def _breach_period_hours(clause_text: str) -> tuple[int | None, str | None]:
    """Notification period (hours) from the breach/incident sentence, if any."""
    for s in _sentences(clause_text):
        low = s.lower()
        if "notif" not in low or ("breach" not in low and "incident" not in low):
            continue
        if re.search(r"seventy-two \(72\) hours", s):
            return 72, s
        m = re.search(r"\((\d+)\)\s*(hours|days)", s)
        if m:
            n = int(m.group(1))
            return (n if m.group(2) == "hours" else n * 24), s
        return None, s
    return None, None

def _check_breach_notice(clause, rule, pb):
    hours, sentence = _breach_period_hours(clause["span"])
    if rule["rule_id"] == "data_protection.breach_notice_missing":
        if hours is None:
            return _dev(clause, rule, clause["span"])
        return None
    if hours is not None and hours > rule["max_hours"]:
        return _dev(clause, rule, sentence)
    return None

def _check_subprocessor_notice(clause, rule, pb):
    text = clause["span"]
    m = re.search(r"sub-?processors?", text, re.I)
    if not m:
        return _dev(clause, rule, text)  # silent on sub-processors: absence flag
    # The notice patterns count only inside the sub-processor sentence(s):
    # a breach-notification promise elsewhere in the clause is not notice
    # of a sub-processor change.
    sub_sentences = [s for s in _sentences(text)
                     if re.search(r"sub-?processors?", s, re.I)]
    if any(p in s.lower() for s in sub_sentences for p in rule["patterns"]):
        return None
    return _dev(clause, rule, _sentence_with(text, m.group(0)))

CHECKERS = {
    "confidentiality.no_perpetual": _check_no_perpetual,
    "confidentiality.term_max_5y": _check_confidentiality_term,
    "confidentiality.term_missing": _check_confidentiality_term,
    "liability_cap.no_uncapped": _check_no_uncapped,
    "liability_cap.cap_basis_fees_12mo": _check_cap_basis,
    "liability_cap.cap_missing": _check_cap_missing,
    "indemnification.mutual_required": _check_mutual,
    "governing_law.allowed_state": _check_governing_law,
    "term_termination.notice_min_30": _check_notice_min,
    "data_protection.breach_notice_72h": _check_breach_notice,
    "data_protection.breach_notice_missing": _check_breach_notice,
    "data_protection.subprocessor_notice": _check_subprocessor_notice,
}

# --- obligations -----------------------------------------------------------

ACTORS = ["Receiving Party", "Disclosing Party", "Provider", "Customer",
          "Processor", "Controller"]
_ACTOR_RE = re.compile(r"(Receiving Party|Disclosing Party|Provider|Customer"
                       r"|Processor|Controller) shall (.+?)\.?$")
_WHEN_RE = re.compile(r"\b(within .+|upon .+)$")

def extract_obligations(text: str) -> list[dict]:
    """Obligations are commitments with a who, a what, and a when.

    A sentence counts when a named party 'shall' do something with a
    temporal trigger or deadline ('within ...' / 'upon ...'). Shall
    sentences without a when are duties, not obligations, and are skipped.
    """
    out = []
    for s in _sentences(text):
        m = _ACTOR_RE.search(s)
        if not m:
            continue
        rest = m.group(2).strip()
        wm = _WHEN_RE.search(rest)
        if not wm:
            continue
        out.append({"actor": m.group(1), "action": rest[:wm.start()].strip(),
                    "when": wm.group(1).strip(), "citation": s})
    return out

# --- review ----------------------------------------------------------------

def review_contract(contract: dict, pb: Playbook) -> dict:
    clauses = segment_contract(contract["text"])
    deviations = []
    for clause in clauses:
        for rule in pb.rules_for(clause["clause_type"]):
            checker = CHECKERS.get(rule["rule_id"])
            if checker is None:
                continue
            d = checker(clause, rule, pb)
            if d is not None:
                d = {"contract_id": contract["id"], **d}
                deviations.append(d)
    proposals = []
    for d in deviations:
        proposals.append({
            "proposal_id": f"{contract['id']}::{d['rule_id']}",
            "contract_id": contract["id"], "clause_index": d["clause_index"],
            "clause_type": d["clause_type"], "rule_id": d["rule_id"],
            "severity": d["severity"], "original_span": d["citation"],
            "suggested_text": pb.standard_language[d["clause_type"]],
            "status": HELD})
    return {"contract_id": contract["id"], "kind": contract["kind"],
            "title": contract["title"], "parties": contract["parties"],
            "effective_date": contract["effective_date"],
            "clauses": clauses, "deviations": deviations,
            "proposals": proposals,
            "obligations": extract_obligations(contract["text"])}

def build_rollup(reviews: list[dict]) -> dict:
    per_contract, by_sev, by_type = [], {"high": 0, "medium": 0, "low": 0}, {}
    total_dev, total_ob = 0, 0
    for r in reviews:
        sev = {"high": 0, "medium": 0, "low": 0}
        for d in r["deviations"]:
            sev[d["severity"]] += 1
            by_sev[d["severity"]] += 1
            by_type[d["clause_type"]] = by_type.get(d["clause_type"], 0) + 1
        total_dev += len(r["deviations"])
        total_ob += len(r["obligations"])
        per_contract.append({
            "contract_id": r["contract_id"], "kind": r["kind"],
            "parties": r["parties"], "clauses_reviewed": len(r["clauses"]),
            "deviations_total": len(r["deviations"]),
            "deviations_by_severity": sev,
            "obligations_count": len(r["obligations"]),
            "status": "clean" if not r["deviations"] else "deviations_found"})
    return {"contracts": per_contract,
            "portfolio": {"contracts_reviewed": len(reviews),
                          "total_deviations": total_dev,
                          "deviations_by_severity": by_sev,
                          "deviations_by_clause_type": by_type,
                          "clean_contracts": sum(1 for c in per_contract
                                                 if c["status"] == "clean"),
                          "total_obligations": total_ob}}
