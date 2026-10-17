"""그림자 기록 읽기 포트의 PG 구현 (P71-DSHADOW).

`audit_log`에서 `action = 'model_gateway.decision.shadow'` 행을 한 테넌트, 한 시간 범위로 읽어 같은
값끼리 묶은 건수만 돌려줍니다. 묶음 키에는 소비자, 기간 시작 날짜, Decision 판단, 기존 판단,
일치 표시, 확률 구간뿐이고 요청 식별자, 행위자, 실행 식별자는 SELECT하지 않습니다.

## 테넌트 범위는 두 겹입니다

트랜잭션 로컬 GUC(`GucTenantScope`)로 RLS를 걸고, 질의에도 `tenant_id = %s`를 명시합니다. 서비스
권한 연결처럼 RLS를 건너뛰는 연결로 불러도 다른 테넌트의 행은 세지 않습니다.

## 확률 구간 계산은 DB가 합니다

`diff_ref`의 `shadow_probability`는 문자열입니다. 숫자 모양이고 0 이상 1 이하일 때만 구간 번호
(`floor(p * bins)`, 1.0은 마지막 구간)를 정하고, 비었거나 읽을 수 없거나 범위 밖이면 구간
없음(`NULL`) 으로 둡니다. 읽을 수 없는 한 행 때문에 보고 전체가 실패하지 않으며, 구간 없음
건수는 보고서에 따로 나옵니다. 숫자 변환은 모양 검사를 통과한 값에만 `CASE`로 적용하므로 다른
행의 오류가 번지지 않습니다.

## 기간 경계

날짜는 한국 시간 기준입니다. 월 예산 원장이 한국 시간 달력 월을 쓰는 것과 같게 맞췄습니다. 범위는
`[since, until)`입니다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Final

from psycopg.rows import dict_row

from src.domain.interfaces.ports.decision_shadow_report import ShadowGroup, ShadowPeriod
from src.domain.services.decision_shadow_report import SHADOW_AUDIT_ACTION
from src.infrastructure.persistence.tenant_scope import GucTenantScope

__all__ = ["PostgresDecisionShadowReader"]

#: 기간 단위별 SQL 식. 사용자 입력이 아니라 이 표의 값만 SQL에 들어간다.
_PERIOD_SQL: Final[dict[str, str]] = {
    "all": "NULL::date",
    "day": "date_trunc('day', timezone('Asia/Seoul', ts))::date",
    "week": "date_trunc('week', timezone('Asia/Seoul', ts))::date",
    "month": "date_trunc('month', timezone('Asia/Seoul', ts))::date",
}

_NUMBER_SHAPE: Final = r"^[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]{1,3})?$"

_QUERY: Final = """
WITH parsed AS (
  SELECT {period} AS period_start,
         diff_ref::jsonb AS d
    FROM audit_log
   WHERE tenant_id = %(tenant)s
     AND action = %(action)s
     AND ts >= %(since)s
     AND ts <  %(until)s
), probability AS (
  SELECT period_start, d,
         CASE WHEN d->>'shadow_probability' ~ %(shape)s
              THEN (d->>'shadow_probability')::numeric END AS p
    FROM parsed
)
SELECT d->>'shadow_consumer' AS consumer,
       period_start,
       d->>'shadow_decision' AS decision,
       d->>'shadow_existing' AS existing,
       d->>'shadow_agree' AS agree,
       CASE WHEN p BETWEEN 0 AND 1
            THEN LEAST(floor(p * %(bins)s)::int, %(bins)s - 1) END AS bin,
       count(*)::int AS n
  FROM probability
 GROUP BY 1, 2, 3, 4, 5, 6
 ORDER BY 1, 2, 3, 4, 5, 6
"""


class PostgresDecisionShadowReader:
    """`ShadowRecordReader` 구현. 읽기만 하며 어떤 행도 쓰지 않는다."""

    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    def groups(
        self,
        *,
        tenant_id: str,
        since: datetime,
        until: datetime,
        period: ShadowPeriod,
        bins: int,
    ) -> tuple[ShadowGroup, ...]:
        if since.tzinfo is None or until.tzinfo is None:
            raise ValueError("shadow report range must be timezone-aware")
        if type(bins) is not int or bins < 1:
            raise ValueError("shadow report bins must be a positive integer")
        sql = _QUERY.format(period=_PERIOD_SQL[period])
        params = {
            "tenant": tenant_id,
            "action": SHADOW_AUDIT_ACTION,
            "since": since,
            "until": until,
            "bins": bins,
            "shape": _NUMBER_SHAPE,
        }
        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return tuple(
            ShadowGroup(
                consumer=str(row["consumer"] or ""),
                period_start=row["period_start"],
                decision=str(row["decision"] or ""),
                existing=str(row["existing"] or ""),
                agree=str(row["agree"] or ""),
                bin=None if row["bin"] is None else int(row["bin"]),
                count=int(row["n"]),
            )
            for row in rows
        )
