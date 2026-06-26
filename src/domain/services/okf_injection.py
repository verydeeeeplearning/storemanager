"""OKF 검색결과 injection 방어 — 검색측 경로 (A10 · SPEC §4 · §5.1).

인입측(D10: 추출 LLM 격리·agent_generated 비승급)에 더해, **검색 결과가 에이전트에 주입되기 전**
각 concept의 injection_policy로 차단/격리한다(2경로 방어). `prompt_injection_decision`(룰엔진)이
quarantine·block을 'block'으로 판정 → 해당 결과는 에이전트 컨텍스트에서 제외(별도 추적). 순수 도메인:
프롬프트가 아니라 코드가 강제한다(SPEC §5.1). 검색 use case/retrieval 경로에서 호출한다.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.domain.interfaces.ports import OKFSearchResult
from src.domain.services.release_gates import prompt_injection_decision


def partition_by_injection_policy(
    results: Sequence[OKFSearchResult],
) -> tuple[list[OKFSearchResult], list[OKFSearchResult]]:
    """검색결과를 (안전=에이전트 주입 허용, 차단=격리)로 분리. injection_policy 룰 강제."""
    safe: list[OKFSearchResult] = []
    blocked: list[OKFSearchResult] = []
    for result in results:
        route = prompt_injection_decision({"injection_policy": result.injection_policy})
        (safe if route == "allow" else blocked).append(result)
    return safe, blocked


def safe_for_agent(results: Sequence[OKFSearchResult]) -> list[OKFSearchResult]:
    """에이전트 컨텍스트에 넣어도 되는 결과만(차단 제외). retrieval 경로 편의 함수."""
    return partition_by_injection_policy(results)[0]
