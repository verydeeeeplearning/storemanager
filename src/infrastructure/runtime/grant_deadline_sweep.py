"""하루 1회 지원사업 마감 점검의 PostgreSQL 어댑터와 `/tick` 점검기 (PLAN_70 Phase 3 D-03).

use case(`notify_deadline.sweep_grant_deadlines`)가 정한 두 포트를 구현한다.

- `PostgresDeadlineCandidates`: 매장별 후보 공고를 읽는다. 테넌트 격리(RLS) 안에서 읽고, 후보는
  목록 화면(`GET /v1/grants/matches`)과 **같은 적격 판정**(`explain_eligibility`)을 쓴다.
  F06 접근 판정(매장 활성 + 결제 활성)을 통과한 매장만 읽는다.
- `PostgresDeadlineAlertLog`: 알림 기록과 점검 표식을 쓴다. 기록 행과 알림 행은 **한 트랜잭션**이다.

## 받는 사람

그 매장의 매장 관리자(`store_manager`)와 테넌트 전체 점주(`owner`, 매장 지정 없음) 또는 그
매장에 지정된 점주다. 직원(`staff`)과 감사(`auditor`), 본사(`hq_admin`)에게는 보내지 않는다.

## 알림 한계

알림은 `notification_deliveries` 행(채널 `app`)으로 착지한다. 외부 채널은 쓰지 않는다. 현재
`run_id` 없는 이 행을 읽는 점주 화면은 없다(브리핑은 `run_id` 가 있는 행만 run 카드에 붙인다).
제목과 본문은 읽는 쪽이 생기면 바로 쓸 수 있게 채워 둔다. 읽는 화면 연결은 PLAN_70 Phase 6.9
범위다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection
from psycopg.rows import dict_row

from src.application.use_cases.notify_deadline import (
    AlertOutcome,
    DeadlineAlert,
    DeadlineCandidate,
    DeadlineSweepResult,
    sweep_grant_deadlines,
)
from src.domain.errors import InvalidValue
from src.domain.services.feature_gate import evaluate_store_feature_access
from src.domain.services.grant_deadline_alert import alert_days_left
from src.domain.services.grant_match import explain_eligibility

# 🔒 목록 화면과 같은 함수를 쓴다. 공고 행을 해석하는 코드가 두 벌이면 한쪽만 고쳐지는 날
#    목록과 알림이 서로 다른 공고를 말한다. 아래 `_grant`, `_source_mode`, 정적 메서드 둘은
#    `api/grants.py` 안에서 목록과 상세가 함께 쓰는 정본이다.
from src.infrastructure.api.grants import (
    PostgresGrantService,
    _domain_confirmation,
    _grant,
    _source_mode,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

TEMPLATE_ID = "grant_deadline:v1"
"""알림 행의 `template_id`. 읽는 쪽이 이 종류의 알림을 가려 낸다."""

_FEATURE = "F06"
_TITLE_LIMIT = 200
_GRANT_TITLE_LIMIT = 300


class PostgresDeadlineCandidates:
    """매장별 후보 공고. 테넌트 하나의 매장과 그 테넌트가 볼 수 있는 공고만 읽는다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def candidates(self, tenant_id: str, *, today: date) -> Sequence[DeadlineCandidate]:
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT s.id::text AS id, s.biz_type, s.region, s.annual_revenue_krw, "
                    "s.employee_count, s.onboarding_state, b.state AS billing_state "
                    "FROM stores s LEFT JOIN billing_subscriptions b ON b.tenant_id=s.tenant_id "
                    "WHERE s.tenant_id=%s ORDER BY s.id",
                    (tenant_id,),
                )
                stores = [dict(row) for row in cur.fetchall()]
                catalog = PostgresGrantService._catalog_rows(cur, tenant_id)
                # 점주의 요건 확인도 목록과 같은 판정에 들어간다(P71-F030 후보 3).
                confirmations = PostgresGrantService._latest_confirmations(cur, tenant_id)

        entitled = [
            store
            for store in stores
            if evaluate_store_feature_access(
                feature=_FEATURE,
                store_onboarding_state=store["onboarding_state"],
                billing_state=store["billing_state"] or "",
            ).allowed
        ]
        found: list[DeadlineCandidate] = []
        for row in catalog:
            # 알림 날이 아닌 공고는 적격 판정까지 갈 필요가 없다.
            if alert_days_left(_apply_end(row), today=today) is None:
                continue
            try:
                _source_mode(row)
                grant = _grant(row)
            except InvalidValue:
                # 공고 하나가 잘못됐다고 모든 매장의 점검을 멈추지 않는다.
                continue
            for store in entitled:
                confirmation = _domain_confirmation(
                    row, confirmations.get((store["id"], str(row["id"])))
                )
                assessment = explain_eligibility(
                    PostgresGrantService._profile(store), grant, confirmation
                )
                if assessment.status == "fail":
                    continue
                found.append(
                    DeadlineCandidate(
                        store_id=store["id"],
                        grant_id=str(row["id"]),
                        title=grant.title,
                        apply_end=grant.apply_end,
                        eligibility=assessment.status,
                    )
                )
        return tuple(found)


def _apply_end(row: dict[str, Any]) -> str | None:
    value = row.get("apply_end")
    return value if isinstance(value, str) else None


class PostgresDeadlineAlertLog:
    """알림 기록, 알림 행, 점검 표식. 모든 쓰기는 테넌트 GUC 아래에서 한다."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        source_publisher: Callable[[Any, str, DeadlineAlert], str] | None = None,
    ) -> None:
        self._connect = conn_factory
        self._source_publisher = source_publisher

    def sweep_done(self, tenant_id: str, *, sweep_date: date) -> bool:
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(
                "SELECT 1 FROM grant_deadline_sweeps WHERE tenant_id=%s AND sweep_date=%s",
                (tenant_id, sweep_date),
            ).fetchone()
        return row is not None

    def mark_sweep_done(self, tenant_id: str, *, sweep_date: date, alerts: int) -> None:
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO grant_deadline_sweeps(tenant_id,sweep_date,alerts) "
                "VALUES (%s,%s,%s) ON CONFLICT (tenant_id,sweep_date) DO NOTHING",
                (tenant_id, sweep_date, alerts),
            )

    def deliver_once(self, tenant_id: str, alert: DeadlineAlert) -> AlertOutcome:
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                recipients = self._recipients(cur, tenant_id, alert.store_id)
                cur.execute(
                    "INSERT INTO grant_deadline_alerts(tenant_id,store_id,grant_id,alert_date,"
                    "days_left,deadline,recipients) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,store_id,grant_id,alert_date) DO NOTHING "
                    "RETURNING 1 AS inserted",
                    (
                        tenant_id,
                        alert.store_id,
                        alert.grant_id,
                        alert.alert_date,
                        alert.days_left,
                        alert.apply_end,
                        len(recipients),
                    ),
                )
                if cur.fetchone() is None:
                    if self._source_publisher is not None:
                        cur.execute(
                            "SELECT deadline,days_left FROM grant_deadline_alerts "
                            "WHERE tenant_id=%s AND store_id=%s AND grant_id=%s AND alert_date=%s",
                            (tenant_id, alert.store_id, alert.grant_id, alert.alert_date),
                        )
                        original = cur.fetchone()
                        if original is not None:
                            self._source_publisher(
                                cur,
                                tenant_id,
                                replace(
                                    alert,
                                    apply_end=original["deadline"],
                                    days_left=original["days_left"],
                                    eligibility="unknown",
                                ),
                            )
                    return AlertOutcome(recorded=False, recipients=0)
                title, body = _message(alert)
                for user_id in recipients:
                    key = (
                        f"grant-deadline:{alert.store_id}:{alert.grant_id}:"
                        f"{alert.alert_date.isoformat()}:{user_id}"
                    )
                    cur.execute(
                        "INSERT INTO notification_deliveries(id,tenant_id,channel,template_id,"
                        "target_ref,idempotency_key,status,title,body) "
                        "VALUES (%s,%s,'app',%s,%s,%s,'delivered',%s,%s) "
                        "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING",
                        (
                            str(uuid5(NAMESPACE_URL, f"storeos:grant-deadline:{tenant_id}:{key}")),
                            tenant_id,
                            TEMPLATE_ID,
                            user_id,
                            key,
                            title,
                            body,
                        ),
                    )
                if self._source_publisher is not None:
                    self._source_publisher(cur, tenant_id, alert)
                return AlertOutcome(recorded=True, recipients=len(recipients))

    @staticmethod
    def _recipients(cur: Any, tenant_id: str, store_id: str) -> list[str]:
        cur.execute(
            "SELECT DISTINCT user_id FROM tenant_memberships "
            "WHERE tenant_id=%s AND status='active' AND ("
            "(role='store_manager' AND store_id=%s) "
            "OR (role='owner' AND (store_id IS NULL OR store_id=%s))) "
            "ORDER BY user_id",
            (tenant_id, store_id, store_id),
        )
        return [str(row["user_id"]) for row in cur.fetchall()]


def _message(alert: DeadlineAlert) -> tuple[str, str]:
    """점주에게 보일 제목과 본문. 자격 확정을 말하지 않는다(T3)."""
    title = f"지원사업 마감 {alert.days_left}일 전"[:_TITLE_LIMIT]
    grant_title = alert.title.strip()[:_GRANT_TITLE_LIMIT]
    body = (
        f"'{grant_title}' 지원사업 신청 마감이 {alert.days_left}일 남았습니다. "
        f"마감일은 {alert.apply_end.isoformat()}입니다."
    )
    if alert.eligibility == "unknown":
        body += " 매장 정보만으로는 조건 충족 여부를 알 수 없습니다. 공고 원문을 확인해 주세요."
    else:
        body += " 신청 자격은 공고 원문에서 직접 확인해 주세요."
    return title, body


class PostgresGrantDeadlineSweeper:
    """`/tick` 이 테넌트마다 부르는 마감 점검기. 하루 1회 규칙은 use case 가 소유한다."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Callable[[], datetime] | None = None,
        source_publisher: Callable[[Any, str, DeadlineAlert], str] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._candidates = PostgresDeadlineCandidates(conn_factory)
        self._log = PostgresDeadlineAlertLog(conn_factory, source_publisher=source_publisher)

    def sweep_tenant(self, tenant_id: str) -> DeadlineSweepResult:
        return sweep_grant_deadlines(
            tenant_id=tenant_id,
            now=self._clock(),
            candidates=self._candidates,
            log=self._log,
        )
