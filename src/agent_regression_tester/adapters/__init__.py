"""The agent adapter contract and the registry of trusted local adapters.

To connect your own agent, implement AgentAdapter and add a factory to the registry
in agent_regression_tester/registry.py (or call register() from your own entry point).
Adapters are local Python code you trust; nothing can be uploaded through the API.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Protocol

from ..models import AgentResult, AgentTask


@dataclass
class RunContext:
    deadline: float  # time.monotonic() value
    cancel: threading.Event = field(default_factory=threading.Event)
    max_turns: int = 8
    max_tool_calls: int = 12
    request_timeout_s: float = 60.0
    trial_index: int = 0

    def remaining(self) -> float:
        return self.deadline - time.monotonic()


class AgentAdapter(Protocol):
    def run(self, task: AgentTask, context: RunContext) -> AgentResult: ...


@dataclass
class AgentInfo:
    agent_id: str
    version: str
    kind: str  # "live_model" or "scripted"
    model_id: str
    model_settings: dict
    prompt_hash: str
    fixture_hash: str
    description: str = ""
