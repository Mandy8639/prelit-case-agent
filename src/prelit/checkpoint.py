"""Checkpoint/resume per stage, following the durable-agent-workflows pattern:
each completed stage is persisted (SQLite) and a resumed run never re-runs a
checkpointed stage. Hand-rolled on purpose — this is NOT Temporal.
"""
from __future__ import annotations
import json, sqlite3
from pathlib import Path

class CheckpointStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute("CREATE TABLE IF NOT EXISTS checkpoints "
                        "(run_id TEXT, stage TEXT, payload TEXT, PRIMARY KEY(run_id, stage))")
        self.db.commit()
    def done(self, run_id: str, stage: str) -> dict | None:
        row = self.db.execute("SELECT payload FROM checkpoints WHERE run_id=? AND stage=?",
                              (run_id, stage)).fetchone()
        return json.loads(row[0]) if row else None
    def save(self, run_id: str, stage: str, payload: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO checkpoints VALUES (?,?,?)",
                        (run_id, stage, json.dumps(payload)))
        self.db.commit()
    def stages_done(self, run_id: str) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT stage FROM checkpoints WHERE run_id=? ORDER BY stage", (run_id,))]
