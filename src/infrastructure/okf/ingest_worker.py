"""인입 워커 루프 — 파기 잡을 실제로 소비한다 (PLAN_32 §3 · #7 full lifecycle).

## 🔴 왜 이 파일이 생겼나 (실측 2026-08-18)

파기 기계장치는 **전부 있었는데 아무도 돌리지 않았다.**

    PostgresKnowledgeIngestion.delete()  → 행을 `purge_pending` 으로 표시   ✅ 있다
    claim_pending_purge_job()            → 원자 claim(SKIP LOCKED)          ✅ 있다
    purge_doc_index_job()                → LightRAG adelete_by_doc_id       ✅ 있다
    finish_purge()                       → 행 제거로 lifecycle 종결          ✅ 있다
    ────────────────────────────────────────────────────────────────────────
    셋을 순서대로 부르는 production 코드                                    ❌ 0건

`ingest_queue.py:117` 의 docstring 이 그 순서를 **설명만** 하고 있었다. 결과는 조용하다 —
파기 요청은 접수되고 행은 표시되지만 **KP 인덱스의 문서는 영원히 남는다.** GDPR 파기가
"표시됨" 에서 멈춘 것을 관측할 방법이 없었다([[readers-without-a-writer]]의 반대 방향:
쓰는 곳은 있는데 **끝내는 곳**이 없다).

## 인입(pending)도 이제 소비한다 (2026-08-18)

한동안 여기서 인입 잡을 **일부러 집지 않았다** — 임베딩 비용의 회계 주체가 안 정해져
있었기 때문이다. 결정 (c)로 풀렸다: **가공비는 회사가 부담**하고 남용은 매장별 보유량
상한이 막는다(`domain/services/knowledge_quota.py`).

🔒 그때 claim 을 막아 둔 이유는 지금 재시도 설계의 근거이기도 하다 — **claim 이 `attempts`
를 올린다.** 처리 못 할 잡을 집었다 놓으면 재시도 카운터만 오르고 `failed` 로 굳는다.
그래서 실패를 두 갈래로 나눈다(남은 시도가 있으면 리스만 놓고, 없으면 종단 실패).

## 파기는 비용이 0이라 그 갈래를 기다리지 않았다

`adelete_by_doc_id` 는 임베딩을 만들지 않는다. LightRAG 인스턴스 구성에 `embedding_func`
자리가 필요할 뿐이라, 진입점은 **부르면 터지는 스텁**을 넣는다 — 파기 중 임베딩이 일어나면
그것은 조용히 넘어갈 일이 아니라 결함이다([[hard-fail-default-needs-a-supplier]]).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.entities.document_revision import DocumentManifest
from src.infrastructure.okf.ingest_processor import (
    admit_purge_job,
    claim_pending_job,
    claim_pending_purge_job,
    finish_purge,
    mark_ingest_failed,
    mark_ingest_processed,
    record_ingest_retry,
)

# 실제 KP 인입·파기 — LightRAG 호출은 워커 이미지에만 있으므로 주입 경계로 둔다
# (그래야 루프를 lightrag 없이 실 DB 로 테스트할 수 있다).
PurgeHandler = Callable[[Mapping[str, Any]], None]
IngestHandler = Callable[[Mapping[str, Any]], DocumentManifest | None]

# 🔒 재시도 예산. `attempts` 컬럼이 이미 있고 claim 이 그것을 올린다 — 이 숫자는 *몇 번*
#    시도한 뒤 종단 실패로 볼지를 정한다. 일시 장애(네트워크·모델 5xx)를 영구 실패로
#    굳히지 않으면서, 못 읽는 문서가 영원히 되돌아오지 않게 한다.
MAX_INGEST_ATTEMPTS = 3


@dataclass(frozen=True)
class PurgeDrainResult:
    """한 번의 drain 결과. `claimed == purged + failed` 가 항상 성립한다."""

    claimed: int = 0
    purged: int = 0
    failed: int = 0


def record_purge_failure(conn: Any, track_id: str, exc: BaseException) -> None:
    """실패 사유를 남긴다 — **예외 클래스 이름만.**

    🔒 메시지 본문을 적지 않는 이유: 파기 대상 문서의 조각(경로·본문 일부)이 예외 문자열에
    섞여 들어올 수 있다. 파기하려는 데이터를 파기 실패 로그에 남기면 앞뒤가 맞지 않는다.
    """
    conn.execute(
        "UPDATE okf_ingest_jobs SET error = %s, updated_at = now() WHERE track_id = %s",
        (type(exc).__name__, track_id),
    )
    conn.commit()


def drain_purge_jobs(
    conn: Any,
    *,
    purge: PurgeHandler,
    worker_id: str,
    max_jobs: int = 50,
) -> PurgeDrainResult:
    """`purge_pending` 잡을 최대 `max_jobs` 건 소비한다. service-role 연결이 필요하다.

    실패한 잡은 **되돌리지 않는다** — `purging` 상태로 리스(10분)를 안고 남는다. 리스가
    만료되면 `claim_pending_purge_job` 이 다시 집으므로 크래시가 스스로 낫고, 같은 drain
    안에서는 리스가 살아 있어 같은 잡을 두 번 잡지 않는다(무한 루프 방지).
    """
    claimed = purged = failed = 0
    for _ in range(max_jobs):
        job = claim_pending_purge_job(conn, worker_id)
        if job is None:
            break
        claimed += 1
        try:
            admission_id = admit_purge_job(conn, job, worker_id=worker_id)
            purge(job)
        except Exception as exc:  # noqa: BLE001 - 한 잡의 실패가 drain 전체를 죽이지 않는다
            failed += 1
            record_purge_failure(conn, str(job["track_id"]), exc)
            continue
        finish_purge(conn, str(job["track_id"]), admission_id=admission_id)
        purged += 1
    return PurgeDrainResult(claimed=claimed, purged=purged, failed=failed)


@dataclass(frozen=True)
class IngestDrainResult:
    """한 번의 drain 결과. `claimed == processed + retryable + failed` 가 성립한다."""

    claimed: int = 0
    processed: int = 0
    retryable: int = 0
    failed: int = 0


def drain_ingest_jobs(
    conn: Any,
    *,
    ingest: IngestHandler,
    worker_id: str,
    max_jobs: int = 50,
    max_attempts: int = MAX_INGEST_ATTEMPTS,
) -> IngestDrainResult:
    """`pending` 잡을 최대 `max_jobs` 건 소비한다. service-role 연결이 필요하다.

    ## 실패를 두 갈래로 나눈다

    - **남은 시도 있음** → 사유만 적고 `processing` 인 채로 둔다. 리스가 만료되면 다음
      실행이 다시 집으므로 일시 장애를 영구 실패로 굳히지 않고, 남은 리스 시간이 backoff
      가 된다. 🔒 리스를 여기서 만료시키면 **같은 drain 이 즉시 다시 집어** 재시도 예산을
      한 실행에서 태운다(실측으로 잡았다).
    - **남은 시도 없음** → `failed`(종단). 못 읽는 문서가 큐를 영원히 돌지 않게 한다.

    🔒 **claim 이 `attempts` 를 올린다.** 그래서 여기서는 세지 않고 claim 이 돌려준 값을
    읽는다 — 두 곳에서 세면 재시도 예산이 조용히 두 배가 된다.

    ⚠️ 한 잡의 실패가 drain 을 죽이지 않는다. 죽으면 나쁜 문서 하나가 인입 큐 전체를 잠근다.
    """
    claimed = processed = retryable = failed = 0
    for _ in range(max_jobs):
        job = claim_pending_job(conn, worker_id)
        if job is None:
            break
        claimed += 1
        track_id = str(job["track_id"])
        try:
            manifest = ingest(job)
            mark_ingest_processed(conn, track_id, manifest=manifest, worker_id=worker_id)
        except Exception as exc:  # noqa: BLE001 - 한 잡의 실패가 전체를 죽이지 않는다
            reason = type(exc).__name__
            # `attempts` 는 claim 이 이미 올렸다 — 이 값이 "지금까지 몇 번 시도했나" 다.
            attempts = int(job.get("attempts") or 0)
            if attempts >= max_attempts:
                failed += 1
                mark_ingest_failed(conn, track_id, reason)
            else:
                retryable += 1
                record_ingest_retry(conn, track_id, reason)
            continue
        processed += 1
    return IngestDrainResult(
        claimed=claimed, processed=processed, retryable=retryable, failed=failed
    )
