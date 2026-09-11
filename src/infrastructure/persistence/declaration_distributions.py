"""배포 이력·도달, 그리고 재승인 대기 어댑터 (PLAN_61 Phase 7).

## 🔒 수렴은 `ON CONFLICT` 가 아니라 **id 에서** 나온다

세 표 모두 `REVOKE UPDATE` 이거나 열 하나만 연다(`0105`). 그러니 재실행은 *"안 쓴다"*
로만 수렴할 수 있고, 그러려면 id 가 값에서 파생돼야 한다 — `distribution_id` 는 use
case 가, `review_id` 는 `revision_impact` 가 만든다. 랜덤 id 면 같은 배포를 두 번 눌러도
**행이 둘**이 되고, 그때 *"몇 번 내렸나"* 가 증거가 아니게 된다.

## ⚠️ 배포는 한 트랜잭션이다

배포 행과 대상 행이 갈라지면 *"내렸는데 수신인이 없다"* 가 생긴다. 그 상태는 화면에서
**정상적인 빈 목록**과 똑같이 보인다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from psycopg import Connection, Cursor
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

if TYPE_CHECKING:
    from src.domain.services.revision_impact import StandardRevisionReview

ConnFactory = Callable[[], Connection]

_KNOWN_TARGETS = "SELECT id::text FROM stores WHERE tenant_id = %s AND id::text = ANY(%s)"

_INSERT_DISTRIBUTION = (
    "INSERT INTO declaration_distributions("
    "tenant_id, distribution_id, template_id, template_version, "
    "effective_from, in_flight_policy, distributed_by, notification_store_ids) "
    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s::uuid[]) "
    "ON CONFLICT (tenant_id, distribution_id) DO NOTHING"
)

_INSERT_TARGET = (
    "INSERT INTO declaration_distribution_targets(tenant_id, distribution_id, store_id) "
    "VALUES (%s,%s,%s) "
    "ON CONFLICT (tenant_id, distribution_id, store_id) DO NOTHING"
)

#: 🔴 **한 번만 찍는다.** 두 번째 도달 확인이 시각을 덮으면 *"처음 언제 닿았나"* 가
#:    사라지는데, 분쟁에서 필요한 것은 정확히 그 첫 시각이다.
_MARK_REACHED = (
    "UPDATE declaration_distribution_targets SET reached_at = %s "
    "WHERE tenant_id = %s AND distribution_id = %s AND store_id = %s AND reached_at IS NULL"
)

_INSERT_REVIEW = (
    "INSERT INTO standard_revision_reviews("
    "tenant_id, review_id, template_id, template_version, item_id, "
    "doc_id, page_idx, old_excerpt_hash, new_excerpt_hash) "
    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
    "ON CONFLICT (tenant_id, template_id, template_version, item_id, doc_id, page_idx, "
    "new_excerpt_hash) "
    "DO NOTHING "
    "RETURNING review_id::text"
)


class PostgresDeclarationDistributions:
    """`DeclarationDistributionPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def known_targets(self, *, tenant_id: str, store_ids: Sequence[str]) -> tuple[str, ...]:
        if not store_ids:
            return ()
        with self._connect() as conn, conn.cursor() as cur:
            # ⚠️ `id::text = ANY(text[])` 로 묻는다. uuid 컬럼에 문자열 배열을 그대로
            #    비교시키면 psycopg 가 `text[]` 로 보내 **타입 오류**가 난다.
            cur.execute(_KNOWN_TARGETS, (tenant_id, list(store_ids)))
            return tuple(row[0] for row in cur.fetchall())

    def record(
        self,
        *,
        tenant_id: str,
        distribution_id: str,
        template_id: str,
        template_version: int,
        effective_from: datetime,
        in_flight_policy: str,
        distributed_by: str,
        target_store_ids: Sequence[str],
    ) -> None:
        targets = sorted({str(UUID(store_id)) for store_id in target_store_ids})
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            # Legacy plant() and record() calls may use separate transactions.
            # Lock before re-reading: no new child can slip between this digest
            # verification and the immutable distribution header.
            cur.execute(
                "SELECT app.lock_declaration_content(%s,%s,%s)",
                (tenant_id, template_id, template_version),
            )
            plan = PostgresWorkPlanRepository.find_pinned_in_transaction(
                cur,
                tenant_id=tenant_id,
                declaration_ref=f"template:{template_id}@{template_version}",
            )
            cur.execute(
                "SELECT content_sha256,effective_from FROM operation_templates "
                "WHERE tenant_id=%s AND template_id=%s AND version=%s",
                (tenant_id, template_id, template_version),
            )
            parent = cur.fetchone()
            if (
                plan is None
                or parent is None
                or plan.content_sha256 != parent["content_sha256"]
                or plan.effective_from != effective_from
                or parent["effective_from"] != effective_from
            ):
                raise InvalidValue(
                    "locked declaration differs from its pinned digest or effective time"
                )
            cur.execute(
                _INSERT_DISTRIBUTION,
                (
                    tenant_id,
                    distribution_id,
                    template_id,
                    template_version,
                    effective_from,
                    in_flight_policy,
                    distributed_by,
                    targets,
                ),
            )
            cur.execute(
                "SELECT template_id::text,template_version,effective_from,in_flight_policy,"
                "distributed_by,notification_store_ids::text[] FROM declaration_distributions "
                "WHERE tenant_id=%s AND distribution_id=%s",
                (tenant_id, distribution_id),
            )
            if cur.fetchone() != {
                "template_id": str(UUID(template_id)),
                "template_version": template_version,
                "effective_from": effective_from,
                "in_flight_policy": in_flight_policy,
                "distributed_by": distributed_by,
                "notification_store_ids": targets,
            }:
                raise InvalidValue("distribution identity already belongs to another event")
            for store_id in targets:
                cur.execute(_INSERT_TARGET, (tenant_id, distribution_id, store_id))

    def mark_reached(
        self,
        *,
        tenant_id: str,
        distribution_id: str,
        store_id: str,
        at: datetime,
        cursor: Cursor[Any] | None = None,
    ) -> None:
        # HQ02 receipt insertion and the legacy reached projection commit together.
        # The public port remains compatible; cursor is infrastructure composition.
        if cursor is not None:
            cursor.execute(_MARK_REACHED, (at, tenant_id, distribution_id, store_id))
            return
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(_MARK_REACHED, (at, tenant_id, distribution_id, store_id))


class PostgresStandardRevisionReviews:
    """`StandardRevisionReviewPort` 구현.

    🔒 **갈라 둔 것이 설계다.** 배포는 본사가 누르는 행위고 재승인 대기는 문서 인입이
    만드는 것이다 — 한 어댑터로 묶으면 인입 Job 이 배포 이력을 쓸 권한을 함께 얻는다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def open_reviews(self, reviews: Sequence[StandardRevisionReview]) -> tuple[str, ...]:
        if not reviews:
            return ()
        opened: list[str] = []
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            for review in reviews:
                cur.execute(
                    _INSERT_REVIEW,
                    (
                        review.tenant_id,
                        review.review_id,
                        review.template_id,
                        review.template_version,
                        review.item_id,
                        review.doc_id,
                        review.page_idx,
                        review.old_excerpt_hash,
                        review.new_excerpt_hash,
                    ),
                )
                row = cur.fetchone()
                # 🔒 `RETURNING` 은 **실제로 쓴 행만** 준다 — 수렴하면 `None` 이다.
                #    "몇 건 열렸나" 를 재실행마다 같은 수로 보고하면 그것이 소음이 된다.
                if row is not None:
                    opened.append(row[0])
        return tuple(opened)
