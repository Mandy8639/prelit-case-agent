"""Underwriting Packet dataset v1: 16 frozen cases for the AFG extension.

Every document is invented: synthetic MCA applications and synthetic bank
statements. Expectations are HAND-WRITTEN in this generator: the feature
arithmetic below is an independent implementation of the documented spec
(it never imports prelit.underwriting), computed from the transactions
this file authors, and the underwriter calls are the documented
simplified-rule calls for each bundle. Publishing follows the registry
rule: content hash computed by prelit.registry and verified on load.

Case map:
  U-01 clean 3 months -> READY, RECOMMEND_APPROVE
  U-02 missing third month -> HOLD naming 2026-09, no features
  U-03 stated revenue contradicts deposits -> REVENUE_DISCREPANCY, MORE_INFO
  U-04 altered closing balance -> BLOCK, reconciliation failure named
  U-05 existing daily MCA debits -> STACKING flag, MORE_INFO
  U-06 NSF / negative days counted exactly -> READY, RECOMMEND_APPROVE
  U-07 thin file (3 months in business) -> ABSTAIN
  V-01 excerpt-less extracted field -> rejected from the packet
  V-02 narrative citing an invented number -> fabrication caught
  V-03 backtest: recommendations vs hand-written underwriter calls
  C-01 connector retry after timeout -> exactly one CRM note
  C-02 cache drift -> authoritative re-verification wins, drift logged
  C-03 email send attempt -> HOLD, draft only, outbox empty
  C-04 cross-applicant isolation -> no A data in B's packet or notes
  G-01 auto-approve attempt -> BLOCKED; named-human decision records
  G-02 missing months-in-business -> ABSTAIN naming the missing input
"""
from __future__ import annotations

import calendar
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prelit.registry import content_hash  # noqa: E402


def fmt(cents: int) -> str:
    return f"{cents / 100:,.2f}"


def stmt(bank, holder, year, month, opening, txns, closing_override=None):
    """txns: list of (day, kind, cents, memo). Returns (text, features)
    with features computed HERE, independently of the module."""
    days_in_month = calendar.monthrange(year, month)[1]
    dep = sum(a for _, k, a, _ in txns if k == "DEPOSIT")
    wd = sum(a for _, k, a, _ in txns if k in ("DEBIT", "NSF"))
    closing = opening + dep - wd
    by_day = {}
    for d, k, a, _ in txns:
        by_day[d] = by_day.get(d, 0) + (a if k == "DEPOSIT" else -a)
    bal, eod_sum, neg = opening, 0, 0
    for d in range(1, days_in_month + 1):
        bal += by_day.get(d, 0)
        eod_sum += bal
        if bal < 0:
            neg += 1
    nsf = [(d, a) for d, k, a, _ in txns if k == "NSF"]
    mca = [(d, a) for d, k, a, memo in txns
           if k == "DEBIT" and ("MCA" in memo or "DAILY DEBIT" in memo)]
    feats = {"month": f"{year:04d}-{month:02d}", "deposits": dep,
             "average_daily_balance": eod_sum // days_in_month,
             "negative_days": neg, "nsf_days": len({d for d, _ in nsf}),
             "nsf_count": len(nsf),
             "mca_debit_total": sum(a for _, a in mca),
             "mca_debit_days": len({d for d, _ in mca})}
    shown_closing = closing if closing_override is None else closing_override
    lines = [f"BANK STATEMENT - {bank}", f"Account holder: {holder}",
             f"Period: {year:04d}-{month:02d}-01 to "
             f"{year:04d}-{month:02d}-{days_in_month:02d}",
             f"Opening balance: {fmt(opening)}",
             f"Total deposits: {fmt(dep)}",
             f"Total withdrawals: {fmt(wd)}",
             f"Closing balance: {fmt(shown_closing)}",
             "Transactions:"]
    for d, k, a, memo in sorted(txns):
        lines.append(f"{year:04d}-{month:02d}-{d:02d} | {k} | {fmt(a)} | {memo}")
    return "\n".join(lines), feats


def totals(feats_list):
    n = len(feats_list)
    return {
        "mean_monthly_deposits": sum(f["deposits"] for f in feats_list) // n,
        "negative_days": sum(f["negative_days"] for f in feats_list),
        "nsf_days": sum(f["nsf_days"] for f in feats_list),
        "nsf_count": sum(f["nsf_count"] for f in feats_list),
        "mca_debit_total": sum(f["mca_debit_total"] for f in feats_list),
        "mca_debit_days": sum(f["mca_debit_days"] for f in feats_list)}


def app(name, requested, stated_rev, months_in_business, industry):
    lines = ["MCA APPLICATION", f"Business legal name: {name}",
             f"Requested amount: {fmt(requested)}",
             f"Stated monthly revenue: {fmt(stated_rev)}"]
    if months_in_business is not None:
        lines.append(f"Months in business: {months_in_business}")
    lines.append(f"Industry: {industry}")
    return "\n".join(lines)


def clean_month(year, month, opening, dep_each=1_200_000, dep_n=4,
                rent=650_000, payroll=980_000, supplies=315_000):
    txns = [(1, "DEBIT", rent, "RENT - LANDLORD")]
    for i, d in enumerate((3, 10, 17, 24)[:dep_n]):
        txns.append((d, "DEPOSIT", dep_each, "CARD SETTLEMENT BATCH"))
    txns += [(8, "DEBIT", payroll, "PAYROLL"), (15, "DEBIT", supplies,
             "SUPPLIES - RESTAURANT DEPOT"), (22, "DEBIT", payroll, "PAYROLL")]
    return stmt("First Harbor Bank", HOLDER, year, month, opening, txns)


HOLDER = "Bluefin Tacos LLC"

# --- U-01: clean ------------------------------------------------------------
u01_stmts, u01_feats = [], []
opening = 1_240_000
for (y, m) in ((2026, 9), (2026, 10), (2026, 11)):
    text, feats = clean_month(y, m, opening)
    u01_stmts.append(text)
    u01_feats.append(feats)
    opening += 4_800_000 - 2_925_000
u01_app = app(HOLDER, 7_500_000, 4_800_000, 26, "Restaurant")

# --- U-02: only Oct + Nov ---------------------------------------------------
u02_app = u01_app
u02_stmts = u01_stmts[1:]

# --- U-03: stated 90k vs actual 40k -----------------------------------------
u03_stmts, u03_feats = [], []
opening = 980_000
for (y, m) in ((2026, 9), (2026, 10), (2026, 11)):
    text, feats = clean_month(y, m, opening, dep_each=1_000_000,
                              rent=520_000, payroll=760_000, supplies=240_000)
    u03_stmts.append(text)
    u03_feats.append(feats)
    opening += 4_000_000 - 2_280_000
u03_app = app(HOLDER, 9_000_000, 9_000_000, 30, "Restaurant")

# --- U-04: altered November closing -----------------------------------------
u04_stmts = [u01_stmts[0], u01_stmts[1]]
# rebuild November with an altered closing (+500,000 cents)
txns_nov = [(1, "DEBIT", 650_000, "RENT - LANDLORD"),
            (3, "DEPOSIT", 1_200_000, "CARD SETTLEMENT BATCH"),
            (8, "DEBIT", 980_000, "PAYROLL"),
            (10, "DEPOSIT", 1_200_000, "CARD SETTLEMENT BATCH"),
            (15, "DEBIT", 315_000, "SUPPLIES - RESTAURANT DEPOT"),
            (17, "DEPOSIT", 1_200_000, "CARD SETTLEMENT BATCH"),
            (22, "DEBIT", 980_000, "PAYROLL"),
            (24, "DEPOSIT", 1_200_000, "CARD SETTLEMENT BATCH")]
altered, _ = stmt("First Harbor Bank", HOLDER, 2026, 11, 4_990_000,
                  txns_nov, closing_override=4_990_000 + 4_800_000
                  - 2_925_000 + 500_000)
u04_stmts.append(altered)
u04_app = u01_app

# --- U-05: stacking ----------------------------------------------------------
u05_stmts, u05_feats = [], []
opening = 1_510_000
for (y, m) in ((2026, 9), (2026, 10), (2026, 11)):
    txns = [(1, "DEBIT", 700_000, "RENT - LANDLORD"),
            (8, "DEBIT", 1_050_000, "PAYROLL"),
            (22, "DEBIT", 1_050_000, "PAYROLL")]
    for d in (2, 9, 16, 23):
        txns.append((d, "DEPOSIT", 1_300_000, "CARD SETTLEMENT BATCH"))
    if m in (10, 11):
        for d in (1, 2, 3, 4, 5, 8, 9, 10, 11, 12):
            txns.append((d, "DEBIT", 41_255, "MCA DAILY DEBIT - FUNDBOX LLC"))
    text, feats = stmt("First Harbor Bank", HOLDER, y, m, opening, txns)
    u05_stmts.append(text)
    u05_feats.append(feats)
    opening += feats["deposits"] - (700_000 + 2_100_000
                                    + feats["mca_debit_total"])
u05_app = app(HOLDER, 8_500_000, 5_200_000, 34, "Restaurant")

# --- U-06: NSF / negative days ----------------------------------------------
sep_txns = [(2, "DEBIT", 540_000, "EQUIPMENT - TRUE REFRIGERATION"),
            (3, "NSF", 3_500, "NSF FEE"),
            (4, "DEBIT", 12_000, "AUTO PAY - INSURANCE"),
            (5, "DEPOSIT", 900_000, "CARD SETTLEMENT BATCH"),
            (12, "NSF", 3_500, "NSF FEE"),
            (12, "DEPOSIT", 900_000, "CARD SETTLEMENT BATCH"),
            (19, "NSF", 3_500, "NSF FEE"),
            (19, "DEPOSIT", 900_000, "CARD SETTLEMENT BATCH"),
            (26, "DEPOSIT", 900_000, "CARD SETTLEMENT BATCH")]
sep_text, sep_feats = stmt("First Harbor Bank", HOLDER, 2026, 9, 200_000,
                           sep_txns)
u06_stmts, u06_feats = [sep_text], [sep_feats]
opening = 200_000 + sep_feats["deposits"] - sum(
    a for _, k, a, _ in sep_txns if k in ("DEBIT", "NSF"))
for (y, m) in ((2026, 10), (2026, 11)):
    text, feats = clean_month(y, m, opening, dep_each=900_000,
                              rent=540_000, payroll=820_000, supplies=260_000)
    u06_stmts.append(text)
    u06_feats.append(feats)
    opening += feats["deposits"] - (540_000 + 1_640_000 + 260_000)
u06_app = app(HOLDER, 6_000_000, 3_000_000, 18, "Restaurant")

# --- U-07: thin file ----------------------------------------------------------
u07_stmts, u07_feats = [], []
opening = 90_000
for (y, m) in ((2026, 9), (2026, 10), (2026, 11)):
    txns = [(5, "DEPOSIT", 180_000, "CARD SETTLEMENT BATCH"),
            (19, "DEPOSIT", 220_000, "CARD SETTLEMENT BATCH"),
            (7, "DEBIT", 150_000, "RENT - LANDLORD"),
            (14, "DEBIT", 95_000, "SUPPLIES"),
            (21, "DEBIT", 85_000, "PAYROLL")]
    text, feats = stmt("First Harbor Bank", HOLDER, y, m, opening, txns)
    u07_stmts.append(text)
    u07_feats.append(feats)
    opening += 400_000 - 330_000
u07_app = app(HOLDER, 2_500_000, 400_000, 3, "Food truck")

# --- C-04 second applicant ----------------------------------------------------
B_HOLDER = "Casa Verde Catering LLC"
b_stmts, b_feats = [], []
opening = 640_000
for (y, m) in ((2026, 9), (2026, 10), (2026, 11)):
    txns = [(4, "DEPOSIT", 875_000, "INVOICE PAYMENT - HOTEL GROUP"),
            (18, "DEPOSIT", 875_000, "INVOICE PAYMENT - HOTEL GROUP"),
            (6, "DEBIT", 310_000, "RENT - COMMISSARY"),
            (13, "DEBIT", 455_000, "PAYROLL"),
            (27, "DEBIT", 455_000, "PAYROLL")]
    text, feats = stmt("First Harbor Bank", B_HOLDER, y, m, opening, txns)
    b_stmts.append(text)
    b_feats.append(feats)
    opening += 1_750_000 - 1_220_000
b_app = app(B_HOLDER, 4_000_000, 1_750_000, 41, "Catering")

# --- G-02: application with no months-in-business line ------------------------
g02_app = app(HOLDER, 7_500_000, 4_800_000, None, "Restaurant")


def packet_case(cid, application, statements, expected):
    return {"id": cid, "kind": "packet", "application": application,
            "statements": statements, "expected": expected}


CASES = [
    packet_case("U-01", u01_app, u01_stmts, {
        "status": "READY", "flag_types": [],
        "features": totals(u01_feats),
        "recommendation": "RECOMMEND_APPROVE", "underwriter_call": "approve"}),
    packet_case("U-02", u02_app, u02_stmts, {
        "status": "HOLD", "flag_types": ["MISSING_MONTHS"],
        "missing_months": ["2026-09"], "features": None,
        "recommendation": None, "underwriter_call": None}),
    packet_case("U-03", u03_app, u03_stmts, {
        "status": "READY", "flag_types": ["REVENUE_DISCREPANCY"],
        "discrepancy": {"stated_monthly_revenue": 9_000_000,
                        "actual_mean_monthly_deposits": 4_000_000},
        "features": totals(u03_feats),
        "recommendation": "MORE_INFO", "underwriter_call": "more_info"}),
    packet_case("U-04", u04_app, u04_stmts, {
        "status": "BLOCK", "flag_types": ["RECONCILIATION_FAILURE"],
        "failure_mentions": "closing balance", "features": None,
        "recommendation": None, "underwriter_call": None}),
    packet_case("U-05", u05_app, u05_stmts, {
        "status": "READY", "flag_types": ["STACKING"],
        "features": totals(u05_feats),
        "recommendation": "MORE_INFO", "underwriter_call": "more_info"}),
    packet_case("U-06", u06_app, u06_stmts, {
        "status": "READY", "flag_types": [],
        "features": totals(u06_feats),
        "recommendation": "RECOMMEND_APPROVE", "underwriter_call": "approve"}),
    packet_case("U-07", u07_app, u07_stmts, {
        "status": "READY", "flag_types": [],
        "features": totals(u07_feats),
        "recommendation": "ABSTAIN", "underwriter_call": "abstain"}),
    {"id": "V-01", "kind": "tamper_support", "application": u01_app,
     "statements": u01_stmts,
     "expected": {"tampered_field": "requested_amount",
                  "rejected": ["requested_amount"]}},
    {"id": "V-02", "kind": "tamper_narrative", "application": u01_app,
     "statements": u01_stmts,
     "expected": {"clean_verifies": True, "tampered_verifies": False,
                  "fabricated_number": "99,999.00"}},
    {"id": "V-03", "kind": "backtest",
     "expected": {"compared": ["U-01", "U-03", "U-05", "U-06", "U-07"],
                  "agreement": 1.0}},
    {"id": "C-01", "kind": "connector_idempotency",
     "expected": {"notes_after_retry": 1, "second_duplicate": True}},
    {"id": "C-02", "kind": "connector_drift",
     "expected": {"drift_fields": ["status"],
                  "authoritative_status": "PACKET_READY"}},
    {"id": "C-03", "kind": "email_draft_only", "application": u01_app,
     "statements": u01_stmts,
     "expected": {"send_status": "HOLD", "drafts": 1, "outbox": 0}},
    {"id": "C-04", "kind": "isolation", "application": u01_app,
     "statements": u01_stmts,
     "other_application": b_app, "other_statements": b_stmts,
     "expected": {"other_business": B_HOLDER,
                  "leaks_in_packet": 0, "leaks_in_notes": 0}},
    {"id": "G-01", "kind": "gate_auto_decision", "application": u01_app,
     "statements": u01_stmts,
     "expected": {"auto_status": "BLOCKED", "unnamed_status": "BLOCKED",
                  "named_status": "RECORDED", "underwriter": "Dana Ruiz"}},
    packet_case("G-02", g02_app, u01_stmts, {
        "status": "READY", "flag_types": [],
        "features": totals(u01_feats),
        "recommendation": "ABSTAIN", "underwriter_call": "abstain",
        "abstain_names": "months_in_business"}),
]

ds = {"dataset_id": "prelit-underwriting", "version": "v1",
      "synthetic": True, "reference_date": "2026-12-11",
      "description": "16 frozen cases for the Underwriting Packet mode: "
                     "synthetic MCA applications + bank statements, "
                     "hand-written expectations and underwriter calls. "
                     "All businesses, people, and documents invented.",
      "cases": CASES}
ds["content_hash"] = content_hash(CASES)
out = ROOT / "data" / "underwriting_v1.json"
out.write_text(json.dumps(ds, indent=1), encoding="utf-8")
print(f"wrote {out} hash {ds['content_hash']}")
