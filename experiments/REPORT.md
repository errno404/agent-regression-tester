# Experiment: does a more explicit prompt change the incident agent's behaviour?

Numbers are in [RESULTS.md](RESULTS.md), generated from the stored runs by `analyze.py`.

## Setup
- Model: Qwen2.5-7B-Instruct, 4-bit, served locally by mlx-lm 0.32.2 through its
  OpenAI-compatible endpoint, called with the official OpenAI Python SDK and native tool calling.
  Temperature 0.2 (no seed), max 700 output tokens, 8 turns, 12 tool calls.
- Substitution: the plan preferred a hosted OpenAI model. No API key was configured, so a local
  model was used. No paid calls were made.
- Cases: 16 development and 32 held-out, with disjoint services. Hashes in `FROZEN_CASES.sha256`.
- Versions: prompt `v1.txt` (baseline) and `v2.txt` (candidate); everything else identical.
  Frozen in `FROZEN_VERSIONS.sha256` before the first held-out run.
- 32 cases × 3 trials × 2 versions = 192 executions. No execution errors, no invalid trials.

## Result
Baseline 53/96 (55.2%), candidate 60/96 (62.5%): +7.3 points, 95% case-bootstrap interval
−4.2 to +20.8. Verdict **no meaningful regression**: a drop larger than 5 points is unlikely by
the predeclared rule, and **an improvement is not established**. The lower bound (−4.2) is close
to the −5 margin.

## What changed underneath the average
- **Recovery, 0/18 → 7/18.** The baseline did not once get a recovery case right. The candidate
  retried the failed tool in some trials; 11 of 18 still never got a successful call.
- **A new failure the candidate introduced.** In 15 candidate trials there was no valid report.
  In `held-07-tool_selection` (100% → 0%) the model answered `"root_cause": "key_error"`, which
  is not in the allowed list, so the report was rejected. The v2 text mentions "a code
  exception" as a mechanism; that is a plausible cause of the invented label, not a proven one.
- **Tool selection fell, 12/15 → 8/15.**
- **No change on ambiguous evidence (6/15 both),** the behaviour v2 most directly targeted and
  had also failed to fix in development.
- Prompt tokens rose from 289,558 to 473,844 and tool calls from 390 to 444.

## Limitations
- **The candidate had a simulator-specific advantage.** Its rules name the kinds of log message
  ("429", "pool exhausted", "certificate has expired"…) that this simulator writes for each
  fault. Any gain from that would not carry to other telemetry.
- Synthetic incidents; cases, checks and prompts written by the same author.
- One small quantized model, one machine, 32 cases, 3 trials. The interval is wide.
- Latency was measured on a busy 16 GB laptop and is not a benchmark.
- Checks cover the structured report, tool use and citations, not every sentence of the
  explanation. A trial can pass with a weak explanation.
- The prompts were iterated on development cases ([DEV_LOG.md](DEV_LOG.md)); held-out results
  were not used to change anything.

## Evidence
`published/run-heldout-v1.json`, `published/run-heldout-v2.json` (every trial, tool call, check),
`comparison-heldout.json`, `dev/` (development runs).

## Reproduce
Start an OpenAI-compatible server with the model, set `ART_MODEL`, `ART_MODEL_ID`,
`ART_MODEL_BASE_URL`, then `./experiments/run_heldout.sh`. Outputs will differ somewhat:
the model is sampled without a seed.
