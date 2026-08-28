"""MON-03 조사 워커 루프 — 테넌트를 순회하며 큐에 오른 job 을 집어 돌린다.

PLAN_60 P1.3. `DossierJobRunner` 는 *"집어서 · 돌리고 · 결과를 남긴다"* 만 알고
(한 번에 한 건), **루프·순회·격리는 여기**가 안다. 그 경계를 지키면 러너를 lifecycle
만으로 테스트할 수 있다.

## 🔒 왜 테넌트를 순회하나

`claim_next` 는 `WHERE tenant_id=%s` 로 **테넌트 스코프**다 — RLS 설계상 전역 claim 이
존재하지 않는다. 그래서 워커는 스케줄러가 보는 테넌트 목록(`app.list_tick_tenants()`)을
받아 각각의 스코프로 claim 한다. 전역 큐를 새로 만들면 그것이 곧 RLS 우회 경로가 된다.

## ⚠️ 한 테넌트의 실패가 나머지를 막지 않는다

`_run_tenants`(tick)와 같은 규칙이다. 다만 **조용히 건너뛰지 않는다** — 예외 종류를 남기고
보고서의 `errors` 에 센다. 실패를 0 으로 보고하면 *"할 일이 없었다"* 와 구별되지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

_log = logging.getLogger(__name__)

MAX_JOBS_PER_TENANT = 10
"""한 실행에서 한 테넌트가 가져갈 수 있는 job 수 상한.

한 테넌트가 큐를 독점해 다른 테넌트의 조사가 굶는 것을 막는다 — tick 의
`rotate_tenants_for_fairness` 와 같은 목적이고, 여기서는 상한으로 푼다.
"""


@dataclass(frozen=True)
class DossierWorkerReport:
    """한 번의 순회 결과. **처리 0건과 실패는 서로 다른 수다.**"""

    tenants: int
    completed: tuple[str, ...]
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "tenants": self.tenants,
            "completed": len(self.completed),
            "job_ids": list(self.completed),
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class DossierWorker:
    """테넌트를 순회하며 조사 job 을 소진한다."""

    tenant_ids: Callable[[], Sequence[str]]
    scope_for: Callable[[str], Any]
    runner_for: Callable[[str, Any], Any]
    """(tenant_id, scope) -> `DossierJobRunner`. 그래프가 스코프를 닫아 물어야 하므로
    테넌트마다 새로 세운다 — 프로세스 전역에 두면 어느 테넌트의 스코프인지 알 수 없다."""
    jobs_per_tenant: int = 1

    def __post_init__(self) -> None:
        if type(self.jobs_per_tenant) is not int or not 1 <= self.jobs_per_tenant <= (
            MAX_JOBS_PER_TENANT
        ):
            raise ValueError(f"jobs_per_tenant must be between 1 and {MAX_JOBS_PER_TENANT}")

    def run_once(self) -> dict[str, object]:
        """테넌트를 한 바퀴 돌며 각자 최대 `jobs_per_tenant` 건을 처리한다."""
        tenants = list(self.tenant_ids())
        completed: list[str] = []
        errors: list[str] = []
        for tenant_id in tenants:
            try:
                completed.extend(self._drain(tenant_id))
            except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 순회를 막지 않게)
                # 🔒 예외 **종류**를 남긴다. 메시지에는 매장 데이터가 섞일 수 있다
                #    (`DossierRunFailed` 가 원본 메시지를 싣지 않는 것과 같은 규칙).
                _log.warning(
                    "dossier 워커 테넌트 격리 실패(건너뜀) %s — %s", tenant_id, type(exc).__name__
                )
                errors.append(tenant_id)
        return DossierWorkerReport(
            tenants=len(tenants), completed=tuple(completed), errors=tuple(errors)
        ).as_dict()

    def _drain(self, tenant_id: str) -> list[str]:
        scope = self.scope_for(tenant_id)
        runner = self.runner_for(tenant_id, scope)
        done: list[str] = []
        for _ in range(self.jobs_per_tenant):
            job_id = runner.run_once(scope)
            if job_id is None:
                # 집을 게 없다 — 다음 테넌트로. 빈 큐를 계속 두드리지 않는다.
                break
            done.append(job_id)
        return done
