"""Decision 모델 시험 조립 도우미 (dm1).

실제 provider 를 만들지 않는다. 신원, 정책, 요청, 질문, 대역 provider 를 한곳에서 만들어
단위 시험, 어댑터 시험, 평가 연결 시험이 같은 모양을 쓰게 한다. 네트워크 호출 0.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from src.domain.interfaces.ports import (
    DecisionRequest,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.domain.value_objects.decision import (
    DECISION_MODEL,
    DECISION_PROVIDER,
    ChoiceAnswer,
    ChoiceProbability,
    ChoiceQuestion,
    DecisionAnswer,
    DecisionChoice,
    DecisionQuestionSet,
    PredicateAnswer,
    PredicateQuestion,
    ScoreAnswer,
    ScoreLevel,
    ScoreProbability,
    ScoreQuestion,
)
from src.infrastructure.model.decision_gateway import DecisionCall, ProviderDecision

TEXT_MODEL = "deepseek-chat"


def identity(*, run_id: str = "run-1", tenant_id: str = "t1") -> RuntimeIdentity:
    return RuntimeIdentity(
        tenant_id=tenant_id,
        store_id=None,
        actor_id="actor-1",
        actor_role="owner",
        session_id="s",
        thread_id="th",
        run_id=run_id,
        trace_id="tr",
        event_id="e",
        idempotency_key="ik",
        graph_version="g1",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version="p1",
        agent_version="a1",
        model_name=TEXT_MODEL,
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_version="pv1",
        okf_commit_sha="",
        ruleset_version="r1",
    )


def policy(**overrides: Any) -> PolicySnapshot:
    base: dict[str, Any] = dict(
        tenant_id="t1",
        snapshot_hash="h",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        provider_allowlist=(DECISION_PROVIDER, "deepseek"),
        delegation_policy_ref="delegation-policy:test-default",
        delegation_policy_version=1,
        delegation_policy_hash="d" * 64,
        compiled_authorization_digest="sha256:" + ("e" * 64),
        revocation_epoch=0,
        allowed_models=(TEXT_MODEL, DECISION_MODEL),
    )
    base.update(overrides)
    return PolicySnapshot(**base)


def budget(**overrides: Any) -> TokenBudget:
    base: dict[str, Any] = dict(max_input_tokens=20_000, max_output_tokens=2_000, max_cost_krw=500)
    base.update(overrides)
    return TokenBudget(**base)


def model_request(
    evidence: str = "합성 근거 문장입니다.",
    *,
    request_id: str = "req-1",
    row: str = "DCM-000",
    data_class: str = "public",
    allowed_transfer: bool = True,
    **overrides: Any,
) -> ModelRequest:
    base: dict[str, Any] = dict(
        request_id=request_id,
        identity=identity(),
        purpose="eval",
        data_class=data_class,
        pii_categories=(),
        consent_refs=(),
        legal_basis="legitimate_interest",
        redaction_profile="none" if row == "DCM-000" else "default",
        trace_policy="eval_trace",
        eval_sampling_policy="none",
        retention_class="short",
        provider_allowlist=(DECISION_PROVIDER,),
        model_policy_version="mp1",
        prompt_ref="prompt:decision-test",
        raw_payload={"messages": [{"role": "user", "content": evidence}]},
        model_route="decision",
    )
    base.update(overrides)
    privacy = base.pop("privacy_decision", "default")
    if privacy == "default":
        privacy = PrivacyDecision(
            decision_id=f"pd:{request_id}",
            request_id=request_id,
            purpose=base["purpose"],
            data_class=base["data_class"],
            allowed_provider_transfer=allowed_transfer,
            redaction_profile=base["redaction_profile"],
            trace_policy=base["trace_policy"],
            legal_basis=base["legal_basis"],
            consent_refs=base["consent_refs"],
            policy_version="pv1",
            data_classification_row_id=row,
            data_classification_policy_ref="dc1",
        )
    return ModelRequest(privacy_decision=privacy, **base)


def three_questions() -> DecisionQuestionSet:
    return DecisionQuestionSet(
        (
            PredicateQuestion("is_polite", "문장이 공손한가"),
            ChoiceQuestion(
                "route",
                "요청을 분류한다",
                (
                    DecisionChoice("schedule", "근무표"),
                    DecisionChoice("margin", "마진"),
                    DecisionChoice("other", "그 밖"),
                ),
            ),
            ScoreQuestion(
                "quality",
                "답변 품질",
                (
                    ScoreLevel("bad", "틀림"),
                    ScoreLevel("ok", "쓸 만함"),
                    ScoreLevel("good", "정확"),
                ),
            ),
        )
    )


def decision_request(
    evidence: str = "합성 근거 문장입니다.",
    *,
    questions: DecisionQuestionSet | None = None,
    **request_kwargs: Any,
) -> DecisionRequest:
    return DecisionRequest(
        model_request=model_request(evidence, **request_kwargs),
        questions=questions or three_questions(),
    )


def three_answers() -> tuple[DecisionAnswer, ...]:
    return (
        PredicateAnswer("is_polite", 0.93),
        ChoiceAnswer(
            "route",
            "margin",
            0.81,
            (ChoiceProbability("margin", 0.81), ChoiceProbability("other", 0.19)),
        ),
        ScoreAnswer(
            "quality",
            1.7,
            0.62,
            (ScoreProbability(1, "ok", 0.3), ScoreProbability(2, "good", 0.7)),
        ),
    )


def provider_decision(
    answers: tuple[DecisionAnswer, ...] | None = None,
    *,
    input_tokens: int = 1_000,
    output_tokens: int = 12,
    model: str = DECISION_MODEL,
    cached_tokens: int = 0,
) -> ProviderDecision:
    return ProviderDecision(
        answers=three_answers() if answers is None else answers,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
    )


class ScriptedProvider:
    """호출을 기록하고, 줄 세운 결과(값 또는 예외)를 차례로 돌려주는 대역."""

    def __init__(self, *outcomes: ProviderDecision | BaseException) -> None:
        self.outcomes = list(outcomes) or [provider_decision()]
        self.calls: list[DecisionCall] = []

    def __call__(self, call: DecisionCall) -> ProviderDecision:
        self.calls.append(call)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class Sleeper:
    def __init__(self) -> None:
        self.delays: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


def payload_text(call: DecisionCall) -> str:
    return call.input_text


def entries_of(audit: list[Mapping[str, str]], event: str) -> list[Mapping[str, str]]:
    return [e for e in audit if e.get("event") == event]


ProviderFactory = Callable[..., ScriptedProvider]
