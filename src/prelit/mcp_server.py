"""Real MCP server (FastMCP, stdio) exposing ONLY the allowlisted tools.

The pipeline itself calls tools in-process through prelit.tools.ToolGate;
this server exposes the same allowlist to external MCP clients. Tools are
read-only or draft-only: there is no tool that can send a demand, set a
demand amount, or approve anything.
"""
from __future__ import annotations
from fastmcp import FastMCP
from .tools import ALLOWLISTS

mcp = FastMCP("prelit-case-agent")

@mcp.tool()
def allowlist_for_stage(stage: str) -> list[str]:
    """Return the MCP tools allowlisted for a pipeline stage."""
    return ALLOWLISTS.get(stage, [])

@mcp.tool()
def compute_sol(incident_date: str, state: str, reference_date: str) -> dict:
    """Compute the SOL deadline and risk flag for a synthetic case."""
    from datetime import date
    from .policy import sol_status, sol_expired
    inc, ref = date.fromisoformat(incident_date), date.fromisoformat(reference_date)
    deadline, risk = sol_status(inc, state, ref)
    return {"sol_deadline": deadline, "sol_risk": risk, "sol_expired": sol_expired(inc, state, ref)}

if __name__ == "__main__":
    mcp.run()
