"""LangGraph checkpointer 조립 — Postgres 영속 durable HITL (PLAN_27 A.11·PLAN_34 §3.6).

graph_driver의 기본 InMemorySaver(프로세스 내)는 tick 경계를 넘으면 graph-level HITL 상태가
휘발한다. `build_graph_checkpointer(dsn)`는 langgraph PostgresSaver(session-mode 직결)를 조립해
interrupt 상태를 Postgres에 영속시키고, 새 프로세스/인스턴스가 thread_id로 재적재해 resume하게 한다.

degrade 정책(감사 F-B — fail-loud + 운영 fail-closed):
  · dsn 미설정(개발/CI) → InMemorySaver(조용히, 정상 경로).
  · dsn 설정됐는데 조립 실패 → **항상 로그로 표면화**(silent degrade 금지). 같은 repo의
    ingest_corpus/_postgres_reachable과 일관된 가시화.
  · 운영(STOREOS_REQUIRE_DURABLE=1)에서 dsn 조립 실패 → **fail-fast(raise)** 로 거짓 GREEN을
    차단(durable HITL이 조용히 InMemory로 강등돼 승인 대기 run이 유실되는 것을 막는다).
  · ImportError(드라이버/패키지 부재=개발 환경)와 운영 연결 실패를 구분 처리.
  · setup() 실패 시에도 열린 커넥션을 닫아 누수 방지(감사 tests-4).

시크릿/외부 의존은 composition root에서만 주입 — 본 모듈 import는 infrastructure 한정
(domain/app 무참조).

⚠️ Phase 1 로컬은 단일 영속 커넥션(autocommit) 1개로 순차 tick을 처리한다. 운영 pool/직결 분리는
PLAN_34 §3.6에서 확정한다.
"""

from __future__ import annotations

import logging
import os
from typing import Any

_log = logging.getLogger(__name__)


def _require_durable_default() -> bool:
    return (
        os.environ.get("STOREOS_REQUIRE_DURABLE", "").lower() in {"1", "true", "on"}
        or os.environ.get("APP_ENV") == "prod"
    )


def _run_setup_default() -> bool:
    # setup()은 배포 1회만(콜드스타트 DDL 경합 방지, 감사 docs-core-9 · langgraph-persistence).
    return os.environ.get("STOREOS_RUN_CHECKPOINTER_SETUP", "").lower() in {"1", "true", "on"}


_CHECKPOINT_TABLES = ("checkpoints", "checkpoint_writes", "checkpoint_blobs")


def checkpoint_schema_ready(conn: Any) -> bool:
    """Return True only when the LangGraph PostgresSaver schema is query-ready.

    Readiness must not run `PostgresSaver.setup()`: setup is a deploy step. This
    probe proves the tables already exist and can be read by the configured
    connection, preventing a false green from merely constructing PostgresSaver.
    """
    rows = conn.execute(
        "SELECT to_regclass(%s), to_regclass(%s), to_regclass(%s)",
        _CHECKPOINT_TABLES,
    ).fetchone()
    if rows is None:
        return False
    values = rows.values() if isinstance(rows, dict) else rows
    if any(value is None for value in values):
        return False
    for table in _CHECKPOINT_TABLES:
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1")
    return True


def build_graph_checkpointer(
    dsn: str | None,
    *,
    require_durable: bool | None = None,
    run_setup: bool | None = None,
) -> Any:
    """Postgres 영속 checkpointer 조립. 실패 시 로그+(운영)fail-fast 또는 InMemory degrade.

    반환값은 langgraph BaseCheckpointSaver(InMemorySaver 또는 PostgresSaver). PostgresSaver는
    전용 psycopg 커넥션(autocommit·dict_row)을 소유하며 수명 동안 열려 있다.
    require_durable 미지정 시 STOREOS_REQUIRE_DURABLE env로 판별(테스트는 명시 주입).
    `run_setup`은 setup()(체크포인트 테이블 DDL) 실행 여부 — 미지정 시
    STOREOS_RUN_CHECKPOINTER_SETUP env로 판별한다. **평시 콜드스타트는 setup을 안 돌리고**
    (idempotent라도 DDL 경합 방지), 배포 step(flag=1)/명시 인자일 때만 돌린다.
    """
    from langgraph.checkpoint.memory import InMemorySaver

    if not dsn:
        return InMemorySaver()  # 개발/CI — durable 불요(조용히)

    strict = _require_durable_default() if require_durable is None else require_durable

    try:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
    except ImportError as exc:
        # 드라이버/패키지 부재(개발/CI). 운영에서 durable 요구면 숨기지 않고 전파.
        if strict:
            _log.error("durable checkpointer 패키지 부재 — fail-fast(REQUIRE_DURABLE): %s", exc)
            raise
        _log.warning("durable checkpointer 패키지 부재 → InMemory degrade: %s", exc)
        return InMemorySaver()

    conn = None
    try:
        # PostgresSaver 권장 커넥션 kwargs: autocommit + prepared statement 비활성 + dict_row.
        conn = psycopg.connect(
            dsn,
            autocommit=True,
            connect_timeout=2,
            prepare_threshold=None,
            row_factory=dict_row,
        )
        saver = PostgresSaver(conn)
        do_setup = _run_setup_default() if run_setup is None else run_setup
        if do_setup:
            # checkpoints/checkpoint_writes/checkpoint_blobs 마이그레이션(idempotent) — 배포 1회.
            saver.setup()
        return saver
    except Exception as exc:
        # 연결·setup 실패. 커넥션 누수 방지 후 정책에 따라 fail-fast 또는 가시적 degrade.
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — close 실패는 부차적, 원예외 우선
                pass
        if strict:
            _log.error(
                "Postgres checkpointer 조립 실패 — fail-fast(REQUIRE_DURABLE), "
                "durable HITL 보장 불가: %s",
                exc,
            )
            raise
        _log.warning(
            "Postgres checkpointer 조립 실패 → InMemory degrade(크로스-tick durable HITL 손실): %s",
            exc,
        )
        return InMemorySaver()
