"""Decisions API 라이브 확인 스크립트 (PLAN_71 dm1). 합성 문장만 보내고 결과를 읽는다.

## 무엇을 확인하는가

운영과 같은 경로(`DecisionModelGateway` -> `make_openai_decision_provider` -> openai SDK
`client.decisions.create`)로 합성 입력 하나에 predicate, choice, score 질문을 한 번씩 묻는다.

- 설치본 SDK 와 서버가 요청 모양(질문 3종, 모델 `gpt-6-luna`)을 받아들이는지
- 응답이 도메인 질문 계약(이름, 순서, 선택지 소속, 점수 범위)을 지키는지
- 사용량(입력 토큰, 출력 토큰)과 원장 비용이 기록되는지(입력 토큰만 과금, 출력 무료)
- 감사 기록이 호출당 1건인지, 원장 예약이 1건인지

## 실행

```
uv run --frozen --no-sync python -m scripts.dev.decision_live_check [--split] [--dry-run]
```

- `.env`(또는 환경)에 `OPENAI_API_KEY` 가 있어야 한다. `.env` 에서는 provider 크레덴셜만 올린다.
- `--dry-run` 은 네트워크 없이 실제 SDK 직렬화를 거쳐 합성 응답 대역으로 같은 검사를 한다. 키 없이
  스크립트 자체를 점검한다.
- `--split` 은 세 질문을 요청 3개로 나누어 묻는다(질문 종류별 지연과 토큰 비교용).
- 운영(`APP_ENV=prod`)에서는 실행하지 않는다.

종료 코드 0 은 모든 요청이 `answered` 이고 거절(refusal)이 없으며,
원장 정산이 요청당 1건이라는 뜻이다.
출력에는 키 값과 입력 본문을 싣지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.domain.interfaces.ports import (  # noqa: E402
    UNPINNED_NO_GRAPH,
    DecisionRequest,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.domain.value_objects.decision import (  # noqa: E402
    DECISION_MODEL,
    DECISION_PROVIDER,
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionChoice,
    DecisionQuestion,
    DecisionQuestionSet,
    PredicateAnswer,
    PredicateQuestion,
    ScoreAnswer,
    ScoreLevel,
    ScoreQuestion,
)
from src.infrastructure.app_env import is_prod  # noqa: E402
from src.infrastructure.composition.config import load_local_env  # noqa: E402
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger  # noqa: E402
from src.infrastructure.model.decision_gateway import DecisionModelGateway  # noqa: E402

SYNTHETIC_TEXT = (
    "고객 문의: 오늘 마감 근무 한 명이 갑자기 빠져서 대체 인력을 구하고 싶습니다. "
    "답변 초안: 안녕하세요, 불편을 드려 죄송합니다. 마감 근무 가능 여부를 확인한 뒤 오늘 안에 "
    "연락드리겠습니다."
)
_POLICY = "decision-live-check-v1"
_REQUEST_PREFIX = "decision-live-check"


def _questions() -> tuple[DecisionQuestion, ...]:
    return (
        PredicateQuestion("is_polite", "답변 초안이 공손한 문장인가"),
        ChoiceQuestion(
            "topic",
            "고객 문의가 어느 주제인지 고른다",
            (
                DecisionChoice("schedule", "근무표와 대체 인력"),
                DecisionChoice("margin", "마진과 원가"),
                DecisionChoice("other", "그 밖"),
            ),
        ),
        ScoreQuestion(
            "reply_quality",
            "답변 초안이 문의에 얼마나 알맞게 답하는가",
            (
                ScoreLevel("poor", "문의와 관련이 없거나 틀리다"),
                ScoreLevel("fair", "일부만 답한다"),
                ScoreLevel("good", "문의에 알맞게 답한다"),
            ),
        ),
    )


def _identity() -> RuntimeIdentity:
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    return RuntimeIdentity(
        tenant_id="",
        store_id=None,
        actor_id="00000000-0000-5000-8000-0000000d0001",
        actor_role="platform_service_account",
        session_id=_REQUEST_PREFIX,
        thread_id=_REQUEST_PREFIX,
        run_id=_REQUEST_PREFIX,
        trace_id=_REQUEST_PREFIX,
        event_id=_REQUEST_PREFIX,
        idempotency_key=_REQUEST_PREFIX,
        graph_version=UNPINNED_NO_GRAPH,
        executable_digest=current_executable_digest(),
        prompt_version=UNPINNED_NO_GRAPH,
        agent_version=UNPINNED_NO_GRAPH,
        model_name=DECISION_MODEL,
        tool_registry_version=UNPINNED_NO_GRAPH,
        model_policy_version=_POLICY,
        policy_version=_POLICY,
        okf_commit_sha="",
        ruleset_version=UNPINNED_NO_GRAPH,
    )


def _policy() -> PolicySnapshot:
    return PolicySnapshot(
        tenant_id="",
        snapshot_hash="decision-live-check",
        policy_version=_POLICY,
        tool_registry_version=UNPINNED_NO_GRAPH,
        model_policy_version=_POLICY,
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        delegation_policy_ref="delegation-policy:decision-live-check",
        delegation_policy_version=1,
        delegation_policy_hash="0" * 64,
        compiled_authorization_digest="sha256:" + "0" * 64,
        revocation_epoch=0,
        allowed_models=(DECISION_MODEL,),
        provider_allowlist=(DECISION_PROVIDER,),
    )


def _request(request_id: str, questions: tuple[DecisionQuestion, ...]) -> DecisionRequest:
    privacy = PrivacyDecision(
        decision_id=f"pd:{request_id}",
        request_id=request_id,
        purpose="eval",
        data_class="public",
        allowed_provider_transfer=True,
        redaction_profile="none",
        trace_policy="eval_trace",
        legal_basis="legitimate_interest",
        consent_refs=(),
        policy_version=_POLICY,
        data_classification_row_id="DCM-000",
        data_classification_policy_ref="dc1",
    )
    model_request = ModelRequest(
        request_id=request_id,
        identity=_identity(),
        purpose="eval",
        data_class="public",
        pii_categories=(),
        consent_refs=(),
        legal_basis="legitimate_interest",
        redaction_profile="none",
        trace_policy="eval_trace",
        eval_sampling_policy="none",
        retention_class="short",
        provider_allowlist=(DECISION_PROVIDER,),
        model_policy_version=_POLICY,
        prompt_ref="prompt:decision-live-check",
        raw_payload={"messages": [{"role": "user", "content": SYNTHETIC_TEXT}]},
        model_route="decision",
        privacy_decision=privacy,
    )
    return DecisionRequest(model_request=model_request, questions=DecisionQuestionSet(questions))


def _dry_run_client() -> Any:
    """네트워크 없이 실제 SDK 직렬화를 거치는 합성 서버."""
    import httpx2
    import openai

    def handler(request: Any) -> Any:
        body = json.loads(request.content)
        answers: list[dict[str, Any]] = []
        for q in body["questions"]:
            if q["type"] == "predicate":
                answers.append({"type": "predicate", "name": q["name"], "probability": 0.95})
            elif q["type"] == "choice":
                first = q["choices"][0]["value"]
                answers.append(
                    {
                        "type": "choice",
                        "name": q["name"],
                        "choice": first,
                        "confidence": 0.9,
                        "probabilities": [{"value": first, "probability": 0.9}],
                    }
                )
            else:
                top = len(q["levels"]) - 1
                answers.append(
                    {
                        "type": "score",
                        "name": q["name"],
                        "score": top - 0.2,
                        "confidence": 0.8,
                        "probabilities": [
                            {"value": top, "label": q["levels"][top]["label"], "probability": 0.8}
                        ],
                    }
                )
        usage = {
            "input_tokens": 180,
            "input_tokens_details": {"cache_write_tokens": 0, "cached_tokens": 0},
            "output_tokens": 14,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 194,
        }
        return httpx2.Response(
            200, json={"answers": answers, "model": DECISION_MODEL, "usage": usage}
        )

    return openai.OpenAI(
        api_key="dry-run-key",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def _describe(answer: Any) -> str:
    if isinstance(answer, PredicateAnswer):
        return f"predicate {answer.name} probability={answer.probability:.3f}"
    if isinstance(answer, ChoiceAnswer):
        return f"choice {answer.name} choice={answer.choice!r} confidence={answer.confidence:.3f}"
    if isinstance(answer, ScoreAnswer):
        return f"score {answer.name} score={answer.score:.3f} confidence={answer.confidence:.3f}"
    return f"refusal {answer.name}"


def main(
    argv: list[str] | None = None,
    *,
    load_env: Callable[[], Any] = load_local_env,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--split", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if is_prod(os.environ):
        print("refused: APP_ENV=prod")
        return 2
    load_env()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not args.dry_run and not key:
        print("closed: OPENAI_API_KEY is not set")
        return 2

    from src.infrastructure.model.decision_provider import make_openai_decision_provider

    client = _dry_run_client() if args.dry_run else None
    provider = make_openai_decision_provider(
        api_key="dry-run-key" if args.dry_run else key, client=client
    )
    ledger = InMemoryModelBudgetLedger()
    gateway = DecisionModelGateway(provider=provider, budget_ledger=ledger)
    policy = _policy()
    budget = TokenBudget(max_input_tokens=8_000, max_output_tokens=1_000, max_cost_krw=50)

    groups = [(q,) for q in _questions()] if args.split else [_questions()]
    print(f"mode={'dry-run (no network)' if args.dry_run else 'live'} requests={len(groups)}")
    ok = True
    total_in = total_cost = 0
    for index, group in enumerate(groups):
        request = _request(f"{_REQUEST_PREFIX}-{index}", group)
        started = time.monotonic()
        result = gateway.decide(request, policy, budget)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        print(
            f"request={index} status={result.status} elapsed_ms={elapsed_ms}"
            + (f" reason={result.reason}" if result.reason else "")
        )
        for answer in result.answers:
            print("  " + _describe(answer))
        if result.answered and not result.refused_names:
            usage = result.usage
            total_in += usage["input_tokens"]
            total_cost += usage["estimated_cost_krw"]
            print(
                f"  usage input_tokens={usage['input_tokens']}"
                f" output_tokens={usage['output_tokens']}"
                f" cost_krw={usage['estimated_cost_krw']}"
                f" provenance={usage['usage_provenance']}"
            )
        else:
            ok = False
    settled = sum(1 for r in ledger._records.values() if r.usage is not None)  # noqa: SLF001
    events = [e["event"] for e in gateway.audit]
    print(f"ledger_records={len(ledger._records)} settled={settled}")  # noqa: SLF001
    print(f"audit_events={len(events)} {sorted(set(events))}")
    print(f"total_input_tokens={total_in} total_cost_krw={total_cost}")
    ok = ok and settled == len(groups) == len(events)
    print("RESULT=" + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
