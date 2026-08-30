"""대화 표면 값객체 — 점주의 질문과 그 답 (SPEC_에이전트_대화표면_v2 §5·§6).

🔒 **외부 의존 0.** stdlib 만 쓴다(`test_clean_arch_boundaries.py` 가 강제).

이 모듈이 지키는 것은 문구가 아니라 **무엇을 실어야 답이 성립하는가**다. 응답 4유형은
모양이 다른 게 아니라 짊어지는 증거가 다르고, 그 차이가 하중을 받는다:

    ANSWER   근거 없이는 못 선다 — 근거 0건이면 그것은 답이 아니라 UNKNOWN 이다
    PROPOSAL 승인 행 없이는 못 선다 — 승인 행 없는 "처리했습니다"가 계약 위반이다
    REFUSAL  근거를 **실으면 안 된다** — 거절하면서 그 데이터를 붙이면 유출이다
    UNKNOWN  "없다"와 다르다 — 이 구분이 없으면 모델이 둘을 같은 문장으로 답한다

🔴 **UNKNOWN 을 1급으로 둔 이유.** *"없습니다"* 와 *"확인 못 했습니다"* 는 전혀 다른
   말인데, 조회가 비면 둘이 똑같이 생긴다. 유형을 안 나누면 모델은 항상 앞엣것을 고른다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

# 🔒 **아래층에서 올라온다.** 포트 시그니처가 이 둘을 쓰므로 정의는 `ports` 에 있다 —
#    반대로 두면 `entities/write.py → ports` 와 맞물려 순환이 된다(실측 2026-08-25).
#    여기서 재수출하는 것은 소비자가 한 곳만 보면 되게 하려는 것이다.
from src.domain.interfaces.ports.assistant import ObservationStatus, QueryScope


class AnswerKind(StrEnum):
    """응답 4유형. 셋은 종결형이고 후속 발화를 부르는 것은 ANSWER 하나뿐이다."""

    ANSWER = "answer"
    """조회·분석 답변. 근거를 반드시 동반한다."""

    PROPOSAL = "proposal"
    """집행 제안. 승인 행을 만들었고 **아직 아무 효과도 없다**."""

    REFUSAL = "refusal"
    """권한·범위상 답하지 않는다. 능력 부족이 아니다."""

    UNKNOWN = "unknown"
    """확인하지 못했다. 없다는 뜻이 아니다."""


class RefusalReason(StrEnum):
    """거절 사유 — 셋의 **문구가 각각 다르다**(SPEC v2 §5.3).

    묶어서 *"못 해요"* 로 답하면 권한 문제가 고장으로 읽힌다.
    """

    OUT_OF_SCOPE = "out_of_scope"
    """이 표면이 답하지 않기로 한 영역(노무 수당 계산 등). 대안 화면을 함께 낸다."""

    FOREIGN_STORE = "foreign_store"
    """테넌트 경계 밖. 🔒 존재 여부 자체를 흘리지 않는다."""

    INSUFFICIENT_ROLE = "insufficient_role"
    """역할이 모자란다(직원이 점주 전용 작업을 요청)."""


class EvidenceKind(StrEnum):
    """근거의 두 형태 — 조회와 분석은 근거의 **정체**가 다르다."""

    ROWS = "rows"
    """저장된 행. 근거 = *"어느 화면의 어느 값인지"* → 링크."""

    COMPUTATION = "computation"
    """계산된 값. 저장된 행이 없다 → 근거 = **입력 + 계산식**(사용자 결정 2026-08-25)."""


def resolve_status(statuses: Iterable[ObservationStatus]) -> ObservationStatus:
    """여러 조회 결과를 하나의 단정 가능성으로 접는다.

    🔴 **빈 입력은 UNKNOWN 이다.** 아무것도 안 봤으면 없다고 말할 수 없다 — 이 한 줄이
       없으면 조회를 하나도 못 돌린 경우가 *"없습니다"* 로 나간다.

    🔒 **하나라도 UNKNOWN 이면 결론도 UNKNOWN.** 확실한 입력만 골라 답하면, 답은 그럴듯한데
       근거의 절반이 비어 있다. 그 상태는 화면에서 구별되지 않는다.
    """
    seen = tuple(statuses)
    if not seen:
        return ObservationStatus.UNKNOWN
    if ObservationStatus.UNKNOWN in seen:
        return ObservationStatus.UNKNOWN
    if ObservationStatus.FOUND in seen:
        return ObservationStatus.FOUND
    return ObservationStatus.ABSENT


@dataclass(frozen=True, slots=True)
class EvidenceColumn:
    """표의 열. `numeric` 은 우측정렬 + `tabular-nums` 로 렌더된다.

    🔒 숫자가 흔들리면 12행을 눈으로 비교할 수 없다(`_설계브리프` §3.1).
    """

    label: str
    numeric: bool = False


@dataclass(frozen=True, slots=True)
class EvidenceTable:
    """*"표 펼치기"* 가 펼치는 것. 셀은 **이미 서식이 입혀진 문자열**이다.

    도메인은 통화·백분율 서식을 모른다. 어댑터가 서식을 입히고 열에 `numeric` 을 표시한다.
    """

    columns: tuple[EvidenceColumn, ...]
    rows: tuple[tuple[str, ...], ...]
    highlight_row: int | None = None
    """*"지금 보는 곳"*. 12행 중 자기 매장을 눈으로 찾게 하지 않는다."""

    def __post_init__(self) -> None:
        width = len(self.columns)
        if not width:
            raise ValueError("EvidenceTable.columns 는 비어 있을 수 없다")
        for row in self.rows:
            if len(row) != width:
                # 🔴 열 수가 어긋난 표는 **렌더에 성공하고** 틀린 값이 옆 칸에 들어간다.
                raise ValueError(f"row 폭이 columns({width})와 다르다: {len(row)}")
        if self.highlight_row is not None and not 0 <= self.highlight_row < len(self.rows):
            raise ValueError(f"highlight_row 가 표 밖이다: {self.highlight_row}")


@dataclass(frozen=True, slots=True)
class EvidenceLink:
    """근거가 사는 화면. 대화는 화면을 **대체하지 않고 겸한다**."""

    label: str
    href: str


@dataclass(frozen=True, slots=True)
class Evidence:
    """답이 짊어지는 근거."""

    kind: EvidenceKind
    summary: str
    method: str | None = None
    """계산식 — COMPUTATION 필수. 예: `공헌이익률 = (매출 − 직접원가) ÷ 매출`."""
    table: EvidenceTable | None = None
    links: tuple[EvidenceLink, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.summary.strip():
            raise ValueError("Evidence.summary 는 비어 있을 수 없다")
        if self.kind is EvidenceKind.COMPUTATION:
            # 🔒 사용자 결정(2026-08-25): 입력 + **계산식**을 노출한다. 숫자만 보이면
            #    점주는 그것이 어떻게 나왔는지 모르고, 그러면 틀렸을 때 틀린 줄도 모른다.
            if not (self.method or "").strip():
                raise ValueError("COMPUTATION 근거는 method(계산식)가 필요하다")
            if self.table is None:
                raise ValueError("COMPUTATION 근거는 table(입력)이 필요하다")
        elif not self.links:
            # 조회 근거는 "어느 화면의 어느 값인지"다. 링크가 없으면 확인할 방법이 없다.
            raise ValueError("ROWS 근거는 links 가 최소 1개 필요하다")


@dataclass(frozen=True, slots=True)
class QueryAnswer:
    """점주의 질문 하나에 대한 답 — 유형마다 실어야 하는 것이 다르다."""

    kind: AnswerKind
    text: str
    evidence: Evidence | None = None
    approval_request_id: str | None = None
    refusal_reason: RefusalReason | None = None

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("QueryAnswer.text 는 비어 있을 수 없다")

        if self.kind is AnswerKind.ANSWER:
            if self.evidence is None:
                # 🔴 근거 없는 단정 금지. 유스케이스가 아니라 여기서 막는다 —
                #    호출자가 하나 늘 때마다 같은 검사를 다시 심을 수는 없다.
                raise ValueError("ANSWER 는 evidence 가 필요하다 (근거 없는 단정 금지)")

        elif self.kind is AnswerKind.PROPOSAL:
            if self.evidence is None:
                raise ValueError("PROPOSAL 은 evidence 가 필요하다 (근거 없는 제안 금지)")
            if not (self.approval_request_id or "").strip():
                # 🔴 승인 행 없는 제안은 "보냈습니다"로 읽히고, 그리고 아무 일도 안 일어난다.
                raise ValueError("PROPOSAL 은 approval_request_id 가 필요하다")

        elif self.kind is AnswerKind.REFUSAL:
            if self.refusal_reason is None:
                raise ValueError("REFUSAL 은 refusal_reason 이 필요하다")
            if self.evidence is not None:
                # 🔒 보안 불변식 — 다른 매장을 거절하면서 그 매장 표를 붙이면
                #    거절이 아니라 유출이다.
                raise ValueError("REFUSAL 은 evidence 를 실을 수 없다")

        elif self.approval_request_id is not None:
            # UNKNOWN — 확인도 못 한 일로 승인 행을 만들 수는 없다.
            raise ValueError("UNKNOWN 은 approval_request_id 를 실을 수 없다")


__all__ = [
    "AnswerKind",
    "Evidence",
    "EvidenceColumn",
    "EvidenceKind",
    "EvidenceLink",
    "EvidenceTable",
    "ObservationStatus",
    "QueryAnswer",
    "QueryScope",
    "RefusalReason",
    "resolve_status",
]
