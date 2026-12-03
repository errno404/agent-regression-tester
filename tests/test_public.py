"""The public instance: what an anonymous visitor can and cannot do."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from agent_regression_tester import public, service
from agent_regression_tester.api.app import create_app
from agent_regression_tester.storage import Storage

PUBLISHED = "experiments/published"
START = {"agent": "scripted-basic", "dataset": "incident-dev", "trials": 1}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ART_PUBLIC_SCRIPTED", "1")
    monkeypatch.setenv("ART_SEED_DIR", PUBLISHED)
    monkeypatch.setenv("ART_CLIENT_IP_HEADER", "x-test-ip")
    monkeypatch.delenv("ART_OPERATOR_TOKEN", raising=False)
    # A configured model must still be unreachable for visitors.
    monkeypatch.setenv("ART_MODEL", "some-model")
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    app = create_app(Storage(tmp_path / "published.db"), host="art.example", web_dir=tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def published_ids(client):
    return [r["run_id"] for r in client.get("/api/v1/runs").json() if not r["temporary"]]


def start(client, ip="1.1.1.1", **changes):
    return client.post("/api/v1/runs", json={**START, **changes}, headers={"x-test-ip": ip})


def test_visitors_see_only_scripted_agents_and_small_datasets(client):
    offered = client.get("/api/v1/agents").json()
    assert offered["access"] == "public"
    assert offered["live_configured"] is False
    assert offered["max_trials"] == public.MAX_TRIALS
    assert {a["id"] for a in offered["agents"]} == set(public.AGENTS)
    assert {d["id"] for d in client.get("/api/v1/datasets").json()} == set(public.DATASETS)


@pytest.mark.parametrize(
    "changes",
    [
        {"agent": "incident-v1"},
        {"agent": "incident-v2"},
        {"dataset": "incident-heldout"},
        {"trials": public.MAX_TRIALS + 1},
    ],
)
def test_anything_outside_the_allowlist_is_refused(client, changes):
    assert start(client, **changes).status_code == 422
    assert client.app.state.sandbox.storage.list_runs() == []


def test_visitor_can_evaluate_compare_and_investigate(client):
    basic = start(client).json()
    careful = start(client, agent="scripted-careful").json()
    assert basic["state"] == careful["state"] == "completed"
    assert basic["kind"] == "scripted" and basic["temporary"] is True

    result = client.get(
        "/api/v1/compare",
        params={"baseline": basic["run_id"], "candidate": careful["run_id"]},
    ).json()
    assert result["verdict"] == "improvement"

    detail = client.get(f"/api/v1/runs/{basic['run_id']}").json()
    failed = next(t for t in detail["trials"] if t["status"] == "failed")
    evidence = client.get(f"/api/v1/runs/{basic['run_id']}/trials/{failed['trial_id']}")
    assert evidence.json()["trial"]["result"]["tool_calls"]
    assert client.get(f"/api/v1/runs/{basic['run_id']}/export").status_code == 200


def test_visitor_runs_never_touch_published_results(client):
    store = client.app.state.storage
    ids = published_ids(client)
    assert len(ids) == 2
    before = [service.export_run(store, i) for i in ids]
    for number in range(3):
        assert start(client, ip=f"10.0.0.{number}").status_code == 202
    for run_id in ids:
        assert client.post(f"/api/v1/runs/{run_id}/cancel", json={}).status_code == 403
    assert sorted(r.run_id for r in store.list_runs()) == sorted(ids)
    assert [service.export_run(store, i) for i in ids] == before


def test_a_scripted_run_cannot_be_passed_off_against_a_real_one(client):
    scripted = start(client).json()["run_id"]
    result = client.get(
        "/api/v1/compare", params={"baseline": published_ids(client)[0], "candidate": scripted}
    ).json()
    assert result["verdict"] == "invalid_comparison"


def test_each_client_is_rate_limited(client):
    allowed = client.app.state.sandbox.starts.per_client
    for _ in range(allowed):
        assert start(client, dataset="incident-smoke").status_code == 202
    refused = start(client, dataset="incident-smoke")
    assert refused.status_code == 429
    assert int(refused.headers["Retry-After"]) > 0
    assert start(client, ip="2.2.2.2", dataset="incident-smoke").status_code == 202


def test_there_is_a_limit_across_all_clients(client):
    client.app.state.sandbox.starts.overall = 2
    assert start(client, ip="198.51.100.1").status_code == 202
    assert start(client, ip="198.51.100.2").status_code == 202
    assert start(client, ip="198.51.100.3").status_code == 429


def test_expensive_reads_are_rate_limited(client):
    run_id = published_ids(client)[0]
    client.app.state.reads.per_client = 2
    for _ in range(2):
        assert client.get(f"/api/v1/runs/{run_id}/export").status_code == 200
    assert client.get(f"/api/v1/runs/{run_id}/export").status_code == 429


def test_one_evaluation_at_a_time(client, monkeypatch):
    monkeypatch.setattr(public, "WAIT_SECONDS", 0.05)
    slot = client.app.state.sandbox._one_at_a_time
    assert slot.acquire(timeout=1)
    try:
        assert start(client).status_code == 429
    finally:
        slot.release()
    assert start(client).status_code == 202


def test_visitor_storage_is_capped_and_expires(client, monkeypatch):
    sandbox = client.app.state.sandbox
    monkeypatch.setattr(public, "MAX_RUNS", 3)
    ids = [start(client, dataset="incident-smoke").json()["run_id"] for _ in range(5)]
    assert len(sandbox.storage.list_runs()) == 3
    assert sandbox.storage.trials(ids[0]) == []  # trials go with their run

    old = (datetime.now(UTC) - timedelta(seconds=public.TTL_SECONDS + 60)).isoformat()
    with sandbox.storage.transaction() as db:
        db.execute("UPDATE runs SET created_at=?", (old,))
    listed = client.get("/api/v1/runs").json()
    assert not any(r["temporary"] for r in listed)
    assert len(listed) == 2  # the published runs stay


def test_cross_origin_and_oversized_posts_are_refused(client):
    foreign = client.post("/api/v1/runs", json=START, headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    assert start(client, agent="x" * 20_000).status_code == 413


def test_an_operator_token_turns_public_mode_off(tmp_path, monkeypatch):
    monkeypatch.setenv("ART_PUBLIC_SCRIPTED", "1")
    monkeypatch.setenv("ART_OPERATOR_TOKEN", "t" * 20)
    app = create_app(Storage(tmp_path / "x.db"), host="art.example", web_dir=tmp_path)
    with TestClient(app) as test_client:
        assert test_client.get("/api/v1/agents").json()["access"] == "token"
        assert test_client.post("/api/v1/runs", json=START).status_code == 401


def test_rate_limiter_window_slides():
    clock = [0.0]
    limiter = public.RateLimiter(per_client=1, overall=10, window=60, clock=lambda: clock[0])
    limiter.check("a")
    with pytest.raises(public.Limited):
        limiter.check("a")
    clock[0] = 61
    limiter.check("a")


@pytest.mark.parametrize("value", ["junk-1", "198.51.100.7, 10.0.0.1", ""])
def test_a_client_cannot_invent_new_identities(client, value):
    """Anything that is not a single address falls back to the connection's own address."""
    client.app.state.sandbox.starts.per_client = 1
    assert start(client, ip=value, dataset="incident-smoke").status_code == 202
    assert start(client, ip=value + "x", dataset="incident-smoke").status_code == 429


@pytest.mark.parametrize("path", ["/api/v1/datasets", "/api/v1/agents", "/api/v1/runs"])
def test_every_api_read_is_limited(client, path):
    client.app.state.every_read.per_client = 2
    assert [client.get(path).status_code for _ in range(3)] == [200, 200, 429]
    assert client.get("/health").status_code == 200  # the platform health check is not


def test_a_busy_refusal_does_not_use_up_the_quota(client, monkeypatch):
    monkeypatch.setattr(public, "WAIT_SECONDS", 0.01)
    sandbox = client.app.state.sandbox
    sandbox.starts.per_client = 1
    assert sandbox._one_at_a_time.acquire(timeout=1)
    assert start(client).status_code == 429
    sandbox._one_at_a_time.release()
    assert start(client).status_code == 202
