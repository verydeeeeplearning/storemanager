"""자동화 스케줄러 — 등록된 일정을 **때가 되면** 발화시킨다 (PLAN_60 P2.7 · 진단 A4).

## 🔴 이 경로가 없어서 자율 자동화가 한 번도 돌지 않았다

`AutomationEventWorker` 는 실물이 있는데 **부르는 곳이 시연 시드뿐**이었다. 그리고 그
워커는 편의 기능이 아니라 **인가 경계**다 — 제품 경로가 만든 run 은 `actor_id=점주` 라
그 run 의 승인 요청이 검토함에서 **제외**된다(자기가 낸 요청을 자기가 승인할 수 없다).
자율 run 은 **서비스 주체**가 소유해야 하고, 이 경로가 그것이다.

## 🔒 event_id 를 분에 결속한다

같은 분에 Job 이 두 번 돌아도 같은 `event_id` → 워커의 멱등 키가 같다 → run 이 하나다.
⚠️ 분을 빼면 재시도가 run 을 복제하고, 복제된 run 은 **승인 요청을 두 배로** 만든다.

## 🔒 파싱 실패는 건너뛰기가 아니라 **오류**다

`automation_registry.cron_expr` 는 여태 *"비어 있지 않다"* 만 검사받았다 — `"매일 아침"`
도 저장된다. 그것을 *"안 걸림"* 으로 접으면 사용자가 넣은 일정이 **영원히 발화하지
않으면서 아무도 말하지 않는다.** 오류로 세어 종료 코드에 도달시킨다.

## 🔒 시각은 서울이다

배포 Scheduler 도 `--time-zone "Asia/Seoul"` 이고 제품의 하루도 서울이다. UTC 로 재면
KST 00~09시에만 하루가 밀려 **낮에 확인하면 영원히 정상**으로 보인다
([[timezone-boundary-defects]]).
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.services.cron_schedule import cron_matches
from src.domain.services.korea_time import KST

_log = logging.getLogger(__name__)

__all__ = ["AutomationScheduler", "AutomationSchedulerReport", "ScheduledAutomation"]


@dataclass(frozen=True)
class ScheduledAutomation:
    """등록부 한 줄 — 일정 자동화."""

    automation_id: str
    cron_expr: str
    store_id: str | None


@dataclass(frozen=True)
class AutomationSchedulerReport:
    """한 번의 순회 결과. **발화 0건과 실패는 서로 다른 수다.**"""

    tenants: int
    fired: int
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {"tenants": self.tenants, "fired": self.fired, "errors": list(self.errors)}


@dataclass(frozen=True)
class AutomationScheduler:
    """테넌트를 순회하며 이번 분에 걸리는 자동화를 발화시킨다."""

    tenant_ids: Callable[[], Sequence[str]]
    scope_for: Callable[[str], Any]
    schedules_for: Callable[[str, Any], Sequence[ScheduledAutomation]]
    handle: Callable[..., Any]
    """`AutomationEventWorker.handle` 자리."""
    now: Callable[[], datetime]
    """서울 시각을 돌려주는 시계. 🔒 주입해 두면 시간대 결함을 테스트로 잡을 수 있다."""

    def run_once(self) -> dict[str, object]:
        # Existing registry schedules and event IDs use Seoul wall minutes.
        # Preserve those keys while accepting aware UTC clocks at worker boundaries.
        moment = self.now()
        if moment.utcoffset() is not None:
            moment = moment.astimezone(KST).replace(tzinfo=None)
        tenants = list(self.tenant_ids())
        fired = 0
        errors: list[str] = []
        for tenant_id in tenants:
            try:
                fired += self._fire_due(tenant_id, moment, errors)
            except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 순회를 막지 않게)
                _log.warning(
                    "자동화 스케줄러 테넌트 격리 실패(건너뜀) %s — %s",
                    tenant_id,
                    type(exc).__name__,
                )
                errors.append(tenant_id)
        return AutomationSchedulerReport(
            tenants=len(tenants), fired=fired, errors=tuple(errors)
        ).as_dict()

    def _fire_due(self, tenant_id: str, moment: datetime, errors: list[str]) -> int:
        scope = self.scope_for(tenant_id)
        fired = 0
        for schedule in self.schedules_for(tenant_id, scope):
            try:
                due = cron_matches(schedule.cron_expr, moment)
            except InvalidValue:
                # 🔴 **건너뛰기가 아니다.** 파싱 못 한 일정은 영원히 안 도는데, 그것을
                #    조용히 넘기면 *"아직 때가 아니다"* 와 구별되지 않는다.
                _log.warning(
                    "자동화 %s 의 cron 을 해석할 수 없다 — 발화하지 않았다", schedule.automation_id
                )
                errors.append(f"{tenant_id}:{schedule.automation_id}:cron")
                continue
            if not due:
                continue
            try:
                self.handle(self._event(tenant_id, schedule, moment))
                fired += 1
            except Exception as exc:  # noqa: BLE001 — 한 자동화의 실패가 나머지를 막지 않게
                _log.warning("자동화 %s 발화 실패 — %s", schedule.automation_id, type(exc).__name__)
                errors.append(f"{tenant_id}:{schedule.automation_id}")
        return fired

    def _event(self, tenant_id: str, schedule: ScheduledAutomation, moment: datetime) -> Any:
        from src.application.automations.create_automation_run import AutomationTriggerEvent

        # 🔒 **분까지만** 넣는다 — 초를 넣으면 같은 분의 재시도가 다른 run 을 만든다.
        bucket = moment.replace(second=0, microsecond=0).isoformat()
        payload = json.dumps(
            {"automation_id": schedule.automation_id, "store_id": schedule.store_id, "at": bucket},
            sort_keys=True,
        )
        # ⚠️ 워커가 `max_event_age=1h` 로 낡은 이벤트를 거부한다. 발화 시각은 **지금**이다 —
        #    cron 버킷(과거일 수 있다)을 넣으면 밀린 Job 이 통째로 거부된다.
        fired_at = datetime.now(UTC)
        return AutomationTriggerEvent(
            tenant_id=tenant_id,
            automation_id=schedule.automation_id,
            trigger_kind="schedule",
            event_id=f"schedule:{schedule.automation_id}:{bucket}",
            event_name=None,
            occurred_at=fired_at,
            observed_at=fired_at,
            payload_ref=f"automation-schedule:{schedule.automation_id}:{bucket}",
            # 🔒 `sha256:` 접두사가 필요하다 — 맨 hex 는 거부된다.
            payload_hash=f"sha256:{hashlib.sha256(payload.encode()).hexdigest()}",
        )
