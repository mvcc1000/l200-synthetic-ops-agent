"""Pydantic v2 input/output schemas for deterministic tool validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class IncidentRecord(BaseModel):
    """Structured synthetic incident metadata."""

    ticket_id: str = Field(..., pattern=r"^INC-\d{4}$")
    service: str
    severity: Literal["P1", "P2", "P3"]
    status: Literal["OPEN", "MITIGATED", "CLOSED"]
    estimated_refund_usd: float = Field(..., ge=0.0)
    summary: str


class IncidentLookupOutput(BaseModel):
    """Structured response for lookup_synthetic_incident."""

    status: Literal["ok", "error"]
    isError: bool = False
    incident: IncidentRecord | None = None
    message: str = ""


class RunbookEntry(BaseModel):
    """Grounded synthetic runbook guidance."""

    runbook_id: str
    service: str
    title: str
    steps: list[str]
    max_autonomous_credit_usd: float = 100.0


class RunbookLookupOutput(BaseModel):
    """Structured response for search_synthetic_runbook."""

    status: Literal["ok", "error"]
    isError: bool = False
    runbook: RunbookEntry | None = None
    message: str = ""


class CreditIssuanceInput(BaseModel):
    """Validated parameters for synthetic credit issuance."""

    ticket_id: str = Field(..., pattern=r"^INC-\d{4}$")
    amount_usd: float = Field(..., gt=0.0, le=10000.0)
    reason: str = Field(..., min_length=3, max_length=300)
    human_approved: bool = False


class CreditIssuanceOutput(BaseModel):
    """Structured response for request_credit_issuance."""

    status: Literal["approved", "pending_human_approval", "error"]
    isError: bool = False
    requires_hitl: bool = False
    ticket_id: str = ""
    amount_usd: float | None = None
    reason: str = ""
    message: str = ""


class ResolutionNoteOutput(BaseModel):
    """Structured response for record_resolution_note."""

    status: Literal["recorded", "error"]
    isError: bool = False
    ticket_id: str = ""
    sanitized_note: str = ""
    message: str = ""
