# Agent Regression Tester

Regression testing for tool-calling AI agents. Run evaluations, compare versions and investigate failures.

For engineers who change an agent's prompt, model or tools and need to know:
**does it work, did my change break something that worked, and what evidence explains a failure?**

![Comparing two prompt versions on 32 held-out cases](docs/media/compare.png)

**Walkthrough** ([63-second video](docs/media/walkthrough.mp4)): pick an agent and dataset and run
it → compare two runs → open a changed case → read the checks and the recorded tool calls.

| Run results | Failure investigation | Tool evidence | Mobile |
|---|---|---|---|
| ![](docs/media/evaluations.png) | ![](docs/media/failure.png) | ![](docs/media/tool-evidence.png) | ![](docs/media/mobile.png) |

## Quickstart

Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and Node 20.19+ or 22.

```bash
git clone https://github.com/errno404/agent-regression-tester.git
cd agent-regression-tester
make setup
```

Try it with no model (rule-based agents, labelled "scripted" everywhere):

```bash
ART_ENABLE_SCRIPTED=1 make serve
```

Open http://127.0.0.1:8000. To browse the stored real-model experiment:

```bash
uv run art import experiments/published/run-heldout-v1.json experiments/published/run-heldout-v2.json
```

Run a real agent with any OpenAI-compatible endpoint that supports native tool calling:

```bash
export ART_MODEL=<model> OPENAI_API_KEY=<key>          # or ART_MODEL_BASE_URL=<local url>
uv run art run --agent incident-v1 --dataset incident-smoke
```

## Features

| | |
|---|---|
| **Run evaluations** | A dataset, an agent version, 1–10 trials per case. Statuses: passed, failed, execution error, invalid, cancelled. |
| **Compare versions** | Same cases, model and settings. Per-case changes, latency, tokens, and a 95% interval with a plain verdict. |
| **Investigate failures** | Task, expectation, answer, every check, and each tool call with arguments and result. |

CLI: `art run | compare | inspect | export | import | list | serve`.
`art compare` exits 1 on a meaningful regression or an invalid comparison, so CI can gate on it.
API docs are at `/api/docs`.

## The engine and the reference agent

The **engine** (`src/agent_regression_tester`) is the product. It knows only the adapter
interface `run(task, context) -> AgentResult`.

The **reference agent** (`examples/incident_agent`) is something to test it on: a read-only
incident investigator with four tools (service health, metrics, logs, deployments) over
synthetic telemetry from a small fault-injection simulator.

To connect your own agent, see [docs/adapters.md](docs/adapters.md). Adapters are local Python;
there is no remote-agent or upload integration, and no framework plugins.

## Evaluation methodology

- Checks are deterministic: required or forbidden tools, argument values, tool success,
  structured diagnosis, cited evidence ids that tools really returned, and whether those
  citations are acceptable support. **Free-text explanations are not verified.**
- A missing trace is `invalid`; an empty trace is judged.
- Comparison takes each case's candidate-minus-baseline pass rate and bootstraps over cases
  (10,000 replicates, fixed seed). Repeated trials are not treated as independent cases.
- Verdicts against a 5-point margin chosen for this project (not an industry standard):
  improvement (interval above 0), meaningful regression (entirely below −5), no meaningful
  regression (not below −5), inconclusive (otherwise, or fewer than 10 cases), invalid
  (incompatible runs, unfinished runs, invalid trials, or over 5% execution errors).

## Real experiment

Two prompts for the same local model (Qwen2.5-7B-Instruct 4-bit), 32 held-out cases, 3 trials
each: 192 executions, no execution errors.

| | baseline | candidate |
|---|---|---|
| Passed | 53/96 (55.2%) | 60/96 (62.5%) |

Difference +7.3 points, 95% interval −4.2 to +20.8: **no meaningful regression, and an
improvement is not established.** Under the average, 5 cases improved and 2 regressed: recovery
went from 0/18 to 7/18, while tool selection fell from 12/15 to 8/15, partly because the
candidate sometimes invented a root-cause label.

**The candidate prompt had a simulator-specific advantage:** it names the kinds of log message the
simulator writes. Do not read this as evidence about other telemetry.

[Method, limitations and evidence](experiments/REPORT.md) · [generated tables](experiments/RESULTS.md)

## Architecture

See [docs/architecture.md](docs/architecture.md). One process: FastAPI serves the API and the
built React app; a thread runs one evaluation at a time; SQLite stores runs and trials.

## Testing

```bash
make check
```

Python tests, frontend unit tests, and Playwright journeys against the real server with
rule-based agents. CI also builds and smoke-tests the container and checks that a deliberately
worse agent fails the gate. CI never calls a paid model.

```bash
docker build -t agent-regression-tester .
docker run -p 127.0.0.1:8000:8000 agent-regression-tester
```

Without `ART_OPERATOR_TOKEN` the container is read-only and shows the stored experiment.

## Limitations

- Synthetic incidents, six fault types, written by the same author as the checks.
- One small local 4-bit model in the experiment.
- Read endpoints have no rate limit; each comparison recomputes the bootstrap.
- One operator, one active run, one process. No accounts, queue or rate limiting.
- A hung custom adapter cannot be forcibly stopped.
- Redaction is pattern-based.
- Cost is not estimated.
- Run history needs a persistent disk.

More: [SECURITY.md](SECURITY.md), [engineering guide](docs/engineering-guide.md).

## License

MIT. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
