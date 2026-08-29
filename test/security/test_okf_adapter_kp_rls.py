"""sec-okf-rls 어댑터 경로 — AgeOKFAdapter를 prod 리더(kp_app)로 구동해 격리 증명 (9B). KP skip.

architect 9B Finding 2: 기존 OKF 어댑터 테스트는 superuser(kp, RLS 우회)로만 돌아 prod 리더(kp_app)
경로의 정점 격리가 미검증이었다. 여기서 reader=kp_app·writer=superuser로 어댑터를 조립해 search/
view/related가 kp_app에서도 cross-tenant=0임을 단언한다(임베딩 RLS layer-1 + Cypher WHERE layer-2).
kp_app은 LOAD 불가지만 session_preload_libraries로 age 사전로드 → cypher 실행 가능.
"""

import pytest
from src.infrastructure.okf.age_adapter import _GRAPH, AgeOKFAdapter

from test.fakes import FakeTenantScope

pytestmark = [pytest.mark.security, pytest.mark.integration]

_TA = "11111111-1111-1111-1111-111111111111"
_TB = "22222222-2222-2222-2222-222222222222"


def _emb(text: str) -> list[float]:
    vec = [0.0] * 1536
    for tok in text.split():
        vec[abs(hash(tok)) % 1536] += 1.0
    return vec


def _concept(cid: str, title: str, body: str = "") -> dict:
    return dict(concept_id=cid, title=title, body=body, source_type="manual")


@pytest.fixture
def kp_app_adapter(kp_app_conn_factory, kp_writer_conn_factory):
    adapter = AgeOKFAdapter(
        kp_app_conn_factory, embedder=_emb, writer_conn_factory=kp_writer_conn_factory
    )
    adapter.ensure_schema()
    conn = kp_writer_conn_factory()  # superuser clean (graph + embeddings)
    conn.execute("LOAD 'age'")
    conn.execute("SET search_path = ag_catalog, public")
    conn.execute(f"SELECT * FROM cypher('{_GRAPH}', $$ MATCH (n) DETACH DELETE n $$) AS (v agtype)")
    conn.execute("TRUNCATE okf_embeddings")
    conn.close()
    return adapter


def test_kp_app_search_is_tenant_isolated(kp_app_adapter):
    kp_app_adapter.upsert(_concept("ka1", "환불", "환불 절차"), FakeTenantScope(_TA))
    kp_app_adapter.upsert(_concept("kb1", "환불", "B 환불"), FakeTenantScope(_TB))
    kp_app_adapter.upsert(_concept("kg1", "환불", "전역 환불"), FakeTenantScope(""))
    ids = {h.concept_id for h in kp_app_adapter.search("환불", None, None, FakeTenantScope(_TA))}
    assert "ka1" in ids and "kg1" in ids  # self + global
    assert "kb1" not in ids  # cross-tenant 0 (kp_app reader: 임베딩 RLS + Cypher WHERE)


def test_kp_app_view_is_isolated(kp_app_adapter):
    kp_app_adapter.upsert(_concept("ka2", "x"), FakeTenantScope(_TA))
    kp_app_adapter.upsert(_concept("kb2", "y"), FakeTenantScope(_TB))
    assert kp_app_adapter.view("ka2", FakeTenantScope(_TA)) is not None
    assert kp_app_adapter.view("kb2", FakeTenantScope(_TA)) is None  # 타테넌트 view None


def test_kp_app_related_start_node_isolated(kp_app_adapter):
    # B 그래프: kb_src -RELATES-> kb_dst. A가 B 시작 cid로 related → 시작노드 격리(존재오라클 차단).
    kp_app_adapter.upsert(_concept("kb_src", "s"), FakeTenantScope(_TB))
    kp_app_adapter.upsert(_concept("kb_dst", "d"), FakeTenantScope(_TB))
    kp_app_adapter.relate("kb_src", "kb_dst", FakeTenantScope(_TB))
    # 🔒 양성 대조 — 주인은 **자기 간선을 본다**. 이것이 없으면 `related` 가 언제나 빈
    #    목록인 구현도 아래 격리 단언을 통과하고, 그때 초록은 격리가 아니라 무기능이다.
    assert kp_app_adapter.related("kb_src", FakeTenantScope(_TB)), (
        "B가 자기 간선조차 못 본다 — `related` 가 아무것도 안 돌려주면 아래 격리 검사는 공허하다"
    )
    # A가 B의 시작 cid로 related → 빈 결과(시작노드 격리).
    assert kp_app_adapter.related("kb_src", FakeTenantScope(_TA)) == []
