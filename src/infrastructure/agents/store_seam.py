"""도너 `BaseStore`를 Store OS 테넌시 계약에 결속하는 접합부.

PLAN: PLAN_45 Phase 5 · 마이그레이션 `0072_agent_store.sql`

**왜 필요했나.** 도너는 관측·원장·프로필·감사·검색캐시를 전부 LangGraph `BaseStore`에
담는다. 도너의 Postgres 구현은 착지시키지 않았다 — 도너 전 트리에 `tenant_id`가 없어
격리가 `store_id` 앱 레벨 namespace뿐이기 때문이다(PLAN_45 §2.6).

그 결과 `build_container()`가 인자 없이 불려 **`InMemoryStore()`로 떨어져 있었다**
(실측 2026-08-15). 매 tick 저장소가 비고 원장이 증발한다 — MON-03 지시의 "이미 처분한
건인지 확인해 중복 알림을 내지 마십시오"가 구조적으로 성립할 수 없었다.

**격리는 namespace가 아니라 RLS가 한다.** 도너 `('shared',)`는 *매장* 무관 공용이지만
*테넌트* 무관이 아니다. 그 구분을 앱 코드에 맡기면 한 번의 실수가 크로스테넌트 유출이
된다. 그래서 `tenant_id`를 PK와 RLS 정책에 넣고, 이 어댑터는 **스코프를 들고 다닌다** —
namespace 문자열을 어떻게 조립하든 DB가 마지막 방어선이다.

`BaseStore`의 추상 메서드는 `batch`/`abatch` 둘뿐이고 `get`/`put`/`search`/`delete`/
`list_namespaces`는 그 위에서 파생된다. 그래서 여기서는 `batch`만 제대로 구현한다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from langgraph.store.base import (
    BaseStore,
    GetOp,
    Item,
    ListNamespacesOp,
    Op,
    PutOp,
    SearchItem,
    SearchOp,
)
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_MAX_NAMESPACE_DEPTH = 8
"""`0072`의 CHECK와 같은 값. 넘으면 DB가 거부하므로 여기서 먼저 말이 되는 오류를 낸다."""


class TenantStoreViolation(ValueError):
    """namespace/key가 저장소 계약을 벗어났다 — DB에 닿기 전에 막는다."""


def _validated_namespace(namespace: Sequence[str]) -> list[str]:
    parts = list(namespace)
    if not 1 <= len(parts) <= _MAX_NAMESPACE_DEPTH:
        raise TenantStoreViolation(
            f"namespace depth must be 1..{_MAX_NAMESPACE_DEPTH}, got {len(parts)}"
        )
    for part in parts:
        if not isinstance(part, str) or not part:
            raise TenantStoreViolation("namespace parts must be non-empty strings")
    return parts


def _validated_key(key: str) -> str:
    if not isinstance(key, str) or not key.strip() or len(key) > 400:
        raise TenantStoreViolation("store key must be a bounded non-empty string")
    return key


class PostgresTenantStore(BaseStore):
    """테넌트 스코프 `BaseStore`. 모든 연산이 RLS 아래에서 일어난다.

    한 run(=한 테넌트)당 하나 만든다 — 스코프가 인스턴스에 묶여 있어야 호출자가
    namespace로 테넌트를 넘나들 수 없다.
    """

    __slots__ = ("_connect", "_scope")

    def __init__(self, conn_factory: Callable[[], Any], *, scope: Any) -> None:
        self._connect = conn_factory
        self._scope = scope

    # ── BaseStore 계약 ──────────────────────────────────────────────────────

    def batch(self, ops: Iterable[Op]) -> list[Any]:
        results: list[Any] = []
        with self._connect() as conn, conn.transaction():
            self._scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                for op in ops:
                    results.append(self._apply(cur, op))
        return results

    async def abatch(self, ops: Iterable[Op]) -> list[Any]:
        """동기 구현을 스레드로 넘긴다.

        도너 미들웨어 6종이 async라 async 경로가 실제로 쓰인다. psycopg 동기 커넥션을
        이벤트 루프에서 직접 돌리면 루프를 막으므로 `to_thread`로 내보낸다.
        """
        return await asyncio.to_thread(self.batch, list(ops))

    # ── 연산별 ─────────────────────────────────────────────────────────────

    def _apply(self, cur: Any, op: Op) -> Any:
        if isinstance(op, GetOp):
            return self._get(cur, op)
        if isinstance(op, PutOp):
            return self._put(cur, op)
        if isinstance(op, SearchOp):
            return self._search(cur, op)
        if isinstance(op, ListNamespacesOp):
            return self._list_namespaces(cur, op)
        raise TenantStoreViolation(f"unsupported store op {type(op).__name__}")

    def _get(self, cur: Any, op: GetOp) -> Item | None:
        namespace = _validated_namespace(op.namespace)
        cur.execute(
            "SELECT value, created_at, updated_at FROM agent_store "
            "WHERE tenant_id=%s AND namespace=%s AND key=%s",
            (self._scope.tenant_id, namespace, _validated_key(op.key)),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return Item(
            value=row["value"],
            key=op.key,
            namespace=tuple(namespace),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _put(self, cur: Any, op: PutOp) -> None:
        namespace = _validated_namespace(op.namespace)
        key = _validated_key(op.key)
        if op.value is None:
            # LangGraph 규약: value=None 은 삭제다.
            cur.execute(
                "DELETE FROM agent_store WHERE tenant_id=%s AND namespace=%s AND key=%s",
                (self._scope.tenant_id, namespace, key),
            )
            return
        if not isinstance(op.value, dict):
            raise TenantStoreViolation("store value must be a JSON object")
        cur.execute(
            "INSERT INTO agent_store(tenant_id, namespace, key, value) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id, namespace, key) "
            "DO UPDATE SET value=EXCLUDED.value, updated_at=now()",
            (self._scope.tenant_id, namespace, key, Jsonb(op.value)),
        )

    def _search(self, cur: Any, op: SearchOp) -> list[SearchItem]:
        prefix = _validated_namespace(op.namespace_prefix)
        # prefix 매치는 더 깊은 namespace를 포함한다(LangGraph 계약).
        sql = (
            "SELECT namespace, key, value, created_at, updated_at FROM agent_store "
            "WHERE tenant_id=%s AND namespace[1:%s] = %s"
        )
        params: list[Any] = [self._scope.tenant_id, len(prefix), prefix]
        for field, expected in (op.filter or {}).items():
            sql += " AND value -> %s = %s"
            params.extend([field, Jsonb(expected)])
        sql += " ORDER BY namespace, key LIMIT %s OFFSET %s"
        params.extend([op.limit, op.offset])
        cur.execute(sql, params)
        return [
            SearchItem(
                namespace=tuple(row["namespace"]),
                key=row["key"],
                value=row["value"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in cur.fetchall()
        ]

    def _list_namespaces(self, cur: Any, op: ListNamespacesOp) -> list[tuple[str, ...]]:
        sql = "SELECT DISTINCT namespace FROM agent_store WHERE tenant_id=%s"
        params: list[Any] = [self._scope.tenant_id]
        for condition in op.match_conditions or ():
            path = [part for part in condition.path if part != "*"]
            if not path:
                continue
            if condition.match_type == "prefix":
                sql += " AND namespace[1:%s] = %s"
                params.extend([len(path), path])
            elif condition.match_type == "suffix":
                sql += " AND namespace[cardinality(namespace) - %s + 1:] = %s"
                params.extend([len(path), path])
        if op.max_depth is not None:
            sql += " AND cardinality(namespace) <= %s"
            params.append(op.max_depth)
        sql += " ORDER BY namespace LIMIT %s OFFSET %s"
        params.extend([op.limit, op.offset])
        cur.execute(sql, params)
        return [tuple(row["namespace"]) for row in cur.fetchall()]
