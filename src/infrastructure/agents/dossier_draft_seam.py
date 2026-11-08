"""조사 job 하나를 도너 그래프로 구동해 초안을 만든다 (PLAN_46 Phase 5.3).

`DossierJobRunner`가 lifecycle(claim/complete/fail)을 알고, 이 모듈이 **무엇을 돌릴지**를
안다. 둘을 나눈 이유는 러너를 lifecycle만으로 테스트할 수 있게 하기 위해서다.

🔒 **본문은 Postgres에 넣지 않는다.** `deep_agent_results`는 content-addressed 참조·
digest·bounded usage·provenance만 받는다(0033). 그래서 초안 본문은 `StoragePort`로
나가고 `storage:` 참조만 돌아온다 — store가 그 접두사를 강제한다.

🔒 **그래프 조립을 주입받는다.** 이 러너는 tick **밖**에서 돈다
(`timeout_seconds` 최대 24시간 > run lease 최대 1시간). 그래서 tick의
`RunContextResolver` 경로를 그대로 쓸 수 없고, job row에 얼어붙은 핀으로 다시 세워야
한다. 그 조립은 배치 진입점(PLAN_34 Cloud Run Job)의 몫이라 여기서는 **계약만** 고정한다.

⚠️ **specialist에 도구가 없다**(`dossier_specialist()`의 `tool_names=()`). 조사는 웹
검색이 아니라 admitted된 사실을 요건 항목에 매핑하는 일이다. 도구를 주면 `safe-fact:`/
`document:approved:` 접두사 제약이 무의미해진다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import StoragePort
from src.infrastructure.agents.dossier_runner import DossierDraftResult, draft_digest

GraphForJob = Callable[[Mapping[str, Any]], Any]
"""(job row) -> 구동 가능한 그래프. job row의 얼어붙은 핀으로 세운다."""

_CONTENT_TYPE = "application/json"


def _projection_input(job: Mapping[str, Any]) -> dict[str, Any]:
    """job에 얼어붙은 projection을 그대로 모델 입력으로 쓴다.

    🔑 **여기서 사실을 새로 읽지 않는다.** 무엇이 모델에 들어갔는지는
    `context_projection`이 정본이고, 나중에 "무엇을 보고 이렇게 썼나"를 재구성할 수
    있어야 한다. 실행 시점에 DB를 다시 읽으면 그 재구성이 깨진다.
    """
    projection = job.get("context_projection")
    if not projection:
        raise InvalidValue("dossier job carries no context projection")
    payload = projection if isinstance(projection, str) else json.dumps(projection, sort_keys=True)
    return {"messages": [{"role": "user", "content": payload}]}


def _draft_text(state: Any) -> str:
    """그래프 산출에서 초안 본문을 꺼낸다.

    구조화 출력이 있으면 그것이 정본이다(`ToolStrategy` 경로 — AGENTS.md 생태계 규약 1).
    없으면 마지막 메시지로 떨어지되, **조용히 빈 문자열이 되지 않게** 한다.
    """
    if isinstance(state, Mapping):
        structured = state.get("structured_response")
        if structured is not None:
            return json.dumps(structured, ensure_ascii=False, sort_keys=True)
        messages = state.get("messages") or ()
        if messages:
            content = getattr(messages[-1], "content", None)
            if isinstance(content, str) and content.strip():
                return content
    raise InvalidValue("dossier graph produced no draft")


@dataclass(frozen=True)
class GraphDossierDraft:
    """`DraftRunner` 자리 — job 하나를 그래프로 돌리고 참조만 돌려준다."""

    graph_for: GraphForJob
    storage: StoragePort
    key_prefix: str = "dossier-drafts"

    def __call__(self, job: Mapping[str, Any]) -> DossierDraftResult:
        state = self.graph_for(job).invoke(_projection_input(job))
        return self.materialize(job, state)

    def materialize(self, job: Mapping[str, Any], state: Any) -> DossierDraftResult:
        """완료된 Native 상태도 같은 저장·digest·provenance 계약을 사용합니다."""
        text = _draft_text(state)
        digest = draft_digest(text)
        # 🔑 키에 tenant를 앞세운다 — StoragePort 계약이 tenant prefix를 요구한다(PLAN_02).
        key = f"{job['tenant_id']}/{self.key_prefix}/{job['job_id']}/{digest}.json"
        payload = text.encode("utf-8")
        try:
            existing = self.storage.get(key)
        except LookupError:
            try:
                self.storage.put(key, payload, content_type=_CONTENT_TYPE)
            except FileExistsError:
                existing = self.storage.get(key)
            else:
                existing = payload
        if existing != payload:
            raise InvalidValue("content-addressed dossier object differs from its completed draft")
        return DossierDraftResult(
            result_ref=f"storage:{key}",
            output_digest=digest,
            # provenance는 job에 얼어붙은 입력 참조다 — 실행 시점에 지어내지 않는다.
            provenance_refs=(str(job["input_ref"]),),
            usage=_usage(state),
        )


def _usage(state: Any) -> dict[str, int] | None:
    """그래프가 보고한 계량. 없으면 `None`을 돌려 러너가 0으로 채우게 둔다.

    ⚠️ 여기서 추정하지 않는다. 추정값을 measured처럼 남기면 예산 회계가 조용히 틀어진다 —
    그 구분은 `ModelUsage.usage_provenance`가 게이트웨이 쪽에서 이미 하고 있다.
    """
    if isinstance(state, Mapping):
        usage = state.get("usage")
        if isinstance(usage, Mapping):
            return {str(k): int(v) for k, v in usage.items()}
    return None
