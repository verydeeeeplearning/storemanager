"""LangSmith 안전한 전송: 명시적 Client, 전선 방어, 단일 목적지 (PLAN_71 P71-C03).

## 구조

```
source event
  -> project_trace_event (도메인 순수 함수, 닫힌 필드의 TraceProjectionV1)
  -> LangSmithTraceExporter (이 모듈)
  -> langsmith.Client.create_run
  -> EgressGuardSession (전송 직전 최종 검사)
  -> 전송 계층 (운영은 requests, 시험은 합성 전송 대역)
```

1. **투영이 1차 방어**입니다. 허용 목록 필드만 만들고, 민감한 값이나 actor 식별자가 있으면
   이벤트 전체를 차단합니다(`src/domain/services/trace_projection.py`).
2. **전선 방어가 2차 방어**입니다. SDK 는 요청마다 `api_url`, `api_key`, `project_name` 을
   덮어쓸 수 있고(`Client.create_run` 인자), `RunTree` 는 replica 로 두 번째 목적지를 열 수
   있습니다. SDK 안쪽을 막는 대신 SDK 가 쓰는 `requests.Session.request` 를 하위 클래스로
   바꿔 **나가는 요청 자체**를 검사합니다. 호스트, 경로, 헤더, 본문 필드, project, tag,
   개인정보 패턴, canary 가 하나라도 어긋나면 요청은 전송 계층에 도달하지 않습니다.
3. **환경 변수에 기대지 않습니다**. `Client` 의 `api_url`, `api_key`, `workspace_id`, 샘플링,
   추적 mode, 마스킹, runtime 정보 수집을 전부 명시 인자로 고정해
   `LANGSMITH_*`/`LANGCHAIN_*`/`OTEL_*` 가 영향을 주지 못하게 합니다.

## 의도적으로 하지 않는 것

- **batch 전송을 쓰지 않습니다**(`auto_batch_tracing=False`). 동기 `POST /runs` 한 건이 한
  요청이라 본문을 그대로 검사할 수 있고 SDK 쪽 백그라운드 스레드가 없습니다. 호출 경로를
  막지 않는 일은 조립 쪽(`langsmith_sink.py`)의 제한된 대기열과 단일 작업 스레드가 맡습니다.
  batch(`/runs/batch`, multipart)는 본문 검사기를 따로 만든 뒤 처리량 요구가 생기면 엽니다.
- **조립하지 않습니다**. 이 모듈은 `build_langsmith_exporter` 를 제공할 뿐입니다. production
  조립 지점은 `langsmith_sink.py` 한 곳이며 센서 `test/harness/test_langsmith_boundary.py` 가
  그 한 곳만 허용합니다.

## 계층과 사용량 (P71-C08)

- 계층 필드(`trace_id`, `parent_run_id`, `dotted_order`)는 **sink 독립 ref** 에서 결정론적으로
  만듭니다. run id 는 `uuid5(route, source_event_ref)` 이고, 부모 run id 는 같은 route 와
  `parent_event_ref` 에서 같은 방식으로 나옵니다. dotted_order 는 SDK 와 같은 규칙입니다
  (`start_time(%Y%m%dT%H%M%S%fZ)` + run id, 자식은 부모의 dotted_order 뒤에 `.` 로 잇기).
  자식 start_time 이 부모보다 이르면 SDK(`RunTree.create_child`)처럼 부모 값으로 보정합니다.
- 부모의 dotted_order 는 부모 start_time 이 있어야 만들 수 있으므로 호출자가 `RunLineage` 로
  넘깁니다. 모르면 계층 없이(평평하게) 내보내고 `lineage_unresolved` 를 결과에 남깁니다.
- 사용량은 `extra.metadata.usage_metadata`(input/output/total 토큰)로만 보냅니다. 금액은 보내지
  않습니다. LangSmith 의 비용 단위는 USD 이고 원장은 KRW 이므로, 비용은 `cost_ref` 로 원장과
  잇습니다.
- 실제 LangSmith 서버에 접속하지 않습니다. `transport=` 로 합성 전송 대역을 주입하면
  `Session.request` 자리에 그것이 쓰입니다.

⚠️ 합성 전송 대역으로 검증한 것은 **우리가 보내는 요청의 모양**입니다. 실제 서버가 그 요청을
받아들이는지(project 자동 생성, feedback 의 `session_id` 요구 등)는 격리된 실제 project 에서
따로 확인해야 합니다.
"""

from __future__ import annotations

import json
import re
import uuid
import warnings
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import requests
from langsmith import Client
from langsmith.schemas import LangSmithInfo

from src.domain.services.trace_projection import (
    ALLOWED_METADATA_KEYS,
    DATA_MODE_PRODUCTION_REFS,
    DATA_MODE_SYNTHETIC,
    TRACE_PROJECTION_POLICIES,
    TRACE_SINK_LANGSMITH,
    USAGE_COUNT_TO_METADATA,
    USAGE_METADATA_FIELD,
    TraceDestinationV1,
    TraceProjectionV1,
    TraceRouteBindingV1,
    TraceRoutePinStore,
    decide_dataset_copy,
    find_egress_leaks,
    is_valid_usage_metadata,
    project_feedback,
    project_trace_event,
    route_binding_ref,
    route_binding_violations,
    server_tags,
)
from src.infrastructure.observability.trace_route_binding import (
    LangSmithDeployAllowlist,
    LangSmithDestinationConfig,
)

#: run id 는 (route, 이벤트) 에서 결정론적으로 만든다. 같은 이벤트의 재시도는 같은 id 라서
#: 서버가 409 로 중복을 막고, 재시도가 새 run 을 만들지 않는다.
_RUN_ID_NAMESPACE = uuid.UUID("5c3d1b0e-7f3a-4c58-9a0e-2f6f0b1d7a11")

#: 서버가 정하는 metadata 키(투영 값이 아니라 exporter 가 붙이는 join 키).
_SERVER_METADATA_KEYS = frozenset(
    {"route_binding_ref", "source_event_ref", "execution_binding_ref", "storeos_data_mode"}
)
_RUN_BODY_KEYS = frozenset(
    {"id", "session_name", "name", "run_type", "inputs", "outputs", "start_time", "end_time"}
    | {"error", "extra", "tags"}
    | {"trace_id", "parent_run_id", "dotted_order"}
)
_FEEDBACK_BODY_KEYS = frozenset(
    {"id", "run_id", "key", "score", "feedback_source", "created_at", "modified_at"}
    | {"session_id", "start_time", "extend_trace_retention"}
)
_RUN_PATH = re.compile(r"/runs")
_FEEDBACK_PATH = re.compile(r"/feedback")
_SAFE_CODE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_UUID_TEXT = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_UUID = re.compile(_UUID_TEXT)
_DOTTED_SEGMENT = rf"\d{{8}}T\d{{12}}Z{_UUID_TEXT}"
_DOTTED_ORDER = re.compile(rf"{_DOTTED_SEGMENT}(?:\.{_DOTTED_SEGMENT})*")
_UUID_LENGTH = 36
_FORBIDDEN_HEADERS = frozenset({"authorization", "cookie", "x-service-key"})


class EgressBlocked(RuntimeError):
    """전선 방어가 요청을 막았다. 메시지에는 위반 코드만 담고 요청 내용은 담지 않는다."""


@dataclass(frozen=True)
class RunLineage:
    """보낸(또는 보낼) run 의 LangSmith 계층 식별자. 자식의 부모 입력으로 쓴다."""

    trace_id: uuid.UUID
    run_id: uuid.UUID
    dotted_order: str
    start_time: datetime


@dataclass(frozen=True)
class TraceExportOutcome:
    """export 한 번의 결과. 값은 담지 않고 코드와 표면 이름만 담는다."""

    status: str  # "exported" | "blocked" | "failed"
    reasons: tuple[str, ...] = ()
    dropped_surfaces: tuple[str, ...] = ()
    #: 전송에 성공했을 때 이 run 의 계층 식별자. 계층 없이 보냈으면 `None`.
    lineage: RunLineage | None = None


class EgressGuardSession(requests.Session):
    """`langsmith.Client` 가 쓰는 세션. 나가는 요청이 고정된 목적지 규칙을 지킬 때만 전송한다.

    - 호스트(스킴, 호스트, 포트)와 경로가 고정 목적지의 `POST /runs`, `POST /feedback` 인가
    - `x-api-key` 가 고정 자격인가, `x-tenant-id` 가 고정 workspace 인가, 요청별 인증 헤더가 없는가
    - 본문이 JSON 이고 표면별 허용 필드만 갖는가
    - 본문 어디에도 actor 식별자 키, 민감 값, canary 가 없는가

    막힌 요청은 `blocked` 에 위반 코드 묶음으로 쌓이고 전송 계층은 호출되지 않는다.
    """

    def __init__(
        self,
        *,
        api_url: str,
        project_name: str,
        api_key: str,
        workspace_id: str | None,
        canaries: Collection[str] = (),
        allowed_feedback_keys: Collection[str] = (),
        transport: Callable[..., requests.Response] | None = None,
    ) -> None:
        super().__init__()
        self._api_url = api_url.rstrip("/")
        parsed = urlsplit(self._api_url)
        self._origin = (parsed.scheme, parsed.netloc.lower())
        self._base_path = parsed.path.rstrip("/")
        self._project_name = project_name
        self._api_key = api_key
        self._workspace_id = workspace_id
        self._canaries = frozenset(canaries)
        self._allowed_feedback_keys = frozenset(allowed_feedback_keys)
        self._allowed_tags = frozenset(
            tag
            for mode in (DATA_MODE_PRODUCTION_REFS, DATA_MODE_SYNTHETIC)
            for tag in server_tags(mode)
        )
        self._transport = transport
        self.blocked: list[tuple[str, ...]] = []
        self.sent: int = 0

    # requests.Session.request 의 시그니처를 따른다(SDK 가 위치 인자 둘과 kwargs 로 부른다).
    def request(  # type: ignore[override]
        self, method: str, url: str, **kwargs: Any
    ) -> requests.Response:
        codes = self._violations(method.upper(), str(url), kwargs)
        if codes:
            self.blocked.append(codes)
            raise EgressBlocked(",".join(codes))
        self.sent += 1
        if self._transport is not None:
            return self._transport(method, url, **kwargs)
        return super().request(method, url, **kwargs)

    # -- 검사 ---------------------------------------------------------------

    def _violations(self, method: str, url: str, kwargs: dict[str, Any]) -> tuple[str, ...]:
        found: dict[str, None] = {}
        parsed = urlsplit(url)
        if (parsed.scheme, parsed.netloc.lower()) != self._origin:
            found["host_not_pinned"] = None
            return tuple(found)
        if not parsed.path.startswith(self._base_path):
            found["host_not_pinned"] = None
            return tuple(found)
        relative = parsed.path[len(self._base_path) :]
        surface = self._surface(method, relative)
        if surface is None or parsed.query or kwargs.get("params"):
            found["request_not_allowlisted"] = None
            return tuple(found)

        headers = {str(k).lower(): str(v) for k, v in (kwargs.get("headers") or {}).items()}
        if _FORBIDDEN_HEADERS & set(headers):
            found["credential_header_not_allowed"] = None
        if headers.get("x-api-key") != self._api_key:
            found["api_key_not_pinned"] = None
        tenant = headers.get("x-tenant-id")
        if tenant is not None and tenant != (self._workspace_id or ""):
            found["workspace_not_pinned"] = None

        body = self._json_body(kwargs)
        if body is None:
            found["body_not_json"] = None
            return tuple(found)
        if surface == "run":
            self._run_violations(body, found)
        else:
            self._feedback_violations(body, found)
        for code in find_egress_leaks(_without_usage_metadata(body), canaries=self._canaries):
            found[code] = None
        return tuple(found)

    @staticmethod
    def _surface(method: str, relative: str) -> str | None:
        if method == "POST" and _RUN_PATH.fullmatch(relative):
            return "run"
        if method == "POST" and _FEEDBACK_PATH.fullmatch(relative):
            return "feedback"
        return None

    @staticmethod
    def _json_body(kwargs: dict[str, Any]) -> Mapping[str, Any] | None:
        if kwargs.get("files"):
            return None
        raw = kwargs.get("data")
        if raw is None and "json" in kwargs:
            raw = kwargs["json"]
            return raw if isinstance(raw, dict) else None
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8", errors="strict")
        if not isinstance(raw, str):
            return None
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None

    def _run_violations(self, body: Mapping[str, Any], found: dict[str, None]) -> None:
        if set(body) - _RUN_BODY_KEYS:
            found["body_surface_not_allowed"] = None
        for key in ("events", "attachments", "serialized", "reference_example_id"):
            if body.get(key):
                found["body_surface_not_allowed"] = None
        if body.get("session_name") != self._project_name:
            found["project_not_pinned"] = None
        tags = body.get("tags") or []
        if not isinstance(tags, list) or set(tags) - self._allowed_tags:
            found["tag_not_allowed"] = None
        error = body.get("error")
        if error is not None and not (isinstance(error, str) and _SAFE_CODE.fullmatch(error)):
            found["error_not_safe_code"] = None
        extra = body.get("extra") or {}
        if not isinstance(extra, dict) or set(extra) - {"metadata"}:
            found["body_surface_not_allowed"] = None
        else:
            metadata = extra.get("metadata") or {}
            if not isinstance(metadata, dict) or set(metadata) - (
                ALLOWED_METADATA_KEYS | _SERVER_METADATA_KEYS | {USAGE_METADATA_FIELD}
            ):
                found["metadata_key_not_allowed"] = None
            elif USAGE_METADATA_FIELD in metadata and not is_valid_usage_metadata(
                metadata[USAGE_METADATA_FIELD]
            ):
                found["usage_metadata_not_valid"] = None
        if not _hierarchy_is_consistent(body):
            found["hierarchy_not_valid"] = None

    def _feedback_violations(self, body: Mapping[str, Any], found: dict[str, None]) -> None:
        if set(body) - _FEEDBACK_BODY_KEYS:
            found["feedback_surface_not_allowed"] = None
        if body.get("key") not in self._allowed_feedback_keys:
            found["feedback_key_not_allowed"] = None
        if body.get("extend_trace_retention") is not False:
            found["feedback_retention_extension"] = None
        source = body.get("feedback_source") or {}
        if not isinstance(source, dict) or source.get("metadata"):
            found["feedback_surface_not_allowed"] = None


def _without_usage_metadata(body: Mapping[str, Any]) -> Mapping[str, Any]:
    """`usage_metadata` 하위 객체를 뺀 사본. 키에 `token` 이 있어 일반 민감 키 검사에 걸리므로
    그 객체는 `is_valid_usage_metadata` 로 따로 검사한다(정확한 키 3개, 0 이상 정수)."""
    extra = body.get("extra")
    if not isinstance(extra, dict):
        return body
    metadata = extra.get("metadata")
    if not isinstance(metadata, dict) or USAGE_METADATA_FIELD not in metadata:
        return body
    scrubbed = {k: v for k, v in metadata.items() if k != USAGE_METADATA_FIELD}
    return {**body, "extra": {**extra, "metadata": scrubbed}}


def _hierarchy_is_consistent(body: Mapping[str, Any]) -> bool:
    """`trace_id`, `parent_run_id`, `dotted_order` 가 서로 맞는가.

    `trace_id` 와 `dotted_order` 는 함께 있거나 모두 없어야 하고(`parent_run_id` 는 둘이 있을 때만
    허용), dotted_order 의 마지막 조각이 이 run, 첫 조각이 trace, 끝에서 둘째 조각이 부모여야
    한다. 위조되거나 어긋난 계층이 다른 trace 에 섞이는 것을 전선에서 막는다.
    """
    trace_id = body.get("trace_id")
    parent_id = body.get("parent_run_id")
    dotted = body.get("dotted_order")
    if trace_id is None and dotted is None:
        return parent_id is None
    if not (isinstance(trace_id, str) and isinstance(dotted, str)):
        return False
    if not (_UUID.fullmatch(trace_id) and _DOTTED_ORDER.fullmatch(dotted)):
        return False
    ids = [segment[-_UUID_LENGTH:] for segment in dotted.split(".")]
    if ids[0] != trace_id or ids[-1] != body.get("id"):
        return False
    if parent_id is None:
        return len(ids) == 1
    return isinstance(parent_id, str) and len(ids) >= 2 and ids[-2] == parent_id


def build_langsmith_client(
    *, config: LangSmithDestinationConfig, api_key: str, session: EgressGuardSession
) -> Client:
    """환경 변수에 기대지 않는 명시적 `langsmith.Client`.

    모든 인자를 명시해 `LANGSMITH_*`/`LANGCHAIN_*`/`OTEL_*` 가 목적지, 샘플링, mode, 마스킹을 바꾸지
    못하게 한다. `info` 를 주입해 `/info` 조회(네트워크)를 없앤다.

    ⚠️ v2 resource(`client.runs`, `client.datasets` 등)는 `requests.Session` 이 아니라 별도 httpx
    클라이언트로 나가 전선 방어를 지나지 않는다(설치본 0.10.18 `client.py` 1596~1640행). 그래서
    접근자를 막은 하위 클래스를 쓴다. 이 경로의 시도는 `guard.blocked` 에 `v2_resource_not_allowed`
    로 남는다.
    """

    class _PinnedClient(Client):
        def _get_langsmith_api(self) -> Any:
            session.blocked.append(("v2_resource_not_allowed",))
            raise EgressBlocked("v2_resource_not_allowed")

        def _get_langsmith_api_sync(self) -> Any:
            session.blocked.append(("v2_resource_not_allowed",))
            raise EgressBlocked("v2_resource_not_allowed")

    return _PinnedClient(
        api_url=config.api_url,
        api_key=api_key,
        workspace_id=config.workspace_id,
        session=session,
        auto_batch_tracing=False,
        tracing_mode="langsmith",
        tracing_sampling_rate=1.0,
        hide_inputs=False,
        hide_outputs=False,
        hide_metadata=False,
        omit_traced_runtime_info=True,
        info=LangSmithInfo(version=""),
        disable_prompt_cache=True,
    )


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _segment(start: datetime, run_id: uuid.UUID) -> str:
    """dotted_order 한 조각. SDK(`_create_current_dotted_order`)와 같은 형식이다."""
    return start.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ") + str(run_id)


class LangSmithTraceExporter:
    """투영된 run 을 고정된 단일 목적지로 보낸다. 이 인스턴스가 서빙하는 목적지는 하나다."""

    def __init__(
        self,
        *,
        client: Client,
        guard: EgressGuardSession,
        config: LangSmithDestinationConfig,
        deploy: LangSmithDeployAllowlist,
        pin_store: TraceRoutePinStore,
        canaries: Collection[str] = (),
    ) -> None:
        self._client = client
        self._guard = guard
        self._config = config
        self._deploy = deploy
        self._allowlist = deploy.route_allowlist()
        self._pins = pin_store
        self._canaries = frozenset(canaries)

    @property
    def client(self) -> Client:
        """시험과 진단용. 이 Client 의 모든 요청은 `guard` 를 지난다."""
        return self._client

    @property
    def guard(self) -> EgressGuardSession:
        return self._guard

    # -- 공통 -----------------------------------------------------------------

    def _admit(self, binding: TraceRouteBindingV1) -> tuple[str, ...]:
        violations = route_binding_violations(binding, self._allowlist)
        if violations:
            return violations
        if binding.destination != self._config.destination:
            return ("destination_not_served",)
        return ()

    def _claim(self, binding: TraceRouteBindingV1) -> tuple[str, ...]:
        claim = self._pins.claim(binding.operation_ref, binding.sink, route_binding_ref(binding))
        return () if claim.ok else (claim.reason or "route_pin_refused",)

    def _send(self, action: Callable[[], object]) -> tuple[str, tuple[str, ...]]:
        before = len(self._guard.blocked)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                action()
        except Exception:  # noqa: BLE001 - 원인 코드만 남기고 내용은 남기지 않는다
            if len(self._guard.blocked) > before:
                codes = tuple(c for group in self._guard.blocked[before:] for c in group)
                return "blocked", codes
            return "failed", ("transport_error",)
        return "exported", ()

    # -- run ------------------------------------------------------------------

    def export_run(
        self,
        source: Mapping[str, Any],
        binding: TraceRouteBindingV1,
        *,
        parent: RunLineage | None = None,
    ) -> TraceExportOutcome:
        """run 한 건을 보낸다.

        `parent` 는 `parent_event_ref` 가 가리키는 부모 run 의 계층이다. 출처에 부모가 있는데
        `parent` 가 없으면 계층 없이(평평하게) 보내고 `lineage_unresolved` 를 남긴다. `parent` 가
        가리키는 run 이 출처의 `parent_event_ref` 와 다르면 보내지 않는다.
        """
        refused = self._admit(binding)
        if refused:
            return TraceExportOutcome("blocked", refused)
        result = project_trace_event(source, binding, canaries=self._canaries)
        if result.projection is None:
            return TraceExportOutcome("blocked", result.blocked_reasons, result.dropped_surfaces)
        projection = result.projection
        lineage, notes = self._lineage(projection, parent)
        if lineage is None and notes == ("parent_lineage_mismatch",):
            return TraceExportOutcome("blocked", notes, result.dropped_surfaces)
        pin_refused = self._claim(binding)
        if pin_refused:
            return TraceExportOutcome("blocked", pin_refused, result.dropped_surfaces)

        status, reasons = self._send(lambda: self._create_run(projection, lineage, parent))
        if status != "exported":
            return TraceExportOutcome(status, reasons, result.dropped_surfaces)
        return TraceExportOutcome(status, notes, result.dropped_surfaces, lineage)

    def root_lineage(
        self, binding: TraceRouteBindingV1, source_event_ref: str, started_at: str
    ) -> RunLineage:
        """root run 의 계층. 자식을 보내는 쪽이 root 의 시작 시각만 알 때(다른 프로세스에서
        이어 받은 run 등) 부모 입력을 만드는 데 쓴다. 보낸 root 와 같은 값이다."""
        run_id = self._run_id(route_binding_ref(binding), source_event_ref)
        start = _utc(started_at)
        return RunLineage(run_id, run_id, _segment(start, run_id), start)

    def _lineage(
        self, projection: TraceProjectionV1, parent: RunLineage | None
    ) -> tuple[RunLineage | None, tuple[str, ...]]:
        route_ref = projection.route_binding_ref
        run_id = self._run_id(route_ref, projection.source_event_ref)
        start = _utc(projection.started_at)
        if projection.parent_event_ref is None:
            return RunLineage(run_id, run_id, _segment(start, run_id), start), ()
        if parent is None:
            return None, ("lineage_unresolved",)
        if parent.run_id != self._run_id(route_ref, projection.parent_event_ref):
            return None, ("parent_lineage_mismatch",)
        # SDK(`RunTree.create_child`)와 같이 자식 시작 시각을 부모보다 이르게 두지 않는다.
        start = max(start, parent.start_time)
        dotted = f"{parent.dotted_order}.{_segment(start, run_id)}"
        return RunLineage(parent.trace_id, run_id, dotted, start), ()

    def _run_id(self, route_ref: str, source_event_ref: str) -> uuid.UUID:
        return uuid.uuid5(_RUN_ID_NAMESPACE, f"{route_ref}|{source_event_ref}")

    def _create_run(
        self,
        projection: TraceProjectionV1,
        lineage: RunLineage | None,
        parent: RunLineage | None,
    ) -> None:
        metadata: dict[str, Any] = {
            **projection.metadata,
            "route_binding_ref": projection.route_binding_ref,
            "source_event_ref": projection.source_event_ref,
            "execution_binding_ref": projection.execution_binding_ref,
            "storeos_data_mode": projection.data_mode,
        }
        if projection.usage_counts:
            metadata[USAGE_METADATA_FIELD] = {
                USAGE_COUNT_TO_METADATA[name]: count
                for name, count in projection.usage_counts.items()
            }
        start = lineage.start_time if lineage is not None else _utc(projection.started_at)
        end_time = _utc(projection.ended_at) if projection.ended_at else None
        if end_time is not None and end_time < start:
            end_time = start
        hierarchy: dict[str, Any] = {}
        if lineage is not None:
            hierarchy = {"trace_id": lineage.trace_id, "dotted_order": lineage.dotted_order}
            if parent is not None:
                hierarchy["parent_run_id"] = parent.run_id
        self._client.create_run(
            projection.name,
            dict(projection.inputs_or_refs),
            projection.run_type,  # type: ignore[arg-type]
            project_name=self._config.project_name,
            id=self._run_id(projection.route_binding_ref, projection.source_event_ref),
            start_time=start,
            end_time=end_time,
            outputs=dict(projection.outputs_or_refs),
            error=projection.safe_error_code,
            extra={"metadata": metadata},
            tags=list(server_tags(projection.data_mode)),
            **hierarchy,
        )

    # -- feedback / dataset ---------------------------------------------------

    def export_feedback(
        self, feedback: Mapping[str, Any], binding: TraceRouteBindingV1
    ) -> TraceExportOutcome:
        refused = self._admit(binding)
        if refused:
            return TraceExportOutcome("blocked", refused)
        result = project_feedback(feedback, binding, canaries=self._canaries)
        if result.projection is None:
            return TraceExportOutcome("blocked", result.blocked_reasons, result.dropped_surfaces)
        pin_refused = self._claim(binding)
        if pin_refused:
            return TraceExportOutcome("blocked", pin_refused, result.dropped_surfaces)

        projection = result.projection
        run_id = self._run_id(projection.route_binding_ref, projection.source_event_ref)
        status, reasons = self._send(
            lambda: self._client.create_feedback(
                run_id,
                projection.key,
                score=projection.score,
                extend_trace_retention=False,
                stop_after_attempt=1,
            )
        )
        return TraceExportOutcome(status, reasons, result.dropped_surfaces)

    def request_dataset_copy(
        self, request: Mapping[str, Any], binding: TraceRouteBindingV1
    ) -> TraceExportOutcome:
        """trace 에서 dataset 으로의 복사는 열지 않았다. 요청은 전송 없이 거부한다."""
        decision = decide_dataset_copy(request, binding)
        return TraceExportOutcome("blocked", decision.reasons)


def build_langsmith_exporter(
    *,
    deploy: LangSmithDeployAllowlist,
    destination: TraceDestinationV1,
    api_key: str,
    pin_store: TraceRoutePinStore,
    canaries: Collection[str] = (),
    transport: Callable[..., requests.Response] | None = None,
) -> LangSmithTraceExporter:
    """exporter 를 만든다. 기본은 꺼짐이므로 production 어디에서도 이 함수를 부르지 않는다.

    `api_key` 는 호출자(조립 코드)가 `destination.credential_ref` 를 비밀 저장소에서 풀어 넘긴다.
    이 모듈은 환경 변수나 파일에서 비밀을 읽지 않는다. `transport` 는 합성 전송 대역용이다.
    """
    config = deploy.config_for(destination)
    allowed_feedback_keys = frozenset(
        key for policy in TRACE_PROJECTION_POLICIES.values() for key in policy.allowed_feedback_keys
    )
    guard = EgressGuardSession(
        api_url=config.api_url,
        project_name=config.project_name,
        api_key=api_key,
        workspace_id=config.workspace_id,
        canaries=canaries,
        allowed_feedback_keys=allowed_feedback_keys,
        transport=transport,
    )
    client = build_langsmith_client(config=config, api_key=api_key, session=guard)
    return LangSmithTraceExporter(
        client=client,
        guard=guard,
        config=config,
        deploy=deploy,
        pin_store=pin_store,
        canaries=canaries,
    )


__all__ = [
    "TRACE_SINK_LANGSMITH",
    "EgressBlocked",
    "EgressGuardSession",
    "LangSmithTraceExporter",
    "RunLineage",
    "TraceExportOutcome",
    "build_langsmith_client",
    "build_langsmith_exporter",
]
