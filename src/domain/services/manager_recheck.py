"""PLAN68 K06 결정론 재확인의 결과 판정 (D68-18).

재확인 회차는 모델을 부르지 않는다. 접수자 대리 권한으로 원천을 다시 읽은 관측만으로 업무를
세 가지 중 하나로 옮긴다. 먼저 권한을 잃었거나 원천이 오래됐거나 회차를 다 쓰면 사람에게
넘긴다(needs_takeover). 다음으로 자료가 완결이고 완료 계약에 남은 조건이 없을 때만 완료한다.
마지막으로 그 밖에는 monitoring 을 유지하고 다음 회차를 정한다.

🔒 failed 는 여기서 만들지 않는다. 또한 점주 확인이 필요한 계약은 확인 기록이 없으므로 이
   판정으로 완료되지 않는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import CaseLifecycle

MIN_RECHECK_INTERVAL = timedelta(minutes=5)
MAX_RECHECK_INTERVAL = timedelta(days=7)
#: PLAN68 K07: 사람이 정한 간격이 없는 자료 대기 monitoring 의 재확인 간격.
DATA_WAIT_RECHECK_INTERVAL = timedelta(hours=1)

_RESULT_FACT = re.compile(r"^result:[a-z][a-z0-9_]{0,63}$")


class RecheckOutcomeKind(StrEnum):
    KEEP_MONITORING = "keep_monitoring"
    NEEDS_TAKEOVER = "needs_takeover"
    RESOLVE = "resolve"


@dataclass(frozen=True, slots=True)
class RecheckObservation:
    """원천 재조회가 확인한 사실. 완결일 때만 그 업무의 결과 사실(`result:*`)을 가진다.

    `read_failed` 는 원천을 읽지 못한 회차다(PLAN68 K07). 이 회차는 사실을 갖지 않는다.
    """

    owner_access: bool
    stale: bool
    missing_inputs: tuple[str, ...]
    result_fact: str | None
    read_failed: bool = False

    def __post_init__(self) -> None:
        if (
            type(self.owner_access) is not bool
            or type(self.stale) is not bool
            or type(self.read_failed) is not bool
        ):
            raise InvalidValue("owner_access, stale and read_failed must be booleans")
        if self.read_failed and (self.stale or self.missing_inputs or self.result_fact):
            raise InvalidValue("a failed source read carries no source facts")
        if not isinstance(self.missing_inputs, tuple) or any(
            not isinstance(value, str) or not value.strip() for value in self.missing_inputs
        ):
            raise InvalidValue("missing_inputs must be a tuple of nonempty strings")
        if self.result_fact is not None and not _RESULT_FACT.fullmatch(self.result_fact):
            raise InvalidValue("result_fact must be a result:<code> fact")


@dataclass(frozen=True, slots=True)
class RecheckOutcome:
    kind: RecheckOutcomeKind
    reason_code: str
    next_check_at: datetime | None
    unmet: tuple[str, ...] = ()


def _defines_completion(contract: CompletionContract) -> bool:
    return bool(
        contract.required_facts
        or contract.required_internal_writes
        or contract.required_approvals
        or contract.required_external_receipts
        or contract.human_attestation_required
    )


def _next(now: datetime, interval: timedelta) -> datetime:
    return now + min(max(interval, MIN_RECHECK_INTERVAL), MAX_RECHECK_INTERVAL)


def decide_recheck(
    contract: CompletionContract,
    observation: RecheckObservation,
    *,
    now: datetime,
    interval: timedelta,
    rounds_done: int,
    max_rounds: int,
) -> RecheckOutcome:
    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("now must be timezone-aware")
    if not isinstance(interval, timedelta):
        raise InvalidValue("interval must be a timedelta")
    if type(rounds_done) is not int or rounds_done < 0:
        raise InvalidValue("rounds_done must be a non-negative integer")
    if type(max_rounds) is not int or max_rounds < 1:
        raise InvalidValue("max_rounds must be a positive integer")
    if not observation.owner_access:
        return RecheckOutcome(RecheckOutcomeKind.NEEDS_TAKEOVER, "owner_access_lost", None)
    if observation.stale:
        return RecheckOutcome(RecheckOutcomeKind.NEEDS_TAKEOVER, "source_stale", None)
    unmet: tuple[str, ...] = ()
    if observation.read_failed:
        # 🔒 읽지 못한 회차는 '변화 없음'이나 '자료 부족'이 아니다. 다음 회차에 다시 읽는다.
        reason = "source_read_failed"
    elif observation.missing_inputs or observation.result_fact is None:
        unmet = observation.missing_inputs
        reason = "evidence_required"
    else:
        unmet = contract.unmet(CompletionEvidence(facts=frozenset({observation.result_fact})))
        if unmet:
            reason = "completion_unmet"
        elif not _defines_completion(contract):
            # An empty contract states no completion condition, so nothing here proves it.
            reason = "completion_undefined"
        elif CaseLifecycle.RESOLVED not in contract.allowed_terminal_states:
            reason = "completion_not_allowed"
        else:
            return RecheckOutcome(RecheckOutcomeKind.RESOLVE, "completion_met", None)
    if rounds_done >= max_rounds:
        return RecheckOutcome(RecheckOutcomeKind.NEEDS_TAKEOVER, "recheck_limit", None, unmet)
    return RecheckOutcome(RecheckOutcomeKind.KEEP_MONITORING, reason, _next(now, interval), unmet)
