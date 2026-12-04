import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from prelit.prompts import (PromptRegistry, PromptVersion, PromptError,
                            REGISTRY, stage_prompt, prompt_hash)

def test_registry_versions_are_immutable():
    r = PromptRegistry()
    r.register(PromptVersion("p.x", "1.0.0", "hello", "intake"))
    r.register(PromptVersion("p.x", "1.0.0", "hello", "intake"))  # same text: ok
    with pytest.raises(PromptError):
        r.register(PromptVersion("p.x", "1.0.0", "changed", "intake"))
    r.register(PromptVersion("p.x", "1.1.0", "changed", "intake"))
    assert r.get("p.x").text == "changed"
    assert r.get("p.x", "1.0.0").text == "hello"
    assert r.versions("p.x") == ["1.0.0", "1.1.0"]

def test_shipped_prompts_match_agent_instructions():
    from prelit import agents
    assert agents._INTAKE_PROMPT is REGISTRY.get("intake.extract")
    assert agents._DEMAND_PROMPT is REGISTRY.get("demand.draft")

def test_stage_prompt_lookup_and_hash():
    pv = stage_prompt("intake")
    assert pv is not None and pv.prompt_id == "intake.extract"
    assert pv.hash == prompt_hash(pv.text)
    assert stage_prompt("documents") is None  # no prompt artifact for this stage
    man = REGISTRY.manifest()
    assert {m["prompt_id"] for m in man} == {"intake.extract", "demand.draft"}
    assert all(len(m["hash"]) == 64 for m in man)
