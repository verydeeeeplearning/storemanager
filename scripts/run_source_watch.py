"""소스 감시 배치 진입점 — Cloud Run Job이 주기적으로 치는 명령 (PLAN_47 B7).

    uv run python scripts/run_source_watch.py

## 왜 이 파일이 생겼나 (실측 2026-08-16)

`composition.run_source_watch`(쓰는 축)와 `run_source_health_check`(읽는 축)는 둘 다
구현·테스트가 완비돼 있었다. 그런데 **읽는 축만 배선돼 있었다**:

    composition.py:2311   stale_sources_for=lambda: run_source_health_check(...)   ← 배선됨
    composition.py:846    run_source_watch(...)                                    ← 호출자 0건

판정만 돌고 갱신이 안 도니 모든 소스가 `_SOURCE_STALE_AFTER=48h`를 넘겨 **영구 stale**이
된다. 그리고 상시 참인 경보는 곧 무시된다 — 진짜로 수집이 멈춘 날에도 아무도 안 본다.

문서(`PLAN_34`)는 "주기 호출은 Cloud Run Job이 소유한다"고 적었지만, **칠 명령이 없었다.**
스케줄러를 만들어도 부를 대상이 없다.

## 🔒 service-role 이어야 하는 이유

`watch_source_health`·`watch_detection_queue`는 전역 행(tenant 없음)이고 `app` 롤에는
**SELECT만** 있다(`0073_source_watch_health.sql:65-66`). 그게 설계다 — 에이전트 경로가
헬스를 쓸 수 있으면 낡은 소스를 신선하다고 기록한 뒤 "공고 없음"을 단정할 수 있다.

그래서 이 스크립트는 **app DSN으로 폴백하지 않는다.** 폴백이 있으면 "설정 누락"이
"동작"이 되고, 그 동작은 실패가 아니라 침묵이다.

DSN은 다음 순서로 찾는다(둘 다 소유자 롤):

| env | 비고 |
|---|---|
| `STOREOS_SERVICE_DSN` | 플랫폼 배치 전용으로 분리하고 싶을 때 |
| `STOREOS_MIGRATION_DSN` | **실제로 배포된 소유자 롤 시크릿**(`backend-deploy.yml`) |

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 모든 소스가 성공했고 신선도 시각이 갱신됐다 |
| 1 | 소스 중 하나 이상이 실패했거나 **하나도 돌지 않았다** |
| 2 | service-role DSN 미설정 — 실행하지 않았다 |

🔒 **실패를 0으로 끝내지 않는다.** 초록으로 끝나면 Job은 성공인데 stale은 계속된다 —
정확히 이 파일이 생기기 전 상태다.

> 자매 진입점(`ingest_bizinfo_grants`·`ingest_law`)도 같은 상태다 — src 안에 함수만 있고
> 주기 호출자가 없다. 그쪽은 `repo`/`scope`/OKF 어댑터 조립이 더 필요해 이 스크립트에
> 묶지 않았다. **없는 것을 있는 척하지 않으려고 남겨 적는다.**
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.composition import run_source_watch as _run_watch  # noqa: E402

SERVICE_DSN_ENV = ("STOREOS_SERVICE_DSN", "STOREOS_MIGRATION_DSN")


class ServiceConnFactory:
    """DSN을 들고 다니는 커넥션 팩토리.

    `lambda: psycopg.connect(dsn)` 대신 클래스인 이유는 **테스트가 어떤 DSN으로 만들어졌는지
    볼 수 있어야** 하기 때문이다. 람다는 이음매를 불투명하게 만든다 — app DSN을 넘겨도
    호출자 테스트는 통과한다.
    """

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def __call__(self) -> Any:
        import psycopg

        return psycopg.connect(self.dsn)


def resolve_service_dsn(env: dict[str, str] | None = None) -> str | None:
    """소유자 롤 DSN. 🔒 app DSN(`DATABASE_URL`·`STOREOS_APP_DSN`)은 **보지 않는다**."""
    source = os.environ if env is None else env
    for key in SERVICE_DSN_ENV:
        value = (source.get(key) or "").strip()
        if value:
            return value
    return None


def main(argv: Sequence[str] | None = None) -> int:
    del argv  # 인자를 받지 않는다 — 감시 대상은 코드의 레지스트리가 소유한다.

    dsn = resolve_service_dsn()
    if not dsn:
        print(
            "service-role DSN 미설정 — 배치를 실행하지 않았다. "
            f"{' 또는 '.join(SERVICE_DSN_ENV)} 를 설정하라. "
            "app DSN(DATABASE_URL·STOREOS_APP_DSN)으로는 watch_* 를 쓸 수 없다(0073 GRANT).",
            file=sys.stderr,
        )
        return 2

    outcomes = _run_watch(service_conn_factory=ServiceConnFactory(dsn))

    if not outcomes:
        print(
            "소스를 하나도 실행하지 못했다 — 감시 레지스트리가 비었거나 조립이 실패했다.",
            file=sys.stderr,
        )
        return 1

    failed = [o for o in outcomes if getattr(o, "error", None)]
    for outcome in outcomes:
        error = getattr(outcome, "error", None)
        status = f"FAILED {error}" if error else f"ok detected={getattr(outcome, 'detected', 0)}"
        print(f"[source-watch] {getattr(outcome, 'source_id', '?')}: {status}")

    if failed:
        print(
            f"{len(failed)}/{len(outcomes)} 소스 실패 — 신선도가 갱신되지 않았다.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main(sys.argv[1:]))
