"""LangGraph checkpointer 조립 — Postgres 영속 durable HITL (PLAN_27 A.11·PLAN_34 §3.6).

graph_driver의 기본 InMemorySaver(프로세스 내)는 tick 경계를 넘으면 graph-level HITL 상태가
휘발한다. `build_graph_checkpointer(dsn)`는 langgraph PostgresSaver(session-mode 직결)를 조립해
interrupt 상태를 Postgres에 영속시키고, 새 프로세스/인스턴스가 thread_id로 재적재해 resume하게 한다.

degrade-safe: dsn 미설정이거나 연결 불가(개발/CI)면 InMemorySaver로 폴백한다(크래시 0). 시크릿/외부
의존은 composition root에서만 주입 — 본 모듈 import는 infrastructure 한정(domain/app 무참조).

⚠️ Phase 1 로컬은 단일 영속 커넥션(autocommit) 1개로 순차 tick을 처리한다. 운영 pool/직결 분리는
PLAN_34 §3.6에서 확정한다.
"""

from __future__ import annotations

from typing import Any


def build_graph_checkpointer(dsn: str | None) -> Any:
    """Postgres 영속 checkpointer 조립. 실패/미설정 시 InMemorySaver로 degrade.

    반환값은 langgraph BaseCheckpointSaver(InMemorySaver 또는 PostgresSaver). PostgresSaver는
    전용 psycopg 커넥션(autocommit·dict_row)을 소유하며 수명 동안 열려 있다. setup()은 idempotent.
    """
    from langgraph.checkpoint.memory import InMemorySaver

    if not dsn:
        return InMemorySaver()

    try:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row

        # PostgresSaver 권장 커넥션 kwargs: autocommit + prepared statement 비활성 + dict_row.
        conn = psycopg.connect(dsn, autocommit=True, prepare_threshold=None, row_factory=dict_row)
        saver = PostgresSaver(conn)
        saver.setup()  # checkpoints/checkpoint_writes/checkpoint_blobs 마이그레이션(idempotent)
        return saver
    except Exception:
        # 연결 불가(DB 미가용)·드라이버 부재 등 — 개발/CI에서 graceful degrade.
        return InMemorySaver()
