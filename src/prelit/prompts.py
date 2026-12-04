"""Prompt-version registry.

Prompts are versioned repo artifacts, not strings scattered through code.
Every prompt has a stable id and a semantic version; the text of each
version is committed in this module, and its sha256 content hash is
computed at import. A change to a prompt's text REQUIRES a version bump:
re-registering the same (id, version) with different text raises — the
same immutability rule the dataset registry applies to eval data
(checkpoint-eval-agent pattern).

Pipeline stage traces record `prompt_id`, `prompt_version` and
`prompt_hash` for every stage that renders a prompt, so any historical
run can be tied to the exact prompt text that produced it.
"""
from __future__ import annotations
import hashlib
from dataclasses import dataclass

class PromptError(ValueError):
    pass

def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

@dataclass(frozen=True)
class PromptVersion:
    prompt_id: str
    version: str
    text: str
    stage: str
    @property
    def hash(self) -> str:
        return prompt_hash(self.text)

class PromptRegistry:
    def __init__(self):
        self._p: dict[tuple[str, str], PromptVersion] = {}
        self._latest: dict[str, str] = {}

    def register(self, pv: PromptVersion) -> PromptVersion:
        key = (pv.prompt_id, pv.version)
        if key in self._p and self._p[key].text != pv.text:
            raise PromptError(
                f"prompt {key} already registered with different text; bump the version")
        self._p[key] = pv
        cur = self._latest.get(pv.prompt_id)
        if cur is None or pv.version > cur:
            self._latest[pv.prompt_id] = pv.version
        return pv

    def get(self, prompt_id: str, version: str | None = None) -> PromptVersion:
        v = version or self._latest[prompt_id]
        return self._p[(prompt_id, v)]

    def versions(self, prompt_id: str) -> list[str]:
        return sorted(v for (pid, v) in self._p if pid == prompt_id)

    def all(self) -> list[PromptVersion]:
        return [self._p[k] for k in sorted(self._p)]

    def manifest(self) -> list[dict]:
        """Serializable registry snapshot for traces, API and the demo."""
        return [{"prompt_id": pv.prompt_id, "version": pv.version, "stage": pv.stage,
                 "hash": pv.hash} for pv in self.all()]

INTAKE_INSTRUCTIONS_V1 = (
    "Extract a structured PI case file from the intake transcript and form JSON."
)
DEMAND_INSTRUCTIONS_V1 = (
    "Draft a demand narrative using ONLY the supplied chronology and bills; cite every claim."
)

REGISTRY = PromptRegistry()
REGISTRY.register(PromptVersion("intake.extract", "1.0.0", INTAKE_INSTRUCTIONS_V1, "intake"))
REGISTRY.register(PromptVersion("demand.draft", "1.0.0", DEMAND_INSTRUCTIONS_V1, "demand"))

def stage_prompt(stage: str) -> PromptVersion | None:
    """The current prompt artifact for a pipeline stage, if the stage has one."""
    for pv in REGISTRY.all():
        if pv.stage == stage and REGISTRY.get(pv.prompt_id) is pv:
            return pv
    return None
