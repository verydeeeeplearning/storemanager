"""DecisionModelGateway — Decisions API 호출을 기존 모델 경계 규칙 안에서 실행한다 (dm1, D2-2).

## 왜 `StaticModelGateway` 를 확장하지 않고 옆에 두었나

`StaticModelGateway` 의 호출 규약은 `provider(payload) -> (text, usage)` 이고 결과는
`ModelResult.output_ref: str` 이다. Decisions API 는 **질문 배열을 받아 질문별 확률 답을 돌려주는**
호출이라 이 두 모양에 들어가지 않는다. 억지로 맞추려면 답을 JSON 문자열로 직렬화했다가 다시
파싱해야 하고, 그러면 "모델 응답에서 JSON 을 손으로 긁는 파서를 새로 쓰지 않는다"(AGENTS.md §5)를
어기게 된다. 그래서 포트는 따로 두고, **판단 로직은 같은 코드를 부른다**.

| 단계 | 어디서 오나 |
|---|---|
| privacy, 정책, 분류, provider·모델 허용 | `StaticModelGateway._decide`(`decision` 라우트 추가) |
| 비식별화 | `StaticModelGateway._redact` |
| 입력 토큰 추정과 예산 입장 | `StaticModelGateway._admission(embedding=True)`, 출력 예약 없음 |
| 예약과 정산 | 같은 `ModelBudgetLedger.reserve/settle` (요청당 1회씩) |
| 감사 | 같은 `AuditSink` 와 같은 항목 이름(`RepositoryAuditSink` 가 그대로 저장) |

## 🔒 규칙

- **비용은 입력 토큰으로만 한 번 기록한다.** 출력과 cache 읽기·쓰기는 무료이지만, 회로차단기는
  보수적으로 cache 된 입력도 센다. 출력 토큰은 사용량 증거로 남기되 비용에 더하지 않는다
  (`model_pricing` 의 출력 단가 0).
- **재시도는 같은 예약 안에서, 상한까지만 한다.** 일시 오류(`transient=True`)만 다시 부르고,
  상한(`max_attempts`, 기본 2, 천장 4)을 넘기지 않는다. 영구 오류와 알 수 없는 예외는 다시
  부르지 않는다. SDK 자체 재시도는 끈다(어댑터가 `max_retries=0`). 재시도가 이중 청구를 만들 수
  있는 경우(서버가 처리했는데 응답을 못 받음)는 원장에 남지 않는다. 비용이 매우 작은 호출이라
  상한을 낮게 두는 쪽으로 위험을 제한했다.
- **오류는 예외가 아니라 결과다.** 호출자는 `answered` 가 아니면 자기 기본 동작으로 내려간다.
  사유 코드에는 예외 클래스 이름만 싣고 메시지와 본문은 싣지 않는다.
- **provider 호출 뒤 어떤 결과든 정산은 1회다.** 응답이 계약을 어겨도(`invalid`) 받은 사용량은
  청구된다. 정산이 실패하면 답을 내보내지 않고 원장 미확정 표식을 남긴다.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    AuditSink,
    DecisionRequest,
    DecisionResult,
    ModelBudgetLedger,
    ModelDecision,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    TokenBudget,
)
from src.domain.interfaces.ports.decision_model import DecisionStatus
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    DECISION_PROVIDER,
    ChoiceQuestion,
    DecisionAnswer,
    DecisionQuestion,
    DecisionQuestionSet,
    ScoreQuestion,
    validate_answers,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway

_log = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS: Final = 2
MAX_ATTEMPTS_CEILING: Final = 4
_BACKOFF_SECONDS: Final = 0.25


def question_to_wire(question: DecisionQuestion) -> dict[str, Any]:
    """도메인 질문을 Decisions API 요청 본문의 질문 객체로 바꾼다."""
    wire: dict[str, Any] = {
        "type": question.type,
        "name": question.name,
        "instructions": question.instructions,
    }
    if isinstance(question, ChoiceQuestion):
        wire["choices"] = [
            {"value": c.value, **({"description": c.description} if c.description else {})}
            for c in question.choices
        ]
    elif isinstance(question, ScoreQuestion):
        wire["levels"] = [
            {"label": lv.label, **({"description": lv.description} if lv.description else {})}
            for lv in question.levels
        ]
    return wire


@dataclass(frozen=True)
class DecisionCall:
    """provider 에 넘기는 한 번의 호출. 이미 비식별화와 입장 검사를 마친 값이다."""

    model: str
    input_text: str
    questions: DecisionQuestionSet
    timeout_s: float | None = None
    """전송 계층에 넘기는 이 호출의 대기 상한. `None`이면 전송 계층 기본값."""


@dataclass(frozen=True)
class ProviderDecision:
    """provider 가 돌려주는 값. 사용량은 provider 가 보고한 그대로다."""

    answers: tuple[DecisionAnswer, ...]
    model: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0


class DecisionTransportError(Exception):
    """전송 계층 오류. `code` 는 예외 클래스 이름 같은 비밀 없는 짧은 코드다."""

    def __init__(self, code: str, *, transient: bool) -> None:
        super().__init__(code)
        self.code = code
        self.transient = transient


DecisionProvider = Callable[[DecisionCall], ProviderDecision]


def _evidence_text(payload: Mapping[str, Any]) -> str:
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("decision input requires user messages")
    parts: list[str] = []
    for message in messages:
        content = message.get("content") if isinstance(message, Mapping) else None
        if (
            not isinstance(message, Mapping)
            or message.get("role") != "user"
            or not isinstance(content, str)
            or not content.strip()
        ):
            raise ValueError("decision input accepts nonblank user text messages only")
        parts.append(content)
    return "\n\n".join(parts)


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


@dataclass
class DecisionModelGateway:
    provider: DecisionProvider | None
    provider_name: str | None = DECISION_PROVIDER
    model_name: str | None = DECISION_MODEL
    audit: list[dict[str, str]] = field(default_factory=list)
    audit_sink: AuditSink | None = None
    audit_required: bool = False
    budget_ledger: ModelBudgetLedger = field(default_factory=InMemoryModelBudgetLedger)
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self) -> None:
        attempts = self.max_attempts
        if type(attempts) is not int or not 1 <= attempts <= MAX_ATTEMPTS_CEILING:
            raise ValueError(
                f"max_attempts must be between 1 and {MAX_ATTEMPTS_CEILING} (got {attempts!r})"
            )

    # --- 진입점 -----------------------------------------------------------

    def decide(
        self, request: DecisionRequest, policy: PolicySnapshot, budget: TokenBudget
    ) -> DecisionResult:
        model_request = request.model_request
        decision, reason = StaticModelGateway._decide(
            model_request,
            policy,
            self.provider_name,
            self.model_name,
            model_route="decision",
        )
        if decision is ModelDecision.BLOCK:
            return self._finish(model_request, "blocked", reason=reason)

        raw_payload = (
            StaticModelGateway._redact(model_request.raw_payload, model_request)
            if decision is ModelDecision.REDACT_AND_EXECUTE
            else dict(model_request.raw_payload)
        )
        try:
            evidence = _evidence_text(raw_payload)
        except ValueError as exc:
            return self._finish(model_request, "blocked", reason=str(exc))

        model = self.model_name or DECISION_MODEL
        estimate_payload = {
            "messages": [{"role": "user", "content": evidence}],
            "questions": [question_to_wire(q) for q in request.questions.questions],
        }
        admission_reason, estimator, estimated_input, _out, reserved_cost = (
            StaticModelGateway._admission(
                estimate_payload, model_request, budget, model, embedding=True
            )
        )
        if admission_reason is not None:
            return self._finish(
                model_request,
                "blocked",
                reason=admission_reason,
                estimator=estimator,
                reserved=(estimated_input, 0, reserved_cost),
            )
        reserved = (estimated_input, 0, reserved_cost)

        if self.provider is None:
            return self._finish(
                model_request, "failed", reason="decision provider is not configured"
            )

        reservation = self.budget_ledger.reserve(
            model_request,
            policy,
            budget,
            estimator_version=estimator,
            estimated_input_tokens=estimated_input,
            reserved_output_tokens=0,
            reserved_cost_krw=reserved_cost,
        )
        if not reservation.allowed:
            return self._finish(
                model_request,
                "blocked",
                reason=reservation.reason or "model budget reservation denied",
                estimator=estimator,
                reserved=reserved,
            )

        call = DecisionCall(
            model=model,
            input_text=evidence,
            questions=request.questions,
            timeout_s=request.timeout_s,
        )
        outcome, failure, latency_ms = self._call_with_retries(call)
        if outcome is None:
            assert failure is not None
            code, reason_text = failure
            self._mark_unknown(model_request, reason_code=f"decision_call_failed:{code}")
            return self._finish(
                model_request,
                "failed",
                reason=reason_text,
                estimator=estimator,
                reserved=reserved,
                usage_status="missing",
            )

        usage = self._usage(outcome, model, latency_ms, estimate_payload)
        try:
            self.budget_ledger.settle(model_request, usage)
        except Exception:  # noqa: BLE001 — durable reconciliation owns recovery
            self._mark_unknown(model_request, reason_code="settlement_failed", usage=usage)
            return self._finish(
                model_request,
                "failed",
                reason="decision usage settlement pending reconciliation",
                usage=usage,
                estimator=estimator,
                reserved=reserved,
                usage_status="unknown",
            )

        over = self._over_budget(usage, budget)
        if over is not None:
            return self._finish(
                model_request,
                "blocked",
                reason=over,
                usage=usage,
                estimator=estimator,
                reserved=reserved,
            )
        if not outcome.model.startswith(model):
            return self._finish(
                model_request,
                "invalid",
                reason="decision response came from another model",
                usage=usage,
                estimator=estimator,
                reserved=reserved,
            )
        try:
            validate_answers(request.questions, outcome.answers)
        except InvalidValue:
            return self._finish(
                model_request,
                "invalid",
                reason="decision response violates the question contract",
                usage=usage,
                estimator=estimator,
                reserved=reserved,
            )
        return self._finish(
            model_request,
            "answered",
            decision=decision,
            answers=outcome.answers,
            usage=usage,
            estimator=estimator,
            reserved=reserved,
        )

    # --- 호출과 재시도 ----------------------------------------------------

    def _call_with_retries(
        self, call: DecisionCall
    ) -> tuple[ProviderDecision | None, tuple[str, str] | None, int]:
        assert self.provider is not None
        failure: tuple[str, str] | None = None
        for attempt in range(1, self.max_attempts + 1):
            started = self.clock()
            try:
                result = self.provider(call)
            except DecisionTransportError as exc:
                failure = (exc.code, f"decision provider unavailable: {exc.code}")
                if not exc.transient or attempt == self.max_attempts:
                    return None, failure, 0
                self.sleep(_BACKOFF_SECONDS * attempt)
                continue
            except Exception as exc:  # noqa: BLE001 — 본문이 섞일 수 있어 클래스 이름만 싣는다
                name = type(exc).__name__
                return None, (name, f"decision provider failed: {name}"), 0
            if not isinstance(result, ProviderDecision):
                return (
                    None,
                    ("InvalidProviderResult", "decision provider failed: InvalidProviderResult"),
                    0,
                )
            return result, None, max(0, int((self.clock() - started) * 1000))
        return None, failure, 0

    def _usage(
        self,
        outcome: ProviderDecision,
        model: str,
        latency_ms: int,
        estimate_payload: Mapping[str, Any],
    ) -> ModelUsage:
        input_tokens = _count(outcome.input_tokens) or 0
        output_tokens = _count(outcome.output_tokens) or 0
        provenance = "measured"
        estimator_version = "provider-reported"
        if input_tokens == 0:
            version, input_tokens = estimate_input_tokens(estimate_payload)
            provenance, estimator_version = "estimated", f"input:{version}"
        return ModelUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            # 원장은 예약 때 고정한 모델 이름으로만 정산한다. 응답의 날짜 붙은 이름은 쓰지 않는다.
            model_name=model,
            latency_ms=latency_ms,
            estimated_cost_krw=estimate_cost_krw(model, input_tokens, output_tokens),
            usage_provenance=provenance,  # type: ignore[typeddict-item]
            usage_estimator_version=estimator_version,
        )

    @staticmethod
    def _over_budget(usage: ModelUsage, budget: TokenBudget) -> str | None:
        if usage["input_tokens"] > budget.max_input_tokens:
            return "actual input usage exceeded budget"
        if usage["estimated_cost_krw"] > budget.max_cost_krw:
            return "actual cost exceeded budget"
        return None

    # --- 결과와 감사 ------------------------------------------------------

    def _finish(
        self,
        model_request: ModelRequest,
        status: DecisionStatus,
        *,
        reason: str | None = None,
        decision: ModelDecision | None = None,
        answers: tuple[DecisionAnswer, ...] = (),
        usage: ModelUsage | None = None,
        estimator: str = "",
        reserved: tuple[int, int, int] = (0, 0, 0),
        usage_status: str | None = None,
    ) -> DecisionResult:
        final = decision if status == "answered" and decision is not None else ModelDecision.BLOCK
        event = "decision" if status == "answered" else f"decision.{_EVENT_SUFFIX[status]}"
        self._record_event(
            event,
            model_request,
            decision=final,
            reason=reason if status != "answered" else None,
            usage=usage,
            usage_status=usage_status,
            estimator=estimator,
            reserved=reserved,
        )
        kwargs: dict[str, Any] = {} if usage is None else {"usage": usage}
        return DecisionResult(
            request_id=model_request.request_id,
            status=status,
            decision=final,
            answers=answers,
            reason=reason,
            **kwargs,
        )

    def _record_event(
        self,
        event: str,
        request: ModelRequest,
        *,
        decision: ModelDecision,
        reason: str | None,
        usage: ModelUsage | None,
        usage_status: str | None,
        estimator: str,
        reserved: tuple[int, int, int],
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
        if estimator:
            entry.update(
                {
                    "estimator_version": estimator,
                    "reserved_input_tokens": str(reserved[0]),
                    "reserved_output_tokens": str(reserved[1]),
                    "reserved_cost_krw": str(reserved[2]),
                }
            )
        if usage is not None:
            entry.update(
                {
                    "usage_status": usage["usage_provenance"],
                    "input_tokens": str(usage["input_tokens"]),
                    "output_tokens": str(usage["output_tokens"]),
                    "model_name": usage["model_name"],
                    "latency_ms": str(usage["latency_ms"]),
                    "estimated_cost_krw": str(usage["estimated_cost_krw"]),
                    "input_estimation_error": str(usage["input_tokens"] - reserved[0]),
                    "usage_provenance": usage["usage_provenance"],
                    "usage_estimator_version": usage["usage_estimator_version"],
                }
            )
        elif usage_status:
            entry["usage_status"] = usage_status
        self.audit.append(entry)
        if self.audit_sink is None:
            return
        try:
            self.audit_sink.record(entry)
        except Exception as exc:  # noqa: BLE001
            if self.audit_required:
                raise RuntimeError("required model audit persistence failed") from exc
            _log.warning("audit sink record failed and was isolated: %s", type(exc).__name__)

    def _mark_unknown(
        self, request: ModelRequest, *, reason_code: str, usage: ModelUsage | None = None
    ) -> None:
        marker = getattr(self.budget_ledger, "mark_unknown", None)
        if not callable(marker):
            return
        try:
            marker(request, reason_code=reason_code, usage=usage)
        except Exception as exc:  # noqa: BLE001 — 표식 실패가 결과 반환을 막지 않는다
            _log.warning(
                "decision unknown marker failed tenant=%s — %s",
                request.identity.tenant_id,
                type(exc).__name__,
            )


_EVENT_SUFFIX: Final[dict[str, str]] = {
    "blocked": "block",
    "failed": "failed",
    "invalid": "invalid",
}
