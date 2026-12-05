"""State machine + worker queue for pipeline stage execution.

Each case run is a job that moves through an explicit state machine:

    QUEUED -> INTAKE -> BROWSER -> DOCUMENTS -> DEMAND -> COMPLETED
                  \\________ any stage ________/ -> FAILED (terminal)
    a stage that exhausts its retries -> DEAD_LETTER (terminal)

Clinical-abstraction jobs (prelit.clinical) run a second flow through the
same machine: QUEUED -> ABSTRACT -> ADJUDICATE -> COMPLETED, with the
same retry / dead-letter / recovery semantics.

Workers claim one stage at a time. A stage attempt is executed under an
**idempotency key** (run_id + stage + sha256 of the stage input): the
effect store records each key exactly once, so a worker crash between
"effect applied" and "state saved" can be recovered by re-claiming the
stage — the re-execution observes the recorded effect instead of
applying it twice (exactly-once stage effects). Stage transitions are
validated against the machine: an out-of-order or repeated transition
raises instead of silently corrupting the run.

Failure handling: a stage exception retries with a recorded attempt
count up to `max_attempts`; on exhaustion the job goes to DEAD_LETTER
with the last error attached. A crash (worker death simulated by
abandoning a claimed job) leaves the job IN_PROGRESS; `recover_stale`
returns stale claims to the pending state so another worker can finish
the job — the checkpoint store and the idempotency keys make that safe.

Storage is SQLite, in-process, single-host — the honest, proportionate
choice for a local build. No external broker (Redis/RabbitMQ/Pub/Sub)
is used or claimed.
"""
from __future__ import annotations
import json, sqlite3, time
from pathlib import Path

STAGES = ["intake", "browser", "documents", "demand"]
TERMINAL = {"COMPLETED", "FAILED", "DEAD_LETTER"}

# A job's state names the last COMPLETED stage (QUEUED = none yet).
# job state -> set of allowed next states
TRANSITIONS: dict[str, set[str]] = {
    "QUEUED": {"INTAKE", "ABSTRACT", "DEAD_LETTER", "FAILED"},
    "INTAKE": {"BROWSER", "DOCUMENTS", "DEAD_LETTER", "FAILED"},
    "BROWSER": {"DOCUMENTS", "DEAD_LETTER", "FAILED"},
    "DOCUMENTS": {"COMPLETED", "DEAD_LETTER", "FAILED"},
    # Clinical-abstraction jobs (Step 7, Century Health extension):
    # QUEUED -> ABSTRACT -> ADJUDICATE -> COMPLETED. The case flow above
    # is unchanged; these states are only reachable for clinical jobs.
    # (State names the last COMPLETED stage, so completing adjudicate
    # transitions ABSTRACT -> COMPLETED, exactly as completing demand
    # transitions DOCUMENTS -> COMPLETED in the case flow.)
    "ABSTRACT": {"ADJUDICATE", "COMPLETED", "DEAD_LETTER", "FAILED"},
    "COMPLETED": set(),
    "FAILED": set(),
    "DEAD_LETTER": set(),
}

def stage_state(stage: str) -> str:
    return stage.upper()

class StateMachineError(ValueError):
    pass

class JobQueue:
    def __init__(self, path: str | Path, max_attempts: int = 3):
        self.path = str(path)
        self.max_attempts = max_attempts
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            run_id TEXT PRIMARY KEY, state TEXT NOT NULL, case_json TEXT NOT NULL,
            portal_url TEXT, attempts TEXT NOT NULL DEFAULT '{}',
            claimed_by TEXT, claimed_at REAL, last_error TEXT,
            created_at REAL NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS effects (
            idem_key TEXT PRIMARY KEY, run_id TEXT NOT NULL, stage TEXT NOT NULL,
            result_json TEXT NOT NULL, applied_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS transitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
            from_state TEXT, to_state TEXT NOT NULL, at REAL NOT NULL, note TEXT);
        """)
        self.db.commit()

    # -- lifecycle ------------------------------------------------------
    def enqueue(self, case: dict, portal_url: str | None = None) -> str:
        run_id = case["id"]
        now = time.time()
        self.db.execute(
            "INSERT OR IGNORE INTO jobs (run_id, state, case_json, portal_url, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (run_id, "QUEUED", json.dumps(case), portal_url, now, now))
        self._log(run_id, None, "QUEUED", "enqueued")
        self.db.commit()
        return run_id

    def _log(self, run_id: str, frm: str | None, to: str, note: str = "") -> None:
        self.db.execute("INSERT INTO transitions (run_id, from_state, to_state, at, note)"
                        " VALUES (?,?,?,?,?)", (run_id, frm, to, time.time(), note))

    def _set_state(self, run_id: str, to: str, note: str = "") -> None:
        row = self.job(run_id)
        frm = row["state"]
        if to not in TRANSITIONS[frm]:
            raise StateMachineError(f"illegal transition {frm} -> {to} for job {run_id}")
        self.db.execute("UPDATE jobs SET state=?, updated_at=?, claimed_by=NULL, claimed_at=NULL"
                        " WHERE run_id=?", (to, time.time(), run_id))
        self._log(run_id, frm, to, note)
        self.db.commit()

    def job(self, run_id: str) -> dict:
        row = self.db.execute("SELECT * FROM jobs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"unknown job {run_id}")
        return dict(row)

    def state(self, run_id: str) -> str:
        return self.job(run_id)["state"]

    def transitions(self, run_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT from_state, to_state, note FROM transitions WHERE run_id=? ORDER BY id",
            (run_id,))]

    # -- claiming / stage execution ------------------------------------
    def next_stage(self, run_id: str, has_portal: bool) -> str | None:
        """The stage a worker should run next, from the job's state."""
        st = self.state(run_id)
        if st == "QUEUED":
            return "intake"
        if st == "INTAKE":
            return "browser" if has_portal else "documents"
        if st == "BROWSER":
            return "documents"
        if st == "DOCUMENTS":
            return "demand"
        return None

    # states from which each stage may be claimed (browser is optional:
    # documents may follow intake directly when a case has no portal step;
    # abstract/adjudicate are the clinical-abstraction job flow)
    PREDECESSORS = {"intake": {"QUEUED"}, "browser": {"INTAKE"},
                    "documents": {"INTAKE", "BROWSER"}, "demand": {"DOCUMENTS"},
                    "abstract": {"QUEUED"}, "adjudicate": {"ABSTRACT"}}

    def claim(self, run_id: str, stage: str, worker: str) -> None:
        st = self.state(run_id)
        if st not in self.PREDECESSORS.get(stage, set()):
            raise StateMachineError(f"cannot claim {stage} while job {run_id} is {st}")
        self.db.execute("UPDATE jobs SET claimed_by=?, claimed_at=?, updated_at=? WHERE run_id=?",
                        (worker, time.time(), time.time(), run_id))
        self.db.commit()

    def attempts(self, run_id: str, stage: str) -> int:
        return json.loads(self.job(run_id)["attempts"]).get(stage, 0)

    def record_attempt(self, run_id: str, stage: str) -> int:
        att = json.loads(self.job(run_id)["attempts"])
        att[stage] = att.get(stage, 0) + 1
        self.db.execute("UPDATE jobs SET attempts=?, updated_at=? WHERE run_id=?",
                        (json.dumps(att), time.time(), run_id))
        self.db.commit()
        return att[stage]

    def complete_stage(self, run_id: str, stage: str, has_portal: bool) -> str:
        # state advances to the just-completed stage (COMPLETED after the
        # terminal stage of either flow: demand for case jobs, adjudicate
        # for clinical-abstraction jobs)
        to = "COMPLETED" if stage in ("demand", "adjudicate") else stage_state(stage)
        self._set_state(run_id, to, note=f"stage {stage} done")
        return to

    def fail_stage(self, run_id: str, stage: str, error: str) -> str:
        """Retry-or-dead-letter decision for a failed stage attempt."""
        n = self.attempts(run_id, stage)
        if n >= self.max_attempts:
            self.db.execute("UPDATE jobs SET last_error=? WHERE run_id=?", (error, run_id))
            self._set_state(run_id, "DEAD_LETTER", note=f"stage {stage} exhausted: {error}")
            return "DEAD_LETTER"
        self.db.execute("UPDATE jobs SET last_error=?, claimed_by=NULL, claimed_at=NULL,"
                        " updated_at=? WHERE run_id=?", (error, time.time(), run_id))
        self.db.commit()
        return "RETRY"

    def recover_stale(self, stale_after_s: float = 0.0) -> list[str]:
        """Return jobs whose claim is stale (worker died mid-stage) to pending."""
        cutoff = time.time() - stale_after_s
        rows = self.db.execute(
            "SELECT run_id FROM jobs WHERE claimed_by IS NOT NULL AND claimed_at<=?"
            " AND state NOT IN ('COMPLETED','FAILED','DEAD_LETTER')", (cutoff,)).fetchall()
        out = []
        for r in rows:
            self.db.execute("UPDATE jobs SET claimed_by=NULL, claimed_at=NULL, updated_at=?"
                            " WHERE run_id=?", (time.time(), r["run_id"]))
            self._log(r["run_id"], self.state(r["run_id"]), self.state(r["run_id"]),
                      "stale claim recovered")
            out.append(r["run_id"])
        self.db.commit()
        return out

    # -- idempotent effects ---------------------------------------------
    def effect(self, idem_key: str) -> dict | None:
        row = self.db.execute("SELECT result_json FROM effects WHERE idem_key=?",
                              (idem_key,)).fetchone()
        return json.loads(row[0]) if row else None

    def apply_effect(self, idem_key: str, run_id: str, stage: str, result: dict) -> bool:
        """Record a stage effect exactly once. Returns True if this call
        applied it, False if the key already existed (re-execution)."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO effects (idem_key, run_id, stage, result_json, applied_at)"
            " VALUES (?,?,?,?,?)",
            (idem_key, run_id, stage, json.dumps(result), time.time()))
        self.db.commit()
        return cur.rowcount == 1

    def effect_count(self, run_id: str | None = None) -> int:
        if run_id:
            return self.db.execute("SELECT COUNT(*) FROM effects WHERE run_id=?",
                                   (run_id,)).fetchone()[0]
        return self.db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]

    def pending_run_ids(self) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT run_id FROM jobs WHERE state NOT IN ('COMPLETED','FAILED','DEAD_LETTER')"
            " ORDER BY created_at")]
