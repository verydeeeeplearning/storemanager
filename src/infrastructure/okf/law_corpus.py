"""법령 코퍼스 manifest — OKF 공식 문서 목록 (PLAN_32B §2 · 사용자 결정 D-B1).

기능 전체를 역산해 정한 Tier별 공식 법령 목록(법령=근거, §10.3). 법령명은 법제처 lawSearch.do
query로 쓰인다. 별표/요율표는 별도 vision 경로(PLAN_32A), 요율 자체는 RULE-DATA(코드)다.
도메인 의존 0(순수 데이터). MON-01(세무, Tier4)은 코퍼스만 선적재하고 노출은 Phase 2.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CorpusLaw:
    """코퍼스 법령 1건 — 법령명(법제처 검색어) + Tier."""

    name: str
    tier: str


# Tier 1 — Phase 1 활성 capability(PEO-01/02·LAB-01) 직접 근거.
# Tier 2 — 업종(외식/카페 파일럿) 횡단. Tier 2.5 — 데이터 처리 근거. Tier 4 — 세무(P2 노출).
LAW_CORPUS: tuple[CorpusLaw, ...] = (
    CorpusLaw("근로기준법", "1"),
    CorpusLaw("최저임금법", "1"),
    CorpusLaw("국민연금법", "1"),
    CorpusLaw("국민건강보험법", "1"),
    CorpusLaw("고용보험법", "1"),
    CorpusLaw("산업재해보상보험법", "1"),
    CorpusLaw("근로자퇴직급여 보장법", "1"),
    CorpusLaw("기간제 및 단시간근로자 보호 등에 관한 법률", "1"),
    CorpusLaw("식품위생법", "2"),
    CorpusLaw("상가건물 임대차보호법", "2"),
    CorpusLaw("산업안전보건법", "2"),
    CorpusLaw("개인정보 보호법", "2.5"),
    CorpusLaw("부가가치세법", "4"),
    CorpusLaw("소득세법", "4"),
)


def laws_for_tiers(*tiers: str) -> tuple[CorpusLaw, ...]:
    """지정 Tier의 법령만 반환(예: laws_for_tiers('1') = Phase 1 핵심 노무 법령)."""
    wanted = set(tiers)
    return tuple(law for law in LAW_CORPUS if law.tier in wanted)
