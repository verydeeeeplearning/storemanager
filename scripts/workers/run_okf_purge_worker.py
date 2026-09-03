"""OKF 파기 워커 진입점 — `purge_pending` 잡을 실제로 소비한다 (PLAN_32 §3 · #7).

    uv run python scripts/workers/run_okf_purge_worker.py

## 왜 이 파일이 생겼나 (실측 2026-08-18)

파기 기계장치는 전부 있었는데 **셋을 순서대로 부르는 production 코드가 0건**이었다:
`delete()` 가 행을 `purge_pending` 으로 표시하고, `claim_pending_purge_job`·
`purge_doc_index_job`·`finish_purge` 가 각자 자리에 있었지만, 그 순서를 아는 것은
`ingest_queue.py:117` 의 **docstring 뿐**이었다. 결과는 조용하다 — 파기 요청이 접수되고
표시되지만 **KP 인덱스의 문서는 영원히 남는다.**

⚠️ `deploy/local/ingest-worker/Dockerfile` 은 이미 있었지만 `WORKDIR /app` 에서 끝났다 —
이미지는 있고 **돌릴 루프가 없었다.**

## 무엇이 필요한가

- **`STOREOS_SERVICE_DSN`**(또는 `STOREOS_MIGRATION_DSN`) — 파기 claim 은 **전 테넌트**를
  본다(RLS 우회 소유자 롤). 🔒 app DSN 으로 폴백하지 않는다: 폴백이 있으면 "설정 누락" 이
  "동작" 이 되고, 그 동작은 자기 테넌트만 보며 조용히 0건으로 끝난다.
- **`KP_DATABASE_URL`** — LightRAG 4-store 가 있는 kp-db. 실제 인덱스 파기 대상.

## ⚠️ 이 진입점은 파기만 돌린다 — 인입 drain 은 handler 가 없다

인입은 **별도 진입점**이 소유한다 — `scripts/workers/run_okf_ingest_worker.py`(2026-08-18).
둘을 한 프로세스로 합치지 않는 이유는 실패 반경이 다르기 때문이다: 인입은 모델을 부르고
분 단위로 걸리는데 그 뒤에 파기가 줄 서면 **GDPR 파기가 임베딩을 기다린다.**

**파기는 비용이 0이라** 인입의 회계 결정((c))을 기다리지 않고 먼저 이었다.
"""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.batch_env import (  # noqa: E402
    ServiceConnFactory,
    resolve_service_dsn,
)
from src.infrastructure.okf.ingest_worker import drain_purge_jobs  # noqa: E402

# 한 번의 실행이 처리할 상한. 주기는 스케줄러가 소유한다(Cloud Run Job · PLAN_34 A.12).
MAX_JOBS_PER_RUN = 100


def _never_embeds(*_args: Any, **_kwargs: Any) -> Any:
    """🔒 파기는 임베딩을 만들지 않는다 — 부르면 **터진다.**

    LightRAG 인스턴스 구성에 `embedding_func` 자리가 필요할 뿐이고 `adelete_by_doc_id` 는
    그것을 쓰지 않는다. 여기에 조용한 대역(0 벡터 등)을 넣으면 파기 중 임베딩이 일어나도
    아무도 모른다 — 비용이 새고, 더 나쁘게는 파기 대상 문서가 다시 모델로 나간다.
    """
    raise AssertionError("파기 경로에서 임베딩이 호출됐다 — 결함이다(비용·재유출)")


def _never_prompts(*_args: Any, **_kwargs: Any) -> Any:
    """같은 이유로 LLM 도 부르면 터진다."""
    raise AssertionError("파기 경로에서 LLM 이 호출됐다 — 결함이다")


def _build_purge_handler(kp_dsn: str) -> Any:
    """실제 KP 인덱스 파기 — `lightrag` 는 워커 이미지에만 있으므로 지연 import."""
    import asyncio

    from src.infrastructure.okf.ingest_processor import purge_doc_index_job

    def _purge(job: Any) -> None:
        asyncio.run(
            purge_doc_index_job(
                dict(job),
                kp_dsn=kp_dsn,
                llm_model_func=_never_prompts,
                embedding_func=_never_embeds,
                # 스키마가 1536 으로 고정돼 있다(`kp_migrations/0001_okf.sql`). 파기는 이 값을
                # 쓰지 않지만 인스턴스 구성이 요구한다.
                embedding_dim=1536,
            )
        )

    return _purge


def main() -> int:
    dsn = resolve_service_dsn()
    if not dsn:
        print(
            "STOREOS_SERVICE_DSN(또는 STOREOS_MIGRATION_DSN) 미설정 — 실행하지 않는다. "
            "app DSN 으로 폴백하면 파기 claim 이 자기 테넌트만 보고 조용히 0건이 된다.",
            file=sys.stderr,
        )
        return 2
    kp_dsn = os.environ.get("KP_DATABASE_URL", "").strip()
    if not kp_dsn:
        print("KP_DATABASE_URL 미설정 — 파기할 인덱스를 못 찾는다.", file=sys.stderr)
        return 2

    worker_id = f"purge-{socket.gethostname()}-{os.getpid()}"
    conn = ServiceConnFactory(dsn)()
    try:
        result = drain_purge_jobs(
            conn,
            purge=_build_purge_handler(kp_dsn),
            worker_id=worker_id,
            max_jobs=MAX_JOBS_PER_RUN,
        )
    finally:
        conn.close()

    print(f"claimed={result.claimed} purged={result.purged} failed={result.failed}")
    # 🔒 실패가 있으면 0 이 아니다 — 스케줄러가 조용한 실패를 성공으로 세면 안 된다.
    return 1 if result.failed else 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main())
