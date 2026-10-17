"""Fail-closed grounding for bounded F05 explanation drafts."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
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
#: 모델이 선언할 수 있는 주장 이름 전체. 도구 설명과 보류 응답이 이 목록을 그대로 보여 준다.
MARGIN_CLAIM_KEYS: tuple[str, ...] = tuple(sorted(_ALLOWED_CLAIMS))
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
        return _result(status="abstained", claims=(), evidence_refs=(), reason_codes=("no_claims",))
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
                "numeric_mismatch" if "number" in {actual_kind, expected_kind} else "claim_mismatch"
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


@dataclass(frozen=True)
class DeclaredMarginClaim:
    """에이전트가 답변과 함께 선언한 구조화 주장. 검증 전에는 어휘 밖일 수도 있다."""

    claim_key: str
    value: EvidenceValue
    evidence_ref: str


def _plain_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _finite_number(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def margin_evidence_from_projection(
    projection: Mapping[str, object],
) -> MarginExplanationEvidence | None:
    """매니저 마진 조회 결과(`manager-work-context.v1`, F05)를 설명 근거로 바꾼다.

    판매와 직접 원재료비가 모두 정수일 때만 마진 금액을 계산하고, 마진율은 정본 계산 값을
    그대로 쓴다. 근거로 쓸 사실이 하나도 없으면 None이다. 근거 참조는 조회 날짜로 정해진다.
    """

    if projection.get("feature_id") != "F05":
        return None
    data = projection.get("data")
    if not isinstance(data, Mapping):
        return None
    raw_day = data.get("business_date")
    if not isinstance(raw_day, str):
        return None
    try:
        day = date.fromisoformat(raw_day)
    except ValueError:
        return None
    if day.isoformat() != raw_day:
        return None
    facts: dict[str, EvidenceValue] = {}
    sales = data.get("total_sales_krw")
    cost = data.get("total_direct_ingredient_cost_krw")
    sales_krw, cost_krw = _plain_int(sales), _plain_int(cost)
    if sales_krw is not None and cost_krw is not None:
        facts["direct_cost_margin_krw"] = sales_krw - cost_krw
    rate = _finite_number(data.get("direct_cost_margin_rate"))
    if rate is not None:
        facts["direct_cost_margin_rate"] = rate
    if not facts:
        return None
    coverage = projection.get("coverage")
    return MarginExplanationEvidence(
        evidence_ref=f"margin-day:{day.isoformat()}",
        facts=facts,
        complete=coverage in {"complete", "stale"},
        stale=coverage == "stale",
    )


def ground_declared_margin_claims(
    *,
    evidence: Sequence[MarginExplanationEvidence],
    declared: Sequence[DeclaredMarginClaim],
    answer_text: str,
) -> MarginExplanationResult:
    """선언된 주장을 근거와 대조한다. 예외 대신 사유 코드가 있는 abstain으로 닫는다.

    어휘 밖 주장(영업이익, 정산 완료, 입금 확인, 원인 확정)은 구성 단계에서 막고,
    각 주장의 정해진 문장이 답변 본문에 그대로 들어 있어야 한다.
    """

    if not declared:
        return _result(status="abstained", claims=(), evidence_refs=(), reason_codes=("no_claims",))
    reasons: list[str] = []
    claims: list[MarginExplanationClaim] = []
    for item in declared:
        if item.claim_key not in _ALLOWED_CLAIMS:
            reasons.append("claim_outside_vocabulary")
            continue
        try:
            _validate_claim_value(item.claim_key, item.value)
        except InvalidValue:
            reasons.append("claim_value_type")
            continue
        try:
            _ref(item.evidence_ref)
        except InvalidValue:
            reasons.append("invalid_evidence_ref")
            continue
        claims.append(
            MarginExplanationClaim(
                claim_key=item.claim_key,
                value=item.value,
                evidence_ref=item.evidence_ref,
                text=render_margin_claim_text(item.claim_key, item.value),
            )
        )
    if reasons:
        return _result(status="abstained", claims=(), evidence_refs=(), reason_codes=reasons)
    if any(claim.text not in answer_text for claim in claims):
        reasons.append("claim_text_not_in_answer")
    try:
        grounded = ground_margin_explanation(evidence=evidence, claims=claims)
    except InvalidValue:
        reasons.append("unknown_evidence")
        return _result(status="abstained", claims=(), evidence_refs=(), reason_codes=reasons)
    reasons.extend(grounded.reason_codes)
    if reasons:
        return _result(status="abstained", claims=(), evidence_refs=(), reason_codes=reasons)
    return grounded


__all__ = [
    "EVALUATOR_VERSION",
    "METRIC_SCOPE",
    "DeclaredMarginClaim",
    "MarginExplanationClaim",
    "MarginExplanationEvidence",
    "MarginExplanationResult",
    "ground_declared_margin_claims",
    "ground_margin_explanation",
    "margin_evidence_from_projection",
    "render_margin_claim_text",
]
