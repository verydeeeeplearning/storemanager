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


def test_related_multi_hop_traversal(kp_okf_adapter):
    """RELATES 다단계 traversal — a1→a2→a3 체인을 depth로 확장(검색 근거 결합, A6)."""
    scope_a = FakeTenantScope(_A)
    for cid in ("a1", "a2", "a3"):
        kp_okf_adapter.upsert(_concept(cid, f"개념 {cid}"), scope_a)
    kp_okf_adapter.relate("a1", "a2", scope_a)
    kp_okf_adapter.relate("a2", "a3", scope_a)

    one_hop = {r.concept_id for r in kp_okf_adapter.related("a1", scope_a, depth=1)}
    assert one_hop == {"a2"}  # 1홉
    two_hop = {r.concept_id for r in kp_okf_adapter.related("a1", scope_a, depth=2)}
    assert two_hop == {"a2", "a3"}  # 2홉까지 확장(다단계)


def test_related_is_tenant_isolated(kp_okf_adapter):
    """cross-tenant 엣지 생성 거부(fail-closed) + traversal 누출 0 (A6)."""
    scope_a = FakeTenantScope(_A)
    scope_b = FakeTenantScope(_B)
    kp_okf_adapter.upsert(_concept("a1", "A 개념"), scope_a)
    kp_okf_adapter.upsert(_concept("b1", "B 개념"), scope_b)

    # A 테넌트가 A→B 엣지를 시도해도 B는 가시 밖 → 엣지 미생성.
    assert kp_okf_adapter.relate("a1", "b1", scope_a) is False
    assert kp_okf_adapter.related("a1", scope_a, depth=3) == []  # 누출 0


def test_relate_is_idempotent_and_returns_status(kp_okf_adapter):
    """relate는 MERGE(멱등) + 끝점 존재 시 True, 미존재 시 False."""
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("a1", "A1"), scope_a)
    kp_okf_adapter.upsert(_concept("a2", "A2"), scope_a)

    assert kp_okf_adapter.relate("a1", "a2", scope_a) is True
    assert kp_okf_adapter.relate("a1", "a2", scope_a) is True  # 재호출(멱등)
    assert {r.concept_id for r in kp_okf_adapter.related("a1", scope_a)} == {"a2"}  # 중복 엣지 0
    assert kp_okf_adapter.relate("a1", "ghost", scope_a) is False  # 미존재 끝점


def test_related_workspace_isolation(kp_okf_adapter):
    """다른 workspace 개념은 traversal에 포함되지 않는다(A6)."""
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("w1", "WS1 개념"), scope_a, workspace="ws-1")
    kp_okf_adapter.upsert(_concept("w2", "WS1 개념2"), scope_a, workspace="ws-1")
    kp_okf_adapter.relate("w1", "w2", scope_a, workspace="ws-1")

    assert {r.concept_id for r in kp_okf_adapter.related("w1", scope_a, workspace="ws-1")} == {"w2"}
    assert kp_okf_adapter.related("w1", scope_a, workspace="ws-2") == []  # 타 workspace 0


def test_upsert_is_atomic_across_age_and_pgvector(kp_okf_adapter):
    """F-J(PLAN_38): pgvector INSERT 실패 시 같은 트랜잭션의 AGE MERGE도 롤백된다.

    vector(1536) 컬럼에 3차원 embedder로 upsert하면 INSERT가 실패한다.
    (1) 신규 개념: AGE 고아 vertex 0 — superuser 직접 cypher count로 증명.
    (2) 기존 개념: 속성 부분 갱신 0 — 이전 값이 그대로 남는다.
    """
    import psycopg
    from src.infrastructure.okf.age_adapter import _GRAPH, AgeOKFAdapter

    from test.conftest import _KP_DSN

    scope_a = FakeTenantScope(_A)

    def factory():
        return psycopg.connect(_KP_DSN)

    bad = AgeOKFAdapter(
        factory,
        embedder=lambda text: [0.1, 0.2, 0.3],  # 1536이 아닌 3차원 → INSERT 실패
        writer_conn_factory=factory,
    )

    def _age_vertex_count(public_cid: str) -> int:
        with psycopg.connect(_KP_DSN, autocommit=True) as conn:
            conn.execute("LOAD 'age'")
            conn.execute("SET search_path = ag_catalog, public")
            rows = conn.execute(
                f"SELECT * FROM cypher('{_GRAPH}', $$ MATCH (n:Concept) "
                f"WHERE n.public_cid = $cid RETURN n.cid $$, %s) AS (c agtype)",
                (f'{{"cid": "{public_cid}"}}',),
            ).fetchall()
        return len(rows)

    # (1) 신규 개념 실패 → AGE 고아 0 + 임베딩 0
    with pytest.raises(psycopg.Error):
        bad.upsert(_concept("atomic-new", "원자성 신규"), scope_a)
    assert _age_vertex_count("atomic-new") == 0  # MERGE 롤백 — 고아 vertex 없음
    assert kp_okf_adapter.view("atomic-new", scope_a) is None
    assert all(
        r.concept_id != "atomic-new" for r in kp_okf_adapter.search("원자성", None, None, scope_a)
    )

    # (2) 기존 개념 갱신 실패 → 이전 속성 유지(부분 갱신 없음)
    kp_okf_adapter.upsert(_concept("atomic-old", "이전 제목"), scope_a)
    with pytest.raises(psycopg.Error):
        bad.upsert(_concept("atomic-old", "새 제목"), scope_a)
    assert kp_okf_adapter.view("atomic-old", scope_a)["title"] == "이전 제목"
    assert _age_vertex_count("atomic-old") == 1  # 중복/고아 없이 원본 1개 유지


def test_composition_build_okf_none_without_env(monkeypatch):
    """KP_APP_DATABASE_URL 미설정이면 runtime adapter는 writer로 fallback하지 않는다."""
    import src.infrastructure.composition as comp

    monkeypatch.delenv("KP_APP_DATABASE_URL", raising=False)
    assert comp.build_okf_adapter() is None


def test_make_openai_embedder_uses_injected_client():
    """make_openai_embedder는 주입 client로 임베딩 호출(네트워크 0)."""
    from src.infrastructure.okf.embedding import make_openai_embedder

    class _Resp:
        data = [type("D", (), {"embedding": [0.1, 0.2, 0.3]})()]
        usage = type("U", (), {"prompt_tokens": 5, "total_tokens": 5})()

    class _FakeClient:
        def __init__(self):
            self.embeddings = self
            self.calls = []

        def create(self, *, model, input):
            self.calls.append((model, input))
            return _Resp()

    client = _FakeClient()
    embed = make_openai_embedder(api_key="sk-test", client=client)
    vector, usage = embed("환불")  # (vector, ModelUsage) — F-A 측정 동봉
    assert vector == [0.1, 0.2, 0.3]
    assert client.calls[0][1] == "환불"
    assert usage["model_name"] == "text-embedding-3-small"
    assert usage["input_tokens"] == 5


def test_same_concept_id_is_namespaced_by_tenant(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    scope_b = FakeTenantScope(_B)

    kp_okf_adapter.upsert(_concept("shared", "A title"), scope_a)
    kp_okf_adapter.upsert(_concept("shared", "B title"), scope_b)

    assert kp_okf_adapter.view("shared", scope_a)["title"] == "A title"
    assert kp_okf_adapter.view("shared", scope_b)["title"] == "B title"


def test_relate_can_target_visible_global_concept(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    global_scope = FakeTenantScope("")
    kp_okf_adapter.upsert(_concept("local", "Local"), scope_a)
    kp_okf_adapter.upsert(_concept("global-law", "Global law"), global_scope)

    assert kp_okf_adapter.relate("local", "global-law", scope_a) is True
    assert {r.concept_id for r in kp_okf_adapter.related("local", scope_a)} == {"global-law"}


def test_missing_injection_policy_is_not_prompt_allowed(kp_okf_adapter):
    scope_a = FakeTenantScope(_A)
    kp_okf_adapter.upsert(_concept("missing-policy", "Missing policy"), scope_a)
    hit = kp_okf_adapter.search("Missing", None, None, scope_a)[0]
    assert hit.injection_policy == "quarantine"


@pytest.mark.parametrize("raw", ["unexpected", "ALLOW", "", None, 1])
def test_invalid_injection_policy_value_is_not_prompt_allowed(raw):
    """🔒 허용 집합 밖의 주입 정책 값은 어떤 모양이든 `quarantine` 으로 떨어진다.

    위 시험은 값이 **없는** 경우만 잰다. 값이 있으나 잘못된 경우(오타, 대소문자, 스칼라 타입 오류)는
    같은 안전 기본값 분기의 다른 갈래이고, `FsOKFAdapter` 시험이 그 갈래를 재던 유일한 곳이었다
    (2026-10-07 PLAN_70 B6a 에서 `FsOKFAdapter` 와 그 시험을 지운다). 이 갈래가 `allow` 쪽으로
    기울면 검증되지 않은 문서가 프롬프트에 그대로 들어가므로 DB 없이 함수 단위로 고정한다.
    """
    from src.infrastructure.okf.age_adapter import _injection_policy

    assert _injection_policy(raw) == "quarantine"


@pytest.mark.parametrize("raw", ["allow", "sanitize", "quarantine", "block"])
def test_known_injection_policy_value_passes_through_unchanged(raw):
    """양성 대조 — 허용 집합 안의 값은 그대로 통과한다. 위 시험이 항상 `quarantine` 만 돌려주는
    함수에도 통과하는 공허한 시험이 되지 않게 한다."""
    from src.infrastructure.okf.age_adapter import _injection_policy

    assert _injection_policy(raw) == raw
