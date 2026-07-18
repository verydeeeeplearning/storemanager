"""`/tick` 한 패스의 스케줄링 정책 — 순수 산술 (진단 #22: composition root에서 추출).

composition root의 `build_tick_runtime` 안 `runner` 클로저에 인라인돼 있던 정책들이다.
클로저 안에 있으면 이름도 없고 단위 테스트도 불가능해, 공정성·예산 규칙이 코드로
드러나지 않았다. 여기 함수들은 I/O·시계 접근이 없다 — 시각은 전부 인자로 받는다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

# 테넌트 회전 주기. PG lease가 겹침을 중재하므로 회전은 '기회 공정성'만 담당한다.
TENANT_ROTATION_WINDOW_SECONDS = 60

# run_queue worker_id 컬럼 상한. 초과 시 해시로 접어 넣는다.
MAX_WORKER_ID_LENGTH = 120
_WORKER_ID_PREFIX_LENGTH = 95
_WORKER_ID_DIGEST_LENGTH = 16


def rotate_tenants_for_fairness(
    tenant_ids: Sequence[str],
    *,
    now_epoch_seconds: float,
    window_seconds: int = TENANT_ROTATION_WINDOW_SECONDS,
) -> list[str]:
    """전역 child cap이 첫 테넌트를 영구히 우대하지 않도록 목록을 회전한다.

    tick은 전역 동시 실행 상한이 있어, 항상 같은 순서로 돌면 뒤쪽 테넌트가 매번 굶는다.
    창(기본 60초)마다 시작점을 한 칸씩 밀어 기회를 돌린다 — 결정론적이라 같은 창 안의
    재시도는 같은 순서를 본다.
    """
    if not tenant_ids:
        return []
    offset = int(now_epoch_seconds // window_seconds) % len(tenant_ids)
    return [*tenant_ids[offset:], *tenant_ids[:offset]]


def golden_drain_deadline(
    *,
    now_monotonic: float,
    drain_seconds: float,
    hard_deadline_monotonic: float,
    safety_margin_seconds: float,
) -> float:
    """golden eval 드레인에 허용할 마감 시각 — 요청 전체 마감을 절대 넘지 않는다."""
    return min(
        now_monotonic + drain_seconds,
        hard_deadline_monotonic - safety_margin_seconds,
    )


def golden_budget_exhausted(
    *,
    now_monotonic: float,
    provider_window_seconds: float,
    safety_margin_seconds: float,
    drain_deadline_monotonic: float,
) -> bool:
    """다음 golden 케이스를 시작하면 마감을 넘길 위험이 있는가.

    provider 호출 1회분 여유(provider_window)와 안전 마진을 미리 빼고 판단해,
    시작해놓고 마감에 걸리는 상황을 만들지 않는다(fail-safe).
    """
    return (
        now_monotonic + provider_window_seconds + safety_margin_seconds > drain_deadline_monotonic
    )


def golden_child_worker_id(
    worker_id: str,
    *,
    attempt: int,
    max_length: int = MAX_WORKER_ID_LENGTH,
) -> str:
    """golden 드레인 자식 워커 id — 컬럼 상한을 넘으면 결정론적 해시로 접는다.

    자식 워커는 부모 tick과 구분돼야 lease 소유가 섞이지 않는다. 길이가 넘칠 때도
    같은 입력이면 같은 id가 나와야 재시도가 자기 lease를 되찾을 수 있다.
    """
    child = f"{worker_id}:golden:{attempt}"
    if len(child) <= max_length:
        return child
    digest = hashlib.sha256(child.encode("utf-8")).hexdigest()[:_WORKER_ID_DIGEST_LENGTH]
    return f"{worker_id[:_WORKER_ID_PREFIX_LENGTH]}:golden:{digest}"
