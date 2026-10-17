"""ModelGateway privacy, routing, budget, and audit boundary."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    AuditSink,
    EmbeddingResult,
    ModelBudgetLedger,
    ModelDecision,
    ModelRequest,
    ModelResult,
    ModelToolCall,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.services.agent_decision import parse_agent_decision
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.domain.services.safe_model_data import (
    contains_person_name_field,
    contains_sensitive_identity_data,
)
from src.domain.value_objects.decision import DECISION_MODELS
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger

_log = logging.getLogger(__name__)

Provider = Callable[
    [Mapping[str, Any]],
    "str | tuple[str, ModelUsage] | tuple[str, ModelUsage, tuple[ModelToolCall, ...]]",
]
"""provider 응답.

- `(text, usage)` — 계측된 단발 응답(기존)
- `(text, usage, tool_calls)` — ReAct 도구 호출을 함께 싣는다(PLAN_45 Phase 3.1, **선택**)
- bare `str` — 계측 없음. `_normalize`가 거부해 BLOCK으로 떨어진다(키 미설정 degrade 경로)
"""


class InvalidProviderToolCalls(ValueError):
    """provider가 도구 호출을 계약 밖 형태로 돌려줬다 — 조용히 버리지 않고 차단한다.

    도구 호출을 흘려버리면 에이전트가 "모델이 아무것도 안 했다"로 오해하고 루프를
    끝내버린다. 계약 위반은 무음 손실이 아니라 차단이어야 한다.
    """


def _validated_tool_calls(raw: Any) -> tuple[ModelToolCall, ...]:
    if not isinstance(raw, tuple):
        raise InvalidProviderToolCalls("provider tool calls must be a tuple")
    for call in raw:
        if not isinstance(call, ModelToolCall):
            raise InvalidProviderToolCalls("provider tool calls must be ModelToolCall")
        if not isinstance(call.name, str) or not call.name.strip():
            raise InvalidProviderToolCalls("provider tool call requires a tool name")
        if not isinstance(call.arguments, Mapping):
            raise InvalidProviderToolCalls("provider tool call arguments must be a mapping")
        if not isinstance(call.call_id, str) or not call.call_id.strip():
            raise InvalidProviderToolCalls("provider tool call requires a call id")
    return raw


EmbeddingProvider = Callable[
    [Mapping[str, Any]],
    "list[float] | tuple[list[float], ModelUsage]",
]

_DATA_CLASSES = {"public", "internal", "confidential", "restricted"}
_SENSITIVE = {"confidential", "restricted"}
_REDACTION_PROFILES = {
    "none",
    "default",
    "vision",
    "okf_embedding",
    "okf_ingest",
    "redact-contact-v1",
    "redact-staff-v1",
    "redact-image-ref-v1",
    "redact-customer-v1",
    "redact-business-v1",
    "redact-tax-v1",
    "redact-secret-v1",
}
_PII_CATEGORIES = {
    "address",
    "credential_secret",
    "customer_id",
    "email",
    "national_id",
    "personal_name",
    "phone",
    "staff_id",
    "staff_photo",
    "tax_document",
}
_ALWAYS_SENSITIVE_FIELDS = {
    "api_key",
    "authorization",
    "cookie",
    "credential",
    "credentials",
    "password",
    "private_key",
    "secret",
    "session_token",
    "access_token",
    "refresh_token",
}
_CONTACT_FIELDS = {"phone", "email", "address", "owner_name", "personal_name"}
_ROW_SENSITIVE_FIELDS = {
    "DCM-009": _CONTACT_FIELDS | {"staff_id", "staff_name", "employee_id", "employee_name"},
    "DCM-001": _CONTACT_FIELDS,
    "DCM-002": _CONTACT_FIELDS
    | {
        "availability_note",
        "availability_notes",
        "employee_id",
        "employee_name",
        "prompt",
        "preference",
        "preferences",
        "staff_id",
        "staff_name",
    },
    "DCM-004": _CONTACT_FIELDS | {"customer_id", "customer_name", "message_text", "review_author"},
    "DCM-005": {
        "account_number",
        "bom",
        "cost",
        "margin",
        "revenue",
        "sales",
    },
}
_PROFILE_SENSITIVE_FIELDS = {
    "okf_embedding": {"text"},
    "okf_ingest": {"image_data"},
    "vision": {"image_data"},
    "redact-image-ref-v1": {"image_data", "image_url", "signed_url"},
}
#: 🔒 payload 에 이것이 실려 있으면 **그 호출은 이미지에 대한 것**이다.
#:
#: ⚠️ 프로필로 판별하지 않는다 — `okf_ingest` 는 LightRAG **텍스트 추출**도 쓴다
#: (`lightrag_bridge.py`, payload = prompt·system_prompt·history). 프로필을 보면 그
#: 텍스트 경로까지 막힌다. 실제로 실려 있는 것을 본다.
#:
#: `photo_ref` 가 함께 들어간다 — 사진 판정 호출자는 바이트가 아니라 **참조 문자열**을
#: 보낼 수 있으므로, 바이트만 세면 정확히 그 경로를 놓친다. 그 호출자였던 `VisionDriver` 는
#: PLAN_70 Phase 3 D-23 에서 지웠으나 이 가드는 다른 호출자를 위해 남긴다.
_VISION_PAYLOAD_KEYS = ("image_data", "image_url", "signed_url", "photo_ref")
_VALUE_REDACTIONS = (
    (
        re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])"),
        "[REDACTED:email]",
    ),
    (
        re.compile(r"(?<!\d)01[016789](?:[-\s]?\d{3,4})(?:[-\s]?\d{0,4})?(?!\d)"),
        "[REDACTED:phone]",
    ),
    (
        re.compile(r"(?<!\d)\d{6}-?[1-8]\d{6}(?!\d)"),
        "[REDACTED:national_id]",
    ),
    (
        re.compile(r"(?i)\b(?:bearer\s+|nvapi-|sk-)[A-Za-z0-9._=/-]{8,}\b"),
        "[REDACTED:secret]",
    ),
)
_REDACTION_MARKER = re.compile(r"\[REDACTED(?::(?:email|phone|national_id|secret))?\]")
_PERSON_IDENTITY_LABEL = re.compile(
    r"(?ix)(?:\b(?:staff|employee|worker|personal|person|customer|client|owner|user)"
    r"[\s_-]+(?:full[\s_-]+)?(?:name|id|identifier|number)\b\s*(?::|=|\#|\bis\b)"
    r"|(?:직원|사원|근로자|고객|점주|소유자|사용자|개인)\s*"
    r"(?:이름|성명|명|아이디|ID|번호)\s*(?::|=|\#|은|는|이|가))"
)
_PERSON_IDENTITY_SUBJECTS = frozenset(
    {
        "staff",
        "employee",
        "worker",
        "personal",
        "person",
        "customer",
        "client",
        "owner",
        "user",
        "직원",
        "사원",
        "근로자",
        "고객",
        "점주",
        "소유자",
        "사용자",
        "개인",
    }
)
_PERSON_IDENTITY_ATTRIBUTES = frozenset(
    {"name", "full_name", "id", "identifier", "number", "이름", "성명", "명", "아이디", "번호"}
)
_DCM_ROWS: dict[str, tuple[str, str, str | None]] = {
    "DCM-000": ("public", "allow", None),
    "DCM-001": ("internal", "allow_redacted", None),
    "DCM-002": ("confidential", "allow_redacted", None),
    "DCM-003": ("restricted", "deny", "staff_photo"),
    "DCM-004": ("confidential", "allow_redacted", None),
    "DCM-005": ("confidential", "allow_redacted", None),
    "DCM-006": ("restricted", "deny", "tax_document"),
    "DCM-007": ("restricted", "deny", "credential_secret"),
    "DCM-008": ("internal", "allow", None),
}
_DCM_REGISTRIES = {"dc1": _DCM_ROWS, "static-dc": _DCM_ROWS}
_DCM_REGISTRIES["manager-dc-v1"] = {"DCM-009": ("confidential", "allow_redacted", None)}


def _has_unstructured_message_pii(
    messages: Any,
    pii_categories: tuple[str, ...],
    *,
    model_input: Mapping[str, Any] | None,
    trusted_candidate_tools: tuple[Mapping[str, Any], ...] | None,
) -> bool:
    """Reject identity text that field-aware redaction cannot safely project."""

    if not isinstance(messages, list):
        return False
    if {"personal_name", "staff_id"} & set(pii_categories):
        return bool(messages)
    for message in messages:
        if not isinstance(message, Mapping) or "content" not in message:
            return True
        content = message["content"]
        mirrored_input: Mapping[str, Any] | None = None
        if message.get("role") == "user" and isinstance(content, str) and model_input is not None:
            try:
                expected = json.dumps(model_input, ensure_ascii=False, sort_keys=True)
            except (TypeError, ValueError, RecursionError):
                expected = None
            if content == expected:
                mirrored_input = model_input
        if mirrored_input is not None:
            if _model_input_has_unstructured_pii(mirrored_input, trusted_candidate_tools):
                return True
            continue
        if _contains_unstructured_pii(content):
            return True
        # 🔒 도구 호출의 **인자**도 검사한다 (PLAN_46 F-13).
        # payload 레벨 잔여 스캔은 `messages`를 통째로 건너뛰고, 이 루프는 원래
        # `content`만 봤다 — 그 사이가 사각지대였다. 도구 대화를 실으면서
        # `tool_calls[].function.arguments`(런타임 데이터)가 그 틈으로 들어온다.
        #
        # ⚠️ **인자만** 본다. 처음엔 content 밖 필드를 통째로 재귀 검사했는데
        # OpenAI 형상의 `function.name` 키가 person-name 탐지기를 때려 **정상 도구 호출이
        # 전부 차단**됐다(실측). 나머지 필드(`id`·`type`·`function.name`)는 코드에서
        # 파생된 값이라 스캔 대상이 아니다 — 런타임 데이터는 인자뿐이다.
        if any(_contains_unstructured_pii(arguments) for arguments in _tool_arguments(message)):
            return True
    return False


def _tool_arguments(message: Mapping[str, Any]) -> tuple[Any, ...]:
    """메시지에 실린 도구 호출 인자들. 형태가 어긋나면 **빈 튜플이 아니라 원본**을 돌려준다.

    🔒 모양이 예상과 다르면 검사를 건너뛰는 대신 그 값을 그대로 스캔 대상에 넣는다 —
    "해석 못 하니 통과"는 우회로가 된다.
    """
    calls = message.get("tool_calls")
    if not isinstance(calls, (list, tuple)):
        return ()
    found: list[Any] = []
    for call in calls:
        if not isinstance(call, Mapping):
            found.append(call)
            continue
        # 우리 payload 형상: {"id","tool","arguments"}. `arguments`만 런타임 데이터다.
        if "arguments" in call:
            found.append(call["arguments"])
        else:
            # 모르는 형상이면 통째로 넣는다 — "해석 못 하니 통과"는 우회로가 된다.
            found.append(call)
    return tuple(item for item in found if item is not None)


def _has_unstructured_payload_pii(
    payload: Mapping[str, Any],
    pii_categories: tuple[str, ...],
    *,
    trusted_candidate_tools: tuple[Mapping[str, Any], ...] | None,
) -> bool:
    original_input = payload.get("input")
    original_messages = payload.get("messages")
    try:
        payload = _residual_scan_projection(payload)
    except ValueError:
        return True
    raw_input = payload.get("input")
    model_input = raw_input if isinstance(raw_input, Mapping) else None
    _restore_residual_message_mirrors(
        original_input,
        original_messages,
        model_input,
        payload.get("messages"),
    )
    if _model_input_has_unstructured_pii(raw_input, trusted_candidate_tools):
        return True
    if _has_unstructured_message_pii(
        payload.get("messages"),
        pii_categories,
        model_input=model_input,
        trusted_candidate_tools=trusted_candidate_tools,
    ):
        return True
    return any(
        _contains_unstructured_pii(value)
        for key, value in payload.items()
        if key not in {"input", "messages"}
    )


def _restore_residual_message_mirrors(
    original_input: Any,
    original_messages: Any,
    projected_input: Mapping[str, Any] | None,
    projected_messages: Any,
) -> None:
    """Keep a server-generated serialized input mirror aligned after marker removal."""

    if (
        not isinstance(original_input, Mapping)
        or not isinstance(original_messages, list)
        or projected_input is None
        or not isinstance(projected_messages, list)
    ):
        return
    try:
        original_mirror = json.dumps(original_input, ensure_ascii=False, sort_keys=True)
        projected_mirror = json.dumps(projected_input, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError, RecursionError):
        return
    for original, projected in zip(original_messages, projected_messages, strict=False):
        if (
            isinstance(original, Mapping)
            and original.get("role") == "user"
            and original.get("content") == original_mirror
            and isinstance(projected, dict)
        ):
            projected["content"] = projected_mirror


def _contains_unstructured_pii(value: Any) -> bool:
    return contains_sensitive_identity_data(value) or contains_person_name_field(value)


def _residual_scan_projection(
    value: Any,
    *,
    depth: int = 0,
    seen: set[int] | None = None,
) -> Any:
    """Remove only canonical redaction markers before scanning for residual PII.

    The provider payload keeps its field names and markers for auditability.  A
    second strict scan must not treat an already-redacted ``owner_phone`` key or
    ``[REDACTED:email]`` marker as leaked identity data, while any unredacted
    value under that key must still fail closed.
    """

    if depth > 12:
        raise ValueError("redacted payload exceeds the scan depth")
    if isinstance(value, str):
        return _REDACTION_MARKER.sub("", value)
    if isinstance(value, Mapping):
        if len(value) > 100:
            raise ValueError("redacted payload exceeds the collection bound")
        marker = id(value)
        active = seen if seen is not None else set()
        if marker in active:
            raise ValueError("redacted payload contains a cycle")
        active.add(marker)
        try:
            projected: dict[str, Any] = {}
            for key, item in value.items():
                if isinstance(item, str) and _REDACTION_MARKER.fullmatch(item):
                    continue
                projected[str(key)] = _residual_scan_projection(
                    item,
                    depth=depth + 1,
                    seen=active,
                )
            return projected
        finally:
            active.remove(marker)
    if isinstance(value, (list, tuple)):
        if len(value) > 100:
            raise ValueError("redacted payload exceeds the collection bound")
        marker = id(value)
        active = seen if seen is not None else set()
        if marker in active:
            raise ValueError("redacted payload contains a cycle")
        active.add(marker)
        try:
            return [_residual_scan_projection(item, depth=depth + 1, seen=active) for item in value]
        finally:
            active.remove(marker)
    return value


def _contains_unredactable_person_identity(
    value: Any,
    *,
    trusted_candidate_tools: tuple[Mapping[str, Any], ...] | None,
    depth: int = 0,
    seen: set[int] | None = None,
) -> bool:
    """Detect person names/IDs that value-pattern redaction cannot prove safe."""

    if depth > 12:
        return True
    if isinstance(value, str):
        normalized = " ".join(value.split())
        if _PERSON_IDENTITY_LABEL.search(normalized):
            return True
        stripped = normalized.lstrip()
        if not stripped.startswith(("{", "[")) or len(normalized.encode("utf-8")) > 16_384:
            return False
        try:
            decoded = json.loads(normalized)
        except (json.JSONDecodeError, RecursionError):
            return False
        return _contains_unredactable_person_identity(
            decoded,
            trusted_candidate_tools=trusted_candidate_tools,
            depth=depth + 1,
            seen=seen,
        )
    if isinstance(value, Mapping):
        if len(value) > 100:
            return True
        marker = id(value)
        active = seen if seen is not None else set()
        if marker in active:
            return True
        active.add(marker)
        try:
            for key, item in value.items():
                if key == "candidate_tools" and _matches_trusted_candidate_tools(
                    item, trusted_candidate_tools
                ):
                    continue
                alias = (
                    re.sub(
                        r"[^\w]+",
                        "_",
                        re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key).casefold(),
                    ).strip("_")
                    if isinstance(key, str)
                    else ""
                )
                parts = alias.split("_")
                if alias in {"name", "full_name", "이름", "성명"} or (
                    parts
                    and parts[0] in _PERSON_IDENTITY_SUBJECTS
                    and "_".join(parts[1:]) in _PERSON_IDENTITY_ATTRIBUTES
                ):
                    return True
                if _contains_unredactable_person_identity(
                    item,
                    trusted_candidate_tools=trusted_candidate_tools,
                    depth=depth + 1,
                    seen=active,
                ):
                    return True
            return False
        finally:
            active.remove(marker)
    if isinstance(value, (list, tuple)):
        if len(value) > 100:
            return True
        marker = id(value)
        active = seen if seen is not None else set()
        if marker in active:
            return True
        active.add(marker)
        try:
            return any(
                _contains_unredactable_person_identity(
                    item,
                    trusted_candidate_tools=trusted_candidate_tools,
                    depth=depth + 1,
                    seen=active,
                )
                for item in value
            )
        finally:
            active.remove(marker)
    return False


def _model_input_has_unstructured_pii(
    value: Any,
    trusted_candidate_tools: tuple[Mapping[str, Any], ...] | None,
) -> bool:
    if not isinstance(value, Mapping):
        return _contains_unstructured_pii(value)
    data = dict(value)
    candidates = data.get("candidate_tools")
    if _matches_trusted_candidate_tools(candidates, trusted_candidate_tools):
        data.pop("candidate_tools")
    return _contains_unstructured_pii(data)


def _matches_trusted_candidate_tools(
    value: Any,
    trusted_candidate_tools: tuple[Mapping[str, Any], ...] | None,
) -> bool:
    if trusted_candidate_tools is None:
        return False
    try:
        actual = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        expected = json.dumps(
            list(trusted_candidate_tools),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, RecursionError):
        return False
    return actual == expected


def _verified_candidate_tools(
    request: ModelRequest, policy: PolicySnapshot
) -> tuple[Mapping[str, Any], ...] | None:
    projection = request.context_projection
    if projection is None:
        return None
    candidates = projection.candidate_tools
    if any(
        not isinstance(candidate, Mapping)
        or not isinstance(candidate.get("name"), str)
        or candidate.get("name") not in policy.allowed_tools
        for candidate in candidates
    ):
        return None
    return candidates


class _EmbeddingCallFailed(RuntimeError):
    """임베딩 provider **호출 자체**가 터졌다 — 반환 계약 위반과 구별하려고 이름을 나눈다.

    🔴 잘못된 API 키가 던진 `UnicodeEncodeError`(= `ValueError` 하위형)가 예전엔
    "measured usage 없음" 으로 보고돼, 원인을 임베딩 계약에서 찾게 만들었다(실측
    2026-08-19). 봉쇄는 옳았고 이름이 틀렸다.
    """


@dataclass
class StaticModelGateway:
    provider: Provider
    embedding_provider: EmbeddingProvider | None = None
    provider_name: str | None = None
    embedding_provider_name: str | None = None
    model_name: str | None = None
    embedding_model_name: str | None = None
    # 근거 대조(grounding) 전용 슬롯 — identity 모델과 **달라야 한다**(PLAN_46 Phase 3).
    review_provider: Provider | None = None
    review_provider_name: str | None = None
    review_model_name: str | None = None
    audit: list[dict[str, str]] = field(default_factory=list)
    audit_sink: AuditSink | None = None
    audit_required: bool = False
    budget_ledger: ModelBudgetLedger = field(default_factory=InMemoryModelBudgetLedger)
    # 🔴 **이 게이트웨이 뒤의 provider 가 이미지를 보는가**(사용자 지적 2026-08-31).
    #
    #    기본값이 False 인 것은 fail-closed 다. 텍스트 모델에 사진 판정을 시키면
    #    오류가 나지 않는다 — **본 적 없는 것에 대해 자신 있게 답한다.** 실측:
    #      · `build_model_gateway()` 의 슬롯은 text·review 둘뿐이고 둘 다 DeepSeek 이다.
    #      · `classify()` 는 `_run()` 그대로라 **vision 전용 슬롯이 없다.**
    #      · `deepseek_provider` 가 쓰는 `_to_messages` 는 `prompt`·`text`·`input` 만 읽는다 —
    #        `image_data`·`photo_ref`·`checklist` 는 **조용히 버려진다**(예외 없음).
    #    ⇒ 사진 판정 호출자(지운 `VisionDriver` 가 그랬다)를 제품 게이트웨이에 꿰으면 모델은
    #      `"vision:checklist:v1"` 한 줄만 보고 pass/fail 과 confidence 를 돌려준다 —
    #      장애가 아니라 **환각**이다.
    vision_capable: bool = False

    def complete(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._run(request, policy, budget)

    def classify(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        return self._run(request, policy, budget)

    def embed(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> EmbeddingResult:
        decision, reason = self._decide(
            request,
            policy,
            self.embedding_provider_name,
            self.embedding_model_name,
            model_route="embedding",
        )
        if decision is ModelDecision.BLOCK:
            self._record_event("embed.block", request, decision=decision, reason=reason)
            return EmbeddingResult(
                request_id=request.request_id,
                decision=decision,
                vector=None,
                reason=reason,
            )
        if self.embedding_provider is None:
            reason = "embedding provider missing"
            self._record_event("embed.block", request, decision=ModelDecision.BLOCK, reason=reason)
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        raw_payload = (
            self._redact(request.raw_payload, request)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        admission_reason, estimator_version, estimated_input, reserved_output, reserved_cost = (
            self._admission(
                raw_payload,
                request,
                budget,
                self.embedding_model_name,
                embedding=True,
            )
        )
        if admission_reason is not None:
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=admission_reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=admission_reason,
            )
        reservation = self.budget_ledger.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        if not reservation.allowed:
            reason = reservation.reason or "model budget reservation denied"
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        # 텍스트 경로와 같은 이유로 호출과 정규화를 가른다(위 주석 참조).
        try:
            try:
                raw_embedding = self.embedding_provider(raw_payload)
            except (TypeError, ValueError) as exc:
                raise _EmbeddingCallFailed(
                    f"embedding provider call raised {type(exc).__name__}"
                ) from exc
            vector, usage = self._normalize_embedding(raw_embedding)
        except (_EmbeddingCallFailed, TypeError, ValueError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, _EmbeddingCallFailed)
                else "embedding provider did not return measured usage"
            )
            self._mark_unknown(request, reason_code=reason)
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                usage_status="missing",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                reason=reason,
            )
        usage_reason = self._usage_validation_reason(
            usage, request, self.embedding_model_name, embedding=True
        )
        if usage_reason is not None:
            self._mark_unknown(request, reason_code=usage_reason)
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage_status="invalid",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                usage=usage,
                reason=usage_reason,
            )
        try:
            self.budget_ledger.settle(request, usage)
        except Exception:  # noqa: BLE001 — durable reconciliation owns recovery
            self._mark_unknown(request, reason_code="settlement_failed", usage=usage)
            settle_reason = "model usage settlement pending reconciliation"
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=settle_reason,
                usage=usage,
                usage_status="unknown",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                usage=usage,
                reason=settle_reason,
            )
        usage_reason = self._usage_budget_reason(usage, budget)
        if usage_reason is not None:
            self._record_event(
                "embed.block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage=usage,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return EmbeddingResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                vector=None,
                usage=usage,
                reason=usage_reason,
            )
        self._check_soft_cap(usage, budget, request)
        self._record_event(
            f"embed.{decision.value}",
            request,
            decision=decision,
            usage=usage,
            estimator_version=estimator_version,
            reserved_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        return EmbeddingResult(
            request_id=request.request_id,
            decision=decision,
            vector=tuple(vector),
            usage=usage,
            reason=reason,
        )

    def _vision_block_reason(self, request: ModelRequest) -> str | None:
        """🔴 이미지 호출을 **이미지를 모르는 슬롯**으로 보내려는가.

        막지 않으면 실패가 **조용하다**: provider 가 이미지 키를 모르니 그냥
        버리고, 모델은 남은 텍스트로 답한다. 대답은 오류가 아니라 **pass/fail 과
        confidence** 이고, 그것이 그대로 판정으로 저장된다.
        """
        if self.vision_capable:
            return None
        payload = request.raw_payload
        carried = [k for k in _VISION_PAYLOAD_KEYS if payload.get(k) not in (None, "", [], {})]
        if not carried:
            return None
        return (
            "vision payload routed to a slot without a vision encoder "
            f"(keys={','.join(carried)}); set vision_capable=True on the gateway "
            "whose provider actually reads images"
        )

    def _run(
        self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> ModelResult:
        # 🔒 **슬롯을 고르기 전에** 묻는다 — 어느 슬롯이든 이 게이트웨이
        #    뒤에는 이미지를 보는 provider 가 없다는 선언이기 때문이다.
        vision_reason = self._vision_block_reason(request)
        if vision_reason is not None:
            self._record_event("block", request, decision=ModelDecision.BLOCK, reason=vision_reason)
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=vision_reason,
            )
        # 어느 슬롯이 이 호출을 소유하는가. 라우트별로 provider·모델명이 갈리고,
        # 예산 산정(`_admission`)과 실제 호출도 그 슬롯을 따라간다.
        route = "review" if request.model_route == "review" else "identity"
        if route == "review":
            provider, provider_name, model_name = (
                self.review_provider,
                self.review_provider_name,
                self.review_model_name,
            )
        else:
            provider, provider_name, model_name = (
                self.provider,
                self.provider_name,
                self.model_name,
            )
        decision, reason = self._decide(
            request,
            policy,
            provider_name,
            model_name,
            model_route=route,
        )
        if decision is ModelDecision.BLOCK:
            self._record_event("block", request, decision=decision, reason=reason)
            return ModelResult(
                request_id=request.request_id,
                decision=decision,
                output_ref=None,
                reason=reason,
            )

        raw_payload = (
            self._redact(request.raw_payload, request)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(request.raw_payload)
        )
        # 🔑 도구 스키마 합류 지점 — **redaction 뒤, admission 앞**. 순서가 곧 설계다:
        #
        #   redaction 뒤: 스키마는 코드 산출물이라 마스킹 대상이 아니다. 앞에 두면
        #     redactor가 스키마를 망가뜨려 모델이 도구를 못 읽는다.
        #   admission 앞: `estimate_input_tokens`는 payload **전체**를 직렬화해 센다.
        #     뒤에 두면 스키마 크기만큼 예산이 **체계적으로 과소 계상**된다
        #     (JUDGMENT_SCHEMA만 ~2KB이고 ReAct는 매 턴 도구를 재바인딩한다).
        #
        # BLOCK은 이 지점 위에서 이미 반환됐으므로 차단된 호출에 스키마가 실릴 길이 없다.
        if request.tool_schemas:
            raw_payload["tools"] = [dict(schema) for schema in request.tool_schemas]
        admission_reason, estimator_version, estimated_input, reserved_output, reserved_cost = (
            self._admission(raw_payload, request, budget, model_name, embedding=False)
        )
        if admission_reason is not None:
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=admission_reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=admission_reason,
            )
        reservation = self.budget_ledger.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        if not reservation.allowed:
            reason = reservation.reason or "model budget reservation denied"
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=reason,
            )
        payload = self._with_sampling_envelope(raw_payload, request, budget)
        # 🔴 **호출이 터진 것과 반환 계약을 어긴 것은 다르다** (실측 2026-08-19).
        #    잘못된 API 키가 던진 `UnicodeEncodeError`(= `ValueError` 하위형)가
        #    "measured usage 없음" 으로 보고돼, 원인을 임베딩 계약에서 찾게 만들었다.
        #    봉쇄는 옳았고 **이름이 틀렸다** — 그래서 두 단계를 갈랐다.
        #    🔒 예외 **클래스 이름**만 싣는다: 메시지 본문에는 페이로드 조각이 섞일 수
        #    있고, 차단 사유가 그 요청의 사본이 되면 안 된다.
        failure: str | None = None
        if provider is None:
            failure = "selected model provider is not configured"
        else:
            try:
                raw_completion = provider(payload)
            except (TypeError, ValueError) as exc:
                failure = f"provider call raised {type(exc).__name__}"
            else:
                try:
                    output_ref, usage, tool_calls = self._normalize(raw_completion)
                except (TypeError, ValueError) as exc:
                    failure = (
                        str(exc)
                        if isinstance(exc, InvalidProviderToolCalls)
                        else "provider did not return measured usage"
                    )
        if failure is not None:
            reason = failure
            self._mark_unknown(request, reason_code=reason)
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=reason,
                usage_status="missing",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                reason=reason,
            )
        usage_reason = self._usage_validation_reason(
            usage,
            request,
            model_name,
            embedding=False,
            completion=output_ref,
        )
        if usage_reason is not None:
            self._mark_unknown(request, reason_code=usage_reason)
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage_status="invalid",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage=usage,
                reason=usage_reason,
            )
        try:
            self.budget_ledger.settle(request, usage)
        except Exception:  # noqa: BLE001 — durable reconciliation owns recovery
            self._mark_unknown(request, reason_code="settlement_failed", usage=usage)
            settle_reason = "model usage settlement pending reconciliation"
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=settle_reason,
                usage=usage,
                usage_status="unknown",
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage=usage,
                reason=settle_reason,
            )
        usage_reason = self._usage_budget_reason(usage, budget)
        if usage_reason is not None:
            self._record_event(
                "block",
                request,
                decision=ModelDecision.BLOCK,
                reason=usage_reason,
                usage=usage,
                estimator_version=estimator_version,
                reserved_input_tokens=estimated_input,
                reserved_output_tokens=reserved_output,
                reserved_cost_krw=reserved_cost,
            )
            return ModelResult(
                request_id=request.request_id,
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage=usage,
                reason=usage_reason,
            )
        structured_output = None
        durable_output_ref = output_ref
        if request.output_schema_ref is not None:
            if request.output_schema_ref != "agent-decision.v2":
                schema_reason = f"unsupported output schema: {request.output_schema_ref}"
                self._record_event(
                    "output.block",
                    request,
                    decision=ModelDecision.BLOCK,
                    reason=schema_reason,
                    usage=usage,
                    estimator_version=estimator_version,
                    reserved_input_tokens=estimated_input,
                    reserved_output_tokens=reserved_output,
                    reserved_cost_krw=reserved_cost,
                )
                return ModelResult(
                    request_id=request.request_id,
                    decision=ModelDecision.BLOCK,
                    output_ref=None,
                    usage=usage,
                    reason=schema_reason,
                )
            try:
                structured_output = parse_agent_decision(output_ref)
            except InvalidValue as exc:
                schema_reason = f"invalid agent decision: {exc}"
                self._record_event(
                    "output.block",
                    request,
                    decision=ModelDecision.BLOCK,
                    reason=schema_reason,
                    usage=usage,
                    estimator_version=estimator_version,
                    reserved_input_tokens=estimated_input,
                    reserved_output_tokens=reserved_output,
                    reserved_cost_krw=reserved_cost,
                )
                return ModelResult(
                    request_id=request.request_id,
                    decision=ModelDecision.BLOCK,
                    output_ref=None,
                    usage=usage,
                    reason=schema_reason,
                )
            durable_output_ref = "sha256:" + hashlib.sha256(output_ref.encode("utf-8")).hexdigest()
        self._check_soft_cap(usage, budget, request)
        self._record_event(
            decision.value,
            request,
            decision=decision,
            usage=usage,
            estimator_version=estimator_version,
            reserved_input_tokens=estimated_input,
            reserved_output_tokens=reserved_output,
            reserved_cost_krw=reserved_cost,
        )
        return ModelResult(
            request_id=request.request_id,
            decision=decision,
            output_ref=durable_output_ref,
            structured_output=structured_output,
            usage=usage,
            reason=reason,
            # 도구 호출은 **통과한 호출에만** 실린다. 위 BLOCK 경로들은 전부
            # 기본값 ()을 유지하므로 차단된 호출이 도구 호출을 흘리지 않는다.
            tool_calls=tool_calls,
        )

    def _mark_unknown(
        self,
        request: ModelRequest,
        *,
        reason_code: str,
        usage: ModelUsage | None = None,
    ) -> None:
        """Best-effort queue handoff for provider/settlement uncertainty.

        In-memory and test ledgers do not expose reconciliation.  Durable
        ledgers do; an unavailable queue must not turn a provider failure into
        an exception containing request data.
        """

        marker = getattr(self.budget_ledger, "mark_unknown", None)
        if not callable(marker):
            return
        try:
            marker(request, reason_code=reason_code, usage=usage)
        except Exception as exc:  # noqa: BLE001 — preserve the gateway boundary
            _log.warning(
                "모델 호출 미확정 표식 기록 실패 tenant=%s — %s",
                request.identity.tenant_id,
                type(exc).__name__,
            )

    def _record_event(
        self,
        event: str,
        request: ModelRequest,
        *,
        decision: ModelDecision,
        reason: str | None = None,
        usage: ModelUsage | None = None,
        usage_status: str | None = None,
        estimator_version: str = "",
        reserved_input_tokens: int = 0,
        reserved_output_tokens: int = 0,
        reserved_cost_krw: int = 0,
    ) -> None:
        entry = {
            "event": event,
            "request": request.request_id,
            "tenant_id": request.identity.tenant_id,
            "actor_id": request.identity.actor_id,
            "run_id": request.identity.run_id,
            "decision": decision.value,
            "data_class": request.data_class,
            "redaction_profile": request.redaction_profile,
        }
        if reason:
            entry["reason"] = reason
        if estimator_version:
            entry.update(
                {
                    "estimator_version": estimator_version,
                    "reserved_input_tokens": str(reserved_input_tokens),
                    "reserved_output_tokens": str(reserved_output_tokens),
                    "reserved_cost_krw": str(reserved_cost_krw),
                }
            )
        if usage is not None:
            usage_provenance = usage["usage_provenance"]
            entry.update(
                {
                    "usage_status": usage_provenance,
                    "input_tokens": str(usage["input_tokens"]),
                    "output_tokens": str(usage["output_tokens"]),
                    "model_name": usage["model_name"],
                    "latency_ms": str(usage["latency_ms"]),
                    "estimated_cost_krw": str(usage["estimated_cost_krw"]),
                    "input_estimation_error": str(usage["input_tokens"] - reserved_input_tokens),
                    "usage_provenance": usage_provenance,
                    "usage_estimator_version": usage["usage_estimator_version"],
                }
            )
        elif usage_status:
            entry["usage_status"] = usage_status
        self._record(entry)

    def _record(self, entry: dict[str, str]) -> None:
        self.audit.append(entry)
        if self.audit_sink is None:
            return
        try:
            self.audit_sink.record(entry)
        except Exception as exc:  # noqa: BLE001
            if self.audit_required:
                raise RuntimeError("required model audit persistence failed") from exc
            _log.warning("audit sink record failed and was isolated: %s", exc)

    def _normalize(self, raw: Any) -> tuple[str, ModelUsage, tuple[ModelToolCall, ...]]:
        """provider 응답을 (텍스트, usage, 도구호출)로 정규화한다.

        도구 호출이 없는 provider는 기존대로 2-튜플을 돌려준다 — ReAct가 아닌 경로
        (임베딩 요약·단발 판정)를 3-튜플로 강제할 이유가 없다. 도구 호출을 내는
        provider만 3번째 원소를 싣는다(PLAN_45 Phase 3.1).
        """
        if not isinstance(raw, tuple) or len(raw) not in (2, 3):
            raise ValueError("measured provider result required")
        output_ref, usage = raw[0], raw[1]
        if not isinstance(output_ref, str) or not isinstance(usage, dict):
            raise TypeError("invalid measured provider result")
        return (
            output_ref,
            cast(ModelUsage, usage),
            _validated_tool_calls(raw[2] if len(raw) == 3 else ()),
        )

    def _normalize_embedding(
        self,
        raw: list[float] | tuple[list[float], ModelUsage],
    ) -> tuple[list[float], ModelUsage]:
        if not isinstance(raw, tuple) or len(raw) != 2:
            raise ValueError("measured embedding result required")
        vector, usage = raw
        if not isinstance(vector, list) or not isinstance(usage, dict):
            raise TypeError("invalid measured embedding result")
        return vector, usage

    @staticmethod
    def _check_soft_cap(usage: ModelUsage, budget: TokenBudget, request: ModelRequest) -> None:
        pct = budget.warning_threshold_pct
        if pct is None or budget.max_cost_krw <= 0:
            return
        threshold = budget.max_cost_krw * pct / 100.0
        if usage["estimated_cost_krw"] >= threshold:
            _log.warning(
                "ModelGateway soft-cap warning: request=%s cost=%dKRW threshold=%.0fKRW",
                request.request_id,
                usage["estimated_cost_krw"],
                threshold,
            )

    @staticmethod
    def _decide(
        request: ModelRequest,
        policy: PolicySnapshot,
        selected_provider: str | None = None,
        selected_model: str | None = None,
        *,
        model_route: str = "identity",
    ) -> tuple[ModelDecision, str]:
        pd = request.privacy_decision
        if pd is None:
            return ModelDecision.BLOCK, "PrivacyDecision missing; provider call blocked"
        if request.identity.tenant_id != policy.tenant_id:
            return ModelDecision.BLOCK, "request and policy tenant mismatch"
        if not (
            request.identity.model_policy_version
            == request.model_policy_version
            == policy.model_policy_version
        ):
            return ModelDecision.BLOCK, "model policy version mismatch"
        if not (request.identity.policy_version == policy.policy_version == pd.policy_version):
            return ModelDecision.BLOCK, "policy version mismatch"
        if request.data_class not in _DATA_CLASSES:
            return ModelDecision.BLOCK, "unknown data class"
        if (
            pd.request_id,
            pd.purpose,
            pd.data_class,
            pd.redaction_profile,
            pd.trace_policy,
            pd.legal_basis,
            pd.consent_refs,
        ) != (
            request.request_id,
            request.purpose,
            request.data_class,
            request.redaction_profile,
            request.trace_policy,
            request.legal_basis,
            request.consent_refs,
        ):
            return ModelDecision.BLOCK, "PrivacyDecision does not bind to ModelRequest"
        if request.redaction_profile not in _REDACTION_PROFILES:
            return ModelDecision.BLOCK, "unsupported redaction profile"
        if any(category not in _PII_CATEGORIES for category in request.pii_categories):
            return ModelDecision.BLOCK, "unsupported PII category"
        legal_basis = request.legal_basis.strip().lower()
        if not legal_basis:
            return ModelDecision.BLOCK, "legal basis missing"
        if "consent" in legal_basis and not request.consent_refs:
            return ModelDecision.BLOCK, "consent legal basis requires consent refs"
        if pd.data_classification_policy_ref != policy.data_classification_policy_ref:
            return ModelDecision.BLOCK, "data classification policy mismatch"
        rows = _DCM_REGISTRIES.get(policy.data_classification_policy_ref)
        if rows is None:
            return ModelDecision.BLOCK, "unsupported data classification policy"
        row = rows.get(pd.data_classification_row_id)
        if row is None or row[0] != request.data_class:
            return ModelDecision.BLOCK, "data classification row mismatch"
        if pd.data_classification_row_id == "DCM-009" and (
            request.purpose != "manager_intake"
            or request.trace_policy != "metrics_only"
            or legal_basis != "contract"
            or bool(
                {"credential_secret", "tax_document", "staff_photo", "national_id"}
                & set(request.pii_categories)
            )
        ):
            return ModelDecision.BLOCK, "private manager classification purpose/trace mismatch"
        if pd.data_classification_row_id == "DCM-008":
            return ModelDecision.BLOCK, "trace metadata row cannot authorize model payloads"
        if row[1] == "deny":
            return ModelDecision.BLOCK, "data classification denies model transfer"
        if row[1] == "allow_redacted" and request.redaction_profile == "none":
            return ModelDecision.BLOCK, "classification requires a redaction profile"
        if request.data_class == "restricted":
            return ModelDecision.BLOCK, "restricted data requires an explicit allow row"
        identity_model = request.identity.model_name
        if not identity_model or identity_model not in policy.allowed_models:
            return ModelDecision.BLOCK, "identity model not allowed"
        if request.model_route != model_route:
            return ModelDecision.BLOCK, "model route mismatch"
        if request.replay_semantics == "byte_deterministic" and request.seed is None:
            return ModelDecision.BLOCK, "byte_deterministic replay requires seed"
        if request.output_schema_ref not in (None, "agent-decision.v2"):
            return ModelDecision.BLOCK, "unsupported output schema"
        if not set(request.provider_allowlist) & set(policy.provider_allowlist):
            return ModelDecision.BLOCK, "no allowed provider"
        if not selected_provider:
            return ModelDecision.BLOCK, "selected provider missing"
        if (
            selected_provider not in request.provider_allowlist
            or selected_provider not in policy.provider_allowlist
        ):
            return ModelDecision.BLOCK, f"provider {selected_provider} not allowed"
        if not selected_model:
            return ModelDecision.BLOCK, "selected model missing"
        if model_route == "identity":
            if selected_model != identity_model or selected_model not in policy.allowed_models:
                return ModelDecision.BLOCK, f"model {selected_model} not allowed"
        elif model_route == "embedding":
            if not policy.embedding_provider or not policy.embedding_model:
                return ModelDecision.BLOCK, "embedding route missing from frozen policy"
            if selected_provider != policy.embedding_provider:
                return ModelDecision.BLOCK, "embedding provider differs from frozen policy"
            if selected_model != policy.embedding_model:
                return ModelDecision.BLOCK, "embedding model differs from frozen policy"
        elif model_route == "decision":
            # Decisions API 슬롯(D2-2). 지원 모델이 하나라 policy 필드를 늘리지 않고, 정책의
            # allowed_models 가 그 모델을 허용할 때만 연다. identity 모델과 같을 필요는 없다.
            if selected_model not in DECISION_MODELS or selected_model not in policy.allowed_models:
                return ModelDecision.BLOCK, f"model {selected_model} not allowed"
        elif model_route == "review":
            # 🔒 슬롯이 없으면 **차단**한다 — identity로 되돌아가면 판정자가 자기 판정을
            # 검토하게 되고, 그것이 정확히 막으려던 상태다(도너 설계서 7.1).
            if not policy.review_provider or not policy.review_model:
                return ModelDecision.BLOCK, "review route missing from frozen policy"
            if selected_provider != policy.review_provider:
                return ModelDecision.BLOCK, "review provider differs from frozen policy"
            if selected_model != policy.review_model:
                return ModelDecision.BLOCK, "review model differs from frozen policy"
            # 🔒 검토자 독립성은 런타임 경계에서 강제한다. 도너는 `Settings` validator로
            # config 시점에만 막았는데, 설정 출처가 둘이면 그 검증을 우회할 수 있다.
            if policy.review_model == identity_model:
                return ModelDecision.BLOCK, "review model must differ from the identity model"
            if policy.review_model not in policy.allowed_models:
                return ModelDecision.BLOCK, "review model not allowed"
        else:
            return ModelDecision.BLOCK, "unsupported model route"
        row_category = row[2]
        if row_category is not None and row_category not in request.pii_categories:
            return ModelDecision.BLOCK, "data classification category mismatch"
        if request.data_class in _SENSITIVE and pd.allowed_provider_transfer:
            return ModelDecision.BLOCK, "sensitive raw provider transfer is not authorized"
        if row[1] == "allow_redacted":
            trusted_candidate_tools = _verified_candidate_tools(request, policy)
            declared_unstructured_identity = bool(
                {"personal_name", "staff_id"} & set(request.pii_categories)
                and request.raw_payload.get("messages")
            )
            projected_payload = StaticModelGateway._redact(request.raw_payload, request)
            if (
                declared_unstructured_identity
                or _contains_unredactable_person_identity(
                    request.raw_payload,
                    trusted_candidate_tools=trusted_candidate_tools,
                )
                or _has_unstructured_payload_pii(
                    projected_payload,
                    (),
                    trusted_candidate_tools=trusted_candidate_tools,
                )
            ):
                return (
                    ModelDecision.BLOCK,
                    (
                        "confidential message content contains unstructured PII"
                        if request.data_class == "confidential"
                        else "model input contains unstructured sensitive identity data"
                    ),
                )
            return ModelDecision.REDACT_AND_EXECUTE, "classification requires redaction"
        if not pd.allowed_provider_transfer:
            return ModelDecision.REDACT_AND_EXECUTE, "sensitive payload redacted"
        return ModelDecision.EXECUTE, "ok"

    @staticmethod
    def _admission(
        payload: Mapping[str, Any],
        request: ModelRequest,
        budget: TokenBudget,
        selected_model: str | None,
        *,
        embedding: bool,
    ) -> tuple[str | None, str, int, int, int]:
        if not StaticModelGateway._has_model_input(payload):
            return "model input missing", "", 0, 0, 0
        if budget.max_input_tokens <= 0 or budget.max_cost_krw <= 0:
            return "input and cost budget must be positive", "", 0, 0, 0
        if not embedding and budget.max_output_tokens <= 0:
            return "output budget must be positive", "", 0, 0, 0
        try:
            estimator_version, estimated_input = estimate_input_tokens(payload)
        except (TypeError, ValueError):
            return "model input is not serializable", "", 0, 0, 0
        if not estimator_version:
            return "input token estimator unavailable", "", 0, 0, 0
        if estimated_input > budget.max_input_tokens:
            return "input token budget admission failed", estimator_version, estimated_input, 0, 0
        requested_output = 0 if embedding else budget.max_output_tokens
        model = selected_model or request.identity.model_name
        if not model:
            return "selected model missing", estimator_version, estimated_input, requested_output, 0
        worst_case_cost = estimate_cost_krw(model, estimated_input, requested_output)
        if worst_case_cost > budget.max_cost_krw:
            return (
                "cost budget admission failed",
                estimator_version,
                estimated_input,
                requested_output,
                worst_case_cost,
            )
        return None, estimator_version, estimated_input, requested_output, worst_case_cost

    @staticmethod
    def _usage_validation_reason(
        usage: ModelUsage,
        request: ModelRequest,
        selected_model: str | None,
        *,
        embedding: bool,
        completion: str | None = None,
    ) -> str | None:
        required = (
            "input_tokens",
            "output_tokens",
            "model_name",
            "latency_ms",
            "estimated_cost_krw",
            "usage_provenance",
            "usage_estimator_version",
        )
        if any(name not in usage for name in required):
            return "provider usage is incomplete"
        if not isinstance(usage["model_name"], str) or not usage["model_name"]:
            return "provider usage model missing"
        for name in ("input_tokens", "output_tokens", "latency_ms", "estimated_cost_krw"):
            value = usage[name]  # type: ignore[literal-required]
            if type(value) is not int or value < 0:
                return "provider usage contains invalid counters"
        expected_model = selected_model or request.identity.model_name
        if expected_model and usage["model_name"] != expected_model:
            return "provider usage model mismatch"
        if usage["input_tokens"] == 0:
            return "provider usage input tokens missing"
        if embedding and usage["output_tokens"] != 0:
            return "embedding provider reported output tokens"
        provenance = usage["usage_provenance"]
        if not isinstance(provenance, str) or provenance not in {
            "measured",
            "estimated",
        }:
            return "provider usage provenance is invalid"
        usage_estimator = usage["usage_estimator_version"]
        if not isinstance(usage_estimator, str) or not usage_estimator.strip():
            return "provider usage estimator evidence missing"
        if (
            not embedding
            and completion
            and provenance == "measured"
            and usage["output_tokens"] == 0
        ):
            return "provider measured zero output tokens for a nonempty completion"
        expected_cost = estimate_cost_krw(
            usage["model_name"], usage["input_tokens"], usage["output_tokens"]
        )
        if usage["estimated_cost_krw"] != expected_cost:
            return "provider usage cost mismatch"
        return None

    @staticmethod
    def _usage_budget_reason(usage: ModelUsage, budget: TokenBudget) -> str | None:
        if usage["input_tokens"] > budget.max_input_tokens:
            return "actual input usage exceeded budget"
        if usage["output_tokens"] > budget.max_output_tokens:
            return "actual output usage exceeded budget"
        if usage["estimated_cost_krw"] > budget.max_cost_krw:
            return "actual cost exceeded budget"
        return None

    @staticmethod
    def _has_model_input(payload: Mapping[str, Any]) -> bool:
        messages = payload.get("messages")
        if isinstance(messages, list) and bool(messages):
            return True
        return any(
            payload.get(key) not in (None, "", [], {})
            for key in (
                "prompt",
                "text",
                "input",
                "image_data",
            )
        )

    @classmethod
    def _redact(cls, raw: Mapping[str, Any], request: ModelRequest) -> dict[str, Any]:
        privacy = request.privacy_decision
        assert privacy is not None  # _decide blocks before this boundary
        row_id = privacy.data_classification_row_id
        sensitive_fields = (
            _ALWAYS_SENSITIVE_FIELDS
            | _ROW_SENSITIVE_FIELDS.get(row_id, set())
            | _PROFILE_SENSITIVE_FIELDS.get(request.redaction_profile, set())
        )
        redacted = {
            str(key): cls._redact_value(value, str(key), sensitive_fields)
            for key, value in raw.items()
        }
        raw_input = raw.get("input")
        redacted_input = redacted.get("input")
        raw_messages = raw.get("messages")
        redacted_messages = redacted.get("messages")
        if (
            isinstance(raw_input, Mapping)
            and isinstance(redacted_input, Mapping)
            and isinstance(raw_messages, list)
            and isinstance(redacted_messages, list)
        ):
            raw_mirror: str | None
            redacted_mirror: str | None
            try:
                raw_mirror = json.dumps(raw_input, ensure_ascii=False, sort_keys=True)
                redacted_mirror = json.dumps(redacted_input, ensure_ascii=False, sort_keys=True)
            except (TypeError, ValueError, RecursionError):
                raw_mirror = redacted_mirror = None
            for raw_message, redacted_message in zip(raw_messages, redacted_messages, strict=False):
                if (
                    raw_mirror is not None
                    and isinstance(raw_message, Mapping)
                    and raw_message.get("role") == "user"
                    and raw_message.get("content") == raw_mirror
                    and isinstance(redacted_message, dict)
                ):
                    redacted_message["content"] = redacted_mirror
        return redacted

    @classmethod
    def _redact_value(cls, value: Any, field_name: str, sensitive_fields: set[str]) -> Any:
        normalized = re.sub(r"[^a-z0-9]+", "_", field_name.lower()).strip("_")
        segments = set(normalized.split("_"))
        if normalized in sensitive_fields or any(
            field in segments for field in sensitive_fields if "_" not in field
        ):
            return "[REDACTED]"
        if isinstance(value, Mapping):
            return {
                str(key): cls._redact_value(item, str(key), sensitive_fields)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [cls._redact_value(item, field_name, sensitive_fields) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._redact_value(item, field_name, sensitive_fields) for item in value)
        if isinstance(value, bytes):
            return "[REDACTED]"
        if isinstance(value, str):
            for pattern, replacement in _VALUE_REDACTIONS:
                value = pattern.sub(replacement, value)
        return value

    @staticmethod
    def _with_sampling_envelope(
        payload: Mapping[str, Any], request: ModelRequest, budget: TokenBudget
    ) -> dict[str, Any]:
        out = {key: value for key, value in payload.items() if not str(key).startswith("_model_")}
        if request.temperature is not None:
            out["_model_temperature"] = request.temperature
        if request.top_p is not None:
            out["_model_top_p"] = request.top_p
        if request.seed is not None:
            out["_model_seed"] = request.seed
        if budget.max_output_tokens > 0:
            out["_model_max_tokens"] = budget.max_output_tokens
        out["_model_replay_semantics"] = request.replay_semantics
        return out
