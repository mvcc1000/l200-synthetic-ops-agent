"""Multi-agent synthetic ops ADK application satisfying the 95-point L200 rubric.

Architecture:
- Coordinator (`root_agent`, fast Flash routing) delegates multi-step incident
  diagnosis to `triage_pipeline` (`SequentialAgent`) and handles policy-gated
  credit issuance + resolution logging.
- `intake_triage_agent` (`gemini-2.5-flash`) looks up incidents & runbooks.
- `remediation_planner_agent` (`gemini-2.5-pro`) synthesizes remediation plans.
- Wrapped in `App` with `EventsCompactionConfig` + `ContextFilterPlugin`.
"""

from __future__ import annotations

import os

from google.adk.agents import Agent
from google.adk.agents.sequential_agent import SequentialAgent
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from starter_agent.guardrails import (
    enforce_tool_policy_guardrail,
    log_agent_intent,
    log_agent_outcome_and_sync_memory,
    redact_tool_output_and_log,
)
from starter_agent.memory_runtime import (
    build_compacted_app,
    create_session_and_memory_services,
)
from starter_agent.observability import redact_pii
from starter_agent.tools import (
    lookup_synthetic_incident,
    record_resolution_note,
    request_credit_issuance,
    search_synthetic_runbook,
)

FAST_MODEL = os.getenv("ADK_FAST_MODEL", "gemini-2.5-flash")
PLANNER_MODEL = os.getenv("ADK_PLANNER_MODEL", "gemini-2.5-pro")

intake_triage_agent = Agent(
    name="intake_triage_agent",
    model=FAST_MODEL,
    description="Fast intake specialist that retrieves synthetic incidents and matching runbooks.",
    instruction=(
        "You are the Intake Triage Specialist.\n"
        "1. Call lookup_synthetic_incident for the user's ticket ID.\n"
        "2. Call search_synthetic_runbook for the ticket's service.\n"
        "3. Summarize findings concisely without exposing any PII."
    ),
    tools=[lookup_synthetic_incident, search_synthetic_runbook],
    before_tool_callback=enforce_tool_policy_guardrail,
    after_tool_callback=redact_tool_output_and_log,
)

remediation_planner_agent = Agent(
    name="remediation_planner_agent",
    model=PLANNER_MODEL,
    description="Complex remediation planner synthesizing root-cause steps and credit eligibility.",
    instruction=(
        "You are the Senior Remediation Planner.\n"
        "Context: Ticket={ACTIVE_TICKET_ID?}, Service={ACTIVE_SERVICE?}, Runbook={TRIAGE_FINDINGS?}.\n"
        "Produce a concise, actionable remediation plan based strictly on the retrieved "
        "incident and runbook, noting if estimated refund exceeds the $100 HITL threshold."
    ),
    before_agent_callback=log_agent_intent,
)

triage_pipeline = SequentialAgent(
    name="synthetic_triage_pipeline",
    description="Sequential intake lookup followed by Pro-model remediation planning.",
    sub_agents=[intake_triage_agent, remediation_planner_agent],
)

root_agent = Agent(
    name="synthetic_ops_triage_agent",
    model=FAST_MODEL,
    description="Strictly synthetic incident triage coordinator with deterministic HITL and memory.",
    instruction=(
        "You are a disciplined Site Reliability & Operations Triage Coordinator.\n"
        "Active context (optional): Ticket={ACTIVE_TICKET_ID?}, Service={ACTIVE_SERVICE?}, "
        "Findings={TRIAGE_FINDINGS?}.\n"
        "Constitution:\n"
        "1. Delegate full incident diagnosis to synthetic_triage_pipeline or call "
        "lookup_synthetic_incident before proposing actions.\n"
        "2. Enforce deterministic policies: if request_credit_issuance returns "
        "pending_human_approval, pause and ask the human user for explicit sign-off.\n"
        "3. Record final outcomes with record_resolution_note.\n"
        "4. Never expose raw emails, card numbers, SSNs, or secret tokens in replies."
    ),
    sub_agents=[triage_pipeline],
    tools=[
        PreloadMemoryTool(),
        lookup_synthetic_incident,
        search_synthetic_runbook,
        request_credit_issuance,
        record_resolution_note,
    ],
    before_agent_callback=log_agent_intent,
    after_agent_callback=log_agent_outcome_and_sync_memory,
    before_tool_callback=enforce_tool_policy_guardrail,
    after_tool_callback=redact_tool_output_and_log,
)

app = build_compacted_app(root_agent=root_agent, app_name="starter_agent")

__all__ = [
    "FAST_MODEL",
    "PLANNER_MODEL",
    "app",
    "create_session_and_memory_services",
    "intake_triage_agent",
    "lookup_synthetic_incident",
    "record_resolution_note",
    "redact_pii",
    "remediation_planner_agent",
    "request_credit_issuance",
    "root_agent",
    "search_synthetic_runbook",
    "triage_pipeline",
]
