"""at-rest 보관이 **실제로 배선돼 있는가** (PLAN_32 D9/A10 · 사용자 지시 2026-08-19).

## 🔴 왜 이 파일이 생겼나

`at_rest.py` 는 2026-06-26 에 만들어졌고 자기 테스트도 통과하고 있었다. 그런데
`store_source_document` 를 부르는 **production 코드가 0건**이었다 — 조문 1,780 건을
적재한 뒤에도 `okf_source_audit` 은 0행이었다. 계획서에는 ✅ 로 적혀 있었다.
[[readers-without-a-writer]] 의 거울상이다: 쓰는 함수는 있는데 **부르는 곳**이 없었다.

## 🔒 저장을 배선하면 파기도 같이 배선해야 한다

보관본은 파기를 견디면 안 된다. 견디면 이 테이블은 안전장치가 아니라 **파기 불가능한
사본**이 되고, GDPR 파기가 "인덱스만 지움" 으로 조용히 축소된다. 그래서 이 파일의
가장 중요한 테스트는 저장이 아니라 **삭제**다.

## 이 테스트가 보지 못하는 것

`purge_doc_index_job` 전체는 `lightrag` 를 요구하므로 여기서 끝까지 돌릴 수 없다.
그래서 두 쪽을 나눠 본다: 삭제 함수는 **실 DB 로 동작**을 보고, 그 함수가 파기 경로
안에서 **실제로 불리는지**는 AST 로 본다. 후자는 약한 증거라 그렇게 적어 둔다.
"""

from __future__ import annotations

import ast
import base64
import contextlib
import os
from pathlib import Path
from typing import Any

import psycopg
import pytest
from src.infrastructure.okf.at_rest import (
    delete_source_document,
    read_source_document,
)
from src.infrastructure.okf.ingest_handler import build_ingest_handler
from src.infrastructure.okf.ingest_processor import IngestNotConfirmed

from test.conftest import _apply_kp_migrations
from test.okf_lightrag_stub import ensure_lightrag_tables

pytestmark = [pytest.mark.integration]

_KP_DSN = os.environ.get("KP_DATABASE_URL", "postgresql://kp:kp@127.0.0.1:5432/kp")
_KEY = "test-at-rest-key"


def _conn() -> Any:
    try:
        return psycopg.connect(_KP_DSN, autocommit=True, connect_timeout=2)
    except Exception:  # pragma: no cover - 로컬에 kp-db 가 없을 때
        pytest.skip("kp-db 미가용")


@pytest.fixture
def kp() -> Any:
    conn = _conn()
    # 스키마 소유자는 kp 마이그레이션 0003·0005 다(시험 전용 DDL 도우미는 PLAN_70 B6b 에서 지움).
    _apply_kp_migrations()
    # 🔴 2026-08-19 — 이 줄이 없어서 **CI 만** 빨갰다. `lightrag_doc_status` 는
    #    LightRAG 가 런타임에 만드는 것이라, 실 인입을 돌린 적 있는 개발자 기계에만
    #    존재했다. 없으면 확인 단계가 `IngestNotConfirmed` 가 아니라 `UndefinedTable`
    #    로 죽어 아래 suppress 를 빠져나간다 — 보관 단언에 닿지도 못한다.
    ensure_lightrag_tables(conn)
    conn.execute("DELETE FROM okf_source_audit WHERE tenant LIKE 'atrest-wiring-%'")
    try:
        yield conn
    finally:
        conn.execute("DELETE FROM okf_source_audit WHERE tenant LIKE 'atrest-wiring-%'")
        conn.close()


class _Storage:
    def __init__(self, blob: bytes) -> None:
        self._blob = blob

    def get(self, key: str) -> bytes:
        return self._blob

    def put(self, key: str, data: bytes, *, content_type: str) -> str:  # pragma: no cover
        raise AssertionError("handler 는 쓰지 않는다")

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:  # pragma: no cover
        raise AssertionError("handler 는 URL 을 신뢰하지 않는다")

    def exists(self, key: str) -> bool:  # pragma: no cover
        return True


def _run_handler(blob: bytes, *, content_type: str, scope: str, key: str | None) -> None:
    async def _noop_text(job: Any, **kw: Any) -> None:
        return None

    async def _noop_parsed(rag: Any, **kw: Any) -> None:
        return None

    handler = build_ingest_handler(
        storage=_Storage(blob),  # type: ignore[arg-type]
        kp_dsn=_KP_DSN,
        embedding_func=object(),
        llm_model_func=object(),
        vision_model_func=object(),
        embedding_dim=1536,
        ingest_text=_noop_text,
        build_rag=lambda **kw: {"rag": True},
        ingest_parsed=_noop_parsed,
        at_rest_key=key,
        kp_conn_factory=lambda: psycopg.connect(_KP_DSN, autocommit=True),
    )
    # ⚠️ 인입 대역이 LightRAG 에 아무것도 남기지 않으므로 **성공 확인 단계는 당연히
    #    실패한다**(PLAN_52 Phase 1). 이 파일이 보는 것은 그 앞에서 일어나는 **보관**이다 —
    #    보관을 색인 앞에 둔 이유가 정확히 이것이다: 색인이 실패해도 원본은 남는다.
    with contextlib.suppress(IngestNotConfirmed):
        handler(
            {
                "track_id": "trk-atrest",
                "tenant_id": "atrest-wiring-t1",
                "doc_id": "doc-atrest-1",
                "workspace": "ws-atrest",
                "scope": scope,
                "storage_key": "atrest-wiring-t1/knowledge/_tenant/x.txt",
                "content_type": content_type,
            }
        )


def test_a_tenant_text_document_lands_encrypted_and_reads_back(kp: Any) -> None:
    _run_handler(
        b"\xed\x99\x98\xeb\xb6\x88 \xea\xb7\x9c\xec\xa0\x95",
        content_type="text/plain",
        scope="tenant",
        key=_KEY,
    )

    got = read_source_document(kp, doc_id="doc-atrest-1", tenant="atrest-wiring-t1", key=_KEY)
    assert got == "환불 규정"

    # 🔒 컬럼에 들어간 것은 **암호문**이다 — 평문이 그대로 있으면 보관이 무의미하다.
    row = kp.execute(
        "SELECT content_cipher, content_encoding FROM okf_source_audit "
        "WHERE tenant = %s AND doc_id = %s",
        ("atrest-wiring-t1", "doc-atrest-1"),
    ).fetchone()
    assert b"\xed\x99\x98" not in bytes(row[0]), "평문이 컬럼에 그대로 있다"
    assert row[1] == "utf-8"


def test_a_binary_original_is_archived_as_base64_and_says_so(kp: Any) -> None:
    """⚠️ PDF 가 PII 를 가장 많이 나른다 — 바이너리를 빼면 보관의 요점이 사라진다."""
    blob = b"%PDF-1.7\x00\x01\x02binary"
    _run_handler(blob, content_type="application/pdf", scope="tenant", key=_KEY)

    stored = read_source_document(kp, doc_id="doc-atrest-1", tenant="atrest-wiring-t1", key=_KEY)
    assert stored is not None
    assert base64.b64decode(stored) == blob, "원본 바이트가 복원되지 않는다"

    encoding = kp.execute(
        "SELECT content_encoding FROM okf_source_audit WHERE tenant = %s AND doc_id = %s",
        ("atrest-wiring-t1", "doc-atrest-1"),
    ).fetchone()[0]
    # 🔒 판별자가 없으면 복호한 쪽이 base64 를 본문으로 읽는다.
    assert encoding == "base64"


def test_the_public_corpus_is_not_archived(kp: Any) -> None:
    """법령은 공개 정보다 — 암호화 사본이 얻는 것 없이 조문 수천 건의 사본만 만든다."""
    _run_handler(b"law text", content_type="text/plain", scope="global", key=_KEY)

    assert (
        kp.execute(
            "SELECT count(*) FROM okf_source_audit WHERE tenant LIKE 'atrest-wiring-%'"
        ).fetchone()[0]
        == 0
    )


def test_without_a_key_nothing_is_archived(kp: Any) -> None:
    _run_handler(b"anything", content_type="text/plain", scope="tenant", key=None)

    assert (
        kp.execute(
            "SELECT count(*) FROM okf_source_audit WHERE tenant LIKE 'atrest-wiring-%'"
        ).fetchone()[0]
        == 0
    )


def test_purge_removes_the_archive_so_it_cannot_outlive_deletion(kp: Any) -> None:
    """🔴 **이 파일에서 가장 중요한 테스트.**

    보관본이 파기를 견디면 그것은 안전장치가 아니라 파기 불가능한 사본이다.
    """
    from src.infrastructure.okf.ingest_processor import _delete_source_archive

    _run_handler(b"delete me", content_type="text/plain", scope="tenant", key=_KEY)
    assert (
        read_source_document(kp, doc_id="doc-atrest-1", tenant="atrest-wiring-t1", key=_KEY)
        is not None
    )

    _delete_source_archive(_KP_DSN, doc_id="doc-atrest-1", tenant="atrest-wiring-t1")

    assert (
        read_source_document(kp, doc_id="doc-atrest-1", tenant="atrest-wiring-t1", key=_KEY) is None
    ), "파기 후에도 암호화 보관본이 남아 있다"


def test_delete_is_scoped_to_one_tenant(kp: Any) -> None:
    """🔒 같은 doc_id 를 가진 다른 테넌트의 보관본을 지우면 안 된다."""
    from src.infrastructure.okf.at_rest import store_source_document

    for tenant in ("atrest-wiring-a", "atrest-wiring-b"):
        store_source_document(
            kp, doc_id="shared-doc", tenant=tenant, content=f"{tenant} 본문", key=_KEY
        )

    removed = delete_source_document(kp, doc_id="shared-doc", tenant="atrest-wiring-a")

    assert removed == 1
    assert read_source_document(kp, doc_id="shared-doc", tenant="atrest-wiring-b", key=_KEY) == (
        "atrest-wiring-b 본문"
    )


def test_the_purge_path_actually_calls_the_delete() -> None:
    """⚠️ **약한 증거다** — `purge_doc_index_job` 은 `lightrag` 를 요구해 여기서 못 돌린다.

    그래서 호출이 그 함수 **본문 안에** 있는지를 AST 로 본다. 문자열 검색이 아니라 AST 인
    이유는, 주석·docstring 에 이름이 적혀 있어도 통과해 버리기 때문이다(이 레포에서
    실제로 겪은 실패 방식이다).
    """
    source = Path("src/infrastructure/okf/ingest_processor.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    target = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "purge_doc_index_job"
    )
    called = {
        node.func.id
        for node in ast.walk(target)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "_delete_source_archive" in called, (
        "파기가 암호화 보관본을 지우지 않는다 — 보관본이 파기를 견디면 "
        "`okf_source_audit` 은 파기 불가능한 사본이 된다"
    )
