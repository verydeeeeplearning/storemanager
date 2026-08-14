"""체크포인트 state에 무엇이 영속될 수 있는지 정하는 순수 규칙.

PLAN: PLAN_39 M0.4 · PLAN_44 Phase 1.2 (A6)

체크포인트는 durable Postgres 행이다. 여기에 전화번호·API 키 같은 민감정보가 들어가면
개인정보 사고이자 크리덴셜 유출이다. 그 방어가 종전에는 `infrastructure/runtime/graph_driver.py`
안의 private 함수로만 존재했는데, 그 파일은 에이전트 층과 함께 제거된다.

규칙 자체는 값에 대한 순수 검증이라 그래프·프레임워크와 무관하므로 도메인으로 옮긴다.
어떤 런타임이 체크포인트를 쓰든 이 규칙을 통과시켜야 한다.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.domain.services.safe_model_data import contains_sensitive_identity_data

MAX_CHECKPOINT_SIGNAL_VALUE_LEN = 128
MAX_CHECKPOINT_REF_LEN = 544
MAX_CHECKPOINT_SIGNALS = 16
MAX_CHECKPOINT_FACTS = 20
MAX_CHECKPOINT_FACT_TEXT_BYTES = 4_000

CHECKPOINT_REF = re.compile(
    r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{1,480}$"
)
CHECKPOINT_ROW_COUNT = re.compile(r"^(?:0|[1-9][0-9]{0,8})$")
CHECKPOINT_DATA_CLASSES = frozenset({"public", "internal", "confidential", "restricted"})
CHECKPOINT_TRUST_LEVELS = frozenset({"trusted", "reviewed", "untrusted", "blocked"})

_ADMITTED_SIGNAL_KEYS = ("source", "row_count", "data_class")


def checkpoint_thread_id(tenant_id: str, run_id: str) -> str:
    """체크포인트 thread_id의 **유일한 정본 생산자**.

    PLAN_45 Phase 2. DB의 `storeos_checkpoint_thread_tenant(text)`가 이 형식만 파싱하고,
    파싱에 실패하면 RLS가 write를 거부한다(`InsufficientPrivilege`). 즉 이 함수를 거치지
    않고 만든 thread_id는 **런타임에서 조용히가 아니라 요란하게 실패**한다.

    종전 생산자는 `graph_driver.py`의 private `_thread_id`였고 에이전트 층과 함께 사라졌다.
    도너는 `thread_id = case_id`를 쓰므로(단일 값), 접합 시 반드시 이 규약으로 변환해야 한다 —
    `case_id`는 도너 도메인 식별자로 남기고, checkpoint thread는 `(tenant, run)` 쌍이다.

    DB 파서와 동일하게 **canonical UUID 문자열 2개를 `:`로 이은 형태**만 만든다.
    대문자·중괄호·URN 표기는 `uuid.UUID`로 정규화되며, 정규화 결과가 입력과 달라도 무방하다
    (DB는 최종 문자열만 본다).
    """
    return f"{_canonical_uuid(tenant_id, 'tenant_id')}:{_canonical_uuid(run_id, 'run_id')}"


def parse_checkpoint_thread_id(thread_id: Any) -> tuple[str, str] | None:
    """`checkpoint_thread_id`의 역함수 — 형식이 아니면 `None`.

    DB 파서와 **같은 판정**을 파이썬 쪽에서도 쓸 수 있게 한다. 런타임이 DB에 도달하기 전에
    형식을 검사하면, RLS 거부를 예외가 아니라 예측 가능한 분기로 다룰 수 있다.
    """
    if not isinstance(thread_id, str):
        return None
    parts = thread_id.split(":")
    if len(parts) != 2:
        return None
    try:
        tenant, run = (str(uuid.UUID(part)) for part in parts)
    except (ValueError, AttributeError, TypeError):
        return None
    # DB 파서는 원문과 canonical 표기가 **다르면 거부**한다(대문자·중괄호 등).
    if [tenant, run] != parts:
        return None
    return tenant, run


def _canonical_uuid(value: Any, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"checkpoint {field} must be a UUID") from exc


def checkpoint_ref(value: Any, field: str) -> str:
    """불투명 참조만 통과시킨다 — 자유 텍스트·민감정보는 체크포인트에 못 들어간다."""
    if (
        not isinstance(value, str)
        or len(value) > MAX_CHECKPOINT_REF_LEN
        or not CHECKPOINT_REF.fullmatch(value)
        or contains_sensitive_identity_data(value)
    ):
        raise ValueError(f"checkpoint {field} must be a bounded opaque reference")
    return value


def checkpoint_safe_signals(signals: dict[str, Any]) -> dict[str, str]:
    """허용 키 3종만 통과하는 allowlist — 미지 신호는 조용히 버린다."""
    if len(signals) > MAX_CHECKPOINT_SIGNALS:
        raise ValueError("checkpoint signals exceed the bounded input limit")
    admitted: dict[str, str] = {}
    for key in _ADMITTED_SIGNAL_KEYS:
        if key not in signals:
            continue
        value = signals[key]
        if not isinstance(value, str) or len(value) > MAX_CHECKPOINT_SIGNAL_VALUE_LEN:
            raise ValueError(f"checkpoint signal {key} is invalid")
        if key == "source":
            admitted[key] = checkpoint_ref(value, "signal source")
        elif key == "row_count":
            if not CHECKPOINT_ROW_COUNT.fullmatch(value):
                raise ValueError("checkpoint signal row_count is invalid")
            admitted[key] = value
        elif key == "data_class":
            if value not in CHECKPOINT_DATA_CLASSES:
                raise ValueError("checkpoint signal data_class is invalid")
            admitted[key] = value
    return admitted


def checkpoint_fact(fact: Any) -> dict[str, Any]:
    """Persist authority metadata; omit text-derived digests for sensitive facts."""

    if not isinstance(fact.text, str):
        raise ValueError("checkpoint fact text must be a bounded string")
    encoded = fact.text.encode("utf-8")
    if len(encoded) > MAX_CHECKPOINT_FACT_TEXT_BYTES:
        raise ValueError("checkpoint fact text exceeds the bounded input limit")
    if fact.data_class not in CHECKPOINT_DATA_CLASSES:
        raise ValueError("checkpoint fact data_class is invalid")
    if fact.trust_level not in CHECKPOINT_TRUST_LEVELS:
        raise ValueError("checkpoint fact trust_level is invalid")
    if type(fact.contains_pii) is not bool:
        raise ValueError("checkpoint fact contains_pii must be boolean")
    contains_sensitive_text = fact.contains_pii or contains_sensitive_identity_data(fact.text)
    content_ref = (
        None if contains_sensitive_text else f"sha256:{hashlib.sha256(encoded).hexdigest()}"
    )
    return {
        "fact_ref": checkpoint_ref(fact.fact_ref, "fact_ref"),
        "content_ref": content_ref,
        "citation_ref": checkpoint_ref(fact.citation_ref, "citation_ref"),
        "data_class": fact.data_class,
        "trust_level": fact.trust_level,
        "contains_pii": contains_sensitive_text,
    }


def checkpoint_observation(observation: Any) -> dict[str, Any]:
    if observation.capability not in AGENT_RUN_CAPABILITY_IDS:
        raise ValueError("checkpoint observation capability is invalid")
    if len(observation.facts) > MAX_CHECKPOINT_FACTS:
        raise ValueError("checkpoint observation facts exceed the bounded input limit")
    facts = [checkpoint_fact(fact) for fact in observation.facts]
    fact_refs = [fact["fact_ref"] for fact in facts]
    if len(fact_refs) != len(set(fact_refs)):
        raise ValueError("checkpoint observation fact refs must be unique")
    return {
        "capability": observation.capability,
        "summary_ref": checkpoint_ref(observation.summary_ref, "summary_ref"),
        "signals": checkpoint_safe_signals(dict(observation.signals)),
        "facts": facts,
    }
