"""art: the same engine and result format as the web interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import comparison, registry, service
from .runner import Runner
from .storage import Storage


def _print_run(storage: Storage, run_id: str) -> None:
    run = service.need_run(storage, run_id)
    s = comparison.summarize(storage.trials(run_id))
    print(f"{run.run_id}  {run.state}  {run.manifest.agent_version}  {run.manifest.dataset_id}")
    print(f"  passed {s.passed}/{s.trials}  failed {s.failed}  "
          f"execution errors {s.execution_error}  invalid {s.invalid}  cancelled {s.cancelled}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="art", description="Regression testing for AI agents.")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="evaluate an agent version on a dataset")
    run.add_argument("--agent", required=True)
    run.add_argument("--dataset", required=True)
    run.add_argument("--trials", type=int, default=1)
    cmp_ = sub.add_parser("compare", help="compare two runs")
    cmp_.add_argument("baseline")
    cmp_.add_argument("candidate")
    inspect = sub.add_parser("inspect", help="list unsuccessful trials, or show one")
    inspect.add_argument("run_id")
    inspect.add_argument("trial_id", nargs="?")
    export = sub.add_parser("export", help="write a run as JSON")
    export.add_argument("run_id")
    export.add_argument("--out")
    imp = sub.add_parser("import", help="load exported runs")
    imp.add_argument("files", nargs="+")
    sub.add_parser("list", help="agents, datasets and runs")
    serve = sub.add_parser("serve", help="start the web application")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        from .api.app import create_app
        uvicorn.run(create_app(host=args.host), host=args.host, port=args.port)
        return 0

    storage = Storage(service.database_path())
    try:
        if args.command == "list":
            print("agents:", ", ".join(registry.agents()) or "none (set ART_MODEL)")
            print("datasets:", ", ".join(service.datasets()))
            for item in storage.list_runs():
                _print_run(storage, item.run_id)
        elif args.command == "run":
            agents, sets = registry.agents(), service.datasets()
            if args.agent not in agents or args.dataset not in sets:
                raise LookupError(f"unknown agent or dataset. agents: {list(agents)} "
                                  f"datasets: {list(sets)}")
            result = Runner(storage).start(agents[args.agent], sets[args.dataset], args.trials,
                                           background=False)
            _print_run(storage, result.run_id)
            return 0 if result.state == "completed" else 1
        elif args.command == "compare":
            result = service.compare_runs(storage, args.baseline, args.candidate)
            print(json.dumps(result.model_dump(), indent=2))
            # Non-zero on a regression or invalid comparison, so CI can gate on it.
            return 1 if result.verdict in ("meaningful_regression", "invalid_comparison") else 0
        elif args.command == "inspect":
            if args.trial_id:
                trial = storage.get_trial(args.run_id, args.trial_id)
                if trial is None:
                    raise LookupError("no such trial")
                print(trial.model_dump_json(indent=2))
            else:
                _print_run(storage, args.run_id)
                for trial in storage.trials(args.run_id):
                    if trial.status != "passed":
                        why = "; ".join(c.reason for c in trial.checks if c.status != "passed")
                        print(f"  {trial.trial_id}  {trial.status}  "
                              f"{why or trial.result.error}")
        elif args.command == "export":
            text = json.dumps(service.export_run(storage, args.run_id), indent=1)
            if args.out:
                Path(args.out).write_text(text + "\n")
            else:
                print(text)
        elif args.command == "import":
            for name in args.files:
                print(service.import_run(storage, json.loads(Path(name).read_text())))
    except (LookupError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    finally:
        storage.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
