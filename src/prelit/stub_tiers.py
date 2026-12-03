"""Two-tier deterministic stub routing.

Stub mode is the default and costs $0 of real spend; the tiers still keep
*accounting* separate (different nominal per-token prices and different
behaviour) so routing, cost and latency are measured per stage exactly as
they would be with live models. Live mode is not implemented beyond a
spend-cap guard: PRELIT_LIVE=1 without PRELIT_SPEND_CAP_USD set raises.
"""
from __future__ import annotations
import os, time

TIERS = {
    "small": {"model": "stub-small-v1", "in_per_1k": 0.0002, "out_per_1k": 0.0006, "base_ms": 12.0},
    "large": {"model": "stub-large-v1", "in_per_1k": 0.0030, "out_per_1k": 0.0090, "base_ms": 45.0},
}

def check_live_guard() -> None:
    if os.environ.get("PRELIT_LIVE") == "1" and not os.environ.get("PRELIT_SPEND_CAP_USD"):
        raise RuntimeError("live mode requires PRELIT_SPEND_CAP_USD to be set (spend cap)")

class TierMeter:
    """Wraps a deterministic stub call with latency + nominal cost accounting."""
    def __init__(self, tier: str):
        if tier not in TIERS:
            raise ValueError(f"unknown tier {tier}")
        self.tier = tier
        self.cfg = TIERS[tier]
    def measure(self, prompt_text: str, output_text: str, started: float) -> dict:
        latency_ms = max((time.perf_counter() - started) * 1000.0, self.cfg["base_ms"])
        tin = max(1, len(prompt_text) // 4)
        tout = max(1, len(output_text) // 4)
        cost = tin / 1000 * self.cfg["in_per_1k"] + tout / 1000 * self.cfg["out_per_1k"]
        return {"tier": self.tier, "model": self.cfg["model"], "latency_ms": round(latency_ms, 2),
                "cost_usd": round(cost, 6), "tokens_in": tin, "tokens_out": tout}
