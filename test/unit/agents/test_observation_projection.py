"""제품 표 → 에이전트 관측 저장소 **단방향 투영** (PLAN_58 Phase 5).

## 🔴 왜 이것이 없으면 에이전트가 아무 말도 못 하나

에이전트의 사실 입력은 제품 테이블이 아니라 **LangGraph Store**(`agent_store`)에서 온다
(`observation_repo.CATALOG_PATHS`). 그런데 그 네 접두사에 쓰는 production 코드가 **0건**
이었고 표는 비어 있었다(실측 2026-08-25 · 2026-08-26 재확인).

그래서 실 DeepSeek 로 완주한 run 이 도구마다 `absent` 를 받고 지시문대로
*"확인 불가 → 알리지 않음"* 을 택한다. **옳은 동작이 빈 화면으로 보인다**
([[readers-without-a-writer]] 다섯 번째 자리).

## 🔒 RED 는 **소비자 쪽에서, 모양마다 하나씩**

*"행이 생겼다"* 는 이음매를 증명하지 못한다. 그래서 여기서는 `StoreObservations` ·
`StoreProfiles` — 에이전트가 **실제로 쓰는 조회기**로 되읽는다. 투영이 만든 문서가
그 조회기의 파서(`_record_to_evidence`)를 통과하지 못하면 행은 있는데 여전히 `absent` 다.

## 🔒 투영은 **단방향**이고 **문서 단위 덮어쓰기**다

스토어는 제품의 사본이지 정본이 아니다. 되돌려 쓰는 경로를 만들지 않는다.

그리고 사실 하나에 문서 하나를 만들면 **제품에서 지운 것이 스토어에 남는다** — 폐기된
기준으로 판정하게 된다. 그래서 구획마다 문서 하나에 목록을 담아 통째로 덮어쓴다
(`_to_evidence` 가 JSON 배열을 레코드 여러 개로 편다).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from langgraph.store.memory import InMemoryStore
from src.domain.agents.interfaces.observation import ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.domain.services.korea_time import KST
from src.infrastructure.agents.persistence.observation_projection import (
    CriterionFact,
    ManualCheckFact,
    NoticeFact,
    ObservationProjector,
    StoreFact,
)
from src.infrastructure.agents.persistence.observation_repo import StoreObservations
from src.infrastructure.agents.persistence.profile_repo import StoreProfiles

_STORE = StoreId("22222222-2222-4222-8222-222222222222")
_OTHER = StoreId("33333333-3333-4333-8333-333333333333")


def _kst(hour: int, minute: int = 0, *, day: int = 26) -> datetime:
    return datetime(2026, 8, day, hour, minute, tzinfo=KST)


def _stores() -> list[StoreFact]:
    return [
        StoreFact(
            store_id=_STORE,
            name="수성점",
            business_types=("cafe",),
            attributes={"영업시간": "09:00–22:00"},
            active=True,
        )
    ]


def _criteria() -> list[CriterionFact]:
    return [
        CriterionFact(
            store_id=_STORE,
            criterion_id="open-checklist",
            title="오픈 점검",
            requirement="오픈 체크리스트 사진은 매일 11:00 까지 제출한다.",
            source_uri="storeos://store/criteria/open-checklist",
            effective_at=_kst(9, day=1),
        )
    ]


def _checks() -> list[ManualCheckFact]:
    return [
        ManualCheckFact(
            store_id=_STORE,
            manual_id="오픈 냉장고 온도",
            received_at=_kst(10, 42),
            status="submitted",
        )
    ]


def _notices() -> list[NoticeFact]:
    return [
        NoticeFact(
            notice_id="grant-2026-08",
            title="소상공인 에너지 바우처",
            summary="신청 마감 8월 31일. 상시 근로자 5인 미만 대상.",
            source_uri="https://www.bizinfo.go.kr/grant-2026-08",
            observed_at=_kst(9),
        )
    ]


def _project(store: InMemoryStore, **overrides: object) -> dict[str, int]:
    facts: dict[str, object] = {
        "stores": _stores(),
        "criteria": _criteria(),
        "manual_checks": _checks(),
        "notices": _notices(),
    }
    facts.update(overrides)
    return ObservationProjector(store).project(**facts)  # type: ignore[arg-type]


def _projected() -> InMemoryStore:
    store = InMemoryStore()
    _project(store)
    return store


def _fetch(store: InMemoryStore, catalog_key: str, store_id: StoreId = _STORE):
    reader = StoreObservations(store=store, store_id=store_id, stale_sources=tuple)
    return reader.fetch(ObservationQuery(store_id=store_id, catalog_key=catalog_key))


# ── 모양마다 하나씩 ─────────────────────────────────────────────────────────


def test_the_agents_profile_reader_finds_the_store() -> None:
    """🔒 프로필이 없으면 `active=False` — **어떤 판정도 적격이 아니게 된다.**

    즉 투영이 없으면 에이전트는 12개 매장 전부가 폐업한 것처럼 행동한다.
    그것이 지금 상태다(`profile_repo.get` 의 마지막 줄).
    """
    profile = StoreProfiles(_projected()).get(_STORE)

    assert profile.active is True
    assert "cafe" in profile.business_types
    assert profile.attributes["영업시간"] == "09:00–22:00"


@pytest.mark.parametrize(
    ("catalog_key", "needle"),
    [
        ("criteria", "11:00"),
        ("owner_operations", "오픈 냉장고 온도"),
        ("external_notice", "에너지 바우처"),
    ],
)
def test_each_catalog_key_stops_being_absent(catalog_key: str, needle: str) -> None:
    """🔒 **에이전트가 실제로 쓰는 조회기로 되읽는다.**

    행 수를 세면 *"행이 생겼다"* 만 증명된다. 조회기의 파서를 통과해야 `absent` 가 아니다 —
    출처 앵커 3종 중 하나만 비어도 `MalformedObservationError` 로 죽는다.
    """
    found = _fetch(_projected(), catalog_key)

    assert found, f"{catalog_key} 가 여전히 비어 있다"
    assert any(needle in piece.quote for piece in found), (
        f"{catalog_key} 문서에 {needle!r} 가 없다 — 투영은 됐는데 내용이 다르다"
    )


def test_every_piece_of_evidence_carries_a_source_and_a_time() -> None:
    """🔒 근거는 **인용 가능해야** 한다.

    출처·앵커가 비면 파서가 죽고, `observed_at` 이 비면 stale 로 취급돼 지시문의
    *"기록에서 인용합니다"* 가 지킬 수 없는 요구가 된다.
    """
    for key in ("criteria", "owner_operations", "external_notice"):
        pieces = _fetch(_projected(), key)
        assert pieces, f"{key}: 검사할 근거가 없다(공허한 통과)"
        for piece in pieces:
            assert piece.source_uri, f"{key}: 출처 없는 근거"
            assert piece.anchor, f"{key}: 앵커 없는 근거"
            assert piece.observed_at is not None, f"{key}: 시각 없는 근거"


def test_the_quote_renders_the_seoul_day_not_the_utc_day() -> None:
    """🔴 UTC 로 렌더하면 KST 00~09 시 제출이 **전날로 보인다**.

    9시간만 틀리고 15시간은 맞으므로 낮에 확인하면 영원히 정상이다
    ([[timezone-boundary-defects]]). 여기서는 경계 **양쪽 1초**를 함께 잰다 —
    한쪽만 재면 "항상 26일" 로 하드코딩해도 통과한다.
    """
    boundary = datetime(2026, 8, 25, 15, 0, 0, tzinfo=UTC)  # == KST 08-26 00:00:00
    just_before = datetime(2026, 8, 25, 14, 59, 59, tzinfo=UTC)  # == KST 08-25 23:59:59

    for moment, expected in ((boundary, "26일"), (just_before, "25일")):
        store = InMemoryStore()
        _project(
            store,
            manual_checks=[
                ManualCheckFact(
                    store_id=_STORE,
                    manual_id="마감 청소",
                    received_at=moment,
                    status="submitted",
                )
            ],
        )
        quote = _fetch(store, "owner_operations")[0].quote
        assert expected in quote, f"{moment.isoformat()} → {quote!r} 에 {expected} 가 없다"


# ── 격리 ────────────────────────────────────────────────────────────────────


def test_another_stores_facts_do_not_leak() -> None:
    """🔒 매장 격리는 namespace 가 만든다(테넌트 격리는 RLS 가 한다 — `store_seam`).

    ⚠️ 이 단언이 없으면 12개 매장 시연에서 **한 매장의 미제출이 전 매장 알림**이 된다.
    """
    leaked = _fetch(_projected(), "owner_operations", _OTHER)

    assert leaked == [], f"다른 매장에서 {len(leaked)}건이 보인다"


def test_shared_notices_are_visible_from_any_store() -> None:
    """⚠️ 공고는 **매장 무관 공용**이다(`_namespace_for` → `("shared",)`).

    격리 단언을 여기까지 확대하면 옳은 설계를 결함으로 세게 된다.
    """
    assert _fetch(_projected(), "external_notice", _OTHER), "공용 공고가 다른 매장에서 안 보인다"


# ── 멱등 · 삭제 ─────────────────────────────────────────────────────────────


def test_projecting_twice_does_not_double_the_facts() -> None:
    """🥇 **두 번째 실행이 진짜 첫 실행이다** ([[ambient-state-makes-local-green-lie]]).

    시드는 여러 번 돌아간다. 키에 난수나 시각을 섞으면 같은 사실이 실행마다 쌓이고,
    에이전트는 *"같은 점검이 세 번 제출됐다"* 로 읽는다.
    """
    store = InMemoryStore()
    first = _project(store)
    second = _project(store)

    assert first == second, f"투영 결과가 실행마다 다르다: {first} → {second}"
    for key in ("criteria", "owner_operations", "external_notice"):
        pieces = _fetch(store, key)
        assert len(pieces) == 1, f"{key} 가 {len(pieces)}건으로 늘었다"


def test_removing_a_fact_from_the_product_removes_it_from_the_store() -> None:
    """🔒 **폐기된 기준으로 판정하지 않는다.**

    사실 하나에 문서 하나를 만들면 제품에서 지운 것이 스토어에 남는다. 구획마다 문서
    하나를 통째로 덮어써야 삭제가 따라온다 — 그것을 여기서 고정한다.
    """
    store = InMemoryStore()
    _project(store)
    assert _fetch(store, "criteria"), "전제가 성립하지 않는다(처음부터 비어 있었다)"

    _project(store, criteria=[])

    assert _fetch(store, "criteria") == [], "제품에서 지운 기준이 스토어에 남아 있다"


def test_an_empty_projection_reports_zero_instead_of_succeeding_quietly() -> None:
    """🔒 빈 투영은 조용히 성공하지 않는다 — **0 을 보고한다.**

    호출자(시드)가 그 숫자를 찍으므로, 아무것도 안 실린 것을 눈으로 본다.
    """
    summary = ObservationProjector(InMemoryStore()).project(
        stores=[], criteria=[], manual_checks=[], notices=[]
    )

    assert summary == {"profile": 0, "criteria": 0, "operations": 0, "notices": 0}


def test_the_summary_counts_facts_not_documents() -> None:
    """⚠️ 문서를 세면 항상 4 가 나온다 — 시드 출력이 아무 말도 안 하게 된다."""
    store = InMemoryStore()
    summary = _project(
        store,
        manual_checks=[
            ManualCheckFact(
                store_id=_STORE, manual_id=f"점검 {i}", received_at=_kst(9 + i), status="submitted"
            )
            for i in range(3)
        ],
    )

    assert summary["operations"] == 3, f"3건을 넣었는데 {summary['operations']} 로 셌다"
    assert summary["profile"] == 1


def test_facts_for_an_unknown_store_are_rejected_not_dropped() -> None:
    """🔒 조용히 버리면 그 매장의 점검이 통째로 사라진다.

    증상은 *"에이전트가 그 매장에 대해 아무 말도 안 한다"* 하나뿐이고, 그것은
    **정상 동작과 구별되지 않는다**(기준 미달이 없으면 원래 조용하다).
    """
    with pytest.raises(ValueError, match="stores"):
        _project(
            InMemoryStore(),
            manual_checks=[
                ManualCheckFact(
                    store_id=_OTHER, manual_id="마감 청소", received_at=_kst(21), status="submitted"
                )
            ],
        )


def test_two_stores_projected_together_do_not_see_each_others_records() -> None:
    """🔴 **뮤테이션이 찾아낸 공백이다** (2026-08-26).

    위 `test_another_stores_facts_do_not_leak` 는 사실이 **하나도 없는** 매장을 조회한다.
    그래서 매장별 필터(`if c.store_id == store.store_id`)를 `if True` 로 죽여도 통과했다 —
    픽스처에 매장이 하나뿐이라 필터가 있으나 없으나 결과가 같았기 때문이다.

    ⚠️ 시연은 매장이 **12개**다. 필터가 죽으면 한 매장의 점검이 전 매장에 복제되고,
    에이전트는 모든 매장이 모든 점검을 제출했다고 읽는다 — 위반이 통째로 사라진다.
    """
    second = StoreFact(store_id=_OTHER, name="해운대점", business_types=("cafe",))
    store = InMemoryStore()

    _project(
        store,
        stores=[*_stores(), second],
        criteria=[
            *_criteria(),
            CriterionFact(
                store_id=_OTHER,
                criterion_id="close-checklist",
                title="마감 점검",
                requirement="마감 체크리스트 사진은 매일 23:00 까지 제출한다.",
                source_uri="storeos://store/criteria/close-checklist",
                effective_at=_kst(9, day=1),
            ),
        ],
        manual_checks=[
            *_checks(),
            ManualCheckFact(store_id=_OTHER, manual_id="마감 청소", received_at=_kst(22)),
        ],
    )

    for target, mine, theirs in (
        (_STORE, "오픈 냉장고 온도", "마감 청소"),
        (_OTHER, "마감 청소", "오픈 냉장고 온도"),
    ):
        quotes = " ".join(p.quote for p in _fetch(store, "owner_operations", target))
        assert mine in quotes, f"{target.value}: 자기 점검 {mine!r} 이 없다"
        assert theirs not in quotes, f"{target.value}: 남의 점검 {theirs!r} 이 보인다"

    for target, mine, theirs in ((_STORE, "11:00", "23:00"), (_OTHER, "23:00", "11:00")):
        quotes = " ".join(p.quote for p in _fetch(store, "criteria", target))
        assert mine in quotes, f"{target.value}: 자기 기준 {mine!r} 이 없다"
        assert theirs not in quotes, f"{target.value}: 남의 기준 {theirs!r} 이 보인다"
