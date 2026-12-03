# Agent Regression Tester

Regression testing for tool-calling AI agents. Run evaluations, compare versions and investigate
failures using recorded execution evidence.

[Live application](https://agent-regression-tester.onrender.com) · [Quickstart](#quickstart) ·
[Documentation](#documentation)

![Two prompt versions compared on 32 held-out cases: pass rates, the difference and its 95% interval](docs/media/compare.png)

## Overview

A new agent version can perform better on average while breaking individual behaviors. This tool
runs an agent against fixed cases, checks each trial with deterministic rules, compares two
versions case by case, and keeps the tool calls behind every result.

It does not work out which tool call *caused* a failure. It shows which checks failed and what the
agent actually did.

## Quickstart

**Hosted.** Open the [live application](https://agent-regression-tester.onrender.com) (free
hosting; the first request can take about a minute):

1. Press **Run evaluation**.
2. Choose `scripted-careful` and run again.
3. Press **Compare with scripted-basic**. In **Case by case**, click an improved case's
   **Baseline** percentage to see why it failed.

These two agents are **rule-based programs, not language models**, written to differ so you can try
the workflow. Visitor runs are rate limited and removed within an hour. The recorded real-model
experiment is listed separately and is read-only.

**Locally.** Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and Node 20.19+ or 22.

```bash
git clone https://github.com/rishi-swe/agent-regression-tester.git
cd agent-regression-tester
make setup
ART_ENABLE_SCRIPTED=1 make serve
```

Open http://127.0.0.1:8000. To load the recorded experiment:

```bash
uv run art import experiments/published/run-heldout-v1.json experiments/published/run-heldout-v2.json
```

To evaluate a real model, use an OpenAI-compatible endpoint that supports native tool calling
(this may cost money):

```bash
export ART_MODEL=<model> OPENAI_API_KEY=<key>   # or ART_MODEL_BASE_URL=<local url>
uv run art run --agent incident-v1 --dataset incident-smoke
```

Command line: `art run | compare | inspect | export | import | list | serve`.

## Core features

- **Evaluate.** Run an agent version on a dataset with 1 to 10 trials per case. Each trial is
  passed, failed, execution error, invalid or cancelled. Checks cover required and forbidden
  tools, arguments, tool success, the structured outcome and cited evidence.
- **Compare.** Per-case changes, tool calls, latency, tokens and a verdict with a 95% interval.
  Both runs must share the agent, model, model settings, cases, tool data, evaluator, trial count
  and limits. It compares a change such as a new prompt, not different models.
- **Investigate.** The task, the expectation, the agent's structured response, every check, and
  each recorded tool call with its arguments and result.

The evidence check tests whether cited record IDs were returned and meet the case's predefined
evidence requirements. It does not judge whether the explanation is true: an agent can cite the
right records and still reach the wrong conclusion.

## Architecture

![The web interface and command line share one runner, evaluator and SQLite store; public visitor runs use a separate temporary store](docs/media/architecture.png)

The engine (`src/agent_regression_tester`) calls an agent through one method,
`run(task, context) -> AgentResult`, so you can [connect your own](docs/adapters.md). The included
agent (`examples/incident_agent`) investigates synthetic service incidents with four read-only
tools.

## Experiment

Two prompts, one local model (Qwen2.5-7B-Instruct, 4-bit, through an OpenAI-compatible endpoint
with the OpenAI Python SDK), 32 held-out cases, 3 trials per case per version: 192 executions.

| | Original prompt | New prompt |
|---|---|---|
| Trials passed | 53/96 (55.2%) | 60/96 (62.5%) |
| Prompt tokens | 289,558 | 473,844 |

- Difference +7.3 percentage points, 95% case-bootstrap interval −4.2 to +20.8. **An improvement
  is not established.** The result meets the no-meaningful-regression rule set beforehand (5-point
  margin), which does not show the versions are equivalent.
- 5 cases improved, 2 regressed, 25 unchanged. The failed trials in both regressed cases answered
  `key_error`, which is outside the allowed root-cause labels, although the KeyError was in the
  synthetic logs.
- The new prompt used about 64% more prompt tokens. Monetary cost was not measured.
- Synthetic incidents; cases, checks and prompts by one author. **The new prompt had a
  simulator-specific advantage:** it names log messages the simulator writes.

Prompts, cases and evaluator were frozen before the held-out runs.
[Method and limitations](experiments/REPORT.md) · [tables](experiments/RESULTS.md) ·
[raw runs](experiments/published)

## Tests and CI/CD

```bash
make check
```

95 automated tests (83 Python, 5 frontend unit, 7 browser); 96% line coverage on the evaluator,
84% across the Python code. CI never calls a paid model.

GitHub Actions runs lint and tests, builds and smoke-tests the container, and checks that a
deliberately worse agent is blocked. Render is configured to deploy `main` after those checks pass.

To gate your own CI, `art compare` exits 1 on a meaningful regression or an invalid comparison.
It exits 0 for every other verdict, **including inconclusive**.

## Limitations

- The hosted site cannot run a language model.
- One process, one evaluation at a time, no user accounts or multi-tenant isolation.
- Rate limits are held in memory. They are not denial-of-service protection.
- Checks cover structure and citations, not every sentence the agent writes.
- A hung custom adapter cannot be forcibly stopped. Secret redaction is pattern-based.
- Cost is not estimated. Keeping history needs a persistent disk.

## Documentation

- [Connecting your agent](docs/adapters.md)
- [Architecture and decisions](docs/architecture.md)
- [Engineering guide](docs/engineering-guide.md)
- [Security](SECURITY.md)
- [Testing record](docs/testing.md)
- [90-second captioned walkthrough](docs/media/walkthrough.mp4) (optional)

## License

MIT. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
