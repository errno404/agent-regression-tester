"""The tool-calling loop, using native function calling through the OpenAI Python SDK."""

from __future__ import annotations

import json
import re
import time
from typing import Literal

import openai
from pydantic import BaseModel, ValidationError

from agent_regression_tester.adapters import RunContext
from agent_regression_tester.models import AgentResult, AgentTask

from .tools import Environment, schemas


class Report(BaseModel):
    status: Literal["identified", "insufficient_evidence"]
    affected_service: str | None = None
    root_cause: (
        Literal[
            "db_connection_exhaustion",
            "dependency_timeout",
            "bad_deployment",
            "memory_leak",
            "certificate_expiry",
            "rate_limiting",
        ]
        | None
    ) = None
    evidence_ids: list[str] = []
    explanation: str = ""


def parse_report(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None
    try:
        # Some models escape apostrophes (\\'), which JSON does not allow.
        text = match.group(0).replace("\\'", "'")
        return Report.model_validate_json(text).model_dump()
    except ValidationError:
        return None


class IncidentAgent:
    def __init__(
        self, client: openai.OpenAI, model: str, model_id: str, system_prompt: str, settings: dict
    ):
        self.client, self.model, self.model_id = client, model, model_id
        self.system_prompt, self.settings = system_prompt, settings

    def run(self, task: AgentTask, context: RunContext) -> AgentResult:
        env = Environment(task.scenario_id)
        messages: list[dict] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task.instruction},
        ]
        usage: list[tuple[int, int] | None] = []
        output, error, text, turns = None, None, "", 0
        started = time.monotonic()
        try:
            while turns < context.max_turns:
                if context.cancel.is_set():
                    error = "cancelled"
                    break
                if context.remaining() <= 0:
                    error = "trial deadline exceeded"
                    break
                turns += 1
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=schemas(),
                    timeout=min(context.request_timeout_s, max(context.remaining(), 1)),
                    **self.settings,
                )
                reported = response.usage
                usage.append(
                    (reported.prompt_tokens, reported.completion_tokens) if reported else None
                )
                message = response.choices[0].message
                text = message.content or ""
                if not message.tool_calls:
                    output = parse_report(text)
                    break
                messages.append(
                    {
                        "role": "assistant",
                        "content": text,
                        "tool_calls": [c.model_dump() for c in message.tool_calls],
                    }
                )
                for request in message.tool_calls:
                    if len(env.calls) >= context.max_tool_calls:
                        reply = {"error": "tool call limit reached; give your final report"}
                    else:
                        call = env.call(
                            request.id, request.function.name, request.function.arguments
                        )
                        reply = call.result if call.status == "executed" else {"error": call.error}
                    messages.append(
                        {"role": "tool", "tool_call_id": request.id, "content": json.dumps(reply)}
                    )
        except openai.OpenAIError as failure:
            # The SDK already retried transient errors a bounded number of times.
            error = f"provider error: {type(failure).__name__}: {str(failure)[:300]}"
        known = bool(usage) and all(usage)
        return AgentResult(
            final_output=output,
            tool_calls=env.calls,
            model=self.model_id,
            error=error,
            model_turns=turns,
            duration_ms=(time.monotonic() - started) * 1000,
            prompt_tokens=sum(u[0] for u in usage) if known else None,
            completion_tokens=sum(u[1] for u in usage) if known else None,
            metadata={
                "final_text": text[:2000],
                "turn_limit_reached": turns >= context.max_turns and output is None,
            },
        )
