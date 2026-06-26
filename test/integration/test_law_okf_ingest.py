"""법령 concept → 실 kp-db OKF 적재·검색 (PLAN_32B US-002).

law_text_to_concept로 만든 조문 concept를 AgeOKFAdapter(law_common workspace)에 전역 적재하고,
테넌트가 전역 법령을 검색·회수함을 검증한다. 재적재 멱등(중복 0). kp-db 미가용 시 skip.
"""

import pytest
from src.domain.value_objects.driver_data import LawText
from src.infrastructure.okf.law_concept import law_text_to_concept

from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration

_TENANT = "11111111-1111-1111-1111-111111111111"
_URL = "https://www.law.go.kr/DRF/lawService.do?...ID=001766"


def _lt(no: str, title: str, body: str) -> LawText:
    return LawText(law_id="001766", article_no=no, title=title, body=body, source_url=_URL)


def test_law_concepts_searchable_globally(kp_okf_adapter):
    glob = FakeTenantScope("")  # 전역 적재
    articles = [
        _lt("50", "근로시간", "1주간의 근로시간은 휴게시간을 제외하고 40시간을 초과할 수 없다"),
        _lt("54", "휴게", "사용자는 근로시간이 4시간인 경우 30분의 휴게를 주어야 한다"),
    ]
    for a in articles:
        kp_okf_adapter.upsert(
            law_text_to_concept(a, law_name="근로기준법"), glob, workspace="law_common"
        )

    hits = kp_okf_adapter.search(
        "근로시간", None, None, FakeTenantScope(_TENANT), workspace="law_common"
    )
    law = next(h for h in hits if "제50조" in h.title)  # 테넌트가 전역 법령 회수
    assert law.source_type == "law_ref"
    assert law.scope == "global" and law.tenant_id is None
    assert law.trust_level == "official"


def test_law_ingest_idempotent(kp_okf_adapter):
    glob = FakeTenantScope("")
    article = _lt("50", "근로시간", "본문")
    for _ in range(2):  # 동일 조문 재적재
        kp_okf_adapter.upsert(
            law_text_to_concept(article, law_name="근로기준법"), glob, workspace="law_common"
        )

    hits = kp_okf_adapter.search("근로", None, None, FakeTenantScope(""), workspace="law_common")
    assert [h.concept_id for h in hits].count("law:001766:50") == 1  # 중복 vertex 0


def test_law_workspace_isolation(kp_okf_adapter):
    """law_common에 적재한 법령은 다른 workspace 검색에 누출되지 않는다."""
    glob = FakeTenantScope("")
    kp_okf_adapter.upsert(
        law_text_to_concept(_lt("1", "목적", "본문"), law_name="근로기준법"),
        glob,
        workspace="law_common",
    )
    assert (
        kp_okf_adapter.search("목적", None, None, FakeTenantScope(_TENANT), workspace="other") == []
    )
