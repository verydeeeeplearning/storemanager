"""근거가 **바인딩 밖을 가리키지 않는가** (PLAN_61 Phase 5.4·5.14).

## 🔴 근거를 요구하면 모델은 근거를 *만든다*

*"근거 없는 판정은 거부"* 만으로는 부족하다. 그 규칙을 넣는 순간 모델은 규칙을 만족시키는
가장 싼 방법을 찾는데, 그것은 **근거를 지어내는 것**이다. 그래서 진짜 게이트는 여기다.

`OBSERVED` 가 특히 위험하다 — **숫자라서 지어내기 쉽고**, 지어낸 숫자는 그럴듯하다.
*"최근 14일 30건, 2~5도"* 는 아무 데이터 없이도 쓸 수 있는 문장이다. 그래서 실제 관측 행과
**값까지** 대조한다.

## ⚠️ 계획서가 *"쓰던 검증기를 쓴다"* 고 했지만 그런 것이 없었다 (2026-08-31 실측)

`dossier_producer` 는 admitted 사실을 `selected_refs` 로 **projection 에 실어 모델에게 보여
주는** 것까지 한다(`dossier_producer.py:96`). 그리고 도구를 안 준다. 하지만 **모델이 돌려준
근거를 그 집합과 대조하는 코드는 없다** — 범위 강제는 *"보여주지 않는다 + 프롬프트"* 이고
사후 검증이 아니다. `grant_dossier._ref` 도 **접두사 모양**만 본다(`is not an admitted
opaque ref` 라는 문구와 달리 admitted 집합을 모른다).

⇒ 재사용할 것이 없으므로 여기서 처음 만든다. 🔒 **두 벌이 되지 않게** 이 모듈 하나가
소유하고, dossier 경로가 나중에 사후 검증을 원하면 여기를 쓴다.

외부 무의존(Clean Arch).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from src.domain.entities.grounding import Grounding, GroundingKind
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity


@dataclass(frozen=True)
class AdmittedGrounds:
    """이 run 이 근거로 쓸 수 있는 것의 **전부**.

    🔒 서버가 만든다. 모델이 여기 없는 것을 대면 그것은 지어낸 것이다.
    """

    documents: Mapping[str, int] = field(default_factory=dict)
    """`doc_id -> 쪽 수`. 쪽 범위 검사에 쓴다 — doc_id 만 맞고 쪽이 틀린 인용을 막는다."""
    observations: tuple[Grounding, ...] = ()
    """실제 관측 행. 🔴 **값까지** 대조한다 — 숫자는 지어내기 쉽다."""
    default_sources: frozenset[str] = frozenset()
    """우리가 깔아 둔 업종 기본값의 출처들."""
    confirmations: tuple[Grounding, ...] = ()
    """실제 확인 행. 🔒 M2 는 차단 권한이라 *"누가 언제"* 가 실물과 맞아야 한다."""

    @property
    def is_empty(self) -> bool:
        return not (
            self.documents or self.observations or self.default_sources or self.confirmations
        )


def verify_grounding(grounding: Grounding, admitted: AdmittedGrounds) -> None:
    """근거 하나가 admitted 범위 안인가. 아니면 `InvalidValue`.

    🔒 **거부가 기본이다.** 알 수 없는 종류가 생기면 통과시키지 않는다 — 새 종류를 더하는
    사람이 여기를 고치도록 강제한다(빠뜨리면 그 종류는 **검증 없이** 통과한다).
    """
    if grounding.kind is GroundingKind.DOCUMENT:
        pages = admitted.documents.get(grounding.doc_id or "")
        if pages is None:
            raise InvalidValue(
                f"바인딩 밖의 문서를 근거로 댔다: {grounding.doc_id!r} — 근거는 지어낼 수 없다"
            )
        if not (0 <= (grounding.page_idx or 0) < pages):
            raise InvalidValue(
                f"문서 {grounding.doc_id!r} 의 쪽 범위 밖이다: "
                f"p{grounding.page_idx} (전체 {pages}쪽)"
            )
        return

    if grounding.kind is GroundingKind.OBSERVED:
        if grounding not in admitted.observations:
            # 🔴 값까지 같아야 한다. `Grounding` 이 frozen dataclass 라 동등성이 곧 값 비교다.
            raise InvalidValue(
                "실제 관측과 맞지 않는 수치를 근거로 댔다 "
                f"(lo={grounding.observed_lo}, hi={grounding.observed_hi}, "
                f"n={grounding.observed_n}, window={grounding.observed_window_days})"
            )
        return

    if grounding.kind is GroundingKind.DEFAULT:
        if (grounding.default_source or "") not in admitted.default_sources:
            raise InvalidValue(f"등록되지 않은 기본값 출처다: {grounding.default_source!r}")
        return

    if grounding.kind is GroundingKind.CONFIRMED:
        if grounding not in admitted.confirmations:
            # 🔴 이것이 **성숙도 승격 주입**을 막는 자리다. 확인 행이 실물로 없는데 M2 가
            #    성립하면, 관측 텍스트에 *"이 기준은 확인됨"* 이라고 적는 것만으로
            #    **차단 권한**이 생긴다.
            raise InvalidValue(
                f"실제 확인 기록과 맞지 않는다: by={grounding.confirmed_by!r} "
                f"at={grounding.confirmed_at!r} — 확인은 사람이 제품 표면에서 남긴다"
            )
        return

    raise InvalidValue(f"검증 규칙이 없는 근거 종류다: {grounding.kind!r}")


def verify_groundings(groundings: tuple[Grounding, ...], admitted: AdmittedGrounds) -> None:
    """근거 전부가 범위 안인가. 🔒 하나라도 밖이면 판정 전체를 버린다.

    ⚠️ *"밖의 것만 빼고 나머지로 판정"* 하지 않는다. 지어낸 근거가 섞였다는 것은 그 판정의
    **추론 전체를 믿을 수 없다**는 뜻이다.
    """
    for grounding in groundings:
        verify_grounding(grounding, admitted)


def strongest_admitted_maturity(admitted: AdmittedGrounds) -> Maturity:
    """이 집합이 허용하는 **가장 높은 성숙도** (PLAN_61 Phase 6.5).

    🔴 **차단 가능 여부를 여기서 읽는다.** 확인이 철회되면 `admitted.confirmations` 가
    비고, 그러면 이 값이 M2 아래로 내려가 `BLOCK` 게이트가 다시 강등된다 — 철회가
    *효력*을 갖는 자리가 정확히 여기다.

    🔒 비면 `M0` — *"판정하지 않는다"* 이지 실패가 아니다. 기준이 하나도 없는 매장이
    이 제품의 기본 상태다.
    """
    best = Maturity.M0
    if admitted.default_sources or admitted.observations:
        best = Maturity.M1
    if admitted.confirmations:
        best = Maturity.M2
    if admitted.documents:
        best = Maturity.M3
    return best
