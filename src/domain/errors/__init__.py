"""도메인 에러 — 외부 무의존(Clean Arch). PLAN_01 Phase 1 · SPEC §5.

페이크(test/fakes.py)와 동일한 의미의 canonical 도메인 예외.
실제 어댑터/유스케이스가 이 예외 계약에 의존한다.
"""

from __future__ import annotations

from datetime import datetime


class DomainError(Exception):
    """모든 도메인 예외의 베이스."""


class InvalidValue(DomainError):
    """VO/엔티티 불변식 위반(잘못된 식별자·열거 값 등)."""


class FollowupScheduleRejected(InvalidValue):
    """A rejected followup can be corrected inside the current retained authority."""

    def __init__(
        self,
        message: str,
        *,
        reason_code: str,
        earliest_due_at: datetime,
        retention_expires_at: datetime,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.earliest_due_at = earliest_due_at
        self.retention_expires_at = retention_expires_at


class IllegalTransition(DomainError):
    """write-path 불법 상태 전이 (SPEC §5.5)."""


class ManagerContractConflict(IllegalTransition):
    """The persisted version, stop barrier or immutable source no longer matches."""


class PermissionDenied(DomainError):
    """RBAC/role 위반 — 권한 없는 승인·커밋 시도 (SPEC §5.4)."""


class ToolPolicyDenied(PermissionDenied):
    """도구 정책이 호출을 거부했다. `reason_code`는 닫힌 어휘의 거부 사유 코드다 (PLAN71 R0 S1).

    메시지는 도구 이름 같은 값을 담을 수 있어 로그에 싣지 않는다. 로그와 trace에는 코드만 쓴다.
    """

    def __init__(self, message: str, *, reason_code: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


class CrossTenantAccess(DomainError):
    """테넌트 격리 위반 (SPEC §7.2)."""


class SubagentPolicyError(PermissionDenied):
    """Subagent 격리 계약 위반 — leaf 권한 캡/write tool/allowlist 위반 (PLAN_01 P4)."""


class RateLimited(DomainError):
    """요청 **속도**가 상한을 넘었다 — 시간이 지나면 스스로 풀린다.

    🔒 `InvalidValue` 와 갈라 두는 이유는 **호출자가 할 일이 다르기 때문**이다.
    잘못된 입력은 파일을 바꿔야 풀리고, 상한 초과는 지워야 풀리지만, 이것은
    **기다리면** 풀린다. 셋을 한 코드로 묶으면 화면이 *"잠시 후 다시"* 를 언제
    말해야 하는지 알 수 없다(이 레포가 반대 방향으로 이미 한 번 겪은 결함이다).

    🔒 `BudgetExhausted` 를 재사용하지 않는다 — 그것은 모델 예산이고, 한 심볼이 두
    질문에 답하기 시작하면 둘이 갈리는 경로에서 조용히 틀린다.
    """


class BudgetExhausted(DomainError):
    """run/subagent budget 소진 — 부모 한도를 넘는 child 사용량 등 (PLAN_01 P4)."""


class DriverError(DomainError):
    """외부 드라이버 장애 격리 — timeout/5xx/egress 위반/raw secret 등 (PLAN_02 · SPEC §14).

    capability는 이 예외를 catch해 graph를 멈추지 않고 degrade한다(stale 캐시 등).
    """


class InsufficientInputError(DomainError):
    """결정적 룰엔진 입력 불충분 — 추정(LLM fallback) 금지, 사람 입력 요청 (SPEC §14.2).

    제약 판정에 필요한 데이터(예: 직원 연소자 여부)가 없으면 추정으로 메우지 않고
    이 예외를 raise한다. PEO-01 스케줄러는 이를 catch해 사람에게 입력을 요청한다.
    """


class ConsentRequired(DomainError):
    """본인 동의 없는 개인정보 처리 금지 (개인정보보호법 · PEO-01 D6 · PLAN_06 PII).

    직원 등록은 본인 동의 증빙(self_consent_ref)이 있어야 한다. 없으면 처리 거부.
    """


class ThirdPartyDataRejected(DomainError):
    """제3자(지원자)·미고용자 정보의 임의 입력 금지 (개인정보보호법 · PEO-01 D6).

    사장이 고용되지 않은 사람(지원자 등)의 개인정보를 임의로 등록하는 것을 차단한다.
    """


class AgentRuntimeUnavailable(DomainError):
    """run을 구동할 에이전트 런타임이 배선되지 않았다 — fail-closed (PLAN_45 Phase 3).

    PLAN_44가 실행 층을 제거하면서 `/tick`의 driver 자리가 비었다. 그 자리를 `None`으로
    두면 claim된 run이 `TypeError: 'NoneType' object is not callable`로 넘어져, 로그만
    보고는 "에이전트 런타임이 없다"를 알 수 없다. 미배선은 **버그가 아니라 상태**이므로
    상태를 이름으로 말한다.

    재시도 가능한 실패다 — run을 terminal로 보내지 않는다. 배선이 끝나면 같은 run이
    그대로 구동돼야 한다(미배선을 이유로 사용자의 run을 죽이지 않는다).
    """


class RunStopRequested(DomainError):
    """The durable runtime authority forbids starting another graph step."""


class FollowupLoopStopped(DomainError):
    """진척 없는 후속 확인 고리를 끊고 업무를 사람에게 넘겼다 (P71 loop · D2-4).

    실패가 아니라 정상 종결 경로다. 다음 확인 예약은 만들어지지 않았고, 인계는 이미 커밋됐다.
    `reason_code` 는 한도 이유(`repeated_followup` 또는 `followup_rate`)이고 `case_version` 은 인계
    뒤의 Case 버전이다.
    """

    def __init__(self, reason_code: str, case_version: int) -> None:
        super().__init__(f"followup loop stopped: {reason_code}")
        self.reason_code = reason_code
        self.case_version = case_version


__all__ = [
    "DomainError",
    "InvalidValue",
    "FollowupScheduleRejected",
    "IllegalTransition",
    "ManagerContractConflict",
    "PermissionDenied",
    "CrossTenantAccess",
    "SubagentPolicyError",
    "BudgetExhausted",
    "RateLimited",
    "DriverError",
    "InsufficientInputError",
    "ConsentRequired",
    "ThirdPartyDataRejected",
    "AgentRuntimeUnavailable",
    "RunStopRequested",
    "FollowupLoopStopped",
]
