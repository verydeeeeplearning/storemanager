"""마진 설명 답변을 이번 run의 조회 결과와 대조하는 접점(P71-F025).

모델은 답변 본문과 함께 구조화된 주장(`margin_claims`)을 도구 인자로 선언한다. 인자 구조는
LangChain 도구 스키마가 검증하고, 근거 사실은 같은 run의 마진 조회 도구 결과(ToolMessage)에서
읽는다. 대조는 `src/domain/services/margin_explanation.py`의 결정론 규칙이 맡는다. 모델 응답
문장에서 숫자나 주장을 새로 파싱하지 않는다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt

from src.domain.entities.store_workflow import DECISION_REASONS, RESULT_KINDS, withheld_notice
from src.domain.errors import InvalidValue
from src.domain.services.margin_explanation import (
    MARGIN_CLAIM_KEYS,
    DeclaredMarginClaim,
    MarginExplanationEvidence,
    ground_declared_margin_claims,
    margin_evidence_from_projection,
    render_margin_claim_text,
)

MARGIN_READ_TOOLS = frozenset({"manager_margin_evidence", "manager_margin_compute"})
ANSWER_TOOL = "manager_answer"
WITHHELD = "withheld"
_CODE = re.compile(r"[a-z][a-z_]{0,63}")
#: 이 사유로 보류되면 모델이 다음 시도에서 쓸 수 있는 주장 이름을 함께 돌려준다.
_VOCABULARY_CODES = frozenset({"claim_outside_vocabulary", "no_claims"})
#: 답변을 고쳐서는 풀리지 않는 사유다.
#: 조회한 자료의 상태가 원인이므로 다시 저장해도 같은 결과가 나온다.
_BLOCKER_CODES = ("stale_evidence", "incomplete_evidence")
_STOP_INSTRUCTION = (
    "조회한 자료의 상태 때문에 보류되었고 답변을 고쳐도 해결되지 않습니다. "
    "답변을 다시 저장하지 말고 마진 도구도 더 호출하지 말고 한 줄로 마치세요. "
    "점주에게는 보류 사유를 풀어 쓴 고정 안내가 전달됩니다."
)
#: 보류 사유 코드를 점주가 읽을 수 있는 문장으로 푼 표다. 모델이 쓴 문장은 쓰지 않는다.
_REASON_SENTENCES = {
    "stale_evidence": "조회한 자료가 최신이 아니어서 수치를 확정할 수 없습니다.",
    "incomplete_evidence": "조회 결과에 빠진 입력이 있어 수치를 확정할 수 없습니다.",
    "no_claims": "답변에 근거로 선언된 수치가 없습니다.",
    "claim_outside_vocabulary": "허용되지 않은 항목이 포함되어 있습니다.",
    "claim_text_not_in_answer": "근거 문장이 답변에 들어 있지 않습니다.",
    "numeric_mismatch": "답변의 수치가 조회 결과와 다릅니다.",
    "claim_mismatch": "답변의 내용이 조회 결과와 다릅니다.",
    "unsupported_claim": "조회 결과에 없는 항목이 포함되었습니다.",
}
_GENERIC_SENTENCE = "답변을 조회 결과의 근거와 대조하지 못했습니다."
_WORKFLOW_CANCELLED_TEXT = "업무가 중지되어 이번 실행을 취소했습니다."
_WORKFLOW_FAILED_TEXT = "업무 실행을 마치지 못했습니다. 실행 내역에서 사유를 확인해 주세요."
#: 확정하지 못한 업무 실행 뒤 점주에게 갈 수 있는 문장. 엔진이 게시한 고정 안내뿐이다.
_WORKFLOW_NOTICES = frozenset(
    {
        withheld_notice(kind, codes)
        for kind in RESULT_KINDS.values()
        for codes in ([], list(DECISION_REASONS))
    }
    | {_WORKFLOW_CANCELLED_TEXT, _WORKFLOW_FAILED_TEXT}
)

MARGIN_CLAIMS_DESCRIPTION = (
    " 마진 수치를 설명할 때는 margin_claims에 주장별 claim_key·value·evidence_ref를 선언합니다. "
    "evidence_ref는 조회한 날짜의 'margin-day:YYYY-MM-DD'이고, 각 주장의 정해진 문장을 "
    "본문에 그대로 넣습니다. 근거와 다르거나 어휘 밖인 주장(영업이익, 정산 완료, 원인 확정)은 "
    "저장되지 않고 보류 사유 코드가 돌아옵니다. "
    "마진 조회 결과를 읽은 run에서는 margin_claims를 선언하지 않은 답변도 저장되지 않고 "
    "no_claims 코드로 보류됩니다. "
    f"claim_key는 {', '.join(MARGIN_CLAIM_KEYS)} 중 하나여야 합니다."
)


class MarginClaimArgument(BaseModel):
    """`manager_answer`의 `margin_claims` 항목. 어휘와 근거 대조는 도메인 규칙이 맡는다."""

    model_config = ConfigDict(extra="forbid")
    claim_key: str = Field(min_length=1, max_length=64)
    value: StrictBool | StrictInt | StrictFloat
    evidence_ref: str = Field(min_length=1, max_length=100)


def _messages(state: Any) -> Sequence[Any]:
    messages = state.get("messages") if isinstance(state, Mapping) else None
    return messages if isinstance(messages, (list, tuple)) else ()


def _workflow_projections(
    messages: Sequence[Any], context: Any = None
) -> tuple[list[Mapping[str, Any]], list[str], str | None]:
    """Only the current manager's execute-call receipt carries workflow margin evidence."""
    execute_calls = {
        call["id"]
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
        if call["name"] == "manager_workflow" and call["args"].get("action") == "execute"
    }
    projections: list[Mapping[str, Any]] = []
    blockers: list[str] = []
    safe_notice = None
    for message in messages:
        if not isinstance(message, ToolMessage) or message.name != "manager_workflow":
            continue
        try:
            body = json.loads(message.content) if isinstance(message.content, str) else None
        except ValueError:
            body = None
        executed = message.tool_call_id in execute_calls
        if not executed and not (isinstance(body, dict) and "run_id" in body):
            continue
        result = body.get("result") if isinstance(body, dict) else None
        identity = getattr(context, "identity", None)
        if (
            not isinstance(body, dict)
            or not executed
            or message.status == "error"
            or not isinstance(result, dict)
            or identity is None
            or body.get("tenant_id") != identity.tenant_id
            or body.get("store_id") != identity.store_id
            or body.get("agent_run_id") != identity.run_id
            or body.get("business_date") != result.get("business_date")
            or body.get("status") != result.get("status")
            or type(body.get("revision")) is not int
            or body["revision"] < 1
            or not isinstance(body.get("semantic_digest"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", body["semantic_digest"])
        ):
            blockers.append("incomplete_evidence")
            continue
        kind = result.get("result_kind", "direct_cost_margin")
        if kind not in RESULT_KINDS.values():
            blockers.append("incomplete_evidence")
            continue
        if body["status"] != "completed" or result.get("verified") is not True:
            codes = [code for code in result.get("reason_codes") or [] if isinstance(code, str)]
            blockers.extend(code for code in codes if code in _BLOCKER_CODES)
            blockers.append("incomplete_evidence")
            # The engine published this same fixed notice; nothing else may be said instead.
            safe_notice = {
                "withheld": withheld_notice(kind, codes),
                "cancelled": _WORKFLOW_CANCELLED_TEXT,
                "failed": _WORKFLOW_FAILED_TEXT,
            }.get(body["status"])
            continue
        if kind != "direct_cost_margin":
            # A verified inventory result states no margin, so it neither grounds nor blocks.
            continue
        projection, margin = result.get("margin_projection"), result.get("margin")
        data = projection.get("data") if isinstance(projection, dict) else None
        if (
            not isinstance(projection, dict)
            or not isinstance(data, dict)
            or not isinstance(margin, dict)
            or projection.get("schema_version") != "manager-work-context.v1"
            or projection.get("feature_id") != "F05"
            or projection.get("coverage") != "complete"
            or data.get("business_date") != body["business_date"]
            or not result.get("source_refs")
            or data.get("source_refs") != result["source_refs"]
            or result.get("reason_codes") != []
            or any(
                data.get(key) != margin.get(key)
                for key in (
                    "total_sales_krw",
                    "total_direct_ingredient_cost_krw",
                    "direct_cost_margin_rate",
                )
            )
            or margin_evidence_from_projection(projection) is None
        ):
            blockers.append("incomplete_evidence")
            continue
        projections.append(projection)
    return projections, sorted(set(blockers)), safe_notice


def collect_margin_evidence(
    messages: Sequence[Any], *, context: Any = None
) -> tuple[MarginExplanationEvidence, ...]:
    """이번 run에서 성공한 마진 조회 결과를 근거로 만든다. 같은 날짜는 마지막 결과를 쓴다."""

    latest: dict[str, MarginExplanationEvidence] = {}
    for message in messages:
        if (
            not isinstance(message, ToolMessage)
            or message.name not in MARGIN_READ_TOOLS
            or message.status == "error"
            or not isinstance(message.content, str)
        ):
            continue
        try:
            projection = json.loads(message.content)
        except ValueError:
            continue
        if not isinstance(projection, Mapping):
            continue
        evidence = margin_evidence_from_projection(projection)
        if evidence is not None:
            latest[evidence.evidence_ref] = evidence
    projections, _, _ = _workflow_projections(messages, context)
    for projection in projections:
        evidence = margin_evidence_from_projection(projection)
        if evidence is not None:
            latest[evidence.evidence_ref] = evidence
    return tuple(latest.values())


def _required_sentences(declared: Sequence[DeclaredMarginClaim]) -> list[str]:
    sentences: list[str] = []
    for item in declared:
        try:
            sentences.append(render_margin_claim_text(item.claim_key, item.value))
        except InvalidValue:
            continue
    return sentences


def _evidence_blockers(
    evidence: Sequence[MarginExplanationEvidence], reason_codes: Sequence[str]
) -> list[str]:
    """답변을 고쳐도 풀리지 않는 자료 상태 사유를 순서대로 돌려준다.

    평가가 이미 낸 사유 외에도, 이번 run에서 읽은 근거가 모두 낡았거나 불완전하면 선언 여부와
    관계없이 같은 사유를 낸다. 주장이 없는 답변도 어차피 같은 이유로 막히기 때문이다.
    """

    found = [code for code in _BLOCKER_CODES if code in reason_codes]
    if evidence and all(item.stale or not item.complete for item in evidence):
        if any(item.stale for item in evidence) and "stale_evidence" not in found:
            found.append("stale_evidence")
        if any(not item.complete for item in evidence) and "incomplete_evidence" not in found:
            found.append("incomplete_evidence")
    return [code for code in _BLOCKER_CODES if code in found]


def withheld_margin_response(
    state: Any,
    text: str,
    margin_claims: Sequence[MarginClaimArgument] | None,
    *,
    context: Any = None,
) -> str | None:
    """답변이 근거와 맞지 않으면 보류 응답(JSON)을, 맞거나 대조할 근거가 없으면 None을 돌려준다.

    이번 run에서 마진 근거를 읽었다면 주장을 선언하지 않은 답변도 같은 경계에서 보류한다.
    자유 문장에서 숫자를 다시 긁어 판정하지 않으므로, 검증된 문장은 선언된 주장에서만 나온다.
    """

    messages = _messages(state)
    _, blockers, safe_notice = _workflow_projections(messages, context)
    if blockers:
        if safe_notice and text == safe_notice and not margin_claims:
            return None
        blocked: dict[str, Any] = {
            "status": WITHHELD,
            "reason_codes": blockers,
            "retryable": False,
            "evidence_blockers": blockers,
            "next_step": _STOP_INSTRUCTION,
        }
        if safe_notice:
            # The owner then receives the engine's notice for this run, not the margin notice.
            blocked["owner_notice"] = safe_notice
        return json.dumps(blocked, ensure_ascii=False)
    evidence = collect_margin_evidence(messages, context=context)
    if not margin_claims and not evidence:
        return None
    declared = tuple(
        DeclaredMarginClaim(item.claim_key, item.value, item.evidence_ref)
        for item in margin_claims or ()
    )
    result = ground_declared_margin_claims(evidence=evidence, declared=declared, answer_text=text)
    if result.status == "grounded":
        return None
    body: dict[str, Any] = {
        "status": WITHHELD,
        "reason_codes": list(result.reason_codes),
        "evaluator_version": result.evaluator_version,
        "decision_digest": result.decision_digest,
    }
    if "claim_text_not_in_answer" in result.reason_codes:
        body["required_sentences"] = _required_sentences(declared)
    if _VOCABULARY_CODES & set(result.reason_codes):
        body["allowed_claim_keys"] = list(MARGIN_CLAIM_KEYS)
    blockers = _evidence_blockers(evidence, result.reason_codes)
    body["retryable"] = not blockers
    if blockers:
        body["evidence_blockers"] = blockers
        body["next_step"] = _STOP_INSTRUCTION
    return json.dumps(body, ensure_ascii=False, sort_keys=True)


def _withheld_notice(reason_codes: object, blockers: object = None) -> str:
    """고정 안내 문장을 만든다. 보류 사유 코드를 풀어 쓴 문장과 코드 자체만 담는다."""

    def clean(raw: object) -> list[str]:
        if not isinstance(raw, list):
            return []
        return [c for c in raw if isinstance(c, str) and _CODE.fullmatch(c)]

    codes = list(dict.fromkeys([*clean(reason_codes), *clean(blockers)]))
    # 자료 상태가 원인이면 점주에게 필요한 설명은 그 사유뿐이다. 모델이 시도한 답변의 결함은 뺀다.
    blockers_present = [c for c in codes if c in _BLOCKER_CODES]
    explained = blockers_present or codes
    sentences = list(
        dict.fromkeys(_REASON_SENTENCES[c] for c in explained if c in _REASON_SENTENCES)
    )
    if not sentences:
        sentences = [_GENERIC_SENTENCE]
    blocked = bool(blockers_present)
    next_step = (
        "자료를 갱신한 뒤 다시 물어봐 주세요." if blocked else "같은 질문을 한 번 더 해 주세요."
    )
    return (
        "마진 설명은 근거 자료와 대조하지 못해 보류했어요. "
        "확인되지 않은 숫자는 전달하지 않습니다. "
        f"{' '.join(sentences)} {next_step} "
        f"보류 사유 코드: {', '.join(codes) if codes else 'unspecified'}."
    )


def withheld_margin_notice(messages: Sequence[Any]) -> str | None:
    """마지막 답변 시도가 보류였다면, 모델의 자유 문장 대신 내보낼 고정 안내를 돌려준다.

    확정하지 못한 업무 실행 뒤의 보류이면 엔진이 그 실행에 게시한 고정 안내를 그대로 쓴다.
    그 문장은 엔진의 고정 안내 목록에 있을 때만 쓰고, 아니면 마진 고정 안내로 돌아간다.
    """

    for message in reversed(messages):
        if not isinstance(message, ToolMessage) or message.name != ANSWER_TOOL:
            continue
        try:
            body = json.loads(message.content) if isinstance(message.content, str) else None
        except ValueError:
            return None
        if not isinstance(body, Mapping) or body.get("status") != WITHHELD:
            return None
        notice = body.get("owner_notice")
        if isinstance(notice, str) and notice in _WORKFLOW_NOTICES:
            return notice
        return _withheld_notice(body.get("reason_codes"), body.get("evidence_blockers"))
    return None


def unverified_terminal_notice(messages: Sequence[Any], text: str) -> str | None:
    """답변 도구를 한 번도 거치지 않은 종료 문장에 같은 근거 대조를 적용한다.

    도구 답변과 같은 `withheld_margin_response`를 쓰므로 두 경로의 판정이 갈라지지 않는다.
    도구 답변 시도가 있었다면 그 시도의 판정이 우선하므로 여기서는 다시 판정하지 않는다.
    """

    if any(isinstance(m, ToolMessage) and m.name == ANSWER_TOOL for m in messages):
        return None
    raw = withheld_margin_response({"messages": list(messages)}, text, None)
    if raw is None:
        return None
    body = json.loads(raw)
    return _withheld_notice(body.get("reason_codes"), body.get("evidence_blockers"))
