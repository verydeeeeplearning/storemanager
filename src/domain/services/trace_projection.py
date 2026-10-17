"""TraceRouteBindingV1 와 TraceProjectionV1: 외부 추적 sink 로 나가는 자료의 순수 계약.

PLAN_71 P71-C03.

## 이 모듈이 하는 일

외부 추적 sink(LangSmith)로 보낼 수 있는 것을 **허용 목록**으로 정의합니다. SDK 의 마스킹 훅
(`hide_inputs` 등)은 입력, 출력, metadata 만 가리고 tag, events, attachments, feedback,
dataset 복사는 가리지 않습니다. 그래서 가릴 것을 고르는 대신 **보낼 것만 고릅니다**.

- `TraceRouteBindingV1`: 한 operation 이 어느 목적지(endpoint, workspace, project,
  credential 한 벌)로 어떤 투영 정책과 보존 정책으로 나가는지 정합니다. 값은 전부 불투명
  ref 이고 URL 이나 비밀을 담지 않습니다.
- `TraceProjectionV1`: 실제로 나가는 run 한 건의 닫힌 필드 집합입니다.
- 피드백 투영과 dataset 복사 판단: 각 표면을 따로 검사합니다.

## 설계 원칙

1. **fail-closed**. 허용 목록에 없는 목적지, 정책, 필드는 보내지 않습니다. 검사 실패는
   가림(redaction)이 아니라 **이벤트 전체 차단**입니다. 가려서 보내면 가려지지 않은 변형이
   새기 때문입니다.
2. **알 수 없는 표면은 버립니다**. tag, events, attachments, 오류 원문, 알 수 없는 metadata
   키는 투영에 들어가지 않습니다. 버린 사실은 이름으로만 보고하고 값은 보고하지 않습니다.
3. **mode 는 서버 정책이 정합니다**. 입력에 붙은 tag 나 필드는 mode 를 바꾸지 못합니다.
4. **actor 식별자는 어떤 표면에서도 나가지 않습니다**. 키 이름과 canary 값을 모두 검사합니다.
5. 도메인은 stdlib 와 `src.domain` 만 import 합니다. SDK, HTTP, 환경 변수를 모릅니다.

이 모듈은 계약일 뿐 어떤 sink 도 조립하지 않습니다. 조립은 P71-C08 의
`observability/langsmith_sink.py` 와 composition 이 합니다. 선택된 sink 하나, 이중 전송 0,
actor_id 0 이라는 개정된 AGENTS.md §5 규칙(결정 D2-1)에서 이 계약은 actor_id 0 과 닫힌 필드를
맡습니다.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from typing import Any, Protocol

from src.domain.services.observability import (
    _SENSITIVE_KEY_PARTS,
    _SENSITIVE_VALUE_PATTERNS,
    is_opaque_ref,
)

TRACE_SINK_LANGSMITH = "langsmith"

DATA_MODE_PRODUCTION_REFS = "production_metadata_refs"
DATA_MODE_SYNTHETIC = "synthetic_semantic"
#: 승인된 평가 자료 투영. 승인 절차와 자료 등록이 생기기 전에는 정책으로 열 수 없다.
DATA_MODE_APPROVED_EVAL = "approved_eval_projection"
_ENABLED_DATA_MODES = frozenset({DATA_MODE_PRODUCTION_REFS, DATA_MODE_SYNTHETIC})

PROJECTION_SCHEMA_VERSION = "trace-projection-v1"
ROUTE_BINDING_REF_PREFIX = "routebind:"

RUN_TYPES = frozenset({"chain", "llm", "tool", "retriever", "prompt", "parser", "embedding"})

#: 서버가 정하는 tag. 입력 tag 는 쓰지 않는다.
SERVER_TAG_PREFIX = "storeos"
SERVER_MODE_TAG_PREFIX = "mode-"

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+=-]{0,127}")
_POLICY_REF_PATTERN = re.compile(r"[a-z][a-z0-9._-]{0,63}")
_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_CODE_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_PAYLOAD_KEY_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,31}")
_FEEDBACK_KEY_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,31}")

#: 값에 추가로 걸러야 하는 비밀 모양. 기존 4종(메일, API 키, 주민등록번호, 전화)에 더한다.
_EXTRA_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"\blsv2_[A-Za-z0-9_]{8,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
)
#: 정규화한 키가 이 집합이거나 이 접두로 시작하면 사람 식별자 키다.
_IDENTITY_KEYS = frozenset({"userid", "useremail", "username", "memberid", "customerid"})
_IDENTITY_KEY_PREFIXES = ("actor",)

#: 출처 이벤트의 최상위 키 중 투영에 쓰는 것.
_SOURCE_KEYS = frozenset(
    {
        "source_event_ref",
        "execution_binding_ref",
        "name",
        "run_type",
        "metadata",
        "inputs",
        "outputs",
        "started_at",
        "ended_at",
        "error",
        "error_code",
        "usage_refs",
        "trace_ref",
        "parent_event_ref",
        "usage_counts",
    }
)
#: 버린 표면을 이름으로 보고할 때 쓰는 닫힌 어휘. 그 밖의 키는 `unknown_surface` 로만 센다.
_NAMED_DROP_SURFACES = frozenset(
    {
        "tags",
        "events",
        "attachments",
        "extra",
        "serialized",
        "reference_example_id",
        "config",
        "feedback",
        "dataset",
        "data_mode",
        "comment",
        "value",
        "correction",
        "source_info",
        "extend_trace_retention",
        "error_text",
        "metadata:unknown_key",
    }
)

#: metadata 의 닫힌 키 집합. 값 형식은 키마다 정해져 있다.
_REF_METADATA_KEYS = frozenset(
    {
        "tenant_ref",
        "store_ref",
        "session_ref",
        "payload_ref",
        "cost_ref",
        "eval_ref",
        "trace_ref",
        "parent_event_ref",
    }
)
_TOKEN_METADATA_KEYS = frozenset(
    {
        "capability",
        "event_name",
        "span_kind",
        "event_seq",
        "graph_version",
        "prompt_version",
        "agent_version",
        "tool_registry_version",
        "model_policy_version",
        "model_name",
        "data_class",
        "retention_class",
        "termination_reason",
        "redaction_policy_ref",
        "trace_policy_ref",
    }
)
ALLOWED_METADATA_KEYS = _REF_METADATA_KEYS | _TOKEN_METADATA_KEYS

#: 사용량의 닫힌 키. 출처 이벤트와 투영 안에서는 `input`/`output`/`total` 로 부르고(키 이름에
#: `token` 이 없어야 `find_egress_leaks` 의 민감 키 검사를 일반 필드처럼 통과한다), 전송 본문의
#: `extra.metadata.usage_metadata` 에서만 LangSmith 가 읽는 `*_tokens` 이름을 쓴다. 전송 본문의 이
#: 하위 객체는 전용 검사(`is_valid_usage_metadata`)로 따로 통과시킨다.
#: 비용(금액)은 싣지 않는다 - LangSmith 의 `total_cost` 는 USD 이고 원장은 KRW 이다.
#: 비용은 `usage_refs` 의 `cost_ref` 로 원장과 잇는다.
USAGE_INPUT_KEYS = frozenset({"input", "output"})
USAGE_COUNT_TO_METADATA = {
    "input": "input_tokens",
    "output": "output_tokens",
    "total": "total_tokens",
}
USAGE_METADATA_KEYS = frozenset(USAGE_COUNT_TO_METADATA.values())
USAGE_METADATA_FIELD = "usage_metadata"
_MAX_TOKEN_COUNT = 1_000_000_000

_MAX_ITEMS = 50
_MAX_DEPTH = 4
_MAX_STRING = 2000


class TraceRouteBindingError(ValueError):
    """route binding 의 필드 형식이 계약을 어겼다."""


# ---------------------------------------------------------------------------
# 값 검사
# ---------------------------------------------------------------------------


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def is_identity_key(key: str) -> bool:
    """키 이름이 사람 식별자를 가리키는가(`actor_id`, `Actor-Id`, `user_id` 등)."""
    normalized = _norm_key(key)
    return normalized in _IDENTITY_KEYS or normalized.startswith(_IDENTITY_KEY_PREFIXES)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def _is_sensitive_value(text: str) -> bool:
    return any(p.search(text) for p in _SENSITIVE_VALUE_PATTERNS) or any(
        p.search(text) for p in _EXTRA_SENSITIVE_VALUE_PATTERNS
    )


def find_egress_leaks(value: Any, *, canaries: Collection[str] = ()) -> tuple[str, ...]:
    """JSON 모양 값을 끝까지 걸으며 새는 것을 찾는다. 코드만 돌려주고 값은 돌려주지 않는다.

    - `identity_key`: 사람 식별자 키(어느 깊이든)
    - `sensitive_key`: 민감 이름 조각이 든 키(`email`, `token`, `wage` 등)
    - `sensitive_value`: 메일, 비밀, 주민번호, 전화 모양의 문자열 값
    - `canary`: 호출자가 알려 준 금지 문자열이 키나 값에 포함됨

    전선 검사(전송 직전)와 투영 검사가 같은 함수를 씁니다.
    """
    found: dict[str, None] = {}
    canary_list = tuple(c for c in canaries if c)

    def check_text(text: str) -> None:
        if any(c in text for c in canary_list):
            found["canary"] = None

    def walk(node: Any, depth: int) -> None:
        if depth > 32:
            found["too_deep"] = None
            return
        if isinstance(node, Mapping):
            for key, child in node.items():
                key_text = str(key)
                if is_identity_key(key_text):
                    found["identity_key"] = None
                elif _is_sensitive_key(key_text):
                    found["sensitive_key"] = None
                check_text(key_text)
                walk(child, depth + 1)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child, depth + 1)
        elif isinstance(node, str):
            if _is_sensitive_value(node):
                found["sensitive_value"] = None
            check_text(node)
        elif node is not None and not isinstance(node, (bool, int, float)):
            found["unsupported_type"] = None
        else:
            check_text(str(node))

    walk(value, 0)
    return tuple(found)


def is_valid_usage_metadata(value: Any) -> bool:
    """`usage_metadata` 하위 객체가 정확히 허용된 모양인가: 키는 닫힌 집합, 값은 0 이상의 정수."""
    if not isinstance(value, Mapping) or not value:
        return False
    if not set(value) <= USAGE_METADATA_KEYS:
        return False
    return all(type(count) is int and 0 <= count <= _MAX_TOKEN_COUNT for count in value.values())


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# route binding
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TraceDestinationV1:
    """등록된 목적지 한 벌. endpoint, workspace, project, credential 은 따로 허용되지 않는다."""

    endpoint_ref: str
    workspace_ref: str
    project_ref: str
    credential_ref: str


@dataclass(frozen=True)
class TraceRouteBindingV1:
    """한 operation 의 추적 목적지. 서버가 파생하며 retry, child, resume 에서 바뀌지 않는다."""

    operation_ref: str
    sink: str
    endpoint_ref: str
    workspace_ref: str
    project_ref: str
    credential_ref: str
    projection_policy_ref: str
    created_at: str
    retention_policy_ref: str

    def __post_init__(self) -> None:
        for name in (
            "operation_ref",
            "endpoint_ref",
            "workspace_ref",
            "project_ref",
            "credential_ref",
        ):
            if not is_opaque_ref(getattr(self, name)):
                raise TraceRouteBindingError(f"{name} must be an opaque ref")
        for name in ("sink", "projection_policy_ref", "retention_policy_ref"):
            if not _POLICY_REF_PATTERN.fullmatch(getattr(self, name)):
                raise TraceRouteBindingError(f"{name} must be a plain policy token")
        if _parse_time(self.created_at) is None:
            raise TraceRouteBindingError("created_at must be an ISO-8601 time")

    @property
    def destination(self) -> TraceDestinationV1:
        return TraceDestinationV1(
            endpoint_ref=self.endpoint_ref,
            workspace_ref=self.workspace_ref,
            project_ref=self.project_ref,
            credential_ref=self.credential_ref,
        )


@dataclass(frozen=True)
class TraceRouteAllowlist:
    """배포가 허용한 목적지, 정책의 집합. 합집합이 아니라 한 벌 단위로 허용한다."""

    sinks: frozenset[str]
    destinations: frozenset[TraceDestinationV1]
    projection_policy_refs: frozenset[str]
    retention_policy_refs: frozenset[str]


def route_binding_ref(binding: TraceRouteBindingV1) -> str:
    """binding 의 안정된 식별자. `created_at` 을 뺀다 - retry 때 다시 파생해도 같아야 한다."""
    canonical = json.dumps(
        {
            "operation_ref": binding.operation_ref,
            "sink": binding.sink,
            "endpoint_ref": binding.endpoint_ref,
            "workspace_ref": binding.workspace_ref,
            "project_ref": binding.project_ref,
            "credential_ref": binding.credential_ref,
            "projection_policy_ref": binding.projection_policy_ref,
            "retention_policy_ref": binding.retention_policy_ref,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return ROUTE_BINDING_REF_PREFIX + sha256(canonical.encode("utf-8")).hexdigest()[:32]


def route_binding_violations(
    binding: TraceRouteBindingV1,
    allowlist: TraceRouteAllowlist,
    *,
    policies: Mapping[str, TraceProjectionPolicyV1] | None = None,
) -> tuple[str, ...]:
    """binding 이 배포 allowlist 안에 있는가. 위반 코드를 돌려주고, 비어 있으면 통과다."""
    registry = TRACE_PROJECTION_POLICIES if policies is None else policies
    violations: list[str] = []
    if binding.sink not in allowlist.sinks:
        violations.append("sink_not_allowed")
    if binding.destination not in allowlist.destinations:
        violations.append("destination_not_allowlisted")
    policy = registry.get(binding.projection_policy_ref)
    if policy is None or binding.projection_policy_ref not in allowlist.projection_policy_refs:
        violations.append("projection_policy_unknown")
    elif policy.data_mode not in _ENABLED_DATA_MODES:
        violations.append("data_mode_not_enabled")
    if binding.retention_policy_ref not in allowlist.retention_policy_refs:
        violations.append("retention_policy_not_allowlisted")
    return tuple(violations)


class TraceRoutePinStore(Protocol):
    """operation 의 목적지를 처음 쓰는 값으로 고정한다. 같은 값은 멱등, 다른 값은 거부한다."""

    def claim(self, operation_ref: str, sink: str, route_binding_ref: str) -> PinClaim: ...


@dataclass(frozen=True)
class PinClaim:
    ok: bool
    reason: str | None = None


# ---------------------------------------------------------------------------
# 투영 정책
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TraceProjectionPolicyV1:
    """서버가 정하는 투영 정책. `data_mode` 가 입출력 표면의 허용 범위를 정한다."""

    policy_ref: str
    data_mode: str
    allowed_feedback_keys: frozenset[str] = frozenset({"helpfulness", "correctness", "safety"})
    max_string_chars: int = _MAX_STRING
    max_items: int = _MAX_ITEMS
    max_depth: int = _MAX_DEPTH


TRACE_PROJECTION_POLICIES: Mapping[str, TraceProjectionPolicyV1] = {
    "lsproj-prod-refs-v1": TraceProjectionPolicyV1(
        "lsproj-prod-refs-v1", DATA_MODE_PRODUCTION_REFS
    ),
    "lsproj-synthetic-v1": TraceProjectionPolicyV1("lsproj-synthetic-v1", DATA_MODE_SYNTHETIC),
}


def server_tags(data_mode: str) -> tuple[str, ...]:
    """전송에 실리는 유일한 tag. 입력 tag 는 쓰지 않는다."""
    return (SERVER_TAG_PREFIX, f"{SERVER_MODE_TAG_PREFIX}{data_mode}")


# ---------------------------------------------------------------------------
# 투영
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TraceProjectionV1:
    """실제로 나가는 run 한 건. 필드는 닫혀 있다."""

    source_event_ref: str
    route_binding_ref: str
    execution_binding_ref: str
    name: str
    run_type: str
    metadata: dict[str, str]
    data_mode: str
    inputs_or_refs: dict[str, Any]
    outputs_or_refs: dict[str, Any]
    started_at: str
    ended_at: str | None
    safe_error_code: str | None
    usage_refs: tuple[str, ...]
    schema_version: str = PROJECTION_SCHEMA_VERSION
    #: 계층 연결용 불투명 ref. 둘 다 metadata 에도 실린다. 전송 직전에 exporter 가 run id 로 바꾼다.
    trace_ref: str | None = None
    parent_event_ref: str | None = None
    #: input/output/total 토큰 수(키는 `USAGE_COUNT_TO_METADATA` 의 왼쪽). 금액은 담지 않는다.
    usage_counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class TraceProjectionResult:
    projection: TraceProjectionV1 | None
    blocked_reasons: tuple[str, ...]
    dropped_surfaces: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return self.projection is not None


@dataclass(frozen=True)
class TraceFeedbackProjectionV1:
    route_binding_ref: str
    source_event_ref: str
    key: str
    score: float


@dataclass(frozen=True)
class TraceFeedbackResult:
    projection: TraceFeedbackProjectionV1 | None
    blocked_reasons: tuple[str, ...]
    dropped_surfaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetCopyDecision:
    allowed: bool
    reasons: tuple[str, ...]


@dataclass
class _Collector:
    blocked: dict[str, None] = field(default_factory=dict)
    dropped: dict[str, None] = field(default_factory=dict)

    def block(self, code: str) -> None:
        self.blocked[code] = None

    def drop(self, name: str) -> None:
        self.dropped[name if name in _NAMED_DROP_SURFACES else "unknown_surface"] = None


def _drop_unused_top_level(source: Mapping[str, Any], used: frozenset[str], c: _Collector) -> None:
    for key in source:
        key_text = str(key)
        if is_identity_key(key_text):
            c.block("identity_key")
        elif key_text not in used:
            c.drop(key_text)


def _project_metadata(raw: Any, c: _Collector) -> dict[str, str]:
    metadata: dict[str, str] = {}
    if raw is None:
        return metadata
    if not isinstance(raw, Mapping):
        c.block("metadata_invalid")
        return metadata
    for key, value in raw.items():
        key_text = str(key)
        if is_identity_key(key_text):
            c.block("identity_key")
            continue
        if key_text not in ALLOWED_METADATA_KEYS:
            if _is_sensitive_key(key_text):
                c.block("sensitive_key")
            else:
                c.drop("metadata:unknown_key")
            continue
        text = str(value)
        if key_text in _REF_METADATA_KEYS:
            valid = isinstance(value, str) and is_opaque_ref(text)
        else:
            valid = bool(_TOKEN_PATTERN.fullmatch(text)) and not _is_sensitive_value(text)
        if not valid:
            c.block("metadata_value_invalid")
            continue
        metadata[key_text] = text
    return metadata


def _project_ref_map(raw: Any, c: _Collector) -> dict[str, Any]:
    """운영 자료 mode - 값은 불투명 ref 만."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        c.block("payload_invalid")
        return {}
    result: dict[str, Any] = {}
    for key, value in raw.items():
        key_text = str(key)
        if is_identity_key(key_text):
            c.block("identity_key")
            continue
        if not _PAYLOAD_KEY_PATTERN.fullmatch(key_text) or _is_sensitive_key(key_text):
            c.block("payload_key_invalid")
            continue
        if not (isinstance(value, str) and is_opaque_ref(value)):
            c.block("non_ref_value")
            continue
        result[key_text] = value
    return result


def _project_synthetic_payload(
    raw: Any, policy: TraceProjectionPolicyV1, c: _Collector
) -> dict[str, Any]:
    """합성 의미 mode - 값이 나가되 민감하면 가리지 않고 이벤트를 차단한다."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        c.block("payload_invalid")
        return {}
    count = 0

    def clean(node: Any, depth: int) -> Any:
        nonlocal count
        count += 1
        if depth > policy.max_depth or count > policy.max_items:
            c.block("payload_too_large")
            return None
        if isinstance(node, Mapping):
            return {str(k): clean(v, depth + 1) for k, v in node.items()}
        if isinstance(node, (list, tuple)):
            return [clean(v, depth + 1) for v in node]
        if isinstance(node, str):
            if len(node) > policy.max_string_chars:
                c.block("payload_too_large")
                return None
            return node
        if node is None or isinstance(node, (bool, int, float)):
            return node
        c.block("payload_type_unsupported")
        return None

    cleaned = clean(raw, 0)
    return cleaned if isinstance(cleaned, dict) else {}


def project_trace_event(
    source: Mapping[str, Any],
    binding: TraceRouteBindingV1,
    *,
    policies: Mapping[str, TraceProjectionPolicyV1] | None = None,
    canaries: Collection[str] = (),
) -> TraceProjectionResult:
    """출처 이벤트를 `TraceProjectionV1` 로 투영한다. 검사 실패는 이벤트 전체 차단이다."""
    registry = TRACE_PROJECTION_POLICIES if policies is None else policies
    policy = registry.get(binding.projection_policy_ref)
    if policy is None or policy.data_mode not in _ENABLED_DATA_MODES:
        return TraceProjectionResult(None, ("projection_policy_unknown",))

    c = _Collector()
    _drop_unused_top_level(source, _SOURCE_KEYS, c)

    source_event_ref = source.get("source_event_ref")
    if not (isinstance(source_event_ref, str) and is_opaque_ref(source_event_ref)):
        c.block("source_event_ref_invalid")
    execution_ref = source.get("execution_binding_ref")
    if not (isinstance(execution_ref, str) and is_opaque_ref(execution_ref)):
        c.block("execution_binding_ref_invalid")
    name = source.get("name")
    if not (isinstance(name, str) and _NAME_PATTERN.fullmatch(name)):
        c.block("name_invalid")
    run_type = source.get("run_type")
    if run_type not in RUN_TYPES:
        c.block("run_type_invalid")
    started_at = source.get("started_at")
    if _parse_time(started_at) is None:
        c.block("started_at_invalid")
    ended_at = source.get("ended_at")
    if ended_at is not None and _parse_time(ended_at) is None:
        c.block("ended_at_invalid")

    usage_refs: list[str] = []
    raw_usage = source.get("usage_refs") or []
    if not isinstance(raw_usage, (list, tuple)):
        c.block("usage_ref_invalid")
        raw_usage = []
    for ref in raw_usage:
        if isinstance(ref, str) and is_opaque_ref(ref):
            usage_refs.append(ref)
        else:
            c.block("usage_ref_invalid")

    safe_error_code: str | None = None
    error_code = source.get("error_code")
    if error_code is not None:
        if isinstance(error_code, str) and _CODE_PATTERN.fullmatch(error_code):
            safe_error_code = error_code
        else:
            c.block("error_code_invalid")
    if source.get("error") is not None:
        # 오류 원문은 보내지 않는다. 코드가 없으면 분류되지 않은 오류로만 표시한다.
        c.drop("error_text")
        safe_error_code = safe_error_code or "error.unclassified"

    usage_counts: dict[str, int] = {}
    raw_usage = source.get("usage_counts")
    if raw_usage is not None:
        if (
            isinstance(raw_usage, Mapping)
            and raw_usage
            and set(raw_usage) <= USAGE_INPUT_KEYS
            and all(type(v) is int and 0 <= v <= _MAX_TOKEN_COUNT for v in raw_usage.values())
        ):
            usage_counts = {name: int(count) for name, count in raw_usage.items()}
            usage_counts["total"] = sum(usage_counts.values())
        else:
            c.block("usage_counts_invalid")

    raw_metadata = source.get("metadata")
    metadata_input: Any = raw_metadata
    if raw_metadata is None or isinstance(raw_metadata, Mapping):
        merged = dict(raw_metadata or {})
        for ref_key in ("trace_ref", "parent_event_ref"):
            if source.get(ref_key) is not None:
                merged[ref_key] = source[ref_key]
        metadata_input = merged
    metadata = _project_metadata(metadata_input, c)

    if policy.data_mode == DATA_MODE_PRODUCTION_REFS:
        inputs = _project_ref_map(source.get("inputs"), c)
        outputs = _project_ref_map(source.get("outputs"), c)
    else:
        inputs = _project_synthetic_payload(source.get("inputs"), policy, c)
        outputs = _project_synthetic_payload(source.get("outputs"), policy, c)
        for surface in (source.get("inputs"), source.get("outputs")):
            for code in find_egress_leaks(surface):
                c.block(code)

    if c.blocked:
        return TraceProjectionResult(None, tuple(c.blocked), tuple(c.dropped))

    projection = TraceProjectionV1(
        source_event_ref=str(source_event_ref),
        route_binding_ref=route_binding_ref(binding),
        execution_binding_ref=str(execution_ref),
        name=str(name),
        run_type=str(run_type),
        metadata=metadata,
        data_mode=policy.data_mode,
        inputs_or_refs=inputs,
        outputs_or_refs=outputs,
        started_at=str(started_at),
        ended_at=str(ended_at) if ended_at is not None else None,
        safe_error_code=safe_error_code,
        usage_refs=tuple(usage_refs),
        trace_ref=metadata.get("trace_ref"),
        parent_event_ref=metadata.get("parent_event_ref"),
        usage_counts=usage_counts,
    )
    leaks = find_egress_leaks(dataclasses.asdict(projection), canaries=canaries)
    # 합성 mode 의 입출력은 위에서 이미 검사했다. 마지막 검사는 canary 와 식별자 키만 본다.
    final = tuple(code for code in leaks if code in {"identity_key", "canary"})
    if final:
        return TraceProjectionResult(None, final, tuple(c.dropped))
    return TraceProjectionResult(projection, (), tuple(c.dropped))


def project_feedback(
    feedback: Mapping[str, Any],
    binding: TraceRouteBindingV1,
    *,
    policies: Mapping[str, TraceProjectionPolicyV1] | None = None,
    canaries: Collection[str] = (),
) -> TraceFeedbackResult:
    """피드백은 key 와 점수만 나간다. comment, value, correction, source_info 는 버린다."""
    registry = TRACE_PROJECTION_POLICIES if policies is None else policies
    policy = registry.get(binding.projection_policy_ref)
    if policy is None or policy.data_mode not in _ENABLED_DATA_MODES:
        return TraceFeedbackResult(None, ("projection_policy_unknown",))

    c = _Collector()
    _drop_unused_top_level(feedback, frozenset({"source_event_ref", "key", "score"}), c)

    source_event_ref = feedback.get("source_event_ref")
    if not (isinstance(source_event_ref, str) and is_opaque_ref(source_event_ref)):
        c.block("source_event_ref_invalid")
    key = feedback.get("key")
    if not (
        isinstance(key, str)
        and _FEEDBACK_KEY_PATTERN.fullmatch(key)
        and key in policy.allowed_feedback_keys
    ):
        c.block("feedback_key_not_allowed")
    raw_score = feedback.get("score")
    score: float | None = None
    if isinstance(raw_score, bool):
        score = 1.0 if raw_score else 0.0
    elif isinstance(raw_score, (int, float)) and 0 <= raw_score <= 1:
        score = float(raw_score)
    else:
        c.block("feedback_score_invalid")

    if c.blocked or score is None:
        return TraceFeedbackResult(None, tuple(c.blocked), tuple(c.dropped))
    if find_egress_leaks({"k": key, "r": source_event_ref}, canaries=canaries):
        return TraceFeedbackResult(None, ("canary",), tuple(c.dropped))
    return TraceFeedbackResult(
        TraceFeedbackProjectionV1(
            route_binding_ref=route_binding_ref(binding),
            source_event_ref=str(source_event_ref),
            key=str(key),
            score=score,
        ),
        (),
        tuple(c.dropped),
    )


def decide_dataset_copy(
    request: Mapping[str, Any], binding: TraceRouteBindingV1
) -> DatasetCopyDecision:
    """trace 에서 dataset 으로 복사하는 요청은 항상 거부한다.

    설계의 `automatic_trace_to_dataset_copy: false` 와 `copy_source_run_io: false` 를 따른다.
    승인된 평가 자료 투영(`DATA_MODE_APPROVED_EVAL`)은 승인 절차가 생기기 전에는 열리지 않는다.
    어떤 복사 표면을 요청했는지는 이름으로 남겨 호출자가 고칠 수 있게 한다.
    """
    del binding
    reasons = ["dataset_copy_disabled"]
    if request.get("source_run_id") is not None:
        reasons.append("copy_from_source_run")
    if request.get("use_source_run_io"):
        reasons.append("copy_source_run_io")
    if request.get("use_source_run_attachments"):
        reasons.append("copy_source_run_attachments")
    return DatasetCopyDecision(False, tuple(reasons))
