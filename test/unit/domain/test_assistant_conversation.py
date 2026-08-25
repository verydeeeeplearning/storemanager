"""대화 표면 도메인 계약 (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2 §5·§6).

여기서 지키는 것은 **문구가 아니라 불변식**이다. 응답 4유형은 형태가 다른 게 아니라
*무엇을 실어야 하는가*가 다르고, 그 차이가 하중을 받는다:

- `ANSWER` 는 근거 없이 설 수 없다 — 근거 0건이면 그것은 답이 아니라 `UNKNOWN` 이다.
- `PROPOSAL` 은 승인 행 없이 설 수 없다 — 승인 행 없는 *"처리했습니다"* 가 계약 위반이다.
- `REFUSAL` 은 근거를 **실으면 안 된다** — 다른 매장을 거절하면서 그 매장 표를 붙이면
  거절이 아니라 유출이다.
- `UNKNOWN` 은 *"없다"* 와 다르다. 이 구분이 없으면 모델이 둘을 같은 문장으로 답한다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceColumn,
    EvidenceKind,
    EvidenceLink,
    EvidenceTable,
    ObservationStatus,
    QueryAnswer,
    QueryScope,
    RefusalReason,
    resolve_status,
)

_LINK = EvidenceLink(label="마진 분석 — 칠곡점 8월", href="/store/margin?store=chilgok")
_ROWS = Evidence(kind=EvidenceKind.ROWS, summary="마진 리포트 1건", links=(_LINK,))
_TABLE = EvidenceTable(
    columns=(
        EvidenceColumn("매장"),
        EvidenceColumn("매출", numeric=True),
        EvidenceColumn("공헌이익률", numeric=True),
    ),
    rows=(("칠곡점", "8,200,000", "28.2%"), ("남천점", "12,400,000", "36.3%")),
    highlight_row=0,
)
_CALC = Evidence(
    kind=EvidenceKind.COMPUTATION,
    summary="12개 매장 공헌이익률 비교",
    method="공헌이익률 = (매출 − 직접원가) ÷ 매출",
    table=_TABLE,
)


# ── QueryScope — 범위는 서버가 주입한다 ──────────────────────────────────────


def test_scope_permits_only_listed_stores() -> None:
    scope = QueryScope(tenant_id="t1", store_ids=("s1", "s2"))
    assert scope.permits("s1")
    assert not scope.permits("s3")


def test_empty_scope_permits_nothing() -> None:
    """🔒 빈 범위가 '전부 허용'으로 열리면 안 된다 — 그 방향의 fail-open 이 최악이다."""
    assert not QueryScope(tenant_id="t1", store_ids=()).permits("s1")


def test_scope_narrow_drops_foreign_ids_and_keeps_order() -> None:
    """모델이 매장 id 를 지어내도 범위 밖은 조용히 걸러진다(거절이 아니라 축소)."""
    scope = QueryScope(tenant_id="t1", store_ids=("s1", "s2", "s3"))
    assert scope.narrow(["s3", "sX", "s1"]) == ("s3", "s1")


def test_scope_narrow_with_no_request_returns_whole_scope() -> None:
    """*"12개 매장 비교해줘"* — 매장을 안 찍으면 범위 전체가 대상이다."""
    scope = QueryScope(tenant_id="t1", store_ids=("s1", "s2"))
    assert scope.narrow([]) == ("s1", "s2")


# ── resolve_status — 비었을 때 무엇이라 말할 것인가 ───────────────────────────


def test_no_observation_is_unknown_not_absent() -> None:
    """🔴 근거 0건은 *"없습니다"* 가 아니다. 이 한 줄이 없으면 모델이 단정한다."""
    assert resolve_status([]) is ObservationStatus.UNKNOWN


def test_any_unknown_input_makes_the_whole_answer_unknown() -> None:
    """입력 하나가 불확실하면 결론도 불확실하다 — 확실한 쪽만 보고 답하지 않는다."""
    assert (
        resolve_status([ObservationStatus.FOUND, ObservationStatus.UNKNOWN])
        is ObservationStatus.UNKNOWN
    )


def test_all_absent_is_absent() -> None:
    """전수 확인이 가능한 조회(EXHAUSTIVE)만 여기 온다 — 그때는 *"없습니다"* 가 참이다."""
    assert (
        resolve_status([ObservationStatus.ABSENT, ObservationStatus.ABSENT])
        is ObservationStatus.ABSENT
    )


def test_one_found_beats_absent() -> None:
    assert (
        resolve_status([ObservationStatus.ABSENT, ObservationStatus.FOUND])
        is ObservationStatus.FOUND
    )


# ── Evidence — 근거의 두 형태 ────────────────────────────────────────────────


def test_computation_evidence_requires_the_formula() -> None:
    """🔒 사용자 결정(2026-08-25): 입력 + **계산식**을 근거로 노출한다.

    숫자만 보이면 점주는 그것이 어떻게 나왔는지 모르고, 그러면 틀렸을 때 틀린 줄도 모른다.
    """
    with pytest.raises(ValueError, match="method"):
        Evidence(kind=EvidenceKind.COMPUTATION, summary="비교했어요", table=_TABLE)


def test_computation_evidence_requires_the_table() -> None:
    """*"표 펼치기"* 가 펼칠 것이 없으면 접힌 화살표만 남는다."""
    with pytest.raises(ValueError, match="table"):
        Evidence(kind=EvidenceKind.COMPUTATION, summary="비교했어요", method="a ÷ b")


def test_row_evidence_requires_at_least_one_link() -> None:
    """조회 근거는 *"어느 화면의 어느 값인지"* 다. 링크가 없으면 확인할 방법이 없다."""
    with pytest.raises(ValueError, match="links"):
        Evidence(kind=EvidenceKind.ROWS, summary="마진 리포트 1건")


def test_table_rows_must_match_column_count() -> None:
    """열 수가 어긋난 표는 렌더에 성공하고 **틀린 값이 옆 칸에 들어간다**."""
    with pytest.raises(ValueError, match="columns"):
        EvidenceTable(columns=(EvidenceColumn("매장"),), rows=(("칠곡점", "28.2%"),))


def test_highlight_row_must_be_inside_the_table() -> None:
    with pytest.raises(ValueError, match="highlight_row"):
        EvidenceTable(columns=(EvidenceColumn("매장"),), rows=(("칠곡점",),), highlight_row=5)


# ── QueryAnswer — 유형마다 실어야 하는 것이 다르다 ───────────────────────────


def test_answer_requires_evidence() -> None:
    """🔴 근거 없는 단정 금지. 유스케이스가 아니라 **여기서** 막는다."""
    with pytest.raises(ValueError, match="evidence"):
        QueryAnswer(kind=AnswerKind.ANSWER, text="28.2% 입니다")


def test_answer_with_evidence_is_valid() -> None:
    answer = QueryAnswer(kind=AnswerKind.ANSWER, text="28.2% 입니다", evidence=_CALC)
    assert answer.evidence is _CALC


def test_proposal_requires_an_approval_request_id() -> None:
    """🔴 승인 행 없는 제안은 *"보냈습니다"* 로 읽힌다 — 그리고 아무 일도 안 일어난다."""
    with pytest.raises(ValueError, match="approval_request_id"):
        QueryAnswer(kind=AnswerKind.PROPOSAL, text="재제출을 요청할 준비를 했어요", evidence=_ROWS)


def test_proposal_requires_evidence_too() -> None:
    """근거 없는 제안은 추측이다. 승인 행까지 만드는 추측은 더 나쁘다."""
    with pytest.raises(ValueError, match="evidence"):
        QueryAnswer(kind=AnswerKind.PROPOSAL, text="요청 준비 완료", approval_request_id="ap-1")


def test_refusal_requires_a_reason() -> None:
    with pytest.raises(ValueError, match="refusal_reason"):
        QueryAnswer(kind=AnswerKind.REFUSAL, text="답하지 않습니다")


def test_refusal_must_not_carry_evidence() -> None:
    """🔒 **보안 불변식.** 다른 매장을 거절하면서 그 매장 표를 붙이면 거절이 아니라 유출이다."""
    with pytest.raises(ValueError, match="evidence"):
        QueryAnswer(
            kind=AnswerKind.REFUSAL,
            text="그 매장은 조회 권한이 없어요",
            refusal_reason=RefusalReason.FOREIGN_STORE,
            evidence=_CALC,
        )


def test_unknown_must_not_carry_an_approval_request() -> None:
    """확인도 못 한 일로 승인 행을 만들 수는 없다."""
    with pytest.raises(ValueError, match="approval_request_id"):
        QueryAnswer(
            kind=AnswerKind.UNKNOWN, text="지금은 확인이 어려워요", approval_request_id="ap-1"
        )


def test_unknown_needs_no_evidence() -> None:
    """*"확인 못 했다"* 는 근거 없이 성립하는 유일한 답이다."""
    assert QueryAnswer(kind=AnswerKind.UNKNOWN, text="지금은 확인이 어려워요").evidence is None


def test_every_answer_needs_text() -> None:
    with pytest.raises(ValueError, match="text"):
        QueryAnswer(kind=AnswerKind.UNKNOWN, text="   ")


# ── 양성 대조 — 위 금지들이 0건 매치로 통과하지 않는다 ────────────────────────


def test_all_four_kinds_have_a_valid_construction() -> None:
    """🔒 금지만 걸고 허용을 안 재면, 전부 막아 놓고도 스위트가 초록이다."""
    valid = (
        QueryAnswer(kind=AnswerKind.ANSWER, text="28.2%", evidence=_CALC),
        QueryAnswer(
            kind=AnswerKind.PROPOSAL,
            text="승인 대기 1건을 만들었어요",
            evidence=_ROWS,
            approval_request_id="ap-1",
        ),
        QueryAnswer(
            kind=AnswerKind.REFUSAL,
            text="제가 답하지 않습니다",
            refusal_reason=RefusalReason.OUT_OF_SCOPE,
        ),
        QueryAnswer(kind=AnswerKind.UNKNOWN, text="지금은 확인이 어려워요"),
    )
    assert {a.kind for a in valid} == set(AnswerKind)
