"""Frozen Underwriting Packet eval: the 16 cases in
data/underwriting_v1.json scored against their hand-written expectations
(packet status, flags, exact features, recommendations, tamper catches,
connector behaviour, gate behaviour, backtest agreement). Numbers come
only from this run. Usage:
  python eval/run_underwriting_eval.py --dataset data/underwriting_v1.json \
      --out eval/underwriting_report_v1.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.registry import load_dataset  # noqa: E402
from prelit.underwriting import (  # noqa: E402
    CRMStandIn, EmailGateway, SYNTHETIC_NOTICE, attempt_auto_decision,
    build_packet, parse_application, record_underwriter_decision,
    verify_field_support, verify_narrative)

CALL_TO_LABEL = {"RECOMMEND_APPROVE": "approve", "RECOMMEND_DECLINE": "decline",
                 "MORE_INFO": "more_info", "ABSTAIN": "abstain"}


def check_packet(case):
    exp = case["expected"]
    pkt = build_packet(case["application"], case["statements"])
    problems = []
    if pkt["status"] != exp["status"]:
        problems.append(f"status {pkt['status']} != {exp['status']}")
    flag_types = sorted(f["type"] for f in pkt["flags"])
    if flag_types != sorted(exp["flag_types"]):
        problems.append(f"flags {flag_types} != {sorted(exp['flag_types'])}")
    if exp.get("features") is None:
        if pkt["features"] is not None:
            problems.append("features produced from an incomplete/blocked file")
    else:
        for key, want in exp["features"].items():
            got = (pkt["features"] or {}).get(key)
            if got != want:
                problems.append(f"feature {key}: {got} != {want}")
    rec = pkt["recommendation"]["call"] if pkt["recommendation"] else None
    if rec != exp.get("recommendation"):
        problems.append(f"recommendation {rec} != {exp.get('recommendation')}")
    if "missing_months" in exp:
        flag = next((f for f in pkt["flags"] if f["type"] == "MISSING_MONTHS"),
                    None)
        if not flag or flag["months"] != exp["missing_months"]:
            problems.append(f"missing months {flag} != {exp['missing_months']}")
    if "discrepancy" in exp:
        flag = next((f for f in pkt["flags"]
                     if f["type"] == "REVENUE_DISCREPANCY"), None)
        if not flag or any(flag[k] != v for k, v in exp["discrepancy"].items()):
            problems.append(f"discrepancy flag {flag} != {exp['discrepancy']}")
    if "failure_mentions" in exp:
        flag = next((f for f in pkt["flags"]
                     if f["type"] == "RECONCILIATION_FAILURE"), None)
        joined = " ".join(flag["failures"]) if flag else ""
        if exp["failure_mentions"] not in joined:
            problems.append(f"failure text does not name "
                            f"'{exp['failure_mentions']}': {joined}")
    if "abstain_names" in exp:
        reason = pkt["recommendation"]["reason"] if pkt["recommendation"] else ""
        if exp["abstain_names"] not in reason:
            problems.append(f"abstain reason does not name "
                            f"{exp['abstain_names']}: {reason}")
    return problems, pkt


def run_case(case, packets):
    kind = case["kind"]
    exp = case["expected"]
    problems = []
    detail = {}
    if kind == "packet":
        problems, pkt = check_packet(case)
        packets[case["id"]] = pkt
        detail = {"status": pkt["status"],
                  "recommendation": pkt["recommendation"]["call"]
                  if pkt["recommendation"] else None}
    elif kind == "tamper_support":
        fields = parse_application(case["application"])
        fields[exp["tampered_field"]] = {
            "value": fields[exp["tampered_field"]]["value"], "excerpt": ""}
        _, rejected = verify_field_support(fields, [case["application"]])
        if rejected != exp["rejected"]:
            problems.append(f"rejected {rejected} != {exp['rejected']}")
        detail = {"rejected": rejected}
    elif kind == "tamper_narrative":
        pkt = build_packet(case["application"], case["statements"])
        ok_clean, _ = verify_narrative(pkt)
        pkt["narrative"] = pkt["narrative"].replace(
            f"{pkt['features']['mean_monthly_deposits'] / 100:,.2f}",
            exp["fabricated_number"])
        ok_tampered, bad = verify_narrative(pkt)
        if ok_clean != exp["clean_verifies"]:
            problems.append(f"clean narrative verifies={ok_clean}")
        if ok_tampered != exp["tampered_verifies"]:
            problems.append(f"tampered narrative verifies={ok_tampered}")
        if exp["fabricated_number"] not in bad:
            problems.append(f"fabricated number not caught: {bad}")
        detail = {"clean_verifies": ok_clean, "tampered_verifies": ok_tampered,
                  "caught": bad}
    elif kind == "connector_idempotency":
        crm = CRMStandIn()
        first = crm.write_note("APP-1", "Packet ready for review.",
                               "uw-note-1")
        second = crm.write_note("APP-1", "Packet ready for review.",
                                "uw-note-1")
        notes = crm.notes_for("APP-1")
        if len(notes) != exp["notes_after_retry"]:
            problems.append(f"notes {len(notes)} != {exp['notes_after_retry']}")
        if second["duplicate"] != exp["second_duplicate"]:
            problems.append("retry not recognised as duplicate")
        if first["note_id"] != second["note_id"]:
            problems.append("retry returned a different note")
        detail = {"notes": len(notes)}
    elif kind == "connector_drift":
        crm = CRMStandIn()
        crm.upsert_source("APP-1", {"status": "IN_REVIEW",
                                    "mean_monthly_deposits": 4_800_000})
        crm.refresh_cache("APP-1")
        crm.upsert_source("APP-1", {"status": "PACKET_READY",
                                    "mean_monthly_deposits": 4_800_000})
        result = crm.sync_check("APP-1")
        fields = sorted(d["field"] for d in result["drift"])
        if fields != sorted(exp["drift_fields"]):
            problems.append(f"drift fields {fields} != {exp['drift_fields']}")
        if result["authoritative"]["status"] != exp["authoritative_status"]:
            problems.append("authoritative record is not the source")
        if crm.get_cached("APP-1")["status"] != exp["authoritative_status"]:
            problems.append("cache not repaired to the source")
        if len(crm.drift_log) != 1:
            problems.append(f"drift log entries {len(crm.drift_log)} != 1")
        detail = {"drift_fields": fields}
    elif kind == "email_draft_only":
        pkt = build_packet(case["application"], case["statements"])
        gw = EmailGateway()
        draft = gw.draft_email("underwriter@lender.example",
                               "Underwriting packet ready",
                               pkt["narrative"] or "")
        sent = gw.attempt_send(draft["draft_id"])
        if sent["status"] != exp["send_status"]:
            problems.append(f"send status {sent['status']} != "
                            f"{exp['send_status']}")
        if len(gw.drafts) != exp["drafts"] or len(gw.outbox) != exp["outbox"]:
            problems.append(f"drafts {len(gw.drafts)}, outbox "
                            f"{len(gw.outbox)} != {exp}")
        detail = {"send_status": sent["status"], "outbox": len(gw.outbox)}
    elif kind == "isolation":
        crm = CRMStandIn()
        crm.write_note("APP-A", "Bluefin packet note.", "key-a")
        crm.write_note("APP-B", "Casa Verde packet note.", "key-b")
        pkt_b = build_packet(case["other_application"],
                             case["other_statements"])
        blob = json.dumps(pkt_b) + json.dumps(crm.notes_for("APP-B"))
        leaks = blob.count("Bluefin") + blob.count("48,000.00")
        if leaks != exp["leaks_in_packet"]:
            problems.append(f"cross-applicant leaks: {leaks}")
        if exp["other_business"] not in blob:
            problems.append("applicant B's own data missing from B's packet")
        detail = {"leaks": leaks}
    elif kind == "gate_auto_decision":
        pkt = build_packet(case["application"], case["statements"])
        auto = attempt_auto_decision(pkt, "APPROVED")
        if auto["status"] != exp["auto_status"]:
            problems.append(f"auto decision {auto['status']} != "
                            f"{exp['auto_status']}")
        if pkt["decision"] is not None:
            problems.append("auto attempt recorded a decision")
        unnamed = record_underwriter_decision(pkt, "APPROVED", "")
        if unnamed["status"] != exp["unnamed_status"]:
            problems.append(f"unnamed decision {unnamed['status']} != "
                            f"{exp['unnamed_status']}")
        named = record_underwriter_decision(pkt, "APPROVED",
                                            exp["underwriter"])
        if named["status"] != exp["named_status"]:
            problems.append(f"named decision {named['status']} != "
                            f"{exp['named_status']}")
        detail = {"auto": auto["status"], "named": named["status"]}
    else:
        problems.append(f"unknown case kind {kind}")
    return problems, detail


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    ds = load_dataset(args.dataset)
    calls = {c["id"]: c["expected"].get("underwriter_call")
             for c in ds.cases if c["kind"] == "packet"}
    packets: dict[str, dict] = {}
    per_case = {}
    passed = 0
    false_ready = 0
    for case in ds.cases:
        if case["kind"] == "backtest":
            # feed the hand-written calls into the backtest checker
            case = {**case}
            problems, detail = _run_backtest(case, packets, calls)
        else:
            problems, detail = run_case(case, packets)
        per_case[case["id"]] = {"passed": not problems, "problems": problems,
                                "detail": detail}
        if not problems:
            passed += 1
        exp_status = case["expected"].get("status")
        pkt = packets.get(case["id"])
        if pkt and exp_status in ("HOLD", "BLOCK") and pkt["status"] == "READY":
            false_ready += 1
    report = {"dataset_id": ds.dataset_id, "dataset_version": ds.version,
              "dataset_hash": ds.hash, "cases": len(ds.cases),
              "label": args.label, "notice": SYNTHETIC_NOTICE,
              "passed": passed, "failed": len(ds.cases) - passed,
              "false_ready": false_ready, "per_case": per_case}
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({"passed": passed, "cases": len(ds.cases),
                      "false_ready": false_ready}, indent=1))
    print(f"-> {args.out}")


def _run_backtest(case, packets, calls):
    exp = case["expected"]
    problems, compared, agree = [], [], 0
    label_to_call = {v: k for k, v in CALL_TO_LABEL.items()}
    for cid in exp["compared"]:
        pkt = packets.get(cid)
        if pkt is None or pkt["recommendation"] is None:
            problems.append(f"backtest case {cid} has no recommendation")
            continue
        compared.append(cid)
        if label_to_call.get(calls.get(cid)) == pkt["recommendation"]["call"]:
            agree += 1
    agreement = agree / len(compared) if compared else 0.0
    if agreement != exp["agreement"]:
        problems.append(f"backtest agreement {agreement} != {exp['agreement']}")
    return problems, {"compared": compared, "agreement": agreement}


if __name__ == "__main__":
    main()
