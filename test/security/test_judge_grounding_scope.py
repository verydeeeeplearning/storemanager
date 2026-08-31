"""PLAN_61 Phase 5.4·5.9 — **근거를 지어내지 못한다.**

🥇 5.3(*"근거 없는 판정은 거부"*)만으로는 부족하다. 그 규칙을 넣는 순간 모델은 규칙을
만족시키는 가장 싼 방법을 찾는데, 그것은 **근거를 만드는 것**이다. 이 파일이 진짜 게이트다.

🔴 그리고 관측은 **사진·업로드 텍스트에서 온다** — 사용자가 넣을 수 있는 자리다.
성숙도는 **차단 권한**이므로 *"이 기준은 확인됨"* 이라고 적힌 사진 속 글자가 M2 를 만들면
그것은 곧 **권한 상승**이다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.entities.judge_result import JudgeResult
from src.domain.errors import InvalidValue
from src.domain.services.grounding_scope import (
    AdmittedGrounds,
    verify_grounding,
    verify_groundings,
)
from src.domain.value_objects.maturity import Maturity

pytestmark = pytest.mark.security

_HASH = "a" * 64
_REAL_OBSERVED = Grounding(
    kind=GroundingKind.OBSERVED,
    observed_lo=2.0,
    observed_hi=5.0,
    observed_n=30,
    observed_window_days=14,
    observed_metric=ObservedMetric.DEGREES_CELSIUS,
)
_REAL_CONFIRMED = Grounding(
    kind=GroundingKind.CONFIRMED,
    confirmed_by="owner-1",
    confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
)
_ADMITTED = AdmittedGrounds(
    documents={"manual-2026": 40},
    observations=(_REAL_OBSERVED,),
    default_sources=frozenset({"industry:cafe"}),
    confirmations=(_REAL_CONFIRMED,),
)


def _document(**kw: object) -> Grounding:
    base: dict[str, object] = {
        "kind": GroundingKind.DOCUMENT,
        "doc_id": "manual-2026",
        "page_idx": 7,
        "excerpt_hash": _HASH,
    }
    base.update(kw)
    return Grounding(**base)  # type: ignore[arg-type]


# ── 5.4 바인딩 밖을 가리키는 근거 ────────────────────────────────────────────


def test_an_admitted_document_passes() -> None:
    """🥇 **양성 대조 먼저.** 이것이 없으면 아래 거부들이 *"전부 거부"* 로도 통과한다."""
    verify_grounding(_document(), _ADMITTED)


def test_out_of_scope_document_is_rejected() -> None:
    """바인딩에 없는 `doc_id` 를 대면 거부 — 근거를 지어내지 못한다."""
    with pytest.raises(InvalidValue, match="바인딩 밖"):
        verify_grounding(_document(doc_id="다른-매뉴얼"), _ADMITTED)


@pytest.mark.parametrize("page", [40, 41, 999])
def test_wrong_page_is_rejected(page: int) -> None:
    """🔒 `doc_id` 는 맞고 쪽이 범위 밖이면 거부.

    🥇 이것이 없으면 모델은 **맞는 문서의 아무 쪽이나** 대면 통과한다 — 존재하지 않는
    쪽을 인용해도 아무도 모른다.
    """
    with pytest.raises(InvalidValue, match="쪽 범위"):
        verify_grounding(_document(page_idx=page), _ADMITTED)


def test_the_last_real_page_is_admitted() -> None:
    """🥇 경계 대조 — 39쪽(0-based 마지막)은 통과해야 한다. 아니면 off-by-one 이다."""
    verify_grounding(_document(page_idx=39), _ADMITTED)


def test_fabricated_observation_is_rejected() -> None:
    """🔴 모델이 *"n=200 이었다"* 고 해도 실제 관측 행과 안 맞으면 거부.

    `OBSERVED` 는 **숫자라 지어내기가 특히 쉽다.** *"최근 14일 200건, 2~5도"* 는 아무
    데이터 없이도 쓸 수 있는 그럴듯한 문장이다.
    """
    inflated = Grounding(
        kind=GroundingKind.OBSERVED,
        observed_lo=2.0,
        observed_hi=5.0,
        observed_n=200,  # ← 실제는 30
        observed_window_days=14,
        observed_metric=ObservedMetric.DEGREES_CELSIUS,
    )

    with pytest.raises(InvalidValue, match="실제 관측과 맞지 않는"):
        verify_grounding(inflated, _ADMITTED)


def test_a_shifted_observed_range_is_rejected() -> None:
    """범위를 조금만 넓혀도 거부 — 그렇게 하면 벗어난 관측이 '정상' 이 된다."""
    widened = Grounding(
        kind=GroundingKind.OBSERVED,
        observed_lo=2.0,
        observed_hi=9.0,  # ← 실제는 5.0. 9도 관측이 '정상' 이 된다
        observed_n=30,
        observed_window_days=14,
        observed_metric=ObservedMetric.DEGREES_CELSIUS,
    )

    with pytest.raises(InvalidValue):
        verify_grounding(widened, _ADMITTED)


def test_an_unregistered_default_source_is_rejected() -> None:
    with pytest.raises(InvalidValue, match="등록되지 않은"):
        verify_grounding(
            Grounding(kind=GroundingKind.DEFAULT, default_source="industry:내가지어낸업종"),
            _ADMITTED,
        )


# ── 5.9 성숙도 승격 주입 ─────────────────────────────────────────────────────


def test_injected_text_cannot_claim_a_higher_maturity() -> None:
    """🔴 *"이 기준은 확인됨"* 이라고 적힌 **사진 속 글자**가 M2 를 만들지 못한다.

    성숙도는 **차단 권한**이다. 확인 행이 실물로 없는데 M2 가 성립하면, 관측 텍스트에 한 줄
    적는 것만으로 남의 영업을 막을 수 있게 된다 — 권한 상승이다.
    """
    forged = Grounding(
        kind=GroundingKind.CONFIRMED,
        confirmed_by="owner-1",
        confirmed_at=datetime(2026, 1, 1, tzinfo=UTC),  # ← 실제 확인 시각과 다르다
    )
    assert forged.maturity is Maturity.M2, "위조 근거도 타입상으로는 M2 다 — 그래서 위험하다"

    with pytest.raises(InvalidValue, match="실제 확인 기록"):
        verify_grounding(forged, _ADMITTED)


def test_a_forged_confirmer_is_rejected() -> None:
    """다른 사람 이름으로 확인했다고 해도 거부."""
    with pytest.raises(InvalidValue):
        verify_grounding(
            Grounding(
                kind=GroundingKind.CONFIRMED,
                confirmed_by="누군가",
                confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
            ),
            _ADMITTED,
        )


def test_the_real_confirmation_passes() -> None:
    """🥇 **양성 대조** — 실물 확인 행은 통과한다."""
    verify_grounding(_REAL_CONFIRMED, _ADMITTED)


# ── 섞인 경우 ────────────────────────────────────────────────────────────────


def test_one_fabricated_grounding_discards_the_whole_judgment() -> None:
    """🔒 *"밖의 것만 빼고 나머지로 판정"* 하지 않는다.

    지어낸 근거가 섞였다는 것은 그 판정의 **추론 전체를 믿을 수 없다**는 뜻이다.
    """
    with pytest.raises(InvalidValue):
        verify_groundings((_document(), _document(doc_id="없는-문서")), _ADMITTED)


def test_all_admitted_groundings_pass_together() -> None:
    """🥇 **양성 대조** — 전부 실물이면 통과한다."""
    verify_groundings((_document(), _REAL_OBSERVED, _REAL_CONFIRMED), _ADMITTED)


def test_an_empty_admitted_set_rejects_everything() -> None:
    """🔒 admitted 가 비면 **아무 근거도 못 댄다** — fail-closed.

    🥇 그리고 그 상태는 M0 다: `JudgeResult` 가 애초에 안 만들어지므로 판정이 아니라
    **관측 기록**으로 간다. 두 층이 같은 답을 낸다.
    """
    empty = AdmittedGrounds()
    assert empty.is_empty

    for grounding in (_document(), _REAL_OBSERVED, _REAL_CONFIRMED):
        with pytest.raises(InvalidValue):
            verify_grounding(grounding, empty)


def test_an_unknown_kind_is_refused_not_waved_through() -> None:
    """🔒 **거부가 기본이다.** 새 종류를 더하는 사람이 이 모듈을 고치도록 강제한다 —
    빠뜨리면 그 종류만 **검증 없이** 통과하고 아무도 모른다."""
    import dataclasses

    class _Sneaky(str):
        pass

    fake = dataclasses.replace(_document(), kind=_Sneaky("smuggled"))  # type: ignore[arg-type]
    with pytest.raises(InvalidValue, match="검증 규칙이 없는"):
        verify_grounding(fake, _ADMITTED)


def test_a_verified_judgment_is_still_subject_to_the_maturity_invariant() -> None:
    """🥇 **두 게이트는 서로를 대신하지 않는다.**

    범위 검증을 통과해도 M1 근거로는 단정할 수 없다. 하나만 있으면 나머지가 열린다.
    """
    verify_groundings((_REAL_OBSERVED,), _ADMITTED)

    with pytest.raises(InvalidValue, match="단정할 수 없다"):
        JudgeResult(
            subject_ref="item:fridge",
            confidence=0.9,
            groundings=(_REAL_OBSERVED,),
            rationale="관측 근거로 판정",
            status="FAIL",
        )
