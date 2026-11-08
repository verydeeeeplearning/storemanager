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
    """알림 시도의 결과입니다. 대기·게시·수락은 수신자 도달과 구분합니다.

    구체적인 도달·열람 단계는 DeliveryStage가 소유합니다. 실패·미확인·억제는
    전달 단계의 증거를 만들지 않습니다.
    """

    DELIVERED = "delivered"
    """채널에 도달했다."""

    FAILED = "failed"
    """발송을 시도했으나 닿지 못했다. 사유가 반드시 딸린다."""

    QUEUED = "queued"
    APP_PUBLISHED = "app_published"
    PROVIDER_ACCEPTED = "provider_accepted"
    UNKNOWN = "unknown"
    SUPPRESSED = "suppressed"
