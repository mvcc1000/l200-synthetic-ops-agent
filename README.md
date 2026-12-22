# Synthetic Ops Multi-Agent (`starter_agent`)

Strictly synthetic, production-patterned Google ADK multi-agent system built for incident triage and policy-gated remediation. Zero internal data, customer data, or hardcoded credentials are included.

## Architecture

```text
User ─► root_agent (Coordinator, gemini-2.5-flash)
          ├── PreloadMemoryTool()
          ├── Sub-agent: synthetic_triage_pipeline (SequentialAgent)
          │     ├── intake_triage_agent (gemini-2.5-flash)
          │     │     ├── lookup_synthetic_incident()
          │     │     └── search_synthetic_runbook()
          │     └── remediation_planner_agent (gemini-2.5-pro)
          ├── request_credit_issuance()  ──► $100 deterministic HITL gate
          └── record_resolution_note()
```

- **Context & Memory (`starter_agent/memory_runtime.py`):** Wrapped in an ADK `App` with `EventsCompactionConfig(compaction_interval=4, overlap_size=1)` and `ContextFilterPlugin(num_invocations_to_keep=8)`. Uses `VertexAiSessionService` + `VertexAiMemoryBankService` when `AGENT_ENGINE_ID` is configured (falling back cleanly to local in-memory services) and triggers non-blocking memory consolidation (`wait_for_completion=False`) in `after_agent_callback`.
- **Guardrails & Observability (`starter_agent/guardrails.py`, `starter_agent/observability.py`):** Deterministic `before_tool_callback` blocks destructive commands and enforces the `$100` Human-in-the-Loop (HITL) threshold before execution; `after_tool_callback` scrubs PII (emails, payment cards, SSNs, token patterns); structured JSON logs record intent before and outcome after actions alongside OpenTelemetry spans (`synthetic_ops_agent`).
- **Spec-Driven Development (`specs/agent_spec.md`):** Hybrid Markdown + YAML + Gherkin BDD behavioral contract.

## Local Quickstart

```bash
# 1. Install dependencies
uv sync

# 2. Configure environment (never commit .env!)
cp .env.example .env

# 3. Run unit, callback, memory & guardrail tests
PYTHONPATH=. uv run pytest -v

# 4. Run Golden Dataset evaluation
PYTHONPATH=. uv run python evals/run_golden_eval.py

# 5. Launch interactive ADK Web UI
uv run adk web
```

## Secret Manager & Terraform IaC (`infra/main.tf`)

```bash
cd infra
terraform init
terraform plan -var="project_id=${GOOGLE_CLOUD_PROJECT}"
terraform apply -var="project_id=${GOOGLE_CLOUD_PROJECT}"
```

Terraform provisions:
- Required APIs (`aiplatform`, `discoveryengine`, `secretmanager`, `cloudtrace`, `run`)
- Least-privilege runtime service account (`synthetic-ops-agent-sa`)
- Secret Manager container (`l200-agent-external-api-key`) accessed at runtime via `load_secret_from_env_or_sm()` with zero hardcoded keys in Git.

## Deploying to Vertex AI Agent Engine (`agents-cli` / `adk`)

```bash
# Option 1: Deploy via Google Agents CLI
agents-cli deploy \
  --project="${GOOGLE_CLOUD_PROJECT}" \
  --region="${GOOGLE_CLOUD_LOCATION:-us-central1}" \
  --agent=starter_agent

# Option 2: Deploy via ADK CLI
adk deploy agent_engine \
  --project="${GOOGLE_CLOUD_PROJECT}" \
  --region="${GOOGLE_CLOUD_LOCATION:-us-central1}" \
  starter_agent
```
