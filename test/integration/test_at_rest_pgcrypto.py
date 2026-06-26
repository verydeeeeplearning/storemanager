"""pgcrypto at-rest 라운드트립 (PLAN_32B US-005 · A10).

kp-db에서 pgp_sym 암복호 라운드트립·암호문≠평문·잘못된 키 복호 실패·민감 원본 보관 테이블을
검증. 검색 chunk가 아니라 **비검색 민감 원본**(원본 보존/PII)에 적용. kp-db 미가용 시 skip.
"""

import os

import psycopg
import pytest
from src.infrastructure.okf.at_rest import (
    decrypt_at_rest,
    encrypt_at_rest,
    ensure_pgcrypto,
    read_source_document,
    store_source_document,
)

pytestmark = pytest.mark.integration

_KP_DSN = os.environ.get("KP_DATABASE_URL", "postgresql://kp:kp@localhost:5432/kp")


def _kp_conn():
    try:
        return psycopg.connect(_KP_DSN, autocommit=True, connect_timeout=2)
    except Exception:
        pytest.skip("kp-db 미가용 — at-rest 테스트 skip")


def test_encrypt_decrypt_roundtrip():
    conn = _kp_conn()
    try:
        ensure_pgcrypto(conn)
        plain = "주민등록번호 등 민감 원문"
        cipher = encrypt_at_rest(conn, plain, "key-A")
        assert isinstance(cipher, bytes)
        assert plain.encode("utf-8") not in cipher  # 평문 미노출(암호문)
        assert decrypt_at_rest(conn, cipher, "key-A") == plain
    finally:
        conn.close()


def test_wrong_key_fails_to_decrypt():
    conn = _kp_conn()
    try:
        ensure_pgcrypto(conn)
        cipher = encrypt_at_rest(conn, "비밀", "right-key")
        with pytest.raises(psycopg.Error):  # 잘못된 키 → 복호 실패(PG 오류)
            decrypt_at_rest(conn, cipher, "wrong-key")
    finally:
        conn.close()


def test_store_read_source_document_encrypted_and_idempotent():
    conn = _kp_conn()
    doc_id = "d-atrest-test-1"
    try:
        store_source_document(conn, doc_id=doc_id, tenant="t1", content="원본 민감 문서", key="kk")
        # at-rest 컬럼은 평문 미보관(암호문 bytea).
        raw = conn.execute(
            "SELECT content_cipher FROM okf_source_audit WHERE doc_id = %s", (doc_id,)
        ).fetchone()[0]
        assert "민감".encode() not in bytes(raw)
        assert read_source_document(conn, doc_id=doc_id, key="kk") == "원본 민감 문서"
        # 멱등 갱신.
        store_source_document(conn, doc_id=doc_id, tenant="t1", content="수정본", key="kk")
        assert read_source_document(conn, doc_id=doc_id, key="kk") == "수정본"
        assert read_source_document(conn, doc_id="nope", key="kk") is None
    finally:
        conn.execute("DELETE FROM okf_source_audit WHERE doc_id = %s", (doc_id,))
        conn.close()
