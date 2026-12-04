"""Per-stage tracing.

One trace record per stage execution (and per queue attempt). Every record
carries enough to reproduce and audit the run:

- `input_hash`   sha256 of the stage's canonical input payload
- `prompt_id` / `prompt_version` / `prompt_hash` — the exact prompt
  artifact from the prompt registry (stages without a prompt omit these)
- `provider` / `model` / `tier` — the platform-config identity that served
  the stage (model endpoint, safety and quota settings live in the config)
- `latency_ms`, `cost_usd`, token accounting (from the tier meter)
- `outcome` — ok | error | dead_letter, plus `attempt` and `job_id` when
  the stage ran through the worker queue

`verify_trace_completeness` is the check the frozen eval runs: for every
expected stage of every case there must be exactly one successful trace
carrying a valid input hash and — for prompt stages — a prompt reference
whose hash matches the registry.
"""
from __future__ import annotations
import hashlib, json

def input_hash(payload) -> str:
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()

REQUIRED_FIELDS = ("case_id", "stage", "input_hash", "provider", "model",
                   "latency_ms", "outcome")

def verify_trace_completeness(traces: list[dict], expected: dict[str, list[str]],
                              prompt_stages: set[str], registry) -> dict:
    """expected: case_id -> [stage names that must have exactly one ok trace]."""
    problems: list[str] = []
    ok_counts: dict[tuple[str, str], int] = {}
    for t in traces:
        for f in REQUIRED_FIELDS:
            if f not in t:
                problems.append(f"trace missing field {f}: {t.get('case_id')}/{t.get('stage')}")
        if t.get("outcome") == "ok":
            ok_counts[(t.get("case_id"), t.get("stage"))] = \
                ok_counts.get((t.get("case_id"), t.get("stage")), 0) + 1
        if t.get("stage") in prompt_stages:
            pv = None
            try:
                pv = registry.get(t.get("prompt_id", ""), t.get("prompt_version"))
            except Exception:
                problems.append(f"unresolvable prompt ref: {t.get('case_id')}/{t.get('stage')}")
            if pv is not None and t.get("prompt_hash") != pv.hash:
                problems.append(f"prompt hash mismatch: {t.get('case_id')}/{t.get('stage')}")
    checked = 0
    for case_id, stages in expected.items():
        for stage in stages:
            checked += 1
            n = ok_counts.get((case_id, stage), 0)
            if n != 1:
                problems.append(f"{case_id}/{stage}: expected exactly 1 ok trace, found {n}")
    return {"checked": checked, "complete": not problems, "problems": problems}
