"""PLAN_61 Phase 6.1 — 업종 기본값 카탈로그.

🔴 **이 Phase 가 Q4 를 실현한다.** 소규모 자영업에는 명문 매뉴얼도 임계값도 없다.
그래서 기준을 입력이 아니라 **산출물**로 놓고, 첫날은 업종 기본값으로 시작한다.

## 🔒 기본값은 **아무것도 못 막는다**

업종 기본값의 근거는 `DEFAULT`(M1)다 — *"우리가 깔았지 사람이 고른 것이 아니다."*
Phase 2 가 만든 규칙대로 M2 미만의 `BLOCK` 은 `WARN` 으로 강등된다. 그래서 카탈로그에
`severity_on_miss='critical'` 인 항목을 넣어도 **사람이 확인하기 전에는 경고까지**다.
그것이 Q5(*"차단은 M2 부터"*)이고, 아래 마지막 단언이 그것을 고정한다.

## ⚠️ *"지원 업종"* 의 정의가 레포에 없다 (실측 2026-08-31)

`biz_type` 은 DB 에서 제약 없는 `text` 이고(`0001_init.sql:18`), 지원 업종을 열거하는
곳이 없다. 그래서 *"지원 업종마다 기준이 있다"* 를 그대로 쓰면 **카탈로그가 스스로를
정의하는 순환**이 된다 — 무엇을 넣든 통과한다.

🥇 그래서 두 갈래로 적는다:
  · 카탈로그가 **비어 있지 않다** + 있는 것은 **완전하다** (구조)
  · **파일럿 업종은 반드시 덮는다** (실물) — 출시 대상이 거기다(`PLAN_25` W8 청춘로 커피)

⚠️ 업종 어휘 자체는 이 계획의 것이 아니다. 넓히는 것은 그 어휘가 생긴 뒤다.

## ⚠️ 값(몇 ℃)은 여기서 정하지 않는다 — `§3.2 D-3`

카탈로그가 나르는 것은 **점검 항목**(문장·역할·증빙 종류)이고, 임계 수치는 `OBSERVED`
근거의 `observed_lo/hi` 다. 위생·안전 수치는 근거가 필요하므로 비운 채 시작한다.
"""

from __future__ import annotations

from typing import Any

# 🔴 **계획서의 배치와 다르다 — 그리고 계획서 쪽이 틀렸다.**
#    계획서 6.8 은 `src/domain/services/industry_defaults.py` 를 적었지만, 그러면 도메인이
#    `src/infrastructure/data/` 를 읽는다. 종속규칙은 안쪽으로만 흐른다(`HARNESS_PROTOCOL §4`).
#    ⚠️ AST 가드는 `json`·`pathlib` 이 stdlib 이라 **이것을 못 잡는다** — 규칙을 어기고도
#       초록일 수 있었다. 그래서 배치를 셋으로 갈랐다:
#         값객체  src/domain/value_objects/industry_default.py
#         포트    src/domain/interfaces/ports/work_plan.py  (IndustryDefaultsPort)
#         어댑터  src/infrastructure/catalog/industry_defaults.py
#: 🔴 출시 대상. 이것이 비면 "첫날 M1" 이 성립하는 매장이 하나도 없다.
_PILOT_INDUSTRY = "cafe"

# 🔒 DB 가 실제로 받는 값들(`0062` 의 CHECK). 카탈로그가 이걸 벗어나면 **첫 사용에서**
#    거부되고, 그 증상은 카탈로그가 아니라 선언 생성 실패로 보인다.
_SEVERITIES = {"info", "warning", "critical"}
_EVIDENCE_KINDS = {"check", "photo", "text", "acknowledgment"}
_PRIVACY_CLASSES = {"public", "internal", "personal", "restricted"}


def _catalog() -> Any:
    from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults

    return JsonIndustryDefaults()


def _industries() -> list[str]:
    return sorted(_catalog().supported_industries())


def _items(industry: str) -> list[Any]:
    return list(_catalog().load(industry))


def test_the_catalog_is_not_empty() -> None:
    """🔴 비면 모든 신규 매장이 M0 로 시작한다 — 제품이 첫날 말을 못 한다."""
    assert _industries(), "업종 기본값이 하나도 없다"


def test_the_pilot_industry_is_covered() -> None:
    """🥇 위 단언만으로는 **아무 업종 하나**로도 통과한다 — 실제 출시 대상을 못 박는다."""
    assert _PILOT_INDUSTRY in _industries()


def test_each_industry_has_at_least_one_item() -> None:
    for industry in _industries():
        assert _items(industry), f"{industry} 에 항목이 없다"


def test_every_default_names_its_source() -> None:
    """🔒 `DEFAULT` 근거는 출처가 있어야 한다 — 어디서 왔는지 모르는 기준은 철회도 못 한다."""
    for industry in _industries():
        for item in _items(industry):
            assert item.default_source == f"industry:{industry}", item


def test_every_item_is_admissible_by_the_real_schema() -> None:
    """🔴 카탈로그가 DB CHECK 를 벗어나면 **첫 사용에서** 죽는다.

    그리고 그 증상은 *"카탈로그가 틀렸다"* 가 아니라 *"선언을 못 만든다"* 로 나온다 —
    원인과 안 닮는다. 스키마를 여기서 미리 대조한다.
    """
    for industry in _industries():
        for item in _items(industry):
            assert item.item_id.strip() and len(item.item_id) <= 100, item
            assert item.label.strip() and len(item.label) <= 300, item
            assert item.required_role.strip() and len(item.required_role) <= 100, item
            assert -1440 <= item.due_offset_minutes <= 1440, item
            assert item.severity_on_miss in _SEVERITIES, item
            assert 1 <= len(item.allowed_evidence_kinds) <= 4, item
            assert set(item.allowed_evidence_kinds) <= _EVIDENCE_KINDS, item
            assert 0 <= item.minimum_evidence_count <= 20, item
            assert item.privacy_class in _PRIVACY_CLASSES, item


def test_item_ids_are_unique_within_an_industry() -> None:
    """🔒 `item_id` 는 PK 의 일부다 — 겹치면 뒤엣것이 앞엣것을 조용히 덮는다."""
    for industry in _industries():
        ids = [item.item_id for item in _items(industry)]
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)


def test_the_catalog_is_data_not_code() -> None:
    """🔒 카탈로그가 파이썬 리터럴이면 업종을 늘릴 때마다 **코드를 고친다.**

    도메인 지식이 코드에 박히면 그것을 바꾸는 사람이 개발자뿐이 된다.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    data_dir = root / "src/infrastructure/data/industry_defaults"

    assert data_dir.is_dir(), f"{data_dir} 가 없다 — 카탈로그가 코드에 박혀 있다"
    assert sorted(p.stem for p in data_dir.glob("*.json")) == _industries()


def test_a_default_can_never_block() -> None:
    """🔴 **이것이 Q5 다.** 우리가 깐 기준으로 남의 영업을 막지 않는다.

    `severity_on_miss='critical'` 인 항목이 카탈로그에 있어도, 그 근거가 `DEFAULT`(M1)인
    한 차단은 성립하지 않는다 — 사람이 한 번 확인(M2)해야 열린다.
    """
    from src.domain.entities.grounding import Grounding, GroundingKind

    for industry in _industries():
        for item in _items(industry):
            grounding = Grounding(kind=GroundingKind.DEFAULT, default_source=item.default_source)
            assert not grounding.maturity.can_block(), item


def test_the_default_is_a_frozen_value_object() -> None:
    """🔒 카탈로그를 읽은 쪽이 그것을 고치면 다음 읽는 쪽이 다른 것을 본다."""
    import dataclasses

    from src.domain.value_objects.industry_default import IndustryDefault as default_cls

    assert dataclasses.is_dataclass(default_cls)
    assert default_cls.__dataclass_params__.frozen
