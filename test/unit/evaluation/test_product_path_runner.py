"""P71-C06: 제품 경로 runner는 구동이 아니라 구동 뒤에 읽은 상태로만 판정합니다."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
)
from src.infrastructure.evaluation.product_path_runner import (
    DeclaredEffects,
    ProductPathScenario,
    ProductPathScript,
    StateProbe,
    TrustedProductPathFixture,
)
from src.infrastructure.evaluation.scenario_slot_ledger import build_scenario_slot_ledger
from test.unit.evaluation.test_feature_evaluation import candidate, case, registry

SLOT = "view-001.normal"
STATE = "state:one-order"
FORBID = "effect:no-duplicate"
DB = "storeos_plan71_eval_unit"


class Info:
    def __init__(self, dbname=DB, host="127.0.0.1", hostaddr="127.0.0.1"):
        self.dbname, self.host, self.hostaddr = dbname, host, hostaddr


class Cursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class Conn:
    """Read-only reader double: the SQL text is the table name."""

    def __init__(self, tables, info=None):
        self.tables, self.info, self.statements = tables, info or Info(), []

    def execute(self, sql, params=()):
        self.statements.append(sql)
        return Cursor([dict(r) for r in self.tables.get(sql, [])])


def eval_case(**changes):
    value = replace(
        case(),
        case_revision="product-v1",
        expected_state_assertions=(STATE,),
        forbidden_effect_assertions=(FORBID,),
        initial_state_ref="fixture:empty-orders",
        clock_fixture_ref="fixture:db-clock",
    )
    return replace(value, **changes) if changes else value


def fixture(**changes):
    value = eval_case()
    base = dict(
        principal=AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:valid"),
        case=value,
        candidate=candidate(),
        environment_ref="env:local",
        approval_ref="approval:synthetic-reviewed-local-executor",
        database_name=DB,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        effects=DeclaredEffects(
            model="scripted",
            state_writes="isolated_local_pg",
            substitutions=("substitution:scripted-model",),
        ),
    )
    return TrustedProductPathFixture(**(base | changes))


ORDERS = "SELECT * FROM orders"
EFFECTS = "SELECT * FROM outbox"


def baseline(probe: StateProbe):
    probe.require_initial(not probe.read("orders_before", ORDERS), "orders_before")


def good_judge(probe: StateProbe):
    orders = probe.read("orders_after", ORDERS)
    outbox = probe.read("outbox_after", EFFECTS)
    probe.check(STATE, len(orders) == 1, "orders_after")
    probe.check(FORBID, not outbox, "outbox_after")


class World:
    def __init__(self):
        self.tables = {ORDERS: [], EFFECTS: []}
        self.calls = []

    def admit(self):
        self.calls.append("admit")
        self.tables[ORDERS].append({"id": 1, "state": "accepted"})
        return {"status": 201}

    def execute(self):
        self.calls.append("execute")
        return {"status": 200}


def slot_state(runner):
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    [slot] = [s for s in ledger.slots if s.case_id == SLOT]
    return slot.state, slot.passed


def run_scenario(
    world=None, *, run=None, judge=good_judge, fix=None, current=None, acts=None, caller=None
):
    world = world or World()
    fix = fix or fixture()

    def default_run(probe: StateProbe):
        probe.record(
            "admit_receipt", probe.act("admit", "submit order", world.admit), kind="receipt"
        )
        probe.act("execute", "drive manager", world.execute)

    script = ProductPathScript(baseline=baseline, run=run or default_run, judge=judge)
    if acts is not None:
        script = replace(script, required_acts=acts)

    @contextmanager
    def reader():
        yield Conn(world.tables)

    scenario = ProductPathScenario(
        fixture=fix, reader=reader, script=script, assert_current=current or (lambda: None)
    )
    runner = ApplicationScenarioRunner(
        registry=registry().with_authored_cases((fix.case,)),
        fixture_resolver=scenario,
        executors=(scenario.binding(),),
    )
    result = runner.run(
        case=fix.case,
        candidate=fix.candidate,
        principal=caller or fix.principal,
        repetition_id="one",
        environment_ref=fix.environment_ref,
    )
    return runner, result, world


def test_verdicts_come_from_state_read_after_the_product_actions_and_the_slot_stays_honest():
    runner, result, world = run_scenario()
    assert world.calls == ["admit", "execute"]
    assert result.passes(runner.registry.authored_cases[0])
    assert result.evaluation_scope == "isolated_application"
    assert result.observed_state_ref.startswith("state:")
    assert result.receipt_refs and all(r.startswith("receipt:") for r in result.receipt_refs)
    assert {r.assertion_ref for r in result.oracle_results} == {STATE, FORBID}
    assert all(r.evidence_ref.startswith("state:") for r in result.oracle_results)
    assert result.error_codes == () and result.skipped_checks == ()
    assert slot_state(runner) == ("executed", True)


def test_declared_effects_are_reported_not_guessed():
    _, result, _ = run_scenario()
    assert result.real_model is False and result.real_data is False
    assert result.real_effects is True
    assert result.substitutions == candidate().substitution_manifest
    _, no_writes, _ = run_scenario(
        fix=fixture(
            effects=DeclaredEffects(
                model="none", state_writes="none", substitutions=("substitution:scripted-model",)
            )
        )
    )
    assert no_writes.real_effects is False


def test_driving_the_product_without_reading_state_is_not_completion():
    """agent.invoke만 호출한 시나리오는 어떤 oracle도 통과시키지 못합니다."""

    runner, result, world = run_scenario(judge=lambda probe: None)
    assert world.calls == ["admit", "execute"]
    assert not result.passes(runner.registry.authored_cases[0])
    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert "oracle_missing" in result.error_codes
    assert slot_state(runner) == ("authored", None)


def test_a_partly_judged_case_leaves_the_other_oracle_unknown():
    def only_state(probe: StateProbe):
        probe.check(STATE, len(probe.read("orders_after", ORDERS)) == 1, "orders_after")

    runner, result, _ = run_scenario(judge=only_state)
    by_ref = {r.assertion_ref: r.status for r in result.oracle_results}
    assert by_ref == {STATE: "passed", FORBID: "unknown"}
    assert not result.passes(runner.registry.authored_cases[0])
    assert slot_state(runner) == ("authored", None)


def test_a_missing_required_product_action_blocks_judgment_entirely():
    def admit_only(probe: StateProbe):
        probe.act("admit", "submit order", world.admit)

    world = World()
    runner, result, _ = run_scenario(world, run=admit_only)
    assert world.calls == ["admit"]
    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert "missing_act:execute" in result.error_codes
    assert not result.passes(runner.registry.authored_cases[0])


def test_a_fact_read_before_the_last_action_cannot_back_a_verdict():
    def stale(probe: StateProbe):
        probe.check(STATE, True, "orders_before")

    with pytest.raises(InvalidValue, match="before the last product action"):
        run_scenario(judge=stale)


def test_a_verdict_must_cite_existing_facts():
    with pytest.raises(InvalidValue):
        run_scenario(judge=lambda probe: probe.check(STATE, True))
    with pytest.raises(InvalidValue):
        run_scenario(judge=lambda probe: probe.check(STATE, True, "never_read"))


def test_a_verdict_for_an_unrequired_assertion_or_twice_is_rejected():
    def twice(probe: StateProbe):
        probe.read("orders_after", ORDERS)
        probe.check(STATE, True, "orders_after")
        probe.check(STATE, True, "orders_after")

    with pytest.raises(InvalidValue):
        run_scenario(judge=twice)

    def foreign(probe: StateProbe):
        probe.read("orders_after", ORDERS)
        probe.check("state:not-in-case", True, "orders_after")

    with pytest.raises(InvalidValue):
        run_scenario(judge=foreign)


def test_a_failed_predicate_is_an_executed_failure_not_a_pass():
    def wrong(probe: StateProbe):
        orders = probe.read("orders_after", ORDERS)
        probe.read("outbox_after", EFFECTS)
        probe.check(STATE, len(orders) == 2, "orders_after")
        probe.check(FORBID, True, "outbox_after")

    runner, result, _ = run_scenario(judge=wrong)
    assert not result.passes(runner.registry.authored_cases[0])
    assert {r.assertion_ref: r.status for r in result.oracle_results}[STATE] == "failed"
    assert slot_state(runner) == ("executed", False)


def test_the_oracle_evidence_changes_with_the_observed_state():
    def with_rows(count):
        world = World()
        original = world.admit

        def admit():
            for _ in range(count):
                original()
            return {"status": 201}

        world.admit = admit
        return world

    _, one, _ = run_scenario(with_rows(1))
    _, same, _ = run_scenario(with_rows(1))
    _, other, _ = run_scenario(with_rows(2))
    evidence = lambda result: {r.assertion_ref: r.evidence_ref for r in result.oracle_results}  # noqa: E731
    assert evidence(one) == evidence(same)
    assert evidence(one)[STATE] != evidence(other)[STATE]
    assert one.observed_state_ref != other.observed_state_ref


def test_a_dirty_baseline_refuses_the_attempt_before_any_product_action():
    world = World()
    world.tables[ORDERS].append({"id": 99})
    with pytest.raises(PermissionDenied, match="initial"):
        run_scenario(world)
    assert world.calls == []


def test_the_reader_must_be_the_approved_isolated_loopback_database():
    for info in (
        Info(dbname="storeos_dev"),
        Info(dbname="storeos_plan71_eval_other"),
        Info(host="db.example.com", hostaddr="10.0.0.1"),
    ):
        world = World()

        @contextmanager
        def reader(info=info, world=world):
            yield Conn(world.tables, info)

        scenario = ProductPathScenario(
            fixture=fixture(),
            reader=reader,
            script=ProductPathScript(baseline=baseline, run=lambda p: None, judge=good_judge),
            assert_current=lambda: None,
        )
        runner = ApplicationScenarioRunner(
            registry=registry().with_authored_cases((eval_case(),)),
            fixture_resolver=scenario,
            executors=(scenario.binding(),),
        )
        with pytest.raises(PermissionDenied):
            runner.run(
                case=eval_case(),
                candidate=candidate(),
                principal=fixture().principal,
                repetition_id="one",
                environment_ref="env:local",
            )
        assert world.calls == []


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM orders",
        "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
        "SELECT * FROM orders; SELECT * FROM outbox",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT * FROM orders; DROP TABLE orders",
    ],
)
def test_oracle_reads_are_select_only(statement):
    def mutate(probe: StateProbe):
        probe.read("bad", statement)

    with pytest.raises(InvalidValue, match="read-only"):
        run_scenario(judge=mutate)


def test_revoked_authority_stops_the_attempt_before_any_product_action():
    world = World()

    def revoked():
        raise PermissionDenied("membership revoked")

    with pytest.raises(PermissionDenied):
        run_scenario(world, current=revoked)
    assert world.calls == []


def test_a_fake_effect_must_be_pinned_in_the_candidate_manifest():
    with pytest.raises(PermissionDenied, match="substitution"):
        run_scenario(
            fix=fixture(
                effects=DeclaredEffects(
                    model="scripted",
                    state_writes="isolated_local_pg",
                    substitutions=("substitution:other-fake",),
                )
            )
        )
    with pytest.raises(PermissionDenied, match="scripted"):
        run_scenario(
            fix=fixture(
                effects=DeclaredEffects(
                    model="scripted", state_writes="isolated_local_pg", substitutions=()
                )
            )
        )
    # Only the pin check can catch an unpinned fake that is not a scripted model.
    with pytest.raises(PermissionDenied, match="pinned"):
        run_scenario(
            fix=fixture(
                effects=DeclaredEffects(
                    model="none", state_writes="none", substitutions=("substitution:other-fake",)
                )
            )
        )


def test_a_pinned_clock_case_needs_a_server_supplied_time_and_exposes_only_that():
    pinned = "fixture:pinned-clock"
    with pytest.raises(InvalidValue, match="pinned"):
        run_scenario(fix=fixture(case=eval_case(clock_fixture_ref=pinned)))
    moment = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
    seen = []

    def judge(probe: StateProbe):
        seen.append(probe.now())
        good_judge(probe)

    run_scenario(
        fix=fixture(case=eval_case(clock_fixture_ref=pinned), pinned_now=moment), judge=judge
    )
    assert seen == [moment]
    with pytest.raises(InvalidValue, match="database clock"):
        run_scenario(judge=lambda probe: probe.now())


def test_an_expired_or_foreign_fixture_is_refused():
    with pytest.raises(PermissionDenied):
        run_scenario(fix=fixture(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    other = AuthenticatedEvalPrincipal("principal:other", "tenant-a", "auth:valid")
    with pytest.raises(PermissionDenied):
        run_scenario(caller=other)


def test_each_attempt_starts_from_its_own_verified_initial_state():
    world = World()
    run_scenario(world)
    # The same world is now dirty, so a second attempt cannot silently reuse it.
    with pytest.raises(PermissionDenied, match="initial"):
        run_scenario(world)
    world.tables[ORDERS].clear()
    _, again, _ = run_scenario(world)
    assert {r.status for r in again.oracle_results} == {"passed"}


def test_a_crashing_product_run_is_recorded_as_a_non_executed_attempt():
    def crash(probe: StateProbe):
        probe.act("admit", "submit order", world.admit)
        raise RuntimeError("provider outage")

    world = World()
    judged = []
    runner, result, _ = run_scenario(world, run=crash, judge=lambda p: judged.append(1))
    assert judged == []
    assert "run_exception:RuntimeError" in result.error_codes
    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert slot_state(runner) == ("authored", None)
