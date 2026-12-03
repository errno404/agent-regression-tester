# Engineering guide

Read this next to the source. Each part: what, why, example, file, test, interview question.

## The request from start to finish

You choose an agent and dataset → `POST /api/v1/runs` → `Runner.start` writes a run with a
manifest → a thread runs each case: adapter → model ↔ tools → `AgentResult` → `evaluate()` →
`Storage.add_trial` → the browser polls `GET /runs/{id}` → you compare or open a failure.

## 1. The purpose
An agent is nondeterministic: a prompt edit can break a behaviour that worked. Unit tests check
functions; this checks behaviour over several model and tool steps, then compares versions.
**Q:** Why not unit tests alone? **A:** They test code paths I control. The model chooses the
path, so I have to observe what it did and judge it, repeatedly.

## 2. Function calling
You send the model tool schemas. It replies with a *request*: a name and JSON arguments. It
cannot run anything. Your code decides, runs, and sends the result back with the same call id.
Example: `search_logs {"service":"checkout","level":"ERROR",...}`.
File: `examples/incident_agent/agent.py`. Test: `tests/test_agent.py::test_requested_tools_run_and_real_results_reach_the_model`.
**Q:** Who executes the tool? **A:** The application. That is why a request and an execution are
recorded differently.

## 3. How tools execute
`Environment.call` checks the name is registered, validates arguments with Pydantic, runs the
function over the scenario's telemetry, and records `executed`, `error` or `rejected`.
Example: `restart_service` is rejected as an unknown tool even if a log line asks for it.
File: `examples/incident_agent/tools.py`. Test: `test_unknown_tool_and_bad_arguments_are_rejected_not_executed`.
**Q:** How do you stop prompt injection from log text? **A:** I cannot stop the model reading
it. I limit what it can do: four read-only tools, validated arguments, and a check that fails the
trial if it even asks for something else.

## 4. An evaluation case
An id, the task the agent sees, a scenario, the expected outcome, and checks. Ground truth is
never in what tools return.
```yaml
expected: {status: identified, service: checkout,
           root_causes: [db_connection_exhaustion], evidence_groups: [[log-..., met-...]]}
assertions: [{type: outcome}, {type: evidence_returned}, {type: evidence_supports}]
```
File: `examples/incident_agent/build_datasets.py`. Test: `test_ground_truth_is_not_visible_to_tools`.
**Q:** Where does ground truth come from? **A:** From the fault the simulator injected, plus
predicates over the generated records, written before any agent ran.

## 5. Pass or fail
Agent error → `execution_error`. Else every check runs. No required checks, or one that cannot
be judged → `invalid`. Any required check failed → `failed`. Otherwise `passed`.
Example: right tool use, wrong cause → `outcome` fails → trial fails.
File: `src/agent_regression_tester/evaluator.py`. Test: `tests/test_evaluator.py`.
**Q:** Why not grade the explanation text? **A:** Keyword matching rewards "not X". I check
structured fields and cited record ids, and I say that free-text claims are not verified.

## 6. Traces
Every tool request becomes a `ToolCall` with id, order, arguments, status, result or error and
time. Hidden model reasoning is not recorded.
File: `models.py`, `tools.py`. Test: `test_missing_trace_is_invalid_but_empty_trace_is_evaluated`.
**Q:** Missing trace versus empty trace? **A:** `None` is "I don't know", so checks are invalid.
`[]` is "it called nothing", which can be judged.

## 7. Storage
Two tables, `runs` and `trials`; `UNIQUE(run_id, case_id, trial_index)`; each trial is written in
its own transaction; `PRAGMA user_version` tracks migrations.
File: `storage.py`. Tests: duplicate-trial, restart and backup tests in `tests/test_service.py`.
**Q:** What if the process dies mid-run? **A:** Finished trials are kept and the run is marked
`interrupted` at next start.

## 8. Comparison
Both runs must share dataset, fixtures, evaluator, model, settings, trials and limits. The prompt
may differ. For each case: candidate pass rate minus baseline pass rate.
File: `comparison.py`. Test: `tests/test_comparison.py`.
**Q:** Why refuse different datasets? **A:** The difference would mix a change in the agent with a
change in the exam.

## 9. Repeated trials
The same agent on the same case can pass once and fail once. Three trials estimate that case's
pass rate. They are not three independent cases.

## 10. The interval
Resample the *cases* with replacement 10,000 times, take the mean difference each time, and keep
the middle 95%. Example: 32 case differences; each replicate draws 32 of them.
Rules: above zero → improvement; entirely below −5 points → meaningful regression; not below
−5 → no meaningful regression; otherwise inconclusive. Fewer than 10 cases → inconclusive.
Test: `test_bootstrap_is_deterministic_and_matches_exhaustive_enumeration`.
**Q:** What does a wide interval mean? **A:** The data cannot pin the difference down. It is not
evidence the versions are equal.

## 11. FastAPI and React
FastAPI serves JSON under `/api/v1` and the built React files from the same origin, so no CORS.
Pydantic validates requests. The browser polls while a run is active.
Files: `api/app.py`, `web/src/hooks.ts`. Tests: `tests/test_service.py`, `web/e2e/journey.spec.ts`.
**Q:** Why polling, not WebSockets? **A:** One user and slow trials; polling is enough.

## 12. Testing and CI
Evaluator tests use hand-built positive and negative examples. The agent loop is tested with a
mocked SDK. Playwright drives the real server with rule-based agents. CI also proves a worse agent
exits non-zero and that frozen cases did not change. No paid model calls in CI.
File: `.github/workflows/ci.yml`.
**Q:** What does CI not prove? **A:** Anything about the model's behaviour. That is the
experiment's job.

## 13. Deployment
A multi-stage Dockerfile builds the web files, installs Python from the lock file and runs as a
non-root user. Without a token it serves stored evidence read-only, unless public mode is on.
**Q:** What breaks on a host with no persistent disk? **A:** Run history is lost on restart; only
the seeded evidence returns.

## 14. Public mode: letting strangers run something safely
The hosted site lets anyone start an evaluation, so every input is narrowed on the server: two
rule-based agents, two small datasets, at most 3 trials. The UI hiding an option is not a control;
the API refuses it (422). Visitor runs go to a second, temporary database, so no request path can
write to the published results. A rate limiter keeps a sliding window of timestamps per client and
one for everyone; one lock allows a single evaluation at a time; old runs are deleted by age and
count.
Files: `public.py`, `api/app.py`. Tests: `tests/test_public.py`, `web/e2e/public.spec.ts`.

**Q:** Why are there two limits? **A:** The per-client limit is fairness; it depends on knowing
who the client is, which a proxy makes subtle. The total limit still holds if that fails.
**Q:** Why not trust `X-Forwarded-For`? **A:** A proxy appends to it, so the client controls the
start of the list. Use a header the proxy overwrites, and accept only a single valid address.
**Q:** What bugs did review and testing find here? **A:** Runs created in the same second were
ordered by random ID, so cleanup could remove the newest (fixed by ordering on insertion). Only
two read endpoints were limited at first, while others cost more.
**Q:** What would you change for real traffic? **A:** Shared counters outside the process, limits
at the proxy, and accounts.

## 15. Boundaries and limits
See [SECURITY.md](../SECURITY.md) and the README's limitations. Main ones: synthetic incidents,
one small local model, checks cover structure and citations rather than every sentence.
