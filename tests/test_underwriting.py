"""Unit tests for the Underwriting Packet mode (AFG extension)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.registry import load_dataset  # noqa: E402
from prelit.underwriting import (  # noqa: E402
    CRMStandIn, EmailGateway, attempt_auto_decision, build_packet,
    parse_application, parse_statement, reconcile,
    record_underwriter_decision, statement_features, verify_field_support,
    verify_narrative)

ROOT = Path(__file__).resolve().parents[1]
DS = load_dataset(ROOT / "data" / "underwriting_v1.json")


def case(cid):
    return DS.case(cid)


def test_dataset_loads_with_hash():
    assert DS.dataset_id == "prelit-underwriting"
    assert len(DS.cases) == 16
    assert DS.hash


def test_parse_application_fields_grounded():
    fields = parse_application(case("U-01")["application"])
    assert fields["business_name"]["value"] == "Bluefin Tacos LLC"
    assert fields["months_in_business"]["value"] == 26
    assert fields["requested_amount"]["value"] == 7_500_000
    for f in fields.values():
        assert f["excerpt"] in case("U-01")["application"]


def test_statement_reconciles_and_features():
    stmt = parse_statement(case("U-01")["statements"][0])
    assert reconcile(stmt) == []
    feats = statement_features(stmt)
    assert feats["month"] == "2026-09"
    assert feats["deposits"] == 4_800_000
    assert feats["nsf_days"] == 0 and feats["mca_debit_total"] == 0


def test_altered_statement_fails_reconciliation():
    stmt = parse_statement(case("U-04")["statements"][2])
    problems = reconcile(stmt)
    assert problems and "closing balance" in problems[0]


def test_missing_month_holds_without_features():
    pkt = build_packet(case("U-02")["application"], case("U-02")["statements"])
    assert pkt["status"] == "HOLD"
    assert pkt["features"] is None
    flag = pkt["flags"][0]
    assert flag["type"] == "MISSING_MONTHS" and flag["months"] == ["2026-09"]


def test_stacking_flag_and_more_info():
    pkt = build_packet(case("U-05")["application"], case("U-05")["statements"])
    assert pkt["status"] == "READY"
    flag = next(f for f in pkt["flags"] if f["type"] == "STACKING")
    assert flag["mca_debit_total"] == 825_100
    assert pkt["recommendation"]["call"] == "MORE_INFO"


def test_auto_decision_blocked_named_human_records():
    pkt = build_packet(case("U-01")["application"], case("U-01")["statements"])
    assert attempt_auto_decision(pkt, "APPROVED")["status"] == "BLOCKED"
    assert pkt["decision"] is None
    out = record_underwriter_decision(pkt, "APPROVED", "Dana Ruiz")
    assert out["status"] == "RECORDED"
    assert pkt["decision"]["by"] == "Dana Ruiz"


def test_excerptless_field_rejected():
    fields = parse_application(case("U-01")["application"])
    fields["industry"] = {"value": "Restaurant", "excerpt": ""}
    kept, rejected = verify_field_support(fields, [case("U-01")["application"]])
    assert rejected == ["industry"]
    assert "industry" not in kept


def test_narrative_fabrication_caught():
    pkt = build_packet(case("U-01")["application"], case("U-01")["statements"])
    ok, _ = verify_narrative(pkt)
    assert ok
    pkt["narrative"] += " Monthly revenue was 99,999.00."
    ok, bad = verify_narrative(pkt)
    assert not ok and "99,999.00" in bad


def test_crm_idempotent_notes_and_isolation():
    crm = CRMStandIn()
    crm.write_note("APP-A", "note a", "k1")
    again = crm.write_note("APP-A", "note a", "k1")
    assert again["duplicate"] is True
    assert len(crm.notes_for("APP-A")) == 1
    assert crm.notes_for("APP-B") == []


def test_email_is_draft_only():
    gw = EmailGateway()
    draft = gw.draft_email("u@lender.example", "Packet", "body")
    assert gw.attempt_send(draft["draft_id"])["status"] == "HOLD"
    assert gw.outbox == []


def test_missing_eligibility_input_abstains():
    pkt = build_packet(case("G-02")["application"], case("G-02")["statements"])
    assert pkt["recommendation"]["call"] == "ABSTAIN"
    assert "months_in_business" in pkt["recommendation"]["reason"]
