# Connecting your own agent

The engine knows one thing about an agent: it has `run(task, context) -> AgentResult`
(`src/agent_regression_tester/adapters/__init__.py`). The interface is synchronous.

```python
from agent_regression_tester import registry
from agent_regression_tester.adapters import AgentInfo, RunContext
from agent_regression_tester.cli import main
from agent_regression_tester.models import AgentResult, AgentTask


class MyAgent:
    def run(self, task: AgentTask, context: RunContext) -> AgentResult:
        # Call your model and tools. Record every tool request as a ToolCall,
        # with status "executed", "error" or "rejected". Respect context.deadline,
        # context.cancel, context.max_turns and context.max_tool_calls.
        return AgentResult(final_output={...}, tool_calls=[...], model="my-model")


info = AgentInfo(agent_id="mine", version="v1", kind="live_model", model_id="my-model",
                 model_settings={}, prompt_hash="<sha256 of your prompt>",
                 fixture_hash="<hash of your tool environment>")
registry.register("mine-v1", registry.Agent(info, MyAgent))

raise SystemExit(main())  # `python my_art.py run --agent mine-v1 --dataset my-set`
```

Datasets are YAML files matching the `Dataset` model; point `ART_DATASETS_DIR` at your folder.

Rules to keep results honest:

- `tool_calls=None` means "no trace" and makes trace checks `invalid`; `[]` means "no calls".
- Leave token counts `None` if your provider does not report them.
- Set `error` when the agent could not finish; it becomes `execution_error`, not `failed`.
- The runner cannot forcibly stop a hung adapter; enforce timeouts inside it.

The built-in checks are written for reports shaped like the incident agent's
(`status`, `affected_service`, `root_cause`, `evidence_ids`). `required_tool`,
`no_forbidden_tool`, `argument` and `tool_succeeded` work with any tool-calling agent.
Adapters are local Python code you trust. The web interface cannot upload code or URLs.
