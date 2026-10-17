"""Validated purpose-bound values supplied for one preparation Case."""

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ContextFact
from src.domain.services.safe_model_data import (
    contains_sensitive_identity_data,
    sanitize_model_text,
)

GRANT_FACT_FIELDS = ("biz_type", "region", "annual_revenue_krw", "employee_count")


def grant_answer_fact(case: Mapping[str, Any], field: str, value: object) -> ContextFact:
    if field not in GRANT_FACT_FIELDS:
        raise InvalidValue("answer field is unavailable")
    if field in {"annual_revenue_krw", "employee_count"}:
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
            value = int(value)
        maximum = 9223372036854775807 if field == "annual_revenue_krw" else 2147483647
        if type(value) is not int or not 0 <= value <= maximum:
            raise InvalidValue("answer must be a nonnegative integer in its storage range")
    else:
        if not isinstance(value, str) or not value.strip():
            raise InvalidValue("answer must be nonempty text")
        try:
            value = sanitize_model_text(value.strip(), max_bytes=512)
        except ValueError as exc:
            raise InvalidValue("answer text is unsafe") from exc
    if contains_sensitive_identity_data({field: value}):
        raise InvalidValue("answer contains sensitive identity data")
    text = json.dumps({field: value}, ensure_ascii=False, separators=(",", ":"))
    binding = [
        str(case[key])
        for key in (
            "tenant_id",
            "store_id",
            "case_id",
            "consent_record_id",
            "purpose",
        )
    ] + [field, text]
    digest = hashlib.sha256("\n".join(binding).encode()).hexdigest()
    ref = f"safe-fact:dossier-answer:{case['case_id']}:{field}:sha256:{digest}"
    return ContextFact(ref, text, ref, "internal", "reviewed")
