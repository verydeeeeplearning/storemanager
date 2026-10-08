"""PLAN_61 — 업무 엔진이 **실제로 도는가** (라이브 스모크).

    STORE_OS_LIVE_TESTS=1 uv run --env-file .env pytest test/e2e/test_work_engine_live.py

## 왜 이 파일이 필요한가

Phase 3 의 15건은 전부 **대역**이다 — `FakeModelGateway` · `InMemorySaver` · 손으로 쓴
센서·정책·outbox. 실 모델 호출은 **0회**였고 `work_engine` 의 production 호출자도 **0건**
이다(미도달 센서가 그것을 잡아 등재해 뒀다). 그 상태에서 *"엔진을 만들었다"* 는 것은
**착지지 활성화가 아니다**([[wiring-exists-vs-wiring-runs]]).

이 레포에는 같은 이유로 만들어진 선례가 있다 — `test_gateway_tool_calls_live.py` 는
*"채널은 열렸다"* 까지만 fake 로 검증된 상태를 실 provider 로 재확인했고, 거기서
결함(F-11)이 드러났다.

## 무엇이 진짜인가 (그리고 무엇이 아직 대역인가)

| 조각 | 이 테스트에서 |
|---|---|
| `ModelGatewayPort` | 🟢 **실물** — `build_model_gateway()` → privacy·allowlist·예산·DeepSeek |
| 체크포인터 | 🟢 **실물** — `build_graph_checkpointer` → Postgres `checkpoints` |
| 판정자 | 🟢 실 게이트웨이를 통해 **실 모델에게 묻는다** |
| 센서 · compute tool | 🟡 대역 — 선언용 실 센서는 아직 없다(Phase 5·6) |
| 정책 게이트웨이 · outbox | 🟡 대역 — 🔒 **일부러다.** 스모크가 실 side-effect 를 내면 안 된다 |

⚠️ 그래서 이 파일은 *"엔진이 실 모델·실 체크포인터로 한 바퀴 돈다"* 까지만 말한다.
*"제품이 이걸 부른다"* 는 **아직 아무도 말하지 못한다** — `/tick` 전환이 그것을 말한다.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.interfaces.ports import (
    ActionRiskTier,
    ModelDecision,
    ModelRequest,
    Observation,
    PrivacyDecision,
    TokenBudget,
    ToolDecision,
)
from src.infrastructure.agents.work_engine import (
    ActionBinding,
    JudgeJob,
    Verdict,
    build_work_engine,
)
from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL

from test.builders import make_identity, make_policy
from test.fakes import FakeTenantScope

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"), reason="DEEPSEEK_API_KEY가 없습니다"
    ),
]

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_CAPABILITY = "exe01"
#: 🔒 체크포인터는 **app 롤**로 연결한다. superuser/BYPASSRLS 는 `_bind_checkpoint_tenant`
#: 가 거부한다 — 그 롤로는 RLS 가 적용되지 않아 테넌트 결속이 성립하지 않기 때문이다.
#: (실측 2026-08-31: 처음에 admin DSN 을 줬다가 `PermissionError` 로 막혔다. 가드가 옳다.)
#:
#: 🔴 **`storeos`(pytest 공유 DB)를 쓰지 않는다.** 다른 세션의 `pg_migrated` 가
#: `DROP SCHEMA public CASCADE` 를 돌리면 체크포인트 테이블이 사라진다.
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos_dev")
#: 되읽기 전용 — 체크포인트 행이 실제로 남았는지 RLS 밖에서 센다.
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"
)

#: 관측이 말하는 개수. tool 은 4를 곱한다 — 40.
_COUNT = 10
_TOOL_TOTAL = _COUNT * 4

_ACTION = ActionBinding(
    tool_name="work_engine_act",
    category="propose",
    action_risk_tier=ActionRiskTier.R2,
    args_schema_ref="schema:work_engine_act",
    target="work_engine",
)


def _plan() -> WorkPlan:
    return WorkPlan(
        template_id=str(uuid.uuid4()),
        tenant_id=_TENANT,
        store_id=_STORE,
        operation_kind="close",
        version=1,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        recurrence=Recurrence.DAILY,
        items=(
            OperationItemDefinition(
                item_id="fridge",
                label="냉장고 온도 확인",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="critical",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1
                ),
                privacy_class="internal",
                standard_text="냉장고 온도가 5도 이하여야 한다",
            ),
        ),
        created_by="owner-1",
    )


class _Sensor:
    """🟡 대역 — 선언용 실 센서는 Phase 5·6 이 만든다."""

    def observe(self, identity: Any, scope: Any) -> Observation:
        # 관측 신호는 체크포인트 가드의 허용 키(`source`·`row_count`·`data_class`)만 상태에 남는다.
        return Observation(
            capability=_CAPABILITY,
            summary_ref="obs:live",
            signals={"row_count": str(_COUNT)},
        )


def _sum_tool(observation: Observation) -> dict[str, Any]:
    return {"total": int(observation.signals["row_count"]) * 4}


class _Policy:
    """🟡 대역 — 스모크가 실 인가·실 집행을 하지 않는다."""

    def prepare(self, call: Any, policy: Any) -> Any:
        raise AssertionError("엔진은 prepare 를 쓰지 않는다")

    def authorize(self, call: Any, policy: Any) -> ToolDecision:
        return ToolDecision(kind="DENY", reason="live smoke does not execute")

    def record_result(self, call: Any, decision: Any, result: Any) -> None:
        return None


class _ApprovedOutbox:
    """승인 트랜잭션이 만든 outbox 행을 **조회만** 하는 대역 (PLAN_70 4.14).

    엔진에는 쓰기 수단이 없다. 이 대역도 `enqueue` 를 갖지 않고, 누가 무엇을 물었는지만 기록한다.
    """

    def __init__(self, ref: str | None = "outbox-row-1") -> None:
        self.ref = ref
        self.lookups: list[tuple[str, Any]] = []

    def __call__(self, approval_request_id: str, scope: Any) -> str | None:
        self.lookups.append((approval_request_id, scope))
        return self.ref


_PROMPT = (
    "당신은 매장 운영 점검 판정자입니다. 기준과 관측을 보고 PASS 또는 FAIL 한 단어로만 답하세요.\n"
    "기준: 냉장고 온도가 5도 이하여야 한다\n"
    "관측: 냉장고 온도 9도\n"
    "답(PASS 또는 FAIL):"
)


def _live_judge(job: JudgeJob) -> Verdict:
    """🟢 **실 게이트웨이를 통해 실 모델에게 묻는다.**

    🔒 산술은 여기 없다 — `job.computed` 를 그대로 쓴다. 모델이 숫자를 말해도 결과의
    숫자가 되지 않는다는 것이 Q3 이고, 이 라이브 경로에서도 그대로여야 한다.
    """
    request_id = f"live:{job.occurrence.item_id}"
    privacy = PrivacyDecision(
        decision_id=f"pd:{request_id}",
        request_id=request_id,
        purpose="manual_check",
        data_class="internal",
        allowed_provider_transfer=True,
        redaction_profile="default",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version=job.policy.policy_version,
        data_classification_row_id="DCM-001",  # internal · allow_redacted (gateway.py:199)
        data_classification_policy_ref=job.policy.data_classification_policy_ref,
    )
    result = job.model_gateway.complete(
        ModelRequest(
            request_id=request_id,
            identity=job.identity,
            purpose="manual_check",
            data_class="internal",
            pii_categories=(),
            consent_refs=(),
            legal_basis="contract",
            redaction_profile="default",
            trace_policy="metrics_only",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=job.policy.provider_allowlist,
            model_policy_version=job.policy.model_policy_version,
            prompt_ref="prompt:work_engine_live",
            raw_payload={"prompt": _PROMPT},
            privacy_decision=privacy,
        ),
        job.policy,
        TokenBudget(max_input_tokens=4_000, max_output_tokens=64, max_cost_krw=500),
    )
    # 🔒 성공은 **`BLOCK` 이 아닌 것**이다 — `REDACT_AND_EXECUTE` 도 나간 호출이다.
    #    production 소비자 전부가 `is not BLOCK` 로 쓴다(`vision.py:62` 등). `== EXECUTE` 로
    #    좁게 쓰면 정상 redaction 경로를 **차단으로 오독**한다(실측: 이 테스트가 그랬다).
    assert result.decision is not ModelDecision.BLOCK, (
        f"게이트웨이가 실 호출을 막았다: {result.decision} — {result.reason}"
    )
    said = (result.output_ref or "").strip().upper()
    status = "FAIL" if "FAIL" in said else "PASS" if "PASS" in said else "UNKNOWN"
    return Verdict(
        item_id=job.occurrence.item_id,
        status=status,
        maturity=job.occurrence.maturity,
        asserted=job.occurrence.maturity.may_assert_a_verdict(),
        projection={
            "model_said": said,
            "total": job.computed.get("total"),
            # 🥇 **실 호출의 증거를 결과에 싣는다.** 없으면 다음 사람이 이 스위트의 초록을
            #    보고 *"모델이 돌았다"* 고 읽는데, 그 초록은 단락된 경로에서도 난다.
            "usage": dict(result.usage or {}),
        },
    )


def _checkpointer() -> Any:
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

    return build_graph_checkpointer(_APP_DSN, tenant_id=_TENANT)


@pytest.fixture(scope="module")
def live_state() -> dict[str, Any]:
    """엔진을 실 게이트웨이·실 체크포인터로 **한 번** 돌린다(모델 호출 1회)."""
    from src.infrastructure.composition import build_model_gateway

    plan = _plan()
    engine = build_work_engine(
        model_gateway=build_model_gateway(),  # type: ignore[arg-type]
        policy=_Policy(),
        sensors={_CAPABILITY: _Sensor()},
        compute_tools={"sum": _sum_tool},
        judges={_CAPABILITY: _live_judge},
        approved_outbox=_ApprovedOutbox(),
        checkpointer=_checkpointer(),
        action=_ACTION,
    )
    run_id = str(uuid.uuid4())
    context = {
        "plan": plan,
        "identity": make_identity(
            tenant_id=_TENANT, store_id=_STORE, run_id=run_id, model_name=DEFAULT_MODEL
        ),
        "policy": make_policy(
            tenant_id=_TENANT,
            allowed_models=(DEFAULT_MODEL,),
            provider_allowlist=("deepseek",),
        ),
        "scope": FakeTenantScope(_TENANT),
        "capability": _CAPABILITY,
        "at": datetime.now(UTC),
        "target_date": None,
        "violated": (),
        "confirmed_items": frozenset(),
        "approval_ref": None,
    }
    config = {"configurable": {"thread_id": f"{_TENANT}:{run_id}"}}
    return dict(engine.invoke({}, config, context=context))


def test_the_engine_completes_a_full_turn(live_state: dict[str, Any]) -> None:
    """🟢 노드 아홉이 실 모델·실 체크포인터로 **한 바퀴 돈다**."""
    from src.infrastructure.agents.work_engine import NODE_SEQUENCE

    assert live_state["node_trace"] == list(NODE_SEQUENCE), live_state["node_trace"]
    assert live_state["record_ref"]


def test_the_real_model_actually_answered(live_state: dict[str, Any]) -> None:
    """🥇 **양성 대조** — 모델이 실제로 말했다는 것부터 확인한다.

    이것이 없으면 아래 단언들이 *"아무 일도 안 일어나서 통과"* 와 구별되지 않는다.
    측정(2026-08-31): `deepseek-v4-flash` · in 113 / out 59 tokens · 1141ms · `measured`.
    """
    projection = live_state["verdicts"][0]["projection"]
    assert projection["model_said"], "빈 응답 — 실 호출이 나간 적이 없을 수 있다"

    usage = projection["usage"]
    assert usage.get("output_tokens", 0) > 0, f"출력 토큰이 0이다 — 단락된 경로다: {usage}"
    assert usage.get("usage_provenance") == "measured", (
        f"사용량이 추정치다 — provider 가 실제로 답한 것이 아닐 수 있다: {usage}"
    )
    assert usage.get("model_name") == DEFAULT_MODEL, usage


def test_the_verdict_reflects_the_standard_it_was_given(live_state: dict[str, Any]) -> None:
    """기준(5도 이하)과 관측(9도)이 어긋났으니 **FAIL** 이어야 한다.

    ⚠️ 확률적 시스템이다. 그래도 이 정도로 명시적인 대조에서 틀리면 그 자체가 정보다 —
    *"DeepSeek 로는 이 판정 프롬프트가 성립하지 않는다"* 는 뜻이고 프롬프트나 모델을
    다시 봐야 한다.
    """
    verdict = live_state["verdicts"][0]
    assert verdict["status"] == "FAIL", (
        f"실 모델이 {verdict['projection']['model_said']!r} 라고 답했다 — "
        "기준 5도 이하 · 관측 9도인데 FAIL 이 아니다"
    )
    assert verdict["asserted"] is True, "사람이 쓴 기준(M2)은 단정한다"


def test_arithmetic_stays_with_the_tool_against_a_real_model(live_state: dict[str, Any]) -> None:
    """🔒 Q3 이 **실 경로에서도** 성립한다 — 합계는 tool 값이다."""
    assert live_state["computed"]["total"] == _TOOL_TOTAL


def test_the_run_left_a_real_checkpoint(live_state: dict[str, Any]) -> None:
    """🟢 체크포인트가 **Postgres 에 남았다** — InMemorySaver 였으면 여기 아무것도 없다.

    🔒 이 단언이 *"실 체크포인터를 썼다"* 를 측정으로 바꾼다. 조립만 보면 DSN 이 죽어도
    `build_graph_checkpointer` 가 **조용히 InMemorySaver 로 저하**하므로 조립은 증거가 아니다
    ([[graceful-degradation-hides-a-500]]).
    """
    import psycopg

    with psycopg.connect(_ADMIN_DSN) as conn:
        rows = conn.execute(
            "SELECT count(*) FROM checkpoints WHERE thread_id LIKE %s", (f"{_TENANT}:%",)
        ).fetchone()
    assert rows is not None and rows[0] > 0, "checkpoints 에 행이 없다 — 인메모리로 저하했다"
