import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.executor import CaseExecutor
from prelit.pipeline import Pipeline
from prelit.registry import load_dataset
from prelit.workqueue import JobQueue

ROOT = Path(__file__).resolve().parents[1]

def _setup(tmp_path):
    pipe = Pipeline(str(tmp_path / "ck.db"), str(tmp_path / "traces.jsonl"))
    queue = JobQueue(tmp_path / "q.db", max_attempts=3)
    return CaseExecutor(queue, pipe), queue, pipe

def _case():
    ds = load_dataset(ROOT / "data" / "dataset_v2.json")
    return ds.cases[0]

def test_executor_completes_case_with_traced_stages(tmp_path):
    ex, queue, pipe = _setup(tmp_path)
    case = _case()
    run = ex.run_job(case)
    assert run["state"] == "COMPLETED"
    assert run["demand"]["status"] == "HOLD_ATTORNEY_APPROVAL"
    assert run["permission_violations"] == []
    assert queue.effect_count(case["id"]) == 3  # intake, documents, demand
    ok_stages = [t["stage"] for t in pipe.traces if t.get("outcome") == "ok"]
    assert ok_stages == ["intake", "documents", "demand"]
    for t in pipe.traces:
        assert len(t["input_hash"]) == 64 and t["provider"] == "local-stub"
    intake_trace = pipe.traces[0]
    assert intake_trace["prompt_id"] == "intake.extract"
    assert intake_trace["prompt_version"] == "1.0.0"

def test_transient_failure_retries_and_completes(tmp_path):
    ex, queue, pipe = _setup(tmp_path)
    case = _case()
    ex.fault_plan[(case["id"], "documents")] = 2
    run = ex.run_job(case)
    assert run["state"] == "COMPLETED"
    assert queue.attempts(case["id"], "documents") == 3
    errs = [t for t in pipe.traces if t.get("outcome") == "error"]
    assert len(errs) == 2

def test_exhausted_retries_dead_letter(tmp_path):
    ex, queue, pipe = _setup(tmp_path)
    case = _case()
    ex.fault_plan[(case["id"], "documents")] = 99
    run = ex.run_job(case)
    assert run["state"] == "DEAD_LETTER"
    assert run["demand"] is None
    assert queue.attempts(case["id"], "documents") == 3

def test_crash_after_effect_recovers_exactly_once(tmp_path):
    ex, queue, pipe = _setup(tmp_path)
    case = _case()
    ex.crash_after_effect_stage = "documents"
    first = ex.run_job(case)
    assert first["state"] == "INTAKE"  # documents claimed, effect applied, no completion
    effects_before = queue.effect_count(case["id"])
    assert queue.recover_stale(0) == [case["id"]]
    second = ex.run_job(case)
    assert second["state"] == "COMPLETED"
    doc_effects = queue.db.execute(
        "SELECT COUNT(*) FROM effects WHERE run_id=? AND stage='documents'",
        (case["id"],)).fetchone()[0]
    assert doc_effects == 1                       # effect applied exactly once
    assert queue.effect_count(case["id"]) == effects_before + 1  # only demand is new
    ok_docs = [t for t in pipe.traces
               if t["stage"] == "documents" and t.get("outcome") == "ok"]
    assert len(ok_docs) == 1                      # stage body executed once, not twice
