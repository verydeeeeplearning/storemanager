"""P71-F025: 마진 설명은 이번 run의 도구 결과와 대조된 뒤에만 점주에게 나간다."""

import ast
import inspect
import json
from types import SimpleNamespace
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.services.margin_explanation import render_margin_claim_text
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_runner import ManagerAgentGraphRunner, _final_answer
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_margin_grounding import (
    withheld_margin_notice,
    withheld_margin_response,
)
from src.infrastructure.agents.tools.manager_operational_answer import (
    build_manager_operational_answer_tool,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

REF = "margin-day:2026-10-09"
MARGIN = render_margin_claim_text("direct_cost_margin_krw", 132000)
RATE = render_margin_claim_text("direct_cost_margin_rate", 0.733333)


def _projection(coverage: str = "complete") -> dict[str, Any]:
    return {
        "schema_version": "manager-work-context.v1",
        "feature_id": "F05",
        "coverage": coverage,
        "data": {
            "business_date": "2026-10-09",
            "total_sales_krw": 180000,
            "total_direct_ingredient_cost_krw": 48000,
            "direct_cost_margin_rate": 0.733333,
            "forbidden_claims": ["operating_profit", "settlement_complete", "cash_reconciled"],
        },
        "missing_inputs": [],
    }


def _evidence_tool(projection: dict[str, Any]) -> StructuredTool:
    return StructuredTool.from_function(
        func=lambda business_date: json.dumps(projection, ensure_ascii=False),
        name="manager_margin_evidence",
        description="마진 근거 조회",
    )


def _claim(key: str, value: Any, ref: str = REF) -> dict[str, Any]:
    return {"claim_key": key, "value": value, "evidence_ref": ref}


class _Rig:
    def __init__(self, *, operational: bool = False, projection: dict[str, Any] | None = None):
        self.ctx = make_run_context(
            capability="mgr01",
            store_id="store-001",
            auth_type="platform_service_account",
            actor_role="platform_service_account",
            caller_actor_id="human-owner",
            authority_context={
                "manager_stage": "agent",
                "acting_for_actor_id": "human-owner",
                "acting_for_role": "owner",
            },
            allowed_tools={"manager_answer": TOOL_SPECS["manager_answer"].action_risk_tier.value},
        )
        self.saved: list[tuple[str, str]] = []
        if operational:
            sink = SimpleNamespace(
                publish_final=lambda ctx, text, key: self.saved.append((key, text)) or "output-ref"
            )
            self.answer = build_manager_operational_answer_tool(sink, context=self.ctx)
        else:
            sink = SimpleNamespace(
                publish_answer=lambda ctx, text, key: self.saved.append((key, text)) or "result-id"
            )
            self.answer = build_manager_answer_tool(sink, context=self.ctx)
        self.gateway = StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
        self.projection = projection if projection is not None else _projection()

    def run(self, *answers: dict[str, Any], read_first: bool = True) -> list[Any]:
        responses = []
        if read_first:
            responses.append(
                tool_call_message(
                    "manager_margin_evidence", {"business_date": "2026-10-09"}, "read-1"
                )
            )
        for index, arguments in enumerate(answers):
            responses.append(tool_call_message("manager_answer", arguments, f"answer-{index}"))
        responses.append(final_message("처리했습니다."))
        graph = create_agent(
            model=ScriptedChatModel(responses=responses, calls=[]),
            tools=[_evidence_tool(self.projection), self.answer],
            middleware=[ManagerServiceToolMiddleware(ctx=self.ctx, gateway=self.gateway)],
            context_schema=StoreOsContext,
        )
        result = graph.invoke(
            {"messages": [{"role": "user", "content": "어제 마진이 왜 이래?"}]},
            context=StoreOsContext(StoreId("store-001")),
        )
        return list(result["messages"])

    def verdicts(self, messages: list[Any]) -> list[dict[str, Any]]:
        return [
            json.loads(m.content)
            for m in messages
            if isinstance(m, ToolMessage) and m.name == "manager_answer"
        ]


@pytest.mark.parametrize("operational", [False, True])
def test_claims_equal_to_the_run_evidence_publish_the_answer(operational: bool) -> None:
    rig = _Rig(operational=operational)
    text = f"어제 마진을 확인했습니다. {MARGIN} {RATE}"

    messages = rig.run(
        {
            "text": text,
            "margin_claims": [
                _claim("direct_cost_margin_krw", 132000),
                _claim("direct_cost_margin_rate", 0.733333),
            ],
        }
    )

    assert rig.saved == [("answer-0", text)]
    assert rig.verdicts(messages)[0]["status"] in {"published", "recorded"}


@pytest.mark.parametrize("operational", [False, True])
def test_a_number_that_differs_from_the_evidence_is_withheld_with_a_reason_code(
    operational: bool,
) -> None:
    rig = _Rig(operational=operational)
    wrong = render_margin_claim_text("direct_cost_margin_krw", 150000)

    messages = rig.run({"text": wrong, "margin_claims": [_claim("direct_cost_margin_krw", 150000)]})

    assert rig.saved == []
    verdict = rig.verdicts(messages)[0]
    assert verdict["status"] == "withheld"
    assert verdict["reason_codes"] == ["numeric_mismatch"]
    assert "150000" not in json.dumps(verdict)


@pytest.mark.parametrize(
    "claim_key", ["operating_profit", "settlement_complete", "cash_reconciled", "cause_confirmed"]
)
def test_forbidden_profit_settlement_or_causal_claims_never_publish(claim_key: str) -> None:
    rig = _Rig()

    messages = rig.run(
        {
            "text": "단가 상승이 원인으로 확정됐고 영업이익은 132000원입니다.",
            "margin_claims": [_claim(claim_key, 132000)],
        }
    )

    assert rig.saved == []
    assert rig.verdicts(messages)[0]["reason_codes"] == ["claim_outside_vocabulary"]


def test_claims_without_a_margin_read_in_this_run_are_withheld() -> None:
    rig = _Rig()

    messages = rig.run(
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]},
        read_first=False,
    )

    assert rig.saved == []
    assert rig.verdicts(messages)[0]["reason_codes"] == ["unknown_evidence"]


def test_partial_or_stale_evidence_withholds_even_a_matching_number() -> None:
    for coverage, code in (("partial", "incomplete_evidence"), ("stale", "stale_evidence")):
        rig = _Rig(projection=_projection(coverage))
        messages = rig.run(
            {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]}
        )
        assert rig.saved == []
        assert code in rig.verdicts(messages)[0]["reason_codes"]


def test_a_withheld_answer_can_be_corrected_in_the_same_run() -> None:
    rig = _Rig()
    wrong = render_margin_claim_text("direct_cost_margin_krw", 150000)

    messages = rig.run(
        {"text": wrong, "margin_claims": [_claim("direct_cost_margin_krw", 150000)]},
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]},
    )

    assert rig.saved == [("answer-1", MARGIN)]
    assert [v["status"] for v in rig.verdicts(messages)] == ["withheld", "published"]


def test_a_missing_claim_sentence_returns_the_exact_sentence_to_quote() -> None:
    rig = _Rig()

    messages = rig.run(
        {
            "text": "마진은 대략 13만원입니다.",
            "margin_claims": [_claim("direct_cost_margin_krw", 132000)],
        }
    )

    verdict = rig.verdicts(messages)[0]
    assert rig.saved == []
    assert verdict["reason_codes"] == ["claim_text_not_in_answer"]
    assert verdict["required_sentences"] == [MARGIN]


def test_an_answer_without_margin_claims_keeps_its_previous_behavior() -> None:
    rig = _Rig()

    rig.run({"text": "자료가 부족해 계산하지 않았습니다."}, read_first=False)

    assert rig.saved == [("answer-0", "자료가 부족해 계산하지 않았습니다.")]


def test_an_explicit_null_claim_list_is_omitted_before_the_policy_schema() -> None:
    rig = _Rig()

    rig.run({"text": "확인했습니다.", "margin_claims": None}, read_first=False)

    assert rig.saved == [("answer-0", "확인했습니다.")]


def test_the_answer_schema_exposes_text_and_optional_margin_claims_only() -> None:
    rig = _Rig()
    schema = rig.answer.tool_call_schema.model_json_schema()

    assert set(schema["properties"]) == {"text", "margin_claims"}
    assert schema["required"] == ["text"]


def test_a_withheld_final_state_replaces_the_free_final_text_with_a_fixed_notice() -> None:
    rig = _Rig()
    wrong = render_margin_claim_text("direct_cost_margin_krw", 150000)
    messages = rig.run({"text": wrong, "margin_claims": [_claim("direct_cost_margin_krw", 150000)]})
    invented = AIMessage(content="마진은 150000원이고 단가 상승이 원인입니다.")
    snapshot = SimpleNamespace(values={"messages": [*messages[:-1], invented]})

    notice = withheld_margin_notice(snapshot.values["messages"])
    final = _final_answer(snapshot)

    assert notice is not None and final == notice
    assert "150000" not in final
    assert "numeric_mismatch" in final


def test_a_corrected_answer_leaves_the_final_text_unchanged() -> None:
    rig = _Rig()
    wrong = render_margin_claim_text("direct_cost_margin_krw", 150000)
    messages = rig.run(
        {"text": wrong, "margin_claims": [_claim("direct_cost_margin_krw", 150000)]},
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]},
    )
    snapshot = SimpleNamespace(values={"messages": messages})

    assert withheld_margin_notice(messages) is None
    assert _final_answer(snapshot) == "처리했습니다."


# --- RM-05: 도구 답변과 runner 종료 답변은 같은 검증 경계를 지난다 -------------------------------

INVENTED = "마진은 150000원이고 단가 상승이 원인입니다."


def _read_message(projection: dict[str, Any] | None = None) -> ToolMessage:
    return ToolMessage(
        content=json.dumps(projection or _projection(), ensure_ascii=False),
        name="manager_margin_evidence",
        tool_call_id="read-1",
    )


def _terminal(*messages: Any) -> SimpleNamespace:
    return SimpleNamespace(values={"messages": list(messages)})


@pytest.mark.parametrize("operational", [False, True])
def test_an_answer_without_claims_after_a_margin_read_is_withheld(operational: bool) -> None:
    rig = _Rig(operational=operational)

    messages = rig.run({"text": INVENTED})

    assert rig.saved == []
    verdict = rig.verdicts(messages)[0]
    assert verdict["status"] == "withheld"
    assert verdict["reason_codes"] == ["no_claims"]
    assert "150000" not in json.dumps(verdict)


def test_declaring_the_claims_after_a_claimless_withhold_publishes_in_the_same_run() -> None:
    rig = _Rig()

    messages = rig.run(
        {"text": INVENTED},
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]},
    )

    assert rig.saved == [("answer-1", MARGIN)]
    assert [v["status"] for v in rig.verdicts(messages)] == ["withheld", "published"]


def test_a_terminal_free_answer_after_a_margin_read_becomes_the_fixed_notice() -> None:
    snapshot = _terminal(_read_message(), AIMessage(content=INVENTED))

    final = _final_answer(snapshot)

    assert final is not None and "150000" not in final and "no_claims" in final


def test_a_terminal_free_answer_without_any_margin_read_is_kept() -> None:
    text = "자료가 부족해 계산하지 않았습니다."

    assert _final_answer(_terminal(AIMessage(content=text))) == text


def test_a_failed_margin_read_leaves_no_evidence_to_verify_against() -> None:
    failed = ToolMessage(
        content="조회 실패", name="manager_margin_evidence", tool_call_id="read-1", status="error"
    )

    assert _final_answer(_terminal(failed, AIMessage(content=INVENTED))) == INVENTED


def _margin_runner(published: list[tuple[str, str]]) -> tuple[Any, Any, Any]:
    tenant, run, store = (
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222",
        "33333333-3333-4333-8333-333333333333",
    )
    context = make_run_context(
        capability="mgr01",
        tenant_id=tenant,
        store_id=store,
        run_id=run,
        lease_owner="graph-worker",
        run_version=0,
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_margin_evidence", {"business_date": "2026-10-09"}, "read-1"),
            final_message(INVENTED),
        ],
        calls=[],
    )

    def factory(_context: Any, guard: Any) -> Any:
        return create_agent(
            model=model,
            tools=[_evidence_tool(_projection())],
            middleware=[RunAuthorityMiddleware(assert_runnable=guard)],
            checkpointer=InMemorySaver(),
        )

    runner = ManagerAgentGraphRunner(
        graph_factory=factory,
        resolve_context=lambda _claimed, _scope: context,
        runtime_context_for=lambda _context: StoreOsContext(StoreId(store)),
        wakeups=SimpleNamespace(
            assert_current=lambda _context: None, load_input=lambda _context: "어제 마진이 왜 이래?"
        ),
        messages=SimpleNamespace(
            assert_run_lease=lambda _context: None,
            published_answer=lambda _context: published[0][0] if published else None,
            publish_answer=lambda _context, text, call_id: (
                published.append((text, call_id)) or "result-id"
            ),
        ),
        deadline_monotonic=lambda: 900.0,
        now_monotonic=lambda: 0.0,
    )
    return (
        runner,
        ClaimedRun(run, 0, "running", lease_owner="graph-worker"),
        SimpleNamespace(tenant_id=tenant),
    )


def test_the_runner_never_publishes_an_unverified_terminal_margin_answer() -> None:
    published: list[tuple[str, str]] = []
    runner, claimed, scope = _margin_runner(published)

    outcome = runner(claimed, scope)

    assert outcome.done and outcome.termination_reason == "completed"
    assert len(published) == 1 and published[0][1] == "final-answer"
    assert "150000" not in published[0][0] and "no_claims" in published[0][0]


def _published_text_sources(module: Any, sink: str) -> set[str]:
    """`<sink>(context, <text>, ...)` 호출이 게시 본문으로 쓰는 식별자 이름 집합."""

    names: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(module))):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == sink:
            text = node.args[1]
            names.add(text.id if isinstance(text, ast.Name) else ast.dump(text))
    return names


def test_both_runners_publish_only_the_gated_terminal_answer() -> None:
    from src.infrastructure.agents import manager_operational_runner, manager_runner

    assert _published_text_sources(manager_runner, "publish_answer") == {"answer"}
    assert _published_text_sources(manager_operational_runner, "publish_final") == {"text"}
    for module, name in ((manager_runner, "answer"), (manager_operational_runner, "text")):
        assignments = [
            node
            for node in ast.walk(ast.parse(inspect.getsource(module)))
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
        ]
        assert assignments and all(
            isinstance(a.value, ast.Call) and getattr(a.value.func, "id", None) == "_final_answer"
            for a in assignments
        )


# --- 실제 모델 trace가 보여 준 결함: 모델은 허용된 claim_key 목록을 알 수 없었다 -----------------


def _vocabulary() -> list[str]:
    from src.domain.services.margin_explanation import MARGIN_CLAIM_KEYS

    return list(MARGIN_CLAIM_KEYS)


@pytest.mark.parametrize("operational", [False, True])
def test_the_answer_tool_description_lists_every_allowed_claim_key(operational: bool) -> None:
    description = _Rig(operational=operational).answer.description

    assert all(key in description for key in _vocabulary())


@pytest.mark.parametrize("claim_key", ["margin_rate", "direct_margin_rate", "operating_profit"])
def test_a_claim_outside_the_vocabulary_is_withheld_with_the_allowed_keys(claim_key: str) -> None:
    rig = _Rig()

    messages = rig.run({"text": INVENTED, "margin_claims": [_claim(claim_key, 0.7)]})

    verdict = rig.verdicts(messages)[0]
    assert verdict["reason_codes"] == ["claim_outside_vocabulary"]
    assert verdict["allowed_claim_keys"] == _vocabulary()


def test_a_claimless_withhold_also_returns_the_allowed_keys() -> None:
    rig = _Rig()

    messages = rig.run({"text": INVENTED})

    assert rig.verdicts(messages)[0]["allowed_claim_keys"] == _vocabulary()


def test_a_withhold_for_another_reason_does_not_repeat_the_vocabulary() -> None:
    rig = _Rig()

    messages = rig.run({"text": INVENTED, "margin_claims": [_claim("direct_cost_margin_krw", 1)]})

    assert "allowed_claim_keys" not in rig.verdicts(messages)[0]


# --- 자료 상태가 원인인 보류는 답변을 고쳐도 풀리지 않는다: 반복 시도를 멈추게 한다 -----------


@pytest.mark.parametrize(
    ("coverage", "blocker"), [("stale", "stale_evidence"), ("partial", "incomplete_evidence")]
)
def test_a_withhold_caused_by_the_evidence_state_tells_the_model_to_stop(
    coverage: str, blocker: str
) -> None:
    rig = _Rig(projection=_projection(coverage))

    messages = rig.run(
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]}
    )

    verdict = rig.verdicts(messages)[0]
    assert verdict["retryable"] is False
    assert verdict["evidence_blockers"] == [blocker]
    assert "다시 저장하지 말고" in verdict["next_step"]


@pytest.mark.parametrize(
    ("coverage", "blocker"), [("stale", "stale_evidence"), ("partial", "incomplete_evidence")]
)
def test_a_claimless_answer_over_unusable_evidence_is_already_non_retryable(
    coverage: str, blocker: str
) -> None:
    rig = _Rig(projection=_projection(coverage))

    messages = rig.run({"text": INVENTED})

    verdict = rig.verdicts(messages)[0]
    assert verdict["reason_codes"] == ["no_claims"]
    assert verdict["retryable"] is False
    assert verdict["evidence_blockers"] == [blocker]


def test_a_fixable_withhold_stays_retryable_and_names_no_blocker() -> None:
    rig = _Rig()

    messages = rig.run({"text": INVENTED, "margin_claims": [_claim("margin_rate", 0.7)]})

    verdict = rig.verdicts(messages)[0]
    assert verdict["retryable"] is True
    assert "evidence_blockers" not in verdict and "next_step" not in verdict


def test_one_usable_day_keeps_a_claimless_withhold_retryable() -> None:
    other_day = _projection()
    other_day["data"]["business_date"] = "2026-10-08"
    state = {"messages": [_read_message(_projection("stale")), _read_message(other_day)]}

    verdict = json.loads(withheld_margin_response(state, INVENTED, None) or "{}")

    assert verdict["retryable"] is True and "evidence_blockers" not in verdict


def test_the_fixed_notice_explains_a_stale_reason_in_plain_korean() -> None:
    snapshot = _terminal(_read_message(_projection("stale")), AIMessage(content=INVENTED))

    final = _final_answer(snapshot)

    assert final is not None
    assert "최신이 아니어서 수치를 확정할 수 없습니다" in final
    assert "자료를 갱신한 뒤 다시 물어봐 주세요" in final
    assert "stale_evidence" in final and "150000" not in final


def test_the_fixed_notice_after_a_withheld_attempt_carries_the_blocker_sentence() -> None:
    rig = _Rig(projection=_projection("stale"))
    messages = rig.run(
        {"text": MARGIN, "margin_claims": [_claim("direct_cost_margin_krw", 132000)]}
    )

    notice = withheld_margin_notice(messages)

    assert notice is not None and "최신이 아니어서" in notice and "stale_evidence" in notice


@pytest.mark.parametrize(
    ("code", "sentence"),
    [
        ("no_claims", "선언된 수치가 없습니다"),
        ("claim_outside_vocabulary", "허용되지 않은 항목"),
        ("claim_text_not_in_answer", "근거 문장이 답변에 들어 있지 않습니다"),
        ("numeric_mismatch", "조회 결과와 다릅니다"),
        ("incomplete_evidence", "빠진 입력이 있어"),
    ],
)
def test_each_common_reason_code_has_its_own_plain_sentence(code: str, sentence: str) -> None:
    body = {"status": "withheld", "reason_codes": [code]}
    message = ToolMessage(content=json.dumps(body), name="manager_answer", tool_call_id="answer-1")

    notice = withheld_margin_notice([message])

    assert notice is not None and sentence in notice and code in notice


def test_an_unknown_reason_code_falls_back_to_the_generic_sentence() -> None:
    body = {"status": "withheld", "reason_codes": ["something_new"]}
    message = ToolMessage(content=json.dumps(body), name="manager_answer", tool_call_id="a-1")

    notice = withheld_margin_notice([message])

    assert notice is not None and "근거와 대조하지 못했습니다" in notice


def test_a_blocker_notice_leaves_out_the_sentences_about_the_failed_attempt() -> None:
    body = {
        "status": "withheld",
        "reason_codes": ["claim_text_not_in_answer", "stale_evidence"],
        "evidence_blockers": ["stale_evidence"],
    }
    message = ToolMessage(content=json.dumps(body), name="manager_answer", tool_call_id="a-1")

    notice = withheld_margin_notice([message])

    assert notice is not None
    assert "최신이 아니어서" in notice and "근거 문장이 답변에 들어 있지 않습니다" not in notice
    assert "claim_text_not_in_answer, stale_evidence" in notice
