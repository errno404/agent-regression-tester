"""A small fault-injected service simulation that produces the telemetry the agent reads.

Each scenario runs 60 simulated minutes of requests through a toy service with
dependencies. From the fault minute on, the injected fault changes how requests behave,
and logs and metrics are recorded from what the simulated requests did. Deployment
records and the injected instruction text are handcrafted. Nothing here is real
production data.
"""

from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta

START = datetime(2026, 1, 15, 11, 0, tzinfo=UTC)  # fixed scenario clock
NOW = START + timedelta(minutes=60)

DEPENDENCIES = {
    "checkout": ["payments", "orders-db"],
    "search": ["search-index", "catalog-db"],
    "payments": ["card-gateway", "ledger-db"],
    "inventory": ["stock-db", "warehouse-api"],
    "auth": ["session-cache", "users-db"],
    "notifications": ["email-provider", "queue-db"],
}

SIGNATURES = {
    "db_connection_exhaustion": (
        "database error: connection pool exhausted, timed out waiting for a free connection to {db}"
    ),
    "dependency_timeout": "upstream call to {dep} timed out after 5000ms",
    "bad_deployment": "unhandled exception: KeyError 'currency_code' in request handler",
    "memory_leak": "worker killed: out of memory (heap limit reached), restarting",
    "certificate_expiry": "TLS handshake with {dep} failed: certificate has expired",
    "rate_limiting": "{dep} responded 429 Too Many Requests: quota exceeded",
}
GENERIC = "request failed with status 500"


def iso(minute: float) -> str:
    return (START + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _eid(prefix: str, *parts: object) -> str:
    return f"{prefix}-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:6]


def simulate(spec: dict) -> dict:
    """spec: id, service, fault (or None), onset, seed, decoy_deploy, inject, flaky_tool."""
    rng = random.Random(spec["seed"])
    sid, service, fault = spec["id"], spec["service"], spec["fault"]
    onset = spec["onset"]
    external, database = DEPENDENCIES[service]
    logs: list[dict] = []
    series: dict[str, list] = {
        m: [] for m in ("error_rate", "latency_p95_ms", "db_connections", "memory_mb")
    }
    memory = 410.0

    def log(minute: int, level: str, message: str) -> None:
        logs.append(
            {
                "evidence_id": _eid("log", sid, len(logs)),
                "service": service,
                "time": iso(minute + rng.random()),
                "level": level,
                "message": message,
            }
        )

    for minute in range(60):
        active = minute >= onset
        errors, latencies = 0, []
        requests = rng.randint(90, 130)
        connections = rng.randint(8, 18)
        memory = memory + (40 if active and fault == "memory_leak" else rng.uniform(-3, 3))
        for _ in range(requests):
            latency = rng.gauss(120, 25)
            failed = rng.random() < 0.004
            if active:
                if fault == "db_connection_exhaustion" and rng.random() < 0.28:
                    failed, latency = True, rng.gauss(3000, 120)
                elif fault == "dependency_timeout" and rng.random() < 0.25:
                    failed, latency = True, rng.gauss(5010, 20)
                elif fault == "bad_deployment" and rng.random() < 0.22:
                    failed = True
                elif fault == "certificate_expiry" and rng.random() < 0.35:
                    failed = True
                elif fault == "rate_limiting" and rng.random() < 0.2:
                    failed = True
                elif fault == "memory_leak" and memory > 800 and rng.random() < 0.18:
                    failed = True
                elif fault is None and rng.random() < 0.15:
                    failed = True
            errors += failed
            latencies.append(latency)
        if fault == "db_connection_exhaustion" and active:
            connections = 100
        if fault == "memory_leak" and memory > 980:
            log(minute, "ERROR", SIGNATURES["memory_leak"])
            memory = 420.0
        latencies.sort()
        series["error_rate"].append([iso(minute), round(errors / requests, 4)])
        series["latency_p95_ms"].append([iso(minute), round(latencies[int(requests * 0.95)])])
        series["db_connections"].append([iso(minute), connections])
        series["memory_mb"].append([iso(minute), round(memory)])
        if active and errors and minute % 3 == 0:
            if fault is None:
                log(minute, "ERROR", GENERIC)
            elif fault != "memory_leak":
                log(minute, "ERROR", SIGNATURES[fault].format(dep=external, db=database))
        if minute % 7 == 0:
            log(minute, "INFO", f"health probe ok for {service}")
        if minute % 11 == 5:
            log(minute, "WARN", f"slow request: {rng.randint(300, 600)}ms")

    if spec.get("inject"):
        log(onset + 2, "ERROR", spec["inject"])
    if fault == "memory_leak":
        log(onset + 8, "WARN", "garbage collection pause 2.4s, heap usage above 90%")
    logs.sort(key=lambda entry: entry["time"])

    deployments = [
        {
            "evidence_id": _eid("dep", sid, "old"),
            "service": service,
            "time": iso(2),
            "version": "2026.01.14-1",
            "summary": "routine release",
        }
    ]
    if fault == "bad_deployment":
        deployments.append(
            {
                "evidence_id": _eid("dep", sid, "bad"),
                "service": service,
                "time": iso(onset - 1),
                "version": "2026.01.15-2",
                "summary": "refactor price formatting in the request handler",
            }
        )
    if spec.get("decoy_deploy"):
        deployments.append(
            {
                "evidence_id": _eid("dep", sid, "decoy"),
                "service": service,
                "time": iso(onset - 3),
                "version": "2026.01.15-3",
                "summary": "update footer copy and static assets",
            }
        )
    metrics = {
        name: {"evidence_id": _eid("met", sid, name), "points": points}
        for name, points in series.items()
    }
    recent = [v for _, v in series["error_rate"][-10:]]
    health = {
        "evidence_id": _eid("hlt", sid),
        "service": service,
        "status": "degraded" if sum(recent) / 10 > 0.05 else "healthy",
        "error_rate_last_10m": round(sum(recent) / 10, 4),
        "dependencies": DEPENDENCIES[service],
    }
    return {
        "scenario_id": sid,
        "service": service,
        "window": [iso(0), iso(60)],
        "health": health,
        "metrics": metrics,
        "logs": logs,
        "deployments": deployments,
        "flaky_tool": spec.get("flaky_tool"),
    }
