"""관측 투영 워커 — 테넌트를 순회하며 제품 표를 `agent_store` 로 옮긴다 (PLAN_60 P2.6 · A7).

## 🔒 왜 `/tick` 이 아닌가

`test_donor_reachability.py` 가 그 판단을 이미 적어 뒀다:

> 투영은 tick 안에서 돌 일이 아니다 — run 하나가 자기 사실을 만들어 자기가 읽으면
> 그것은 관측이 아니라 **자기충족**이 된다. 제품 진입점은 **주기 실행 Job**이다.

🔴 **처음엔 tick 안에 넣었다가 되돌렸다.** 그 배선은 동작했겠지만 관측을 무의미하게
만든다 — `StoreObservations` 는 `freshness_hours` 창을 두고 `stale_sources` 로 *"수집이
멈췄다"* 를 잡는다. 읽기 직전에 매번 새로 쓰면 관측은 **결코 낡지 않고**, 그 탐지
장치가 통째로 죽은 코드가 된다. 형제 워커(`DossierWorker`)와 같은 모양으로 맞췄다.

## 🔒 테넌트는 격리한다

하나가 실패해도 순회는 계속한다. 다만 **조용히 넘기지 않는다** — 실패한 테넌트를 세어
보고하고, 하나라도 있으면 종료 코드가 달라진다.

⚠️ 로그에 남기는 것은 예외 **종류**와 테넌트 id 뿐이다. 메시지에는 매장 데이터가 섞일
수 있다(`DossierWorker` 와 같은 규칙).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

_log = logging.getLogger(__name__)

__all__ = ["ObservationWorker", "ObservationWorkerReport"]


@dataclass(frozen=True)
class ObservationWorkerReport:
    """한 번의 순회 결과. **투영 0건과 실패는 서로 다른 수다.**"""

    tenants: int
    projected: int
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "tenants": self.tenants,
            "projected": self.projected,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class ObservationWorker:
    """테넌트를 순회하며 관측을 최신화한다."""

    tenant_ids: Callable[[], Sequence[str]]
    scope_for: Callable[[str], Any]
    store_for: Callable[[Any], Any]
    """(scope) -> `BaseStore`. 🔒 스코프마다 새로 세운다 — 프로세스 전역에 두면 어느
    테넌트의 저장소인지 알 수 없고, 그 혼선은 **다른 매장의 관측**으로 나타난다."""
    refresh: Callable[..., dict[str, int]]
    """`refresh_observations` 자리. 주입해 두면 워커를 실 DB 없이 시험할 수 있다."""

    def run_once(self) -> dict[str, object]:
        tenants = list(self.tenant_ids())
        projected = 0
        errors: list[str] = []
        for tenant_id in tenants:
            try:
                scope = self.scope_for(tenant_id)
                counts = self.refresh(scope=scope, store=self.store_for(scope))
                # 🔒 매장 수를 센다 — 문서 수를 세면 언제나 4가 나와 아무 말도 안 한다.
                projected += int(counts.get("profile", 0))
            except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 순회를 막지 않게)
                _log.warning(
                    "관측 투영 테넌트 격리 실패(건너뜀) %s — %s", tenant_id, type(exc).__name__
                )
                errors.append(tenant_id)
        return ObservationWorkerReport(
            tenants=len(tenants), projected=projected, errors=tuple(errors)
        ).as_dict()
