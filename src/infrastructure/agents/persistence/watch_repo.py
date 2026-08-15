"""소스 감시 저장소 어댑터 — `SourceHealthPort`·`DetectionQueuePort` (PLAN_46 Phase 6.2a).

`0073_source_watch_health.sql`의 전역 두 테이블 위에 앉는다. 테넌트 스코프를 걸지
않는다 — 감시 대상(기업마당)이 전역이라 헬스도 전역이다. 근거는 마이그레이션 주석.

**커넥션 팩토리가 권한을 결정한다.** 같은 어댑터에 app role 팩토리를 주면 읽기만
되고 쓰기는 DB가 거절한다(`InsufficientPrivilege`). 그래서 "누가 쓸 수 있는가"는
이 파일의 코드가 아니라 배선이 정한다 — 어댑터가 스스로 권한을 주장하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.domain.agents.value_objects.detection import DetectedChange

ConnFactory = Callable[[], Any]


@dataclass(frozen=True)
class PostgresSourceHealth:
    """`SourceHealthPort` 구현 — 소스별 마지막 성공 수집 시각."""

    conn_factory: ConnFactory

    def record_success(self, source_id: str, at: datetime) -> None:
        """성공 시각을 남긴다. 소스마다 행 하나 — 이력이 아니라 마지막 시각이 필요하다.

        `GREATEST`로 갱신하는 이유: 러너가 겹쳐 돌면(Cloud Run job 중복 실행) 느린 쪽이
        나중에 끝나며 **더 오래된** 시각을 쓸 수 있다. 그러면 방금 성공한 소스가 낡아
        보이고 헛된 SLO 경보가 난다. "마지막 성공"의 의미는 쓰기 순서가 아니라 시각이다.
        """
        with self.conn_factory() as conn, conn.transaction():
            conn.execute(
                "INSERT INTO watch_source_health(source_id, last_success_at, updated_at) "
                "VALUES (%s, %s, now()) "
                "ON CONFLICT (source_id) DO UPDATE SET "
                "  last_success_at = GREATEST("
                "    watch_source_health.last_success_at, EXCLUDED.last_success_at), "
                "  updated_at = now()",
                (source_id, at),
            )

    def last_success(self, source_id: str) -> datetime | None:
        """한 번도 성공하지 못한 소스는 `None` — `slo_violated`가 이를 위반으로 읽는다."""
        with self.conn_factory() as conn:
            row = conn.execute(
                "SELECT last_success_at FROM watch_source_health WHERE source_id = %s",
                (source_id,),
            ).fetchone()
        return None if row is None else row[0]


@dataclass(frozen=True)
class PostgresDetectionQueue:
    """`DetectionQueuePort` 구현 — 감지된 신규 항목만 쌓는다(전문 없음)."""

    conn_factory: ConnFactory

    def known_item_ids(self, source_id: str) -> frozenset[str]:
        with self.conn_factory() as conn:
            rows = conn.execute(
                "SELECT item_id FROM watch_detection_queue WHERE source_id = %s",
                (source_id,),
            ).fetchall()
        return frozenset(row[0] for row in rows)

    def enqueue(self, change: DetectedChange) -> None:
        """같은 공고가 두 번 감지돼도 한 번만 쌓인다 — 중복 알림의 뿌리를 여기서 막는다."""
        with self.conn_factory() as conn, conn.transaction():
            conn.execute(
                "INSERT INTO watch_detection_queue"
                "(source_id, item_id, deadline, promote) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (source_id, item_id) DO NOTHING",
                (change.source_id, change.item_id, change.deadline, change.promote),
            )
