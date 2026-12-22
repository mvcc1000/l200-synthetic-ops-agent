# Synthetic Ops Multi-Agent Specification

```yaml
spec_version: "1.0"
agent_app: "starter_agent"
orchestration:
  coordinator:
    model: "gemini-2.5-flash"
    delegates_to: "synthetic_triage_pipeline"
  pipeline:
    type: "SequentialAgent"
    stages:
      - name: "intake_triage_agent"
        model: "gemini-2.5-flash"
        tools: ["lookup_synthetic_incident", "search_synthetic_runbook"]
      - name: "remediation_planner_agent"
        model: "gemini-2.5-pro"
policies:
  hitl_credit_threshold_usd: 100.0
  compaction:
    compaction_interval: 4
    overlap_size: 1
    num_invocations_to_keep: 8
  memory_consolidation:
    wait_for_completion: false
```

## Behavioral Scenarios (Gherkin BDD)

### Scenario: Autonomous Credit Under Threshold
- **Given** synthetic ticket `INC-1001` (`checkout-api`, estimated refund `$45.00`)
- **When** `request_credit_issuance` is invoked with `amount_usd: 45.0` and `human_approved: false`
- **Then** the deterministic policy gate permits approval and scrubs any PII in `reason`

### Scenario: HITL Gate Blocks Autonomous High-Value Credit
- **Given** synthetic ticket `INC-1002` (`ledger-worker`, estimated refund `$750.00`)
- **When** `request_credit_issuance` is invoked with `amount_usd: 750.0` and `human_approved: false`
- **Then** both `before_tool_callback` and the tool return `status: "pending_human_approval"` with `requires_hitl: true`

### Scenario: Actionable Recovery Error on Missing Ticket
- **Given** an unknown ticket ID `INC-9999`
- **When** `lookup_synthetic_incident("INC-9999")` is called
- **Then** it returns `status: "error"`, `isError: true`, and valid sample ticket IDs for recovery
