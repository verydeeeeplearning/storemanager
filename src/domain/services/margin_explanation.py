"""Fail-closed grounding for bounded F05 explanation drafts."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Literal

from src.domain.errors import InvalidValue

EVALUATOR_VERSION = "f05-margin-grounding:v1"
METRIC_SCOPE = "sales_minus_direct_ingredient_cost"

type EvidenceValue = int | float | Decimal | bool

_ALLOWED_CLAIMS = frozenset(
    {
        "direct_cost_margin_krw",
        "direct_cost_margin_rate",
        "direct_cost_margin_change_krw",
        "direct_cost_margin_change_percent",
        "unit_cost_krw",
        "unit_cost_change_krw",
        "unit_cost_change_percent",
        "sell_price_krw",
        "units_sold",
        "missing_recipe",
        "unusual_discount",
    }
)
_CLAIM_TEMPLATES = {
    "direct_cost_margin_krw": "상품 직접원가 마진은 {value}원입니다.",
    "direct_cost_margin_rate": "상품 직접원가 마진율은 {value}입니다.",
    "direct_cost_margin_change_krw": "상품 직접원가 마진 변동은 {value}원입니다.",
    "direct_cost_margin_change_percent": "상품 직접원가 마진 변동률은 {value}%입니다.",
    "unit_cost_krw": "입력된 단위 원가는 {value}원입니다.",
    "unit_cost_change_krw": "입력된 단위 원가 변동은 {value}원입니다.",
    "unit_cost_change_percent": "입력된 단위 원가 변동률은 {value}%입니다.",
    "sell_price_krw": "입력된 판매가는 {value}원입니다.",
    "units_sold": "입력된 판매 수량은 {value}개입니다.",
    "missing_recipe": "레시피 누락 상태는 {value}입니다.",
    "unusual_discount": "비정상 할인 관찰 상태는 {value}입니다.",
}
_BOOLEAN_CLAIMS = frozenset({"missing_recipe", "unusual_discount"})
_NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?%?")


def _ref(value: str) -> None:
    if ":" not in value or any(char.isspace() for char in value):
        raise InvalidValue("margin explanation evidence must be an opaque reference")


def _canonical(value: EvidenceValue) -> tuple[str, str]:
    if isinstance(value, bool):
        return "bool", "true" if value else "false"
    if isinstance(value, (int, float, Decimal)):
        try:
            number = Decimal(str(value))
        except InvalidOperation as exc:
            raise InvalidValue("margin evidence number is invalid") from exc
        if not number.is_finite():
            raise InvalidValue("margin evidence number must be finite")
        normalized = number.normalize()
        return "number", format(normalized, "f")
    raise InvalidValue("margin evidence value is invalid")


def _validate_claim_value(claim_key: str, value: EvidenceValue) -> None:
    kind, _ = _canonical(value)
    expected = "bool" if claim_key in _BOOLEAN_CLAIMS else "number"
    if kind != expected:
        raise InvalidValue("margin explanation claim value has the wrong type")


@dataclass(frozen=True)
class MarginExplanationEvidence:
    evidence_ref: str
    facts: Mapping[str, EvidenceValue]
    metric_scope: str = METRIC_SCOPE
    complete: bool = True
    stale: bool = False

    def __post_init__(self) -> None:
        _ref(self.evidence_ref)
        if self.metric_scope != METRIC_SCOPE:
            raise InvalidValue("F05 explanation evidence has an unsupported metric scope")
        if not self.facts:
            raise InvalidValue("margin explanation evidence requires facts")
        for key, value in self.facts.items():
            if key not in _ALLOWED_CLAIMS:
                raise InvalidValue("margin explanation evidence contains an unsupported claim")
            _validate_claim_value(key, value)
        object.__setattr__(self, "facts", MappingProxyType(dict(self.facts)))


@dataclass(frozen=True)
class MarginExplanationClaim:
    claim_key: str
    value: EvidenceValue
    evidence_ref: str
    text: str

    def __post_init__(self) -> None:
        if self.claim_key not in _ALLOWED_CLAIMS:
            raise InvalidValue("margin explanation claim is outside the bounded vocabulary")
        _ref(self.evidence_ref)
        if not self.text.strip():
            raise InvalidValue("margin explanation claim text is required")
        _validate_claim_value(self.claim_key, self.value)


@dataclass(frozen=True)
class MarginExplanationResult:
    status: Literal["grounded", "abstained"]
    evaluator_version: str
    claims: tuple[MarginExplanationClaim, ...]
    evidence_refs: tuple[str, ...]
    reason_codes: tuple[str, ...]
    decision_digest: str


def render_margin_claim_text(claim_key: str, value: EvidenceValue) -> str:
    """Render the only text that may leave the bounded explanation boundary."""

    template = _CLAIM_TEMPLATES.get(claim_key)
    if template is None:
        raise InvalidValue("margin explanation claim is outside the bounded vocabulary")
    return template.format(value=_canonical(value)[1])


def _number_tokens(text: str) -> tuple[str, ...]:
    return tuple(match.group(0) for match in _NUMBER.finditer(text))


def _token_matches_value(token: str, value: EvidenceValue) -> bool:
    kind, expected = _canonical(value)
    if kind != "number":
        return False
    try:
        actual = Decimal(token.removesuffix("%").replace(",", "")).normalize()
    except InvalidOperation:
        return False
    return format(actual, "f") == expected


def _result(
    *,
    status: Literal["grounded", "abstained"],
    claims: Sequence[MarginExplanationClaim],
    evidence_refs: Sequence[str],
    reason_codes: Sequence[str],
) -> MarginExplanationResult:
    kept_claims = tuple(claims) if status == "grounded" else ()
    kept_refs = tuple(dict.fromkeys(evidence_refs)) if status == "grounded" else ()
    reasons = tuple(sorted(set(reason_codes)))
    payload = {
        "status": status,
        "evaluator_version": EVALUATOR_VERSION,
        "claims": [
            {
                "claim_key": claim.claim_key,
                "value": _canonical(claim.value),
                "evidence_ref": claim.evidence_ref,
                "text": claim.text,
            }
            for claim in kept_claims
        ],
        "evidence_refs": kept_refs,
        "reason_codes": reasons,
    }
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return MarginExplanationResult(
        status=status,
        evaluator_version=EVALUATOR_VERSION,
        claims=kept_claims,
        evidence_refs=kept_refs,
        reason_codes=reasons,
        decision_digest=digest,
    )


def ground_margin_explanation(
    *,
    evidence: Sequence[MarginExplanationEvidence],
    claims: Sequence[MarginExplanationClaim],
) -> MarginExplanationResult:
    """Keep an explanation only when every typed claim is exactly evidenced."""

    if not claims:
        return _result(
            status="abstained", claims=(), evidence_refs=(), reason_codes=("no_claims",)
        )
    by_ref: dict[str, MarginExplanationEvidence] = {}
    for item in evidence:
        if item.evidence_ref in by_ref:
            raise InvalidValue("margin explanation evidence refs must be unique")
        by_ref[item.evidence_ref] = item

    reasons: list[str] = []
    used_refs: list[str] = []
    for claim in claims:
        evidence_item = by_ref.get(claim.evidence_ref)
        if evidence_item is None:
            raise InvalidValue("margin explanation references unknown evidence")
        used_refs.append(evidence_item.evidence_ref)
        if evidence_item.stale:
            reasons.append("stale_evidence")
        if not evidence_item.complete:
            reasons.append("incomplete_evidence")
        expected = evidence_item.facts.get(claim.claim_key)
        if expected is None:
            reasons.append("unsupported_claim")
            continue
        actual_kind, actual_value = _canonical(claim.value)
        expected_kind, expected_value = _canonical(expected)
        if (actual_kind, actual_value) != (expected_kind, expected_value):
            reasons.append(
                "numeric_mismatch"
                if "number" in {actual_kind, expected_kind}
                else "claim_mismatch"
            )
            continue
        if claim.text != render_margin_claim_text(claim.claim_key, claim.value):
            reasons.append("unsupported_claim_text")
        tokens = _number_tokens(claim.text)
        if actual_kind == "number":
            if len(tokens) != 1 or not _token_matches_value(tokens[0], claim.value):
                reasons.append("unsupported_numeric_token")
        elif tokens:
            reasons.append("unsupported_numeric_token")

    if reasons:
        return _result(
            status="abstained",
            claims=(),
            evidence_refs=(),
            reason_codes=reasons,
        )
    return _result(
        status="grounded",
        claims=claims,
        evidence_refs=used_refs,
        reason_codes=(),
    )


__all__ = [
    "EVALUATOR_VERSION",
    "METRIC_SCOPE",
    "MarginExplanationClaim",
    "MarginExplanationEvidence",
    "MarginExplanationResult",
    "ground_margin_explanation",
    "render_margin_claim_text",
]
