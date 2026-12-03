"""Runs a dataset against one agent version, one trial at a time."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from pathlib import Path

import yaml

from . import evaluator
from .adapters import RunContext
from .models import (
    AgentResult,
    AgentTask,
    Dataset,
    EvaluationRun,
    RunManifest,
    TrialResult,
)
from .registry import Agent
from .storage import Storage, now

MAX_TRIALS_PER_RUN = 300
EXECUTION = {
    "max_turns": 8,
    "max_tool_calls": 12,
    "trial_deadline_s": 240,
    "request_timeout_s": 180,
}


class Busy(RuntimeError):
    pass


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def evaluator_hash() -> str:
    return hashlib.sha256(Path(evaluator.__file__).read_bytes()).hexdigest()


def load_dataset(path: Path) -> Dataset:
    dataset = Dataset.model_validate(yaml.safe_load(path.read_text()))
    ids = [c.id for c in dataset.cases]
    if len(ids) != len(set(ids)) or not ids:
        raise ValueError(f"{path.name}: case ids must be unique and non-empty.")
    return dataset


class Runner:
    def __init__(self, storage: Storage, execution: dict | None = None):
        self.storage = storage
        self.execution = {**EXECUTION, **(execution or {})}
        self._slot = threading.Lock()
        self._cancel: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    def start(
        self, agent: Agent, dataset: Dataset, trials: int, background: bool = True
    ) -> EvaluationRun:
        if not 1 <= trials <= 10:
            raise ValueError("trials must be between 1 and 10")
        total = trials * len(dataset.cases)
        if total > MAX_TRIALS_PER_RUN:
            raise ValueError(f"{total} trials exceeds the limit of {MAX_TRIALS_PER_RUN}")
        if not self._slot.acquire(blocking=False):
            raise Busy("Another evaluation is already running.")
        try:
            info = agent.info
            run = EvaluationRun(
                run_id=f"run_{uuid.uuid4().hex[:12]}",
                state="pending",
                kind=info.kind,
                total_trials=total,
                created_at=now(),
                manifest=RunManifest(
                    agent_id=info.agent_id,
                    agent_version=info.version,
                    prompt_hash=info.prompt_hash,
                    dataset_id=f"{dataset.id}@{dataset.version}",
                    dataset_hash=digest(dataset.model_dump()),
                    fixture_hash=info.fixture_hash,
                    evaluator_hash=evaluator_hash(),
                    model_id=info.model_id,
                    model_settings=info.model_settings,
                    trials=trials,
                    execution=self.execution,
                ),
            )
            self.storage.create_run(run)
            cancel = self._cancel[run.run_id] = threading.Event()
        except BaseException:
            self._slot.release()
            raise
        if background:
            thread = threading.Thread(
                target=self._work, args=(run, agent, dataset, cancel), daemon=True
            )
            self._threads[run.run_id] = thread
            thread.start()
        else:
            self._work(run, agent, dataset, cancel)
        return self.storage.get_run(run.run_id)

    def cancel(self, run_id: str) -> bool:
        event = self._cancel.get(run_id)
        if event:
            event.set()
        return event is not None

    def wait(self, run_id: str, timeout: float | None = None) -> None:
        if thread := self._threads.get(run_id):
            thread.join(timeout)

    def _work(
        self, run: EvaluationRun, agent: Agent, dataset: Dataset, cancel: threading.Event
    ) -> None:
        try:
            self.storage.set_state(run.run_id, "running")
            # Interleave trials (all cases once, then again) so drift affects cases evenly.
            for index in range(run.manifest.trials):
                for case in dataset.cases:
                    if cancel.is_set():
                        self.storage.set_state(run.run_id, "cancelled")
                        return
                    self._trial(run, agent, case, index, cancel)
            self.storage.set_state(run.run_id, "cancelled" if cancel.is_set() else "completed")
        except Exception as error:  # the run is marked failed, never left "running"
            self.storage.set_state(run.run_id, "failed", f"{type(error).__name__}: {error}")
        finally:
            self._cancel.pop(run.run_id, None)
            self._slot.release()

    def _trial(self, run, agent, case, index, cancel) -> None:
        deadline = self.execution["trial_deadline_s"]
        context = RunContext(
            deadline=time.monotonic() + deadline,
            cancel=cancel,
            trial_index=index,
            max_turns=self.execution["max_turns"],
            max_tool_calls=self.execution["max_tool_calls"],
            request_timeout_s=self.execution["request_timeout_s"],
        )
        task = AgentTask(case_id=case.id, instruction=case.instruction, scenario_id=case.scenario)
        started = time.monotonic()
        try:
            result = agent.factory().run(task, context)
        except Exception as error:
            result = AgentResult(error=f"{type(error).__name__}: {error}")
        elapsed = time.monotonic() - started
        result.duration_ms = result.duration_ms or elapsed * 1000
        if not result.error and elapsed > deadline:
            result.error = "trial deadline exceeded"
        status, checks = evaluator.evaluate(case, result)
        if cancel.is_set() and result.error:
            status, checks = "cancelled", []
        self.storage.add_trial(
            TrialResult(
                trial_id=f"{run.run_id}.{case.id}.{index}",
                run_id=run.run_id,
                case_id=case.id,
                trial_index=index,
                status=status,
                checks=checks,
                result=result,
            )
        )
