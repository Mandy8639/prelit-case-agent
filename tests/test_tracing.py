import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.prompts import REGISTRY
from prelit.tracing import input_hash, verify_trace_completeness

def _trace(case, stage, **kw):
    t = {"case_id": case, "stage": stage, "input_hash": input_hash({"x": stage}),
         "provider": "local-stub", "model": "stub-small-v1", "latency_ms": 1.0,
         "cost_usd": 0.0, "outcome": "ok"}
    if stage in ("intake", "demand"):
        pv = REGISTRY.get("intake.extract" if stage == "intake" else "demand.draft")
        t.update({"prompt_id": pv.prompt_id, "prompt_version": pv.version,
                  "prompt_hash": pv.hash})
    t.update(kw)
    return t

def test_input_hash_is_stable_and_content_sensitive():
    assert input_hash({"a": 1, "b": [2, 3]}) == input_hash({"b": [2, 3], "a": 1})
    assert input_hash({"a": 1}) != input_hash({"a": 2})

def test_completeness_passes_on_full_trace_set():
    traces = [_trace("C1", s) for s in ("intake", "documents", "demand")]
    out = verify_trace_completeness(traces, {"C1": ["intake", "documents", "demand"]},
                                    {"intake", "demand"}, REGISTRY)
    assert out["complete"] and out["checked"] == 3

def test_completeness_catches_missing_duplicate_and_bad_prompt_hash():
    traces = [_trace("C1", "intake"), _trace("C1", "intake"),
              _trace("C1", "demand", prompt_hash="0" * 64)]
    out = verify_trace_completeness(traces, {"C1": ["intake", "documents", "demand"]},
                                    {"intake", "demand"}, REGISTRY)
    assert not out["complete"]
    joined = " ".join(out["problems"])
    assert "documents" in joined and "prompt hash mismatch" in joined
