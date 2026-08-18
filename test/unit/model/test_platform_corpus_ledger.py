"""전역 코퍼스 인입 원장 — **면제가 아니라 다른 계량기** (결정 ⓑ, 2026-08-18).

## 🔴 무엇이 막혀 있었나

법령 코퍼스를 임베딩하려면 게이트웨이를 지나야 하고, 게이트웨이는 예산 예약을 요구하고,
`PostgresModelBudgetLedger.reserve` 는 `graph_runs` 행을 `FOR UPDATE` 로 잡으며 **살아 있는
리스**를 요구한다. 그 행은 테넌트와 capability 를 요구하고, capability 는 `F01~F10` 제품
기능을 요구한다. **법령은 어느 매장 것도 아니다.**

즉 빠진 것은 값 하나가 아니라, 회계·권한 모델에 **"플랫폼 자신"이라는 주체가 없다**는 것이다.

## 🔒 ⓑ 를 고른 이유, 그리고 "면제" 가 아닌 이유

ⓐ(플랫폼 소유 테넌트 행)는 `tenants` 를 읽는 모든 곳(RLS·과금·리포팅)이 *"이건 진짜
고객인가"* 를 새로 묻게 만든다 — 한 행이 두 가지를 뜻하게 되는, 이 레포가 이미 겪은 실패
모양이다. 그리고 이미 내려진 인입 비용 정책이 *"상한 = runaway backstop 만"* 이다.

그래서 **run 범위 예약만** 면제하고 나머지는 유지한다:

| 유지 | 면제 |
|---|---|
| privacy 판정 · redaction · provider allowlist | `graph_runs` 기반 **run 범위** 예약 |
| 감사 기록(모델 호출 audit) | |
| **지출 상한**(runaway backstop) | |

⚠️ **가장 위험한 실패는 이 원장이 일반 경로로 새는 것**이다. 그래서 목적·경로·상한 셋을
동시에 요구하고, 하나라도 어긋나면 거부한다.
"""

from __future__ import annotations

from src.domain.interfaces.ports import ModelRequest, PolicySnapshot, TokenBudget
from src.infrastructure.model.budget_ledger import PlatformCorpusBudgetLedger
from test.builders import make_identity, make_model_request, make_model_usage, make_policy

_PROVIDER = "openai"
_EMBEDDING_MODEL = "text-embedding-3-small"
_CAPS = {"max_input_tokens": 100_000, "max_output_tokens": 100_000, "max_cost_krw": 100_000}
_BUDGET = TokenBudget(max_input_tokens=100_000, max_output_tokens=100_000, max_cost_krw=100_000)


def _policy() -> PolicySnapshot:
    """🔒 임베딩 예약은 **동결된 임베딩 경로**를 요구한다.

    provider 가 요청·정책 allowlist 양쪽에 있어야 하고 `identity.model_name` 이
    `allowed_models` 에 있어야 한다 — 실 `make_gateway_embedder` 가 만드는 모양과 같다
    (`provider_allowlist=(embedding_provider,)`). 원장이 거부하면 대개 픽스처가 틀린 것이다.
    """
    return make_policy(
        budget_caps=_CAPS,
        provider_allowlist=(_PROVIDER,),
        allowed_models=(_EMBEDDING_MODEL,),
        embedding_provider=_PROVIDER,
        embedding_model=_EMBEDDING_MODEL,
    )


def _request(
    *, purpose: str = "okf_ingest", route: str = "embedding", request_id: str = "mr-1"
) -> ModelRequest:
    return make_model_request(
        purpose=purpose,
        model_route=route,
        request_id=request_id,
        provider_allowlist=(_PROVIDER,),
        identity=make_identity(model_name=_EMBEDDING_MODEL),
    )


def _usage(tokens: int = 1000):
    """가격표가 계산한 비용을 그대로 쓴다 — 손으로 적으면 원장이 정당하게 거부한다."""
    return make_model_usage(model_name=_EMBEDDING_MODEL, input_tokens=tokens, output_tokens=0)


def _reserve(ledger, request, policy, *, cost: int = 10):
    return ledger.reserve(
        request,
        policy,
        _BUDGET,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=cost,
        reserved_output_tokens=0,
        reserved_cost_krw=cost,
    )


def test_the_global_corpus_can_finally_embed_without_a_run() -> None:
    """🚨 **정본 RED** — 이것이 두 달 가까이 막혀 있던 바로 그 호출이다.

    `PostgresModelBudgetLedger` 였다면 `graph_runs` 행이 없어 여기서 죽는다.
    """
    ledger = PlatformCorpusBudgetLedger(ceiling_krw=1_000)

    assert _reserve(ledger, _request(), _policy()).allowed


def test_a_different_purpose_cannot_borrow_this_ledger() -> None:
    """🔒 **가장 위험한 실패는 이 원장이 일반 경로로 새는 것이다.**

    run 범위 예약을 면제받은 원장이다. 에이전트 호출이 여기로 들어오면 그 순간
    *"예산 없이 모델을 부르지 않는다"* 가 제품 전체에서 무너진다.
    """
    denied = _reserve(
        ledger := PlatformCorpusBudgetLedger(ceiling_krw=1_000),
        _request(purpose="agent_turn"),
        _policy(),
    )
    assert ledger is not None
    assert not denied.allowed
    assert "okf_ingest" in (denied.reason or "")


def test_a_non_embedding_route_cannot_borrow_this_ledger() -> None:
    """같은 목적이라도 **텍스트 생성**은 여기로 오지 않는다 — 인입은 임베딩뿐이다."""
    ledger = PlatformCorpusBudgetLedger(ceiling_krw=1_000)

    denied = _reserve(ledger, _request(route="text"), _policy())
    assert not denied.allowed
    assert "embedding" in (denied.reason or "")


def test_the_ceiling_is_a_real_backstop_not_a_label() -> None:
    """🔒 상한은 **누적**이다. 호출마다 새로 세면 무한히 쓸 수 있다."""
    policy = _policy()
    usage = _usage()
    unit = int(usage["estimated_cost_krw"])
    assert unit > 0, "가격표가 0원을 돌려준다 — 이 테스트가 아무것도 검사하지 못한다"

    ledger = PlatformCorpusBudgetLedger(ceiling_krw=unit * 2)
    for index in range(2):
        assert _reserve(ledger, _request(request_id=f"mr-{index}"), policy, cost=unit).allowed
        ledger.settle(_request(request_id=f"mr-{index}"), usage)

    exhausted = _reserve(ledger, _request(request_id="mr-last"), policy, cost=unit)
    assert not exhausted.allowed
    assert "ceiling" in (exhausted.reason or "").lower()


def test_spend_is_measured_not_invisible() -> None:
    """면제는 예약뿐이고 **측정은 포기하지 않는다** — 얼마 썼는지 물을 수 있어야 한다."""
    ledger = PlatformCorpusBudgetLedger(ceiling_krw=1_000_000)
    usage = _usage()

    assert ledger.spent_krw == 0
    for request_id in ("mr-a", "mr-b"):
        request = _request(request_id=request_id)
        # 🔒 원장 계약상 정산은 **예약 뒤에만** 온다 — 순서를 건너뛰면 정당하게 거부된다.
        assert _reserve(ledger, request, _policy(), cost=int(usage["estimated_cost_krw"])).allowed
        ledger.settle(request, usage)
    assert ledger.spent_krw == 2 * int(usage["estimated_cost_krw"])


def test_a_zero_ceiling_means_closed_not_unlimited() -> None:
    """🔒 0 은 "무제한" 이 아니라 **닫힘**이다.

    설정 실수로 빈 값이 들어왔을 때 무제한이 되면, 그 실수는 청구서에서 처음 드러난다.
    """
    ledger = PlatformCorpusBudgetLedger(ceiling_krw=0)

    assert not _reserve(ledger, _request(), _policy()).allowed


def test_it_satisfies_the_ledger_protocol() -> None:
    """게이트웨이가 받는 계약을 실제로 만족하는가 — 덕 타이핑이라 조립 시점엔 안 터진다."""
    from src.domain.interfaces.ports import ModelBudgetLedger

    assert isinstance(PlatformCorpusBudgetLedger(ceiling_krw=1), ModelBudgetLedger)
