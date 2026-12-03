import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from prelit.extract import extract_fields
from prelit.documents import build_chronology
from prelit.demand_logic import build_demand_claims, check_citations
from prelit.policy import sol_status, qualify
from prelit.registry import load_dataset, content_hash, DatasetRegistry, DatasetError
from prelit.tools import ToolGate
from prelit.checkpoint import CheckpointStore
from datetime import date

ROOT = Path(__file__).resolve().parents[1]

def test_extract_basic():
    t = ("On March 4, 2025, I was involved in a car accident in NJ. "
         "The other driver ran a red light and hit my car. I suffered a whiplash. "
         "I was treated at St. Mary Hospital. The other driver is insured by SafeAuto Mutual.")
    f = extract_fields(t, {})
    assert f["incident_date"] == "2025-03-04"
    assert f["incident_type"] == "motor_vehicle"
    assert f["liability_signal"] == "clear_other_party"
    assert f["injuries"] == ["whiplash"]
    assert f["insurer"] == "SafeAuto Mutual"

def test_sol_risk():
    dl, risk = sol_status(date(2024, 7, 1), "NJ", date(2026, 6, 1))
    assert dl == "2026-07-01" and risk is True

def test_qualify_holds_on_sol_risk():
    q, hold, _ = qualify(liability="clear_other_party", injuries=["whiplash"],
                         sol_risk_flag=True, expired=False, confidence=0.9)
    assert q == "review" and hold is True

def test_tool_gate_blocks_unlisted():
    g = ToolGate()
    with pytest.raises(PermissionError):
        g.check("demand", "portal_login")
    assert len(g.violations) == 1

def test_checkpoint_resume(tmp_path):
    s = CheckpointStore(tmp_path / "ck.db")
    assert s.done("R1", "intake") is None
    s.save("R1", "intake", {"a": 1})
    assert s.done("R1", "intake") == {"a": 1}

def test_dataset_hash_and_immutability():
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    assert len(ds.cases) == 60
    assert ds.hash == content_hash(ds.cases)
    reg = DatasetRegistry(); reg.register(ds)
    from prelit.registry import Dataset
    tampered = Dataset(ds.dataset_id, ds.version, ds.cases[:-1], hash="x")
    with pytest.raises(DatasetError):
        reg.register(tampered)

def test_demand_grounded_and_never_sent(tmp_path):
    from prelit.pipeline import Pipeline
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    case = ds.cases[0]
    pipe = Pipeline(str(tmp_path / "ck.db"))
    run = pipe.run_case(case)
    d = run["demand"]
    assert d["status"] == "HOLD_ATTORNEY_APPROVAL"
    assert d["demand_amount"] is None
    assert d["unsupported_claims"] == []
    assert run["permission_violations"] == []

def test_chronology_flags():
    docs = [
        {"doc_id": "D1", "kind": "medical_record", "provider": "St. Mary Hospital",
         "text": "MEDICAL RECORD - St. Mary Hospital\nDate of service: 2025-03-05\nPatient reports whiplash consistent with incident on 2025-03-04.\nTreatment provided for whiplash."},
        {"doc_id": "D2", "kind": "bill", "provider": "St. Mary Hospital",
         "text": "BILL - St. Mary Hospital\nDate: 2025-03-05\nAmount due $500.00 for whiplash treatment on 2025-03-05."},
        {"doc_id": "D3", "kind": "bill", "provider": "St. Mary Hospital",
         "text": "BILL - St. Mary Hospital\nDate: 2025-03-05\nAmount due $500.00 for whiplash treatment on 2025-03-05."},
    ]
    ch = build_chronology("X", docs, ["St. Mary Hospital", "City Orthopedics"], "2025-03-04")
    assert ch["total_billed"] == 500.0
    assert ch["missing_providers"] == ["City Orthopedics"]
    assert ch["billing_anomalies"][0]["kind"] == "duplicate_bill"

def test_pydantic_ai_agents_are_real():
    from prelit.agents import intake_agent, demand_agent
    from pydantic_ai import Agent
    assert isinstance(intake_agent, Agent) and isinstance(demand_agent, Agent)
