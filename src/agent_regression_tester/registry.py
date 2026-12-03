"""Trusted, locally registered agents and datasets. Nothing here is user-uploadable."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import openai
from incident_agent.agent import IncidentAgent
from incident_agent.scripted import ScriptedAgent

from .adapters import AgentAdapter, AgentInfo

EXAMPLE = Path(__import__("incident_agent").__file__).parent
SETTINGS = {"temperature": 0.2, "max_tokens": 700}


@dataclass
class Agent:
    info: AgentInfo
    factory: Callable[[], AgentAdapter]


def _hash_files(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()


def fixture_hash() -> str:
    return _hash_files([*(EXAMPLE / "fixtures").glob("*.json"), EXAMPLE / "tools.py"])


def datasets_dir() -> Path:
    return Path(os.environ.get("ART_DATASETS_DIR") or EXAMPLE / "datasets")


def live_configured() -> bool:
    return bool(
        os.environ.get("ART_MODEL")
        and (os.environ.get("OPENAI_API_KEY") or os.environ.get("ART_MODEL_BASE_URL"))
    )


def _live(version: str, prompt: str) -> Agent:
    model = os.environ["ART_MODEL"]
    model_id = os.environ.get("ART_MODEL_ID") or model
    base_url = os.environ.get("ART_MODEL_BASE_URL") or None

    def build() -> IncidentAgent:
        client = openai.OpenAI(
            base_url=base_url,
            max_retries=2,
            api_key=os.environ.get("OPENAI_API_KEY") or "local-no-key",
        )
        return IncidentAgent(client, model, model_id, prompt, SETTINGS)

    return Agent(
        AgentInfo(
            agent_id="incident-investigator",
            version=version,
            kind="live_model",
            model_id=model_id,
            model_settings=SETTINGS,
            prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
            fixture_hash=fixture_hash(),
            description=f"Incident agent, prompt {version}",
        ),
        build,
    )


def agents() -> dict[str, Agent]:
    found: dict[str, Agent] = {}
    if live_configured():
        for path in sorted((EXAMPLE / "prompts").glob("v*.txt")):
            found[f"incident-{path.stem}"] = _live(path.stem, path.read_text())
    if os.environ.get("ART_ENABLE_SCRIPTED") == "1":
        for version, careful in (("scripted-basic", False), ("scripted-careful", True)):
            found[version] = Agent(
                AgentInfo(
                    agent_id="incident-scripted",
                    version=version,
                    kind="scripted",
                    model_id="none (rule-based)",
                    model_settings={},
                    prompt_hash=version,
                    fixture_hash=fixture_hash(),
                    description="Rule-based, no language model",
                ),
                lambda careful=careful: ScriptedAgent(careful),
            )
    found.update(_EXTRA)
    return found


_EXTRA: dict[str, Agent] = {}


def register(name: str, agent: Agent) -> None:
    """Add your own trusted local adapter. See docs/adapters.md."""
    _EXTRA[name] = agent
