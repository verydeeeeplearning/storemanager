"""도메인 오류.

외부 라이브러리에 의존하지 않는다. 상위 계층이 이 타입으로 분기한다.
"""


class DomainError(Exception):
    """모든 도메인 오류의 최상위."""


class InvalidIdentifierError(DomainError):
    """식별자가 불변식을 만족하지 않는다.

    식별자는 저장소 네임스페이스 튜플에 그대로 들어가므로,
    경로 구분자나 상위 이동이 섞이면 매장 격리가 깨진다.
    """


class TenantScopeViolationError(DomainError):
    """요청된 매장 스코프가 런타임 컨텍스트와 일치하지 않는다."""


class MissingEvidenceAnchorError(DomainError):
    """근거에 출처 앵커 3종(source_uri/anchor/quote) 중 일부가 없다.

    설계서 12장 계약. 없으면 ReviewGate가 `no_evidence`로 기각한다.
    """


class MalformedObservationError(DomainError):
    """저장된 관측 문서를 근거로 해석할 수 없다.

    조용히 건너뛰면 "근거가 없다"와 "근거를 못 읽었다"가 구별되지 않는다.
    """


class InvalidJudgmentError(DomainError):
    """판정 후보가 불변식을 만족하지 않는다.

    근거가 비어 있는 것은 위반이 아니다 — ReviewGate가 기각하고 원장에 남긴다.
    """


class MalformedJudgmentPayloadError(DomainError):
    """모델이 낸 판정 산출물을 도메인 엔티티로 옮길 수 없다.

    조용히 빈 목록을 내면 "판정 후보가 없다"로 오인된다.
    """


class IncoherentDispositionError(DomainError):
    """처분과 딸린 정보가 서로 맞지 않는다.

    병합인데 대상 케이스가 없거나, 보류인데 다시 볼 시각이 없는 경우.
    기록으로 남아도 추적이 끊기므로 생성 시점에 막는다.
    """


class InvalidLedgerEntryError(DomainError):
    """원장 레코드가 불변식을 만족하지 않는다."""


class IncoherentRetrievalResultError(DomainError):
    """조회 상태와 동반 근거가 서로 모순된다.

    "찾았는데 아무것도 없다"거나 "없는데 근거가 있다"는 성립하지 않는다.
    """


class IncoherentDeliveryError(DomainError):
    """배송 레코드와 딸린 정보가 서로 맞지 않는다.

    실패인데 사유가 없는 경우. "왜 안 닿았나"를 원장에서 답할 수 없으므로 막는다.
    """


class NotifierError(DomainError):
    """알림 채널이 신호를 전달하지 못했다.

    채널 어댑터는 자신의 I/O 오류를 이 타입으로 옮긴다. 유스케이스는 이 신호를 받아
    배송 실패를 원장에 남긴다 — 조용히 삼키지 않는다.
    """


class GuardrailError(DomainError):
    """가드레일이 실행을 막았다.

    모델 호출이 상한을 넘는 등 반드시 멈춰야 하는 상태에서 던진다. 조용히 계속하면
    비용이 터지거나 루프가 무한해지므로, 하드 백스톱으로 실행을 끊는다.
    """


class RunLimitReachedError(GuardrailError):
    """run 의 실행 한도에 닿아 멈춘다. `limit_kind` 가 어느 한도인지 말한다 (PLAN_70 · 4.10).

    드라이버가 이 예외를 일반 실패로 살균하지 않고 한도 종류를 종료 사유와 감사 기록에 남긴다.
    한도를 새로 만들면 이 클래스를 상속하고 `limit_kind` 를 정한다. 드라이버의
    종료 사유 표(`tick_driver._LIMIT_TERMINATION`)에 같은 종류가 없으면 시험이 실패한다.
    """

    limit_kind: str = "unknown"


class ModelCallLimitReachedError(RunLimitReachedError):
    """run 전체의 모델 호출 수가 상한에 닿았다. 체크포인트 메시지로 세므로 재개를 건너 누적된다."""

    limit_kind = "model_calls"


class RepeatedToolCallLimitReachedError(RunLimitReachedError):
    """같은 도구를 같은 인자로 정책의 `max_repeated_tool_calls` 를 넘겨 연속 불렀다."""

    limit_kind = "repeated_tool_calls"


class NoProgressLimitReachedError(RunLimitReachedError):
    """같은 호출과 같은 결과가 정책의 `max_no_progress_turns` 를 넘겨 이어졌다."""

    limit_kind = "no_progress_turns"


class SubagentCallLimitReachedError(RunLimitReachedError):
    """한 run 이 하위 에이전트 `task` 를 정책의 `max_subagents` 만큼 넘게 불렀다 (P71 loop)."""

    limit_kind = "subagent_calls"
