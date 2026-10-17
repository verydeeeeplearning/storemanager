"""MON-03 조사 워커 진입점 — Cloud Run Job 이 주기적으로 치는 명령 (PLAN_60 P1.3).

    uv run python scripts/workers/run_dossier_worker.py

## 🔒 왜 `/tick` 이 아니라 별도 Job 인가

`deep_agent_jobs.timeout_seconds` 는 최대 **24시간**인데 run lease 는 최대 1시간이다.
tick 안에서 조사를 끝내는 설계는 `0033` 스키마가 이미 배제했고, 코드 두 곳이 독립으로
그렇게 적고 있었다(`dossier_runner.py:5` · `dossier_draft_seam.py:10`). 근거가 취향이
아니라 **물리**다.

## 🔴 이 파일이 없어서 조사가 아무 데서도 돌지 않았다

`DossierJobRunner` 는 실물이 있는데 **호출자가 0건**이었다(실측 2026-08-28). 반대편
`build_tick_runtime` 은 prod 에서 `deep_agent_runtime` 을 요구했는데 그것을 **넘겨주는
production 코드도 0건**이었다. 양쪽 다 미배선이라, F06 케이스는
`dossier_researching` 에 들어간 뒤 **영원히 그 상태**였다.

⚠️ 그 증상은 오류가 아니라 **조용함**이다 — 점주 화면에서 "조사 중" 이 끝나지 않는다.

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 순회가 끝났다. **처리 0건도 성공이다** — 큐가 비는 것이 정상 상태다 |
| 1 | 테넌트 하나 이상이 실패했다(격리했지만 조용히 넘기지 않는다) |
| 2 | 워커를 조립할 수 없다 — DSN·저장소·모델 게이트웨이 미설정. **실행하지 않았다** |

> 🔒 **2 와 0 을 가른다.** 조립 실패를 0 으로 끝내면 *"돌았는데 할 일이 없었다"* 와
> 구별되지 않고, 그 구별이 정확히 이 결함이 6개월간 안 보인 이유다
> (`[[register-gaps-as-sensors]]` · `[[red-gate-hides-defects]]`).
"""

from __future__ import annotations

import json
import logging
import signal
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.composition import build_dossier_worker  # noqa: E402

_log = logging.getLogger("dossier_worker")

EXIT_OK = 0
EXIT_TENANT_ERRORS = 1
EXIT_NOT_CONFIGURED = 2


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    worker = build_dossier_worker()
    if worker is None:
        # ⚠️ prod 에서는 여기 오지 않는다 — 빌더가 예외를 낸다. 이 경로는 개발용이다.
        _log.error(
            "조사 워커를 조립할 수 없습니다 — DATABASE_URL·오브젝트 저장소·모델 "
            "게이트웨이 설정을 확인하십시오. 실행하지 않았습니다."
        )
        return EXIT_NOT_CONFIGURED

    def terminate(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        report = worker.run_once()
        # Report contains refs and counts only; exception bodies never enter telemetry.
        _log.info(
            "dossier worker report %s", json.dumps(report, ensure_ascii=False, sort_keys=True)
        )
        errors = report.get("errors") or []
        return EXIT_TENANT_ERRORS if errors else EXIT_OK
    finally:
        try:
            worker.shutdown()
        finally:
            signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":  # pragma: no cover — 진입점
    raise SystemExit(main(sys.argv[1:]))
