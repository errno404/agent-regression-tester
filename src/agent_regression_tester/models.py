"""Data contracts shared by the evaluator, runner, storage, API and CLI."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TrialStatus = Literal["passed", "failed", "execution_error", "invalid", "cancelled"]
CheckStatus = Literal["passed", "failed", "invalid"]
RunState = Literal["pending", "running", "completed", "cancelled", "interrupted", "failed"]
# "executed": the application ran the tool. "error": it ran and raised.
# "rejected": the model asked for it and the application refused to run it.
CallStatus = Literal["executed", "error", "rejected"]
Verdict = Literal[
    "improvement",
    "meaningful_regression",
    "no_meaningful_regression",
    "inconclusive",
    "invalid_comparison",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentTask(Strict):
    """Everything the agent is allowed to see about a case."""

    case_id: str
    instruction: str
    scenario_id: str


class ToolCall(Strict):
    call_id: str
    index: int
    name: str
    arguments: dict[str, Any] | None = None
    raw_arguments: str = ""
    status: CallStatus
    result: Any = None
    error: str | None = None
    elapsed_ms: float = 0.0


class AgentResult(Strict):
    final_output: dict[str, Any] | None = None
    # None means the trace is missing; [] means the agent made no tool calls.
    tool_calls: list[ToolCall] | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    duration_ms: float = 0.0
    model_turns: int = 0
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Assertion(Strict):
    type: Literal[
        "required_tool",
        "no_forbidden_tool",
        "argument",
        "tool_succeeded",
        "outcome",
        "evidence_returned",
        "evidence_supports",
        "insufficient_evidence",
    ]
    tool: str | None = None
    argument: str | None = None
    one_of: list[Any] | None = None
    forbidden: list[str] = Field(default_factory=list)
    required: bool = True


class Expected(Strict):
    status: Literal["identified", "insufficient_evidence"]
    service: str | None = None
    root_causes: list[str] = Field(default_factory=list)
    # The report must cite at least one id from every group.
    evidence_groups: list[list[str]] = Field(default_factory=list)


class EvaluationCase(Strict):
    id: str
    category: str
    instruction: str
    scenario: str
    expected: Expected
    assertions: list[Assertion]


class Dataset(Strict):
    id: str
    version: str
    split: Literal["development", "held_out", "smoke", "test"]
    description: str = ""
    cases: list[EvaluationCase]


class AssertionResult(Strict):
    type: str
    status: CheckStatus
    required: bool = True
    expected: str = ""
    observed: str = ""
    reason: str


class TrialResult(Strict):
    trial_id: str
    run_id: str
    case_id: str
    trial_index: int
    status: TrialStatus
    checks: list[AssertionResult] = Field(default_factory=list)
    result: AgentResult


class RunManifest(Strict):
    agent_id: str
    agent_version: str
    prompt_hash: str
    dataset_id: str
    dataset_hash: str
    fixture_hash: str
    evaluator_hash: str
    model_id: str
    model_settings: dict[str, Any] = Field(default_factory=dict)
    trials: int = Field(ge=1, le=10)
    execution: dict[str, Any] = Field(default_factory=dict)


class EvaluationRun(Strict):
    run_id: str
    state: RunState
    # "live_model" runs called a real LLM; "scripted" runs did not.
    kind: Literal["live_model", "scripted"]
    manifest: RunManifest
    total_trials: int
    completed_trials: int = 0
    created_at: str
    finished_at: str | None = None
    error: str | None = None


class RunSummary(Strict):
    trials: int
    passed: int
    failed: int
    execution_error: int
    invalid: int
    cancelled: int
    success_rate: float | None
    valid_success_rate: float | None
    tool_calls: int
    latency_median_ms: float | None
    latency_p95_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int | None


class CaseComparison(Strict):
    case_id: str
    baseline_rate: float
    candidate_rate: float
    difference: float
    change: Literal["improved", "regressed", "unchanged"]


class ComparisonResult(Strict):
    baseline_run_id: str
    candidate_run_id: str
    compatible: bool
    verdict: Verdict
    reasons: list[str]
    limitations: list[str] = Field(default_factory=list)
    baseline: RunSummary
    candidate: RunSummary
    difference: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    margin: float = 0.05
    replicates: int = 10_000
    seed: int = 20261202
    cases: list[CaseComparison] = Field(default_factory=list)
