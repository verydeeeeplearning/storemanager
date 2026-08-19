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
    "  content_cipher bytea NOT NULL, "
    "  content_encoding text NOT NULL DEFAULT 'utf-8', "
    "  created_at timestamptz NOT NULL DEFAULT now())"
)


def ensure_pgcrypto(conn: Any) -> None:
    """pgcrypto extension 활성화(idempotent). 운영은 kp_migrations로 승급."""
    conn.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")


def ensure_source_audit_table(conn: Any) -> None:
    """비검색 민감 원본 보관 테이블(암호화 컬럼) 생성(idempotent)."""
    ensure_pgcrypto(conn)
    conn.execute(_AUDIT_DDL)
    # 🔒 `CREATE TABLE IF NOT EXISTS` 는 **이미 있는 테이블의 모양이 낡았어도 조용히
    #    넘어간다.** 컬럼을 더한 날 실제로 여기서 걸렸다(`content_encoding` 없음). 멱등
    #    DDL 은 "존재" 만 보장하지 "일치" 를 보장하지 않는다 — 컬럼은 따로 맞춘다.
    conn.execute(
        "ALTER TABLE okf_source_audit "
        "ADD COLUMN IF NOT EXISTS content_encoding text NOT NULL DEFAULT 'utf-8'"
    )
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


def store_source_document(
    conn: Any, *, doc_id: str, tenant: str, content: str, key: str, encoding: str = "utf-8"
) -> None:
    """원본 민감 문서를 암호화해 보관(검색 대상 아님 — 감사/원본 보존용). 멱등 upsert.

    🔴 **여기서 DDL 을 돌리지 않는다**(2026-08-19). 예전엔 `ensure_source_audit_table` 을
    매 호출마다 불렀는데, 그 함수는 PK 를 **DROP 후 재생성**한다 — 문서 한 건 저장할
    때마다 ACCESS EXCLUSIVE 락을 잡고 인덱스를 다시 만든다는 뜻이다. 스키마는
    `kp_migrations/0003_okf_source_audit.sql` 이 소유한다.
    """
    cipher = encrypt_at_rest(conn, content, key)
    conn.execute(
        "INSERT INTO okf_source_audit(doc_id, tenant, content_cipher, content_encoding) "
        "VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (tenant, doc_id) DO UPDATE SET "
        "  content_cipher = EXCLUDED.content_cipher, "
        # 🔒 인코딩도 함께 갱신한다. 안 하면 같은 doc_id 를 텍스트→PDF 로 다시 올렸을 때
        #    암호문만 바뀌고 판별자가 옛 값으로 남아 복호한 쪽이 잘못 읽는다.
        "  content_encoding = EXCLUDED.content_encoding",
        (doc_id, tenant, cipher, encoding),
    )


def read_source_document(conn: Any, *, doc_id: str, tenant: str, key: str) -> str | None:
    """보관된 민감 원본을 복호화해 반환(없으면 None)."""
    row = conn.execute(
        "SELECT pgp_sym_decrypt(content_cipher, %s) "
        "FROM okf_source_audit WHERE tenant = %s AND doc_id = %s",
        (key, tenant, doc_id),
    ).fetchone()
    return str(row[0]) if row else None


def delete_source_document(conn: Any, *, doc_id: str, tenant: str) -> int:
    """보관본을 지운다. 지운 행 수를 돌려준다(없으면 0).

    🔴 **파기가 이것을 부르지 않으면 암호화 보관본이 파기를 견디고 살아남는다.**
    그러면 이 테이블은 안전장치가 아니라 **파기 불가능한 사본**이 된다 — GDPR 파기가
    "인덱스만 지움" 으로 조용히 축소되는 것이다. 그래서 저장 경로를 배선하는 커밋과
    **같은 커밋**에서 파기 경로도 배선했다.

    🔒 키가 필요 없다 — 지우는 데 복호는 필요 없다. 파기 워커에 `AT_REST_KEY` 를
    쥐여 주지 않아도 되므로 키가 닿는 표면이 그만큼 좁아진다.
    """
    cursor = conn.execute(
        "DELETE FROM okf_source_audit WHERE tenant = %s AND doc_id = %s",
        (tenant, doc_id),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)
