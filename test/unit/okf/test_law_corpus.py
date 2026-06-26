"""법령 코퍼스 manifest 단위 (PLAN_32B US-001 · D-B1).

Tier 1·2·2.5·4 법령 존재·개인정보보호법 포함·중복 없음을 고정.
"""

from __future__ import annotations

from src.infrastructure.okf.law_corpus import LAW_CORPUS, laws_for_tiers


def test_tier1_core_labor_laws_present():
    names = {law.name for law in laws_for_tiers("1")}
    assert "근로기준법" in names
    assert "최저임금법" in names
    assert {"국민연금법", "국민건강보험법", "고용보험법", "산업재해보상보험법"} <= names  # 4대보험
    assert "근로자퇴직급여 보장법" in names


def test_tier2_and_25_present():
    t2 = {law.name for law in laws_for_tiers("2")}
    assert {"식품위생법", "상가건물 임대차보호법", "산업안전보건법"} <= t2
    t25 = {law.name for law in laws_for_tiers("2.5")}
    assert "개인정보 보호법" in t25  # D-B1 사용자 결정


def test_tier4_tax_laws_present():
    t4 = {law.name for law in laws_for_tiers("4")}
    assert {"부가가치세법", "소득세법"} <= t4


def test_no_duplicate_names():
    names = [law.name for law in LAW_CORPUS]
    assert len(names) == len(set(names))


def test_laws_for_tiers_filters():
    assert all(law.tier == "1" for law in laws_for_tiers("1"))
    assert laws_for_tiers("999") == ()
