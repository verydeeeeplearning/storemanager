"""배포가 진행 중 세션을 만나면 (PLAN_61 Phase 7.2).

## 🔴 세션의 판은 **고쳐 쓸 수 없다** — 그래서 전환은 취소다

`0062` 의 트리거가 `template_version`·`template_sha256`·`template_snapshot` 을 동결한다:

    operation session identity is frozen and updates require CAS   (ERRCODE 42501)

`SECURITY INVOKER` 라 superuser 로도 우회되지 않는다. 그것이 옳다 — 세션이 든 판이 실행
도중 바뀌면 사람이 보고 시작한 것과 **다른 것이 집행되고**, 화면에는 아무 차이도 없다.

🔒 그래서 `switch` 는 **취소**다. 옛 세션은 무효가 되고 다음 편성이 새 판으로 연다.
취소는 삭제가 아니라 상태 전이라 모은 증빙도 그대로 남는다.

## ⚠️ 낙관적 잠금을 지킨다

같은 트리거가 `NEW.version <> OLD.version + 1` 도 거부한다. 그러니 `version + 1` 을
**한 문장 안에서** 올린다 — 읽고 나서 쓰면 그 사이의 편집을 덮는다.

## ⚠️ service-role 로 쓴다 — 범위는 `WHERE` 가 전부다

배포는 API 요청 안이지만 이 어댑터는 관리 연결을 받을 수 있다(RLS 우회). 그러면
테넌트를 가르는 것은 질의뿐이라, `tenant_id` 를 빼면 배포 한 번이 **남의 테넌트 세션을
취소한다.** `test_switch_leaves_other_tenants_sessions_alone` 이 그것을 잡는다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from psycopg import Connection

ConnFactory = Callable[[], Connection]

#: 진행 중 = 아직 끝나지 않은 것. `closed`·`cancelled` 는 이미 종착이라 건드리지 않는다
#: (`0062` 의 전이표도 그 둘에서 나가는 길을 주지 않는다).
_OPEN_LIFECYCLES = ("scheduled", "open", "collecting", "assessing", "exception")

_CANCEL = """
UPDATE operation_sessions
SET lifecycle = 'cancelled', version = version + 1, updated_at = %(at)s
WHERE tenant_id = %(tenant)s
  AND template_id = %(template)s
  AND template_version = %(version)s
  AND lifecycle = ANY(%(open)s)
RETURNING session_id::text
"""


class PostgresInFlightSessions:
    """`InFlightSessionPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def cancel_open_sessions(
        self,
        *,
        tenant_id: str,
        template_id: str,
        from_version: int,
        reason_ref: str,
        at: datetime,
    ) -> tuple[str, ...]:
        # ⚠️ `reason_ref` 는 받지만 세션 행에 넣을 자리가 없다 — `operation_sessions` 에
        #    취소 사유 컬럼이 없고(2026-08-31 실측), 컬럼을 새로 여는 것은 이 Phase 의
        #    범위가 아니다. 🔒 그래도 계약에서 빼지 않는다: 사유 없는 취소를 허용하는
        #    포트를 만들면 그 자리를 나중에 되찾기 어렵다.
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                _CANCEL,
                {
                    "at": at,
                    "tenant": tenant_id,
                    "template": template_id,
                    "version": from_version,
                    "open": list(_OPEN_LIFECYCLES),
                },
            )
            return tuple(row[0] for row in cur.fetchall())
