"""RuntimeIdentity(tenant_id/store_id/actor_id/session_id/thread_id/run_id/event_id/idempotency_key/graph_version/okf_commit_sha/ruleset_version) 생성·전파

PLAN: PLAN_01 Phase 3 · 진단 S1
수용 기준:
  - RuntimeIdentity(tenant_id/store_id/actor_id/session_id/thread_id/run_id/event_id/idempotency_key/graph_version/okf_commit_sha/ruleset_version) 생성·전파

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 3 · 진단 S1"),
]


def test_runtime_identity_propagation():
    # TODO(GREEN): 식별자 전체 필드 생성 + subagent/telemetry 전파
    raise AssertionError("RED 스텁 — PLAN_01 Phase 3 · 진단 S1 구현 후 활성")
