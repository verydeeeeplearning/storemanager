"""Purpose-bound store profile facts shared by product admission and dossier research."""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from src.domain.interfaces.ports import ContextFact
from src.domain.services.safe_model_data import (
    contains_sensitive_identity_data,
    sanitize_model_text,
)


def grant_profile_facts(case: Mapping[str, Any]) -> tuple[ContextFact, ...]:
    """동의가 확인된 매장의 기존 프로필을 값·출처가 결속된 입력으로 투영합니다.

    등록된 프로필은 점주의 새 답변이나 공고 기관이 확인한 사실로 표시하지 않습니다.
    빈 값과 안전하지 않은 값은 제외하고, 실제 값은 job의 불변 projection에 보존합니다.
    """
    facts = []
    for field in ("biz_type", "region", "annual_revenue_krw", "employee_count"):
        value = case[field]
        if field in {"biz_type", "region"}:
            if not isinstance(value, str) or not value.strip():
                continue
            try:
                value = sanitize_model_text(value, max_bytes=512)
            except ValueError:
                continue
        elif type(value) is not int or value < 0:
            continue
        if contains_sensitive_identity_data({field: value}):
            continue
        text = json.dumps({field: value}, ensure_ascii=False, separators=(",", ":"))
        binding = json.dumps(
            [str(case[key]) for key in ("tenant_id", "store_id", "consent_record_id", "purpose")]
            + [field, value],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(binding.encode()).hexdigest()
        ref = f"safe-fact:store-profile:{case['store_id']}:{field}:sha256:{digest}"
        facts.append(ContextFact(ref, text, ref, "internal", "reviewed"))
    return tuple(facts)
