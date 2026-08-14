"""모델 산출물 → 도메인 엔티티.

deepagents 실측: subagent의 `structured_response`는 JSON으로 직렬화되어 부모의
`ToolMessage` 내용이 된다. 그 경계를 넘는 지점이 여기다.

경계에서 형식을 확정하면 안쪽 계층은 방어 코드를 쓰지 않아도 된다.
그리고 실패는 조용히 넘어가지 않는다 — 빈 목록을 돌려주면 "판정 후보가 없다"로
오인되고, 그건 알림이 안 가는 것과 구별되지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from typing import Any

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import DomainError, MalformedJudgmentPayloadError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId


def parse_judgment_response(content: str | Mapping[str, Any]) -> tuple[JudgmentCandidate, ...]:
    """task 툴이 돌려준 내용을 판정 후보로 옮긴다."""
    if isinstance(content, Mapping):
        return parse_judgment_payload(content)
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        msg = f"판정 산출물을 JSON으로 읽을 수 없습니다: {exc}. 받은 내용: {content[:200]!r}"
        raise MalformedJudgmentPayloadError(msg) from exc
    if not isinstance(payload, Mapping):
        msg = f"판정 산출물이 객체가 아닙니다: {type(payload).__name__}"
        raise MalformedJudgmentPayloadError(msg)
    return parse_judgment_payload(payload)


def parse_judgment_payload(payload: Mapping[str, Any]) -> tuple[JudgmentCandidate, ...]:
    """`{"candidates": [...]}` 형태를 판정 후보로 옮긴다."""
    if "candidates" not in payload:
        msg = f"판정 산출물에 candidates가 없습니다. 키: {sorted(payload)}"
        raise MalformedJudgmentPayloadError(msg)

    raw_candidates = payload["candidates"]
    if not isinstance(raw_candidates, list):
        msg = f"candidates는 배열이어야 합니다: {type(raw_candidates).__name__}"
        raise MalformedJudgmentPayloadError(msg)

    return tuple(
        _to_candidate(f"candidates[{index}]", raw) for index, raw in enumerate(raw_candidates)
    )


def parse_candidate_args(
    args: Mapping[str, Any], *, where: str = "emit_signal"
) -> JudgmentCandidate:
    """알림 툴 인자 한 벌을 판정 후보로 옮긴다.

    게이트가 후보를 처분하려면 먼저 후보여야 한다. `store_id` 같은 부가 인자는
    후보 필드가 아니므로 무시된다.
    """
    return _to_candidate(where, args)


def _to_candidate(where: str, raw: Any) -> JudgmentCandidate:
    if not isinstance(raw, Mapping):
        msg = f"{where}가 객체가 아닙니다: {type(raw).__name__}"
        raise MalformedJudgmentPayloadError(msg)

    try:
        return JudgmentCandidate(
            judgment_type=_enum(JudgmentType, raw.get("judgment_type"), where, "judgment_type"),
            criterion_source=_enum(
                CriterionSource, raw.get("criterion_source"), where, "criterion_source"
            ),
            claim=str(raw.get("claim", "")),
            evidence=_evidence(raw.get("evidence") or [], where),
            impact_score=_impact_score(raw.get("impact_score"), where),
            deadline=_deadline(raw.get("deadline"), where),
            proposed_action=_optional_text(raw.get("proposed_action")),
            case_id=_case_id(raw.get("case_id"), where),
        )
    except DomainError as exc:
        if isinstance(exc, MalformedJudgmentPayloadError):
            raise
        msg = f"{where}를 판정 후보로 옮길 수 없습니다: {exc}"
        raise MalformedJudgmentPayloadError(msg) from exc


def _enum[T: (JudgmentType, CriterionSource)](
    enum_type: type[T], value: Any, where: str, field: str
) -> T:
    try:
        return enum_type(value)
    except ValueError as exc:
        allowed = [member.value for member in enum_type]
        msg = f"{where}.{field} 값이 허용 범위 밖입니다: {value!r}. 가능한 값: {allowed}"
        raise MalformedJudgmentPayloadError(msg) from exc


def _evidence(raw_items: Any, where: str) -> tuple[Evidence, ...]:
    if not isinstance(raw_items, list):
        msg = f"{where}.evidence는 배열이어야 합니다: {type(raw_items).__name__}"
        raise MalformedJudgmentPayloadError(msg)

    items: list[Evidence] = []
    for position, raw in enumerate(raw_items):
        if not isinstance(raw, Mapping):
            msg = f"{where}.evidence[{position}]가 객체가 아닙니다: {type(raw).__name__}"
            raise MalformedJudgmentPayloadError(msg)
        try:
            items.append(
                Evidence(
                    source_uri=str(raw.get("source_uri", "")),
                    anchor=str(raw.get("anchor", "")),
                    quote=str(raw.get("quote", "")),
                )
            )
        except DomainError as exc:
            msg = f"{where}.evidence[{position}]에 출처 앵커가 없습니다: {exc}"
            raise MalformedJudgmentPayloadError(msg) from exc
    return tuple(items)


def _impact_score(value: Any, where: str) -> float:
    if isinstance(value, bool) or value is None:
        msg = f"{where}.impact_score가 수가 아닙니다: {value!r}"
        raise MalformedJudgmentPayloadError(msg)
    try:
        score = float(value)
    except (TypeError, ValueError) as exc:
        msg = f"{where}.impact_score가 수가 아닙니다: {value!r}"
        raise MalformedJudgmentPayloadError(msg) from exc
    if not 0.0 <= score <= 1.0:
        msg = f"{where}.impact_score가 0.0~1.0 범위를 벗어났습니다: {score}"
        raise MalformedJudgmentPayloadError(msg)
    return score


def _deadline(value: Any, where: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        msg = (
            f"{where}.deadline을 날짜로 읽을 수 없습니다: {value!r} (YYYY-MM-DD 형식이어야 합니다)"
        )
        raise MalformedJudgmentPayloadError(msg) from exc


def _case_id(value: Any, where: str) -> CaseId | None:
    if value in (None, ""):
        return None
    try:
        return CaseId(str(value))
    except DomainError as exc:
        msg = f"{where}.case_id가 올바르지 않습니다: {value!r} ({exc})"
        raise MalformedJudgmentPayloadError(msg) from exc


def _optional_text(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)
