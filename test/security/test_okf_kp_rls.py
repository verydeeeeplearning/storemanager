"""sec-okf-rls(PLAN_38 9B): okf_embeddings 물리 RLS를 어댑터 우회 직접 쿼리로 증명. KP 미가용 skip.

kp_app(NOBYPASSRLS)는 set_config('app.tenant_id')로만 self+global을 본다 — GUC 미설정/타테넌트는
0행(fail-closed). WITH CHECK로 전역(tenant='') write 거부. service-role writer는 RLS 우회(시드).
+ 어댑터 read가 GUC를 설정하는지 스파이로 단언.
"""

import psycopg
import pytest

from test.okf_lightrag_stub import (
    LIGHTRAG_TEXT_TABLES,
    ensure_lightrag_tables,
    grant_reader_select,
)

pytestmark = [pytest.mark.security, pytest.mark.integration]

_TA = "rls-tenant-a"
_TB = "rls-tenant-b"
_VEC = "[" + ",".join(["0.0"] * 1536) + "]"


def _seed(writer) -> None:
    conn = writer()
    conn.execute("DELETE FROM okf_embeddings WHERE cid LIKE 'kprls:%'")
    for cid, tenant in [("kprls:a", _TA), ("kprls:b", _TB), ("kprls:g", "")]:
        conn.execute(
            "INSERT INTO okf_embeddings(cid, tenant, workspace, embedding) "
            "VALUES (%s, %s, 'default', %s::vector) "
            "ON CONFLICT (cid) DO UPDATE SET tenant = EXCLUDED.tenant",
            (cid, tenant, _VEC),
        )
    conn.close()


def _visible(app_factory, tenant: str | None) -> set[str]:
    conn = app_factory()
    if tenant is not None:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant,))
    rows = conn.execute("SELECT cid FROM okf_embeddings WHERE cid LIKE 'kprls:%'").fetchall()
    conn.close()
    return {r[0] for r in rows}


def test_kp_app_sees_self_and_global_only(kp_app_conn_factory, kp_writer_conn_factory):
    _seed(kp_writer_conn_factory)
    assert _visible(kp_app_conn_factory, _TA) == {"kprls:a", "kprls:g"}  # self+global, NOT b


def test_kp_app_no_guc_is_zero_rows(kp_app_conn_factory, kp_writer_conn_factory):
    _seed(kp_writer_conn_factory)
    assert _visible(kp_app_conn_factory, None) == set()  # GUC 미설정 → 0행(전역도 미노출)


def test_kp_app_cross_tenant_blocked(kp_app_conn_factory, kp_writer_conn_factory):
    _seed(kp_writer_conn_factory)
    assert "kprls:a" not in _visible(kp_app_conn_factory, _TB)  # 타테넌트 행 미노출


def test_kp_app_cannot_write_global_row(kp_app_conn_factory):
    conn = kp_app_conn_factory()
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (_TA,))
    with pytest.raises(psycopg.errors.Error):  # WITH CHECK: tenant=GUC만 → 전역 write 거부
        conn.execute(
            "INSERT INTO okf_embeddings(cid, tenant, workspace, embedding) "
            "VALUES ('kprls:evil', '', 'default', %s::vector)",
            (_VEC,),
        )
    conn.close()


def test_kp_app_read_role_cannot_mutate_tenant_rows(kp_app_conn_factory, kp_writer_conn_factory):
    _seed(kp_writer_conn_factory)
    conn = kp_app_conn_factory()
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (_TA,))
    with pytest.raises(psycopg.errors.Error):
        conn.execute(
            "INSERT INTO okf_embeddings(cid, tenant, workspace, embedding) "
            "VALUES ('kprls:new', %s, 'default', %s::vector)",
            (_TA, _VEC),
        )
    with pytest.raises(psycopg.errors.Error):
        conn.execute("UPDATE okf_embeddings SET workspace = 'changed' WHERE cid = 'kprls:a'")
    with pytest.raises(psycopg.errors.Error):
        conn.execute("DELETE FROM okf_embeddings WHERE cid = 'kprls:a'")
    conn.close()


def test_adapter_search_sets_tenant_guc():
    # 어댑터 read가 set_config('app.tenant_id', tenant)를 호출하는지 스파이(연결 무관·DB 불요).
    from src.infrastructure.okf.age_adapter import AgeOKFAdapter

    guc_calls: list = []

    class _Conn:
        autocommit = True

        def execute(self, query, params=None):
            if "set_config" in query.lower():
                guc_calls.append(params)
            return self

        def fetchall(self):
            return []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def transaction(self):
            return self

        def close(self):
            pass

    adapter = AgeOKFAdapter(lambda: _Conn(), embedder=lambda _t: [0.0] * 1536)
    adapter.search("q", None, None, type("Scope", (), {"tenant_id": "t-spy"})())
    assert ("t-spy",) in guc_calls  # tenant GUC 설정됨


def test_the_reader_role_cannot_touch_the_encrypted_source_archive(
    kp_app_conn_factory, kp_writer_conn_factory
):
    """🔒 `okf_source_audit` 은 **복호 가능한 원본**이다 — 검색 reader 가 닿을 이유가 없다.

    0002 가 `GRANT SELECT ON ALL TABLES IN SCHEMA ag_catalog` 를 하므로, 이 테이블이 그
    시점에 존재했다면 reader 가 읽을 수 있게 된다. 0003 이 명시적으로 회수하는 이유이며,
    이 테스트는 **회수가 실제로 걸렸는지**를 본다(마이그레이션 순서에 기대지 않는다).

    ⚠️ 암호문이라 괜찮다고 보지 않는다 — 키는 env 하나뿐이고 유출되면 전부 풀린다.
    권한 회수가 첫 벽, RLS 가 두 번째 벽이다.
    """
    writer = kp_writer_conn_factory()
    writer.execute(
        "INSERT INTO okf_source_audit(doc_id, tenant, content_cipher, content_encoding) "
        "VALUES ('rls-doc', %s, pgp_sym_encrypt('비밀', 'k'), 'utf-8') "
        "ON CONFLICT (tenant, doc_id) DO NOTHING",
        (_TA,),
    )

    conn = kp_app_conn_factory()
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (_TA,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT content_cipher FROM okf_source_audit").fetchall()


# ── 리더 롤이 LightRAG 원문 테이블을 못 본다 (PLAN_52 Phase 6 · 실측 2026-08-19) ──
#
# 🔴 kp-db 를 직접 조회해 보니 `okf_embeddings`·`okf_source_audit` 은 `rls=true` 인데
#    `lightrag_*` 11개는 전부 `rls=false` 였고, `kp_app`(NOBYPASSRLS)이 **그 전부에
#    SELECT** 를 갖고 있었다. RLS 없는 테이블에서 NOBYPASSRLS 는 아무것도 막지 않는다 —
#    우리 테이블 둘을 잠그고 **문서 원문이 실제로 사는 열한 개**를 열어 둔 셈이다.
#
# 🔒 원인은 결정이 아니라 부수효과였다. `0002` 의 `GRANT SELECT ON ALL TABLES IN SCHEMA
#    ag_catalog`(AGE Cypher 용)에 LightRAG 테이블이 같은 스키마라는 이유로 쓸려 들어갔다.


def _stand_up_lightrag_exposure(writer) -> None:
    """LightRAG 테이블을 세우고 **과거 노출을 재현한 뒤** 실제 `0004` 를 다시 돌린다.

    🔴 2026-08-19 — 이 세 테스트는 원래 *"이 기계에서 예전에 실 인입이 돌았는가"* 에
    의존했다. 로컬은 초록, **CI 는 빨강**이었다(`UndefinedTable`). 테스트가 자기
    전제를 스스로 세우지 않으면 통과는 코드가 아니라 기계에 대한 진술이 된다.

    🔒 회수 SQL 을 여기 베껴 적지 않는다 — `_apply_kp_migrations()` 가 실제
    `0004_lightrag_reader_scope.sql` 을 읽어 실행한다. 센서가 대상을 재구성하면
    검사가 아니라 정의가 된다.
    """
    from test.conftest import _apply_kp_migrations

    conn = writer()
    try:
        ensure_lightrag_tables(conn)
        grant_reader_select(conn)
    finally:
        conn.close()
    _apply_kp_migrations()


def test_the_reader_role_cannot_read_lightrag_document_text(
    kp_app_conn_factory, kp_writer_conn_factory
):
    """🚨 **정본 RED** — 문서 원문이 통째로 읽히고 있었다."""
    _stand_up_lightrag_exposure(kp_writer_conn_factory)
    conn = kp_app_conn_factory()
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (_TA,))
    try:
        for table in LIGHTRAG_TEXT_TABLES:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"SELECT count(*) FROM ag_catalog.{table}")
            conn.rollback()
    finally:
        conn.close()


def test_no_privilege_of_any_kind_survives_on_lightrag_tables(
    kp_app_conn_factory, kp_writer_conn_factory
):
    """🔒 SELECT 만 지우면 INSERT/UPDATE 가 남을 수 있다 — 권한 **집합**을 비운다.

    ⚠️ 열거가 0건이면 이 검사는 공허하다. 그래서 대상 테이블이 실재하는지 먼저 단언한다.
    """
    _stand_up_lightrag_exposure(kp_writer_conn_factory)
    conn = kp_app_conn_factory()
    try:
        existing = conn.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            r"WHERE n.nspname = 'ag_catalog' AND c.relname LIKE 'lightrag\_%'"
        ).fetchone()[0]
        assert existing > 0, "lightrag 테이블이 하나도 없다 — 이 검사가 아무것도 안 본다"

        leaked = conn.execute(
            "SELECT table_name, privilege_type FROM information_schema.table_privileges "
            r"WHERE grantee = 'kp_app' AND table_name LIKE 'lightrag\_%' ORDER BY 1, 2"
        ).fetchall()
        assert leaked == [], f"리더 롤에 LightRAG 권한이 남아 있다: {leaked}"
    finally:
        conn.close()


def test_the_adapter_read_path_still_works(kp_app_conn_factory, kp_writer_conn_factory):
    """🔒 **양성 대조** — 회수가 읽기 경로를 깨지 않았는가.

    어댑터는 `okf_embeddings` 와 AGE Cypher 만 쓴다(실측). 그 둘이 계속 살아 있어야
    이 회수가 "노출만 없앤 것" 이 된다. 이것이 빨개지면 너무 많이 지운 것이다.
    """
    _seed(kp_writer_conn_factory)
    assert _visible(kp_app_conn_factory, _TA) == {"kprls:a", "kprls:g"}

    conn = kp_app_conn_factory()
    try:
        # AGE 카탈로그는 Cypher 실행에 필요하다 — 여기까지 지우면 검색이 죽는다.
        conn.execute("SELECT count(*) FROM ag_catalog.ag_graph").fetchone()
    finally:
        conn.close()
