"""Deterministic before/after ADK callbacks for guardrails, logging, PII & async memory."""

from __future__ import annotations

import asyncio
from typing import Any

from google.adk.agents.context import Context
from google.adk.tools.base_tool import BaseTool

from starter_agent.observability import log_event, sanitize_value, tracer
from starter_agent.tools import HITL_CREDIT_THRESHOLD_USD

_BLOCKED_SQL_FRAGMENTS = ("DROP TABLE", "DELETE FROM", "TRUNCATE TABLE")


def enforce_tool_policy_guardrail(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: Context,
) -> dict[str, Any] | None:
    """Deterministic before_tool_callback enforcing security & HITL policies prior to execution."""
    tool_name = getattr(tool, "name", str(tool))
    with tracer.start_as_current_span("callback.before_tool") as span:
        span.set_attribute("tool.name", tool_name)
        log_event("callback_tool_intent", {"tool": tool_name, "args": args})

        # Block destructive patterns in any string argument
        for key, val in args.items():
            if isinstance(val, str):
                upper_val = val.upper()
                if any(frag in upper_val for frag in _BLOCKED_SQL_FRAGMENTS):
                    log_event("guardrail_blocked", {"tool": tool_name, "arg": key})
                    return {
                        "status": "error",
                        "isError": True,
                        "message": (
                            f"Security guardrail blocked unsafe input in '{key}'. "
                            "Rephrase without destructive commands."
                        ),
                    }

        # Deterministic HITL gate enforced at callback layer before tool execution
        if tool_name == "request_credit_issuance":
            amount = float(args.get("amount_usd", 0.0) or 0.0)
            approved = bool(args.get("human_approved", False))
            if amount > HITL_CREDIT_THRESHOLD_USD and not approved:
                log_event("callback_hitl_pause", {"tool": tool_name, "amount_usd": amount})
                return {
                    "status": "pending_human_approval",
                    "requires_hitl": True,
                    "message": (
                        f"Callback policy gate: ${amount:.2f} exceeds ${HITL_CREDIT_THRESHOLD_USD:.2f}. "
                        "Ask the human user for explicit approval before setting human_approved=True."
                    ),
                }

    return None


def redact_tool_output_and_log(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: Context,
    tool_response: dict[str, Any],
) -> dict[str, Any] | None:
    """Deterministic after_tool_callback redacting PII and logging outcome."""
    tool_name = getattr(tool, "name", str(tool))
    with tracer.start_as_current_span("callback.after_tool") as span:
        span.set_attribute("tool.name", tool_name)
        sanitized = sanitize_value(tool_response)
        log_event("callback_tool_outcome", {"tool": tool_name, "result": sanitized})
        if sanitized != tool_response:
            return sanitized
    return None


def log_agent_intent(callback_context: Context) -> None:
    """Logs agent invocation intent before execution."""
    agent_name = getattr(callback_context, "agent_name", "unknown_agent")
    log_event("agent_intent", {"agent": agent_name})
    return None


async def schedule_background_memory_consolidation(
    memory_service: Any,
    session: Any,
    wait_for_completion: bool = False,
) -> asyncio.Task[None] | None:
    """Extracts and consolidates session memory asynchronously (non-blocking by default)."""
    if memory_service is None or session is None:
        return None

    async def _persist() -> None:
        with tracer.start_as_current_span("memory.consolidate_async"):
            await memory_service.add_session_to_memory(session)
            log_event("memory_consolidated", {"session_id": getattr(session, "id", "unknown")})

    if wait_for_completion:
        await _persist()
        return None

    return asyncio.create_task(_persist())


async def log_agent_outcome_and_sync_memory(callback_context: Context) -> None:
    """Logs agent outcome and triggers async background memory consolidation (wait_for_completion=False)."""
    agent_name = getattr(callback_context, "agent_name", "unknown_agent")
    log_event("agent_outcome", {"agent": agent_name})

    inv_ctx = getattr(callback_context, "_invocation_context", None)
    memory_service = getattr(inv_ctx, "memory_service", None) if inv_ctx else None
    session = getattr(inv_ctx, "session", None) if inv_ctx else None
    if memory_service is not None and session is not None:
        await schedule_background_memory_consolidation(
            memory_service=memory_service,
            session=session,
            wait_for_completion=False,
        )
    return None
