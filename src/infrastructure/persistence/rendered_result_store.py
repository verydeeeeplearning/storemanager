"""RenderedResultStore 포트 구현 (Postgres) — 렌더 판정결과 공유상태 (PLAN_03 T12-F5).

evaluate_manual_check 산출 ManualCheckEvalResult를 run_id+tenant로 영속하고, 사장 후속질문 시
state_query가 재조회한다. 항상 TenantScope를 트랜잭션에 적용해 RLS로 격리한다(cross-tenant 0).
구조화 출력 계약(T3-F5)을 유지하기 위해 jsonb↔ManualCheckEvalResult를 가역 매핑한다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.value_objects.manual_eval import ItemResult

ConnFactory = Callable[[], Connection]


def _to_json(result: ManualCheckEvalResult) -> dict[str, Any]:
    return {
        "check_id": result.check_id,
        "status": result.status,
        "confidence": result.confidence,
        "checklist_results": [
            {"item_id": i.item_id, "done": i.done} for i in result.checklist_results
        ],
        "grader_rounds": result.grader_rounds,
        "escalated": result.escalated,
    }


def _from_json(data: dict[str, Any]) -> ManualCheckEvalResult:
    return ManualCheckEvalResult(
        check_id=data["check_id"],
        status=data["status"],
        confidence=data["confidence"],
        checklist_results=tuple(
            ItemResult(item_id=i["item_id"], done=i["done"]) for i in data["checklist_results"]
        ),
        grader_rounds=data["grader_rounds"],
        escalated=data["escalated"],
    )


class PostgresRenderedResultStore:
    """RenderedResultStore — TenantScope로 RLS 강제. conn_factory는 `app` role 커넥션을 준다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def put(self, *, run_id: str, scope: Any, result: Any) -> None:
        """판정결과를 (tenant, run_id)로 upsert. 동일 run_id 재적재는 갱신(멱등)."""
        payload = _to_json(result)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO rendered_results (tenant_id, run_id, result) "
                "VALUES (%(tenant_id)s, %(run_id)s, %(result)s) "
                "ON CONFLICT (tenant_id, run_id) "
                "DO UPDATE SET result = EXCLUDED.result, updated_at = now()",
                {"tenant_id": scope.tenant_id, "run_id": run_id, "result": Jsonb(payload)},
            )

    def get(self, *, run_id: str, scope: Any) -> Any | None:
        """run_id로 판정결과 재조회(테넌트 스코프). 없으면 None."""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT result FROM rendered_results "
                    "WHERE tenant_id = %(tenant_id)s AND run_id = %(run_id)s",
                    {"tenant_id": scope.tenant_id, "run_id": run_id},
                )
                row = cur.fetchone()
        return _from_json(row["result"]) if row is not None else None
