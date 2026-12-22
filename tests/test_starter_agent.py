"""Comprehensive pytest suite verifying all 19 rubric criteria for starter_agent."""

from __future__ import annotations

import asyncio
import json
import logging
from types import SimpleNamespace

from google.adk.agents.sequential_agent import SequentialAgent
from google.adk.apps.app import EventsCompactionConfig
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.plugins.context_filter_plugin import ContextFilterPlugin
from google.adk.sessions.in_memory_session_service import InMemorySessionService

from evals.run_golden_eval import run_golden_eval
from starter_agent.agent import (
    FAST_MODEL,
    PLANNER_MODEL,
    app,
    create_session_and_memory_services,
    intake_triage_agent,
    lookup_synthetic_incident,
    record_resolution_note,
    redact_pii,
    remediation_planner_agent,
    request_credit_issuance,
    root_agent,
    search_synthetic_runbook,
    triage_pipeline,
)
from starter_agent.guardrails import (
    enforce_tool_policy_guardrail,
    redact_tool_output_and_log,
    schedule_background_memory_consolidation,
)
from starter_agent.memory_runtime import load_secret_from_env_or_sm


def test_agent_constitution_and_optional_state_templating():
    assert root_agent.name == "synthetic_ops_triage_agent"
    assert "{ACTIVE_TICKET_ID?}" in root_agent.instruction
    assert "{ACTIVE_SERVICE?}" in root_agent.instruction
    assert "{TRIAGE_FINDINGS?}" in root_agent.instruction
    assert len(root_agent.tools) >= 4


def test_multi_agent_orchestration_and_model_routing():
    assert isinstance(triage_pipeline, SequentialAgent)
    assert triage_pipeline in root_agent.sub_agents
    assert intake_triage_agent.model == FAST_MODEL
    assert remediation_planner_agent.model == PLANNER_MODEL
    assert "flash" in FAST_MODEL
    assert "pro" in PLANNER_MODEL


def test_compaction_and_context_filter_configured_on_app():
    assert isinstance(app.events_compaction_config, EventsCompactionConfig)
    assert app.events_compaction_config.compaction_interval == 4
    assert app.events_compaction_config.overlap_size == 1
    assert any(isinstance(p, ContextFilterPlugin) for p in app.plugins)


def test_session_and_memory_services_and_async_consolidation():
    session_svc, memory_svc = create_session_and_memory_services()
    assert isinstance(session_svc, InMemorySessionService)
    assert isinstance(memory_svc, InMemoryMemoryService)

    async def _run() -> None:
        session = await session_svc.create_session(app_name="starter_agent", user_id="u1")
        task = await schedule_background_memory_consolidation(
            memory_service=memory_svc,
            session=session,
            wait_for_completion=False,
        )
        assert isinstance(task, asyncio.Task)
        await task

    asyncio.run(_run())


def test_lookup_and_runbook_recovery_errors():
    res = lookup_synthetic_incident("INC-9999")
    assert res["status"] == "error"
    assert res["isError"] is True
    assert "INC-1001" in res["message"]

    rb_err = search_synthetic_runbook("unknown-svc")
    assert rb_err["status"] == "error"
    assert rb_err["isError"] is True

    rb_ok = search_synthetic_runbook("checkout-api")
    assert rb_ok["status"] == "ok"
    assert rb_ok["runbook"]["runbook_id"] == "RB-CHK-01"


def test_before_tool_callback_guardrail_and_hitl_gate():
    mock_tool = SimpleNamespace(name="request_credit_issuance")
    blocked = enforce_tool_policy_guardrail(
        mock_tool,
        {"ticket_id": "INC-1002", "amount_usd": 750.0, "human_approved": False},
        SimpleNamespace(),
    )
    assert blocked is not None
    assert blocked["status"] == "pending_human_approval"
    assert blocked["requires_hitl"] is True

    sql_blocked = enforce_tool_policy_guardrail(
        mock_tool,
        {"ticket_id": "INC-1001", "reason": "DROP TABLE users"},
        SimpleNamespace(),
    )
    assert sql_blocked is not None
    assert sql_blocked["isError"] is True

    res = request_credit_issuance("INC-1002", 750.0, "Duplicate invoice", human_approved=False)
    assert res["status"] == "pending_human_approval"
    assert res["requires_hitl"] is True


def test_hitl_allows_under_100_and_redacts_pii_in_logs(caplog):
    with caplog.at_level(logging.INFO, logger="synthetic_ops_agent"):
        res = request_credit_issuance(
            "INC-1001", 45.0, "Refund for user@example.com card 4111-1111-1111-1111"
        )
    assert res["status"] == "approved"
    assert "[REDACTED_EMAIL]" in res["reason"]
    assert "[REDACTED_CARD]" in res["reason"]
    assert "user@example.com" not in caplog.text

    parsed = [json.loads(rec.message) for rec in caplog.records]
    events = {row["event"] for row in parsed}
    assert "tool_intent" in events
    assert "tool_outcome" in events


def test_after_tool_callback_and_resolution_note_pii_redaction():
    mock_tool = SimpleNamespace(name="record_resolution_note")
    out = redact_tool_output_and_log(
        mock_tool,
        {"ticket_id": "INC-1001"},
        SimpleNamespace(),
        {"status": "recorded", "sanitized_note": "Contact ops@example.com"},
    )
    assert out is not None
    assert "[REDACTED_EMAIL]" in out["sanitized_note"]

    note = record_resolution_note("INC-1001", "Resolved for ops@example.com SSN 123-45-6789")
    assert note["status"] == "recorded"
    assert "[REDACTED_EMAIL]" in note["sanitized_note"]
    assert "[REDACTED_SSN]" in note["sanitized_note"]


def test_pii_redaction_helper_and_secret_env_lookup(monkeypatch):
    assert redact_pii("Contact alice@example.com") == "Contact [REDACTED_EMAIL]"
    assert redact_pii("Token ghp_abcdefghijklmnopqrstuvwx12") == "Token [REDACTED_SECRET]"
    monkeypatch.setenv("SYNTHETIC_AGENT_API_KEY", "synthetic-test-value")
    assert load_secret_from_env_or_sm() == "synthetic-test-value"


def test_golden_eval_passes_100_percent():
    summary = run_golden_eval()
    assert summary["passed"] == summary["total"]
    assert summary["score"] == 1.0
