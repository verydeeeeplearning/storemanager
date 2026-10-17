"""카탈로그 어댑터의 **거부와 관용**이 각각 옳은 자리에 있는가 (PLAN_61 Phase 6.8).

🔴 이 어댑터는 한쪽으로는 **관대**하고 한쪽으로는 **엄격**해야 한다. 방향이 바뀌면 둘 다
조용히 틀린다:

  · 모르는 업종  → **빈 튜플**. 기준이 0인 것이 이 제품의 정상 상태(M0)이므로, 여기서
    예외를 던지면 아직 카탈로그가 없는 업종의 매장 등록이 통째로 fail-closed 된다.
  · 망가진 파일  → **예외**. 조용히 건너뛰면 그 업종은 *"기본값이 없는 업종"* 처럼 보이고,
    화면은 정상 저하를 그린다([[graceful-degradation-hides-a-500]]).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from src.domain.value_objects.industry_default import IndustryDefault
from src.infrastructure.catalog.industry_defaults import (
    JsonIndustryDefaults,
    _alias_index,
    _catalog,
    _options,
)


@pytest.fixture(autouse=True)
def _fresh_cache() -> Any:
    """🔒 `lru_cache` 가 테스트 사이에 새면 뒤 테스트가 앞 테스트의 디스크를 본다.

    ⚠️ **캐시가 둘이다.** 별칭 색인을 빠뜨리면 `_DATA_DIR` 을 갈아끼운 테스트가 **앞
    테스트의 별칭**으로 조회한다 — 그 오염은 실행 순서에 따라만 보여 플레이크가 된다.
    """
    for cache in (_catalog, _alias_index, _options):
        cache.cache_clear()
    yield
    for cache in (_catalog, _alias_index, _options):
        cache.cache_clear()


def test_an_unknown_industry_is_empty_not_an_error() -> None:
    """🔴 예외를 던지면 카탈로그 없는 업종의 **등록 자체가 막힌다.**"""
    assert JsonIndustryDefaults().load("점집") == ()


def test_the_pilot_industry_loads_both_cycles() -> None:
    """🥇 **양성 대조.** 없으면 위 단언이 *"어댑터가 아무것도 못 읽는다"* 로도 통과한다."""
    items = JsonIndustryDefaults().load("cafe")

    assert items
    assert {item.operation_kind for item in items} == {"open", "close"}
    assert all(isinstance(item, IndustryDefault) for item in items)


def test_a_filename_that_disagrees_with_its_contents_is_refused(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """🔒 파일명과 `industry` 가 다르면 **둘 중 무엇이 진짜인지 아무도 모른다.**

    한쪽을 조용히 고르면 `default_source` 가 파일명과 어긋나고, 그러면 근거를 되짚어
    철회할 수 없다.
    """
    (tmp_path / "cafe.json").write_text(
        json.dumps({"industry": "bakery", "plans": []}), encoding="utf-8"
    )
    monkeypatch.setattr("src.infrastructure.catalog.industry_defaults._DATA_DIR", tmp_path)

    with pytest.raises(ValueError, match="파일명과 industry"):
        JsonIndustryDefaults().supported_industries()


def test_an_item_outside_the_schema_is_refused_at_load(tmp_path: Path, monkeypatch: Any) -> None:
    """🔴 DB CHECK 를 벗어난 값은 **읽는 순간** 죽어야 한다.

    통과시키면 첫 선언 생성에서 `CheckViolation` 이 나고, 그 증상은 카탈로그가 아니라
    *"선언을 못 만든다"* 로 보인다 — 원인과 안 닮는다.
    """
    (tmp_path / "cafe.json").write_text(
        json.dumps(
            {
                "industry": "cafe",
                "plans": [
                    {
                        "operation_kind": "close",
                        "items": [
                            {
                                "item_id": "x",
                                "label": "y",
                                "required_role": "staff",
                                "due_offset_minutes": 0,
                                "severity_on_miss": "catastrophic",  # ← 없는 값
                                "allowed_evidence_kinds": ["check"],
                                "minimum_evidence_count": 1,
                                "privacy_class": "internal",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("src.infrastructure.catalog.industry_defaults._DATA_DIR", tmp_path)

    from src.domain.errors import InvalidValue

    with pytest.raises(InvalidValue, match="심각도"):
        JsonIndustryDefaults().load("cafe")


def test_the_catalog_is_read_once(tmp_path: Path, monkeypatch: Any) -> None:
    """🥇 배포 시점에 고정된 파일을 매 판정마다 다시 읽지 않는다."""
    (tmp_path / "cafe.json").write_text(
        json.dumps({"industry": "cafe", "plans": []}), encoding="utf-8"
    )
    monkeypatch.setattr("src.infrastructure.catalog.industry_defaults._DATA_DIR", tmp_path)

    adapter = JsonIndustryDefaults()
    adapter.supported_industries()
    (tmp_path / "cafe.json").unlink()  # 디스크에서 지워도

    assert adapter.supported_industries() == ("cafe",)  # 캐시가 답한다


def test_the_adapter_satisfies_the_port() -> None:
    """🔒 포트를 만족하지 않으면 조립에서만 죽는다 — 여기서 먼저 잡는다."""
    from src.domain.interfaces.ports import IndustryDefaultsPort

    assert isinstance(JsonIndustryDefaults(), IndustryDefaultsPort)


def test_the_value_the_product_actually_stores_resolves(monkeypatch: Any) -> None:
    """🔴 **제품이 쓰는 값과 카탈로그 이름이 다르다.**

    `stores.biz_type` 에 실제로 들어가는 값은 한글(`'카페'` — 시연 시드 실측)이고 파일명은
    `cafe.json` 이다. 이어 주지 않으면 부트스트랩이 조용히 아무것도 안 심는다.
    """
    adapter = JsonIndustryDefaults()

    assert adapter.load("카페"), "제품이 저장하는 값으로 기본값을 못 찾는다"
    assert adapter.load("  Cafe  ") == adapter.load("cafe"), "공백·대소문자가 조회를 가른다"
    assert adapter.load("점집") == ()


def test_two_industries_cannot_claim_the_same_alias(tmp_path: Path, monkeypatch: Any) -> None:
    """🔴 겹치면 **어느 쪽이 이기는지 아무도 모른다** — 조용히 한쪽을 고르지 않는다."""
    for name in ("cafe", "bakery"):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"industry": name, "aliases": ["카페"], "plans": []}), encoding="utf-8"
        )
    monkeypatch.setattr("src.infrastructure.catalog.industry_defaults._DATA_DIR", tmp_path)

    with pytest.raises(ValueError, match="별칭이 겹친다"):
        JsonIndustryDefaults().load("카페")


def test_supported_industries_lists_canonical_names_only() -> None:
    """🔒 별칭은 **조회용**이지 이름이 아니다. 목록에 새면 화면이 같은 업종을 넷으로 센다."""
    assert JsonIndustryDefaults().supported_industries() == ("cafe",)


# ── P71-F052 — 등록 화면이 고를 수 있는 업종 어휘 ───────────────────────────


def test_the_registration_options_come_from_the_catalog_not_from_the_screen() -> None:
    """🔒 화면이 업종 목록을 따로 들고 있으면 카탈로그에 업종이 늘어도 화면은 모른다.

    값은 카탈로그의 정본 이름(`cafe`)이고, 라벨은 데이터 파일이 소유한 한국어 이름이다.
    """
    options = JsonIndustryDefaults().options()

    assert [(option.value, option.label) for option in options] == [("cafe", "카페")]


def test_every_option_value_resolves_back_to_its_own_standards() -> None:
    """🥇 화면이 보내는 값으로 기본 구성을 다시 찾을 수 있어야 한다.

    선택지로는 보이는데 고르면 `load()` 가 빈 튜플을 주는 값이 있으면, 점주는 업종을
    골랐는데도 기준이 비는 화면을 보게 된다.
    """
    catalog = JsonIndustryDefaults()

    for option in catalog.options():
        assert catalog.load(option.value), f"{option.value} 를 골라도 기본 구성이 비어 있다"
