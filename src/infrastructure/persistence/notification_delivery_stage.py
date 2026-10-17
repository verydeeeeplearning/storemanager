"""알림 전달 단계 기록기 (P71-F014).

단계 어휘와 판정은 `src/domain/value_objects/delivery_stage.py` 가 소유한다. 이 모듈은
`notification_deliveries` 의 단계 시각 컬럼을 기록한다.

- 앱 게시 시각은 DB 트리거가 찍으므로 여기서 기록하지 않는다.
- 이미 기록한 시각은 바꾸지 않는다(`COALESCE`). 같은 단계를 다시 기록해도 첫 시각이 남는다.
- 열람은 수신자 본인(`target_ref`)의 것만 받는다. 열람은 도달을 함께 확인한다.
- 결과 불명은 도달이 확인되지 않은 행에만 기록하고, 도달이 확인되면 지운다.
- 반환값은 '이 행이 그 단계를 기록할 수 있는 상태였는가'다. 상태가 맞지 않으면 False 다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from psycopg import Connection

from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import (
    DeliveryEvidence,
    DeliveryStage,
    resolve_delivery_stage,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

_IN_APP_CHANNELS = ("app", "web", "magiclink")
_SENT = "(published_at IS NOT NULL OR accepted_at IS NOT NULL)"
_EVIDENCE_COLUMNS = ("published_at", "accepted_at", "reached_at", "read_at", "unknown_since")


def delivery_stage_from_row(row: Mapping[str, Any], *, prefix: str = "") -> DeliveryStage:
    """조회 행의 증거 시각에서 전달 단계를 구한다.

    증거가 서로 모순되면 도달이나 열람으로 올리지 않고 결과 불명으로 둔다. DB 제약이 모순된
    조합을 막으므로 이 분기는 정상 운영에서 실행되지 않고, 막지 못한 경우에도 점주 화면이
    확인되지 않은 도달을 말하지 않게 한다.
    """
    try:
        return resolve_delivery_stage(
            DeliveryEvidence(**{name: row.get(f"{prefix}{name}") for name in _EVIDENCE_COLUMNS})
        )
    except InvalidValue:
        return DeliveryStage.UNKNOWN


class PostgresDeliveryStageRecorder:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def record(
        self,
        scope: GucTenantScope,
        *,
        delivery_id: str,
        stage: DeliveryStage,
        at: datetime,
        recipient_ref: str | None = None,
    ) -> bool:
        if at.tzinfo is None or at.utcoffset() is None:
            raise InvalidValue("stage time must be timezone-aware")
        sql, params = self._statement(
            scope, delivery_id=delivery_id, stage=stage, at=at, recipient_ref=recipient_ref
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            cur = conn.execute(sql, params)
            return int(cur.rowcount) > 0

    @staticmethod
    def _statement(
        scope: GucTenantScope,
        *,
        delivery_id: str,
        stage: DeliveryStage,
        at: datetime,
        recipient_ref: str | None,
    ) -> tuple[str, tuple[Any, ...]]:
        where = "WHERE tenant_id=%s AND id=%s"
        base = (scope.tenant_id, delivery_id)
        if stage is DeliveryStage.READ:
            if not recipient_ref or not recipient_ref.strip():
                raise InvalidValue("read must name the recipient")
            return (
                "UPDATE notification_deliveries SET read_at=COALESCE(read_at,%s),"
                "reached_at=COALESCE(reached_at,%s),unknown_since=NULL "
                f"{where} AND target_ref=%s AND {_SENT}",
                (at, at, *base, recipient_ref),
            )
        if stage is DeliveryStage.REACHED:
            return (
                "UPDATE notification_deliveries SET reached_at=COALESCE(reached_at,%s),"
                f"unknown_since=NULL {where} AND {_SENT}",
                (at, *base),
            )
        if stage is DeliveryStage.PROVIDER_ACCEPTED:
            return (
                "UPDATE notification_deliveries SET accepted_at=COALESCE(accepted_at,%s) "
                f"{where} AND channel<>ALL(%s::text[])",
                (at, *base, list(_IN_APP_CHANNELS)),
            )
        if stage is DeliveryStage.UNKNOWN:
            return (
                "UPDATE notification_deliveries SET unknown_since=COALESCE(unknown_since,%s) "
                f"{where} AND reached_at IS NULL AND {_SENT}",
                (at, *base),
            )
        raise InvalidValue(
            f"{stage.value} is not recorded by callers: preparation is the row itself "
            "and app publication is stamped by the database"
        )


__all__ = ["PostgresDeliveryStageRecorder", "delivery_stage_from_row"]
