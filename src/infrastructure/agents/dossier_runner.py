"""큐에 오른 dossier 조사 job을 하나 집어 실행한다 (PLAN_45 Phase 3.5b · C7).

생산자(`dossier_producer`)는 tick 안에서만 job을 만들 수 있다(트리거가 리스를 요구).
반대로 **실행은 tick 밖**이어야 한다 — `timeout_seconds`가 최대 24시간인데 run lease는
최대 1시간이라 부모 tick 안에서 끝낼 수 없다(0033이 async를 전제한 이유).

**한 번에 한 건만 집는다.** 워커 루프·동시성·스케줄은 호출자(PLAN_34 Cloud Run Job)의
몫이고, 여기서는 "집어서 · 돌리고 · 결과를 남긴다"만 한다. 그래야 이 단위를 그대로
테스트할 수 있다.

🔒 **transcript는 Postgres에 넣지 않는다.** `deep_agent_results`는 content-addressed
참조·digest·bounded usage·provenance만 받는다(0033 주석). 본문은 Storage에 두고 ref만
남긴다 — 그래서 `result_ref`는 `storage:`로 시작해야 하고 store가 이를 강제한다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.errors import DomainError
from src.infrastructure.agents.deep_agent_jobs import USAGE_KEYS


class DossierRunFailed(DomainError):
    """조사 실행이 실패했다 — **원본 메시지를 싣지 않는다**.

    도너 노드·서드파티 예외 메시지에는 매장 데이터가 섞일 수 있다. 워커 로그와
    `error_code`는 종류만 남긴다(`tick_driver.AgentNodeFailure`와 같은 규칙).
    """


DraftRunner = Callable[[Mapping[str, Any]], "DossierDraftResult"]
"""(job row) -> 초안 결과. 도너 그래프 구동을 주입한다 — 러너는 lifecycle만 안다."""


@dataclass(frozen=True)
class DossierDraftResult:
    """조사 산출 — **참조와 계량만**. 본문은 여기 오지 않는다."""

    result_ref: str
    output_digest: str
    provenance_refs: tuple[str, ...]
    artifact_refs: tuple[str, ...] = ()
    usage: Mapping[str, int] | None = None

    def bounded_usage(self) -> dict[str, int]:
        """store 정본 키만, **전부** 채워 남긴다.

        store는 `set(usage) == USAGE_KEYS`를 요구한다 — 일부만 주면 거부된다(실측).
        모르는 키는 버리고 빠진 키는 0으로 채운다.
        """
        raw = self.usage or {}
        return {key: int(raw.get(key, 0)) for key in sorted(USAGE_KEYS)}


@dataclass(frozen=True)
class DossierJobRunner:
    """queued job 하나를 claim → 구동 → complete/fail 한다."""

    store: Any
    """`PostgresDeepAgentJobStore` 자리."""
    run_draft: DraftRunner
    worker_id: str

    def run_once(self, scope: Any) -> str | None:
        """집을 게 있으면 실행하고 job_id를, 없으면 `None`을 돌려준다."""
        job = self.store.claim_next(worker_id=self.worker_id, scope=scope)
        if job is None:
            return None
        job_id = str(job["job_id"])
        try:
            draft = self.run_draft(job)
        except Exception as exc:
            # 🔒 실패를 완료로 위장하지 않는다. 사유는 **종류만** 남긴다.
            # `timed_out`·`budget_exhausted`는 별도 terminal이라 여기서 쓰지 않는다 —
            # 그 판정은 예외 종류가 아니라 예산/시한 소유자(도너 미들웨어·store)가 한다.
            self.store.fail(
                job_id=job_id,
                worker_id=self.worker_id,
                status="failed",
                error_code=_error_code(exc),
                scope=scope,
            )
            raise DossierRunFailed(f"dossier job failed ({type(exc).__name__})") from None
        self.store.complete(
            job_id=job_id,
            worker_id=self.worker_id,
            result_ref=draft.result_ref,
            output_schema_ref=str(job["output_schema_ref"]),
            output_digest=draft.output_digest,
            artifact_refs=draft.artifact_refs,
            provenance_refs=draft.provenance_refs,
            usage=draft.bounded_usage(),
            scope=scope,
        )
        return job_id


def _error_code(exc: Exception) -> str:
    """예외 종류를 store가 받는 error_code 문법으로 옮긴다(영문/숫자/._- 만)."""
    name = type(exc).__name__
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)
    return (safe or "UnknownError")[:120]


def draft_digest(payload: str) -> str:
    """초안 본문의 content digest. 본문 자체는 저장하지 않으므로 이 값이 동일성 근거다."""
    return hashlib.sha256(payload.encode()).hexdigest()
