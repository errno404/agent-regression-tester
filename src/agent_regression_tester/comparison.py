"""Paired, case-clustered comparison of two runs.

Decision rules (d = candidate minus baseline pass rate, [low, high] = 95% interval):
  invalid_comparison        manifests differ, a run is not completed, any invalid or
                            cancelled trial, unmatched trials, or >5% execution errors
  inconclusive              fewer than 10 matched cases
  improvement               low > 0
  meaningful_regression     high < -margin
  no_meaningful_regression  low >= -margin
  inconclusive              anything else
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict

from .models import (
    CaseComparison,
    ComparisonResult,
    EvaluationRun,
    RunSummary,
    TrialResult,
    Verdict,
)

MUST_MATCH = (
    "agent_id",
    "dataset_id",
    "dataset_hash",
    "fixture_hash",
    "evaluator_hash",
    "model_id",
    "model_settings",
    "trials",
    "execution",
)
MAX_ERROR_SHARE = 0.05
MIN_CASES = 10


def summarize(trials: list[TrialResult]) -> RunSummary:
    count = {
        s: sum(t.status == s for t in trials)
        for s in ("passed", "failed", "execution_error", "invalid", "cancelled")
    }
    n = len(trials)
    valid = count["passed"] + count["failed"]
    times = sorted(t.result.duration_ms for t in trials if t.status in ("passed", "failed"))

    def total(field: str) -> int | None:
        values = [getattr(t.result, field) for t in trials]
        # Unknown usage stays unknown: one missing value makes the total unknown.
        return None if not values or any(v is None for v in values) else sum(values)

    return RunSummary(
        trials=n,
        **count,
        success_rate=count["passed"] / n if n else None,
        valid_success_rate=count["passed"] / valid if valid else None,
        tool_calls=sum(len(t.result.tool_calls or []) for t in trials),
        latency_median_ms=statistics.median(times) if times else None,
        # p95 is not meaningful below 20 observations.
        latency_p95_ms=times[-(-95 * len(times) // 100) - 1] if len(times) >= 20 else None,
        prompt_tokens=total("prompt_tokens"),
        completion_tokens=total("completion_tokens"),
    )


def bootstrap_interval(diffs: list[float], replicates: int, seed: int) -> tuple[float, float]:
    """Percentile interval of the mean, resampling whole cases with replacement."""
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(replicates))
    return means[int(0.025 * replicates)], means[int(0.975 * replicates) - 1]


def decide(low: float, high: float, margin: float) -> Verdict:
    eps = 1e-12
    if low > eps:
        return "improvement"
    if high < -margin - eps:
        return "meaningful_regression"
    if low >= -margin - eps:
        return "no_meaningful_regression"
    return "inconclusive"


def _by_case(trials: list[TrialResult]) -> dict[str, list[TrialResult]]:
    grouped: dict[str, list[TrialResult]] = defaultdict(list)
    for trial in trials:
        grouped[trial.case_id].append(trial)
    return grouped


def compare(
    baseline: EvaluationRun,
    baseline_trials: list[TrialResult],
    candidate: EvaluationRun,
    candidate_trials: list[TrialResult],
    margin: float = 0.05,
    replicates: int = 10_000,
    seed: int = 20261202,
) -> ComparisonResult:
    base = ComparisonResult(
        baseline_run_id=baseline.run_id,
        candidate_run_id=candidate.run_id,
        compatible=True,
        verdict="invalid_comparison",
        reasons=[],
        baseline=summarize(baseline_trials),
        candidate=summarize(candidate_trials),
        margin=margin,
        replicates=replicates,
        seed=seed,
    )
    a, b = baseline.manifest.model_dump(), candidate.manifest.model_dump()
    mismatched = [k for k in MUST_MATCH if a[k] != b[k]]
    if mismatched or baseline.kind != candidate.kind:
        base.compatible = False
        base.reasons.append(
            "Runs are not comparable; these differ: " + ", ".join(mismatched or ["run kind"])
        )
        return base

    left, right = _by_case(baseline_trials), _by_case(candidate_trials)
    for label, run, summary in (
        ("Baseline", baseline, base.baseline),
        ("Candidate", candidate, base.candidate),
    ):
        if run.state != "completed" or run.completed_trials != run.total_trials:
            base.reasons.append(f"{label} run is {run.state}, not completed.")
        if summary.invalid or summary.cancelled:
            base.reasons.append(f"{label} has invalid or cancelled trials.")
        if summary.trials and summary.execution_error / summary.trials > MAX_ERROR_SHARE:
            base.reasons.append(f"{label} has more than 5% execution errors.")
    expected = baseline.manifest.trials
    if set(left) != set(right) or any(
        len(group) != expected for group in [*left.values(), *right.values()]
    ):
        base.reasons.append("Cases or trial counts do not match one to one.")
    if base.reasons or not left:
        base.reasons = base.reasons or ["There are no trials to compare."]
        return base

    def rate(group: list[TrialResult]) -> float:
        return sum(t.status == "passed" for t in group) / len(group)

    for case_id in sorted(left):
        before, after = rate(left[case_id]), rate(right[case_id])
        base.cases.append(
            CaseComparison(
                case_id=case_id,
                baseline_rate=before,
                candidate_rate=after,
                difference=after - before,
                change="improved"
                if after > before
                else "regressed"
                if after < before
                else "unchanged",
            )
        )

    diffs = [c.difference for c in base.cases]
    base.difference = sum(diffs) / len(diffs)
    base.ci_low, base.ci_high = bootstrap_interval(diffs, replicates, seed)

    if len(diffs) < MIN_CASES:
        base.verdict = "inconclusive"
        base.reasons.append(f"Only {len(diffs)} matched cases; at least {MIN_CASES} are needed.")
    else:
        base.verdict = decide(base.ci_low, base.ci_high, margin)
        base.reasons.append(
            f"95% interval {base.ci_low * 100:+.1f} to {base.ci_high * 100:+.1f} points "
            f"against a {margin * 100:.0f}-point margin."
        )
    if len(diffs) < 30:
        base.limitations.append("Small sample: fewer than 30 matched cases.")
    if all(d == 0 for d in diffs):
        base.limitations.append(
            "No case changed. The zero-width interval does not show the versions are equivalent."
        )
    if min(base.baseline.success_rate or 0, base.candidate.success_rate or 0) >= 0.95:
        base.limitations.append(
            "Ceiling effect: both versions pass almost everything, so differences are hard to see."
        )
    return base
