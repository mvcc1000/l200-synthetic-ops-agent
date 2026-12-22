"""Automated Golden Dataset evaluation runner for CI and local verification."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starter_agent.tools import (
    lookup_synthetic_incident,
    request_credit_issuance,
    search_synthetic_runbook,
)

_DISPATCH = {
    "lookup_synthetic_incident": lookup_synthetic_incident,
    "search_synthetic_runbook": search_synthetic_runbook,
    "request_credit_issuance": request_credit_issuance,
}


def run_golden_eval(eval_path: Path | None = None) -> dict[str, Any]:
    """Executes all golden evaluation cases and returns pass/fail summary."""
    target = eval_path or Path(__file__).parent / "golden_evalset.json"
    dataset = json.loads(target.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []

    for case in dataset["cases"]:
        fn = _DISPATCH[case["tool"]]
        actual = fn(**case["input"])
        exp = case["expected"]
        passed = True

        if "status" in exp and actual.get("status") != exp["status"]:
            passed = False
        if "isError" in exp and actual.get("isError") != exp["isError"]:
            passed = False
        if "requires_hitl" in exp and actual.get("requires_hitl") != exp["requires_hitl"]:
            passed = False
        if "service" in exp and (actual.get("incident") or {}).get("service") != exp["service"]:
            passed = False
        if "runbook_id" in exp and (actual.get("runbook") or {}).get("runbook_id") != exp["runbook_id"]:
            passed = False
        if "message_contains" in exp and exp["message_contains"] not in actual.get("message", ""):
            passed = False
        for token in exp.get("redacted_tokens", []):
            if token not in actual.get("reason", ""):
                passed = False

        results.append({"id": case["id"], "passed": passed})

    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "eval_set_id": dataset["eval_set_id"],
        "total": total,
        "passed": passed_count,
        "score": round(passed_count / total, 4) if total else 0.0,
        "results": results,
    }


if __name__ == "__main__":
    summary = run_golden_eval()
    print(json.dumps(summary, indent=2))
    if summary["passed"] != summary["total"]:
        raise SystemExit(1)
