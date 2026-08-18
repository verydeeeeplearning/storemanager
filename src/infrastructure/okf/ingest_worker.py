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

## ⚠️ 인입(pending) 잡은 여기서 claim 하지 않는다

의도적이다. 인입은 임베딩 비용이 들고, 그 비용의 회계 주체가 아직 안 정해졌다 —
업로드가 만드는 잡은 `scope="tenant"` 인데 테넌트 예산을 물리려면 capability(→`feature_ids`)
가 필요하고 카탈로그에 인입 종이 없다. 갈래와 근거는
`test/unit/okf/test_ingest_run_context.py::test_the_worker_is_blocked_by_accounting_not_by_gcp`
가 소유한다.

🔒 **claim 해 놓고 실패시키지 않는 이유**: claim 은 `attempts` 를 올린다. 처리 못 할 잡을
집었다 놓으면 재시도 카운터만 오르고 `failed` 로 굳어, 회계가 정해진 뒤에 **되살릴 수 없는
상태**가 된다. 안 집는 것이 정확히 "아직 처리하지 않았다" 를 뜻한다.

## 파기는 비용이 0이라 그 갈래를 기다리지 않는다

`adelete_by_doc_id` 는 임베딩을 만들지 않는다. LightRAG 인스턴스 구성에 `embedding_func`
자리가 필요할 뿐이라, 진입점은 **부르면 터지는 스텁**을 넣는다 — 파기 중 임베딩이 일어나면
그것은 조용히 넘어갈 일이 아니라 결함이다([[hard-fail-default-needs-a-supplier]]).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.infrastructure.okf.ingest_processor import claim_pending_purge_job, finish_purge

# 실제 KP 파기 — LightRAG 호출은 워커 이미지에만 있으므로 주입 경계로 둔다(로컬 테스트 가능).
PurgeHandler = Callable[[Mapping[str, Any]], None]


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
            purge(job)
        except Exception as exc:  # noqa: BLE001 - 한 잡의 실패가 drain 전체를 죽이지 않는다
            failed += 1
            record_purge_failure(conn, str(job["track_id"]), exc)
            continue
        finish_purge(conn, str(job["track_id"]))
        purged += 1
    return PurgeDrainResult(claimed=claimed, purged=purged, failed=failed)
