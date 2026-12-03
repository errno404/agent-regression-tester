import itertools
import statistics

import pytest
from helpers import run_with

from agent_regression_tester.comparison import bootstrap_interval, compare, decide, summarize

P, F = "passed", "failed"


def cases(pattern: list[str], trials: int = 1):
    return {f"c{i:02d}": [s] * trials for i, s in enumerate(pattern)}


def verdict(before, after, **candidate_over):
    a, at = run_with(before, "a")
    b, bt = run_with(after, "b", **candidate_over)
    return compare(a, at, b, bt)


def test_identical_outcomes_are_flagged_not_called_equivalent():
    out = verdict(cases([P] * 30), cases([P] * 30))
    assert out.verdict == "no_meaningful_regression" and out.difference == 0
    assert any("do not" in x or "does not show" in x for x in out.limitations)
    assert any("Ceiling" in x for x in out.limitations)


def test_improvement_regression_and_mixed():
    assert verdict(cases([F] * 20), cases([P] * 20)).verdict == "improvement"
    assert verdict(cases([P] * 20), cases([F] * 20)).verdict == "meaningful_regression"
    mixed = verdict(cases([P, F] * 10), cases([F, P] * 10))
    assert mixed.verdict == "inconclusive" and mixed.difference == 0
    assert [c.change for c in mixed.cases[:2]] == ["regressed", "improved"]


def test_small_samples_are_inconclusive():
    assert verdict(cases([F] * 5), cases([P] * 5)).verdict == "inconclusive"


def test_repeated_trials_are_clustered_by_case():
    one = verdict(cases([F, F, F, F, P, P, P, P, P, P]), cases([P] * 10))
    three = verdict(cases([F, F, F, F, P, P, P, P, P, P], 3), cases([P] * 10, 3))
    assert (one.ci_low, one.ci_high) == (three.ci_low, three.ci_high)
    assert len(three.cases) == 10


@pytest.mark.parametrize(
    "over",
    [
        {"dataset_hash": "x"},
        {"model_id": "other"},
        {"model_settings": {"temperature": 0.9}},
        {"evaluator_hash": "x"},
        {"fixture_hash": "x"},
    ],
)
def test_manifest_mismatch_is_not_comparable(over):
    out = verdict(cases([P] * 12), cases([P] * 12), **over)
    assert not out.compatible and out.verdict == "invalid_comparison" and out.difference is None


def test_prompt_and_version_may_differ():
    assert verdict(
        cases([P] * 12), cases([P] * 12), prompt_hash="p2", agent_version="v2"
    ).compatible


@pytest.mark.parametrize("status", ["invalid", "cancelled"])
def test_invalid_or_cancelled_trials_block_a_verdict(status):
    assert verdict(cases([P] * 12), cases([P] * 11 + [status])).verdict == "invalid_comparison"


def test_incomplete_run_blocks_a_verdict():
    assert (
        verdict(cases([P] * 12), cases([P] * 12), state="interrupted").verdict
        == "invalid_comparison"
    )


def test_execution_error_threshold():
    base = cases([P] * 40)
    assert verdict(base, cases([P] * 38 + ["execution_error"] * 2)).verdict != "invalid_comparison"
    assert verdict(base, cases([P] * 37 + ["execution_error"] * 3)).verdict == "invalid_comparison"


@pytest.mark.parametrize(
    ("low", "high", "expected"),
    [
        (0.01, 0.2, "improvement"),
        (0.0, 0.2, "no_meaningful_regression"),
        (-0.05, 0.1, "no_meaningful_regression"),
        (-0.0501, 0.1, "inconclusive"),
        (-0.2, -0.05, "inconclusive"),
        (-0.2, -0.0501, "meaningful_regression"),
    ],
)
def test_exact_threshold_boundaries(low, high, expected):
    assert decide(low, high, 0.05) == expected


def test_bootstrap_is_deterministic_and_matches_exhaustive_enumeration():
    diffs = [1.0, 0.0, 0.0, -1.0, 1.0]
    assert bootstrap_interval(diffs, 10_000, 7) == bootstrap_interval(diffs, 10_000, 7)
    # Independent check: enumerate all 5**5 equally likely resamples.
    exact = sorted(statistics.fmean(s) for s in itertools.product(diffs, repeat=5))
    low, high = bootstrap_interval(diffs, 100_000, 7)
    assert low == pytest.approx(exact[int(0.025 * len(exact))], abs=0.2)
    assert high == pytest.approx(exact[int(0.975 * len(exact))], abs=0.2)


def test_summary_keeps_unknown_usage_unknown():
    _, trials = run_with(cases([P, F]))
    assert summarize(trials).prompt_tokens == 20
    trials[0].result.prompt_tokens = None
    summary = summarize(trials)
    assert summary.prompt_tokens is None and summary.success_rate == 0.5
    assert summary.latency_p95_ms is None  # too few observations
