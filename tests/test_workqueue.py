import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from prelit.workqueue import JobQueue, StateMachineError

CASE = {"id": "T-1", "transcript": "x", "intake_form": {}}

def _q(tmp_path, **kw):
    return JobQueue(tmp_path / "q.db", **kw)

def test_happy_path_transitions_without_portal(tmp_path):
    q = _q(tmp_path)
    q.enqueue(CASE)
    assert q.state("T-1") == "QUEUED"
    assert q.next_stage("T-1", has_portal=False) == "intake"
    q.claim("T-1", "intake", "w1")
    q.complete_stage("T-1", "intake", has_portal=False)
    assert q.state("T-1") == "INTAKE"
    assert q.next_stage("T-1", has_portal=False) == "documents"  # browser skipped, no portal
    q.claim("T-1", "documents", "w1")
    q.complete_stage("T-1", "documents", has_portal=False)
    assert q.state("T-1") == "DOCUMENTS"
    q.claim("T-1", "demand", "w1")
    q.complete_stage("T-1", "demand", has_portal=False)
    assert q.state("T-1") == "COMPLETED"
    seq = [(t["from_state"], t["to_state"]) for t in q.transitions("T-1")]
    assert seq[0] == (None, "QUEUED") and seq[-1] == ("DOCUMENTS", "COMPLETED")

def test_portal_path_includes_browser_state(tmp_path):
    q = _q(tmp_path)
    q.enqueue(CASE, portal_url="http://x")
    q.claim("T-1", "intake", "w1")
    q.complete_stage("T-1", "intake", has_portal=True)
    assert q.next_stage("T-1", has_portal=True) == "browser"
    q.claim("T-1", "browser", "w1")
    q.complete_stage("T-1", "browser", has_portal=True)
    assert q.state("T-1") == "BROWSER"
    assert q.next_stage("T-1", has_portal=True) == "documents"

def test_illegal_transitions_and_claims_raise(tmp_path):
    q = _q(tmp_path)
    q.enqueue(CASE)
    with pytest.raises(StateMachineError):
        q.claim("T-1", "demand", "w1")          # demand cannot follow QUEUED
    with pytest.raises(StateMachineError):
        q.complete_stage("T-1", "demand", has_portal=False)  # QUEUED -> COMPLETED illegal

def test_retry_then_dead_letter(tmp_path):
    q = _q(tmp_path, max_attempts=2)
    q.enqueue(CASE)
    q.claim("T-1", "intake", "w1")
    q.record_attempt("T-1", "intake")
    assert q.fail_stage("T-1", "intake", "boom") == "RETRY"
    assert q.state("T-1") == "QUEUED"
    q.claim("T-1", "intake", "w1")
    q.record_attempt("T-1", "intake")
    assert q.fail_stage("T-1", "intake", "boom again") == "DEAD_LETTER"
    assert q.state("T-1") == "DEAD_LETTER"
    assert "boom again" in q.job("T-1")["last_error"]

def test_effects_are_exactly_once(tmp_path):
    q = _q(tmp_path)
    q.enqueue(CASE)
    assert q.apply_effect("k1", "T-1", "intake", {"a": 1}) is True
    assert q.apply_effect("k1", "T-1", "intake", {"a": 2}) is False
    assert q.effect("k1") == {"a": 1}            # first write wins
    assert q.effect_count("T-1") == 1

def test_stale_claim_recovery(tmp_path):
    q = _q(tmp_path)
    q.enqueue(CASE)
    q.claim("T-1", "intake", "dead-worker")
    assert q.recover_stale(0) == ["T-1"]
    assert q.job("T-1")["claimed_by"] is None
    q.claim("T-1", "intake", "w2")              # claimable again after recovery
