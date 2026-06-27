"""at-rest 암호화 — pgcrypto 대칭 암호 (A10 · 사용자 결정 2026-06-26).

**경계(중요)**: 검색 대상 chunk/embedding은 LightRAG가 관리하며 임베딩·검색을 위해 **평문**이어야
한다 → 그 보호는 DB/디스크-level 암호화 영역(인프라). 본 모듈은 **검색하지 않는 민감 at-rest**
(원본 업로드 보관·PII 감사 사본 등)를 pgcrypto `pgp_sym_encrypt`로 컬럼 암호화한다(우리-소유 테이블
한정). 키는 env(`AT_REST_KEY`)로만 — 코드/DB에 평문 키 미보관.

kp-db(PG16) 전용. psycopg conn 주입(composition root에서 키 resolve).
"""

from __future__ import annotations

from typing import Any

_AUDIT_DDL = (
    "CREATE TABLE IF NOT EXISTS okf_source_audit ("
    "  doc_id text NOT NULL, tenant text NOT NULL DEFAULT '', "
    "  content_cipher bytea NOT NULL, created_at timestamptz NOT NULL DEFAULT now())"
)


def ensure_pgcrypto(conn: Any) -> None:
    """pgcrypto extension 활성화(idempotent). 운영은 kp_migrations로 승급."""
    conn.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")


def ensure_source_audit_table(conn: Any) -> None:
    """비검색 민감 원본 보관 테이블(암호화 컬럼) 생성(idempotent)."""
    ensure_pgcrypto(conn)
    conn.execute(_AUDIT_DDL)
    conn.execute("ALTER TABLE okf_source_audit DROP CONSTRAINT IF EXISTS okf_source_audit_pkey")
    conn.execute(
        "ALTER TABLE okf_source_audit "
        "ADD CONSTRAINT okf_source_audit_pkey PRIMARY KEY (tenant, doc_id)"
    )


def encrypt_at_rest(conn: Any, plaintext: str, key: str) -> bytes:
    """pgp_sym_encrypt(text, key) → bytea. 평문 노출 0(암호문만 저장)."""
    row = conn.execute("SELECT pgp_sym_encrypt(%s, %s)", (plaintext, key)).fetchone()
    cipher = row[0]
    return bytes(cipher)


def decrypt_at_rest(conn: Any, cipher: bytes, key: str) -> str:
    """pgp_sym_decrypt(bytea, key) → text. 잘못된 키는 예외(복호 실패)."""
    row = conn.execute("SELECT pgp_sym_decrypt(%s, %s)", (cipher, key)).fetchone()
    return str(row[0])


def store_source_document(conn: Any, *, doc_id: str, tenant: str, content: str, key: str) -> None:
    """원본 민감 문서를 암호화해 보관(검색 대상 아님 — 감사/원본 보존용). 멱등 upsert."""
    ensure_source_audit_table(conn)
    cipher = encrypt_at_rest(conn, content, key)
    conn.execute(
        "INSERT INTO okf_source_audit(doc_id, tenant, content_cipher) VALUES (%s, %s, %s) "
        "ON CONFLICT (tenant, doc_id) DO UPDATE SET content_cipher = EXCLUDED.content_cipher",
        (doc_id, tenant, cipher),
    )


def read_source_document(conn: Any, *, doc_id: str, tenant: str, key: str) -> str | None:
    """보관된 민감 원본을 복호화해 반환(없으면 None)."""
    row = conn.execute(
        "SELECT pgp_sym_decrypt(content_cipher, %s) "
        "FROM okf_source_audit WHERE tenant = %s AND doc_id = %s",
        (key, tenant, doc_id),
    ).fetchone()
    return str(row[0]) if row else None
