"""`GrantCatalogRevisionPort` PostgreSQL 구현 - 전역 공고를 제자리에서 개정하고 옛 내용을 남긴다.

(P71-F030 후보 2) 한 트랜잭션에서 행을 잠그고, 개정 번호를 기대값과 비교한 뒤, 개정 직전 행 전체를
`grants_catalog_revisions` 에 남기고, 새 내용을 적용하고, 번호를 하나 올린다. 이력이 남지 않았는데
행만 바뀌는 순간이 없다.

**커넥션 팩토리가 권한을 결정한다.** 전역 행(`tenant_id IS NULL`)은 app 롤이 쓸 수 없으므로(RLS) 이
어댑터는 플랫폼 service-role 팩토리로만 조립한다. 어댑터가 스스로 권한을 주장하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.services.grant_revision import CONTENT_KEYS

if TYPE_CHECKING:
    from src.domain.interfaces.ports.grant_catalog_revision import GrantCatalogRevisionPort

ConnFactory = Callable[[], Any]

REVISABLE_COLUMNS: frozenset[str] = frozenset(
    {
        *CONTENT_KEYS,
        "source_url",
        "source_type",
        "trust_level",
        "injection_policy",
        "confidence",
        "ttl_days",
        "extracted_at",
        "deadline",
    }
)
"""개정이 바꿀 수 있는 열.

식별자(`id`, `tenant_id`, `external_id`, `source`)와 개정 번호는 바꿀 수 없다.

열 이름은 SQL 식별자로 들어가므로 이 목록에 없는 이름은 거절한다(식별자 주입 차단)."""


class PostgresGrantCatalogRevisions:
    """`GrantCatalogRevisionPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def apply_revision(
        self,
        *,
        catalog_id: str,
        expected_revision: int,
        changes: dict[str, Any],
        changed_fields: tuple[str, ...],
        revised_at: str,
    ) -> dict[str, Any] | None:
        unknown = sorted(set(changes) - REVISABLE_COLUMNS)
        if unknown:
            raise ValueError(f"개정할 수 없는 열: {unknown}")
        if not changes:
            raise ValueError("개정할 내용이 없다")

        assignments = sql.SQL(", ").join(
            sql.SQL("{col} = {ph}").format(col=sql.Identifier(key), ph=sql.Placeholder(key))
            for key in changes
        )
        update = sql.SQL(
            "UPDATE grants_catalog SET {assignments}, revision = revision + 1, "
            "revised_at = %(__revised_at)s::timestamptz "
            "WHERE id = %(__id)s RETURNING *"
        ).format(assignments=assignments)
        params: dict[str, Any] = {
            key: Jsonb(value) if isinstance(value, dict | list) else value
            for key, value in changes.items()
        }
        params["__revised_at"] = revised_at
        params["__id"] = catalog_id

        with self._connect() as conn, conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT revision, external_id, to_jsonb(g.*) AS snapshot "
                    "FROM grants_catalog g WHERE id = %s AND tenant_id IS NULL FOR UPDATE",
                    (catalog_id,),
                )
                current = cur.fetchone()
                if current is None or current["revision"] != expected_revision:
                    return None
                cur.execute(
                    "INSERT INTO grants_catalog_revisions"
                    "(catalog_id, external_id, revision, snapshot, changed_fields, superseded_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s::timestamptz)",
                    (
                        catalog_id,
                        current["external_id"],
                        current["revision"],
                        Jsonb(current["snapshot"]),
                        Jsonb(list(changed_fields)),
                        revised_at,
                    ),
                )
                cur.execute(update, params)
                updated = cur.fetchone()
        return None if updated is None else dict(updated)


if TYPE_CHECKING:

    def _conforms(adapter: PostgresGrantCatalogRevisions) -> GrantCatalogRevisionPort:
        """mypy 가 어댑터가 포트를 만족하는지 증명한다."""
        return adapter
