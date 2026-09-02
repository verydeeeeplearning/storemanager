"""LightRAG 가 실패라고 적은 문서가 우리 잡에서 성공이 되지 않는다 (PLAN_52 Phase 1).

## 🔴 왜 이 파일이 생겼나

실 kp-db 를 조회해 보면 LightRAG 는 실패를 **정확히 기록해 두고 있었다**:

    workspace=e2e-text-probe  id=e2e-doc-text-1  status=failed
    error_msg=C[1/1]: ... OKF 인입 추출이 차단됐다: platform corpus ledger
              accepts only ['embedding'] route (got 'identity')

그런데 우리 핸들러는 **성공을 반환**했고 `drain_ingest_jobs` 는 `processed` 를 적었다.
LightRAG 는 추출 실패를 예외로 올리지 않기 때문이다(`lightrag/pipeline.py` 는 로그와
`doc_status` 에만 적고 계속 진행한다). 그래서 `build_ingest_handler` 의 계약
*"예외를 삼키지 않는다"* 는 **무력했다** — 삼킬 예외가 애초에 오지 않는다.

`domain/value_objects/knowledge.py` 는 `IngestStatus` 를 *"LightRAG DocStatus 7값 +
파기 2값"* 이라고 적는다. 미러하도록 **설계돼 있었고, 미러가 설치된 적이 없었다.**

## 🔒 모르는 것은 성공이 아니다

행이 없거나 처음 보는 상태값이면 실패로 친다. 조회 실패를 성공으로 접으면 지금과
똑같은 침묵이 다른 이름으로 돌아온다. 실제로 이 DB 에는 현 라이브러리 열거에 **없는**
`handling` 값이 들어 있는 행이 있다 — 상태 어휘는 우리가 고정할 수 있는 것이 아니다.
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from src.infrastructure.okf.ingest_handler import build_ingest_handler
from src.infrastructure.okf.ingest_processor import (
    IngestFailedUpstream,
    IngestNotConfirmed,
    read_doc_status,
)

pytestmark = [pytest.mark.integration]

_KP_DSN = os.environ.get("KP_DATABASE_URL", "postgresql://kp:kp@127.0.0.1:5432/kp")


class _Storage:
    def get(self, key: str) -> bytes:
        return "환불은 영수증과 함께 7일 이내.".encode()

    def put(self, key: str, data: bytes, *, content_type: str) -> str:  # pragma: no cover
        raise AssertionError("handler 는 쓰지 않는다")

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:  # pragma: no cover
        raise AssertionError("handler 는 URL 을 신뢰하지 않는다")

    def exists(self, key: str) -> bool:  # pragma: no cover
        return True


class _StatusConn:
    """`lightrag_doc_status` 한 테이블만 흉내내는 대역. 질의를 그대로 기록한다."""

    def __init__(self, status: str | None) -> None:
        self._status = status
        self.queries: list[tuple[str, Any]] = []

    def __enter__(self) -> _StatusConn:
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> _StatusConn:
        self.queries.append((sql, params))
        return self

    def fetchone(self) -> tuple[str] | None:
        return None if self._status is None else (self._status,)


def _job(**over: Any) -> dict[str, Any]:
    job = {
        "track_id": "trk-1",
        "tenant_id": "t-1",
        "doc_id": "doc-mirror-1",
        "workspace": "ws-mirror",
        "storage_key": "t-1/knowledge/_tenant/abc.txt",
        "content_type": "text/plain",
        "uploader_context": "",
        "scope": "tenant",
    }
    job.update(over)
    return job


def _handler(conn: _StatusConn, *, ingested: list[str] | None = None):
    async def _text(job: Any, **kw: Any) -> None:
        if ingested is not None:
            ingested.append("text")

    async def _parsed(rag: Any, **kw: Any) -> None:
        if ingested is not None:
            ingested.append("parsed")

    return build_ingest_handler(
        storage=_Storage(),  # type: ignore[arg-type]
        kp_dsn=_KP_DSN,
        embedding_func=object(),
        llm_model_func=object(),
        vision_model_func=object(),
        embedding_dim=1536,
        ingest_text=_text,
        build_rag=lambda **kw: {"rag": True},
        ingest_parsed=_parsed,
        kp_conn_factory=lambda: conn,
    )


def test_a_document_lightrag_marked_failed_never_becomes_processed() -> None:
    """실측한 그 상황 그대로 — LightRAG 가 `failed` 를 적었으면 잡은 성공일 수 없다."""
    conn = _StatusConn("failed")

    with pytest.raises(IngestFailedUpstream):
        _handler(conn)(_job())


def test_a_successful_document_reports_processed() -> None:
    """양성 대조 — 정상 문서까지 막으면 이 센서는 인입을 통째로 죽인다."""
    ingested: list[str] = []
    _handler(_StatusConn("processed"), ingested=ingested)(_job())

    assert ingested == ["text"]


def test_missing_doc_status_is_treated_as_failure_not_success() -> None:
    """🔒 행이 없다 = 확인 못 했다. 확인 못 한 것을 성공으로 접으면 침묵이 돌아온다."""
    with pytest.raises(IngestNotConfirmed):
        _handler(_StatusConn(None))(_job())


def test_an_unknown_status_word_is_treated_as_failure() -> None:
    """`handling` 은 실 DB 에 실재하지만 현 라이브러리 열거에는 없다 — 우리 어휘가 아니다."""
    with pytest.raises(IngestNotConfirmed):
        _handler(_StatusConn("handling"))(_job())


def test_an_unfinished_status_is_not_success_either() -> None:
    """인입이 끝난 뒤인데 아직 `processing` 이면 끝나지 않은 것이다."""
    with pytest.raises(IngestNotConfirmed):
        _handler(_StatusConn("processing"))(_job())


def test_the_binary_branch_is_confirmed_too() -> None:
    """🔒 갈래가 둘인데 한쪽만 확인하면 PDF 는 예전처럼 조용히 성공한다."""
    conn = _StatusConn("failed")

    with pytest.raises(IngestFailedUpstream):
        _handler(conn)(_job(storage_key="t-1/knowledge/s-1/x.pdf", content_type="application/pdf"))


def test_the_status_is_read_for_this_workspace_and_doc() -> None:
    """워크스페이스를 안 걸면 남의 문서 상태를 읽고 성공이라 우길 수 있다."""
    conn = _StatusConn("processed")
    _handler(conn)(_job())

    assert conn.queries, "상태를 아예 조회하지 않았다"
    _sql, params = conn.queries[-1]
    assert params == ("ws-mirror", "doc-mirror-1")


def test_read_doc_status_reads_a_real_row_from_the_real_table() -> None:
    """실 kp-db 로 SQL 을 확인한다 — 무자격 이름 해소·워크스페이스 격리.

    ⚠️ **2026-08-19 정정 — 이 테스트가 증명하는 범위가 좁아졌다.** 원래 문구는
    *"컬럼명·스키마 해소 포함"* 이었고, 그것은 이 DB 의 `lightrag_doc_status` 가
    **LightRAG 가 만든 진짜 테이블**일 때만 참이다. 이제는 `test/okf_lightrag_stub.py`
    의 대역이 먼저 서 있을 수 있고(fresh CI 에서는 항상 그렇다), 그때 이 테스트는
    **우리가 재구성한 모양**을 상대로 돈다 — 컬럼명 대조로는 순환 논증이다.

    🔒 **컬럼명이 라이브러리와 맞는지의 정본은 조립 스모크**
    (`scripts/checks/smoke_okf_worker_assembly.py`,
    PLAN_52 Phase 3)다. 거기서는 LightRAG 를 실제로 import 할 수 있다. 여기서 남는 값은
    *SQL 이 실행되는가* 와 *워크스페이스가 질의에 실제로 걸리는가* 이며, 그 둘은 대역
    위에서도 참이다.
    """
    psycopg = pytest.importorskip("psycopg")
    try:
        conn = psycopg.connect(_KP_DSN, autocommit=True, connect_timeout=2)
    except Exception:  # pragma: no cover - 로컬에 kp-db 가 없을 때
        pytest.skip("kp-db 미가용")

    with conn:
        if conn.execute("SELECT to_regclass('lightrag_doc_status')").fetchone()[0] is None:
            pytest.skip("LightRAG 가 이 DB 에서 돈 적이 없다 — 테이블 부재")
        ws, doc = "mirror-probe-ws", "mirror-probe-doc"
        conn.execute("DELETE FROM lightrag_doc_status WHERE workspace = %s AND id = %s", (ws, doc))
        conn.execute(
            "INSERT INTO lightrag_doc_status "
            "(workspace, id, content_summary, content_length, status, file_path) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (ws, doc, "요약", 12, "failed", "probe.txt"),
        )
        try:
            assert read_doc_status(conn, workspace=ws, doc_id=doc) == "failed"
            assert read_doc_status(conn, workspace=ws, doc_id="없는-문서") is None
            # 🔒 워크스페이스가 다르면 안 보인다 — 격리가 질의에 실제로 걸렸는가.
            assert read_doc_status(conn, workspace="다른-ws", doc_id=doc) is None
        finally:
            conn.execute(
                "DELETE FROM lightrag_doc_status WHERE workspace = %s AND id = %s", (ws, doc)
            )
