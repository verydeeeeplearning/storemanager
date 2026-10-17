"""Actual choice adapter counts semantic selections after current-source preflight."""

from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from src.domain.entities.manager_agent_action_choice import MANAGER_BUSINESS_TOOL_NAMES
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from test.builders import make_policy, make_run_context
from test.unit.domain.test_manager_agent_operational_input import NOW, access
from test.unit.infrastructure.test_manager_agent_followups import Adapter


class ChoiceCursor:
    def __init__(self, owner):
        self.owner, self.sql, self.params = owner, "", ()

    def execute(self, sql, params=()):
        self.sql, self.params = sql, params
        if sql.startswith("INSERT INTO agent_manager_action_choices"):
            names = sql.split("(", 1)[1].split(")", 1)[0].split(",")
            row = dict(zip(names, params, strict=True))
            row["signature"] = row["signature"].obj
            self.owner.rows.append(row)
        return self

    def fetchone(self):
        if "clock_timestamp() AS now" in self.sql:
            return {"now": self.owner.clock}
        if "SELECT * FROM agent_manager_action_choices" in self.sql:
            tenant, run, selection, call = self.params
            return next(
                (
                    r
                    for r in self.owner.rows
                    if (r["tenant_id"], r["run_id"], r["selection_id"], r["tool_call_id"])
                    == (tenant, run, selection, call)
                ),
                None,
            )
        raise AssertionError(self.sql)

    def fetchall(self):
        assert "SELECT signature_hash" in self.sql
        tenant, case, limit = self.params
        return [
            r
            for r in reversed(self.owner.rows)
            if r["tenant_id"] == tenant
            and r["case_id"] == case
            and r["expires_at"] > self.owner.clock
        ][:limit]


class Followups(Adapter):
    def __init__(self):
        super().__init__()
        self.rows, self.handovers = [], []
        self.clock = NOW
        self.live, self.preflight_failure = True, None
        self.source = replace(
            self.source,
            current_case=replace(self.source.current_case, lifecycle=CaseLifecycle.DETECTED),
        )
        self.observation.update(feature_id=self.source.feature_id)

    @contextmanager
    def _command(self, context, case_id):
        if not self.live:
            raise PermissionDenied("current source/authority/lease denied")
        before = len(self.rows)
        try:
            yield ChoiceCursor(self), access(self.source), self.source
        except Exception:
            del self.rows[before:]
            raise

    def preflight_action_in_transaction(self, *args, **kwargs):
        if self.preflight_failure:
            raise self.preflight_failure
        return super().preflight_action_in_transaction(*args, **kwargs)

    def handover_repeated_action_in_transaction(self, cur, context, current, value, **kwargs):
        self.handovers.append(kwargs)
        receipt, _, _ = self.repeated_action_handover_key(
            context, value.current_case.case_id, **kwargs
        )
        return SimpleNamespace(
            receipt_id=receipt,
            result_ref=f"manager-agent-handover:{receipt}",
            after_version=value.current_case.version
            + (2 if value.current_case.lifecycle is CaseLifecycle.DETECTED else 1),
        )


class Choices(PostgresManagerAgentActionChoices):
    def _terminal_replay(self, *args):
        return None

    @staticmethod
    def _frozen_policy(cur, context):
        pass


@pytest.fixture
def choices():
    followups = Followups()
    context = make_run_context(
        capability="mgr01",
        run_id=followups.source.wakeup.run_id,
        tenant_id=followups.source.wakeup.tenant_id,
        store_id=followups.source.wakeup.store_id,
        authority_context={"manager_case_id": followups.source.current_case.case_id},
    )
    context = replace(
        context,
        policy=make_policy(
            allowed_tools={
                name: TOOL_SPECS[name].action_risk_tier.value
                for name in MANAGER_BUSINESS_TOOL_NAMES
            }
        ),
        run_version=2,
        lease_owner="worker",
    )
    return Choices(lambda: None, followups=followups), followups, context


def choose(env, number, tool="manager_grant_context", **args):
    repository, _, context = env
    return repository.choose(
        context,
        tool_name=tool,
        selection_id=f"ai-{number}",
        tool_call_id=f"call-{number}",
        arguments=args,
    )


def test_case_lifecycle_change_does_not_reset_the_same_real_business_selection(choices):
    assert not choose(choices, 1).handed_over
    followups = choices[1]
    followups.source = replace(
        followups.source,
        current_case=replace(
            followups.source.current_case, lifecycle=CaseLifecycle.EXECUTING, version=5
        ),
    )
    assert not choose(choices, 2).handed_over
    outcome = choose(choices, 3)
    assert outcome.handed_over and outcome.case_version == 6
    assert len(followups.rows) == 3 and len(followups.handovers) == 1


def test_text_variation_is_not_a_new_business_choice(choices):
    choose(choices, 1, "ask_owner", question="첫 질문")
    choose(choices, 2, "ask_owner", question="다른 질문")
    assert choose(choices, 3, "ask_owner", question="표현만 바꾼 질문").handed_over
    assert all("question" not in str(row["signature"]) for row in choices[1].rows)
    assert "첫 질문" not in str(choices[1].rows)


def test_actual_missing_input_change_resets_streak_and_query_date_is_semantic(choices):
    choose(choices, 1)
    choices[1].observation["missing_inputs"] = ["input:grant_source"]
    choose(choices, 2)
    assert not choose(choices, 3).handed_over
    assert choose(choices, 4).handed_over


def test_inventory_page_and_actual_source_change_are_progress_but_repeating_is_not(choices):
    item = choices[1]
    item.observation["data"] = {"demand_ledger": {"state_ref": "a" * 64}}
    args = {"view": "demands", "demand_id": "11111111-1111-4111-8111-111111111111"}
    assert not choose(choices, 1, "manager_inventory_context", **args).handed_over
    assert not choose(choices, 2, "manager_inventory_context", **args).handed_over
    item.observation["data"]["demand_ledger"]["state_ref"] = "b" * 64
    assert not choose(choices, 3, "manager_inventory_context", **args).handed_over
    assert not choose(choices, 4, "manager_inventory_context", **args).handed_over
    assert choose(choices, 5, "manager_inventory_context", **args).handed_over
    assert "demand_id" not in str(item.rows[0]["signature"])


def test_inventory_different_selectors_do_not_create_false_repetition(choices):
    for index, sku in enumerate(("합성-1", "합성-2", "합성-3"), 1):
        assert not choose(choices, index, "manager_inventory_context", sku=sku).handed_over
    assert "합성" not in str(choices[1].rows[0]["signature"])


def test_exact_response_replay_does_not_count_and_changed_arguments_conflict(choices):
    first = choose(choices, 1, "ask_owner", question="질문")
    assert choose(choices, 1, "ask_owner", question="질문") == first
    assert len(choices[1].rows) == 1
    with pytest.raises(ManagerContractConflict):
        choose(choices, 1, "ask_owner", question="변경")
    assert len(choices[1].rows) == 1


@pytest.mark.parametrize(
    "tool,args",
    [
        ("memory_write", {"text": "private"}),
        ("manager_grant_context", {"authority": "owner"}),
        ("manager_schedule_context", {"business_date": "invalid"}),
        ("schedule_check", {"due_at": "2030-01-01T00:00:00Z"}),
        ("handover", {"reason_code": "repeated_action"}),
        ("ask_owner", {"question": " "}),
    ],
)
def test_invalid_schema_date_state_or_system_reason_never_creates_a_witness(choices, tool, args):
    with pytest.raises((InvalidValue, PermissionDenied)):
        choose(choices, 1, tool, **args)
    assert choices[1].rows == [] and choices[1].handovers == []


def test_current_authority_denial_and_actual_completion_evidence_denial_create_zero_witnesses(
    choices,
):
    choices[1].live = False
    with pytest.raises(PermissionDenied):
        choose(choices, 1)
    choices[1].live = True
    choices[1].preflight_failure = PermissionDenied("actual completion evidence missing")
    with pytest.raises(PermissionDenied):
        choose(choices, 1, "complete_case")
    assert choices[1].rows == []


def test_handover_failure_rolls_back_the_third_witness(choices, monkeypatch):
    choose(choices, 1)
    choose(choices, 2)

    def fail(*args, **kwargs):
        raise PermissionDenied("canonical cancellation failed")

    monkeypatch.setattr(choices[1], "handover_repeated_action_in_transaction", fail)
    with pytest.raises(PermissionDenied):
        choose(choices, 3)
    assert len(choices[1].rows) == 2


def test_forbidden_action_denies_direct_port_even_when_present_in_allowed_tools(choices):
    repository, followups, context = choices
    context = replace(
        context, policy=replace(context.policy, forbidden_actions=("manager_grant_context",))
    )
    with pytest.raises(PermissionDenied):
        repository.choose(
            context,
            tool_name="manager_grant_context",
            selection_id="ai-1",
            tool_call_id="call-1",
            arguments={},
        )
    assert followups.rows == []


def test_counter_survives_private_note_retention_for_the_whole_operational_case(choices):
    _, followups, _ = choices
    followups._retention_seconds = 1
    choose(choices, 1)
    choose(choices, 2)
    followups.clock = NOW + timedelta(seconds=2)
    assert choose(choices, 3).handed_over
    assert all(
        row["expires_at"] == followups.source.operational_expires_at for row in followups.rows
    )


def test_frozen_control_is_derived_from_the_real_stored_policy_before_witness_creation(
    choices, monkeypatch
):
    from src.application.run_context import RunContextResolver
    from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages

    context = choices[2]
    context = replace(
        context,
        policy=replace(
            context.policy,
            budget_caps={
                "max_turns": 4,
                "step_budget": 40,
                "max_input_tokens": 2000,
                "max_output_tokens": 2000,
                "max_cost_krw": 100,
                "max_no_progress_turns": 3,
                "max_repeated_tool_calls": 4,
            },
        ),
    )
    monkeypatch.setattr(PostgresManagerAgentMessages, "_run", lambda *args: {})
    monkeypatch.setattr(PostgresManagerAgentMessages, "_context", lambda row: context)
    context = replace(
        context,
        control=RunContextResolver._control_from_policy(
            context.policy, "mgr01", reference_only=True
        ),
    )
    PostgresManagerAgentActionChoices._frozen_policy(None, context)
    with pytest.raises(PermissionDenied):
        PostgresManagerAgentActionChoices._frozen_policy(
            None,
            replace(
                context, control=replace(context.control, max_turns=context.control.max_turns + 1)
            ),
        )
    assert choices[1].rows == []


def test_application_never_delegates_forbidden_or_nonbusiness_choice(choices):
    from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices

    called = []
    service = ManagerAgentActionChoices(
        SimpleNamespace(choose=lambda *args, **kwargs: called.append(kwargs))
    )
    context = choices[2]
    for name in ("memory_write", "manager_grant_context"):
        denied = replace(context, policy=replace(context.policy, forbidden_actions=(name,)))
        with pytest.raises(PermissionDenied):
            service.choose(
                denied,
                tool_name=name,
                selection_id="server-ai",
                tool_call_id="server-call",
                arguments={},
            )
    assert called == []


@pytest.fixture
def terminal_replay(choices, monkeypatch):
    _, followups, context = choices
    choose(choices, 1)
    choose(choices, 2)
    choose(choices, 3)
    prior = followups.rows[-1]
    proof = SimpleNamespace(
        receipt_id=prior["handover_receipt_id"],
        case_id=prior["case_id"],
        after_version=prior["result_case_version"],
        result_ref=prior["result_ref"],
        own_run_stop=True,
    )
    followups._sources = SimpleNamespace(resolve_access=lambda ctx: access(followups.source))
    followups.proof = proof
    followups.terminal_receipt_in_transaction = lambda *args: followups.proof
    cur = ChoiceCursor(followups)
    conn = SimpleNamespace(
        execute=lambda *args: None,
        cursor=lambda **kwargs: nullcontext(cur),
        transaction=lambda: nullcontext(),
    )
    repository = PostgresManagerAgentActionChoices(lambda: nullcontext(conn), followups=followups)
    monkeypatch.setattr(repository, "_frozen_policy", lambda *args: None)
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_action_choices.require_store_in_scope",
        lambda *args: None,
    )
    return repository, followups, context, prior


@pytest.mark.parametrize("change", ["absent", "receipt", "case", "version", "ref", "own_stop"])
def test_terminal_replay_without_current_exact_producer_proof_is_permission_denied(
    terminal_replay, change
):
    repository, followups, context, prior = terminal_replay
    if change == "absent":
        followups.proof = None
    else:
        field, value = {
            "receipt": ("receipt_id", "different"),
            "case": ("case_id", "different"),
            "version": ("after_version", prior["result_case_version"] + 1),
            "ref": ("result_ref", "different"),
            "own_stop": ("own_run_stop", False),
        }[change]
        setattr(followups.proof, field, value)
    with pytest.raises(PermissionDenied):
        repository._terminal_replay(
            context,
            prior["case_id"],
            prior["selection_id"],
            prior["tool_call_id"],
            prior["request_hash"],
        )
    assert len(followups.rows) == 3


def test_terminal_replay_valid_current_proof_preserves_argument_conflict_and_exact_result(
    terminal_replay,
):
    repository, followups, context, prior = terminal_replay
    result = repository._terminal_replay(
        context,
        prior["case_id"],
        prior["selection_id"],
        prior["tool_call_id"],
        prior["request_hash"],
    )
    assert result.handed_over and result.result_ref == prior["result_ref"]
    with pytest.raises(ManagerContractConflict):
        repository._terminal_replay(
            context, prior["case_id"], prior["selection_id"], prior["tool_call_id"], "f" * 64
        )
    assert len(followups.rows) == 3
