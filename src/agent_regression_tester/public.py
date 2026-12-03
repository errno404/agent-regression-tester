"""Rule-based evaluations that anonymous visitors may run on a public instance.

Everything a visitor creates lives in a throwaway database, separate from the one
holding published results. Nothing here can call a language model.
"""

from __future__ import annotations

import tempfile
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

from incident_agent.scripted import ScriptedAgent

from . import registry
from .adapters import AgentInfo
from .models import Dataset, EvaluationRun
from .runner import Runner
from .storage import Storage

AGENTS = ("scripted-basic", "scripted-careful")
DATASETS = ("incident-dev", "incident-smoke")
MAX_TRIALS = 3
MAX_RUNS = 40  # visitor runs kept at once; the oldest is removed first
TTL_SECONDS = 3600
WAIT_SECONDS = 10  # how long a request waits for the single evaluation slot
DESCRIPTIONS = {
    "scripted-basic": "Rule-based, no language model. Does not retry or check deploys.",
    "scripted-careful": "Rule-based, no language model. Retries and checks deploys.",
}


# registry.py is part of the frozen experiment record, so the public descriptions live here.
def scripted_agents() -> dict[str, registry.Agent]:
    return {
        version: registry.Agent(
            AgentInfo(
                agent_id="incident-scripted",
                version=version,
                kind="scripted",
                model_id="none (rule-based)",
                model_settings={},
                prompt_hash=version,
                fixture_hash=registry.fixture_hash(),
                description=DESCRIPTIONS[version],
            ),
            lambda careful=version == "scripted-careful": ScriptedAgent(careful),
        )
        for version in AGENTS
    }


class Limited(RuntimeError):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


class RateLimiter:
    """Sliding window, per client and across all clients, held in memory."""

    MAX_KEYS = 5000

    def __init__(self, per_client: int, overall: int, window: float, clock=time.monotonic):
        self.per_client, self.overall, self.window = per_client, overall, window
        self.clock = clock
        self.clients: dict[str, deque[float]] = {}
        self.everyone: deque[float] = deque()
        self.lock = threading.Lock()

    def check(self, client: str) -> None:
        with self.lock:
            now = self.clock()
            self._trim(self.everyone, now)
            if len(self.clients) >= self.MAX_KEYS:
                for key, hits in list(self.clients.items()):
                    self._trim(hits, now)
                    if not hits:
                        del self.clients[key]
            mine = self.clients.setdefault(client, deque())
            self._trim(mine, now)
            for hits, limit in ((mine, self.per_client), (self.everyone, self.overall)):
                if len(hits) >= limit:
                    wait = int(hits[0] + self.window - now) + 1
                    raise Limited(f"Too many requests. Try again in {wait} seconds.", wait)
            mine.append(now)
            self.everyone.append(now)

    def refund(self, client: str) -> None:
        """Take back the latest hit of a request that did no work."""
        with self.lock:
            for hits in (self.clients.get(client), self.everyone):
                if hits:
                    hits.pop()

    def _trim(self, hits: deque[float], now: float) -> None:
        while hits and hits[0] <= now - self.window:
            hits.popleft()


class Sandbox:
    def __init__(self, directory: Path | None = None):
        directory = directory or Path(tempfile.mkdtemp(prefix="art-visitors-"))
        self.storage = Storage(directory / "visitors.db")
        self.runner = Runner(self.storage)
        self.starts = RateLimiter(per_client=10, overall=60, window=600)
        self._one_at_a_time = threading.Lock()
        self._agents = scripted_agents()

    def agents(self) -> dict[str, registry.Agent]:
        return self._agents

    def start(
        self, client: str, agent: str, dataset: str, trials: int, datasets: dict[str, Dataset]
    ) -> EvaluationRun:
        if agent not in AGENTS or dataset not in DATASETS:
            raise ValueError(
                f"Public runs are limited to {', '.join(AGENTS)} on {', '.join(DATASETS)}."
            )
        if not 1 <= trials <= MAX_TRIALS:
            raise ValueError(f"Public runs allow 1 to {MAX_TRIALS} trials per case.")
        self.starts.check(client)
        if not self._one_at_a_time.acquire(timeout=WAIT_SECONDS):
            self.starts.refund(client)
            raise Limited("The server is busy with other evaluations. Try again shortly.", 5)
        try:
            self.cleanup(room_for=1)
            # Rule-based runs take well under a second, so they finish inside the request.
            return self.runner.start(
                self.agents()[agent], datasets[dataset], trials, background=False
            )
        finally:
            self._one_at_a_time.release()

    def cleanup(self, room_for: int = 0) -> None:
        """Drop finished runs that are too old, then the oldest beyond the cap."""
        finished = [
            r
            for r in self.storage.list_runs(limit=MAX_RUNS * 2)
            if r.state not in ("pending", "running")
        ]  # newest first
        cutoff = datetime.now(UTC).timestamp() - TTL_SECONDS
        keep = MAX_RUNS - room_for
        for position, run in enumerate(finished):
            if position >= keep or datetime.fromisoformat(run.created_at).timestamp() < cutoff:
                self.storage.delete_run(run.run_id)
