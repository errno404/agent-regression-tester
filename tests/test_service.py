"""Storage, runner, API, CLI and redaction. Uses rule-based or tiny adapters only."""

import json
import threading

import pytest
from fastapi.testclient import TestClient
from helpers import manifest, run_with

from agent_regression_tester import cli, registry, service
from agent_regression_tester.adapters import AgentInfo
from agent_regression_tester.api.app import create_app
from agent_regression_tester.models import AgentResult, Dataset, EvaluationRun
from agent_regression_tester.runner import Busy, Runner
from agent_regression_tester.security import redact
from agent_regression_tester.storage import Storage


@pytest.fixture(autouse=True)
def scripted(monkeypatch):
    monkeypatch.setenv("ART_ENABLE_SCRIPTED", "1")
    monkeypatch.delenv("ART_MODEL", raising=False)
    monkeypatch.delenv("ART_OPERATOR_TOKEN", raising=False)


class Echo:
    """A tiny independent adapter: the engine is not tied to the incident agent."""

    def __init__(self, gate=None):
        self.gate = gate

    def run(self, task, context):
        if self.gate:
            self.gate.wait(5)
        if task.case_id == "boom":
            raise RuntimeError("password=hunter2 failed")
        return AgentResult(
            final_output={"status": "insufficient_evidence", "root_cause": None}, tool_calls=[]
        )


def echo(gate=None):
    info = AgentInfo("echo", "1", "scripted", "none", {}, "h", "f")
    return registry.Agent(info, lambda: Echo(gate))


def tiny(*ids):
    return Dataset.model_validate(
        {
            "id": "tiny",
            "version": "1",
            "split": "test",
            "cases": [
                {
                    "id": i,
                    "category": "x",
                    "instruction": "x",
                    "scenario": "x",
                    "expected": {"status": "insufficient_evidence"},
                    "assertions": [{"type": "insufficient_evidence"}],
                }
                for i in ids
            ],
        }
    )


def test_independent_adapter_runs_and_errors_are_recorded_and_redacted(tmp_path):
    store = Storage(tmp_path / "a.db")
    run = Runner(store).start(echo(), tiny("ok", "boom"), 2, background=False)
    assert run.state == "completed" and run.completed_trials == 4
    trials = store.trials(run.run_id)
    assert sorted({t.status for t in trials}) == ["execution_error", "passed"]
    assert "hunter2" not in json.dumps([t.model_dump() for t in trials])


def test_duplicate_trial_is_refused_and_transaction_rolls_back(tmp_path):
    store = Storage(tmp_path / "a.db")
    run = Runner(store).start(echo(), tiny("ok"), 1, background=False)
    with pytest.raises(Exception, match="UNIQUE"):
        store.add_trial(store.trials(run.run_id)[0])
    assert len(store.trials(run.run_id)) == 1


def test_one_active_run_cancellation_and_limits(tmp_path):
    runner, gate = Runner(Storage(tmp_path / "a.db")), threading.Event()
    run = runner.start(echo(gate), tiny("a", "b", "c"), 1)
    with pytest.raises(Busy):
        runner.start(echo(), tiny("a"), 1)
    assert runner.cancel(run.run_id)
    gate.set()
    runner.wait(run.run_id, 5)
    done = runner.storage.get_run(run.run_id)
    assert done.state == "cancelled" and done.completed_trials < 3
    assert not runner.cancel(run.run_id)
    with pytest.raises(ValueError, match="between"):
        runner.start(echo(), tiny("a"), 11)
    with pytest.raises(ValueError, match="limit"):
        runner.start(echo(), tiny(*map(str, range(31))), 10)


def test_restart_marks_unfinished_runs_interrupted_and_backup_restores(tmp_path):
    store = Storage(tmp_path / "a.db")
    store.create_run(
        EvaluationRun(
            run_id="r1",
            state="running",
            kind="scripted",
            manifest=manifest(),
            total_trials=2,
            created_at="2026-01-01T00:00:00+00:00",
        )
    )
    _, trials = run_with({"c": ["passed"]}, "r1")
    store.add_trial(trials[0])
    store.close()
    again = Storage(tmp_path / "a.db")
    assert again.mark_interrupted() == 1
    assert again.get_run("r1").state == "interrupted" and len(again.trials("r1")) == 1
    again.backup(tmp_path / "copy.db")
    assert Storage(tmp_path / "copy.db").trials("r1") == again.trials("r1")


def test_newer_database_is_refused(tmp_path):
    store = Storage(tmp_path / "a.db")
    store.db.execute("PRAGMA user_version = 99")
    store.close()
    with pytest.raises(RuntimeError, match="newer"):
        Storage(tmp_path / "a.db")


@pytest.mark.parametrize(
    "secret",
    [
        "sk-abcdefghijklmnopqrstuvwx",
        "Bearer abcdefghijklmnopqrstuv",
        "AKIAABCDEFGHIJKLMNOP",
        "ghp_abcdefghijklmnopqrstuvwxyz",
        "postgres://admin:hunter2@db/x",
    ],
)
def test_redaction(secret):
    assert "[REDACTED]" in redact({"note": [f"value {secret} end"]})["note"][0]
    assert redact({"api_key": "zzz", "prompt_tokens": 5}) == {
        "api_key": "[REDACTED]",
        "prompt_tokens": 5,
    }


def client(tmp_path, **kwargs):
    app = create_app(Storage(tmp_path / "api.db"), web_dir=tmp_path / "none", **kwargs)
    return app, TestClient(app)


def start(app, http, agent="scripted-careful", **headers):
    response = http.post(
        "/api/v1/runs", json={"agent": agent, "dataset": "incident-dev"}, headers=headers
    )
    if response.status_code == 202:
        app.state.runner.wait(response.json()["run_id"], 30)
    return response


def test_api_run_compare_inspect_export(tmp_path):
    app, http = client(tmp_path)
    with http:
        assert http.get("/health").json() == {"status": "ok"}
        assert len(http.get("/api/v1/datasets").json()) == 3
        a = start(app, http, "scripted-basic").json()["run_id"]
        b = start(app, http).json()["run_id"]
        detail = http.get(f"/api/v1/runs/{a}").json()
        assert detail["state"] == "completed" and detail["completed_trials"] == 16
        failed = next(t for t in detail["trials"] if t["status"] == "failed")
        view = http.get(f"/api/v1/runs/{a}/trials/{failed['trial_id']}").json()
        assert view["case"]["expected"] and view["trial"]["result"]["tool_calls"]
        diff = http.get("/api/v1/compare", params={"baseline": a, "candidate": b}).json()
        assert diff["verdict"] == "improvement"
        export = http.get(f"/api/v1/runs/{a}/export")
        assert export.json()["summary"] == detail["summary"]
        assert "attachment" in export.headers["content-disposition"]
        other = Storage(tmp_path / "other.db")
        assert service.import_run(other, export.json()) == a
        assert len(other.trials(a)) == 16


def test_api_errors_and_limits(tmp_path):
    app, http = client(tmp_path)
    with http:
        assert http.get("/api/v1/runs/nope").status_code == 404
        assert start(app, http, "nope").status_code == 404
        assert (
            http.post("/api/v1/runs", json={"agent": "a", "dataset": "b", "trials": 99}).status_code
            == 422
        )
        assert (
            http.post("/api/v1/runs", json={"agent": "a", "dataset": "b", "url": "x"}).status_code
            == 422
        )
        assert http.post("/api/v1/runs", content=b"x" * 20_000).status_code == 413
        assert start(app, http, Origin="https://evil.example").status_code == 403
        assert http.get("/health", headers={"Host": "evil.example"}).status_code == 403
        assert http.get("/health").headers["x-frame-options"] == "DENY"


def test_token_and_read_only_modes(tmp_path, monkeypatch):
    app, http = client(tmp_path, host="0.0.0.0")  # noqa: S104
    with http:
        assert start(app, http).status_code == 403
        assert http.get("/api/v1/agents").json()["access"] == "read_only"
    monkeypatch.setenv("ART_OPERATOR_TOKEN", "t" * 24)
    app, http = client(tmp_path, host="0.0.0.0")  # noqa: S104
    with http:
        assert start(app, http).status_code == 401
        assert start(app, http, Authorization="Bearer wrong").status_code == 401
        assert start(app, http, Authorization="Bearer " + "t" * 24).status_code == 202
        assert http.post("/api/v1/runs/x/cancel", json={}).status_code == 401
    monkeypatch.setenv("ART_OPERATOR_TOKEN", "short")
    with pytest.raises(RuntimeError):
        create_app(Storage(":memory:"))


def test_cli_run_compare_inspect_export(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ART_DB", str(tmp_path / "cli.db"))
    for agent in ("scripted-careful", "scripted-basic"):
        assert cli.main(["run", "--agent", agent, "--dataset", "incident-dev"]) == 0
    runs = {r.manifest.agent_version: r.run_id for r in Storage(tmp_path / "cli.db").list_runs()}
    careful, basic = runs["scripted-careful"], runs["scripted-basic"]
    assert cli.main(["compare", basic, careful]) == 0
    # The CI gate: a regression exits non-zero.
    assert cli.main(["compare", careful, basic]) == 1
    assert cli.main(["inspect", basic]) == 0
    out = tmp_path / "run.json"
    assert cli.main(["export", basic, "--out", str(out)]) == 0
    assert json.loads(out.read_text())["run"]["run_id"] == basic
    assert cli.main(["inspect", "missing"]) == 2
    assert cli.main(["list"]) == 0
    capsys.readouterr()
