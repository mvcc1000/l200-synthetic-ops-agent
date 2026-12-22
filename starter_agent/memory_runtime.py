"""Session persistence, Memory Bank, Context Compaction App, and Secret Manager helpers."""

from __future__ import annotations

import os
from typing import Any

from google.adk.apps.app import App, EventsCompactionConfig
from google.adk.memory.in_memory_memory_service import InMemoryMemoryService
from google.adk.memory.vertex_ai_memory_bank_service import VertexAiMemoryBankService
from google.adk.plugins.context_filter_plugin import ContextFilterPlugin
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.adk.sessions.vertex_ai_session_service import VertexAiSessionService


def create_session_and_memory_services() -> tuple[Any, Any]:
    """Returns persistent Vertex AI Session/Memory services when configured, else local in-memory."""
    project = os.getenv("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    agent_engine_id = os.getenv("AGENT_ENGINE_ID")

    if project and agent_engine_id:
        session_service = VertexAiSessionService(
            project=project,
            location=location,
            agent_engine_id=agent_engine_id,
        )
        memory_service = VertexAiMemoryBankService(
            project=project,
            location=location,
            agent_engine_id=agent_engine_id,
        )
        return session_service, memory_service

    return InMemorySessionService(), InMemoryMemoryService()


def build_compacted_app(root_agent: Any, app_name: str = "starter_agent") -> App:
    """Wraps root_agent in an ADK App with EventsCompactionConfig and ContextFilterPlugin."""
    return App(
        name=app_name,
        root_agent=root_agent,
        plugins=[ContextFilterPlugin(num_invocations_to_keep=8)],
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=4,
            overlap_size=1,
        ),
    )


def load_secret_from_env_or_sm(secret_id: str | None = None) -> str | None:
    """Resolves an optional runtime secret via environment or Secret Manager (never hardcoded)."""
    env_override = os.getenv("SYNTHETIC_AGENT_API_KEY")
    if env_override:
        return env_override

    target_secret = secret_id or os.getenv("AGENT_SECRET_ID")
    project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
    if not target_secret or not project_id:
        return None

    try:
        from google.cloud import secretmanager  # optional runtime dependency

        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{project_id}/secrets/{target_secret}/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return response.payload.data.decode("utf-8")
    except Exception:
        return None
