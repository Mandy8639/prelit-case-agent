"""ClinicalExecutor — runs clinical-abstraction jobs through the worker queue.

The clinical counterpart of :class:`CaseExecutor`: each patient record is
a job that moves QUEUED -> ABSTRACT -> ADJUDICATE -> COMPLETED through
the same state machine, with the same semantics — stages claimed by a
worker, executed under an idempotency key derived from the stage input,
retried on failure, dead-lettered on exhaustion, and stage effects
recorded exactly once so a re-run adopts the recorded effect instead of
re-abstracting. Stage bodies are the deterministic functions in
`prelit.clinical`; traces are written through the case Pipeline's trace
writer so clinical stages carry the same audit fields (input hash,
provider, prompt reference where a stage has one) as case stages.
"""
from __future__ import annotations
from .clinical import abstract_case, adjudicate_case
from .pipeline import Pipeline
from .tracing import input_hash
from .workqueue import JobQueue

NEXT = {"QUEUED": "abstract", "ABSTRACT": "adjudicate"}


class ClinicalExecutor:
    def __init__(self, queue: JobQueue, pipeline: Pipeline, worker: str = "worker-1"):
        self.q = queue
        self.pipe = pipeline
        self.worker = worker
        # Fault-injection hook for tests/eval, same shape as CaseExecutor:
        # {(run_id, stage): n} makes the stage body raise n times first.
        self.fault_plan: dict[tuple[str, str], int] = {}
        self._idem: dict[tuple[str, str], str] = {}

    def _stage_input(self, stage: str, case: dict, ctx: dict):
        if stage == "abstract":
            return {"documents": case["documents"],
                    "reference_date": case["reference_date"]}
        if stage == "adjudicate":
            return {"abstractions": ctx["abstractions"]}
        raise ValueError(stage)

    def _run_stage_body(self, stage: str, case: dict, ctx: dict):
        if stage == "abstract":
            return abstract_case(case)
        if stage == "adjudicate":
            return adjudicate_case(case, ctx["abstractions"])
        raise ValueError(stage)

    def _store(self, stage: str, result: dict, ctx: dict) -> None:
        if stage == "abstract":
            ctx["abstractions"] = result
        elif stage == "adjudicate":
            ctx["result"] = result

    def run_job(self, case: dict) -> dict:
        run_id = case["id"]
        self.q.enqueue(case)
        ctx: dict = {}
        # Resume support (CaseExecutor pattern): if a previous run already
        # recorded a stage's effect, seed the context from it so a re-run
        # of a completed job returns its result instead of re-executing.
        idem = input_hash({"run_id": run_id, "stage": "abstract",
                           "input": self._stage_input("abstract", case, ctx)})
        eff = self.q.effect(idem)
        if eff is not None:
            ctx["abstractions"] = eff
            idem = input_hash({"run_id": run_id, "stage": "adjudicate",
                               "input": self._stage_input("adjudicate", case, ctx)})
            eff = self.q.effect(idem)
            if eff is not None:
                ctx["result"] = eff
        while True:
            state = self.q.state(run_id)
            if state in ("COMPLETED", "DEAD_LETTER", "FAILED"):
                break
            stage = NEXT.get(state)
            if stage is None:
                break
            self.q.claim(run_id, stage, self.worker)
            idem = input_hash({"run_id": run_id, "stage": stage,
                               "input": self._stage_input(stage, case, ctx)})
            self._idem[(run_id, stage)] = idem
            attempt = self.q.record_attempt(run_id, stage)
            existing = self.q.effect(idem)
            if existing is not None:
                # exactly-once: adopt the recorded effect, do not re-run.
                self._store(stage, existing, ctx)
                self.pipe.trace_stage(case, stage, idem, outcome="reused",
                                      detail=f"attempt={attempt} effect=reused")
                self.q.complete_stage(run_id, stage, has_portal=False)
                continue
            try:
                if self.fault_plan.get((run_id, stage), 0) > 0:
                    self.fault_plan[(run_id, stage)] -= 1
                    raise RuntimeError(f"injected transient failure at stage {stage}")
                result = self._run_stage_body(stage, case, ctx)
            except Exception as exc:  # stage failure -> retry / dead-letter
                self.pipe.trace_stage(case, stage, idem, outcome="error",
                                      detail=f"attempt={attempt} error={type(exc).__name__}: {exc}")
                if self.q.fail_stage(run_id, stage, f"{type(exc).__name__}: {exc}") == "DEAD_LETTER":
                    break
                continue
            self.pipe.trace_stage(case, stage, idem, outcome="ok",
                                  detail=f"attempt={attempt}")
            self.q.apply_effect(idem, run_id, stage, result)
            self._store(stage, result, ctx)
            self.q.complete_stage(run_id, stage, has_portal=False)
        return {"case_id": run_id, "state": self.q.state(run_id),
                "abstractions": ctx.get("abstractions"),
                "result": ctx.get("result")}

    def idem_key(self, run_id: str, stage: str) -> str | None:
        return self._idem.get((run_id, stage))
