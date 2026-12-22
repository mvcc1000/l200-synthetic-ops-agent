"""Synthetic verb-led tools with Pydantic schema validation and HITL guardrails."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starter_agent.observability import log_event, redact_pii, tracer
from starter_agent.schemas import (
    CreditIssuanceInput,
    CreditIssuanceOutput,
    IncidentLookupOutput,
    IncidentRecord,
    ResolutionNoteOutput,
    RunbookEntry,
    RunbookLookupOutput,
)

HITL_CREDIT_THRESHOLD_USD = 100.0

# Strictly synthetic toy incident catalog (100% fictional)
_SYNTHETIC_TICKETS: dict[str, dict[str, Any]] = {
    "INC-1001": {
        "ticket_id": "INC-1001",
        "service": "checkout-api",
        "severity": "P2",
        "status": "OPEN",
        "estimated_refund_usd": 45.0,
        "summary": "Intermittent HTTP 504 timeout on retryable checkout call.",
    },
    "INC-1002": {
        "ticket_id": "INC-1002",
        "service": "ledger-worker",
        "severity": "P1",
        "status": "OPEN",
        "estimated_refund_usd": 750.0,
        "summary": "Duplicate invoice batch detected; requires human sign-off > $100.",
    },
}

# Grounded synthetic runbooks (local grounding source with zero external PII)
_SYNTHETIC_RUNBOOKS: dict[str, dict[str, Any]] = {
    "checkout-api": {
        "runbook_id": "RB-CHK-01",
        "service": "checkout-api",
        "title": "Checkout API 504 Gateway Timeout Triage",
        "steps": [
            "Verify idempotency key deduplication on upstream gateway.",
            "Inspect retry backoff latency percentiles over the last 15 minutes.",
            "Issue credit <= $100 autonomously if duplicate charge is confirmed.",
        ],
        "max_autonomous_credit_usd": 100.0,
    },
    "ledger-worker": {
        "runbook_id": "RB-LDG-02",
        "service": "ledger-worker",
        "title": "Ledger Worker Duplicate Batch Recovery",
        "steps": [
            "Pause scheduled invoice batch worker before replaying events.",
            "Reconcile batch checksum against synthetic ledger snapshot.",
            "Request explicit human approval for credits > $100.00.",
        ],
        "max_autonomous_credit_usd": 100.0,
    },
}

_RECORDED_NOTES: list[dict[str, str]] = []


def lookup_synthetic_incident(
    ticket_id: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Retrieves status, severity, and refund estimate for a synthetic incident ticket.

    Args:
        ticket_id: Exact ticket identifier in format 'INC-XXXX' (e.g., 'INC-1001').
        tool_context: Optional ADK tool context for updating session state keys.

    Returns:
        Validated IncidentLookupOutput dictionary with 'status', optional 'incident',
        and actionable recovery guidance if the ticket_id is missing or malformed.
    """
    with tracer.start_as_current_span("tool.lookup_synthetic_incident") as span:
        normalized = ticket_id.strip().upper()
        span.set_attribute("ticket.id", normalized)
        log_event("tool_intent", {"tool": "lookup_synthetic_incident", "ticket_id": normalized})

        raw_record = _SYNTHETIC_TICKETS.get(normalized)
        if not raw_record:
            available = ", ".join(sorted(_SYNTHETIC_TICKETS.keys()))
            log_event("tool_outcome", {"tool": "lookup_synthetic_incident", "status": "not_found"})
            return IncidentLookupOutput(
                status="error",
                isError=True,
                message=(
                    f"Ticket '{normalized}' was not found. Ask the user to verify the "
                    f"ticket ID or choose from valid sample IDs: {available}."
                ),
            ).model_dump()

        record = IncidentRecord(**raw_record)
        if tool_context is not None:
            tool_context.state["ACTIVE_TICKET_ID"] = record.ticket_id
            tool_context.state["ACTIVE_SERVICE"] = record.service

        log_event("tool_outcome", {"tool": "lookup_synthetic_incident", "status": "ok"})
        return IncidentLookupOutput(status="ok", incident=record).model_dump()


def search_synthetic_runbook(
    service_name: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Searches synthetic operational runbooks for a target microservice.

    Args:
        service_name: Microservice name (allowed: 'checkout-api', 'ledger-worker').
        tool_context: Optional ADK tool context to persist TRIAGE_FINDINGS state.

    Returns:
        Validated RunbookLookupOutput dictionary with remediation steps or recovery hint.
    """
    with tracer.start_as_current_span("tool.search_synthetic_runbook") as span:
        normalized = service_name.strip().lower()
        span.set_attribute("service.name", normalized)
        log_event("tool_intent", {"tool": "search_synthetic_runbook", "service": normalized})

        raw_rb = _SYNTHETIC_RUNBOOKS.get(normalized)
        if not raw_rb:
            available = ", ".join(sorted(_SYNTHETIC_RUNBOOKS.keys()))
            log_event("tool_outcome", {"tool": "search_synthetic_runbook", "status": "not_found"})
            return RunbookLookupOutput(
                status="error",
                isError=True,
                message=(
                    f"No runbook found for '{normalized}'. Call lookup_synthetic_incident first "
                    f"or specify a valid service: {available}."
                ),
            ).model_dump()

        entry = RunbookEntry(**raw_rb)
        if tool_context is not None:
            tool_context.state["TRIAGE_FINDINGS"] = f"{entry.runbook_id}: {entry.title}"

        log_event("tool_outcome", {"tool": "search_synthetic_runbook", "status": "ok"})
        return RunbookLookupOutput(status="ok", runbook=entry).model_dump()


def request_credit_issuance(
    ticket_id: str,
    amount_usd: float,
    reason: str,
    human_approved: bool = False,
) -> dict[str, Any]:
    """Requests a synthetic customer credit with a deterministic $100 HITL guardrail.

    Args:
        ticket_id: Valid incident ID in format 'INC-XXXX' (e.g., 'INC-1001').
        amount_usd: Credit amount in USD (must be > 0 and <= 10000).
        reason: Brief justification for the credit (3-300 chars; PII is redacted).
        human_approved: Set to True ONLY after explicit human confirmation for > $100.

    Returns:
        Validated CreditIssuanceOutput dictionary ('approved', 'pending_human_approval', or 'error').
    """
    with tracer.start_as_current_span("tool.request_credit_issuance") as span:
        normalized_ticket = ticket_id.strip().upper()
        span.set_attribute("ticket.id", normalized_ticket)
        span.set_attribute("credit.amount_usd", amount_usd)
        log_event(
            "tool_intent",
            {
                "tool": "request_credit_issuance",
                "ticket_id": normalized_ticket,
                "amount_usd": amount_usd,
            },
        )

        try:
            validated = CreditIssuanceInput(
                ticket_id=normalized_ticket,
                amount_usd=amount_usd,
                reason=reason.strip(),
                human_approved=human_approved,
            )
        except ValidationError as exc:
            log_event("tool_outcome", {"tool": "request_credit_issuance", "status": "validation_error"})
            return CreditIssuanceOutput(
                status="error",
                isError=True,
                message=(
                    f"Invalid credit request parameters ({exc.errors()[0]['msg']}). "
                    "Provide ticket_id 'INC-XXXX', amount_usd > 0, and a clear reason."
                ),
            ).model_dump()

        if validated.amount_usd > HITL_CREDIT_THRESHOLD_USD and not validated.human_approved:
            log_event(
                "hitl_pause",
                {"ticket_id": validated.ticket_id, "amount_usd": validated.amount_usd},
            )
            return CreditIssuanceOutput(
                status="pending_human_approval",
                requires_hitl=True,
                ticket_id=validated.ticket_id,
                amount_usd=round(validated.amount_usd, 2),
                reason=redact_pii(validated.reason),
                message=(
                    f"Policy gate triggered: ${validated.amount_usd:.2f} exceeds the "
                    f"${HITL_CREDIT_THRESHOLD_USD:.2f} autonomous limit. Summarize the ticket, "
                    "amount, and reason and ask the human user for explicit confirmation before "
                    "re-invoking with human_approved=True."
                ),
            ).model_dump()

        sanitized_reason = redact_pii(validated.reason)
        log_event("tool_outcome", {"tool": "request_credit_issuance", "status": "approved"})
        return CreditIssuanceOutput(
            status="approved",
            ticket_id=validated.ticket_id,
            amount_usd=round(validated.amount_usd, 2),
            reason=sanitized_reason,
        ).model_dump()


def record_resolution_note(
    ticket_id: str,
    note: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Records a PII-redacted synthetic resolution summary for an incident ticket.

    Args:
        ticket_id: Valid incident ID in format 'INC-XXXX'.
        note: Summary of triage outcome and remediation action taken.
        tool_context: Optional ADK tool context for recording session state.

    Returns:
        Validated ResolutionNoteOutput dictionary with redacted note text.
    """
    with tracer.start_as_current_span("tool.record_resolution_note") as span:
        normalized = ticket_id.strip().upper()
        span.set_attribute("ticket.id", normalized)
        log_event("tool_intent", {"tool": "record_resolution_note", "ticket_id": normalized})

        if normalized not in _SYNTHETIC_TICKETS:
            available = ", ".join(sorted(_SYNTHETIC_TICKETS.keys()))
            return ResolutionNoteOutput(
                status="error",
                isError=True,
                message=(
                    f"Cannot record note: unknown ticket '{normalized}'. "
                    f"Verify ticket ID via lookup_synthetic_incident ({available})."
                ),
            ).model_dump()

        clean_note = redact_pii(note.strip())
        _RECORDED_NOTES.append({"ticket_id": normalized, "note": clean_note})
        if tool_context is not None:
            tool_context.state["LAST_RESOLUTION_NOTE"] = clean_note

        log_event("tool_outcome", {"tool": "record_resolution_note", "status": "recorded"})
        return ResolutionNoteOutput(
            status="recorded",
            ticket_id=normalized,
            sanitized_note=clean_note,
        ).model_dump()
