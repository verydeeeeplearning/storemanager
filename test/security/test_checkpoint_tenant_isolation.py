"""checkpoint 테넌트 격리 보안 회귀 — thread_id 스코프 (B3 · PLAN_34 D34-8).

PostgresSaver 체크포인트 테이블은 라이브러리 관리(테넌트 컬럼 없음) → RLS 대신 thread_id를
'{tenant}:{run_id}'로 prefix해 격리한다. 동일 run_id라도 테넌트가 다르면 thread가 달라 한 테넌트가
다른 테넌트의 checkpoint를 절대 적재할 수 없음을 코드로 고정(순수·DB 불요).
"""

import pytest
from src.infrastructure.runtime.graph_driver import GraphRunDriver

pytestmark = [pytest.mark.security]


def test_same_run_id_different_tenant_isolated_threads():
    a = GraphRunDriver._thread_id("run-1", "tenant-A")
    b = GraphRunDriver._thread_id("run-1", "tenant-B")
    assert a != b  # 동일 run_id·다른 테넌트 → cross-tenant checkpoint 충돌 0
    assert a == "tenant-A:run-1" and b == "tenant-B:run-1"


def test_tenant_prefix_prevents_collision_across_runs():
    # 한 테넌트의 run_id가 다른 테넌트의 thread_id와 우연히 겹치지 않는다.
    assert GraphRunDriver._thread_id("tenant-B:run-1", "tenant-A") == "tenant-A:tenant-B:run-1"


def test_no_tenant_falls_back_to_run_id():
    assert GraphRunDriver._thread_id("run-1", None) == "run-1"  # 하위호환(스코프 미제공)
