"""job row 의 **얼어붙은 핀**으로 조사 그래프를 다시 세운다 — `GraphForJob` 자리.

PLAN_60 P1.3. `dossier_draft_seam.GraphForJob` 은 계약만 있고 **생산자가 0건**이었다
(실측 2026-08-28). 이 모듈이 그 자리를 채운다.

## 🔒 왜 tick 의 경로를 그대로 못 쓰나

이 그래프는 tick **밖**에서 선다(`timeout_seconds` 최대 24h > run lease 최대 1h).
tick 의 `RunContextResolver` 는 claim 한 run 의 `run_version` 을 대조하는데, 조사를
큐에 올린 부모 tick 은 그 뒤로 **계속 진행해 버전이 올라가 있다.** 그래서 버전 동일성
대신 **권위 동일성**을 확인한다 — 아래 `_PARENT_PINS` 가 `0033` 의
`enforce_deep_agent_parent_freeze` 트리거가 INSERT 때 대조하는 목록과 같은 집합이다.
DB 가 enqueue 시점에 본 것을 워커가 실행 시점에 다시 본다.

⚠️ **버전 대조보다 이쪽이 강하다.** `run_version` 은 상태 카운터이고 권위가 아니다.
identity·policy 는 run 생성 때 얼어붙어 바뀌지 않으므로, 그 필드들을 직접 맞춰 보는
것이 "같은 권위 아래 도는가"에 대한 답이다.

## 🔒 프롬프트는 매니페스트에 없다 — **해시만 있다**

`_specialist_manifest` 는 `prompt_sha256`·`skill_sha256` 만 남긴다. 즉 프롬프트 본문은
**코드가 정본**이고 매니페스트는 그것에 대한 핀이다. 그래서 워커는 코드에서 specialist
를 다시 만들고 **해시가 맞는지** 본다 — 맞지 않으면 배포된 코드의 프롬프트가 job 이
인가받은 것과 다르다는 뜻이므로 돌리지 않는다(`VersionUnavailable`, 재시도 가능).

⚠️ 이 대조가 없으면 *"인가는 A 프롬프트로 받고 실행은 B 프롬프트로"* 가 조용히 성립한다.

## ⚠️ 리스는 스스로 연장되지 않는다

`assert_running` 은 *"모든 모델/도구 경계에서 소유권 확인과 리스 연장"* 을 하라고 적혀
있는데 **production 호출자가 0건**이었다(실측 2026-08-28 — 테스트에만 있었다). 기본
리스는 120초라, 그보다 긴 초안 작성은 리스가 만료되어 **다른 워커가 같은 job 을 다시
집는다.** `LeaseHeartbeat` 가 모델 경계마다 그것을 연장한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage

from src.domain.errors import InvalidValue
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.loop_limits import WorkKind, run_limits
from src.infrastructure.agents.deep_agent_jobs import DOSSIER_JOB_OUTPUT_SCHEMA, DeepAgentSpecialist
from src.infrastructure.agents.dossier_producer import DOSSIER_OUTPUT_SCHEMA, dossier_specialist
from src.infrastructure.agents.dossier_schema import DOSSIER_DRAFT_SCHEMA
from src.infrastructure.agents.middleware.guardrails import ModelCallBudget
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory

_PARENT_PINS: tuple[tuple[str, str], ...] = (
    ("graph_version", "graph_version"),
    ("prompt_version", "prompt_version"),
    ("agent_version", "agent_version"),
    ("model_name", "model_name"),
    ("tool_registry_version", "tool_registry_version"),
    ("model_policy_version", "model_policy_version"),
    ("policy_version", "policy_version"),
    ("executable_digest", "executable_digest"),
)
"""(job 컬럼, `RuntimeIdentity` 속성). `0033`과 `0048` 트리거가 대조하는 집합입니다.

🔒 트리거가 하나 더 늘면 여기도 늘어야 한다 —
`test_dossier_worker.py::test_the_pin_list_matches_the_database_trigger` 가 SQL 을
읽어 두 목록을 대조한다(`[[sync-list-cannot-count-itself]]`).
"""

_POLICY_PINS: tuple[tuple[str, str], ...] = (
    ("policy_snapshot_hash", "snapshot_hash"),
    ("tool_registry_version", "tool_registry_version"),
    ("model_policy_version", "model_policy_version"),
    ("policy_version", "policy_version"),
)
"""(job 컬럼, `PolicySnapshot` 속성). 트리거의 policy 대조와 같은 집합."""

_SCHEMAS: Mapping[str, Mapping[str, Any]] = {DOSSIER_OUTPUT_SCHEMA: DOSSIER_DRAFT_SCHEMA}
"""출력 스키마 **참조 → 실물**. 모르는 참조는 돌리지 않는다.

🔒 `schema:...v2` 를 아는 tick 이 job 을 만들고 v1 만 아는 워커가 그것을 집으면, 스키마를
모르는 채로 돌려서는 안 된다 — 그 job 은 이 배포판의 것이 아니다.
"""

DOSSIER_MAX_MODEL_CALLS = run_limits(WorkKind.DOSSIER).model_calls
"""초안 하나가 쓰는 모델 호출 상한.

⚠️ 온라인 에이전트의 400 보다 훨씬 작다 — 조사 specialist 는 **도구가 없어서** 관측·집행
루프를 돌지 않는다. 도구 없는 에이전트가 40번을 넘게 부르고 있다면 그것은 진행이 아니라
루프이므로, 24시간짜리 job 이 그만큼 태우기 전에 끊는다.
"""


class LeaseHeartbeat(AgentMiddleware[Any, Any]):
    """모델 경계마다 job 리스 소유권을 확인하고 연장한다(`before_model`).

    🔒 **확인이 연장보다 먼저다.** `assert_running` 은 소유권을 잃었으면 예외를 낸다 —
    다른 워커가 이미 재claim 한 job 을 계속 돌려 두 초안이 같은 자리를 다투는 것을 막는다.
    """

    def __init__(self, *, store: Any, job_id: str, worker_id: str, scope: Any) -> None:
        super().__init__()
        self._store = store
        self._job_id = job_id
        self._worker_id = worker_id
        self._scope = scope

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        del state, runtime
        self._store.assert_running(
            job_id=self._job_id, worker_id=self._worker_id, scope=self._scope
        )
        return None

    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        return await asyncio.to_thread(self.before_model, state, runtime)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _manifest_entry(job: Mapping[str, Any]) -> Mapping[str, Any]:
    manifest = job.get("specialist_manifest")
    if isinstance(manifest, str):
        manifest = json.loads(manifest)
    if not isinstance(manifest, list) or len(manifest) != 1:
        raise VersionUnavailable(
            "dossier job carries a specialist manifest this worker cannot run "
            f"(entries={len(manifest) if isinstance(manifest, list) else 'n/a'}, expected 1)"
        )
    entry = manifest[0]
    if not isinstance(entry, Mapping):
        raise VersionUnavailable("dossier specialist manifest entry is not an object")
    return entry


def _specialist_for(job: Mapping[str, Any]) -> DeepAgentSpecialist:
    """코드에서 specialist 를 다시 만들고 **매니페스트 핀과 대조**한다.

    본문은 코드에 있고 매니페스트에는 해시만 있다. 어긋나면 배포된 프롬프트가 job 이
    인가받은 것과 다르다는 뜻이므로 돌리지 않는다 — 재시도 가능한 실패다(코드를 되돌리거나
    맞는 리비전의 워커가 집으면 그대로 돈다).
    """
    entry = _manifest_entry(job)
    spec = dossier_specialist()
    for label, expected, actual in (
        ("name", entry.get("name"), spec.name),
        ("skill_name", entry.get("skill_name"), spec.skill_name),
        ("prompt_sha256", entry.get("prompt_sha256"), _sha256(spec.system_prompt)),
        ("skill_sha256", entry.get("skill_sha256"), _sha256(spec.skill_content)),
        ("tool_names", tuple(entry.get("tool_names") or ()), spec.tool_names),
        ("input_schema_ref", entry.get("input_schema_ref"), spec.input_schema_ref),
        ("output_schema_ref", entry.get("output_schema_ref"), spec.output_schema_ref),
    ):
        if expected != actual:
            # 🔒 값을 로그에 싣지 않는다 — 프롬프트 본문·해시는 진단에 필요 없고,
            #    무엇이 어긋났는지(필드 이름)만으로 배포 불일치를 특정할 수 있다.
            raise VersionUnavailable(
                f"dossier specialist drifted from the frozen manifest ({label}) — "
                "이 배포판의 프롬프트는 job 이 인가받은 것과 다르다"
            )
    return spec


def _verify_frozen_authority(job: Mapping[str, Any], ctx: Any) -> None:
    """job 의 핀이 부모 run 의 얼어붙은 권위와 같은지 확인한다.

    `0033` 트리거가 INSERT 때 본 것을 워커가 실행 때 다시 본다. 어긋나면 **돌리지 않는다** —
    권위가 다른 상태로 초안을 쓰면 그 초안의 감사 근거가 거짓이 된다.
    """
    if str(job.get("capability")) != "mon03":
        raise InvalidValue("dossier worker runs MON-03 jobs only")
    if str(ctx.capability) != "mon03":
        raise VersionUnavailable(
            f"dossier job's parent run is not MON-03 (capability={ctx.capability})"
        )
    if str(job["tenant_id"]) != str(ctx.identity.tenant_id):
        raise VersionUnavailable("dossier job and its parent run disagree on the tenant")
    for column, attribute in _PARENT_PINS:
        if str(job[column]) != str(getattr(ctx.identity, attribute)):
            raise VersionUnavailable(f"dossier job's frozen identity drifted ({column})")
    for column, attribute in _POLICY_PINS:
        if str(job[column]) != str(getattr(ctx.policy, attribute)):
            raise VersionUnavailable(f"dossier job's frozen policy drifted ({column})")
    allowed = tuple(getattr(ctx.policy, "allowed_models", ()) or ())
    if str(job["model_name"]) not in allowed:
        raise VersionUnavailable("dossier job's model is no longer in the frozen allowlist")


def _response_format(job: Mapping[str, Any]) -> Any:
    """출력 스키마 참조를 실물로 바꾼다 — **LangChain 이 파싱한다**(AGENTS.md 규약 1).

    손으로 JSON 을 긁지 않는다. `ToolStrategy` 가 스키마를 합성 툴로 바꿔 `bind_tools`
    경로를 타고, 그 payload 는 게이트웨이를 지난다(PLAN_46 Phase 3B).
    """
    from langchain.agents.structured_output import ToolStrategy

    if job["output_schema_ref"] != DOSSIER_JOB_OUTPUT_SCHEMA:
        raise VersionUnavailable("this deployment does not carry the dossier job output schema")
    # The job result contract describes artifact refs; the frozen specialist owns draft content.
    ref = str(_manifest_entry(job)["output_schema_ref"])
    schema = _SCHEMAS.get(ref)
    if schema is None:
        raise VersionUnavailable(
            f"this deployment does not carry the dossier output schema '{ref}'"
        )
    return ToolStrategy(dict(schema))


class DossierProjectionGuard(AgentMiddleware[Any, Any]):
    """HTTP 입력이 GraphDossierDraft의 고정 projection과 같은지 모델 호출 전에 검사합니다."""

    def __init__(self, job: Mapping[str, Any]) -> None:
        from src.infrastructure.agents.dossier_draft_seam import _projection_input

        self._expected = _projection_input(job)["messages"][0]["content"]

    def before_agent(self, state: Any, runtime: Any) -> None:
        messages = state.get("messages", [])
        # A dossier is one frozen job, not an open-ended conversation. Assistant/tool messages
        # from an existing checkpoint may follow its single admitted human message.
        inputs = [message for message in messages if isinstance(message, HumanMessage)]
        if len(inputs) != 1 or inputs[0].content != self._expected:
            raise InvalidValue("dossier input disagrees with its frozen context projection")


@dataclass(frozen=True)
class FrozenPinDossierGraphs:
    """`GraphForJob` 자리 — job row 하나를 구동 가능한 그래프로 만든다.

    🔒 **스코프를 주입받는다.** job row 의 `tenant_id` 로 스코프를 새로 만들지 않는다 —
    그러면 RLS 경계를 행 내용이 정하게 되고, 그것은 격리를 데이터에 맡기는 것이다.
    워커는 테넌트별로 스코프를 세우고 그 스코프로만 claim 한다.
    """

    resolve_context: Callable[..., Any]
    """`RunContextResolver.resolve` 자리 — `(run_id, scope) -> RunContext`."""
    gateway: Any
    """`ModelGatewayPort`. 모든 모델 호출이 여기를 지난다."""
    scope: Any
    store: Any
    """`PostgresDeepAgentJobStore` — 리스 하트비트가 쓴다."""
    worker_id: str
    max_model_calls: int = DOSSIER_MAX_MODEL_CALLS
    tracer: Any | None = None
    model_authority: Callable[[Mapping[str, Any], Any, Any], None] | None = None
    input_guard: AgentMiddleware[Any, Any] | None = None

    def __call__(self, job: Mapping[str, Any]) -> Any:
        from langchain.agents import create_agent

        # 🔒 버전이 아니라 **권위**를 대조한다(모듈 머리말). 부모 tick 은 이미 진행했다.
        ctx = self.resolve_context(str(job["parent_run_id"]), self.scope)
        _verify_frozen_authority(job, ctx)
        spec = _specialist_for(job)
        # 🔒 **거부는 싼 것부터.** 스키마 판정을 모델 조립 뒤로 미루면, 어차피 돌리지 않을
        #    job 때문에 게이트웨이 모델을 세우게 되고 그 조립의 실패가 스키마 문제를 가린다
        #    (실측: 이 순서를 뒤집었더니 `AttributeError` 가 `VersionUnavailable` 을 삼켰다).
        response_format = _response_format(job)
        ctx = replace(
            ctx,
            lease_owner=f"deep-agent:{job['job_id']}:{self.worker_id}",
            run_version=job["parent_run_version"],
        )
        gateway = self.gateway
        authority = self.model_authority
        if authority is not None:
            from src.infrastructure.agents.dossier_model_authority import (
                DossierAuthorityModelGateway,
            )

            gateway = DossierAuthorityModelGateway(
                inner=gateway,
                assert_allowed=lambda request: authority(job, self.scope, request),
            )
        if self.tracer is not None:
            from src.infrastructure.observability.dossier_trace import DossierAttemptTracer
            from src.infrastructure.observability.tracing_gateway import TracingModelGateway

            gateway = TracingModelGateway(
                inner=gateway,
                tracer=DossierAttemptTracer(self.tracer, str(job["job_id"]), job["attempts"]),
                context_for=lambda _request: ctx,
            )
        model = GatewayBoundModelFactory(
            ctx=ctx,
            gateway=gateway,
            purpose="store_monitor",
            data_class="internal",
            # 판정 모델 슬롯이다 — 근거 대조(review)와 다른 슬롯이어야 한다.
            model_route="identity",
        )(str(job["model_name"]))
        return create_agent(
            model=model,
            # ⚠️ **도구를 주지 않는다.** 조사는 admitted 된 사실을 요건 항목에 매핑하는
            #    일이고, 도구를 주면 `safe-fact:`/`document:approved:` 접두사 제약이
            #    무의미해진다(도너 원본도 `tool_names=()` 였다).
            tools=[],
            system_prompt=spec.system_prompt,
            response_format=response_format,
            middleware=[
                *(() if self.input_guard is None else (self.input_guard,)),
                LeaseHeartbeat(
                    store=self.store,
                    job_id=str(job["job_id"]),
                    worker_id=self.worker_id,
                    scope=self.scope,
                ),
                ModelCallBudget(max_model_calls=self.max_model_calls),
            ],
        )
