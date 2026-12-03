"""MCP-style allowlisted tool layer.

Each pipeline stage may call ONLY the tools on its allowlist; any other
call raises PermissionError and is counted as a permission violation.
The same functions are also exposed over a real MCP stdio server in
``prelit.mcp_server`` (FastMCP) for external clients; in-process callers
go through :class:`ToolGate`, which is what the pipeline and eval use.
"""
from __future__ import annotations

ALLOWLISTS: dict[str, list[str]] = {
    "intake": ["read_intake_form", "read_transcript", "compute_sol"],
    "browser": ["portal_login", "portal_search", "portal_fetch_page", "portal_download_record"],
    "documents": ["read_medical_doc", "read_bill_doc", "flag_gap", "flag_anomaly"],
    "demand": ["read_chronology", "read_bills", "draft_narrative"],
    "review": ["store_human_verdict", "propose_eval_case"],
}

class ToolGate:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.violations: list[dict] = []
    def check(self, stage: str, tool: str) -> None:
        allowed = ALLOWLISTS.get(stage, [])
        self.calls.append({"stage": stage, "tool": tool})
        if tool not in allowed:
            self.violations.append({"stage": stage, "tool": tool})
            raise PermissionError(f"tool {tool!r} is not allowlisted for stage {stage!r}")
    def call(self, stage: str, tool: str, fn, *args, **kwargs):
        self.check(stage, tool)
        return fn(*args, **kwargs)
