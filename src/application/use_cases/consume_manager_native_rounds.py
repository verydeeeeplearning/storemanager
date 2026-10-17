"""Bounded native repeating-round pass: claim due responsibility promises, open one round each.

PLAN_70 Phase 7.2. The pass never plans a round itself; the round port decides slot, date and
Case under the parent lock. A claim whose acceptor or service is gone is released with a reason
and counted, so the next tick retries it only within the claim's own attempt budget.
"""

from __future__ import annotations

from src.application.use_cases.consume_manager_agent_inputs import ManagerAgentInputConsumption
from src.domain.entities.manager_agent_input_report import ManagerAgentInputOutcome
from src.domain.entities.wakeup_claim import WakeupClaimStatus
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_native_responsibility import ManagerNativeRoundsPort
from src.domain.interfaces.ports.manager_wakeups import ManagerWakeupClaimsPort


def consume_manager_native_rounds(
    tenant_id: str,
    *,
    claims: ManagerWakeupClaimsPort,
    rounds: ManagerNativeRoundsPort,
    owner: str,
    salt_version: str,
    limit: int = 20,
) -> ManagerAgentInputConsumption:
    dues = claims.claim_due(tenant_id, owner=owner, lease_seconds=300, limit=limit, max_attempts=3)
    runs = quarantined = 0
    outcomes: list[tuple[str, str]] = []
    errors: list[tuple[str, str]] = []
    details: list[ManagerAgentInputOutcome] = []
    for due in dues:
        commitment_id, parent_id = due.commitment.commitment_id, due.commitment.subject_id
        if due.claim.status is WakeupClaimStatus.ATTENTION:
            # An exhausted occurrence stays visible as attention; no Case, round or run exists.
            quarantined += 1
            outcomes.append((commitment_id, "attention:attempt_limit"))
            details.append(ManagerAgentInputOutcome(commitment_id, parent_id, None, "attention"))
            continue
        try:
            value = rounds.ensure_due(due, owner=owner, salt_version=salt_version)
        except PermissionDenied:
            claims.release(due, owner=owner, error_code="owner_authority_unavailable")
            quarantined += 1
            errors.append((commitment_id, "PermissionDenied"))
            continue
        except Exception as exc:  # noqa: BLE001 - one failed occurrence must not stop the pass
            errors.append((commitment_id, type(exc).__name__))
            continue
        runs += value.status == "created"
        outcomes.append(
            (commitment_id, f"{value.status}:{value.run_id}" if value.run_id else value.status)
        )
        details.append(
            ManagerAgentInputOutcome(commitment_id, parent_id, value.run_id, value.status)
        )
    return ManagerAgentInputConsumption(
        len(dues), runs, 0, quarantined, tuple(outcomes), tuple(errors), tuple(details)
    )
