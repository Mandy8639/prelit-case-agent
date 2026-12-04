"""Pydantic AI agents for the pipeline.

Both agents are real `pydantic_ai.Agent` objects. In the default stub mode
they run on `FunctionModel` implementations backed by deterministic
extractors/builders, so the full agent machinery (structured output
validation, tool-call protocol, run results) executes offline at $0.
Tier routing: intake uses the SMALL tier, demand drafting the LARGE tier.
"""
from __future__ import annotations
import json
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from .extract import extract_fields, parse_payload
from .demand_logic import build_demand_claims
from .prompts import REGISTRY

# Prompt text lives in the versioned prompt registry (prelit.prompts);
# the agents render the current registered version of their artifact.
_INTAKE_PROMPT = REGISTRY.get("intake.extract")
_DEMAND_PROMPT = REGISTRY.get("demand.draft")

class IntakeExtraction(BaseModel):
    incident_type: str = ""
    incident_date: str = ""
    state: str = ""
    liability_signal: str = ""
    injuries: list[str] = Field(default_factory=list)
    treatment_providers: list[str] = Field(default_factory=list)
    insurer: str = ""
    confidence: float = 0.0
    field_sources: dict[str, str] = Field(default_factory=dict)

class DemandOutput(BaseModel):
    narrative: str = ""
    claims: list[dict] = Field(default_factory=list)

def _last_user_text(messages) -> str:
    for msg in reversed(messages):
        for part in getattr(msg, "parts", []):
            content = getattr(part, "content", None)
            if isinstance(content, str):
                return content
    return ""

def _intake_stub(messages, info) -> ModelResponse:
    payload = parse_payload(_last_user_text(messages))
    fields = extract_fields(payload.get("transcript", ""), payload.get("form", {}))
    return ModelResponse(parts=[ToolCallPart(tool_name="final_result", args=fields)])

def _demand_stub(messages, info) -> ModelResponse:
    payload = parse_payload(_last_user_text(messages))
    built = build_demand_claims(payload["case_file"], payload["chronology"],
                                payload["transcript"], payload["documents"])
    return ModelResponse(parts=[ToolCallPart(tool_name="final_result", args=built)])

intake_agent = Agent(
    FunctionModel(_intake_stub, model_name="stub-small-v1"),
    output_type=IntakeExtraction,
    instructions=_INTAKE_PROMPT.text,
)
demand_agent = Agent(
    FunctionModel(_demand_stub, model_name="stub-large-v1"),
    output_type=DemandOutput,
    instructions=_DEMAND_PROMPT.text,
)

def run_intake_agent(transcript: str, form: dict) -> IntakeExtraction:
    prompt = "Intake payload JSON:\n" + json.dumps({"transcript": transcript, "form": form})
    return intake_agent.run_sync(prompt).output

def run_demand_agent(case_file: dict, chronology: dict, transcript: str, documents: list[dict]) -> DemandOutput:
    prompt = "Demand payload JSON:\n" + json.dumps(
        {"case_file": case_file, "chronology": chronology,
         "transcript": transcript, "documents": documents})
    return demand_agent.run_sync(prompt).output
