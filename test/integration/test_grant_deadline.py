"""D-7/D-3 마감 알림 (PLAN_04 Phase 4 · SPEC §9.4 · PLAN_70 Phase 3 D-03).

잔여일이 알림 시점(D-7, D-3)인 공고만 알리고, 마감이 지났거나 마감일을 모르는 공고와 그 밖의
잔여일 공고는 알리지 않는다. 2026-10-08 PLAN_70 D-03 에서 호출처 없던 `notify_deadlines` 와
만료 전이(`expire_status`)를 지우고, 이 시험을 하루 1회 점검 use case 로 옮겼다. 마감이 지난
공고는 목록 화면이 읽을 때 걸러내므로 만료 상태를 저장하지 않는다.
"""

from datetime import date, datetime

import pytest
from src.application.use_cases import notify_deadline
from src.application.use_cases.notify_deadline import DeadlineCandidate, sweep_grant_deadlines
from src.domain.services.korea_time import KST

from test.support.deadline_store import InMemoryDeadlineStore

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"
_NOW = datetime(2026, 6, 24, 10, 0, tzinfo=KST)


def _candidate(grant_id: str, title: str, apply_end: str | None) -> DeadlineCandidate:
    return DeadlineCandidate(
        store_id="s1", grant_id=grant_id, title=title, apply_end=apply_end, eligibility="pass"
    )


def test_deadline_alerts_only_on_the_seventh_and_third_day():
    store = InMemoryDeadlineStore(
        [
            _candidate("d7", "D-7 공고", "20260701"),  # 잔여 7 → 알림
            _candidate("d3", "D-3 공고", "20260627"),  # 잔여 3 → 알림
            _candidate("d5", "D-5 공고", "20260629"),  # 잔여 5 → 무알림
            _candidate("past", "마감 경과", "20260620"),  # 음수 → 무알림
            _candidate("none", "마감 미상", None),  # None → 무알림
        ]
    )

    result = sweep_grant_deadlines(tenant_id=_TENANT, now=_NOW, candidates=store, log=store)

    assert {a.grant_id for a in store.alerts} == {"d7", "d3"}
    assert {a.days_left for a in store.alerts} == {7, 3}
    assert {a.alert_date for a in store.alerts} == {date(2026, 6, 24)}
    assert result.alerts == 2


def test_the_use_case_has_no_expiry_transition_or_external_channel():
    # 만료 전이와 외부 채널 발송은 이 모듈에 없다(T3, 앱 안 알림까지만).
    assert not hasattr(notify_deadline, "expire_status")
    assert not hasattr(notify_deadline, "notify_deadlines")
