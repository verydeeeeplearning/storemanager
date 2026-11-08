"""자동화 스케줄러 — **때가 됐을 때만**, 그리고 **한 번만** (PLAN_60 P2.7 · 진단 A4).

## 무엇이 걸려 있나

이 워커가 만드는 run 은 **서비스 주체**가 소유한다. 제품 경로가 만든 run 은
`actor_id=점주` 라 그 승인 요청이 검토함에서 제외되기 때문이다(자기가 낸 요청을 자기가
승인할 수 없다 — 직무분리). 즉 이 경로가 곧 *"자율 자동화의 승인 요청이 보이는가"* 다.

## 세 가지가 서로 다른 결함이다

| 틀리는 방향 | 사용자가 보는 것 |
|---|---|
| 안 걸려야 할 때 발화 | 승인 요청이 **하루에 여러 번** 쌓인다 |
| 걸려야 할 때 안 발화 | 자동화가 **영원히 안 돈다**(오류가 아니라 침묵) |
| 같은 분에 두 번 발화 | 같은 일에 승인 요청이 **두 개** |
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.infrastructure.runtime.automation_scheduler import (
    AutomationScheduler,
    ScheduledAutomation,
)

_MONDAY_9AM = datetime(2026, 8, 31, 9, 0)  # 2026-08-31 은 월요일


def _scheduler(
    schedules: dict[str, list[ScheduledAutomation]],
    *,
    moment: datetime = _MONDAY_9AM,
    handle: Any = None,
) -> tuple[AutomationScheduler, list[Any]]:
    fired: list[Any] = []

    def _default_handle(event: Any) -> Any:
        fired.append(event)
        return event

    # 🔒 `AutomationScheduler` 는 frozen 이라 속성을 매달 수 없다 — 발화 내역을 **함께**
    #    돌려준다. 그 불변성은 의도된 것이다(워커 상태를 밖에서 못 바꾼다).
    scheduler = AutomationScheduler(
        tenant_ids=lambda: tuple(schedules),
        scope_for=lambda tenant_id: f"scope:{tenant_id}",
        schedules_for=lambda tenant_id, _scope: schedules[tenant_id],
        handle=handle or _default_handle,
        now=lambda: moment,
    )
    return scheduler, fired


def _at(cron: str, automation_id: str = "a1") -> ScheduledAutomation:
    return ScheduledAutomation(automation_id=automation_id, cron_expr=cron, store_id="s1")


def test_utc_and_kst_midnight_use_the_same_existing_local_minute_key():
    from datetime import UTC, timedelta, timezone

    utc = datetime(2026, 11, 2, 15, 0, tzinfo=UTC)
    kst = utc.astimezone(timezone(timedelta(hours=9)))
    events = []
    for moment in (utc, kst, kst.replace(tzinfo=None)):
        scheduler, fired = _scheduler({"t1": [_at("0 0 3 11 *")]}, moment=moment)
        assert scheduler.run_once()["fired"] == 1
        events.append(fired[0])
    assert len({event.event_id for event in events}) == 1
    assert len({event.payload_hash for event in events}) == 1


def test_only_due_automations_fire() -> None:
    """🚨 본문 — 걸리는 것만 발화한다."""
    scheduler, fired = _scheduler({"t1": [_at("0 9 * * *", "due"), _at("0 10 * * *", "later")]})
    report = scheduler.run_once()

    names = [e.automation_id for e in fired]
    assert names == ["due"], f"발화 대상이 틀렸다: {names}"
    assert report == {"tenants": 1, "fired": 1, "errors": []}


def test_the_event_id_is_bound_to_the_minute_so_a_retry_is_idempotent() -> None:
    """🔒 같은 분에 두 번 돌아도 **같은 `event_id`** — 워커의 멱등 키가 같다.

    🔴 분을 빼면 재시도가 run 을 복제하고, 복제된 run 은 승인 요청을 **두 배로** 만든다.
    """
    first, first_fired = _scheduler({"t1": [_at("0 9 * * *")]})
    first.run_once()
    second, second_fired = _scheduler({"t1": [_at("0 9 * * *")]})
    second.run_once()

    a = first_fired[0]
    b = second_fired[0]
    assert a.event_id == b.event_id, "같은 분인데 event_id 가 다르다 — run 이 복제된다"
    assert a.payload_hash == b.payload_hash

    # 🔒 다른 분은 **달라야** 한다. 이게 없으면 위 단언이 *"항상 같다"* 와 구별되지 않는다.
    later, later_fired = _scheduler({"t1": [_at("* * * * *")]}, moment=datetime(2026, 8, 31, 9, 1))
    later.run_once()
    assert later_fired[0].event_id != a.event_id


def test_the_event_is_stamped_now_not_at_the_cron_bucket() -> None:
    """⚠️ 워커가 `max_event_age=1h` 로 낡은 이벤트를 거부한다.

    🔴 `occurred_at` 에 cron 버킷(과거일 수 있다)을 넣으면 밀린 Job 이 통째로 거부되고,
    증상은 *"자동화가 안 돈다"* 하나뿐이다.
    """
    scheduler, fired = _scheduler({"t1": [_at("0 9 * * *")]}, moment=_MONDAY_9AM)
    scheduler.run_once()
    event = fired[0]

    assert event.occurred_at.tzinfo is not None, "발화 시각에 시간대가 없다"
    assert event.occurred_at == event.observed_at
    # 버킷은 `event_id` 에만 있고 시각 필드에는 없다.
    assert "2026-08-31T09:00:00" in event.event_id


def test_an_unparseable_cron_is_an_error_not_a_skip() -> None:
    """🚨 파싱 실패는 **오류**다 — 종료 코드에 도달해야 한다.

    🔴 `cron_expr` 는 여태 *"비어 있지 않다"* 만 검사받았다(`"매일 아침"` 도 저장된다).
    그것을 *"안 걸림"* 으로 접으면 그 자동화는 영원히 안 돌면서 아무도 말하지 않는다.
    """
    scheduler, fired = _scheduler({"t1": [_at("매일 아침", "broken"), _at("0 9 * * *", "ok")]})
    report = scheduler.run_once()

    # 🔒 나머지는 계속 돈다 — 하나가 망가졌다고 순회가 멈추지 않는다.
    assert [e.automation_id for e in fired] == ["ok"]
    assert report["errors"] == ["t1:broken:cron"]
    assert report["fired"] == 1


def test_one_failing_automation_does_not_stop_the_others() -> None:
    """🔒 발화 실패도 격리하되 **보고한다**."""
    seen: list[str] = []

    def _handle(event: Any) -> Any:
        seen.append(event.automation_id)
        if event.automation_id == "boom":
            raise RuntimeError("nope")
        return event

    scheduler, fired = _scheduler(
        {"t1": [_at("0 9 * * *", "boom"), _at("0 9 * * *", "fine")]}, handle=_handle
    )
    report = scheduler.run_once()

    assert seen == ["boom", "fine"], "실패 뒤의 자동화가 실행되지 않았다"
    assert report == {"tenants": 1, "fired": 1, "errors": ["t1:boom"]}


def test_nothing_due_is_a_clean_sweep() -> None:
    """🔒 발화 0건은 **성공**이다 — 대부분의 분이 그렇다.

    🔴 이것을 실패로 세면 Job 이 거의 항상 빨갛고, 그러면 진짜 실패가 묻힌다
    ([[red-gate-hides-defects]]).
    """
    scheduler, fired = _scheduler({"t1": [_at("0 3 * * *")]})
    assert scheduler.run_once() == {"tenants": 1, "fired": 0, "errors": []}
    assert fired == []


def test_each_tenant_gets_its_own_scope() -> None:
    """🔒 스코프가 테넌트마다 갈린다 — RLS 는 조용히 0행을 준다."""
    scopes: list[Any] = []

    scheduler = AutomationScheduler(
        tenant_ids=lambda: ("t1", "t2"),
        scope_for=lambda tenant_id: f"scope:{tenant_id}",
        schedules_for=lambda _t, scope: (scopes.append(scope), ())[1],
        handle=lambda _e: None,
        now=lambda: _MONDAY_9AM,
    )
    report = scheduler.run_once()

    assert scopes == ["scope:t1", "scope:t2"]
    assert report["tenants"] == 2
