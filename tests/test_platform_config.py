import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from prelit.platform_config import (load_platform_config, default_config,
                                    PlatformConfigError)

ROOT = Path(__file__).resolve().parents[1]

def test_default_config_loads_and_resolves_stages():
    cfg = default_config()
    assert cfg.provider == "local-stub"
    assert cfg.model_for_stage("intake").model_id == "stub-small-v1"
    assert cfg.model_for_stage("demand").tier == "large"
    assert cfg.agent_for_stage("demand").prompt_id == "demand.draft"
    assert cfg.grounding_required is True
    assert cfg.vector_index["name"] == "prelit-doc-chunks"
    assert set(cfg.safety) == {"harassment", "hate_speech", "sexually_explicit", "dangerous_content"}

def test_config_names_match_the_stub_tiers_actually_used():
    from prelit.stub_tiers import TIERS
    cfg = default_config()
    for entry in cfg.models.values():
        assert TIERS[entry.tier]["model"] == entry.model_id

def test_bad_configs_are_rejected(tmp_path):
    import json
    raw = json.loads((ROOT / "config" / "platform.json").read_text())
    raw["agents"][0]["model_id"] = "nope"
    p = tmp_path / "bad.json"; p.write_text(json.dumps(raw))
    with pytest.raises(PlatformConfigError):
        load_platform_config(p)
    raw = json.loads((ROOT / "config" / "platform.json").read_text())
    raw["safety"]["harassment"] = "SOMETIMES"
    p.write_text(json.dumps(raw))
    with pytest.raises(PlatformConfigError):
        load_platform_config(p)
