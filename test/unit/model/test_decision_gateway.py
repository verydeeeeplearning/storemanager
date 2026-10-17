"""DecisionModelGateway — 텍스트 모델과 같은 경계 규칙을 지나는 Decision 호출 (dm1).

고정하는 것은 다음이다.
- 정책, privacy, 모델·provider 허용, 예산 입장이 provider 호출 **앞에서** 거절한다.
- 호출은 원장에 예약 1회, 정산 1회로 남는다. 재시도는 같은 예약 안에서 일어난다.
- 재시도에는 상한이 있다. 오류 본문은 사유 코드에 싣지 않는다.
- 실패와 거절은 예외가 아니라 `DecisionResult` 로 돌아온다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import DecisionModelPort, ModelDecision
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    ChoiceAnswer,
    ChoiceProbability,
    PredicateAnswer,
    RefusalAnswer,
)
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from src.infrastructure.model.decision_gateway import (
    MAX_ATTEMPTS_CEILING,
    DecisionModelGateway,
    DecisionTransportError,
)
from test.support.audit_sinks import InMemoryAuditSink
from test.support.decision_kit import (
    ScriptedProvider,
    Sleeper,
    budget,
    decision_request,
    entries_of,
    policy,
    provider_decision,
    three_answers,
)


class SpyLedger(InMemoryModelBudgetLedger):
    def __init__(self, *, fail_settle: bool = False) -> None:
        super().__init__()
        self.reserve_calls = 0
        self.settle_calls = 0
        self.unknown: list[str] = []
        self.fail_settle = fail_settle

    def reserve(self, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.reserve_calls += 1
        self.last_reserve = kwargs
        return super().reserve(*args, **kwargs)

    def settle(self, request: Any, usage: Any) -> None:
        self.settle_calls += 1
        if self.fail_settle:
            raise RuntimeError("ledger down")
        super().settle(request, usage)

    def mark_unknown(self, request: Any, *, reason_code: str, usage: Any = None) -> None:
        self.unknown.append(reason_code)


def _gateway(provider: Any | None = None, **kw: Any) -> tuple[DecisionModelGateway, Sleeper]:
    sleeper = Sleeper()
    gateway = DecisionModelGateway(
        provider=provider if provider is not None else ScriptedProvider(),
        sleep=sleeper,
        **kw,
    )
    return gateway, sleeper


def test_the_gateway_satisfies_the_decision_port() -> None:
    gateway, _ = _gateway()
    assert isinstance(gateway, DecisionModelPort)


# --- 정상 경로 -------------------------------------------------------------


def test_a_clean_request_is_answered_and_the_ledger_is_charged_once_on_input_tokens() -> None:
    ledger = SpyLedger()
    sink = InMemoryAuditSink()
    provider = ScriptedProvider(provider_decision(input_tokens=1_000, output_tokens=40))
    gateway, _ = _gateway(provider, budget_ledger=ledger, audit_sink=sink)

    result = gateway.decide(decision_request("합성 근거"), policy(), budget())

    assert result.status == "answered" and result.decision is ModelDecision.EXECUTE
    assert result.answers == three_answers()
    assert len(provider.calls) == 1
    call = provider.calls[0]
    assert call.model == DECISION_MODEL
    assert call.input_text == "합성 근거"
    assert tuple(q.name for q in call.questions.questions) == ("is_polite", "route", "quality")

    assert (ledger.reserve_calls, ledger.settle_calls) == (1, 1)
    assert ledger.last_reserve["reserved_output_tokens"] == 0, "출력은 무료라 예약하지 않는다"
    # 입력 1000 토큰 x $0.10/M x 1400 = 0.14 KRW -> 최소 1 KRW. 출력 40 토큰은 비용이 없다.
    assert result.usage["input_tokens"] == 1_000
    assert result.usage["output_tokens"] == 40
    assert result.usage["estimated_cost_krw"] == 1
    assert result.usage["model_name"] == DECISION_MODEL
    assert result.usage["usage_provenance"] == "measured"

    decided = entries_of(sink.entries, "decision")
    assert len(decided) == 1, "성공 감사 기록은 호출당 1건"
    assert decided[0]["input_tokens"] == "1000" and decided[0]["model_name"] == DECISION_MODEL
    assert result.output_ref is not None and result.output_ref.startswith("sha256:")


def test_output_tokens_never_add_cost() -> None:
    ledger = SpyLedger()
    cheap, _ = _gateway(
        ScriptedProvider(provider_decision(input_tokens=5_000, output_tokens=0)),
        budget_ledger=ledger,
    )
    costly_output, _ = _gateway(
        ScriptedProvider(provider_decision(input_tokens=5_000, output_tokens=9_999)),
        budget_ledger=SpyLedger(),
    )
    a = cheap.decide(decision_request(request_id="a"), policy(), budget())
    b = costly_output.decide(decision_request(request_id="b"), policy(), budget())
    assert a.usage["estimated_cost_krw"] == b.usage["estimated_cost_krw"] == 1


def test_a_per_question_refusal_is_an_answer_not_a_failure() -> None:
    answers = (
        PredicateAnswer("is_polite", 0.9),
        RefusalAnswer("route"),
        three_answers()[2],
    )
    gateway, _ = _gateway(ScriptedProvider(provider_decision(answers)))
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "answered"
    assert result.refused_names == ("route",)
    assert result.answer_for("is_polite") == answers[0]


def test_the_same_request_id_cannot_be_charged_twice() -> None:
    ledger = SpyLedger()
    provider = ScriptedProvider()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    first = gateway.decide(decision_request(request_id="dup"), policy(), budget())
    second = gateway.decide(decision_request(request_id="dup"), policy(), budget())
    assert first.status == "answered"
    assert second.status == "blocked" and "already reserved" in (second.reason or "")
    assert len(provider.calls) == 1 and ledger.settle_calls == 1


# --- 재시도 상한 -----------------------------------------------------------


def test_a_transient_error_is_retried_inside_one_reservation_and_charged_once() -> None:
    ledger = SpyLedger()
    provider = ScriptedProvider(
        DecisionTransportError("RateLimitError", transient=True), provider_decision()
    )
    gateway, sleeper = _gateway(provider, budget_ledger=ledger, max_attempts=3)

    result = gateway.decide(decision_request(), policy(), budget())

    assert result.status == "answered"
    assert len(provider.calls) == 2
    assert (ledger.reserve_calls, ledger.settle_calls) == (1, 1), "재시도가 원장을 늘리지 않는다"
    assert len(sleeper.delays) == 1 and sleeper.delays[0] > 0


def test_retries_stop_at_the_attempt_cap_and_the_result_is_failed_not_raised() -> None:
    ledger = SpyLedger()
    provider = ScriptedProvider(DecisionTransportError("APIConnectionError", transient=True))
    gateway, sleeper = _gateway(provider, budget_ledger=ledger, max_attempts=3)

    result = gateway.decide(decision_request(), policy(), budget())

    assert result.status == "failed" and result.decision is ModelDecision.BLOCK
    assert result.reason == "decision provider unavailable: APIConnectionError"
    assert len(provider.calls) == 3, "정확히 상한만큼만 부른다"
    assert len(sleeper.delays) == 2
    assert ledger.settle_calls == 0
    assert ledger.unknown == ["decision_call_failed:APIConnectionError"]
    assert result.answers == ()


def test_a_permanent_error_is_not_retried() -> None:
    provider = ScriptedProvider(DecisionTransportError("AuthenticationError", transient=False))
    gateway, sleeper = _gateway(provider, max_attempts=4)
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "failed"
    assert len(provider.calls) == 1 and sleeper.delays == []


def test_an_unexpected_exception_is_not_retried_and_its_message_never_leaves() -> None:
    secret = "sk-live-0123456789abcdef 합성 근거 본문"
    provider = ScriptedProvider(RuntimeError(secret))
    sink = InMemoryAuditSink()
    gateway, _ = _gateway(provider, audit_sink=sink, max_attempts=4)

    result = gateway.decide(decision_request(), policy(), budget())

    assert result.status == "failed"
    assert len(provider.calls) == 1
    assert result.reason == "decision provider failed: RuntimeError"
    dumped = repr(result) + repr(sink.entries) + repr(gateway.audit)
    assert "sk-live" not in dumped and "근거 본문" not in dumped


@pytest.mark.parametrize("attempts", [0, -1, MAX_ATTEMPTS_CEILING + 1])
def test_the_attempt_cap_itself_is_bounded(attempts: int) -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        DecisionModelGateway(provider=ScriptedProvider(), max_attempts=attempts)


def test_the_default_attempt_cap_is_small() -> None:
    gateway, _ = _gateway()
    assert 1 <= gateway.max_attempts <= 3


# --- provider 앞에서 거절 ---------------------------------------------------


def _blocked(result: Any, provider: ScriptedProvider, ledger: SpyLedger, needle: str) -> None:
    assert result.status == "blocked" and result.decision is ModelDecision.BLOCK
    assert needle in (result.reason or ""), result.reason
    assert provider.calls == [] and ledger.reserve_calls == 0 and ledger.settle_calls == 0
    assert result.answers == ()


def test_a_request_without_a_privacy_decision_never_reaches_the_provider() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(decision_request(privacy_decision=None), policy(), budget())
    _blocked(result, provider, ledger, "PrivacyDecision missing")


def test_the_model_must_be_allowed_by_the_frozen_policy() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    only_text = policy(allowed_models=("deepseek-chat",))
    _blocked(
        gateway.decide(decision_request(), only_text, budget()),
        provider,
        ledger,
        "not allowed",
    )


def test_the_provider_must_be_on_both_allowlists() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    request_denies = decision_request(provider_allowlist=("deepseek",))
    _blocked(gateway.decide(request_denies, policy(), budget()), provider, ledger, "provider")
    policy_denies = policy(provider_allowlist=("deepseek",))
    _blocked(
        gateway.decide(decision_request(), policy_denies, budget()), provider, ledger, "provider"
    )


def test_only_the_decision_route_may_use_this_gateway() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(decision_request(model_route="identity"), policy(), budget())
    _blocked(result, provider, ledger, "model route mismatch")


def test_a_tenant_mismatch_between_request_and_policy_is_blocked() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(decision_request(), policy(tenant_id="other"), budget())
    _blocked(result, provider, ledger, "tenant mismatch")


def test_restricted_data_is_blocked_before_any_call() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(
        decision_request(row="DCM-003", data_class="restricted", pii_categories=("staff_photo",)),
        policy(),
        budget(),
    )
    assert result.status == "blocked" and provider.calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"messages": []},
        {"messages": [{"role": "system", "content": "지시"}]},
        {"messages": [{"role": "assistant", "content": "답"}]},
        {"messages": [{"role": "user", "content": ""}]},
        {"messages": [{"role": "user", "content": [{"type": "input_image"}]}]},
    ],
)
def test_the_evidence_must_be_user_text_messages(payload: dict[str, Any]) -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(decision_request(raw_payload=payload), policy(), budget())
    _blocked(result, provider, ledger, "decision input")


def test_an_input_over_the_budget_is_blocked_before_the_call() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(decision_request("가" * 2_000), policy(), budget(max_input_tokens=100))
    _blocked(result, provider, ledger, "input token budget")


def test_a_worst_case_cost_over_the_budget_is_blocked_before_the_call() -> None:
    provider, ledger = ScriptedProvider(), SpyLedger()
    gateway, _ = _gateway(provider, budget_ledger=ledger)
    result = gateway.decide(
        decision_request("가" * 20_000), policy(), budget(max_input_tokens=10**9, max_cost_krw=1)
    )
    # 20,000자 x 3바이트 ~ 60k 토큰 x $0.10/M x 1400 = 8.4 KRW > 1 KRW
    _blocked(result, provider, ledger, "cost budget")


def test_a_gateway_without_a_provider_returns_failed_and_reserves_nothing() -> None:
    ledger = SpyLedger()
    gateway = DecisionModelGateway(provider=None, budget_ledger=ledger)
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "failed" and "not configured" in (result.reason or "")
    assert ledger.reserve_calls == 0


# --- privacy: 같은 비식별화 규칙 ---------------------------------------------


def test_sensitive_payloads_are_redacted_before_the_provider_sees_them() -> None:
    provider = ScriptedProvider()
    gateway, _ = _gateway(provider)
    request = decision_request(
        "연락은 010-1234-5678 로 주세요. 메일 owner@example.com",
        row="DCM-001",
        data_class="internal",
        allowed_transfer=False,
        redaction_profile="default",
    )
    result = gateway.decide(request, policy(), budget())

    assert result.status == "answered" and result.decision is ModelDecision.REDACT_AND_EXECUTE
    sent = provider.calls[0].input_text
    assert "010-1234-5678" not in sent and "owner@example.com" not in sent
    assert "[REDACTED:phone]" in sent and "[REDACTED:email]" in sent


# --- 응답 계약 위반 ---------------------------------------------------------


def test_a_response_that_breaks_the_question_contract_is_invalid_but_still_billed() -> None:
    ledger = SpyLedger()
    broken = (
        PredicateAnswer("is_polite", 0.9),
        ChoiceAnswer("route", "invented", 0.9, (ChoiceProbability("invented", 0.9),)),
        three_answers()[2],
    )
    gateway, _ = _gateway(ScriptedProvider(provider_decision(broken)), budget_ledger=ledger)

    result = gateway.decide(decision_request(), policy(), budget())

    assert result.status == "invalid" and result.answers == ()
    assert result.reason == "decision response violates the question contract"
    assert ledger.settle_calls == 1, "응답이 쓸 수 없어도 사용량은 청구된다"
    assert result.usage["input_tokens"] == 1_000


def test_a_response_with_the_wrong_answer_count_is_invalid() -> None:
    gateway, _ = _gateway(ScriptedProvider(provider_decision(three_answers()[:2])))
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "invalid"


def test_an_answer_from_another_model_is_invalid() -> None:
    gateway, _ = _gateway(ScriptedProvider(provider_decision(model="some-other-model")))
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "invalid" and "model" in (result.reason or "")


def test_a_dated_snapshot_of_the_pinned_model_is_accepted() -> None:
    gateway, _ = _gateway(ScriptedProvider(provider_decision(model=f"{DECISION_MODEL}-2026-10-01")))
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "answered"
    assert result.usage["model_name"] == DECISION_MODEL, "원장은 고정된 모델 이름으로 정산한다"


# --- 사용량 증거 ------------------------------------------------------------


def test_a_missing_input_count_falls_back_to_a_marked_estimate() -> None:
    gateway, _ = _gateway(ScriptedProvider(provider_decision(input_tokens=0)))
    result = gateway.decide(decision_request("합성 근거"), policy(), budget())
    assert result.status == "answered"
    assert result.usage["usage_provenance"] == "estimated"
    assert result.usage["input_tokens"] > 0
    assert result.usage["usage_estimator_version"].startswith("input:")


def test_settlement_failure_is_surfaced_and_the_answer_is_withheld() -> None:
    ledger = SpyLedger(fail_settle=True)
    gateway, _ = _gateway(ScriptedProvider(), budget_ledger=ledger)
    result = gateway.decide(decision_request(), policy(), budget())
    assert result.status == "failed" and result.answers == ()
    assert "settlement" in (result.reason or "")
    assert ledger.unknown == ["settlement_failed"]


def test_actual_cost_over_the_budget_is_blocked_after_settlement() -> None:
    ledger = SpyLedger()
    gateway, _ = _gateway(
        ScriptedProvider(provider_decision(input_tokens=50_000_000)), budget_ledger=ledger
    )
    result = gateway.decide(decision_request(), policy(), budget(max_input_tokens=10**9))
    assert result.status == "blocked" and result.answers == ()
    assert ledger.settle_calls == 1
    assert "actual" in (result.reason or "")


# --- 감사 -------------------------------------------------------------------


def test_every_outcome_leaves_exactly_one_audit_entry_without_bodies() -> None:
    sink = InMemoryAuditSink()
    gateway, _ = _gateway(audit_sink=sink)
    gateway.decide(decision_request(request_id="ok"), policy(), budget())
    gateway.decide(decision_request(request_id="no", privacy_decision=None), policy(), budget())
    by_request = {e["request"]: e for e in sink.entries}
    assert set(by_request) == {"ok", "no"} and len(sink.entries) == 2
    assert by_request["no"]["decision"] == "BLOCK" and by_request["no"]["event"] == "decision.block"
    for entry in sink.entries:
        assert "합성 근거" not in repr(entry)


def test_a_required_audit_sink_failure_stops_the_call() -> None:
    class Broken:
        def record(self, entry: Any) -> None:
            raise OSError("db down")

    gateway, _ = _gateway(audit_sink=Broken(), audit_required=True)
    with pytest.raises(RuntimeError, match="audit"):
        gateway.decide(decision_request(), policy(), budget())

    optional, _ = _gateway(audit_sink=Broken(), audit_required=False)
    assert optional.decide(decision_request(), policy(), budget()).status == "answered"
