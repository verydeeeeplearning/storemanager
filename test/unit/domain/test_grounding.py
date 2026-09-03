"""PLAN_61 Phase 5.2 — 근거는 **넷**이고 각각이 성숙도를 만든다.

🔴 이 계획의 첫 판은 *"인용 없는 판정은 거부"* 였다. 그것은 **문서가 있는 고객**을 가정한
설계이고, 소규모 프랜차이즈·자영업에는 그 문서가 없다 — fail-closed 로 제품이 안 돈다.
반대로 고치기 전의 코드는 빈 선언에 **무조건 `PASS`** 였다. **둘 다 판단이 아니다.**

⇒ **근거를 넓힌다.** 문서만 근거가 아니라 관측도·업종 기본값도·사람의 확인도 근거다.
그리고 근거의 종류가 **성숙도**를 만들고, 성숙도가 *"단정해도 되는가"* 를 정한다.

    OBSERVED  이 매장 실측 분포     → M1   "평소와 다른데 맞나요"
    DEFAULT   업종 기본값(우리 것)  → M1   "임시 기준"
    CONFIRMED 사람이 ✓             → M2   판정 · 차단 가능
    DOCUMENT  문서 span            → M3   판정 · 차단 가능
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.entities.grounding import (
    Grounding,
    GroundingKind,
    ObservedMetric,
    strongest_maturity,
)
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity

_HASH = "a" * 64


def _observed(**kw: object) -> Grounding:
    base: dict[str, object] = {
        "kind": GroundingKind.OBSERVED,
        "observed_lo": 2.0,
        "observed_hi": 5.0,
        "observed_n": 30,
        "observed_window_days": 14,
        "observed_metric": ObservedMetric.DEGREES_CELSIUS,
    }
    base.update(kw)
    return Grounding(**base)  # type: ignore[arg-type]


def _document(**kw: object) -> Grounding:
    base: dict[str, object] = {
        "kind": GroundingKind.DOCUMENT,
        "doc_id": "manual-2026",
        "page_idx": 7,
        "excerpt_hash": _HASH,
    }
    base.update(kw)
    return Grounding(**base)  # type: ignore[arg-type]


# ── 종류별 필수 필드 ─────────────────────────────────────────────────────────


def test_observed_grounding_needs_a_sample() -> None:
    """🔒 `n` 이 없거나 0이면 근거가 아니다 — 표본 없는 분포는 지어낸 숫자다."""
    assert _observed().maturity is Maturity.M1

    with pytest.raises(InvalidValue):
        _observed(observed_n=0)
    with pytest.raises(InvalidValue):
        _observed(observed_n=None)


def test_observed_range_must_be_ordered() -> None:
    """🥇 `lo > hi` 는 조용히 아무것도 안 맞는 범위가 된다 — 판정이 언제나 '벗어남' 이다."""
    with pytest.raises(InvalidValue):
        _observed(observed_lo=9.0, observed_hi=1.0)


def test_default_grounding_names_its_source() -> None:
    """`DEFAULT{source}` — 출처가 없으면 화면이 *'임시 기준'* 이라 말할 근거가 없다."""
    assert (
        Grounding(kind=GroundingKind.DEFAULT, default_source="industry:cafe").maturity
        is Maturity.M1
    )

    with pytest.raises(InvalidValue):
        Grounding(kind=GroundingKind.DEFAULT)


def test_confirmed_grounding_names_who_and_when() -> None:
    """🔒 **익명 확인은 없다.** M2 는 차단 권한이라 누가 언제 눌렀는지가 감사 대상이다."""
    ok = Grounding(
        kind=GroundingKind.CONFIRMED,
        confirmed_by="owner-1",
        confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
    )
    assert ok.maturity is Maturity.M2

    with pytest.raises(InvalidValue):
        Grounding(kind=GroundingKind.CONFIRMED, confirmed_by="owner-1")
    with pytest.raises(InvalidValue):
        Grounding(kind=GroundingKind.CONFIRMED, confirmed_at=datetime(2026, 8, 31, tzinfo=UTC))


def test_confirmed_at_must_be_timezone_aware() -> None:
    """🔴 naive datetime 은 서버 UTC 로 읽혀 **KST 00~09시에 하루가 밀린다**.

    그 결함은 **낮에 확인하면 영원히 정상으로 보인다**([[timezone-boundary-defects]]).
    """
    with pytest.raises(InvalidValue):
        Grounding(
            kind=GroundingKind.CONFIRMED,
            confirmed_by="owner-1",
            confirmed_at=datetime(2026, 8, 31),  # noqa: DTZ001 — 일부러 naive
        )


def test_document_grounding_pins_span() -> None:
    """`DOCUMENT{doc_id, page_idx, excerpt_hash}` — 셋 다 필수."""
    assert _document().maturity is Maturity.M3

    for missing in ("doc_id", "page_idx", "excerpt_hash"):
        with pytest.raises(InvalidValue):
            _document(**{missing: None})


def test_excerpt_hash_must_be_a_sha256() -> None:
    """🔒 아무 문자열이나 받으면 *"해시가 있다"* 가 **비교할 수 없는 값**이 된다."""
    with pytest.raises(InvalidValue):
        _document(excerpt_hash="not-a-hash")


# ── Phase 0.3 의 발견: OKF 개념 스키마가 고정이다 ────────────────────────────


def test_document_grounding_round_trips_through_citation_ref() -> None:
    """🔴 OKF 개념 스키마는 **고정**이라 `page_idx` 를 직접 못 싣는다(Phase 0.3 실측).

    `upsert` 도 `view` 도 성공하는데 필드만 없어서, 나중에 *"쪽을 모른다"* 로 나타난다.
    그래서 `doc_id#p{page_idx}` 로 접어 `citation_ref`(불투명 문자열)에 싣는다 —
    **인입 파이프라인을 안 건드린다.**
    """
    grounding = _document()

    assert grounding.citation_ref == "manual-2026#p7"

    restored = Grounding.from_citation_ref(grounding.citation_ref, excerpt_hash=_HASH)
    assert restored.doc_id == "manual-2026"
    assert restored.page_idx == 7
    assert restored == grounding


def test_a_doc_id_with_a_hash_is_refused() -> None:
    """🔒 접는 형식이 성립하려면 `doc_id` 에 `#` 이 없어야 한다.

    허용하면 왕복이 **조용히 다른 값**을 돌려준다 — 파싱은 성공하고 쪽만 틀린다.
    """
    with pytest.raises(InvalidValue):
        _document(doc_id="manual#2026")


@pytest.mark.parametrize("ref", ["manual-2026", "manual-2026#7", "manual-2026#p", "#p7"])
def test_an_unfoldable_citation_ref_is_refused(ref: str) -> None:
    """🔒 형식이 아니면 거부한다 — 쪽을 **0으로 가정하지 않는다**."""
    with pytest.raises(InvalidValue):
        Grounding.from_citation_ref(ref, excerpt_hash=_HASH)


# ── 성숙도 ───────────────────────────────────────────────────────────────────


def test_maturity_is_the_max_of_groundings() -> None:
    """근거가 여럿이면 **가장 강한 것**이 성숙도를 정한다."""
    weak = Grounding(kind=GroundingKind.DEFAULT, default_source="industry:cafe")
    strong = Grounding(
        kind=GroundingKind.CONFIRMED,
        confirmed_by="owner-1",
        confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
    )

    assert strongest_maturity((weak, strong)) is Maturity.M2
    assert strongest_maturity((weak, strong, _document())) is Maturity.M3
    assert strongest_maturity((weak,)) is Maturity.M1


def test_no_grounding_is_m0() -> None:
    """🔴 근거가 하나도 없으면 M0 — **판정하지 않는다.** 실패가 아니라 설계다."""
    assert strongest_maturity(()) is Maturity.M0


def test_only_m2_and_above_may_block() -> None:
    """🔒 Q5 를 근거 쪽에서도 고정한다 — 관측·기본값은 영업을 막지 못한다."""
    observed = _observed()
    confirmed = Grounding(
        kind=GroundingKind.CONFIRMED,
        confirmed_by="owner-1",
        confirmed_at=datetime(2026, 8, 31, tzinfo=UTC),
    )

    assert not observed.maturity.can_block()
    assert confirmed.maturity.can_block()
    assert _document().maturity.can_block()


# ── 원문 개정 감지 ───────────────────────────────────────────────────────────


def test_excerpt_hash_detects_a_revised_document() -> None:
    """원문이 바뀌면 hash 가 달라진다 → **Phase 7 의 재승인 신호**.

    🥇 같은 `doc_id`·같은 쪽이어도 다른 근거다. 같다고 보면 개정된 매뉴얼로 옛 판정이
    계속 서 있게 된다.
    """
    before = _document()
    after = _document(excerpt_hash="b" * 64)

    assert before != after
    assert before.citation_ref == after.citation_ref, "쪽은 같다 — 달라진 것은 내용이다"


def test_the_metric_vocabulary_matches_what_the_database_accepts() -> None:
    """🔴 **두 곳이 함께 움직여야 한다** — 도메인 `ObservedMetric` 과 `0102` 의 CHECK.

    한쪽만 늘리면 증상이 갈린다: 도메인이 넓으면 만들어 놓고 **INSERT 에서** 죽고,
    DB 가 넓으면 시드가 넣은 값을 **읽을 때** 죽는다. 둘 다 원인과 안 닮는다
    ([[sync-list-cannot-count-itself]]).
    """
    import re
    from pathlib import Path as _Path

    migration = (
        _Path(__file__).resolve().parents[3]
        / "src/infrastructure/persistence/migrations/0102_observed_metric.sql"
    ).read_text(encoding="utf-8")
    clause = re.search(r"observed_metric IN\s*\((.*?)\)", migration, re.S)

    assert clause, "0102 에서 observed_metric 의 값 목록을 못 찾았다 — 파서가 낡았다"
    in_db = {value.strip().strip("'") for value in clause.group(1).split(",")}
    assert in_db == {metric.value for metric in ObservedMetric}
