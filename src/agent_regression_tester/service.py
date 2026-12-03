"""Operations shared by the CLI and the HTTP API, so there is one implementation."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from . import comparison, registry
from .models import ComparisonResult, Dataset, EvaluationRun
from .runner import load_dataset
from .storage import Storage


def database_path() -> Path:
    return Path(os.environ.get("ART_DB") or "data/art.db")


def datasets() -> dict[str, Dataset]:
    return dict(_load_datasets(registry.datasets_dir()))


# Dataset files are trusted and local; parsing them on every request is needless work.
@lru_cache(maxsize=4)
def _load_datasets(directory: Path) -> tuple[tuple[str, Dataset], ...]:
    found = (load_dataset(p) for p in sorted(directory.glob("*.yaml")))
    return tuple((d.id, d) for d in found)


def need_run(storage: Storage, run_id: str) -> EvaluationRun:
    run = storage.get_run(run_id)
    if run is None:
        raise LookupError(f"no run {run_id}")
    return run


def compare_runs(
    storage: Storage, baseline_id: str, candidate_id: str, candidate_storage: Storage | None = None
) -> ComparisonResult:
    other = candidate_storage or storage
    a, b = need_run(storage, baseline_id), need_run(other, candidate_id)
    return comparison.compare(a, storage.trials(a.run_id), b, other.trials(b.run_id))


def export_run(storage: Storage, run_id: str) -> dict:
    run = need_run(storage, run_id)
    trials = storage.trials(run_id)
    return {
        "format": "agent-regression-tester/run@1",
        "run": run.model_dump(),
        "summary": comparison.summarize(trials).model_dump(),
        "trials": [t.model_dump() for t in trials],
    }


def import_run(storage: Storage, bundle: dict) -> str:
    """Load a previously exported (already redacted) run, e.g. published experiment evidence."""
    from .models import TrialResult

    run = EvaluationRun.model_validate(bundle["run"])
    if storage.get_run(run.run_id):
        return run.run_id
    storage.create_run(run)
    for trial in bundle["trials"]:
        storage.add_trial(TrialResult.model_validate(trial))
    return run.run_id
