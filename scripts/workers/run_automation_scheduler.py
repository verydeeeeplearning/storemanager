"""자동화 스케줄러 진입점 — Cloud Run Job 이 매분 치는 명령 (PLAN_60 P2.7 · 진단 A4).

    uv run python scripts/workers/run_automation_scheduler.py

## 🔴 이 파일이 없어서 자율 자동화가 한 번도 돌지 않았다

`build_automation_event_worker` 는 실물이 있는데 **부르는 곳이 시연 시드뿐**이었다.
그리고 그 워커는 편의 기능이 아니라 **인가 경계**다:

제품 경로(`PostgresProductWorkflowGateway`)가 만든 run 은 `actor_id=점주` 를 싣는다.
그 run 의 에이전트가 집행하면 승인 행의 `requester_actor_id` 가 **점주**가 되고, 검토함
질의는 `requester_actor_id <> 조회자` 로 **그 행을 제외한다.**

🔒 그 제외는 결함이 아니라 **직무분리**다 — 자기가 낸 요청을 자기가 승인할 수 없다.
고칠 자리는 질의가 아니라 **요청자**이고, 자율 run 은 사람이 아니라 **서비스 주체**가
소유해야 한다. 이 Job 이 그 경로다.

## 🔒 왜 매분인가

`event_id` 가 **분에 결속**돼 있어(`schedule:{automation_id}:{분}`) 같은 분에 두 번
돌아도 run 은 하나다. 그러니 자주 치는 것이 안전하고, 드물게 치면 그 사이의 cron 이
통째로 누락된다.

⚠️ Cloud Scheduler 의 최소 주기가 1분이다. `cron_expr` 가 분 단위로 걸리므로 그보다
드물게 치면 **사용자가 넣은 일정이 조용히 건너뛰어진다.**

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 순회가 끝났다. **발화 0건도 성공이다** — 대부분의 분이 그렇다 |
| 1 | 프로비저닝 또는 자동화 하나 이상이 실패했다(해석 불가 cron 포함 — 조용히 넘기지 않는다) |
| 2 | 스케줄러를 조립할 수 없다 — DSN · `RUNTIME_CANARY_SALT_VERSION` · 아티팩트 manifest |

## 🔒 발화 **전에** 등록부를 채운다 (PLAN_60 P2.4 · 진단 A3)

스케줄러는 **있는 것만** 발화한다. 그런데 `automation_registry` 에 행을 넣는 production
경로가 없었다(`POST /v1/automations` 는 웹 BFF 호출자 0건, 서비스 주체는 writer 자체가
시연 시드뿐). 그래서 이 Job 은 매분 *"발화 0건"* 을 보고했고, 그것은 **한가한 분과 구별되지
않았다.** 이제 매 실행이 먼저 `build_automation_provisioner()` 로 활성 매장의 기본
자동화를 수렴시킨다 — 고정 id · `ON CONFLICT DO NOTHING` 이라 매분 돌아도 안전하다.

⚠️ **prod 와 개발이 다르게 반응한다.** prod 에서 `STOREOS_SERVICE_DSN` 이 없으면 빌더가
예외를 내고 이 Job 은 **2** 로 끝난다 — 새 매장이 영원히 조용한 상태로 배포되는 것보다
Job 이 빨간 것이 낫다. 개발에서는 `None` 이라 경고만 남기고 **발화는 계속한다**(이미
등록된 자동화까지 멈추면 설정 하나가 제품 기능을 통째로 끈다).

> 🔒 **2 와 0 을 가른다.** 조립 실패를 0 으로 끝내면 *"돌았는데 걸린 일정이 없었다"* 와
> 구별되지 않는다([[red-gate-hides-defects]]).
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.composition import (  # noqa: E402
    build_automation_provisioner,
    build_automation_scheduler,
)

_log = logging.getLogger("automation_scheduler")

EXIT_OK = 0
EXIT_AUTOMATION_ERRORS = 1
EXIT_NOT_CONFIGURED = 2


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    scheduler = build_automation_scheduler()
    if scheduler is None:
        # ⚠️ prod 에서는 여기 오지 않는다 — 빌더가 예외를 낸다. 이 경로는 개발용이다.
        _log.error(
            "자동화 스케줄러를 조립할 수 없습니다 — DATABASE_URL · "
            "RUNTIME_CANARY_SALT_VERSION · 아티팩트 manifest 를 확인하십시오. "
            "실행하지 않았습니다."
        )
        return EXIT_NOT_CONFIGURED

    errors: list[str] = []
    # 🔒 **발화 전에 등록부를 채운다.** 스케줄러는 있는 것만 발화하므로, 채우는 쪽이
    #    없으면 매분 0건을 보고하고 그것은 한가한 분과 구별되지 않는다(진단 A3).
    #    프로비저닝은 수렴적이라(고정 id · ON CONFLICT DO NOTHING) 매분 돌아도 안전하다.
    try:
        provisioner = build_automation_provisioner()
    except RuntimeError as exc:
        # 🔒 prod 에서 `STOREOS_SERVICE_DSN` 이 없으면 빌더가 예외를 낸다. 트레이스백으로
        #    끝내면 로그에 원인이 파묻히므로, 이미 있는 종료코드 어휘로 말한다.
        _log.error("자동화 프로비저너를 조립할 수 없습니다 — %s", exc)
        return EXIT_NOT_CONFIGURED
    if provisioner is None:
        # ⚠️ 스케줄러는 떴는데 프로비저너가 없다 = `STOREOS_SERVICE_DSN` 미설정.
        #    발화는 계속한다(이미 등록된 자동화는 돌아야 한다) — 다만 조용하지 않게.
        _log.warning(
            "자동화 프로비저너를 조립할 수 없습니다 — STOREOS_SERVICE_DSN 미설정. "
            "새 매장의 기본 자동화가 등록되지 않습니다."
        )
    else:
        provisioned = provisioner.provision_once()
        _log.info(
            "automation provisioning report %s",
            json.dumps(provisioned, ensure_ascii=False, sort_keys=True),
        )
        if provisioned.get("errors"):
            errors.append("provisioning")

    report = scheduler.run_once()
    # 🔒 계량과 실패한 자동화 id 만 남긴다 — 매장 데이터는 로그에 넣지 않는다.
    _log.info(
        "automation scheduler report %s", json.dumps(report, ensure_ascii=False, sort_keys=True)
    )
    if report.get("errors"):
        errors.append("scheduling")
    return EXIT_AUTOMATION_ERRORS if errors else EXIT_OK


if __name__ == "__main__":  # pragma: no cover — 진입점
    raise SystemExit(main(sys.argv[1:]))
