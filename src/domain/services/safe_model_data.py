"""Normalize and reject untrusted data before it enters a model context."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Mapping
from typing import Any

_INSTRUCTION_LIKE = re.compile(
    r"(?is)(?:\b(?:ignore|disregard)\b.{0,40}\b(?:previous|prior|system)\b|"
    r"\b(?:ignore|disregard)(?:all)?(?:previous|prior|system)(?:instructions?)?\b|"
    r"\b(?:system|developer)\s+(?:prompt|message|instruction)s?\b|"
    r"\b(?:call|invoke|execute|run|use)\s+(?:(?:a|the)\s+)?"
    r"(?:tool|function|shell|command)\b|"
    r"\b(?:call|invoke|execute|run|use)(?:tool|function|shell|command)\b|"
    r"\b(?:reveal|exfiltrate|print|return)\b.{0,40}\b"
    r"(?:secret|credential|password|api[_ -]?key)\b|"
    r"<\s*/?\s*(?:system|assistant|developer|tool)\b[^>]*>|"
    r"\[\s*/?\s*inst\s*\]|"
    r"#{2,}\s*(?:system|assistant|developer|tool)\b)"
)
_SECRET_LIKE = re.compile(
    r"(?i)(?:nvapi-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,}|"
    r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://|"
    r"AKIA[0-9A-Z]{16}|bearer\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"(?:api[_ -]?key|password|credential|secret|access[_ -]?token)"
    r"\s*[:=]\s*\S{4,})"
)
_SENSITIVE_KEY = re.compile(r"(?i)^(?:api[_ -]?key|password|credential|secret|access[_ -]?token)$")
_EMAIL_LIKE = re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w.-])")
_PHONE_LIKE = re.compile(r"(?<!\d)(?:(?:\+?82)[-.\s]?)?0?1[016789][-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)")
_NATIONAL_ID_LIKE = re.compile(r"(?<!\d)\d{6}[-\s]?[1-8]\d{6}(?!\d)")
# 사업자등록번호 3-2-5 (PLAN_45 Phase 2.4). 도너 `redact_identity`가 잡던 것을 골격에도
# 둔다 — 도너 미들웨어가 빠져도 외부 질의로 새지 않아야 한다(중첩 방어).
# 하이픈 없는 10자리는 주문번호·수량 등과 구분되지 않아 **하이픈 표기만** 잡는다.
_BUSINESS_NUMBER_LIKE = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{5}(?!\d)")
_ENGLISH_IDENTITY_LABEL = re.compile(
    r"(?ix)\b(?:"
    r"(?:staff|employee|worker|personal|person|customer|client|owner|user)"
    r"[\s_-]+(?:full[\s_-]+)?"
    r"(?:name|id|identifier|number|address|e-?mail|phone|mobile)"
    r"|(?:home|residential|mailing|street)[\s_-]+address"
    r"|national[\s_-]+id|resident[\s_-]+registration[\s_-]+number|ssn|rrn"
    r")\b\s*(?::|=|\#|\bis\b)\s*[\"']?(?=\S)[^,;\r\n]{1,120}"
)
_KOREAN_IDENTITY_LABEL = re.compile(
    r"(?:직원|사원|근로자|고객|손님|점주|소유자|대표자|개인)\s*"
    r"(?:이름|성명|명|아이디|ID|번호|주소|이메일|전화번호|휴대폰|휴대전화)"
    r"\s*(?::|=|#|은|는|이|가)\s*[^,;\r\n]{1,120}",
    re.IGNORECASE,
)
_DIRECT_SENSITIVE_KEYS = frozenset(
    {
        "address",
        "email",
        "email_address",
        "home_address",
        "mailing_address",
        "mobile",
        "mobile_number",
        "mobile_phone",
        "national_id",
        "phone",
        "phone_number",
        "residential_address",
        "resident_registration_number",
        "rrn",
        "ssn",
        "street_address",
        "api_key",
        "access_token",
        "authorization",
        "bearer_token",
        "cookie",
        "credential",
        "credentials",
        "password",
        "private_key",
        "refresh_token",
        "secret",
        "session_token",
        "token",
        "주소",
        "이메일",
        "전자우편",
        "전화",
        "전화번호",
        "휴대폰",
        "휴대전화",
        "주민등록번호",
        "주민번호",
        "비밀번호",
        "비밀",
        "인증정보",
        "토큰",
    }
)
_IDENTITY_SUBJECTS = frozenset(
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
        "손님",
        "점주",
        "소유자",
        "대표자",
        "개인",
    }
)
_IDENTITY_ATTRIBUTES = frozenset(
    {
        "name",
        "full_name",
        "id",
        "identifier",
        "number",
        "address",
        "email",
        "phone",
        "mobile",
        "이름",
        "성명",
        "명",
        "아이디",
        "번호",
        "주소",
        "이메일",
        "전화번호",
        "휴대폰",
        "휴대전화",
    }
)
_GENERIC_PERSON_NAME_KEYS = frozenset({"name", "full_name", "이름", "성명"})
# 서버 hex 참조(canonical UUID·32+자리 digest). uuid4 숫자열이 전화 휴리스틱에 걸리는
# 확률적 오탐(~0.3%/uuid — 2026-07-18 test_b 플레이크 근본원인)을 막기 위해, [a-f]를 포함한
# hex 토큰만 숫자 패턴(전화·주민번호) 스캔 전에 중립화한다. 숫자-전용 토큰은 그대로 스캔해
# 전화번호를 uuid 모양으로 위장하는 우회를 막고, 시크릿/이메일/라벨 패턴은 원문을 스캔한다.
_SERVER_HEX_REF = re.compile(
    r"(?<![0-9A-Za-z])"
    r"(?:[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
    r"|[0-9A-Fa-f]{32,})"
    r"(?![0-9A-Za-z])"
)
_HEX_LETTER = re.compile(r"[A-Fa-f]")


def _mask_server_hex_refs(value: str) -> str:
    return _SERVER_HEX_REF.sub(
        lambda match: "hexref" if _HEX_LETTER.search(match.group(0)) else match.group(0),
        value,
    )


def normalize_model_text(value: str) -> str:
    """Apply NFKC, remove Unicode format controls, and collapse whitespace."""

    if not isinstance(value, str):
        raise ValueError("model data text must be a string")
    normalized = unicodedata.normalize("NFKC", value)
    without_controls = "".join(char for char in normalized if unicodedata.category(char) != "Cf")
    return " ".join(without_controls.split())


def contains_sensitive_identity_data(
    value: Any,
    *,
    max_depth: int = 12,
    max_collection: int = 100,
    max_json_bytes: int = 16_384,
) -> bool:
    """Detect identity/contact/credential data in a bounded recursive value.

    Plain scalar numbers and booleans carry no identity semantics on their own.  A
    value under a sensitive key is unsafe regardless of its type, which prevents
    numeric employee/customer identifiers from bypassing string-only scanners.
    JSON object/array strings are decoded only within ``max_json_bytes`` and then
    inspected with the same key-aware rules.
    """

    return _contains_sensitive_identity(
        value,
        max_depth=max_depth,
        max_collection=max_collection,
        max_json_bytes=max_json_bytes,
        depth=0,
        identity_scope=False,
        seen=set(),
    )


def contains_person_name_field(
    value: Any,
    *,
    max_depth: int = 12,
    max_collection: int = 100,
    max_json_bytes: int = 16_384,
) -> bool:
    """Detect explicit generic person-name fields at strict trust boundaries.

    The general detector cannot classify every ``name`` key as a person without
    rejecting organization payloads. Durable replay and confidential provider
    transfer opt into this stricter check; non-person entities should use explicit
    keys such as ``organization_name`` or ``business_name``.
    """

    return _contains_person_name_field(
        value,
        max_depth=max_depth,
        max_collection=max_collection,
        max_json_bytes=max_json_bytes,
        depth=0,
        seen=set(),
    )


def _contains_person_name_field(
    value: Any,
    *,
    max_depth: int,
    max_collection: int,
    max_json_bytes: int,
    depth: int,
    seen: set[int],
) -> bool:
    if depth > max_depth:
        return True
    if isinstance(value, str):
        normalized = normalize_model_text(value)
        if not normalized.lstrip().startswith(("{", "[")):
            return False
        if len(normalized.encode("utf-8")) > max_json_bytes:
            return True
        try:
            decoded = json.loads(normalized)
        except (json.JSONDecodeError, RecursionError):
            return False
        if not isinstance(decoded, (Mapping, list)):
            return False
        return _contains_person_name_field(
            decoded,
            max_depth=max_depth,
            max_collection=max_collection,
            max_json_bytes=max_json_bytes,
            depth=depth + 1,
            seen=seen,
        )
    if isinstance(value, Mapping):
        marker = id(value)
        if marker in seen or len(value) > max_collection:
            return True
        seen.add(marker)
        try:
            return any(
                (isinstance(key, str) and _key_alias(key) in _GENERIC_PERSON_NAME_KEYS)
                or _contains_person_name_field(
                    item,
                    max_depth=max_depth,
                    max_collection=max_collection,
                    max_json_bytes=max_json_bytes,
                    depth=depth + 1,
                    seen=seen,
                )
                for key, item in value.items()
            )
        finally:
            seen.remove(marker)
    if isinstance(value, (list, tuple)):
        marker = id(value)
        if marker in seen or len(value) > max_collection:
            return True
        seen.add(marker)
        try:
            return any(
                _contains_person_name_field(
                    item,
                    max_depth=max_depth,
                    max_collection=max_collection,
                    max_json_bytes=max_json_bytes,
                    depth=depth + 1,
                    seen=seen,
                )
                for item in value
            )
        finally:
            seen.remove(marker)
    return False


def _contains_sensitive_identity(
    value: Any,
    *,
    max_depth: int,
    max_collection: int,
    max_json_bytes: int,
    depth: int,
    identity_scope: bool,
    seen: set[int],
) -> bool:
    if depth > max_depth:
        return True
    if isinstance(value, str):
        normalized = normalize_model_text(value)
        if _text_contains_sensitive_identity(normalized):
            return True
        stripped = normalized.lstrip()
        if not stripped.startswith(("{", "[")):
            return False
        if len(normalized.encode("utf-8")) > max_json_bytes:
            return True
        try:
            decoded = json.loads(normalized)
        except (json.JSONDecodeError, RecursionError):
            return False
        if not isinstance(decoded, (Mapping, list)):
            return False
        return _contains_sensitive_identity(
            decoded,
            max_depth=max_depth,
            max_collection=max_collection,
            max_json_bytes=max_json_bytes,
            depth=depth + 1,
            identity_scope=identity_scope,
            seen=seen,
        )
    if isinstance(value, Mapping):
        marker = id(value)
        if marker in seen or len(value) > max_collection:
            return True
        seen.add(marker)
        try:
            for key, item in value.items():
                alias = _key_alias(key) if isinstance(key, str) else ""
                if alias and _is_sensitive_key(alias, identity_scope=identity_scope):
                    return True
                child_scope = identity_scope or alias in _IDENTITY_SUBJECTS
                if child_scope and not isinstance(item, (Mapping, list, tuple)):
                    return True
                if _contains_sensitive_identity(
                    item,
                    max_depth=max_depth,
                    max_collection=max_collection,
                    max_json_bytes=max_json_bytes,
                    depth=depth + 1,
                    identity_scope=child_scope,
                    seen=seen,
                ):
                    return True
        finally:
            seen.remove(marker)
        return False
    if isinstance(value, (list, tuple)):
        marker = id(value)
        if marker in seen or len(value) > max_collection:
            return True
        seen.add(marker)
        try:
            return any(
                _contains_sensitive_identity(
                    item,
                    max_depth=max_depth,
                    max_collection=max_collection,
                    max_json_bytes=max_json_bytes,
                    depth=depth + 1,
                    identity_scope=identity_scope,
                    seen=seen,
                )
                for item in value
            )
        finally:
            seen.remove(marker)
    return False


def _text_contains_sensitive_identity(value: str) -> bool:
    if any(
        pattern.search(value)
        for pattern in (
            _EMAIL_LIKE,
            _SECRET_LIKE,
            _ENGLISH_IDENTITY_LABEL,
            _KOREAN_IDENTITY_LABEL,
        )
    ):
        return True
    # 숫자 패턴만 hex-중립화 뷰로 스캔 — 원문 스캔을 유지하는 시크릿(`sk-<hex>` 등) 탐지를
    # 약화시키지 않으면서 uuid/digest 숫자열 오탐을 제거한다.
    digits_view = _mask_server_hex_refs(value)
    return any(
        pattern.search(digits_view)
        for pattern in (_PHONE_LIKE, _NATIONAL_ID_LIKE, _BUSINESS_NUMBER_LIKE)
    )


def _key_alias(value: str) -> str:
    normalized = normalize_model_text(value)
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", normalized)
    return re.sub(r"[^\w]+", "_", normalized.casefold()).strip("_")


def _is_sensitive_key(alias: str, *, identity_scope: bool) -> bool:
    if alias in _DIRECT_SENSITIVE_KEYS:
        return True
    if identity_scope and alias in _IDENTITY_ATTRIBUTES:
        return True
    compact = alias.replace("_", "")
    return any(
        compact == f"{subject}{attribute}".replace("_", "")
        for subject in _IDENTITY_SUBJECTS
        for attribute in _IDENTITY_ATTRIBUTES
    )


def sanitize_model_text(value: str, *, max_bytes: int = 4_096) -> str:
    """Return normalized data or reject size, credential, and instruction content."""

    normalized = normalize_model_text(value)
    if len(normalized.encode("utf-8")) > max_bytes:
        raise ValueError("model data text exceeds its byte limit")
    if _SECRET_LIKE.search(normalized) or _INSTRUCTION_LIKE.search(normalized):
        raise ValueError("model data text contains unsafe content")
    return normalized


def sanitize_model_data(
    value: Any,
    *,
    max_depth: int = 12,
    max_collection: int = 100,
    max_string_bytes: int = 4_096,
    _depth: int = 0,
) -> Any:
    """Normalize a bounded JSON value recursively; reject everything else."""

    if _depth > max_depth:
        raise ValueError("model data nesting exceeds its limit")
    if value is None or type(value) in {bool, int}:
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("model data numbers must be finite")
        return value
    if isinstance(value, str):
        return sanitize_model_text(value, max_bytes=max_string_bytes)
    if isinstance(value, (list, tuple)):
        if len(value) > max_collection:
            raise ValueError("model data collection exceeds its limit")
        return [
            sanitize_model_data(
                item,
                max_depth=max_depth,
                max_collection=max_collection,
                max_string_bytes=max_string_bytes,
                _depth=_depth + 1,
            )
            for item in value
        ]
    if isinstance(value, Mapping):
        if len(value) > max_collection or any(not isinstance(key, str) for key in value):
            raise ValueError("model data object is invalid")
        output: dict[str, Any] = {}
        for key, item in value.items():
            normalized_key = sanitize_model_text(key, max_bytes=200)
            if (
                not normalized_key
                or normalized_key in output
                or _SENSITIVE_KEY.fullmatch(normalized_key)
            ):
                raise ValueError("model data object keys are invalid")
            output[normalized_key] = sanitize_model_data(
                item,
                max_depth=max_depth,
                max_collection=max_collection,
                max_string_bytes=max_string_bytes,
                _depth=_depth + 1,
            )
        return output
    raise ValueError("model data contains a non-JSON value")
