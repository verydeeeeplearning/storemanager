"""OKF 인입 워커 진입점 — `pending` 잡을 실제로 LightRAG 로 넣는다 (PLAN_32 A10).

    uv run python scripts/workers/run_okf_ingest_worker.py

파기 워커(`run_okf_purge_worker.py`)의 쌍이다. 둘을 한 스크립트로 합치지 않는 이유는
**실패 반경**이 다르기 때문이다 — 인입은 모델을 부르고 비용이 들며 몇 분씩 걸리지만,
파기는 비용 0에 즉시 끝난다. 인입이 느려도 파기가 밀리면 안 된다(GDPR).

## 무엇이 필요한가

- **`STOREOS_SERVICE_DSN`**(또는 `STOREOS_MIGRATION_DSN`) — 잡 claim 은 **전 테넌트**를 본다.
  🔒 app DSN 으로 폴백하지 않는다: 폴백은 "설정 누락" 을 "조용히 0건" 으로 바꾼다.
- **`KP_DATABASE_URL`** — LightRAG 4-store 가 있는 kp-db.
- **Supabase Storage** (`SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY`) — 원본 바이트를 되읽는다.
- **`OPENAI_API_KEY`** + 인입 run context 전제 — 없으면 콜백 조립이 `None` 이고 여기서 멈춘다.

⚠️ 모든 전제를 **먼저** 확인하고 나서 claim 한다. 순서를 뒤집으면 잡을 집어 `attempts` 를
올려 놓고 조립에 실패하는 일이 반복돼, 설정 실수가 **재시도 예산을 태워** 종단 실패로 굳는다.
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
from src.infrastructure.composition import (  # noqa: E402
    build_okf_ingest_callbacks,
    build_storage_adapter,
    resolve_at_rest_key,
)
from src.infrastructure.okf.ingest_handler import build_ingest_handler  # noqa: E402
from src.infrastructure.okf.ingest_worker import drain_ingest_jobs  # noqa: E402

# 한 번 돌고 끝난다(Cloud Run Job 실행 모델). 인입은 잡당 수십 초~분이라 파기보다 작게 잡는다.
MAX_JOBS_PER_RUN = 20


def main(*, revisions_only: bool = False) -> int:
    dsn = resolve_service_dsn()
    if not dsn:
        print(
            "STOREOS_SERVICE_DSN(또는 STOREOS_MIGRATION_DSN) 미설정 — 실행하지 않는다. "
            "app DSN 으로 폴백하면 claim 이 자기 테넌트만 보고 조용히 0건이 된다.",
            file=sys.stderr,
        )
        return 2
    from src.infrastructure.persistence.document_revisions import drain_document_revisions

    conn_factory = ServiceConnFactory(dsn)
    if revisions_only:
        with conn_factory() as conn:
            processed = drain_document_revisions(conn, max_jobs=MAX_JOBS_PER_RUN)
        print(f"document_revisions_handled={processed}")
        return 0
    kp_dsn = os.environ.get("KP_DATABASE_URL", "").strip()
    if not kp_dsn:
        print("KP_DATABASE_URL 미설정 — 색인할 곳을 못 찾는다.", file=sys.stderr)
        return 2

    storage = build_storage_adapter()
    if storage is None:
        print(
            "스토리지 어댑터 미조립(SUPABASE_URL/SERVICE_ROLE_KEY) — 원본을 못 읽는다.",
            file=sys.stderr,
        )
        return 2

    callbacks = build_okf_ingest_callbacks(state_conn_factory=conn_factory)
    if callbacks is None:
        print(
            "인입 콜백 미조립 — OPENAI_API_KEY·임베딩 라우트·run context 전제를 확인하라. "
            "🔒 여기서 멈추는 것이 맞다: 잡을 집고 나서 실패하면 재시도 예산만 태운다.",
            file=sys.stderr,
        )
        return 2

    # at-rest 보관(D9/A10). prod 에서 키가 없으면 여기서 예외로 죽는다 — 개인정보 통제가
    # env 하나 빠뜨린 것으로 조용히 꺼지지 않게 한다.
    at_rest_key = resolve_at_rest_key()

    def _kp_conn() -> Any:
        import psycopg

        return psycopg.connect(kp_dsn, autocommit=True)

    handler = build_ingest_handler(
        storage=storage,  # type: ignore[arg-type]  # build_storage_adapter 는 object 를 준다
        kp_dsn=kp_dsn,
        embedding_func=callbacks.embedding_func,
        llm_model_func=callbacks.llm_model_func,
        vision_model_func=callbacks.vision_model_func,
        embedding_dim=callbacks.embedding_dim,
        at_rest_key=at_rest_key,
        # 🔒 at-rest 키와 **무관하게** 넘긴다. 인입 성공 확인이 이 커넥션을 쓰므로
        #    키 유무로 가르면 키를 안 켠 배포에서 확인이 조용히 꺼진다.
        kp_conn_factory=_kp_conn,
    )

    worker_id = f"ingest-{socket.gethostname()}-{os.getpid()}"
    conn = conn_factory()
    try:
        result = drain_ingest_jobs(
            conn, ingest=handler, worker_id=worker_id, max_jobs=MAX_JOBS_PER_RUN
        )
        revisions = drain_document_revisions(conn, max_jobs=MAX_JOBS_PER_RUN)
    finally:
        conn.close()

    print(
        f"claimed={result.claimed} processed={result.processed} "
        f"retryable={result.retryable} failed={result.failed} "
        f"document_revisions_handled={revisions}"
    )
    # 🔒 종단 실패만 비-0이다. `retryable` 은 다음 실행이 다시 집으므로 실패가 아니다 —
    #    여기서 1을 돌려주면 스케줄러가 정상적인 재시도를 장애로 보고한다.
    return 1 if result.failed else 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main(revisions_only="--revision-only" in sys.argv[1:]))
