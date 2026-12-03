"""SQLite persistence. One connection, one lock, explicit transactions."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .models import EvaluationRun, RunManifest, TrialResult
from .security import redact

# Append new statements here; never edit an applied migration.
MIGRATIONS = [
    """
    CREATE TABLE runs (
        run_id TEXT PRIMARY KEY, state TEXT NOT NULL, kind TEXT NOT NULL,
        manifest TEXT NOT NULL, total_trials INTEGER NOT NULL,
        created_at TEXT NOT NULL, finished_at TEXT, error TEXT
    );
    CREATE TABLE trials (
        trial_id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
        case_id TEXT NOT NULL, trial_index INTEGER NOT NULL,
        status TEXT NOT NULL, body TEXT NOT NULL,
        UNIQUE (run_id, case_id, trial_index)
    );
    CREATE INDEX trials_by_run ON trials(run_id);
    """,
]


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Storage:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA busy_timeout = 5000")
        self._migrate()

    def _migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("Database was written by a newer version of this application.")
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            self.db.executescript(f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    def create_run(self, run: EvaluationRun) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)",
                (
                    run.run_id,
                    run.state,
                    run.kind,
                    run.manifest.model_dump_json(),
                    run.total_trials,
                    run.created_at,
                    run.finished_at,
                    run.error,
                ),
            )

    def set_state(self, run_id: str, state: str, error: str | None = None) -> None:
        finished = now() if state not in ("pending", "running") else None
        with self.transaction() as db:
            db.execute(
                "UPDATE runs SET state=?, error=?, finished_at=? WHERE run_id=?",
                (state, redact(error), finished, run_id),
            )

    def add_trial(self, trial: TrialResult) -> None:
        clean = TrialResult.model_validate(redact(trial.model_dump()))
        with self.transaction() as db:
            db.execute(
                "INSERT INTO trials VALUES (?,?,?,?,?,?)",
                (
                    clean.trial_id,
                    clean.run_id,
                    clean.case_id,
                    clean.trial_index,
                    clean.status,
                    clean.model_dump_json(),
                ),
            )

    def _run(self, row: sqlite3.Row) -> EvaluationRun:
        done = self.db.execute(
            "SELECT COUNT(*) FROM trials WHERE run_id=?", (row["run_id"],)
        ).fetchone()[0]
        data = dict(row)
        data["manifest"] = RunManifest.model_validate_json(data["manifest"])
        return EvaluationRun(**data, completed_trials=done)

    def delete_run(self, run_id: str) -> None:
        with self.transaction() as db:
            db.execute("DELETE FROM runs WHERE run_id=?", (run_id,))

    def get_run(self, run_id: str) -> EvaluationRun | None:
        with self.lock:
            row = self.db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            return self._run(row) if row else None

    def list_runs(self, limit: int = 100) -> list[EvaluationRun]:
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
            )
            return [self._run(r) for r in rows.fetchall()]

    def trials(self, run_id: str) -> list[TrialResult]:
        with self.lock:
            rows = self.db.execute(
                "SELECT body FROM trials WHERE run_id=? ORDER BY case_id, trial_index", (run_id,)
            )
            return [TrialResult.model_validate_json(r["body"]) for r in rows.fetchall()]

    def get_trial(self, run_id: str, trial_id: str) -> TrialResult | None:
        with self.lock:
            row = self.db.execute(
                "SELECT body FROM trials WHERE run_id=? AND trial_id=?", (run_id, trial_id)
            ).fetchone()
        return TrialResult.model_validate_json(row["body"]) if row else None

    def mark_interrupted(self) -> int:
        """Restart policy: unfinished runs become 'interrupted'; completed trials are kept."""
        with self.transaction() as db:
            return db.execute(
                "UPDATE runs SET state='interrupted', finished_at=? "
                "WHERE state IN ('pending','running')",
                (now(),),
            ).rowcount

    def backup(self, destination: str | Path) -> None:
        with self.lock:
            target = sqlite3.connect(str(destination))
            try:
                self.db.backup(target)
            finally:
                target.close()

    def close(self) -> None:
        self.db.close()
