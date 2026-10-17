"""PLAN_70 7.1~7.3/7.6 browser flow: the fixed browser model and the read-only oracle, on real PG.

The Playwright spec (`e2e/manager/tests/agent-responsibilities.spec.ts`) cannot run in this stream,
so this test proves the pieces it relies on against the same product code:

- The proposal arguments the fixed browser model (`Plan70DemoGateway`) produces for the
  `[responsibility ...]` marker are accepted by the real tool, review and acceptance transaction,
  which adopts the parent responsibility (no row is written by hand).
- The composition's own due pass opens exactly one round for the acceptor, and the SAME fixed
  model runs that round through the actual graph to a private recorded result.
- `e2e/manager/fixtures/responsibilities.py` reports that state, and after the product stop it
  reports a stopped parent with no active repeating promise and no new round.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from scripts.dev.manager_plan70_demo import Plan70DemoGateway
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.persistence.manager_native_responsibility_controls import (
    PostgresManagerNativeResponsibilityControls,
)

from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import drive, gateway_for
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_round_graph_pg import (
    finish_the_proposal_run,
    native_services,
    tick_the_round,
)

pytestmark = pytest.mark.integration

_FIXTURE = (
    Path(__file__).resolve().parents[2] / "e2e" / "manager" / "fixtures" / "responsibilities.py"
)


def load_fixture():
    spec = importlib.util.spec_from_file_location("p7g_responsibility_fixture", _FIXTURE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def demo_request(messages, names):
    return SimpleNamespace(
        request_id="p7g-responsibility",
        raw_payload={"messages": messages},
        tool_schemas=tuple({"function": {"name": name}} for name in names),
    )


def test_marked_responsibility_is_accepted_opens_one_round_run_by_the_demo_model_and_stops(
    production, monkeypatch, capsys
):
    fixture = load_fixture()
    value = production[-1]
    access = value["access"]
    admin_dsn = os.environ.get(
        "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
    )
    # The command line is guarded to the named E2E database; this test database stands in for it.
    monkeypatch.setattr(fixture, "guard_plan70_dsn", lambda dsn: None)
    monkeypatch.setattr(
        fixture,
        "connect",
        lambda dsn, row_factory=None: psycopg.connect(dsn, row_factory=row_factory),
    )
    monkeypatch.setattr(fixture, "DEV_TENANT_ID", access.tenant_id)

    def probe(case_id):
        capsys.readouterr()
        fixture.main(["probe", admin_dsn, case_id])
        return json.loads(capsys.readouterr().out)

    services = native_services(production)  # installs the acceptance-transaction hook
    demo = Plan70DemoGateway({"APP_ENV": "dev"})
    [call] = demo.complete(
        demo_request(
            [{"role": "user", "content": "매시간 확인해 주세요. [responsibility p7gpg]"}],
            ("manager_answer", "manager_propose_intents"),
        ),
        None,
        None,
    ).tool_calls
    proposal, _ = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_propose_intents", call.arguments, "draft-p7g"),)),
            ("", (ModelToolCall("manager_answer", {"text": "반복 책임 초안입니다."}, "answer"),)),
            ("반복 책임 초안입니다.", ()),
        ],
    )
    assert drive(production, proposal).termination_reason == "completed"
    identity = ProductIdentity(access.tenant_id, access.actor_id, "owner")
    [review] = services.intents.review_drafts(identity, value["message"].message_id)
    draft = review.draft
    assert "[responsibility p7gpg]" in draft.payload.work_summary
    receipt = services.intents.confirm(
        identity,
        (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        ),
        idempotency_key="accept-p7g-responsibility",
    )
    outcome = receipt.outcomes[0]
    finish_the_proposal_run(production)

    adopted = probe(outcome.case_id)
    assert adopted["adopted"] and adopted["parent"]["state"] == "active"
    assert adopted["parent"]["recurrence_seconds"] == 3600 and adopted["rounds"] == []
    assert adopted["active_promises"] == 1

    _, round_run = tick_the_round(production, services)
    done = drive(round_run, Plan70DemoGateway({"APP_ENV": "dev"}))
    assert done.done and done.termination_reason == "completed"
    opened = probe(outcome.case_id)
    [first] = opened["rounds"]
    assert first["child_case_id"] != outcome.case_id and first["ordinal"] == 0
    assert [r["kind"] for r in opened["round_runs"]] == ["responsibility_round"]
    assert [r["action"] for r in opened["round_receipts"]] == ["record_result"]
    assert not opened["round_receipts"][0]["terminal"]
    assert opened["parent"]["version"] == 2 and opened["active_promises"] == 1
    assert (opened["origin_case"]["lifecycle"], opened["origin_case"]["version"]) == ("detected", 1)

    controls = PostgresManagerNativeResponsibilityControls(value["app"])
    store = value["conversation"].store_ids[0]
    rid = str(opened["parent"]["responsibility_id"])
    current = controls.get(identity, rid, store_id=store)
    stopped = controls.stop(
        identity,
        rid,
        store_id=store,
        expected_version=current.version,
        expected_stop_epoch=current.stop_epoch,
        idempotency_key="stop-p7g",
    )
    assert stopped.state == "stopped"
    after = probe(outcome.case_id)
    assert after["parent"]["state"] == "stopped" and after["parent"]["stopped_at"] is not None
    assert after["active_promises"] == 0  # nothing is left that could open a later round
    assert len(after["rounds"]) == 1
