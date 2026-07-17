"""OKF 검색측 injection 방어 (A10 · SPEC §5.1).

검색결과가 에이전트에 주입되기 전 injection_policy로 quarantine/block을 격리함을 코드로 고정.
프롬프트가 아니라 룰엔진이 강제한다.
"""

import pytest
from src.domain.interfaces.ports import OKFSearchResult
from src.domain.services.okf_injection import (
    partition_by_injection_policy,
    safe_for_agent,
)

pytestmark = [pytest.mark.security]


def _r(cid: str, policy: str) -> OKFSearchResult:
    return OKFSearchResult(
        concept_id=cid,
        tenant_id=None,
        scope="global",
        title=cid,
        snippet="",
        citation_ref=cid,
        source_url=None,
        source_type="law_ref",
        trust_level="official",
        review_status="approved",
        sensitivity="public",
        injection_policy=policy,  # type: ignore[arg-type]
        ttl_days=None,
        stale=False,
        score=1.0,
    )


def test_quarantine_and_block_excluded_from_agent():
    results = [_r("a", "allow"), _r("b", "sanitize"), _r("c", "quarantine"), _r("d", "block")]
    safe, blocked = partition_by_injection_policy(results)
    assert [r.concept_id for r in safe] == ["a", "b"]  # allow/sanitize 통과
    assert [r.concept_id for r in blocked] == ["c", "d"]  # quarantine/block 차단


def test_safe_for_agent_drops_blocked():
    assert [r.concept_id for r in safe_for_agent([_r("ok", "allow"), _r("bad", "block")])] == ["ok"]


def test_empty_is_safe():
    assert partition_by_injection_policy([]) == ([], [])
