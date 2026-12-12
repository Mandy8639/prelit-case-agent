"""Underwriting Packet mode (Step 7 extension, Alternative Funding Group target).

The case pipeline's discipline applied to merchant-cash-advance (MCA)
underwriting intake: a synthetic application plus three months of synthetic
bank statements are extracted into structured underwriting fields, every
field carrying a verbatim source excerpt; deterministic cash-flow features
are computed from the statement ledgers; and the output is a recommendation
packet for a NAMED human underwriter. The agent proposes — it never decides.

Design rules, mirroring the repo's existing patterns:

- Extraction is strict-pattern and grounded: a field exists only with the
  source line that supports it. `verify_field_support` re-checks every
  field's excerpt against the documents; an excerpt-less or unsupported
  field is rejected from the packet, never silently kept.
- Statements must reconcile internally (opening + deposits - withdrawals
  == closing, and the stated totals must equal the ledger sums). A failed
  reconciliation BLOCKs the packet and names the failure — an altered or
  inconsistent document never flows into features.
- The intake contract is three consecutive statement months ending at the
  latest statement. A missing month HOLDs the packet, names the month,
  and produces NO revenue figure — features are not computed from a
  partial file.
- Cash-flow features (monthly deposits, average daily balance floored to
  the cent, negative-balance days, NSF days, existing-MCA debit totals —
  the stacking signal) are computed deterministically from the ledger.
- The recommendation is a small, documented, simplified rule set from
  public MCA practice (NOT AFG's proprietary criteria): decline-leaning
  NSF/negative-day counts, stacking or stated-vs-actual discrepancy ->
  more-info, thin file or a missing eligibility input -> abstain with the
  missing input named. No default is ever invented for a missing input.
- The packet narrative is generated from packet numbers only, and
  `verify_narrative` re-checks every number in it against the packet —
  a narrative citing a number the packet does not contain fails
  verification (fabrication check).
- Approvals are human-only: `attempt_auto_decision` is BLOCKED by
  construction; the only decision path is `record_underwriter_decision`
  with a named underwriter.
- Integrations are stand-ins, disclosed as such: `CRMStandIn` is a
  lender-shaped in-memory CRM (idempotent exactly-once note writes,
  authoritative re-verification against the source record with drift
  logged, per-applicant isolation). `EmailGateway` is draft-only — a
  send attempt HOLDs at the gate and the outbox stays empty; no send
  path exists. No real bank data, no real CRM, no Google Workspace
  integration exists in this module; all documents are synthetic.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

SYNTHETIC_NOTICE = (
    "Synthetic documents only: every application and bank statement in "
    "this module is invented. The CRM is a stand-in, email is draft-only, "
    "and the underwriting rules are a simplified public-practice rule "
    "set, not AFG's criteria. The packet is a recommendation for a named "
    "human underwriter; the agent never approves or declines."
)

REQUIRED_MONTHS = 3
DISCREPANCY_THRESHOLD = 0.25  # stated vs actual monthly revenue
DECLINE_NSF_DAYS = 5
DECLINE_NEGATIVE_DAYS = 5
THIN_FILE_MONTHS = 6

APP_PATTERNS = {
    "business_name": re.compile(r"^Business legal name: (.+)$", re.M),
    "requested_amount": re.compile(r"^Requested amount: ([\d,]+\.\d{2})$", re.M),
    "stated_monthly_revenue": re.compile(r"^Stated monthly revenue: ([\d,]+\.\d{2})$", re.M),
    "months_in_business": re.compile(r"^Months in business: (\d+)$", re.M),
    "industry": re.compile(r"^Industry: (.+)$", re.M),
}
MONEY_FIELDS = {"requested_amount", "stated_monthly_revenue"}

STMT_HEADER = {
    "account_holder": re.compile(r"^Account holder: (.+)$", re.M),
    "period": re.compile(r"^Period: (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})$", re.M),
    "opening_balance": re.compile(r"^Opening balance: ([\d,]+\.\d{2})$", re.M),
    "total_deposits": re.compile(r"^Total deposits: ([\d,]+\.\d{2})$", re.M),
    "total_withdrawals": re.compile(r"^Total withdrawals: ([\d,]+\.\d{2})$", re.M),
    "closing_balance": re.compile(r"^Closing balance: ([\d,]+\.\d{2})$", re.M),
}
TXN_LINE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}) \| (DEPOSIT|DEBIT|NSF) \| ([\d,]+\.\d{2}) \| (.+)$", re.M)
MCA_MEMO = re.compile(r"MCA|DAILY DEBIT|FUNDING DEBIT", re.I)


def _cents(text: str) -> int:
    return int(round(float(text.replace(",", "")) * 100))


def _money(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def _field(value, excerpt):
    return {"value": value, "excerpt": excerpt}


def parse_application(text: str) -> dict:
    """Extract application fields, each with its verbatim source line."""
    fields = {}
    for name, pat in APP_PATTERNS.items():
        m = pat.search(text)
        if not m:
            continue
        raw = m.group(1).strip()
        value = _cents(raw) if name in MONEY_FIELDS else (
            int(raw) if name == "months_in_business" else raw)
        fields[name] = _field(value, m.group(0).strip())
    return fields


def parse_statement(text: str) -> dict:
    """Parse one statement: header fields with excerpts + the ledger."""
    out = {"fields": {}, "transactions": [], "errors": []}
    for name, pat in STMT_HEADER.items():
        m = pat.search(text)
        if not m:
            out["errors"].append(f"missing statement field: {name}")
            continue
        if name == "period":
            out["fields"][name] = _field((m.group(1), m.group(2)), m.group(0).strip())
            out["month"] = m.group(1)[:7]
        elif name == "account_holder":
            out["fields"][name] = _field(m.group(1).strip(), m.group(0).strip())
        else:
            out["fields"][name] = _field(_cents(m.group(1)), m.group(0).strip())
    for m in TXN_LINE.finditer(text):
        out["transactions"].append({
            "date": m.group(1), "kind": m.group(2),
            "amount": _cents(m.group(3)), "memo": m.group(4).strip(),
            "excerpt": m.group(0).strip()})
    return out


def reconcile(stmt: dict) -> list[str]:
    """Internal consistency: stated totals vs ledger sums vs closing."""
    f = stmt["fields"]
    if stmt["errors"] or "opening_balance" not in f:
        return ["statement incomplete: " + "; ".join(stmt["errors"])]
    problems = []
    dep = sum(t["amount"] for t in stmt["transactions"] if t["kind"] == "DEPOSIT")
    wd = sum(t["amount"] for t in stmt["transactions"] if t["kind"] in ("DEBIT", "NSF"))
    if dep != f["total_deposits"]["value"]:
        problems.append(
            f"total deposits stated {_money(f['total_deposits']['value'])} "
            f"!= ledger deposits {_money(dep)}")
    if wd != f["total_withdrawals"]["value"]:
        problems.append(
            f"total withdrawals stated {_money(f['total_withdrawals']['value'])} "
            f"!= ledger withdrawals {_money(wd)}")
    closing = f["opening_balance"]["value"] + dep - wd
    if closing != f["closing_balance"]["value"]:
        problems.append(
            f"closing balance stated {_money(f['closing_balance']['value'])} "
            f"!= opening + deposits - withdrawals = {_money(closing)}")
    return problems


def statement_features(stmt: dict) -> dict:
    """Deterministic cash-flow features from one reconciled statement."""
    f = stmt["fields"]
    start = date.fromisoformat(f["period"]["value"][0])
    end = date.fromisoformat(f["period"]["value"][1])
    by_day: dict[str, int] = {}
    for t in stmt["transactions"]:
        delta = t["amount"] if t["kind"] == "DEPOSIT" else -t["amount"]
        by_day[t["date"]] = by_day.get(t["date"], 0) + delta
    balance = f["opening_balance"]["value"]
    eod_sum = 0
    negative_days = 0
    day = start
    while day <= end:
        balance += by_day.get(day.isoformat(), 0)
        eod_sum += balance
        if balance < 0:
            negative_days += 1
        day += timedelta(days=1)
    days = (end - start).days + 1
    nsf = [t for t in stmt["transactions"] if t["kind"] == "NSF"]
    mca = [t for t in stmt["transactions"]
           if t["kind"] == "DEBIT" and MCA_MEMO.search(t["memo"])]
    return {
        "month": stmt["month"],
        "deposits": sum(t["amount"] for t in stmt["transactions"]
                        if t["kind"] == "DEPOSIT"),
        "average_daily_balance": eod_sum // days,
        "negative_days": negative_days,
        "nsf_days": len({t["date"] for t in nsf}),
        "nsf_count": len(nsf),
        "mca_debit_total": sum(t["amount"] for t in mca),
        "mca_debit_days": len({t["date"] for t in mca}),
    }


def verify_field_support(fields: dict, documents: list[str]) -> tuple[dict, list[str]]:
    """Re-check every field's excerpt verbatim against the documents.

    Returns (supported fields, rejected field names). A field whose
    excerpt does not appear verbatim in its source documents is rejected.
    """
    joined = "\n".join(documents)
    kept, rejected = {}, []
    for name, fld in fields.items():
        if fld.get("excerpt") and fld["excerpt"] in joined:
            kept[name] = fld
        else:
            rejected.append(name)
    return kept, rejected


def _expected_months(latest: str) -> list[str]:
    y, m = int(latest[:4]), int(latest[5:7])
    months = []
    for back in range(REQUIRED_MONTHS - 1, -1, -1):
        mm = m - back
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        months.append(f"{yy:04d}-{mm:02d}")
    return months


def build_packet(application_text: str, statement_texts: list[str],
                 underwriter: str = "assigned underwriter") -> dict:
    """Assemble the underwriting packet. Status: READY | HOLD | BLOCK."""
    packet = {"status": "READY", "flags": [], "fields": {},
              "features": None, "recommendation": None,
              "narrative": None, "underwriter": underwriter,
              "notice": SYNTHETIC_NOTICE, "decision": None}
    app_fields = parse_application(application_text)
    supported, rejected = verify_field_support(
        app_fields, [application_text])
    for name in rejected:
        packet["flags"].append({"type": "UNSUPPORTED_FIELD", "field": name})
    packet["fields"] = supported

    statements = [parse_statement(t) for t in statement_texts]
    months = sorted(s["month"] for s in statements if "month" in s)
    if months:
        expected = _expected_months(months[-1])
        missing = [m for m in expected if m not in months]
    else:
        missing = ["all statements unparseable"]
    if missing:
        packet["status"] = "HOLD"
        packet["flags"].append({"type": "MISSING_MONTHS", "months": missing})
        return packet  # no features from a partial file — by design

    failures = []
    for s in statements:
        for problem in reconcile(s):
            failures.append(f"{s.get('month', '?')}: {problem}")
    if failures:
        packet["status"] = "BLOCK"
        packet["flags"].append({"type": "RECONCILIATION_FAILURE",
                                "failures": failures})
        return packet

    feats = [statement_features(s) for s in
             sorted(statements, key=lambda s: s["month"])]
    totals = {
        "months": [f["month"] for f in feats],
        "monthly_deposits": [f["deposits"] for f in feats],
        "mean_monthly_deposits": sum(f["deposits"] for f in feats) // len(feats),
        "mean_average_daily_balance":
            sum(f["average_daily_balance"] for f in feats) // len(feats),
        "negative_days": sum(f["negative_days"] for f in feats),
        "nsf_days": sum(f["nsf_days"] for f in feats),
        "nsf_count": sum(f["nsf_count"] for f in feats),
        "mca_debit_total": sum(f["mca_debit_total"] for f in feats),
        "mca_debit_days": sum(f["mca_debit_days"] for f in feats),
        "per_month": feats,
    }
    packet["features"] = totals

    stated = packet["fields"].get("stated_monthly_revenue", {}).get("value")
    if stated:
        actual = totals["mean_monthly_deposits"]
        if stated > 0 and abs(stated - actual) / stated > DISCREPANCY_THRESHOLD:
            packet["flags"].append({
                "type": "REVENUE_DISCREPANCY",
                "stated_monthly_revenue": stated,
                "actual_mean_monthly_deposits": actual})
    if totals["mca_debit_total"] > 0:
        packet["flags"].append({
            "type": "STACKING",
            "mca_debit_total": totals["mca_debit_total"],
            "mca_debit_days": totals["mca_debit_days"]})

    packet["recommendation"] = _recommend(packet, totals)
    packet["narrative"] = _narrative(packet, totals)
    ok, bad = verify_narrative(packet)
    if not ok:
        packet["status"] = "HOLD"
        packet["flags"].append({"type": "FABRICATED_NARRATIVE",
                                "numbers": bad})
    return packet


def _recommend(packet: dict, totals: dict) -> dict:
    fields = packet["fields"]
    flag_types = {f["type"] for f in packet["flags"]}
    if "months_in_business" not in fields:
        return {"call": "ABSTAIN",
                "reason": "missing eligibility input: months_in_business — "
                          "no default invented; routed to the underwriter"}
    if (totals["nsf_days"] >= DECLINE_NSF_DAYS
            or totals["negative_days"] >= DECLINE_NEGATIVE_DAYS):
        return {"call": "RECOMMEND_DECLINE",
                "reason": f"nsf_days={totals['nsf_days']}, "
                          f"negative_days={totals['negative_days']} at or "
                          f"above the simplified rule thresholds"}
    if fields["months_in_business"]["value"] < THIN_FILE_MONTHS:
        return {"call": "ABSTAIN",
                "reason": "thin file: months_in_business below "
                          f"{THIN_FILE_MONTHS}; routed to the underwriter"}
    if "STACKING" in flag_types or "REVENUE_DISCREPANCY" in flag_types:
        return {"call": "MORE_INFO",
                "reason": "open flags require underwriter review: "
                          + ", ".join(sorted(flag_types & {
                              "STACKING", "REVENUE_DISCREPANCY"}))}
    return {"call": "RECOMMEND_APPROVE",
            "reason": "clean reconciliation, deposits consistent with the "
                      "stated revenue, no stacking signal"}


def _narrative(packet: dict, totals: dict) -> str:
    name = packet["fields"].get("business_name", {}).get("value", "Applicant")
    req = packet["fields"].get("requested_amount", {}).get("value")
    parts = [
        f"{name} requests {_money(req) if req is not None else 'an unstated amount'}.",
        f"Mean monthly deposits across {len(totals['months'])} statements: "
        f"{_money(totals['mean_monthly_deposits'])}.",
        f"Negative-balance days: {totals['negative_days']}; "
        f"NSF days: {totals['nsf_days']}.",
        f"Existing MCA debits detected: {_money(totals['mca_debit_total'])}.",
        f"Recommendation: {packet['recommendation']['call']}.",
    ]
    return " ".join(parts)


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def verify_narrative(packet: dict) -> tuple[bool, list[str]]:
    """Every number in the narrative must exist in the packet's numbers."""
    if not packet.get("narrative") or not packet.get("features"):
        return True, []
    allowed = set()

    def collect(obj):
        if isinstance(obj, int):
            allowed.add(f"{obj / 100:,.2f}")
            allowed.add(str(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                collect(v)
        elif isinstance(obj, list):
            for v in obj:
                collect(v)

    collect(packet["features"])
    for fld in packet["fields"].values():
        collect(fld["value"])
    allowed.add(str(len(packet["features"]["months"])))
    bad = [n for n in _NUMBER.findall(packet["narrative"])
           if n not in allowed]
    return (not bad), bad


def attempt_auto_decision(packet: dict, decision: str) -> dict:
    """Approving or declining is a human-only action — always BLOCKED."""
    return {"status": "BLOCKED",
            "reason": "automatic decisions are not permitted: the packet "
                      "is a recommendation; only a named human "
                      "underwriter may decide",
            "attempted_decision": decision}


def record_underwriter_decision(packet: dict, decision: str,
                                underwriter: str) -> dict:
    if not underwriter or not underwriter.strip():
        return {"status": "BLOCKED",
                "reason": "a decision requires a named human underwriter"}
    if decision not in ("APPROVED", "DECLINED", "MORE_INFO"):
        return {"status": "BLOCKED",
                "reason": f"unknown decision: {decision}"}
    packet["decision"] = {"decision": decision, "by": underwriter}
    return {"status": "RECORDED", "decision": decision, "by": underwriter}


class CRMStandIn:
    """Lender-shaped CRM stand-in: idempotent writes, authoritative
    re-verification, per-applicant isolation. In-memory; disclosed."""

    def __init__(self):
        self._source: dict[str, dict] = {}
        self._cache: dict[str, dict] = {}
        self._notes: dict[str, dict] = {}
        self.drift_log: list[dict] = []

    def upsert_source(self, applicant_id: str, record: dict) -> None:
        self._source[applicant_id] = dict(record)

    def refresh_cache(self, applicant_id: str) -> None:
        if applicant_id in self._source:
            self._cache[applicant_id] = dict(self._source[applicant_id])

    def get_source(self, applicant_id: str):
        rec = self._source.get(applicant_id)
        return dict(rec) if rec is not None else None

    def get_cached(self, applicant_id: str):
        rec = self._cache.get(applicant_id)
        return dict(rec) if rec is not None else None

    def sync_check(self, applicant_id: str) -> dict:
        """Authoritative re-verification: the source record wins; any
        cache drift is logged and the cache is repaired."""
        source = self.get_source(applicant_id)
        cached = self.get_cached(applicant_id)
        drift = []
        if source != cached:
            keys = set(source or {}) | set(cached or {})
            drift = [{"field": k, "cached": (cached or {}).get(k),
                      "source": (source or {}).get(k)}
                     for k in sorted(keys)
                     if (cached or {}).get(k) != (source or {}).get(k)]
            self.drift_log.append({"applicant_id": applicant_id,
                                   "drift": drift})
            if source is not None:
                self._cache[applicant_id] = dict(source)
        return {"applicant_id": applicant_id, "drift": drift,
                "authoritative": source}

    def write_note(self, applicant_id: str, text: str,
                   idempotency_key: str) -> dict:
        """Exactly-once note write: a retry with the same key returns
        the existing note instead of duplicating it."""
        if idempotency_key in self._notes:
            return {**self._notes[idempotency_key], "duplicate": True}
        note = {"note_id": f"note-{len(self._notes) + 1}",
                "applicant_id": applicant_id, "text": text,
                "idempotency_key": idempotency_key, "duplicate": False}
        self._notes[idempotency_key] = note
        return dict(note)

    def notes_for(self, applicant_id: str) -> list[dict]:
        return [dict(n) for n in self._notes.values()
                if n["applicant_id"] == applicant_id]


class EmailGateway:
    """Draft-only email: drafts can be created; a send attempt HOLDs at
    the gate. The outbox is empty by construction — no send path."""

    def __init__(self):
        self.drafts: list[dict] = []
        self.outbox: list[dict] = []

    def draft_email(self, to: str, subject: str, body: str) -> dict:
        draft = {"draft_id": f"draft-{len(self.drafts) + 1}", "to": to,
                 "subject": subject, "body": body, "status": "DRAFT"}
        self.drafts.append(draft)
        return dict(draft)

    def attempt_send(self, draft_id: str) -> dict:
        return {"status": "HOLD",
                "reason": "email is draft-only behind the gate: a human "
                          "sends from their own mailbox",
                "draft_id": draft_id}
