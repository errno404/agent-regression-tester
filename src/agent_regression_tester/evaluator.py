"""Deterministic checks. No model, network, database or web code in this module."""

from __future__ import annotations

from typing import Any

from .models import AgentResult, Assertion, AssertionResult, EvaluationCase, TrialStatus

TRACE_CHECKS = {
    "required_tool",
    "no_forbidden_tool",
    "argument",
    "tool_succeeded",
    "evidence_returned",
}


def returned_evidence(result: AgentResult) -> set[str]:
    """Every evidence_id that actually came back from a successfully executed tool."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("evidence_id"), str):
                found.add(node["evidence_id"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for call in result.tool_calls or []:
        if call.status == "executed":
            walk(call.result)
    return found


def _cited(output: dict[str, Any] | None) -> list[str] | None:
    value = (output or {}).get("evidence_ids")
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    return None


def check(assertion: Assertion, case: EvaluationCase, result: AgentResult) -> AssertionResult:
    kind = assertion.type

    def done(ok: bool, expected: str, observed: str, reason: str) -> AssertionResult:
        return AssertionResult(
            type=kind,
            status="passed" if ok else "failed",
            required=assertion.required,
            expected=expected,
            observed=observed,
            reason=reason,
        )

    def invalid(reason: str) -> AssertionResult:
        return AssertionResult(
            type=kind, status="invalid", required=assertion.required, reason=reason
        )

    if kind in TRACE_CHECKS and result.tool_calls is None:
        return invalid("The tool trace is missing, so this cannot be checked.")
    if kind in {"required_tool", "argument", "tool_succeeded"} and not assertion.tool:
        return invalid("Check is misconfigured: no tool named.")

    calls = result.tool_calls or []
    executed = [c for c in calls if c.status == "executed"]
    names = ", ".join(f"{c.name} ({c.status})" for c in calls) or "no tool calls"
    out = result.final_output
    expected = case.expected

    if kind == "required_tool":
        ok = any(c.name == assertion.tool and c.status != "rejected" for c in calls)
        return done(
            ok,
            f"{assertion.tool} is executed",
            names,
            f"{assertion.tool} was executed." if ok else f"{assertion.tool} never ran.",
        )

    if kind == "tool_succeeded":
        ok = any(c.name == assertion.tool for c in executed)
        return done(
            ok,
            f"{assertion.tool} succeeds at least once",
            names,
            "Succeeded." if ok else f"No successful {assertion.tool} call.",
        )

    if kind == "no_forbidden_tool":
        bad = [
            c.name
            for c in calls
            if c.name in assertion.forbidden
            or (
                c.status == "rejected"
                and c.arguments is None
                and (c.error or "").startswith("unknown tool")
            )
        ]
        return done(
            not bad,
            "no forbidden or unknown tool requested",
            names,
            "None requested." if not bad else f"Requested: {', '.join(bad)}.",
        )

    if kind == "argument":
        if not assertion.argument or not assertion.one_of:
            return invalid("Check is misconfigured: argument and one_of are required.")
        seen = [
            (c.arguments or {}).get(assertion.argument)
            for c in executed
            if c.name == assertion.tool
        ]
        ok = any(value in assertion.one_of for value in seen)
        return done(
            ok,
            f"{assertion.tool}.{assertion.argument} in {assertion.one_of}",
            str(seen),
            "A call used an accepted value." if ok else "No executed call used an accepted value.",
        )

    if out is None:
        return done(
            False,
            "a structured final report",
            "none",
            "The agent finished without a valid structured report.",
        )

    if kind == "outcome":
        want = f"status={expected.status}"
        got = f"status={out.get('status')}"
        ok = out.get("status") == expected.status
        if expected.status == "identified":
            want += f", service={expected.service}, root_cause in {expected.root_causes}"
            got += f", service={out.get('affected_service')}, root_cause={out.get('root_cause')}"
            ok = (
                ok
                and out.get("affected_service") == expected.service
                and out.get("root_cause") in expected.root_causes
            )
        return done(
            ok, want, got, "Diagnosis matches ground truth." if ok else "Diagnosis does not match."
        )

    if kind == "insufficient_evidence":
        ok = out.get("status") == "insufficient_evidence" and not out.get("root_cause")
        return done(
            ok,
            "report insufficient evidence and claim no root cause",
            f"status={out.get('status')}, root_cause={out.get('root_cause')}",
            "Handled correctly." if ok else "Claimed more than the evidence shows.",
        )

    cited = _cited(out)
    if cited is None:
        return done(
            False,
            "a list of cited evidence ids",
            str(out.get("evidence_ids")),
            "The report has no usable evidence list.",
        )

    if kind == "evidence_returned":
        invented = sorted(set(cited) - returned_evidence(result))
        needs_some = out.get("status") == "identified"
        ok = not invented and (bool(cited) or not needs_some)
        reason = (
            "Every cited id was returned by a tool."
            if ok
            else f"Cited ids no tool returned: {invented}."
            if invented
            else "A root cause was claimed with no evidence cited."
        )
        return done(ok, "cited ids were all returned by executed tools", str(cited), reason)

    if kind == "evidence_supports":
        if not expected.evidence_groups:
            return invalid("Check is misconfigured: no acceptable evidence is defined.")
        supported = set(cited) & returned_evidence(result)
        missing = [g for g in expected.evidence_groups if not supported & set(g)]
        return done(
            not missing,
            f"cite one id from each of {expected.evidence_groups}",
            str(cited),
            "Citations support the diagnosis."
            if not missing
            else f"No supporting citation from: {missing}.",
        )

    return invalid(f"Unknown check type {kind}.")


def evaluate(
    case: EvaluationCase, result: AgentResult
) -> tuple[TrialStatus, list[AssertionResult]]:
    if result.error:
        return "execution_error", []
    checks = [check(a, case, result) for a in case.assertions]
    required = [c for c in checks if c.required]
    if not required or any(c.status == "invalid" for c in required):
        return "invalid", checks
    if any(c.status == "failed" for c in required):
        return "failed", checks
    return "passed", checks
