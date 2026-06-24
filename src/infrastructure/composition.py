"""Composition root — env 기반으로 실 어댑터를 조립한다 (Clean Arch: DI는 여기서만).

도메인/애플리케이션은 포트(`ports.py`)에만 의존하고, 실제 구현 선택·배선은 이 모듈이 한다.
미설정(개발 초기)이면 fake/no-op로 degrade하고, env가 설정되면 실 어댑터로 동작한다.
실 adapter가 더 생기면(ModelGateway·LangGraph 등) 여기에 빌더를 추가한다.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence

from src.infrastructure.deploy.contracts import DependencyStatus


def state_db_dsn() -> str | None:
    """운영 State Plane(Postgres RLS) 연결 문자열. 미설정이면 None."""
    return os.environ.get("DATABASE_URL") or os.environ.get("STOREOS_APP_DSN")


def _postgres_reachable(dsn: str) -> bool:
    try:
        import psycopg
    except ImportError:
        return False
    try:
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def build_readiness_probe(
    *, reachable: Callable[[str], bool] = _postgres_reachable,
) -> Callable[[], Sequence[DependencyStatus]]:
    """api `/readyz`용 probe. State DB가 설정돼 있으면 실제 도달성을 확인한다.

    미설정(개발)이면 빈 deps → liveness 수준 readiness. 운영은 env 설정으로 실제 게이트.
    `reachable`는 테스트에서 주입 가능.
    """

    def probe() -> Sequence[DependencyStatus]:
        deps: list[DependencyStatus] = []
        dsn = state_db_dsn()
        if dsn:
            deps.append(DependencyStatus("state_db", reachable(dsn)))
        return deps

    return probe
