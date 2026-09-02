"""지원금 공고 인입 배치 진입점 — Cloud Run Job이 주기적으로 치는 명령 (PLAN_47 Phase 4.1).

    uv run python scripts/workers/run_grants_ingest.py

## 왜 이 파일이 생겼나 (실측 2026-08-16)

`composition.ingest_bizinfo_grants`는 구현·라이브 테스트(`test_bizinfo_ingest_live.py`)가
다 있는데 **부르는 것이 0건**이었다. `run_source_watch`(B7)와 **완전히 같은 부류**다 —
`test_source_watch_live.py:32`가 그것을 이미 적어 뒀다: *"자매 진입점
`ingest_bizinfo_grants`·`ingest_law`도 같은 상태다."*

감시(`run_source_watch`)는 **무엇이 바뀌었는지**를 보고, 인입(여기)은 **그 내용을 적재**한다.
감시만 돌면 신선도는 갱신되지만 `grants_catalog`가 비어 MON-03이 매칭할 대상이 없다.

## 🔒 소유자 롤이어야 하는 이유

`grants_catalog`는 **전역 행**(tenant 없음)이라 app 롤은 RLS WITH CHECK에서 INSERT가 막힌다.
그게 설계다. DSN 규칙은 `src/infrastructure/batch_env.py`가 소유하고, **app DSN으로
폴백하지 않는다** — 폴백하면 "설정 누락"이 "0건 수집"이라는 조용한 동작이 된다.

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 인입이 성공했다(신규 0건이어도 성공이다 — 공고가 없는 날이 있다) |
| 1 | 인입이 실패했다 |
| 2 | service-role DSN 미설정 — 실행하지 않았다 |

> ⚠️ **"신규 0건"과 "수집 실패"를 가르는 것은 이 스크립트가 아니라 `run_source_watch`의
> 신선도 축이다.** 여기서 0건을 실패로 만들면 공고가 없는 날마다 Job이 빨개진다.
> 대신 예외는 **삼키지 않는다** — 실패는 실패로 끝난다.

> ✅ 자매 진입점 `ingest_law`(법령 인입)는 **`scripts/workers/run_law_ingest.py`로 생겼다**
> (2026-08-18). 여기 적혀 있던 *"OKF 어댑터 조립이 더 필요하다"*가 정확히 그 일이었다 —
> `run_context` 공급자 부재 + 전역 코퍼스의 임베딩 테넌트 대조, 두 겹이었다.
>
> ⚠️ **0건의 뜻이 서로 다르다.** 여기(공고)는 0건이 정상이지만 법령은 정적이라 0조문이
> 곧 고장이다. 그래서 그쪽 스크립트는 0을 실패로 센다 — 같은 배치라고 같은 규칙을
> 복사하면 한쪽이 자기 실패를 숨긴다.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.batch_env import (  # noqa: E402
    ServiceConnFactory,
    resolve_service_dsn,
    service_dsn_missing_message,
)
from src.infrastructure.composition import ingest_bizinfo_grants as _ingest  # noqa: E402

DEFAULT_ROWS = 100
DEFAULT_MAX_PAGES = 1


def _extracted_at() -> str:
    """인입 시각. 상류 응답이 아니라 **우리 시계**가 소유한다(provenance 고정)."""
    return datetime.now(UTC).isoformat()


def main(argv: Sequence[str] | None = None) -> int:
    del argv  # 인자를 받지 않는다 — 소스·페이지 상한은 코드가 소유한다.

    dsn = resolve_service_dsn()
    if not dsn:
        print(service_dsn_missing_message(), file=sys.stderr)
        return 2

    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.persistence.tenant_scope import NoTenantScope

    factory = ServiceConnFactory(dsn)
    try:
        report = _ingest(
            repo=PostgresStateRepository(factory),
            scope=NoTenantScope(),
            extracted_at=_extracted_at(),
            rows=int(os.environ.get("BIZINFO_INGEST_ROWS") or DEFAULT_ROWS),
            max_pages=int(os.environ.get("BIZINFO_INGEST_MAX_PAGES") or DEFAULT_MAX_PAGES),
        )
    except Exception as exc:  # noqa: BLE001 - Job 경계에서 종류만 남긴다
        # 🔒 원본 메시지를 싣지 않는다 — 상류 예외에 매장/크레덴셜 조각이 섞일 수 있다.
        print(f"기업마당 인입 실패 ({type(exc).__name__})", file=sys.stderr)
        return 1

    print(f"[grants-ingest] {report}")
    return 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main(sys.argv[1:]))
