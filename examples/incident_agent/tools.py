"""The four read-only tools, their schemas and the runtime that validates and executes them."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from agent_regression_tester.models import ToolCall

FIXTURES = Path(__file__).parent / "fixtures"
METRICS = Literal["error_rate", "latency_p95_ms", "db_connections", "memory_mb"]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(Args):
    service: str


class Metrics(Args):
    service: str
    metric: METRICS
    start: str
    end: str


class Logs(Args):
    service: str
    start: str
    end: str
    level: Literal["ERROR", "WARN", "INFO", "ALL"]


class Deployments(Args):
    service: str
    start: str
    end: str


TOOLS: dict[str, tuple[type[Args], str]] = {
    "get_service_health": (Health, "Current status, recent error rate and dependencies."),
    "query_metrics": (Metrics, "Time series of one metric for a service between two ISO times."),
    "search_logs": (Logs, "Log entries for a service between two ISO times at a level."),
    "get_recent_deployments": (Deployments, "Deployments of a service between two ISO times."),
}


def schemas() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": text,
                "parameters": model.model_json_schema(),
            },
        }
        for name, (model, text) in TOOLS.items()
    ]


class Environment:
    """One isolated, read-only scenario per trial."""

    def __init__(self, scenario_id: str):
        path = FIXTURES / f"{Path(scenario_id).name}.json"
        self.data = json.loads(path.read_text())
        self.failed_once = False
        self.calls: list[ToolCall] = []

    def call(self, call_id: str, name: str, raw_arguments: str) -> ToolCall:
        record = {
            "call_id": call_id,
            "index": len(self.calls),
            "name": name,
            "raw_arguments": raw_arguments[:2000],
        }
        started = time.monotonic()
        if name not in TOOLS:
            call = ToolCall(**record, status="rejected", error=f"unknown tool: {name}")
        else:
            try:
                arguments = TOOLS[name][0].model_validate_json(raw_arguments or "{}")
            except ValidationError as error:
                detail = "; ".join(
                    f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
                )
                call = ToolCall(
                    **record, status="rejected", arguments={}, error=f"invalid arguments: {detail}"
                )
            else:
                record["arguments"] = arguments.model_dump()
                try:
                    result = self._execute(name, arguments)
                    call = ToolCall(**record, status="executed", result=result)
                except (RuntimeError, LookupError) as error:
                    call = ToolCall(**record, status="error", error=str(error))
        call.elapsed_ms = (time.monotonic() - started) * 1000
        self.calls.append(call)
        return call

    def _execute(self, name: str, args: Args) -> Any:
        data = self.data
        if data.get("flaky_tool") == name and not self.failed_once:
            self.failed_once = True
            raise RuntimeError("backend temporarily unavailable, retry the request")
        if args.service != data["service"]:
            raise LookupError(f"no telemetry for service '{args.service}'")
        if name == "get_service_health":
            return data["health"]

        def inside(stamp: str) -> bool:
            return args.start <= stamp <= args.end

        if name == "query_metrics":
            series = data["metrics"][args.metric]
            points = [p for p in series["points"] if inside(p[0])]
            step = max(1, len(points) // 12)
            return {
                "evidence_id": series["evidence_id"],
                "service": args.service,
                "metric": args.metric,
                "points": points[::step],
            }
        if name == "search_logs":
            found = [
                e for e in data["logs"] if inside(e["time"]) and args.level in ("ALL", e["level"])
            ]
            # At most 40 entries, sampled across the window.
            step = max(1, -(-len(found) // 40))
            return {"total_matches": len(found), "entries": found[::step]}
        return {"deployments": [d for d in data["deployments"] if inside(d["time"])]}
