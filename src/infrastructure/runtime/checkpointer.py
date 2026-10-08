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
import uuid
from collections.abc import Mapping
from typing import Any

from src.infrastructure.app_env import is_prod

_log = logging.getLogger(__name__)


def _require_durable_default() -> bool:
    return os.environ.get("STOREOS_REQUIRE_DURABLE", "").lower() in {"1", "true", "on"} or is_prod()


def _run_setup_default() -> bool:
    # setup()은 배포 1회만(콜드스타트 DDL 경합 방지, 감사 docs-core-9 · langgraph-persistence).
    # 서빙 프로세스는 이 값이 켜진 채 기동하지 못한다(`reject_setup_flag_in_serving_process`).
    # DDL은 `scripts/db/setup_storeos_checkpointer.py` 가 admin DSN 으로 직접 실행한다.
    return os.environ.get("STOREOS_RUN_CHECKPOINTER_SETUP", "").lower() in {"1", "true", "on"}


def reject_setup_flag_in_serving_process() -> None:
    """서빙 프로세스는 `STOREOS_RUN_CHECKPOINTER_SETUP` 이 켜져 있으면 기동을 거부한다 (D-33).

    체크포인트 DDL 과 테넌트 결속 연결은 함께 쓸 수 없다(`build_graph_checkpointer` 가
    둘을 한 호출에서 받으면 `ValueError`). 서빙 프로세스의 체크포인터는 모두 테넌트에
    결속되므로, 이 값이 켜지면 첫 run 을 처리할 때 비로소 `ValueError` 가 난다.
    무시하면 운영자는 DDL 이 실행됐다고 믿게 되므로, 값을 조용히 무시하지 않고 기동 단계에서
    거부한다(`manager_staged_admission` 과 같은 방침).
    """
    if _run_setup_default():
        raise RuntimeError(
            "STOREOS_RUN_CHECKPOINTER_SETUP must be unset or 0 in a serving process; "
            "checkpoint DDL runs only through scripts/db/setup_storeos_checkpointer.py "
            "with an admin DSN"
        )


_CHECKPOINT_TABLES = ("checkpoints", "checkpoint_writes", "checkpoint_blobs")


class CheckpointSecurityError(RuntimeError):
    """Checkpoint persistence is not enforcing the requested tenant boundary."""


def _canonical_tenant_id(tenant_id: str) -> str:
    try:
        return str(uuid.UUID(tenant_id))
    except (AttributeError, ValueError) as exc:
        raise ValueError("checkpoint tenant_id must be a UUID") from exc


def _connection_role(conn: Any) -> tuple[str, bool, bool]:
    row = conn.execute(
        """
        SELECT rolname, rolsuper, rolbypassrls
        FROM pg_roles
        WHERE rolname = current_user
        """
    ).fetchone()
    if row is None:
        raise CheckpointSecurityError("checkpoint database role could not be resolved")
    if isinstance(row, Mapping):
        return str(row["rolname"]), bool(row["rolsuper"]), bool(row["rolbypassrls"])
    return str(row[0]), bool(row[1]), bool(row[2])


def _bind_checkpoint_tenant(conn: Any, tenant_id: str) -> None:
    role, is_superuser, bypasses_rls = _connection_role(conn)
    if is_superuser or bypasses_rls:
        raise PermissionError(
            f"checkpoint tenant binding refuses superuser/BYPASSRLS role {role!r}"
        )
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant_id,))


def install_checkpoint_rls(conn: Any) -> None:
    """Install checkpoint RLS after ``PostgresSaver.setup()`` using an admin connection."""
    # The existing setup unit test uses a minimal connection double. A real
    # psycopg connection always exposes execute().
    if not hasattr(conn, "execute"):
        return
    conn.execute("SELECT public.storeos_install_checkpoint_rls()")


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
    policy_row = conn.execute(
        """
        SELECT (
          count(DISTINCT c.relname) = %s
          AND bool_and(c.relrowsecurity AND c.relforcerowsecurity)
          AND bool_and(has_table_privilege('app', c.oid, 'SELECT'))
          AND bool_and(has_table_privilege('app', c.oid, 'INSERT'))
          AND bool_and(has_table_privilege('app', c.oid, 'UPDATE'))
          AND bool_and(has_table_privilege('app', c.oid, 'DELETE'))
          AND EXISTS (
            SELECT 1 FROM pg_roles
            WHERE rolname = 'app' AND NOT rolsuper AND NOT rolbypassrls
          )
        ) AS ready
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_policies p
          ON p.schemaname = n.nspname AND p.tablename = c.relname
        WHERE n.nspname = 'public'
          AND c.relname = ANY(%s)
          AND p.policyname = 'storeos_checkpoint_tenant_isolation'
          AND p.qual LIKE '%%storeos_checkpoint_thread_tenant%%'
          AND p.qual LIKE '%%storeos_checkpoint_current_tenant%%'
          AND p.with_check LIKE '%%storeos_checkpoint_thread_tenant%%'
          AND p.with_check LIKE '%%storeos_checkpoint_current_tenant%%'
        """,
        (len(_CHECKPOINT_TABLES), list(_CHECKPOINT_TABLES)),
    ).fetchone()
    if policy_row is None:
        return False
    ready = policy_row["ready"] if isinstance(policy_row, Mapping) else policy_row[0]
    return bool(ready)


def build_graph_checkpointer(
    dsn: str | None,
    *,
    require_durable: bool | None = None,
    run_setup: bool | None = None,
    tenant_id: str | None = None,
) -> Any:
    """Postgres 영속 checkpointer 조립. 실패 시 로그+(운영)fail-fast 또는 InMemory degrade.

    반환값은 langgraph BaseCheckpointSaver(InMemorySaver 또는 PostgresSaver). PostgresSaver는
    전용 psycopg 커넥션(autocommit·dict_row)을 소유하며 수명 동안 열려 있다.
    require_durable 미지정 시 STOREOS_REQUIRE_DURABLE env로 판별(테스트는 명시 주입).
    `run_setup`은 setup()(체크포인트 테이블 DDL) 실행 여부 — 미지정 시
    STOREOS_RUN_CHECKPOINTER_SETUP env로 판별한다. **평시 콜드스타트는 setup을 안 돌리고**
    (idempotent라도 DDL 경합 방지), flag=1 또는 명시 인자일 때만 돌린다. 서빙 프로세스는
    flag=1 로 기동할 수 없고(`reject_setup_flag_in_serving_process`), 운영 DDL 은
    `scripts/db/setup_storeos_checkpointer.py` 가 admin DSN 으로 직접 실행한다.
    """
    from langgraph.checkpoint.memory import InMemorySaver

    strict = _require_durable_default() if require_durable is None else require_durable
    do_setup = _run_setup_default() if run_setup is None else run_setup
    canonical_tenant = _canonical_tenant_id(tenant_id) if tenant_id is not None else None

    if do_setup and canonical_tenant is not None:
        raise ValueError("checkpointer setup and tenant-bound runtime connections must be separate")

    if not dsn:
        if strict or do_setup or canonical_tenant is not None:
            raise RuntimeError("durable checkpointer requires a PostgreSQL DSN")
        return InMemorySaver()  # 개발/CI — durable 불요(조용히)

    try:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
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
        saver = PostgresSaver(
            conn,
            serde=JsonPlusSerializer(allowed_msgpack_modules=None),
        )
        if do_setup:
            # checkpoints/checkpoint_writes/checkpoint_blobs 마이그레이션(idempotent) — 배포 1회.
            saver.setup()
            install_checkpoint_rls(conn)
        if canonical_tenant is not None:
            _bind_checkpoint_tenant(conn, canonical_tenant)
        return saver
    except Exception as exc:
        # 연결·setup 실패. 커넥션 누수 방지 후 정책에 따라 fail-fast 또는 가시적 degrade.
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — close 실패는 부차적, 원예외 우선
                pass
        if strict or do_setup or canonical_tenant is not None:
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
