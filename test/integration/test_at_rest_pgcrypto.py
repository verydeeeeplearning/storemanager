"""pgcrypto at-rest encryption for non-indexed OKF source audit documents."""

import os

import psycopg
import pytest
from src.infrastructure.okf.at_rest import (
    decrypt_at_rest,
    encrypt_at_rest,
    ensure_pgcrypto,
    ensure_source_audit_table,
    read_source_document,
    store_source_document,
)

pytestmark = pytest.mark.integration

_KP_DSN = os.environ.get("KP_DATABASE_URL", "postgresql://kp:kp@127.0.0.1:5432/kp")


def _kp_conn():
    try:
        return psycopg.connect(_KP_DSN, autocommit=True, connect_timeout=2)
    except Exception:
        pytest.skip("kp-db unavailable; skipping at-rest tests")


def test_encrypt_decrypt_roundtrip():
    conn = _kp_conn()
    try:
        ensure_pgcrypto(conn)
        plain = "sensitive source document"
        cipher = encrypt_at_rest(conn, plain, "key-A")
        assert isinstance(cipher, bytes)
        assert plain.encode("utf-8") not in cipher
        assert decrypt_at_rest(conn, cipher, "key-A") == plain
    finally:
        conn.close()


def test_wrong_key_fails_to_decrypt():
    conn = _kp_conn()
    try:
        ensure_pgcrypto(conn)
        cipher = encrypt_at_rest(conn, "secret", "right-key")
        with pytest.raises(psycopg.Error):
            decrypt_at_rest(conn, cipher, "wrong-key")
    finally:
        conn.close()


def test_source_document_is_keyed_by_tenant_and_doc_id():
    conn = _kp_conn()
    doc_id = "d-atrest-test-1"
    try:
        # 스키마 소유자는 `kp_migrations/0003` 이다. 저장 함수가 더 이상 DDL 을 돌리지
        # 않으므로(문서마다 PK 재생성이라 뺐다) 여기서 명시적으로 준비한다.
        ensure_source_audit_table(conn)
        store_source_document(conn, doc_id=doc_id, tenant="t1", content="tenant one", key="kk")
        store_source_document(conn, doc_id=doc_id, tenant="t2", content="tenant two", key="kk")

        raw = conn.execute(
            "SELECT tenant, content_cipher FROM okf_source_audit WHERE doc_id = %s",
            (doc_id,),
        ).fetchall()
        assert {row[0] for row in raw} == {"t1", "t2"}
        assert all(b"tenant" not in bytes(row[1]) for row in raw)

        assert read_source_document(conn, doc_id=doc_id, tenant="t1", key="kk") == "tenant one"
        assert read_source_document(conn, doc_id=doc_id, tenant="t2", key="kk") == "tenant two"

        store_source_document(conn, doc_id=doc_id, tenant="t1", content="tenant one v2", key="kk")
        assert read_source_document(conn, doc_id=doc_id, tenant="t1", key="kk") == "tenant one v2"
        assert read_source_document(conn, doc_id="nope", tenant="t1", key="kk") is None
    finally:
        conn.execute("DELETE FROM okf_source_audit WHERE doc_id = %s", (doc_id,))
        conn.close()
