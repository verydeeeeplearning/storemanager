"""운영 추적 sink 선택과 LangSmith 설정 해석 (PLAN_71 P71-C08, 사용자 결정 D2-1 2026-10-10).

## 규칙

운영 추적 sink 는 환경 값 `STOREOS_TRACE_SINK` 로 **하나만** 고른다.

| 값 | 뜻 |
|---|---|
| `langfuse` (기본) | 기존 경로. self-host Langfuse OTLP. endpoint 가 없으면 no-op |
| `langsmith` | LangSmith(SaaS 우선, 이후 self-host 이전). 명시 Client, 전선 방어, 단일 목적지 |
| `none` | 외부 전송 없음. 영속 trajectory 만 남는다 |

기본값을 `langfuse` 로 두는 이유는 값을 설정하지 않은 기존 배포의 동작을 바꾸지 않기 위해서다.
알 수 없는 값은 `langfuse` 로 되돌리지 않고 `none` 으로 닫는다(오타가 다른 목적지를 켜지 않게).

## 전환과 복귀: 새 접수만 바꾸고 진행 중 run 은 기존 sink 에서 끝낸다

sink 를 바꿀 때는 세 값을 함께 둔다.

- `STOREOS_TRACE_SINK`: 바꾼 뒤의 sink
- `STOREOS_TRACE_SINK_PREVIOUS`: 바꾸기 전의 sink
- `STOREOS_TRACE_SINK_SWITCH_AT`: 바꾼 시각(ISO-8601)

run 의 root(`agent.run`) 시작 시각이 `SWITCH_AT` 보다 이르면 `PREVIOUS`, 같거나 늦으면 선택된 sink
로 간다. root 시각은 영속 trajectory(`agent_trajectory_events.occurred_at`)에 있으므로 프로세스가
재시작되어도, 다른 인스턴스가 이어 받아도 같은 답이 나온다(새 migration 이 필요 없다). 복귀도 같은
방식이다: `STOREOS_TRACE_SINK` 와 `PREVIOUS` 를 맞바꾸고 `SWITCH_AT` 을 새 시각으로 둔다. 복귀 전에
접수된 run 은 복귀 후에도 기존 sink 에서 끝난다.

`PREVIOUS` 를 두었는데 `SWITCH_AT` 이 없거나 해석되지 않으면 어떤 run 이 어느 sink 로 가야 하는지
정할 수 없다. 이때는 어느 쪽으로도 보내지 않는다(`none`).

## 닫힌 실패

LangSmith 를 골랐지만 키, project, endpoint, 호스트 allowlist 가 하나라도 없거나 endpoint 가
allowlist 를 어기면 LangSmith 로 보내지 않고 `none` 이 된다. 진단 코드는 기동 로그에 남고 readiness
는 미설정으로 답한다. 업무 경로는 막지 않는다. 값(키, URL)은 진단에 싣지 않는다.

LangChain 이 환경 변수만으로 켜는 자동 추적(`LANGSMITH_TRACING` 등)은 투영과 전선 방어를 지나지
않고 같은 `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT` 를 쓴다. 그 상태에서 이 sink 를 켜면 원문 run
이 따로 나가므로 LangSmith sink 를 열지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import urlsplit

from src.domain.services.trace_projection import TraceDestinationV1
from src.infrastructure.app_env import env_text, is_prod
from src.infrastructure.observability.trace_route_binding import (
    LangSmithDeployAllowlist,
    LangSmithDestinationConfig,
    LangSmithEndpointError,
    validated_langsmith_endpoint,
)

TRACE_SINK_ENV = "STOREOS_TRACE_SINK"
TRACE_SINK_PREVIOUS_ENV = "STOREOS_TRACE_SINK_PREVIOUS"
TRACE_SINK_SWITCH_AT_ENV = "STOREOS_TRACE_SINK_SWITCH_AT"

SINK_LANGFUSE = "langfuse"
SINK_LANGSMITH = "langsmith"
SINK_NONE = "none"
TRACE_SINKS = (SINK_LANGFUSE, SINK_LANGSMITH, SINK_NONE)

#: 운영이 LangSmith 로 내보내는 투영 정책과 보존 정책. 운영은 불투명 ref 만 보내는 정책 하나다.
LANGSMITH_PROJECTION_POLICY_REF = "lsproj-prod-refs-v1"
LANGSMITH_RETENTION_POLICY_REF = "ls-retention-default-v1"
#: LangSmith 보존 기간은 조직(workspace) 설정이 정한다. 이 ref 는 우리 쪽 정책 이름표이고
#: 실제 보존 기간 값이 아니다. 기간 확인과 개별 삭제 절차는 라이브 확인 절차 문서를 따른다.

#: 환경 변수만으로 LangChain 자동 추적을 켜는 값들.
_AMBIENT_TRACING_ENV = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)
_TRUTHY = frozenset({"1", "true", "yes", "on"})


@dataclass(frozen=True)
class TraceSinkPlan:
    """환경에서 읽은 sink 계획. `selected` 가 새 run 이 가는 곳이다."""

    requested: str
    selected: str
    previous: str | None = None
    switch_at: datetime | None = None
    diagnostics: tuple[str, ...] = ()

    @property
    def is_switching(self) -> bool:
        return self.previous is not None and self.switch_at is not None


def resolve_trace_sink_plan(env: Mapping[str, str]) -> TraceSinkPlan:
    """환경 값에서 sink 계획을 만든다. 잘못된 값은 예외가 아니라 `none` 과 진단 코드가 된다."""
    diagnostics: list[str] = []
    raw = env_text(TRACE_SINK_ENV, SINK_LANGFUSE, env).lower()
    if raw not in TRACE_SINKS:
        return TraceSinkPlan(raw, SINK_NONE, diagnostics=("trace_sink_value_invalid",))
    selected = raw

    previous_raw = env_text(TRACE_SINK_PREVIOUS_ENV, "", env).lower()
    if not previous_raw:
        return TraceSinkPlan(raw, selected)
    if previous_raw not in TRACE_SINKS or previous_raw == selected:
        diagnostics.append("trace_sink_previous_invalid")
        return TraceSinkPlan(raw, SINK_NONE, diagnostics=tuple(diagnostics))
    switch_at = parse_switch_at(env_text(TRACE_SINK_SWITCH_AT_ENV, "", env))
    if switch_at is None:
        diagnostics.append("trace_sink_switch_at_invalid")
        return TraceSinkPlan(raw, SINK_NONE, diagnostics=tuple(diagnostics))
    return TraceSinkPlan(raw, selected, previous_raw, switch_at)


def parse_switch_at(value: str) -> datetime | None:
    """ISO-8601 시각. 시간대가 없으면 UTC 로 본다. 해석되지 않으면 `None`."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# ---------------------------------------------------------------------------
# LangSmith 설정
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LangSmithSettings:
    """검증을 마친 LangSmith 설정. 키는 `repr` 에 나오지 않는다."""

    api_url: str
    project: str
    workspace_id: str | None
    api_key: str = field(repr=False)
    allowed_hosts: frozenset[str] = frozenset()
    prod: bool = False

    @property
    def destination(self) -> TraceDestinationV1:
        """등록된 목적지 한 벌. 값은 모두 불투명 ref 라서 URL 이나 키가 들어가지 않는다."""
        return TraceDestinationV1(
            endpoint_ref=_ref("ls-endpoint", self.api_url),
            workspace_ref=_ref("ls-workspace", self.workspace_id or "default"),
            project_ref=_ref("ls-project", self.project),
            credential_ref="ls-credential:api-key-v1",
        )

    def deploy_allowlist(self) -> LangSmithDeployAllowlist:
        return LangSmithDeployAllowlist(
            allowed_hosts=self.allowed_hosts,
            destinations=(
                LangSmithDestinationConfig(
                    destination=self.destination,
                    api_url=self.api_url,
                    project_name=self.project,
                    workspace_id=self.workspace_id,
                ),
            ),
            projection_policy_refs=frozenset({LANGSMITH_PROJECTION_POLICY_REF}),
            retention_policy_refs=frozenset({LANGSMITH_RETENTION_POLICY_REF}),
            prod=self.prod,
        )


def _ref(namespace: str, value: str) -> str:
    return f"{namespace}:{sha256(value.encode()).hexdigest()[:24]}"


def langsmith_settings_from_env(
    env: Mapping[str, str],
) -> tuple[LangSmithSettings | None, tuple[str, ...]]:
    """LangSmith 설정을 읽고 검증한다. 설정이 닫히면 `(None, 진단 코드들)` 를 돌려준다."""
    diagnostics: list[str] = []
    if any(env_text(name, "", env).lower() in _TRUTHY for name in _AMBIENT_TRACING_ENV):
        diagnostics.append("langsmith_ambient_tracing_enabled")
    api_key = env_text("LANGSMITH_API_KEY", "", env)
    if not api_key:
        diagnostics.append("langsmith_api_key_missing")
    project = env_text("LANGSMITH_PROJECT", "", env)
    if not project:
        diagnostics.append("langsmith_project_missing")
    endpoint = env_text("LANGSMITH_ENDPOINT", "", env)
    if not endpoint:
        diagnostics.append("langsmith_endpoint_missing")
    hosts = frozenset(
        part.strip().lower()
        for part in env_text("STOREOS_LANGSMITH_HOSTS", "", env).split(",")
        if part.strip()
    )
    prod = is_prod(env)
    if not hosts and not prod and endpoint:
        # 개발 편의: allowlist 를 따로 안 적으면 운영자가 적은 endpoint 의 호스트 하나만 허용한다
        # (`.env` 에 표준 이름 세 개만 넣어도 열린다). 운영(prod)은 allowlist 를 반드시 적어야 한다.
        derived = urlsplit(endpoint).hostname
        hosts = frozenset({derived.lower()}) if derived else frozenset()
    if not hosts:
        diagnostics.append("langsmith_hosts_missing")
    if endpoint and hosts:
        try:
            endpoint = validated_langsmith_endpoint(endpoint, allowed_hosts=hosts, prod=prod)
        except LangSmithEndpointError:
            diagnostics.append("langsmith_endpoint_rejected")
    if diagnostics:
        return None, tuple(diagnostics)
    workspace = env_text("LANGSMITH_WORKSPACE_ID", "", env) or None
    return (
        LangSmithSettings(
            api_url=endpoint,
            project=project,
            workspace_id=workspace,
            api_key=api_key,
            allowed_hosts=hosts,
            prod=prod,
        ),
        (),
    )


def langsmith_sink_accepted(env: Mapping[str, str]) -> bool:
    """readiness 용: 이 환경에서 LangSmith 로 실제로 보낼 수 있는가. 조립과 같은 규칙을 쓴다."""
    settings, _diagnostics = langsmith_settings_from_env(env)
    return settings is not None
