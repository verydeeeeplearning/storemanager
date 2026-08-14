"""판정 종류와 기준출처.

설계서 0장:

    판정  종류 A.사실 B.적격 C.영향 D.주의
          기준출처 법정·계약 > 사용자 명시 > 업종 벤치마크 > 사용자 추론

기준출처의 부등호는 장식이 아니다. 같은 사안에 서로 다른 기준이 걸릴 때
무엇이 이기는지를 정하며, ReviewGate의 적격 축이 이 순서를 쓴다.
"""

from __future__ import annotations

from enum import StrEnum


class JudgmentType(StrEnum):
    """판정 종류 4종."""

    FACT = "fact"
    """사실 — 무엇이 그러하다."""

    ELIGIBILITY = "eligibility"
    """적격 — 이 매장이 대상이다/아니다."""

    IMPACT = "impact"
    """영향 — 얼마나 중요하다."""

    ATTENTION = "attention"
    """주의 — 지금 봐야 한다."""


class CriterionSource(StrEnum):
    """판정의 근거가 된 기준의 출처. 우선순위가 있다."""

    STATUTORY = "statutory"
    """법정·계약. 가장 강하다."""

    USER_EXPLICIT = "user_explicit"
    """사장님이 명시한 기준."""

    BENCHMARK = "benchmark"
    """업종 벤치마크."""

    USER_INFERRED = "user_inferred"
    """대화에서 추론한 기준. 가장 약하다."""

    @property
    def priority(self) -> int:
        """클수록 강하다. 기준이 충돌하면 높은 쪽이 이긴다."""
        return _PRIORITY[self]


_PRIORITY: dict[CriterionSource, int] = {
    CriterionSource.STATUTORY: 4,
    CriterionSource.USER_EXPLICIT: 3,
    CriterionSource.BENCHMARK: 2,
    CriterionSource.USER_INFERRED: 1,
}


class Verdict(StrEnum):
    """검토 처분 5종 (설계서 7장 / 12장).

    **다섯 가지 전부 원장에 남는다.** 기각·강등·보류가 남아야 "왜 안 알려줬냐"에
    답할 수 있고, 그 기록이 오프라인 Reviewer의 학습 입력이 된다.
    """

    PASS = "pass"
    """통과. 알림이 나간다."""

    DEMOTE = "demote"
    """강등. 사안은 유효하나 예산에 밀렸다."""

    HOLD = "hold"
    """보류. 지금은 알릴 때가 아니다. `next_review_at`에 다시 본다."""

    MERGE = "merge"
    """병합. 이미 열려 있는 케이스와 같은 사안이다."""

    REJECT = "reject"
    """기각. 근거가 없거나 이 매장에 해당하지 않는다."""

    @property
    def allows_emission(self) -> bool:
        """이 처분에서 알림이 실제로 나가는가."""
        return self is Verdict.PASS


class DispositionReason(StrEnum):
    """처분 사유. 원장에 코드로 남아 집계·학습이 가능해야 한다."""

    PASSED = "passed"
    NO_EVIDENCE = "no_evidence"
    NOT_ELIGIBLE = "not_eligible"
    DUPLICATE = "duplicate"
    NOT_TIMELY = "not_timely"
    GROUNDING_FAILED = "grounding_failed"
    BUDGET = "budget"


class DeliveryStatus(StrEnum):
    """알림이 실제로 채널에 닿았는지.

    처분(Verdict)이 "보내기로 정했다"라면, 배송 상태는 "실제로 닿았다/못 닿았다"다.
    pass 처분 뒤에 FAILED 배송이 원장에 append되면 케이스의 실효 상태는 pass가 아니다.
    """

    DELIVERED = "delivered"
    """채널에 도달했다."""

    FAILED = "failed"
    """발송을 시도했으나 닿지 못했다. 사유가 반드시 딸린다."""


class ActorRole(StrEnum):
    """행위자 역할. 노출 툴과 승인 권한을 가른다."""

    OWNER = "owner"
    """점주. 승인·확정의 주체."""

    STAFF = "staff"
    """직원. 지시를 받는다. 승인 권한 없음."""

    EXPERT = "expert"
    """외부 전문가(노무사 등). 최종 판단 경계에서 승인."""

    SYSTEM = "system"
    """사람 없는 배치(patrol). 인터럽트=정지이므로 집행 툴을 주지 않는다."""

    @property
    def can_approve(self) -> bool:
        """이 역할이 HITL 승인을 내릴 수 있는가."""
        return self in _CAN_APPROVE

    @property
    def is_human(self) -> bool:
        """사람 행위자인가. SYSTEM만 아니다."""
        return self is not ActorRole.SYSTEM


_CAN_APPROVE: frozenset[ActorRole] = frozenset({ActorRole.OWNER, ActorRole.EXPERT})


class ExecutionKind(StrEnum):
    """행동의 성격. 자율도 정책이 이 축으로 허용 여부를 정한다."""

    OBSERVE = "observe"
    """관찰·조회. 외부에 아무 영향이 없다."""

    DRAFT = "draft"
    """초안·제안 생성. 아직 집행이 아니다."""

    EXECUTE = "execute"
    """외부 집행 — 발송·제출·확정. 되돌리기 어렵다."""


class AutonomyDecision(StrEnum):
    """자율도 정책의 결론."""

    ALLOW = "allow"
    """그대로 진행."""

    REQUIRE_APPROVAL = "require_approval"
    """사람 승인이 있어야 진행 — HITL 인터럽트로 이어진다."""

    DENY = "deny"
    """이 자율도에서는 허용되지 않는다."""


class Autonomy(StrEnum):
    """매장·행위자별 자율도 4등급 (설계서 자율도).

    HITL 경계의 근거다. 집행(EXECUTE)에 대해서만 등급이 갈린다 —
    관찰은 언제나, 초안은 PROPOSE 이상, 집행은 승인필요/자동으로 나뉜다.
    """

    OBSERVE_ONLY = "observe_only"
    """관찰만. 제안도 하지 않는다."""

    PROPOSE = "propose"
    """초안·제안까지. 집행은 불가."""

    EXECUTE_WITH_APPROVAL = "execute_with_approval"
    """집행하되 사람 승인 필요(HITL)."""

    EXECUTE_AUTO = "execute_auto"
    """승인 없이 자동 집행."""

    def decision_for(self, kind: ExecutionKind) -> AutonomyDecision:
        """이 자율도에서 주어진 성격의 행동이 허용되는가."""
        return _AUTONOMY_POLICY[self][kind]


_AUTONOMY_POLICY: dict[Autonomy, dict[ExecutionKind, AutonomyDecision]] = {
    Autonomy.OBSERVE_ONLY: {
        ExecutionKind.OBSERVE: AutonomyDecision.ALLOW,
        ExecutionKind.DRAFT: AutonomyDecision.DENY,
        ExecutionKind.EXECUTE: AutonomyDecision.DENY,
    },
    Autonomy.PROPOSE: {
        ExecutionKind.OBSERVE: AutonomyDecision.ALLOW,
        ExecutionKind.DRAFT: AutonomyDecision.ALLOW,
        ExecutionKind.EXECUTE: AutonomyDecision.DENY,
    },
    Autonomy.EXECUTE_WITH_APPROVAL: {
        ExecutionKind.OBSERVE: AutonomyDecision.ALLOW,
        ExecutionKind.DRAFT: AutonomyDecision.ALLOW,
        ExecutionKind.EXECUTE: AutonomyDecision.REQUIRE_APPROVAL,
    },
    Autonomy.EXECUTE_AUTO: {
        ExecutionKind.OBSERVE: AutonomyDecision.ALLOW,
        ExecutionKind.DRAFT: AutonomyDecision.ALLOW,
        ExecutionKind.EXECUTE: AutonomyDecision.ALLOW,
    },
}
