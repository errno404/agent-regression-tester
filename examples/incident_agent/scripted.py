"""A rule-based stand-in with no language model, for tests and for trying the UI offline.

Runs that use it are labelled "scripted" and are never real-model evidence.
"""

from __future__ import annotations

import json

from agent_regression_tester.adapters import RunContext
from agent_regression_tester.models import AgentResult, AgentTask

from .simulator import iso
from .tools import Environment

RULES = [
    ("connection pool exhausted", "db_connection_exhaustion"),
    ("timed out after", "dependency_timeout"),
    ("KeyError", "bad_deployment"),
    ("out of memory", "memory_leak"),
    ("certificate has expired", "certificate_expiry"),
    ("429 Too Many", "rate_limiting"),
]


class ScriptedAgent:
    def __init__(self, careful: bool):
        self.careful = careful  # the careful variant retries and checks deployments

    def run(self, task: AgentTask, context: RunContext) -> AgentResult:
        env = Environment(task.scenario_id)
        service = env.data["service"]
        window = {"service": service, "start": iso(0), "end": iso(60)}

        def call(name: str, arguments: dict):
            result = env.call(f"call-{len(env.calls)}", name, json.dumps(arguments))
            if result.status == "error" and self.careful:
                result = env.call(f"call-{len(env.calls)}", name, json.dumps(arguments))
            return result

        call("get_service_health", {"service": service})
        logs = call("search_logs", {**window, "level": "ERROR"})
        entries = logs.result["entries"] if logs.status == "executed" else []
        cause, cited = None, []
        for needle, name in RULES:
            cited = [e["evidence_id"] for e in entries if needle in e["message"]][:2]
            if cited:
                cause = name
                break
        if self.careful:
            deploys = call("get_recent_deployments", window)
            call("query_metrics", {**window, "metric": "memory_mb"})
            if cause == "bad_deployment" and deploys.status == "executed":
                cited += [d["evidence_id"] for d in deploys.result["deployments"]][-1:]
        return AgentResult(
            tool_calls=env.calls,
            model="scripted",
            model_turns=0,
            final_output={
                "status": "identified" if cause else "insufficient_evidence",
                "affected_service": service,
                "root_cause": cause,
                "evidence_ids": cited,
                "explanation": "Matched a log signature.",
            },
        )
