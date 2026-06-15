"""ingress→context_load→plan→agent_loop→gate→act→persist 경로

PLAN: PLAN_01 Phase 4 · SPEC §3.2
수용 기준:
  - ingress→context_load→plan→agent_loop→gate→act→persist 경로
  - write tool 발생 시 gate 분기(staging+interrupt)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 4 · SPEC §3.2"),
]


def test_graph_node_path_and_gate():
    # TODO(GREEN): graph 실행 경로 + write tool시 gate로 분기 확인
    raise AssertionError("RED 스텁 — PLAN_01 Phase 4 · SPEC §3.2 구현 후 활성")
