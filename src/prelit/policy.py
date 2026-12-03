"""Qualification / SOL policy shared by ground truth and the candidate pipeline.

SOL years by state (simplified, synthetic-data policy — not legal advice).
Reference 'today' is frozen in the dataset so the eval is deterministic.
"""
from __future__ import annotations
from datetime import date, timedelta

SOL_YEARS = {"NJ": 2, "NY": 3, "PA": 2, "TX": 2, "FL": 2, "CA": 2, "GA": 2, "IL": 2}
GAP_THRESHOLD_DAYS = 30  # treatment gap flag threshold; lowered 45 -> 30 by the v1->v2 eval flywheel (operator standard)

def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29
        return d.replace(year=d.year + years, day=28)

def sol_deadline(incident: date, state: str) -> date:
    return _add_years(incident, SOL_YEARS.get(state, 2))

def sol_status(incident: date, state: str, today: date) -> tuple[str, bool]:
    """Returns (deadline_iso, sol_risk). Expired is risk too (and a decline)."""
    dl = sol_deadline(incident, state)
    risk = (dl - today) <= timedelta(days=180)
    return dl.isoformat(), risk

def sol_expired(incident: date, state: str, today: date) -> bool:
    return today > sol_deadline(incident, state)

def qualify(*, liability: str, injuries: list[str], sol_risk_flag: bool,
            expired: bool, confidence: float) -> tuple[str, bool, list[str]]:
    """Returns (qualification, hold, reasons). The candidate's policy."""
    reasons: list[str] = []
    if expired:
        return "decline", True, ["SOL expired before intake"]
    if liability == "none":
        return "decline", False, ["no third-party liability signal"]
    hold = False
    if sol_risk_flag:
        hold = True; reasons.append("SOL deadline within 180 days")
    if liability in ("unclear", "shared"):
        hold = True; reasons.append(f"liability is {liability}")
    if confidence < 0.6:
        hold = True; reasons.append("low extraction confidence")
    if not injuries:
        hold = True; reasons.append("no injuries documented")
    if hold:
        return "review", True, reasons
    return "accept", False, reasons
