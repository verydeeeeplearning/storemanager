"""알림 채널의 시험 대역.

2026-10-07 PLAN_70 B5: `NullNotifier` 는 `src/` 에서 쓰는 곳이 없고 시험(`test_signal_tool.py`)만
써서 `src/infrastructure/agents/external/notifier.py` 에서 옮겼다. 운영 채널은
`ConsoleNotifier` 와 `build_agent_notifier`(인앱, outbox)다.
"""

from __future__ import annotations

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.value_objects.ids import CaseId, StoreId


class NullNotifier:
    """아무 데도 보내지 않는다. 발송 자체가 관심사가 아닌 테스트의 자리표시자."""

    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        return None
