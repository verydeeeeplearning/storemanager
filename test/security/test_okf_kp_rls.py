"""sec-okf-rls(PLAN_38 9B): okf_embeddings 물리 RLS를 어댑터 우회 직접 쿼리로 증명. KP 미가용 skip.

kp_app(NOBYPASSRLS)는 set_config('app.tenant_id')로만 self+global을 본다 — GUC 미설정/타테넌트는
0행(fail-closed). WITH CHECK로 전역(tenant='') write 거부. service-role writer는 RLS 우회(시드).
+ 어댑터 read가 GUC를 설정하는지 스파이로 단언.
"""

import psycopg
import pytest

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
