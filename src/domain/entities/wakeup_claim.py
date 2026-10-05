"""PLAN68 K06 재개 약속 claim: due 회차 하나를 worker 하나가 맡아 run 하나에 연결한다.

0145 원장은 close-only 이므로 lease·generation·attempts 는 이 claim 이 따로 가진다. 회차의
식별자는 `commitment_id` 이고(단발 약속), run 멱등 키는 generation 을 넣지 않아 재claim 뒤에도
같은 run 을 회수한다. run 에 연결된 claim 은 run 큐가 실행을 소유하므로 다시 claim 하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from src.domain.entities.wakeup_commitment import (
    WakeupCommitment,
    WakeupStatus,
    _aware,
    _code,
    _required,
    _uuid,
)
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.interfaces.ports.manager_wakeups import (
    MAX_ATTENTION_RECOVERY_ATTEMPTS,
    AttentionRecoveryPolicy,
)
from src.domain.interfaces.ports.manager_wakeups import (
    MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS as MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS,
)

MAX_CLAIM_LEASE_SECONDS = 300
DEFAULT_MAX_CLAIM_ATTEMPTS = 3


class WakeupClaimStatus(StrEnum):
    CLAIMED = "claimed"
    LINKED = "linked"
    DONE = "done"
    ATTENTION = "attention"


_CLOSED = frozenset({WakeupClaimStatus.DONE, WakeupClaimStatus.ATTENTION})
_RUN_LINKED = frozenset({WakeupClaimStatus.LINKED, WakeupClaimStatus.DONE})


@dataclass(frozen=True, slots=True)
class WakeupClaim:
    tenant_id: str
    commitment_id: str
    status: WakeupClaimStatus
    claim_generation: int
    attempts: int
    lease_owner: str | None
    lease_until: datetime | None
    run_id: str | None
    error_code: str | None
    attention_attempts: int = 0
    attention_retry_at: datetime | None = None

    def __post_init__(self) -> None:
        _uuid(self.tenant_id, "tenant_id")
        _uuid(self.commitment_id, "commitment_id")
        if not isinstance(self.status, WakeupClaimStatus):
            raise InvalidValue("status must be a WakeupClaimStatus")
        for value, label in (
            (self.claim_generation, "claim_generation"),
            (self.attempts, "attempts"),
        ):
            if type(value) is not int or value < 1:
                raise InvalidValue(f"{label} must be a positive integer")
        leased = self.status is WakeupClaimStatus.CLAIMED
        if leased != (self.lease_owner is not None) or leased != (self.lease_until is not None):
            raise InvalidValue("only a claimed (unlinked) claim holds a lease")
        if self.lease_until is not None:
            _aware(self.lease_until, "lease_until")
        if leased and self.run_id is not None:
            raise InvalidValue("a claimed claim has not reached its run yet")
        if self.status in _RUN_LINKED and self.run_id is None:
            raise InvalidValue("a linked or done claim names its run")
        if self.run_id is not None:
            _uuid(self.run_id, "run_id")
        if self.error_code is not None:
            _code(self.error_code, "error_code")
        if (
            type(self.attention_attempts) is not int
            or not 0 <= self.attention_attempts <= MAX_ATTENTION_RECOVERY_ATTEMPTS
        ):
            raise InvalidValue("attention_attempts must be an integer between 0 and 20")
        if (self.attention_attempts == 0) != (self.attention_retry_at is None):
            raise InvalidValue("attention_attempts and attention_retry_at must be set together")
        if self.status is not WakeupClaimStatus.ATTENTION and self.attention_attempts != 0:
            raise InvalidValue("only attention has a handover admission budget")
        if self.attention_retry_at is not None:
            if not isinstance(self.attention_retry_at, datetime):
                raise InvalidValue("attention_retry_at must be a datetime")
            _aware(self.attention_retry_at, "attention_retry_at")
            object.__setattr__(self, "attention_retry_at", self.attention_retry_at.astimezone(UTC))


def reserve_attention_recovery(
    claim: WakeupClaim, *, now: datetime, policy: AttentionRecoveryPolicy
) -> WakeupClaim:
    """Spend admission before handover, preserving the closed claim and its run facts.

    The caller must persist this metadata in its claim transaction before attempting handover.
    A failed or lost handover spends an admission too; restarting cannot replenish the budget.
    """

    if not isinstance(policy, AttentionRecoveryPolicy):
        raise InvalidValue("attention recovery requires a bounded policy")
    if not isinstance(now, datetime):
        raise InvalidValue("now must be a datetime")
    _aware(now, "now")
    if claim.status is not WakeupClaimStatus.ATTENTION:
        raise IllegalTransition("only attention can reserve a handover admission")
    if claim.attention_attempts >= policy.max_attempts:
        raise IllegalTransition("attention handover admission budget is exhausted")
    if claim.attention_retry_at is not None and now < claim.attention_retry_at:
        raise IllegalTransition("attention handover retry is not due")
    return replace(
        claim,
        attention_attempts=claim.attention_attempts + 1,
        attention_retry_at=now.astimezone(UTC) + timedelta(seconds=policy.retry_seconds),
    )


def claim_wakeup(
    current: WakeupClaim | None,
    commitment: WakeupCommitment,
    *,
    owner: str,
    now: datetime,
    lease_seconds: int,
    max_attempts: int = DEFAULT_MAX_CLAIM_ATTEMPTS,
) -> WakeupClaim:
    """due 인 active 약속을 claim 한다. 시도를 다 쓰면 새 claim 대신 사람 확인으로 닫는다."""

    _required(owner, "owner")
    _aware(now, "now")
    if type(lease_seconds) is not int or not 1 <= lease_seconds <= MAX_CLAIM_LEASE_SECONDS:
        raise InvalidValue(f"lease_seconds must be between 1 and {MAX_CLAIM_LEASE_SECONDS}")
    if type(max_attempts) is not int or max_attempts < 1:
        raise InvalidValue("max_attempts must be a positive integer")
    if commitment.status is not WakeupStatus.ACTIVE or now < commitment.due_at:
        raise IllegalTransition("only a due active wakeup commitment can be claimed")
    lease_until = now + timedelta(seconds=lease_seconds)
    if current is None:
        return WakeupClaim(
            tenant_id=commitment.tenant_id,
            commitment_id=commitment.commitment_id,
            status=WakeupClaimStatus.CLAIMED,
            claim_generation=1,
            attempts=1,
            lease_owner=owner,
            lease_until=lease_until,
            run_id=None,
            error_code=None,
        )
    if (current.tenant_id, current.commitment_id) != (
        commitment.tenant_id,
        commitment.commitment_id,
    ):
        raise InvalidValue("a claim belongs to exactly one commitment")
    if current.status is not WakeupClaimStatus.CLAIMED:
        raise IllegalTransition("a linked or closed wakeup claim cannot be claimed again")
    assert current.lease_until is not None
    if now < current.lease_until:
        raise IllegalTransition("wakeup claim is already leased")
    if current.attempts >= max_attempts:
        return hold_claim_for_attention(current, error_code="attempt_limit")
    return replace(
        current,
        claim_generation=current.claim_generation + 1,
        attempts=current.attempts + 1,
        lease_owner=owner,
        lease_until=lease_until,
        error_code=None,
    )


def _require_live(claim: WakeupClaim, owner: str, generation: int, now: datetime) -> None:
    _aware(now, "now")
    if (
        claim.status is not WakeupClaimStatus.CLAIMED
        or claim.lease_owner != owner
        or claim.claim_generation != generation
        or claim.lease_until is None
        or now >= claim.lease_until
    ):
        raise IllegalTransition("wakeup claim is not held by this owner and generation")


def link_claim_run(
    claim: WakeupClaim, *, owner: str, generation: int, run_id: str, now: datetime
) -> WakeupClaim:
    """run 이 생기면 실행 소유는 run 큐로 넘어간다. lease 는 더 이상 쓰지 않는다."""

    _require_live(claim, owner, generation, now)
    _uuid(run_id, "run_id")
    return replace(
        claim, status=WakeupClaimStatus.LINKED, lease_owner=None, lease_until=None, run_id=run_id
    )


def release_claim(
    claim: WakeupClaim, *, owner: str, generation: int, error_code: str, now: datetime
) -> WakeupClaim:
    """run 을 만들지 못한 claim 을 바로 다시 due 로 돌린다. 쓴 시도 횟수는 그대로 남는다."""

    _require_live(claim, owner, generation, now)
    _code(error_code, "error_code")
    return replace(claim, lease_until=now, error_code=error_code)


def complete_claim(claim: WakeupClaim, *, run_id: str) -> WakeupClaim:
    if claim.status is not WakeupClaimStatus.LINKED or claim.run_id != run_id:
        raise IllegalTransition("only the linked run completes its wakeup claim")
    return replace(claim, status=WakeupClaimStatus.DONE)


def hold_claim_for_attention(claim: WakeupClaim, *, error_code: str) -> WakeupClaim:
    _code(error_code, "error_code")
    if claim.status in _CLOSED:
        raise IllegalTransition("a closed wakeup claim cannot be held again")
    return replace(
        claim,
        status=WakeupClaimStatus.ATTENTION,
        lease_owner=None,
        lease_until=None,
        error_code=error_code,
    )
