"""관측 투영 진입점 — Cloud Run Job 이 주기적으로 치는 명령 (PLAN_60 P2.6 · 진단 A7).

    uv run python scripts/workers/refresh_agent_observations.py

## 🔴 이 파일이 없어서 에이전트가 매장을 몰랐다

에이전트의 사실 입력은 제품 표가 아니라 `agent_store` 다. 그런데 그 네 접두사에 쓰는
production 코드가 **0건**이었다(실측 2026-08-29, AST) — 투영기도 읽기도 실물이 있는데
둘을 이어 부르는 곳이 **시연 시드 하나뿐**이었다.

⚠️ 그래서 데모에서는 표가 차 있고 프로덕션에서는 비어, **같은 코드가 환경에 따라 다른
제품**이 됐다. 부재보다 나쁘다 — 부재는 최소한 일관되게 없다. 그리고 증상이 오류가
아니라 **침묵**이다: 도구가 `absent` 를 돌려주고 지시문이 *"확인 불가 → 알리지 않음"*
을 택한다([[readers-without-a-writer]]).

## 🔒 왜 `/tick` 이 아니라 별도 Job 인가

투영을 tick 안에서 하면 run 이 **자기 사실을 만들어 자기가 읽는다** — 관측이 아니라
자기충족이다. 게다가 `StoreObservations` 의 `freshness_hours` 창과 `stale_sources`
(*"수집이 3주 멈췄다"* 를 잡는 장치)가 통째로 죽은 코드가 된다. 읽기 직전에 매번 새로
쓰면 관측은 결코 낡지 않기 때문이다.

🔴 **처음엔 tick 안에 넣었다가 되돌렸다.** `test_donor_reachability.py` 가 그 판단을
먼저 적어 두고 있었고(*"제품 진입점은 주기 실행 Job"*), 형제 워커
(`scripts/workers/run_dossier_worker.py`)가 같은 모양을 이미 보여 주고 있었다.

## ⚠️ 이 Job 은 **둘**을 한다 (PLAN_61 P6.10 부터)

① 에이전트 사실 투영(`agent_store`) ② 기준 관측(`work_item_groundings` 의 `OBSERVED`).
둘 다 *"관측을 정리한다"* 이고 주기(15분)도 맞다. 새 Job 을 만들지 않은 것은 의도다 —
계획서가 6.9 에 적은 경고가 여기에도 걸린다: *"새 진입점을 만들면 둘 중 하나만 도는
날이 온다."*

🔒 **둘의 실패를 섞지 않는다.** 각자 보고를 남기고, 어느 쪽이든 테넌트 실패가 있으면
종료 코드 1 이다.

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 순회가 끝났다. **투영 0건도 성공이다** — 매장이 없는 테넌트가 정상이다 |
| 1 | 테넌트 하나 이상이 실패했다(격리했지만 조용히 넘기지 않는다) |
| 2 | 워커를 조립할 수 없다 — DSN 미설정. **실행하지 않았다** |

> 🔒 **2 와 0 을 가른다.** 조립 실패를 0 으로 끝내면 *"돌았는데 옮길 것이 없었다"* 와
> 구별되지 않고, 그 구별이 정확히 이 결함이 안 보인 이유다
> (`[[register-gaps-as-sensors]]` · `[[red-gate-hides-defects]]`).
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
    build_observation_projection_worker,
    build_standard_observation_worker,
)

_log = logging.getLogger("observation_projection")

EXIT_OK = 0
EXIT_TENANT_ERRORS = 1
EXIT_NOT_CONFIGURED = 2


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    worker = build_observation_projection_worker()
    if worker is None:
        # ⚠️ prod 에서는 여기 오지 않는다 — 빌더가 예외를 낸다. 이 경로는 개발용이다.
        _log.error(
            "관측 투영 워커를 조립할 수 없습니다 — DATABASE_URL·STOREOS_SERVICE_DSN 을 "
            "확인하십시오. 실행하지 않았습니다."
        )
        return EXIT_NOT_CONFIGURED
    report = worker.run_once()
    # 🔒 계량만 남긴다 — 매장 이름·점검 내용은 로그에 넣지 않는다.
    _log.info(
        "observation projection report %s",
        json.dumps(report, ensure_ascii=False, sort_keys=True),
    )

    failed = bool(report.get("errors"))
    standards = build_standard_observation_worker()
    if standards is None:
        # ⚠️ prod 에서는 여기 오지 않는다 — 빌더가 예외를 낸다.
        _log.error(
            "기준 관측 워커를 조립할 수 없습니다 — 이번 실행에서 기준은 갱신되지 않았습니다."
        )
        return EXIT_NOT_CONFIGURED
    standards_report = standards.run_once()
    # ⚠️ 0건이 두 뜻이라 셋을 갈라 남긴다 — *"기준이 다 자랐다"* 와 *"아무도 점검을
    #    안 한다"* 가 같은 로그가 되면 안 된다([[zero-firings-looks-like-idle]]).
    _log.info(
        "standard observation report %s",
        json.dumps(standards_report, ensure_ascii=False, sort_keys=True),
    )
    failed = failed or bool(standards_report.get("errors"))
    return EXIT_TENANT_ERRORS if failed else EXIT_OK


if __name__ == "__main__":  # pragma: no cover — 진입점
    raise SystemExit(main(sys.argv[1:]))
