# Agent Regression Tester

You changed your agent's prompt, model or tools. **Did it break something that used to work?**

Agent Regression Tester runs a tool-calling agent against a fixed set of cases, compares two
versions case by case, and shows the recorded tool calls behind every failure.

![Two prompt versions compared on 32 held-out cases: a verdict, a 95% interval and per-version metrics](docs/media/compare.png)

*The recorded experiment: two prompts for one local language model. The new prompt passed more
trials, but the interval includes zero, so the tool does not call it an improvement.*

**Try it:** https://agent-regression-tester.onrender.com (free hosting; the first request can take
about a minute) · **Watch:** [90-second captioned walkthrough](docs/media/walkthrough.mp4)

## Why it matters

An agent can sound right while calling the wrong tool, inventing evidence or giving up after one
error. A single overall score hides which cases changed, and a few points of difference can be
noise. This tool checks behaviour with fixed rules, compares the same cases side by side, and
says when the data cannot support a conclusion.

## Two kinds of run

| | Rule-based run | Real LLM run |
|---|---|---|
| What answers | Two hand-written programs, **no language model** | A language model with native tool calling |
| On the hosted site | Anyone can start one; temporary | Recorded results only; read-only |
| What it shows | How the workflow works | What actually happened in the experiment |

The two rule-based agents are written to differ (one retries and checks deployments, one does
not), so their comparison demonstrates the tool. It is not a finding about AI.

## The three features

**1. Run evaluations.** Pick an agent version, a dataset and a number of trials. Each trial ends
as passed, failed, execution error, invalid or cancelled.

![A rule-based evaluation: 16 trials with outcomes and the first reason each failed trial did not pass](docs/media/evaluations.png)

**2. Compare versions.** Same cases, model and settings. You get per-case changes, tool calls,
latency, tokens, and a verdict with a 95% interval (top screenshot). Below it, every case:

![Case by case: 2 regressed and 5 improved cases of the real experiment, with each version's pass rate](docs/media/compare-cases.png)

**3. Investigate failures.** The task, what was expected, what the agent answered, every check,
and each tool call with its arguments and result.

![A failed trial from the real experiment: why it failed, the task, and the expected and actual answers](docs/media/failure.png)

Further down the same page are the checks and the recorded tool calls:

![The checks of that trial and one recorded search_logs call with its arguments and result](docs/media/tool-evidence.png)

Note that "evidence supports" passes here although the diagnosis is wrong. It compares the cited
ids with the evidence for the **correct** cause: this agent found the right log lines and drew the
wrong conclusion from them.

## Try the hosted site in two minutes

1. Press **Run evaluation** (the defaults are filled in).
2. Choose `scripted-careful` and run again.
3. Press **Compare with scripted-basic**. In the **Case by case** table, click an improved case's
   percentage in the **Baseline** column to see why it failed.

Visitor runs are shared with other visitors, limited to 10 per 10 minutes per client, and removed
within an hour. They are stored apart from the experiment, which cannot be changed.

## Quickstart

Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and Node 20.19+ or 22.

```bash
git clone https://github.com/errno404/agent-regression-tester.git
cd agent-regression-tester
make setup
```

Start it with the rule-based agents (no key needed):

```bash
ART_ENABLE_SCRIPTED=1 make serve
```

Open http://127.0.0.1:8000. To load the recorded experiment into your local database:

```bash
uv run art import experiments/published/run-heldout-v1.json experiments/published/run-heldout-v2.json
```

To evaluate a real model, use any OpenAI-compatible endpoint that supports native tool calling:

```bash
export ART_MODEL=<model> OPENAI_API_KEY=<key>   # or ART_MODEL_BASE_URL=<local url>
uv run art run --agent incident-v1 --dataset incident-smoke
```

This calls your model and may cost money.

Command line: `art run | compare | inspect | export | import | list | serve`. `art compare` exits
1 on a meaningful regression or an invalid comparison, so CI can block those. It exits 0 for every
other verdict, **including inconclusive**. API reference:
`/api/docs`.

## How it works

The **engine** (`src/agent_regression_tester`) knows only one adapter method,
`run(task, context) -> AgentResult`. The **reference agent** (`examples/incident_agent`) is
something to test it on: a read-only incident investigator with four tools over synthetic
telemetry. To test your own agent, write a [local adapter](docs/adapters.md).

![Architecture: the web interface and command line share one runner, evaluator and SQLite store; public visitor runs use a separate temporary store](docs/media/architecture.png)

- **Checks are deterministic:** required or forbidden tools, argument values, tool success, a
  structured diagnosis, cited evidence that a tool really returned, and whether that evidence is
  support for the correct cause. Free-text explanations are not judged.
- **Missing is not empty:** a missing trace makes a trial invalid; an empty trace is judged.
- **Uncertainty:** the difference in each case's pass rate is resampled over cases (10,000
  replicates, fixed seed). Repeated trials are not counted as new cases.
- **Verdicts** use a 5-point margin chosen for this project, not an industry standard:
  improvement, meaningful regression, no meaningful regression, inconclusive, invalid.

More in [docs/architecture.md](docs/architecture.md).

## The real experiment

Two prompts for one local model (Qwen2.5-7B-Instruct, 4-bit), 32 held-out cases, 3 trials each:
192 executions, no execution errors.

| | Original prompt | New prompt |
|---|---|---|
| Trials passed | 53/96 (55.2%) | 60/96 (62.5%) |

- Difference **+7.3 points**, 95% interval **−4.2 to +20.8**: no meaningful regression, and
  **an improvement is not established**.
- 5 cases improved, 2 regressed, 25 unchanged.
- The new prompt cost more: prompt tokens 289,558 → 473,844 (+64%), tool calls 390 → 444, p95
  latency 23.6 s → 26.6 s. Median latency stayed at 17.8 s.
- Recovery went from 0/18 to 7/18. Tool selection fell from 12/15 to 8/15, partly because the new
  prompt's answers sometimes used a root-cause label that does not exist.
- **The new prompt had a simulator-specific advantage:** it names the kinds of log message the
  simulator writes. Do not read the result as evidence about other systems.

The cases, prompts and evaluator were frozen before these runs; CI checks they have not changed.
[Method and limitations](experiments/REPORT.md) · [tables](experiments/RESULTS.md) ·
[raw runs](experiments/published)

## Tests

```bash
make check
```

Python tests, frontend unit tests, and Playwright journeys against real servers, including a
public instance. CI also builds and smoke-tests the container and checks that a deliberately worse
agent is blocked. CI never calls a paid model. See [docs/testing.md](docs/testing.md).

## Limitations

- Synthetic incidents with six fault types, written by the same person as the checks.
- One small local model in the experiment.
- The hosted site cannot run a language model.
- One process, one evaluation at a time, no user accounts.
- Rate limits are held in memory and reset on restart; they are not denial-of-service protection.
- A hung custom adapter cannot be forcibly stopped.
- Secret redaction is pattern-based. Cost is not estimated.
- Keeping run history needs a persistent disk, which the free host does not have.

Security details: [SECURITY.md](SECURITY.md). Design reasoning:
[engineering guide](docs/engineering-guide.md).

## License

MIT. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
