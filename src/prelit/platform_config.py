"""Managed-platform config layer (Vertex-shaped, locally implemented).

Production AI platforms — Vertex AI is the reference shape for this
target — are consumed through *configuration*, not bespoke wiring:

- a **model catalog** (Model Garden shape): named model entries with
  endpoint ids, capability flags and per-model quota limits;
- **agent composition** (Agent Builder shape): agents declared as data —
  which model, which prompt artifact, which tools, which safety settings;
- a **vector index config** (Vector Search shape): index parameters for
  managed retrieval;
- **safety / grounding settings**: content-safety thresholds and a
  grounding requirement applied uniformly to every agent.

This module implements that config *shape* in-repo: providers are declared
in a versioned JSON config (`config/platform.json`), validated on load,
and resolved into the runtime objects the pipeline uses (tier routing,
model names, prompt versions). The only provider implementation shipped
is `local-stub`, which runs the deterministic stub tiers offline at $0.

HONEST SCOPE: this is a local emulation of the managed-platform *pattern*.
No GCP / Vertex AI API is called, no cloud SDK is used, and nothing here
is a claim of Vertex AI production use. The point is that the pipeline's
platform concerns — model choice, quotas, safety settings, prompt
versions — are configuration, exactly as they would be against a real
managed platform.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from pathlib import Path

class PlatformConfigError(ValueError):
    pass

SAFETY_CATEGORIES = ("harassment", "hate_speech", "sexually_explicit", "dangerous_content")
THRESHOLDS = ("BLOCK_NONE", "BLOCK_ONLY_HIGH", "BLOCK_MEDIUM_AND_ABOVE", "BLOCK_LOW_AND_ABOVE")

@dataclass
class ModelEntry:
    model_id: str
    endpoint: str
    tier: str                      # local tier this model maps to (small|large)
    capabilities: list[str] = field(default_factory=list)
    quota: dict = field(default_factory=dict)   # {requests_per_minute, max_tokens_per_request}

@dataclass
class AgentEntry:
    agent_id: str
    stage: str
    model_id: str
    prompt_id: str
    tools: list[str] = field(default_factory=list)

@dataclass
class PlatformConfig:
    version: str
    provider: str
    models: dict[str, ModelEntry]
    agents: dict[str, AgentEntry]
    safety: dict                   # category -> threshold
    grounding_required: bool
    vector_index: dict             # {name, dimensions, distance_measure, algorithm}
    quotas: dict                   # provider-level {requests_per_minute, daily_token_budget}

    def model_for_stage(self, stage: str) -> ModelEntry:
        for a in self.agents.values():
            if a.stage == stage:
                return self.models[a.model_id]
        raise PlatformConfigError(f"no agent configured for stage {stage}")

    def agent_for_stage(self, stage: str) -> AgentEntry:
        for a in self.agents.values():
            if a.stage == stage:
                return a
        raise PlatformConfigError(f"no agent configured for stage {stage}")

    def summary(self) -> dict:
        return {"version": self.version, "provider": self.provider,
                "models": sorted(self.models), "agents": sorted(self.agents),
                "grounding_required": self.grounding_required,
                "vector_index": self.vector_index.get("name", "")}

def load_platform_config(path: str | Path) -> PlatformConfig:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    models = {}
    for m in raw["models"]:
        e = ModelEntry(m["model_id"], m["endpoint"], m["tier"],
                       list(m.get("capabilities", [])), dict(m.get("quota", {})))
        if e.tier not in ("small", "large"):
            raise PlatformConfigError(f"model {e.model_id}: unknown tier {e.tier}")
        models[e.model_id] = e
    agents = {}
    for a in raw["agents"]:
        e = AgentEntry(a["agent_id"], a["stage"], a["model_id"], a["prompt_id"],
                       list(a.get("tools", [])))
        if e.model_id not in models:
            raise PlatformConfigError(f"agent {e.agent_id}: unknown model {e.model_id}")
        agents[e.agent_id] = e
    safety = dict(raw.get("safety", {}))
    for cat, thr in safety.items():
        if cat not in SAFETY_CATEGORIES:
            raise PlatformConfigError(f"unknown safety category {cat}")
        if thr not in THRESHOLDS:
            raise PlatformConfigError(f"unknown safety threshold {thr}")
    return PlatformConfig(raw["version"], raw["provider"], models, agents, safety,
                          bool(raw.get("grounding_required", False)),
                          dict(raw.get("vector_index", {})), dict(raw.get("quotas", {})))

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "platform.json"

def default_config() -> PlatformConfig:
    return load_platform_config(DEFAULT_CONFIG_PATH)
