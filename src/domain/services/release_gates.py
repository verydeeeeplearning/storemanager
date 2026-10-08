"""Release gates that the product itself calls.

`prompt_injection_decision` is used by the OKF injection filter and `readiness_gate` by
`scripts/checks/check_readiness_manifest.py`. Test-only copies of other rules (quality gate,
PII policy, cost model, ...) were removed in PLAN_70 Phase 3 (D-14) because release gates rested
on them while the product had different values or no such rule. The rules the product does not
have are registered in `test/harness/test_rules_absent_from_the_product.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

Route = Literal["allow", "block"]


def prompt_injection_decision(context: Mapping[str, Any]) -> Route:
    policy = context.get("injection_policy")
    if policy in {"allow", "sanitize"}:
        return "allow"
    return "block"


def readiness_gate(
    entries: Sequence[Mapping[str, Any]],
    *,
    fresh_results: Mapping[str, str] | None = None,
    approval_evidence_results: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    blocking = [entry for entry in entries if entry.get("blocking")]
    failures = []
    for entry in blocking:
        requirement = entry["w12_requirement"]
        static_ready = (
            entry.get("implementation_state") == "passing"
            and entry.get("last_result") == "passing"
            and entry.get("release_claim_allowed") is True
        )
        if approval_evidence_results is not None and requirement in approval_evidence_results:
            static_ready = approval_evidence_results[requirement]
        result_key = str(entry.get("test_id") or requirement)
        fresh_ready = fresh_results is not None and fresh_results.get(result_key) in {
            "passing",
            "passed",
        }
        if not (static_ready and fresh_ready):
            failures.append(requirement)
    return {"ready": not failures, "failures": tuple(failures)}
