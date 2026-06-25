"""AgeOKFAdapter — AGE(graph)+pgvector(embedding) 실어댑터 (PLAN_32 · TRAJECTORY C).

실 kp-db로 hybrid 검색·view·propose staging·테넌트/workspace 격리를 검증한다. kp-db 미가용 시 skip.
"""

import pytest

from test.fakes import FakeTenantScope

pytestmark = pytest.mark.integration

_A = "11111111-1111-1111-1111-111111111111"
_B = "22222222-2222-2222-2222-222222222222"


def _concept(cid: str, title: str, body: str = "", **kw) -> dict:
    base = dict(concept_id=cid, title=title, body=body, source_type="manual")
    base.update(kw)
    return base


def test_hybrid_search_is_tenant_scoped(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    scope_b = FakeTenantScope(_B)
    kp_okf_adapter.upsert(_concept("a1", "환불 규정", "환불 절차 안내"), scope_a)
    kp_okf_adapter.upsert(_concept("a2", "주차 안내", "주차장 위치"), scope_a)
    kp_okf_adapter.upsert(_concept("b1", "환불 정책", "B 매장 환불"), scope_b)

    hits = kp_okf_adapter.search("환불", None, None, scope_a)
    ids = [r.concept_id for r in hits]
    assert "a1" in ids  # 임베딩 유사(공유 토큰 '환불')
    assert "b1" not in ids  # cross-tenant 누출 0
    # '환불' 질의는 '주차'보다 a1을 위로 랭크.
    assert hits[0].concept_id == "a1"
    assert hits[0].tenant_id == _A and hits[0].scope == "tenant"


def test_global_concept_readable_by_tenant(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    glob = FakeTenantScope("")  # tenant='' = 전역
    kp_okf_adapter.upsert(_concept("law1", "식품위생법", "위생 기준", source_type="law_ref"), glob)
    hits = kp_okf_adapter.search("위생", None, None, scope_a)
    ids = {r.concept_id for r in hits}
    assert "law1" in ids  # 전역은 테넌트가 read 가능
    law = next(r for r in hits if r.concept_id == "law1")
    assert law.scope == "global" and law.tenant_id is None


def test_type_filter(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("m1", "환불 매뉴얼", source_type="manual"), scope_a)
    kp_okf_adapter.upsert(_concept("n1", "환불 메모", source_type="user_note"), scope_a)

    notes = kp_okf_adapter.search("환불", "user_note", None, scope_a)
    assert {r.concept_id for r in notes} == {"n1"}  # type 필터


def test_view_is_tenant_isolated(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    scope_b = FakeTenantScope(_B)
    kp_okf_adapter.upsert(_concept("a1", "환불 규정"), scope_a)

    assert kp_okf_adapter.view("a1", scope_a) is not None
    assert kp_okf_adapter.view("a1", scope_b) is None  # 타 테넌트는 조회 불가


def test_workspace_isolation(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("w1", "환불 규정"), scope_a, workspace="ws-1")

    assert {
        r.concept_id for r in kp_okf_adapter.search("환불", None, None, scope_a, workspace="ws-1")
    } == {"w1"}
    assert kp_okf_adapter.search("환불", None, None, scope_a, workspace="ws-2") == []


def test_upsert_is_idempotent(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("a1", "환불 규정"), scope_a)
    kp_okf_adapter.upsert(_concept("a1", "환불 규정 v2"), scope_a)  # 동일 cid 재upsert

    hits = kp_okf_adapter.search("환불", None, None, scope_a)
    assert [r.concept_id for r in hits].count("a1") == 1  # 중복 vertex 0
    assert kp_okf_adapter.view("a1", scope_a)["title"] == "환불 규정 v2"  # 갱신됨


def test_propose_patch_is_staging_only(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("a1", "환불 규정"), scope_a)

    pw_id = kp_okf_adapter.propose_patch("a1", {"title": "새 제목"}, "오타 수정")
    assert pw_id  # PendingWriteId 반환
    assert kp_okf_adapter.view("a1", scope_a)["title"] == "환불 규정"  # 직접 commit 안 됨


def test_composition_build_okf_none_without_env(monkeypatch):
    """KP_DATABASE_URL 미설정이면 build_okf_adapter None(FsOKFAdapter로 degrade)."""
    import src.infrastructure.composition as comp

    monkeypatch.delenv("KP_DATABASE_URL", raising=False)
    assert comp.build_okf_adapter() is None


def test_make_openai_embedder_uses_injected_client():
    """make_openai_embedder는 주입 client로 임베딩 호출(네트워크 0)."""
    from src.infrastructure.okf.embedding import make_openai_embedder

    class _Resp:
        data = [type("D", (), {"embedding": [0.1, 0.2, 0.3]})()]

    class _FakeClient:
        def __init__(self):
            self.embeddings = self
            self.calls = []

        def create(self, *, model, input):
            self.calls.append((model, input))
            return _Resp()

    client = _FakeClient()
    embed = make_openai_embedder(api_key="sk-test", client=client)
    assert embed("환불") == [0.1, 0.2, 0.3]
    assert client.calls[0][1] == "환불"
