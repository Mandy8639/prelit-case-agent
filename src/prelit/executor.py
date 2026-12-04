"""CaseExecutor — runs the case pipeline through the worker queue.

The direct `Pipeline.run_case` path executes stages inline. The executor
runs the same stages as queue jobs: each stage is claimed by a worker,
executed under an idempotency key derived from the stage input, retried
on failure, and dead-lettered on exhaustion. Stage bodies delegate to
`Pipeline` stage methods, so both paths share the checkpoint store, the
ToolGate allowlist and the trace writer — the queue adds the execution
semantics (state machine, retries, recovery, exactly-once effects)
around them, it does not fork the pipeline logic.

`crash_after_effect_stage` is a test/eval hook: it simulates a worker
that applies a stage's effect and dies before recording completion, so
recovery + exactly-once behaviour can be exercised deterministically.
"""
from __future__ import annotations
import json
from .pipeline import Pipeline
from .tracing import input_hash
from .workqueue import JobQueue

class CaseExecutor:
    def __init__(self, queue: JobQueue, pipeline: Pipeline, worker: str = "worker-1"):
        self.q = queue
        self.pipe = pipeline
        self.worker = worker
        self.crash_after_effect_stage: str | None = None
        # Fault-injection hook for tests/eval: {(run_id, stage): n} makes
        # the stage body raise n times before really executing.
        self.fault_plan: dict[tuple[str, str], int] = {}
        self._idem: dict[tuple[str, str], str] = {}

    def _stage_input(self, stage: str, case: dict, ctx: dict):
        if stage == "intake":
            return {"transcript": case["transcript"], "intake_form": case["intake_form"]}
        if stage == "browser":
            return {"case_ref": case["portal"]["case_ref"]}
        if stage == "documents":
            return {"documents": case["documents"], "case_file": ctx["case_file"]}
        if stage == "demand":
            return {"case_file": ctx["case_file"], "chronology": ctx["chronology"]}
        raise ValueError(stage)

    def _run_stage_body(self, stage: str, case: dict, ctx: dict, portal_url: str | None):
        if stage == "intake":
            return self.pipe.stage_intake(case)
        if stage == "browser":
            return self.pipe.stage_browser(case, portal_url)
        if stage == "documents":
            return self.pipe.stage_documents(case, ctx["case_file"])
        if stage == "demand":
            return self.pipe.stage_demand(case, ctx["case_file"], ctx["chronology"])
        raise ValueError(stage)

    def _store(self, stage: str, result: dict, ctx: dict) -> None:
        if stage == "intake":
            ctx["case_file"] = result
        elif stage == "browser":
            ctx["portal"] = result
        elif stage == "documents":
            ctx["chronology"] = result
        elif stage == "demand":
            ctx["demand"] = result

    def run_job(self, case: dict, portal_url: str | None = None) -> dict:
        run_id = case["id"]
        self.q.enqueue(case, portal_url)
        ctx: dict = {"portal": None}
        # resume support: reuse checkpointed stage outputs as context
        for stage, key in (("intake", "case_file"), ("documents", "chronology"),
                           ("demand", "demand")):
            done = self.pipe.store.done(run_id, stage)
            if done:
                ctx[key] = done
        if portal_url:
            done = self.pipe.store.done(run_id, "browser")
            if done:
                ctx["portal"] = done
        while True:
            state = self.q.state(run_id)
            if state in ("COMPLETED", "DEAD_LETTER", "FAILED"):
                break
            stage = self.q.next_stage(run_id, has_portal=bool(portal_url))
            if stage is None:
                break
            self.q.claim(run_id, stage, self.worker)
            idem = input_hash({"run_id": run_id, "stage": stage,
                               "input": self._stage_input(stage, case, ctx)})
            self._idem[(run_id, stage)] = idem
            attempt = self.q.record_attempt(run_id, stage)
            existing = self.q.effect(idem)
            if existing is not None:
                # exactly-once: a previous attempt already applied this
                # stage's effect; adopt it instead of re-executing.
                self._store(stage, existing, ctx)
                self.pipe.trace_stage(case, stage, idem, outcome="reused",
                                      detail=f"attempt={attempt} effect=reused")
                self.q.complete_stage(run_id, stage, has_portal=bool(portal_url))
                continue
            try:
                if self.fault_plan.get((run_id, stage), 0) > 0:
                    self.fault_plan[(run_id, stage)] -= 1
                    raise RuntimeError(f"injected transient failure at stage {stage}")
                result = self._run_stage_body(stage, case, ctx, portal_url)
            except Exception as exc:  # stage failure -> retry / dead-letter
                self.pipe.trace_stage(case, stage, idem, outcome="error",
                                      detail=f"attempt={attempt} error={type(exc).__name__}: {exc}")
                if self.q.fail_stage(run_id, stage, f"{type(exc).__name__}: {exc}") == "DEAD_LETTER":
                    break
                continue
            self.q.apply_effect(idem, run_id, stage, result)
            if self.crash_after_effect_stage == stage:
                # simulated worker death: effect recorded, completion not.
                self.crash_after_effect_stage = None
                return {"case_id": run_id, "state": self.q.state(run_id),
                        "crashed_after": stage, **self._result(ctx)}
            self._store(stage, result, ctx)
            self.q.complete_stage(run_id, stage, has_portal=bool(portal_url))
        return {"case_id": run_id, "state": self.q.state(run_id), **self._result(ctx)}

    def _result(self, ctx: dict) -> dict:
        return {"case_file": ctx.get("case_file"), "portal": ctx.get("portal"),
                "chronology": ctx.get("chronology"), "demand": ctx.get("demand"),
                "permission_violations": list(self.pipe.gate.violations)}

    def idem_key(self, run_id: str, stage: str) -> str | None:
        return self._idem.get((run_id, stage))
