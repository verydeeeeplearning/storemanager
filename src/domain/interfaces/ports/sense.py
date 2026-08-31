"""sense·실행 컨텍스트 계약 — 에이전트 구현과 무관한 공유 DTO.

PLAN: F-D-2 · PLAN_31 T12-F5 · PLAN_44 Phase 4.2a

종전에는 `ports/inner_agent.py`가 **에이전트 전용 포트**(`InnerAgentPort`·`SoftMemory*Port`)와
**존치 공유 타입**(`RunContext`·`Observation`·`SensorPort`)을 함께 담고 있었다. 전자는 에이전트
층과 함께 사라지지만 후자는 존치 파일 13개가 쓴다. 모듈을 분리해 삭제가 공유 타입을 끌고
가지 않게 한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from src.domain.interfaces.ports.model_gateway import ContextFact
from src.domain.interfaces.ports.policy import PolicySnapshot
from src.domain.interfaces.ports.runtime_control import RuntimeControlKnobs, RuntimeIdentity
from src.domain.interfaces.ports.state_runtime import TenantScope
from src.domain.interfaces.ports.workflow import WorkflowBinding


@dataclass(frozen=True)
class Observation:
    """SensorPort.observe 산출 — capability 운영 루프 sense 단계 입력(framework 독립 DTO, F-D-2)."""

    capability: str
    summary_ref: str
    signals: Mapping[str, str] = field(default_factory=dict)
    facts: tuple[ContextFact, ...] = ()


@runtime_checkable
class SensorPort(Protocol):
    """capability별 sense — 외부 상태를 관측해 Observation으로 환원(드라이버/리포 뒤, F-D-2)."""

    def observe(self, identity: RuntimeIdentity, scope: TenantScope) -> Observation: ...


@dataclass(frozen=True)
class RunContext:
    """ClaimedRun을 구동 가능한 형태로 하이드레이션한 값객체 (F-D-2).

    identity·policy(정책 게이트)·control(budget)·capability(sensor 선택)를 한 번에 운반한다.
    생성 경계가 PolicyProviderPort로 snapshot을 고정하고, RunContextResolver는 RunStateStore에서
    그 identity/policy를 그대로 복원한다.
    """

    identity: RuntimeIdentity
    policy: PolicySnapshot
    control: RuntimeControlKnobs
    capability: str
    # Active queue claim and durable graph-step identity. They must never be
    # checkpointed as authority or used to mutate the frozen identity/policy.
    lease_owner: str | None = None
    run_version: int | None = None
    model_call_id: str | None = None
    # PLAN_61 Phase 4: 이 run 이 어느 선언으로 무엇에 대해 도는가.
    # 🔒 **기본 `None` 이 하위호환의 전부다.** 필수로 만들면 기존 생성자 호출이 전부 깨지고,
    #    깨지는 것은 테스트가 아니라 **이미 떠 있는 run 들**이다
    #    (`test_run_context_checkpoint_compat.test_optional_fields_keep_their_defaults`).
    workflow: WorkflowBinding | None = None
