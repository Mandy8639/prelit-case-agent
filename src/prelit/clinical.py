"""Clinical-abstraction mode (Step 7 extension, Century Health target).

The case pipeline's Document stage extracts a chronology from synthetic
medical records with a verbatim source excerpt on every event. This module
applies the same grounding discipline to a different document problem:
abstracting longitudinal clinical records (multi-visit notes, exam notes,
MRI reports, referral summaries spanning months to years) into structured
specialty variables — the shape of Century Health's CHARM abstraction
work — with clinician-adjudicated ground truth and per-variable cohort
accuracy.

Design, mirroring the repo's existing patterns:

- Two deterministic abstractors read each record. Abstractor A
  (primary-notes) reads only primary documents (clinic notes, exam
  notes, MRI reports) with strict patterns and takes the LATEST dated
  value per variable. Abstractor B (summary-first) reads the referral
  summary first, then the remaining documents in order, with strict plus
  looser summary patterns, and takes the FIRST match. They are
  SIMULATED stand-ins for a clinician panel — deterministic strategies,
  not clinicians and not models; no real patient data exists anywhere
  in this module or its dataset.
- Every supported value carries a verbatim source excerpt and the
  document it came from. A variable the record does not support is
  marked unsupported (abstain) — it is never filled in.
- `verify_support` re-checks a claimed value the way the chronology
  citation check does, and harder: the excerpt must appear verbatim in
  the cited document AND re-running the variable's strict primary
  pattern on that document must yield the claimed value. A claim whose
  citation does not actually support it (fabricated support) fails.
- Adjudication resolves the two abstractors per variable: agreement is
  accepted; a disagreement is settled by support verification, then by
  source recency; a claim that fails verification is rejected and the
  rejection is logged. Every disagreement — including abstain-vs-value
  — is written to the adjudication log, never hidden.
- `relapse_count_12m` is a derived variable: it is supported only when
  the record contains at least one primary note inside the 12-month
  window (coverage); its support is the list of counted episode
  excerpts, each individually verifiable.
"""
from __future__ import annotations
import re
from datetime import date, timedelta

PANEL_NOTICE = ("Simulated panel: the two abstractors and the adjudicator are "
                "deterministic strategies standing in for clinician abstractors "
                "and an adjudicating clinician. No clinician participated and "
                "no real patient data is used — all records are synthetic.")

PRIMARY_KINDS = ("clinic_note", "exam_note", "mri_report")
SUMMARY_KIND = "referral_summary"

VARIABLES = ["diagnosis", "current_dmt", "latest_edss", "last_relapse_date",
             "relapse_count_12m", "mri_new_t2_lesions_latest"]

# Strict patterns: the primary record's own phrasing. A value extracted
# under a strict pattern is re-derivable from its excerpt alone, which is
# what makes support verification possible.
STRICT = {
    "diagnosis": re.compile(r"Assessment: ([^.\n]+)\."),
    "current_dmt": re.compile(r"Current disease-modifying therapy: ([^.\n]+)\."),
    "latest_edss": re.compile(r"EDSS: (\d+(?:\.\d+)?)"),
    "mri_new_t2_lesions_latest": re.compile(r"MRI brain: (\d+) new T2 lesions"),
}
RELAPSE_STRICT = re.compile(r"Relapse episode beginning (\d{4}-\d{2}-\d{2})")

# Loose patterns: referral-summary phrasing. Only abstractor B uses them;
# claims sourced this way must still pass strict re-extraction at
# adjudication time, which summary phrasing cannot — by design, so a
# summary assertion that the primary record does not back is rejected.
LOOSE = {
    "diagnosis": re.compile(r"diagnosis listed as ([^.\n]+)\."),
    "current_dmt": re.compile(r"reportedly receiving ([A-Za-z][A-Za-z-]*) for"),
    "latest_edss": re.compile(r"EDSS reported as (\d+(?:\.\d+)?)"),
}
RELAPSE_LOOSE = re.compile(r"relapse reported on (\d{4}-\d{2}-\d{2})")

SINGLE_VALUE_VARS = ["diagnosis", "current_dmt", "latest_edss",
                     "mri_new_t2_lesions_latest"]


def _line_of(text: str, start: int) -> str:
    """The full line containing offset `start` — the excerpt unit."""
    lo = text.rfind("\n", 0, start) + 1
    hi = text.find("\n", start)
    return text[lo:hi if hi != -1 else len(text)].strip()


def _coerce(var: str, raw: str):
    if var == "mri_new_t2_lesions_latest":
        return int(raw)
    return raw.strip()


def _scan_single(docs: list[dict], var: str, patterns: list,
                 latest: bool) -> dict:
    """Scan docs for one single-value variable under the given patterns.

    latest=True picks the match from the latest-dated document (ties:
    last in scan order); latest=False picks the first match in scan
    order. Returns a supported entry or an abstention.
    """
    hits = []
    for doc in docs:
        for pat in patterns:
            m = pat.search(doc["text"])
            if m:
                hits.append({"value": _coerce(var, m.group(1)),
                             "excerpt": _line_of(doc["text"], m.start()),
                             "source_doc": doc["doc_id"],
                             "source_kind": doc["kind"],
                             "date": doc["date"]})
                break  # one value per document per variable
    if not hits:
        return {"value": None, "status": "unsupported",
                "reason": f"no supporting statement for {var} in the scanned documents"}
    pick = max(hits, key=lambda h: h["date"]) if latest else hits[0]
    return {"value": pick["value"], "status": "supported",
            "excerpt": pick["excerpt"], "source_doc": pick["source_doc"],
            "source_kind": pick["source_kind"], "date": pick["date"]}


def _scan_relapses(docs: list[dict], loose: bool) -> list[dict]:
    """All relapse episodes visible in docs, deduplicated by date."""
    pats = [RELAPSE_STRICT] + ([RELAPSE_LOOSE] if loose else [])
    seen: dict[str, dict] = {}
    for doc in docs:
        for pat in pats:
            for m in pat.finditer(doc["text"]):
                d = m.group(1)
                if d not in seen:
                    seen[d] = {"date": d, "source_doc": doc["doc_id"],
                               "excerpt": _line_of(doc["text"], m.start())}
    return [seen[d] for d in sorted(seen)]


def _relapse_entries(episodes: list[dict], case: dict) -> dict:
    """Derive last_relapse_date + relapse_count_12m from an episode set."""
    ref = date.fromisoformat(case["reference_date"])
    window_start = ref - timedelta(days=365)
    out: dict[str, dict] = {}
    if episodes:
        last = episodes[-1]
        out["last_relapse_date"] = {"value": last["date"], "status": "supported",
                                    "excerpt": last["excerpt"],
                                    "source_doc": last["source_doc"]}
    else:
        out["last_relapse_date"] = {"value": None, "status": "unsupported",
                                    "reason": "no relapse episode in the record"}
    in_window = [e for e in episodes
                 if window_start <= date.fromisoformat(e["date"]) <= ref]
    covered = any(d["kind"] in PRIMARY_KINDS
                  and window_start <= date.fromisoformat(d["date"]) <= ref
                  for d in case["documents"])
    if covered:
        out["relapse_count_12m"] = {
            "value": len(in_window), "status": "supported",
            "window": [window_start.isoformat(), ref.isoformat()],
            "supporting_episodes": in_window}
    else:
        out["relapse_count_12m"] = {
            "value": None, "status": "unsupported",
            "reason": "no primary note inside the 12-month window; "
                      "the count cannot be grounded"}
    return out


def abstract_primary(case: dict) -> dict:
    """Abstractor A: primary documents only, strict patterns, latest wins."""
    docs = [d for d in case["documents"] if d["kind"] in PRIMARY_KINDS]
    out = {var: _scan_single(docs, var, [STRICT[var]], latest=True)
           for var in SINGLE_VALUE_VARS}
    out.update(_relapse_entries(_scan_relapses(docs, loose=False), case))
    return out


def abstract_inclusive(case: dict) -> dict:
    """Abstractor B: referral summary first, then the rest in order;
    strict + loose patterns; first match wins."""
    docs = sorted(case["documents"],
                  key=lambda d: 0 if d["kind"] == SUMMARY_KIND else 1)
    out = {}
    for var in SINGLE_VALUE_VARS:
        pats = [STRICT[var]] + ([LOOSE[var]] if var in LOOSE else [])
        out[var] = _scan_single(docs, var, pats, latest=False)
    out.update(_relapse_entries(_scan_relapses(docs, loose=True), case))
    return out


def abstract_case(case: dict) -> dict:
    """Both abstractors over one case (the `abstract` stage's effect)."""
    return {"a": abstract_primary(case), "b": abstract_inclusive(case)}


def verify_support(var: str, entry: dict, documents: list[dict]) -> tuple[bool, str]:
    """Re-check one claimed value against the record.

    A claim verifies iff its excerpt appears verbatim in the cited
    document AND the variable's strict primary pattern, re-run on that
    document, yields the claimed value. Derived counts verify iff every
    counted episode's excerpt verifies the same way and the count of
    in-window episodes equals the claimed value.
    """
    if entry.get("status") != "supported":
        return False, "entry is an abstention, not a claim"
    by_id = {d["doc_id"]: d for d in documents}
    if var == "relapse_count_12m":
        eps = entry.get("supporting_episodes", [])
        if len(eps) != entry["value"]:
            return False, f"claims {entry['value']} episodes but lists {len(eps)}"
        for ep in eps:
            doc = by_id.get(ep["source_doc"])
            if doc is None or ep["excerpt"] not in doc["text"]:
                return False, f"episode excerpt not verbatim in {ep['source_doc']}"
            if ep["date"] not in RELAPSE_STRICT.findall(doc["text"]):
                return False, (f"episode {ep['date']} not stated under the primary "
                               f"pattern in {ep['source_doc']}")
        return True, "every counted episode is verbatim-supported"
    doc = by_id.get(entry.get("source_doc", ""))
    if doc is None:
        return False, f"cited document {entry.get('source_doc')} not in the record"
    if not entry.get("excerpt") or entry["excerpt"] not in doc["text"]:
        return False, "excerpt is not verbatim in the cited document"
    if var == "last_relapse_date":
        dates = RELAPSE_STRICT.findall(doc["text"])
        if entry["value"] not in dates:
            return False, "cited document does not state this relapse under the primary pattern"
        return True, "excerpt verbatim and states the claimed relapse"
    m = STRICT[var].search(doc["text"])
    if not m or _coerce(var, m.group(1)) != entry["value"]:
        return False, "cited document does not support the claimed value under the primary pattern"
    return True, "excerpt verbatim and supports the claimed value"


def _same(x: dict, y: dict) -> bool:
    return x.get("status") == y.get("status") and x.get("value") == y.get("value")


def adjudicate_case(case: dict, abstractions: dict) -> dict:
    """Resolve abstractor A vs B per variable into adjudicated gold.

    Returns the gold variables plus the adjudication log: one entry per
    disagreement, with both claims, the resolution and the reason. A
    claim rejected for failing support verification is flagged
    `rejected_unverified` — the fabricated-support catch.
    """
    a, b = abstractions["a"], abstractions["b"]
    docs = case["documents"]
    gold: dict[str, dict] = {}
    log: list[dict] = []
    for var in VARIABLES:
        x, y = a[var], b[var]
        if _same(x, y):
            gold[var] = x
            continue
        entry = {"variable": var,
                 "abstractor_a": {"value": x.get("value"), "status": x["status"],
                                  "source_doc": x.get("source_doc")},
                 "abstractor_b": {"value": y.get("value"), "status": y["status"],
                                  "source_doc": y.get("source_doc")},
                 "resolution": None, "reason": "", "rejected_unverified": False}
        if x["status"] == "supported" and y["status"] == "supported":
            vx, rx = verify_support(var, x, docs)
            vy, ry = verify_support(var, y, docs)
            if vx and not vy:
                gold[var] = x
                entry.update(resolution=x["value"], rejected_unverified=True,
                             reason=f"A's claim verifies; B's claim rejected: {ry}")
            elif vy and not vx:
                gold[var] = y
                entry.update(resolution=y["value"], rejected_unverified=True,
                             reason=f"B's claim verifies; A's claim rejected: {rx}")
            elif vx and vy:
                if x.get("date") and y.get("date") and x["date"] != y["date"]:
                    win = x if x["date"] > y["date"] else y
                    entry.update(resolution=win["value"],
                                 reason="both claims verify; the later-dated source wins")
                else:
                    win = x
                    entry.update(resolution=win["value"],
                                 reason="both claims verify; the primary-notes strategy is preferred")
                gold[var] = win
            else:
                gold[var] = {"value": None, "status": "unsupported",
                             "reason": "neither abstractor's claim verified"}
                entry.update(resolution=None, rejected_unverified=True,
                             reason=f"neither claim verifies (A: {rx}; B: {ry})")
        elif x["status"] == "supported":  # B abstained
            vx, rx = verify_support(var, x, docs)
            if vx:
                gold[var] = x
                entry.update(resolution=x["value"],
                             reason="B abstained; A's claim verifies against the record")
            else:
                gold[var] = {"value": None, "status": "unsupported",
                             "reason": "the only claim failed verification"}
                entry.update(resolution=None, rejected_unverified=True,
                             reason=f"A's claim rejected: {rx}")
        else:  # A abstained, B claims
            vy, ry = verify_support(var, y, docs)
            if vy:
                gold[var] = y
                entry.update(resolution=y["value"],
                             reason="A abstained; B's claim verifies against the record")
            else:
                gold[var] = {"value": None, "status": "unsupported",
                             "reason": "the only claim failed verification"}
                entry.update(resolution=None, rejected_unverified=True,
                             reason=f"B's claim rejected: {ry}")
        log.append(entry)
    return {"variables": gold, "adjudication_log": log, "panel": PANEL_NOTICE}


def score_cohort(cases: list[dict], results: dict[str, dict]) -> dict:
    """Per-variable cohort accuracy of adjudicated output vs gold.

    A variable instance is correct iff the status matches gold and, when
    supported, the value matches. A supported value where gold abstains
    is a fabricated fill (the hard-fail analogue of a permission leak).
    Groundedness re-verifies every supported output's own excerpt
    independently of how adjudication produced it.
    """
    per_var = {v: {"instances": 0, "correct": 0, "gold_supported": 0,
                   "gold_unsupported": 0, "abstained": 0, "fabricated_fills": 0}
               for v in VARIABLES}
    grounded_ok = grounded_total = 0
    missed_disagreements: list[dict] = []
    missed_fabrications: list[dict] = []
    disagreements_logged = 0
    fabrications_caught = 0
    for case in cases:
        exp = case["expected"]
        res = results[case["id"]]
        logged = {e["variable"]: e for e in res["adjudication_log"]}
        disagreements_logged += len(res["adjudication_log"])
        for var in VARIABLES:
            got, want = res["variables"][var], exp["gold"][var]
            pv = per_var[var]
            pv["instances"] += 1
            if want["status"] == "supported":
                pv["gold_supported"] += 1
            else:
                pv["gold_unsupported"] += 1
            if got["status"] == "unsupported":
                pv["abstained"] += 1
            if want["status"] == "unsupported" and got["status"] == "supported":
                pv["fabricated_fills"] += 1
            if _same(got, want):
                pv["correct"] += 1
            if got["status"] == "supported":
                grounded_total += 1
                ok, _ = verify_support(var, got, case["documents"])
                grounded_ok += 1 if ok else 0
        for var in exp.get("disagreements", []):
            if var not in logged:
                missed_disagreements.append({"case_id": case["id"], "variable": var})
        for var in exp.get("fabricated_rejected", []):
            e = logged.get(var)
            if e and e["rejected_unverified"] and _same(res["variables"][var], exp["gold"][var]):
                fabrications_caught += 1
            else:
                missed_fabrications.append({"case_id": case["id"], "variable": var})
    for pv in per_var.values():
        pv["accuracy"] = round(pv["correct"] / pv["instances"], 4) if pv["instances"] else 1.0
    return {
        "per_variable": per_var,
        "variables_checked": sum(p["instances"] for p in per_var.values()),
        "variables_correct": sum(p["correct"] for p in per_var.values()),
        "fabricated_fills": sum(p["fabricated_fills"] for p in per_var.values()),
        "groundedness": round(grounded_ok / grounded_total, 4) if grounded_total else 1.0,
        "grounded_checks": f"{grounded_ok}/{grounded_total}",
        "disagreements_logged": disagreements_logged,
        "missed_disagreements": missed_disagreements,
        "fabrications_expected": sum(len(c["expected"].get("fabricated_rejected", [])) for c in cases),
        "fabrications_caught": fabrications_caught,
        "missed_fabrications": missed_fabrications,
    }
