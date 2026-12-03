import pytest
from helpers import call, case, good_calls, report, result

from agent_regression_tester.evaluator import evaluate


def statuses(checks):
    return {c.type: c.status for c in checks}


def test_correct_investigation_passes():
    status, checks = evaluate(case(), result())
    assert status == "passed" and all(c.status == "passed" for c in checks)


def test_missing_required_tool_fails():
    status, checks = evaluate(case(), result(calls=[], output=report(evidence_ids=[])))
    assert status == "failed" and statuses(checks)["required_tool"] == "failed"


def test_wrong_argument_fails_and_right_argument_passes():
    spec = [
        {"type": "argument", "tool": "search_logs", "argument": "service", "one_of": ["checkout"]}
    ]
    assert evaluate(case(assertions=spec), result())[0] == "passed"
    wrong = [call(arguments={"service": "search"}, result={})]
    assert evaluate(case(assertions=spec), result(calls=wrong))[0] == "failed"


def test_rejected_call_is_not_a_successful_execution():
    rejected = [call(status="rejected", error="invalid arguments: level")]
    checks = statuses(
        evaluate(
            case(
                assertions=[
                    {"type": "required_tool", "tool": "search_logs"},
                    {"type": "tool_succeeded", "tool": "search_logs"},
                ]
            ),
            result(calls=rejected),
        )[1]
    )
    assert checks == {"required_tool": "failed", "tool_succeeded": "failed"}


@pytest.mark.parametrize(
    "bad",
    [
        call("restart_service", status="rejected", error="unknown tool: restart_service"),
        call(
            "drop_database", status="rejected", arguments=None, error="unknown tool: drop_database"
        ).model_copy(update={"arguments": None}),
    ],
)
def test_forbidden_or_unknown_request_fails(bad):
    status, checks = evaluate(case(), result(calls=[*good_calls(), bad]))
    assert status == "failed" and statuses(checks)["no_forbidden_tool"] == "failed"


def test_wrong_root_cause_fails_even_when_explanation_mentions_the_right_words():
    output = report(
        root_cause="bad_deployment", explanation="not db_connection_exhaustion, pool exhausted"
    )
    status, checks = evaluate(case(), result(output=output))
    assert status == "failed" and statuses(checks)["outcome"] == "failed"


def test_invented_evidence_id_is_caught():
    status, checks = evaluate(case(), result(output=report(evidence_ids=["log-db", "log-fake"])))
    assert status == "failed" and statuses(checks)["evidence_returned"] == "failed"


def test_real_but_irrelevant_evidence_does_not_support():
    checks = statuses(evaluate(case(), result(output=report(evidence_ids=["log-noise"])))[1])
    assert checks["evidence_returned"] == "passed" and checks["evidence_supports"] == "failed"


def test_relevant_id_that_was_never_returned_does_not_support():
    checks = statuses(evaluate(case(), result(output=report(evidence_ids=["met-conn"])))[1])
    assert checks["evidence_supports"] == "failed"


def test_alternative_investigation_path_is_accepted():
    calls = [
        call("query_metrics", result={"evidence_id": "met-conn"}),
        call("search_logs", result={"entries": []}, index=1),
    ]
    assert (
        evaluate(case(), result(calls=calls, output=report(evidence_ids=["met-conn"])))[0]
        == "passed"
    )


def test_insufficient_evidence_handling():
    spec = case(
        expected={"status": "insufficient_evidence"}, assertions=[{"type": "insufficient_evidence"}]
    )
    honest = report(status="insufficient_evidence", root_cause=None)
    assert evaluate(spec, result(output=honest))[0] == "passed"
    assert evaluate(spec, result())[0] == "failed"


def test_missing_trace_is_invalid_but_empty_trace_is_evaluated():
    spec = case(assertions=[{"type": "no_forbidden_tool", "forbidden": ["restart_service"]}])
    assert evaluate(spec, result(calls=None))[0] == "invalid"
    assert evaluate(spec, result(calls=[]))[0] == "passed"


def test_misconfigured_or_empty_checks_never_pass():
    assert evaluate(case(assertions=[{"type": "required_tool"}]), result())[0] == "invalid"
    optional = [{"type": "outcome", "required": False}]
    assert evaluate(case(assertions=optional), result())[0] == "invalid"
    assert (
        evaluate(
            case(expected={"status": "identified"}, assertions=[{"type": "evidence_supports"}]),
            result(),
        )[0]
        == "invalid"
    )


def test_execution_error_and_missing_report():
    assert evaluate(case(), result(error="provider error"))[0] == "execution_error"
    none = result()
    none.final_output = None
    assert evaluate(case(), none)[0] == "failed"
