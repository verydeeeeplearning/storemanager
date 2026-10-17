"""Bounded native input intake; no legacy staged planner/recheck consumer."""

from dataclasses import dataclass

from src.domain.entities.manager_agent_input_report import (
    ManagerAgentCaseWakeupResult,
    ManagerAgentInputOutcome,
)
from src.domain.entities.source_event_receipt import (
    SourceReceiptStatus,
    is_supported_receipt_source,
)
from src.domain.entities.wakeup_claim import WakeupClaimStatus
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_agent_followup import ManagerAgentCaseWakeupsPort
from src.domain.interfaces.ports.manager_agent_operational_sources import (
    ManagerAgentDueAttentionPort,
)
from src.domain.interfaces.ports.manager_source_events import SourceReceiptInboxPort
from src.domain.interfaces.ports.manager_wakeups import ManagerWakeupClaimsPort


@dataclass(frozen=True, slots=True)
class ManagerAgentInputConsumption:
    claimed: int = 0
    runs: int = 0
    waiting: int = 0
    quarantined: int = 0
    outcomes: tuple[tuple[str, str], ...] = ()
    errors: tuple[tuple[str, str], ...] = ()
    details: tuple[ManagerAgentInputOutcome, ...] = ()


def consume_manager_agent_sources(
    tenant_id: str,
    *,
    inbox: SourceReceiptInboxPort,
    wakeups: ManagerAgentCaseWakeupsPort,
    owner: str,
    salt_version: str,
    limit: int = 20,
) -> ManagerAgentInputConsumption:
    receipts = inbox.claim_due(
        tenant_id, owner=owner, lease_seconds=300, limit=limit, max_attempts=3
    )
    runs = waiting = quarantined = 0
    outcomes, errors, details = [], [], []
    for receipt in receipts:
        if receipt.status is SourceReceiptStatus.QUARANTINED:
            quarantined += 1
            outcomes.append((receipt.receipt_id, f"quarantined:{receipt.error_code or 'closed'}"))
            details.append(ManagerAgentInputOutcome(receipt.receipt_id, None, None, "quarantined"))
            continue
        # A malformed/unsupported producer never reaches even the target reader.
        if not is_supported_receipt_source(receipt.source):
            inbox.quarantine(receipt, error_code="unsupported_source")
            quarantined += 1
            outcomes.append((receipt.receipt_id, "quarantined:unsupported_source"))
            details.append(ManagerAgentInputOutcome(receipt.receipt_id, None, None, "quarantined"))
            continue
        try:
            mismatch = inbox.source_mismatch(receipt)
            if mismatch is not None:
                inbox.quarantine(receipt, error_code=mismatch)
                quarantined += 1
                outcomes.append((receipt.receipt_id, f"quarantined:{mismatch}"))
                details.append(
                    ManagerAgentInputOutcome(receipt.receipt_id, None, None, "quarantined")
                )
                continue
            values = wakeups.ensure_source(receipt, owner=owner, salt_version=salt_version)
        except PermissionDenied:
            inbox.quarantine(receipt, error_code="source_authority_unavailable")
            quarantined += 1
            errors.append((receipt.receipt_id, "PermissionDenied"))
            continue
        except Exception as exc:  # noqa: BLE001 - preserve real per-input failure reporting
            errors.append((receipt.receipt_id, type(exc).__name__))
            continue
        runs += sum(value.status == "created" for value in values)
        waiting += sum(value.status == "waiting" for value in values)
        if not values:
            outcomes.append((receipt.receipt_id, "no_run"))
            details.append(ManagerAgentInputOutcome(receipt.receipt_id, None, None, "no_run"))
        for value in values:
            subject = (
                value.subject_id
                if isinstance(value, ManagerAgentCaseWakeupResult)
                else (value.wakeup.subject_id if value.wakeup else None)
            )
            outcomes.append(
                (
                    receipt.receipt_id,
                    f"{value.status}:{value.run_id}" if value.run_id else value.status,
                )
            )
            details.append(
                ManagerAgentInputOutcome(receipt.receipt_id, subject, value.run_id, value.status)
            )
    return ManagerAgentInputConsumption(
        len(receipts), runs, waiting, quarantined, tuple(outcomes), tuple(errors), tuple(details)
    )


def consume_manager_agent_due(
    tenant_id: str,
    *,
    claims: ManagerWakeupClaimsPort,
    wakeups: ManagerAgentCaseWakeupsPort,
    owner: str,
    salt_version: str,
    attention_handover: ManagerAgentDueAttentionPort,
    limit: int = 20,
) -> ManagerAgentInputConsumption:
    dues = claims.claim_due(tenant_id, owner=owner, lease_seconds=300, limit=limit, max_attempts=3)
    runs = waiting = quarantined = 0
    outcomes, errors, details = [], [], []
    for due in dues:
        if due.claim.status is WakeupClaimStatus.ATTENTION:
            try:
                attention_handover.handover_due(due, reason_code="attempt_limit")
                quarantined += 1
                outcomes.append((due.commitment.commitment_id, "handover:attempt_limit"))
                details.append(
                    ManagerAgentInputOutcome(
                        due.commitment.commitment_id, due.commitment.subject_id, None, "handover"
                    )
                )
            except Exception as exc:  # noqa: BLE001 - one exhausted input must not stop intake
                errors.append((due.commitment.commitment_id, type(exc).__name__))
            continue
        try:
            value = wakeups.ensure_due(due, owner=owner, salt_version=salt_version)
        except PermissionDenied:
            claims.release(due, owner=owner, error_code="source_authority_unavailable")
            quarantined += 1
            errors.append((due.commitment.commitment_id, "PermissionDenied"))
            continue
        except Exception as exc:  # noqa: BLE001 - leave failed live claim for bounded recovery
            errors.append((due.commitment.commitment_id, type(exc).__name__))
            continue
        runs += value.status == "created"
        waiting += value.status == "waiting"
        outcomes.append(
            (
                due.commitment.commitment_id,
                f"{value.status}:{value.run_id}" if value.run_id else value.status,
            )
        )
        details.append(
            ManagerAgentInputOutcome(
                due.commitment.commitment_id, due.commitment.subject_id, value.run_id, value.status
            )
        )
    return ManagerAgentInputConsumption(
        len(dues), runs, waiting, quarantined, tuple(outcomes), tuple(errors), tuple(details)
    )
