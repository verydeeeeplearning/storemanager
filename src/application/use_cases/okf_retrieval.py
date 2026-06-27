"""OKF 지식 검색 use case — 검색측 injection 게이트 적용 (PLAN_38 9B sec-okf-corpus).

OKFPort.search 결과를 에이전트 컨텍스트에 넣기 전 도메인 게이트(partition_by_injection_policy)로
거른다 — allow/sanitize만 반환하고 quarantine/block 정책 concept은 제외(blocked_count로 관측).
Clean Arch: application은 ports + 도메인 서비스에만 의존(infrastructure 직접 import 금지).

⚠️ 단일 경로 규약(architect 9B Finding 4): **에이전트 컨텍스트로 가는 모든 OKF 검색은 이 use
case를 경유**한다 — capability 노드는 adapter.search/view/related를 직접 호출하지 않는다(어댑터의
view/related는 injection 게이트가 없는 저수준 조회라 quarantine/block concept을 그대로 반환한다).
related 등 그래프 traversal 결과를 에이전트에 주입하려면 호출자가 `safe_for_agent`로 걸러야 한다.
upsert 기본 injection_policy=quarantine(fail-closed)이라 미지정 concept은 자동 제외된다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports import OKFPort, OKFSearchResult, TenantScope
from src.domain.services.okf_injection import partition_by_injection_policy


@dataclass(frozen=True)
class RetrievalResult:
    """검색 use case 산출 — 에이전트 안전 결과 + 차단 수(관측)."""

    results: list[OKFSearchResult]
    blocked_count: int


@dataclass(frozen=True)
class RetrieveKnowledgeUseCase:
    """OKFPort 검색 + injection 게이트 — allow/sanitize만 반환, quarantine/block 제외."""

    okf: OKFPort

    def retrieve(
        self,
        query: str,
        scope: TenantScope,
        *,
        type: str | None = None,
        tags: list[str] | None = None,
    ) -> RetrievalResult:
        raw = self.okf.search(query, type, tags, scope)
        safe, blocked = partition_by_injection_policy(raw)
        return RetrievalResult(results=safe, blocked_count=len(blocked))
