"""LangSmith 배포 allowlist, endpoint 검증, route pin (PLAN_71 P71-C03).

## 왜 `trace_destination.py` 를 재사용하지 않는가

`trace_destination.validated_otlp_endpoint` 는 **Langfuse OTLP 싱크** 전용입니다. 호스트
allowlist 를 환경 변수 `STOREOS_TRACE_SINK_HOSTS` 에서 읽고, 그 변수는 AGENTS.md §5 의 단일
싱크 결정을 지킵니다. LangSmith 목적지가 같은 변수를 읽으면 두 sink 의 허용 목록이 한 변수로
섞여, 한쪽을 열면 다른 쪽도 열립니다. 그래서 LangSmith 쪽은 환경 변수 없이 **명시적인 배포
설정 객체**만 받습니다.

## 이 모듈이 하지 않는 것

- 환경 변수를 읽지 않습니다. 설정 객체는 조립 코드가 만들어 넘깁니다(조립은 P71-C04/C08).
- 비밀을 다루지 않습니다. 설정에는 `credential_ref` 만 있고 키 값은 exporter 생성 시점에
  따로 받습니다.
- route pin 은 프로세스 안 메모리입니다. operation 마다 목적지를 영속 고정하는 일(재시작과
  resume 후에도 같은 목적지)은 run 상태를 소유하는 P71-C04/C08 의 몫이며, 그때 같은 `claim`
  계약의 PG 구현으로 바꿉니다.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Collection
from dataclasses import dataclass
from urllib.parse import urlsplit

from src.domain.services.trace_projection import (
    TRACE_SINK_LANGSMITH,
    PinClaim,
    TraceDestinationV1,
    TraceRouteAllowlist,
)

#: 평문 http 를 허용하는 유일한 경우(로컬 개발 대역).
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class LangSmithEndpointError(ValueError):
    """LangSmith 목적지가 형식 또는 allowlist 규칙을 어겼다."""


def validated_langsmith_endpoint(
    api_url: str, *, allowed_hosts: Collection[str], prod: bool
) -> str:
    """endpoint 를 검증해 끝 슬래시를 뺀 값으로 돌려준다. 위반이면 `LangSmithEndpointError`.

    검사 순서는 다음과 같다.

    1. 형식: `http`/`https` 만, 호스트 필수, 자격증명, query, fragment 금지
    2. 평문(`http`): 로컬 호스트이면서 prod 가 아닐 때만 허용
    3. 호스트 allowlist: 비어 있으면 모든 호스트를 거부한다(미설정은 닫힘).
       접미 일치는 쓰지 않는다.
    """
    parsed = urlsplit(api_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        raise LangSmithEndpointError("endpoint must be an http(s) URL with a host")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LangSmithEndpointError("endpoint must not carry credentials, query or fragment")
    if parsed.scheme == "http" and (prod or host not in _LOCAL_HOSTS):
        raise LangSmithEndpointError("plaintext endpoint is allowed only for local non-prod hosts")
    allowed = {h.strip().lower() for h in allowed_hosts if h.strip()}
    if host not in allowed:
        raise LangSmithEndpointError(f"endpoint host {host!r} is not in the allowlist")
    return api_url.rstrip("/")


@dataclass(frozen=True)
class LangSmithDestinationConfig:
    """등록된 목적지 한 벌의 실제 값. 참조(`destination`)와 해석된 URL, project 이름을 잇는다."""

    destination: TraceDestinationV1
    api_url: str
    project_name: str
    workspace_id: str | None = None


@dataclass(frozen=True)
class LangSmithDeployAllowlist:
    """배포가 허용한 LangSmith 목적지와 정책. 생성 시점에 모든 endpoint 를 검증한다."""

    allowed_hosts: frozenset[str]
    destinations: tuple[LangSmithDestinationConfig, ...]
    projection_policy_refs: frozenset[str]
    retention_policy_refs: frozenset[str]
    prod: bool = False

    def __post_init__(self) -> None:
        seen: set[TraceDestinationV1] = set()
        validated: list[LangSmithDestinationConfig] = []
        for entry in self.destinations:
            if entry.destination in seen:
                raise ValueError(f"duplicate destination: {entry.destination.endpoint_ref}")
            seen.add(entry.destination)
            url = validated_langsmith_endpoint(
                entry.api_url, allowed_hosts=self.allowed_hosts, prod=self.prod
            )
            if not entry.project_name.strip():
                raise ValueError("project_name must not be empty")
            validated.append(
                LangSmithDestinationConfig(
                    destination=entry.destination,
                    api_url=url,
                    project_name=entry.project_name,
                    workspace_id=entry.workspace_id,
                )
            )
        object.__setattr__(self, "destinations", tuple(validated))

    def route_allowlist(self) -> TraceRouteAllowlist:
        return TraceRouteAllowlist(
            sinks=frozenset({TRACE_SINK_LANGSMITH}),
            destinations=frozenset(entry.destination for entry in self.destinations),
            projection_policy_refs=self.projection_policy_refs,
            retention_policy_refs=self.retention_policy_refs,
        )

    def config_for(self, destination: TraceDestinationV1) -> LangSmithDestinationConfig:
        for entry in self.destinations:
            if entry.destination == destination:
                return entry
        raise LangSmithEndpointError("destination is not registered in the deploy allowlist")


class InMemoryTraceRoutePinStore:
    """operation 별 (sink, route) 를 처음 값으로 고정하는 프로세스 내 저장소.

    오래 도는 worker 에서 run 마다 항목이 하나씩 늘지 않도록 `max_entries` 를 넘으면
    가장 오래 쓰이지 않은 항목부터 버린다. 버려진 operation 이 다시 오면 처음 값으로 다시
    고정된다. sink 와 route 는 환경과 root 시작 시각에서 결정론적으로 파생되므로
    (`trace_sink_selection` 참조) 같은 값이 다시 고정된다. 이 저장소는 한 프로세스 안의
    실수를 잡는 두 번째 방어선이다.
    """

    def __init__(self, max_entries: int = 100_000) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._pins: OrderedDict[str, tuple[str, str]] = OrderedDict()
        self._lock = threading.Lock()

    def claim(self, operation_ref: str, sink: str, route_binding_ref: str) -> PinClaim:
        with self._lock:
            pinned = self._pins.get(operation_ref)
            if pinned is None:
                self._pins[operation_ref] = (sink, route_binding_ref)
                if len(self._pins) > self._max_entries:
                    self._pins.popitem(last=False)
                return PinClaim(True)
            self._pins.move_to_end(operation_ref)
            pinned_sink, pinned_route = pinned
            if pinned_sink != sink:
                return PinClaim(False, "sink_conflict")
            if pinned_route != route_binding_ref:
                return PinClaim(False, "route_changed_for_operation")
            return PinClaim(True)
