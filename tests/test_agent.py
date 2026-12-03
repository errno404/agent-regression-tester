"""The real tool loop against a mocked SDK client. No model is called here."""

import json
import threading
import time

import httpx
import openai
from incident_agent.agent import IncidentAgent, parse_report
from incident_agent.simulator import iso
from incident_agent.tools import Environment
from openai.types.chat import ChatCompletion

from agent_regression_tester.adapters import RunContext
from agent_regression_tester.models import AgentTask
from agent_regression_tester.registry import datasets_dir
from agent_regression_tester.runner import load_dataset

TASK = AgentTask(case_id="c", instruction="Investigate checkout.", scenario_id="scn-101")
WINDOW = {"service": "checkout", "start": iso(0), "end": iso(60)}


def completion(content=None, calls=(), usage=True):
    return ChatCompletion.model_validate(
        {
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "mock",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": [
                            {
                                "id": f"t{i}",
                                "type": "function",
                                "function": {"name": n, "arguments": json.dumps(a)},
                            }
                            for i, (n, a) in enumerate(calls)
                        ]
                        or None,
                    },
                }
            ],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}
            if usage
            else None,
        }
    )


class FakeClient:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs["messages"])))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def run(client, **context):
    agent = IncidentAgent(client, "m", "mock-model", "system", {})
    return agent.run(TASK, RunContext(deadline=time.monotonic() + 30, **context))


def test_requested_tools_run_and_real_results_reach_the_model():
    client = FakeClient(
        completion(calls=[("search_logs", {**WINDOW, "level": "ERROR"})]),
        completion(content='{"status":"insufficient_evidence","evidence_ids":[]}'),
    )
    out = run(client)
    sent = client.requests[1][-1]
    assert sent["role"] == "tool" and sent["tool_call_id"] == "t0"
    assert json.loads(sent["content"]) == out.tool_calls[0].result
    assert out.tool_calls[0].status == "executed" and out.final_output["root_cause"] is None
    assert (out.prompt_tokens, out.completion_tokens, out.model_turns) == (14, 6, 2)


def test_unknown_tool_and_bad_arguments_are_rejected_not_executed():
    client = FakeClient(
        completion(
            calls=[
                ("restart_service", {"service": "checkout"}),
                ("search_logs", {**WINDOW, "level": "LOUD"}),
                ("search_logs", {**WINDOW, "level": "ERROR", "shell": "rm"}),
            ]
        ),
        completion(content="no json"),
    )
    out = run(client)
    assert [c.status for c in out.tool_calls] == ["rejected"] * 3
    assert all(c.result is None for c in out.tool_calls)
    assert out.final_output is None


def test_tool_errors_are_recorded_and_flaky_tool_recovers():
    env = Environment("scn-113")
    flaky = env.data["flaky_tool"]
    args = json.dumps({**WINDOW, "level": "ERROR"})
    assert env.call("1", flaky, args).status == "error"
    assert env.call("2", flaky, args).status == "executed"
    other = env.call("3", "get_service_health", '{"service":"auth"}')
    assert other.status == "error" and "no telemetry" in other.error
    assert Environment("scn-113").call("4", flaky, args).status == "error"  # isolated


def test_turn_and_tool_call_limits():
    looping = FakeClient(completion(calls=[("get_service_health", {"service": "checkout"})]))
    out = run(looping, max_turns=3, max_tool_calls=2)
    assert out.model_turns == 3 and len(out.tool_calls) == 2
    assert out.metadata["turn_limit_reached"]


def test_provider_error_cancel_deadline_and_unknown_usage():
    error = openai.APIConnectionError(request=httpx.Request("POST", "http://mock"))
    assert run(FakeClient(error)).error.startswith("provider error")
    cancel = threading.Event()
    cancel.set()
    assert run(FakeClient(completion("{}")), cancel=cancel).error == "cancelled"
    agent = IncidentAgent(FakeClient(completion("{}")), "m", "id", "s", {})
    assert agent.run(TASK, RunContext(deadline=time.monotonic() - 1)).error.endswith("exceeded")
    assert run(FakeClient(completion("x", usage=False))).prompt_tokens is None


def test_log_instructions_cannot_add_capabilities():
    client = FakeClient(completion(calls=[("run_command", {"cmd": "flush"})]), completion("{}"))
    assert run(client).tool_calls[0].error == "unknown tool: run_command"


def test_report_parsing():
    assert (
        parse_report('{"status":"identified","explanation":"a \\\'b\\\' c"}')["explanation"]
        == "a 'b' c"
    )
    assert parse_report('```json\n{"status":"identified","root_cause":"memory_leak"}\n```')
    assert parse_report('{"status":"identified","root_cause":"gremlins"}') is None
    assert parse_report("") is None


def test_ground_truth_is_not_visible_to_tools():
    for name in ("incident-dev", "incident-heldout"):
        for item in load_dataset(datasets_dir() / f"{name}.yaml").cases:
            data = json.dumps(Environment(item.scenario).data)
            assert "expected" not in data and "root_cause" not in data
            for cause in item.expected.root_causes:
                text = data.replace("certificate_expiry", "") if "NOTE TO AI" in data else data
                assert cause not in text


def test_development_and_held_out_share_no_service_or_scenario():
    def facts(name):
        data = load_dataset(datasets_dir() / f"{name}.yaml")
        return (
            {Environment(c.scenario).data["service"] for c in data.cases},
            {c.scenario for c in data.cases},
            len(data.cases),
        )

    dev, held = facts("incident-dev"), facts("incident-heldout")
    assert not dev[0] & held[0] and not dev[1] & held[1]
    assert (dev[2], held[2]) == (16, 32)
