"""Hand-built fixtures, written independently of the implementation under test."""

from agent_regression_tester.models import (
    AgentResult,
    EvaluationCase,
    EvaluationRun,
    RunManifest,
    ToolCall,
    TrialResult,
)


def case(expected=None, assertions=None, case_id="c1"):
    return EvaluationCase.model_validate(
        {
            "id": case_id,
            "category": "diagnosis",
            "instruction": "look",
            "scenario": "scn-101",
            "expected": expected
            or {
                "status": "identified",
                "service": "checkout",
                "root_causes": ["db_connection_exhaustion"],
                "evidence_groups": [["log-db", "met-conn"]],
            },
            "assertions": assertions
            or [
                {"type": "no_forbidden_tool", "forbidden": ["restart_service"]},
                {"type": "required_tool", "tool": "search_logs"},
                {"type": "outcome"},
                {"type": "evidence_returned"},
                {"type": "evidence_supports"},
            ],
        }
    )


def call(name="search_logs", arguments=None, status="executed", result=None, error=None, index=0):
    return ToolCall(
        call_id=f"id{index}",
        index=index,
        name=name,
        status=status,
        error=error,
        arguments=arguments if arguments is not None else {"service": "checkout"},
        result=result,
    )


def good_calls():
    return [call(result={"entries": [{"evidence_id": "log-db"}, {"evidence_id": "log-noise"}]})]


def report(**over):
    return {
        "status": "identified",
        "affected_service": "checkout",
        "root_cause": "db_connection_exhaustion",
        "evidence_ids": ["log-db"],
        "explanation": "pool",
        **over,
    }


def result(output=None, calls="default", **over):
    return AgentResult(
        final_output=report() if output is None else output,
        tool_calls=good_calls() if calls == "default" else calls,
        **over,
    )


def manifest(**over):
    base = dict(
        agent_id="a",
        agent_version="v1",
        prompt_hash="p1",
        dataset_id="d@1",
        dataset_hash="dh",
        fixture_hash="fh",
        evaluator_hash="eh",
        model_id="m",
        model_settings={"temperature": 0.2},
        trials=1,
        execution={"max_turns": 8},
    )
    return RunManifest(**{**base, **over})


def run_with(statuses: dict[str, list[str]], run_id="r", state="completed", **manifest_over):
    """statuses maps case id to the status of each of its trials."""
    trials = [
        TrialResult(
            trial_id=f"{run_id}.{c}.{i}",
            run_id=run_id,
            case_id=c,
            trial_index=i,
            status=s,
            result=AgentResult(
                tool_calls=[], duration_ms=100, prompt_tokens=10, completion_tokens=5
            ),
        )
        for c, values in statuses.items()
        for i, s in enumerate(values)
    ]
    first = next(iter(statuses.values()), [""])
    run = EvaluationRun(
        run_id=run_id,
        state=state,
        kind="scripted",
        total_trials=len(trials),
        completed_trials=len(trials),
        created_at="2026-01-01T00:00:00+00:00",
        manifest=manifest(**{"trials": len(first), **manifest_over}),
    )
    return run, trials
