# ruff: noqa: E501
"""PLAN_70 Phase 7.8 (A2): the default morning check, real PG and real RLS.

A store setting (not a human acceptance) makes one check per store and Korean day. The check is
a service run for the current owner with only in-app outputs, the owner can turn it off, and the
store's own model-cost limit stops it before any model is called. Time comes from the database
clock; days that nobody ran are never opened again.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_morning_check import (
    MORNING_BASIS_REF,
    MORNING_POLICY_REF,
    MorningCheckInvalid,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.services.korea_time import kst_date
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_morning_days import PostgresManagerMorningDays
from src.infrastructure.persistence.manager_morning_settings import (
    PostgresManagerMorningSettings,
)

from test.integration.test_manager_agent_wakeup_pg import context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import rows
from test.integration.test_manager_native_responsibility_controls_pg import add_member

pytestmark = pytest.mark.integration

SALT = "morning-v1"
CAP = 3000
NINE_THIRTY = 9 * 60 + 30
EXTERNAL_TABLES = (
    "outbox",
    "approval_requests",
    "notification_deliveries",
    "manager_staff_contact_preparations",
    "manager_staff_contact_grants",
    "manager_staff_contact_receipts",
    "manager_staff_contact_deferrals",
)


def owner_identity(env):
    access = env["access"]
    return ProductIdentity(access.tenant_id, access.actor_id, access.role)


def build(wakeups, env):
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    settings = PostgresManagerMorningSettings(env["app"])
    days = PostgresManagerMorningDays(
        sources,
        wakeups._runs,
        retention_policy_ref="retention:morning-check-test",
        retention_seconds=14 * 86400,
    )
    return sources, settings, days


@pytest.fixture
def fresh(wakeups, env):
    """No setting exists yet. One acting owner: the second owner of the shared environment is revoked."""
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["other"].actor_id,),
    )
    sources, settings, days = build(wakeups, env)
    return sources, settings, days, env, env["conversation"].store_ids[0]


@pytest.fixture
def morning(fresh):
    """The owner turned the check on with their own time and limit, and today is open for it."""
    _, settings, _, env, store = fresh
    turn_on(env, settings, store)
    return fresh


def today_kst():
    return kst_date(datetime.now(UTC))


def start_yesterday(env):
    """Move the day the owner started the check to yesterday, as if a morning had passed.

    The owner-only guard is for people, not for fixtures.
    """
    admin = env["admin"]
    admin.execute("ALTER TABLE agent_manager_morning_settings DISABLE TRIGGER USER")
    try:
        admin.execute(
            "UPDATE agent_manager_morning_settings "
            "SET active_from=(timezone('Asia/Seoul',now()))::date-1"
        )
    finally:
        admin.execute("ALTER TABLE agent_manager_morning_settings ENABLE TRIGGER USER")


def make_due(env):
    """Today's check is due at once: the time is 00:00 and the owner started it yesterday."""
    set_check_minute(env, 0)
    start_yesterday(env)


def save(env, settings, store, **changes):
    """One owner request. The default is the first save that turns the check on."""
    request = dict(
        store_id=store,
        enabled=True,
        check_minute=NINE_THIRTY,
        monthly_budget_krw=CAP,
        basis_confirmed=True,
        expected_version=0,
        expected_epoch=0,
        idempotency_key="save-1",
    )
    request.update(changes)
    return settings.change(owner_identity(env), **request)


def turn_on(env, settings, store, *, cap=CAP, due=True):
    view = save(env, settings, store, monthly_budget_krw=cap)
    if due:
        make_due(env)
    return view


def kst_minute_now(env):
    return (
        env["admin"]
        .execute(
            "SELECT (extract(hour FROM timezone('Asia/Seoul',now()))*60"
            "+extract(minute FROM timezone('Asia/Seoul',now())))::int m"
        )
        .fetchone()["m"]
    )


def external_effects(env):
    return {
        table: env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]
        for table in EXTERNAL_TABLES
    }


def seed_spend(env, _first_run_id, store_id, cost, *, month_start=None, tag="req-1"):
    """A measured model reservation of one earlier check run, as the real ledger writes it.

    Backdating re-identifies the moved runs, so the reservation attaches to the newest check
    run that still has its morning day binding instead of a remembered id.
    """
    run_id = (
        env["admin"]
        .execute(
            "SELECT r.run_id FROM graph_runs r JOIN agent_manager_case_run_bindings b "
            "ON b.tenant_id=r.tenant_id AND b.run_id=r.run_id WHERE b.morning_day_id IS NOT NULL "
            "ORDER BY r.created_at DESC LIMIT 1"
        )
        .fetchone()["run_id"]
    )
    env["admin"].execute(
        "INSERT INTO tenant_monthly_model_budget_reservations(tenant_id,month_start,source,"
        "reservation_key,request_id,run_id,store_id,policy_snapshot_hash,budget_policy_version,"
        "model_name,purpose,reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,"
        "status) VALUES (%s,COALESCE(%s,date_trunc('month',timezone('Asia/Seoul',now()))::date),"
        "'run',%s,%s,%s,%s,'hash','budget-v1','model','manager',1,1,%s,'reserved')",
        (env["access"].tenant_id, month_start, f"{run_id}:{tag}", tag, run_id, store_id, cost),
    )


def set_check_minute(env, minute):
    """Move the check time directly; the owner-only guard is for people, not for fixtures."""
    admin = env["admin"]
    admin.execute("ALTER TABLE agent_manager_morning_settings DISABLE TRIGGER USER")
    try:
        admin.execute("UPDATE agent_manager_morning_settings SET check_minute=%s", (minute,))
    finally:
        admin.execute("ALTER TABLE agent_manager_morning_settings ENABLE TRIGGER USER")


def backdate_day(env, days_ago):
    """Move the one existing day into the past, as if an earlier tick had opened it.

    The day keeps a consistent identity of its own: its id, its Case reference and its wake
    reference move together, so today's deterministic day id is free for the real pass.
    """
    admin = env["admin"]
    admin.execute("SET session_replication_role = replica")
    try:
        admin.execute(
            "CREATE TEMP TABLE moved AS SELECT day_id AS old_id, gen_random_uuid() AS new_id, "
            "child_case_id, business_date FROM agent_manager_morning_days"
        )
        admin.execute(
            "UPDATE agent_manager_case_run_bindings b SET morning_day_id=m.new_id "
            "FROM moved m WHERE b.morning_day_id=m.old_id"
        )
        admin.execute(
            "UPDATE agent_manager_wakeups w SET source_id=m.new_id FROM moved m "
            "WHERE w.kind='morning_check' AND w.source_id=m.old_id"
        )
        admin.execute(
            "CREATE TEMP TABLE moved_runs AS SELECT w.run_id AS old_run, gen_random_uuid() AS "
            "new_run FROM agent_manager_wakeups w WHERE w.kind='morning_check' AND w.run_id IS NOT NULL"
        )
        admin.execute(
            "UPDATE runtime_canary_assignments a SET id=gen_random_uuid() "
            "FROM moved_runs m WHERE a.run_id::text=m.old_run::text"
        )
        admin.execute(
            "DO $$ DECLARE r record; BEGIN "
            "FOR r IN SELECT format('%I.%I',c.table_schema,c.table_name) AS t, c.column_name AS col "
            "FROM information_schema.columns c JOIN information_schema.tables x "
            "ON x.table_schema=c.table_schema AND x.table_name=c.table_name "
            "WHERE c.table_schema='public' AND c.column_name='run_id' AND x.table_type='BASE TABLE' "
            "AND c.table_name<>'graph_runs' AND c.is_generated='NEVER' LOOP "
            "EXECUTE format('UPDATE %s x SET %I=m.new_run FROM moved_runs m "
            "WHERE x.%I::text=m.old_run::text', r.t, r.col, r.col); END LOOP; END $$"
        )
        admin.execute(
            "UPDATE agent_manager_wakeups w SET run_id=m.new_run FROM moved_runs m "
            "WHERE w.run_id::text=m.old_run::text"
        )
        admin.execute(
            "UPDATE graph_runs r SET run_id=m.new_run,"
            "runtime_identity=jsonb_set(r.runtime_identity,'{run_id}',to_jsonb(m.new_run::text)) "
            "FROM moved_runs m WHERE r.run_id::text=m.old_run::text"
        )
        admin.execute("DROP TABLE moved_runs")
        admin.execute(
            "UPDATE graph_runs r SET runtime_identity=jsonb_set(r.runtime_identity,'{idempotency_key}',"
            "to_jsonb('moved:'||m.new_id::text)) FROM moved m, "
            "agent_manager_wakeups w WHERE w.source_id=m.new_id AND w.kind='morning_check' "
            "AND r.run_id=w.run_id"
        )
        admin.execute(
            "UPDATE agent_manager_wakeups w SET idempotency_key='moved:'||m.new_id::text "
            "FROM moved m WHERE w.source_id=m.new_id AND w.kind='morning_check'"
        )
        admin.execute("ALTER TABLE moved ADD COLUMN new_case uuid DEFAULT gen_random_uuid()")
        admin.execute(
            "DO $$ DECLARE r record; BEGIN "
            "FOR r IN SELECT c.conrelid::regclass AS t, a.attname AS col FROM pg_constraint c "
            "JOIN LATERAL unnest(c.confkey,c.conkey) AS k(fk,rk) ON true "
            "JOIN pg_attribute fa ON fa.attrelid=c.confrelid AND fa.attnum=k.fk "
            "JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.rk "
            "WHERE c.contype='f' AND c.confrelid='manager_cases'::regclass AND fa.attname='case_id' "
            "AND c.conrelid<>'manager_cases'::regclass AND a.attgenerated='' LOOP "
            "EXECUTE format('UPDATE %s x SET %I=m.new_case FROM moved m WHERE x.%I=m.child_case_id', "
            "r.t, r.col, r.col); END LOOP; END $$"
        )
        admin.execute(
            "UPDATE manager_case_events e SET event_id=gen_random_uuid(),"
            "idempotency_key='moved:'||e.event_id::text FROM moved m WHERE e.case_id=m.new_case"
        )
        admin.execute(
            "UPDATE manager_cases c SET case_id=m.new_case,"
            "source_ref=replace(c.source_ref,m.business_date::text,"
            "(m.business_date-%s)::text),"
            "source_fingerprint=encode(sha256(convert_to('moved:'||m.new_id::text,'UTF8')),'hex') "
            "FROM moved m WHERE c.case_id=m.child_case_id",
            (days_ago,),
        )
        admin.execute(
            "UPDATE agent_manager_morning_days d SET day_id=m.new_id,"
            "slot_at=slot_at-make_interval(days=>%s),business_date=d.business_date-%s "
            "FROM moved m WHERE d.day_id=m.old_id",
            (days_ago, days_ago),
        )
        admin.execute("DROP TABLE moved")
    finally:
        admin.execute("SET session_replication_role = DEFAULT")


def test_nothing_exists_until_the_owner_saves_and_the_tick_creates_no_default(fresh):
    _, settings, days, env, store = fresh
    tenant = env["access"].tenant_id
    assert days.open_due(tenant, salt_version=SALT) == ()
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []
    view = settings.read(owner_identity(env), store_id=store)
    assert (view.configured, view.state, view.version, view.epoch) == (False, "off", 0, 0)
    assert view.check_time is None and view.monthly_budget_krw is None
    assert view.last_check is None and view.basis_confirmed_at is None
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == [], (
        "reading creates nothing"
    )


def test_the_first_save_can_stay_off_and_needs_no_confirmation(fresh):
    _, settings, days, env, store = fresh
    view = save(env, settings, store, enabled=False, basis_confirmed=False)
    assert (view.configured, view.state, view.version, view.epoch) == (True, "off", 1, 0)
    assert view.check_time == "09:30" and view.monthly_budget_krw == CAP
    [row] = rows(env, "SELECT * FROM agent_manager_morning_settings")
    assert row["basis_confirmed_by"] is None and row["active_from"] is None
    assert str(row["changed_by"]) == env["access"].actor_id and row["changed_by_role"] == "owner"
    assert row["policy_ref"] == MORNING_POLICY_REF
    assert days.open_due(env["access"].tenant_id, salt_version=SALT) == ()


def test_turning_on_without_a_limit_is_refused_and_nothing_is_written(fresh):
    _, settings, _, env, store = fresh
    with pytest.raises(MorningCheckInvalid) as first:
        save(env, settings, store, monthly_budget_krw=None)
    assert first.value.code == "morning_check_budget_required"
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []
    # A row that already exists without a limit cannot be turned on either.
    save(env, settings, store, enabled=False, monthly_budget_krw=None, basis_confirmed=False)
    with pytest.raises(MorningCheckInvalid) as second:
        save(
            env,
            settings,
            store,
            monthly_budget_krw=None,
            expected_version=1,
            idempotency_key="save-2",
        )
    assert second.value.code == "morning_check_budget_required"
    [row] = rows(env, "SELECT state,version,monthly_budget_krw FROM agent_manager_morning_settings")
    assert (row["state"], row["version"], row["monthly_budget_krw"]) == ("off", 1, None)
    assert rows(env, "SELECT * FROM audit_log WHERE action='manager.morning_check.on'") == []


def test_turning_on_without_the_basis_and_consent_confirmation_is_refused(fresh):
    _, settings, _, env, store = fresh
    for confirmed in (False, None):
        with pytest.raises(MorningCheckInvalid) as error:
            save(env, settings, store, basis_confirmed=confirmed)
        assert error.value.code == "morning_check_basis_required"
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []
    assert rows(env, "SELECT * FROM audit_log WHERE action LIKE 'manager.morning_check.%%'") == []


def test_turning_on_without_a_time_is_refused(fresh):
    _, settings, _, env, store = fresh
    with pytest.raises(MorningCheckInvalid) as error:
        save(env, settings, store, check_minute=None)
    assert error.value.code == "morning_check_time_required"
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"monthly_budget_krw": 0}, "morning_check_budget_invalid"),
        ({"monthly_budget_krw": 300_001}, "morning_check_budget_invalid"),
        ({"check_minute": 4 * 60 + 30}, "morning_check_time_invalid"),
        ({"check_minute": 9 * 60 + 15}, "morning_check_time_invalid"),
        ({"check_minute": 12 * 60}, "morning_check_time_invalid"),
    ],
)
def test_values_outside_the_ceiling_or_the_allowed_times_are_never_stored(fresh, changes, code):
    _, settings, _, env, store = fresh
    for enabled in (True, False):
        with pytest.raises(MorningCheckInvalid) as error:
            save(env, settings, store, enabled=enabled, **changes)
        assert error.value.code == code
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []


def test_turning_on_records_who_confirmed_the_basis_and_when_in_the_row_and_the_audit_log(fresh):
    _, settings, _, env, store = fresh
    before = datetime.now(UTC)
    view = save(env, settings, store)
    assert (view.state, view.version, view.epoch) == ("on", 1, 1)
    assert view.basis_confirmed_by_self is True and view.basis_confirmed_role == "owner"
    [row] = rows(env, "SELECT * FROM agent_manager_morning_settings")
    assert str(row["basis_confirmed_by"]) == env["access"].actor_id
    assert row["basis_confirmed_role"] == "owner" and row["basis_ref"] == MORNING_BASIS_REF
    assert before - timedelta(seconds=5) <= row["basis_confirmed_at"] <= datetime.now(UTC)
    [turned_on] = rows(env, "SELECT * FROM audit_log WHERE action='manager.morning_check.on'")
    [basis] = rows(
        env, "SELECT * FROM audit_log WHERE action='manager.morning_check.basis_confirmed'"
    )
    for entry in (turned_on, basis):
        assert str(entry["actor_id"]) == env["access"].actor_id and entry["ts"] is not None
        assert entry["target"] == str(row["setting_id"])
    assert MORNING_BASIS_REF in basis["diff_ref"] and "owner" in basis["diff_ref"]
    assert str(CAP) in turned_on["diff_ref"] and "09:30" in turned_on["diff_ref"]


def test_a_head_office_admin_may_set_it_and_is_recorded_with_that_role(fresh):
    _, settings, _, env, store = fresh
    admin = add_member(env, "hq_admin", store_id=store)
    view = settings.change(
        admin,
        store_id=store,
        enabled=True,
        check_minute=NINE_THIRTY,
        monthly_budget_krw=CAP,
        basis_confirmed=True,
        expected_version=0,
        expected_epoch=0,
        idempotency_key="hq-save-1",
    )
    assert view.state == "on" and view.changed_by_role == "hq_admin" and view.changed_by_self
    [row] = rows(env, "SELECT * FROM agent_manager_morning_settings")
    assert str(row["changed_by"]) == str(row["basis_confirmed_by"]) == admin.actor_id
    assert row["changed_by_role"] == row["basis_confirmed_role"] == "hq_admin"


def test_a_due_check_opens_one_child_case_and_one_service_run_for_the_current_owner(morning):
    sources, _, days, env, store = morning
    [result] = days.open_due(env["access"].tenant_id, salt_version=SALT)
    assert result.status == "opened" and result.run_id is not None and result.store_id == store
    [day] = rows(env, "SELECT * FROM agent_manager_morning_days")
    assert day["outcome"] == "opened" and day["business_date"] == today_kst()
    assert str(day["acting_for_actor_id"]) == env["access"].actor_id
    assert day["epoch"] == 1 and day["cap_krw"] == CAP and day["spent_krw"] == 0
    [case] = rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'")
    assert str(case["case_id"]) == str(day["child_case_id"]) == result.child_case_id
    assert (case["owner_kind"], case["effect_capability"], case["lifecycle"]) == (
        "agent",
        "READ_ONLY",
        "detected",
    )
    [wake] = rows(env, "SELECT * FROM agent_manager_wakeups WHERE kind='morning_check'")
    assert str(wake["run_id"]) == result.run_id and str(wake["subject_id"]) == result.child_case_id
    [binding] = rows(env, "SELECT * FROM agent_manager_case_run_bindings")
    assert str(binding["morning_day_id"]) == str(day["day_id"])
    assert binding["round_id"] is None and binding["accepted_snapshot_id"] is None
    ctx = context(env, result)
    assert ctx.identity.actor_role == "platform_service_account"
    assert ctx.identity.caller_actor_id == env["access"].actor_id
    assert ctx.identity.authority_context["manager_wakeup_kind"] == "morning_check"
    assert ctx.identity.authority_context["manager_business_date"] == str(today_kst())
    view = sources.load_input(ctx)
    assert '"input_kind": "morning_check"' in view and str(today_kst()) in view
    assert sources.assert_current(ctx) is None
    assert all(count == 0 for count in external_effects(env).values())


def test_a_second_pass_and_competing_workers_never_open_the_same_day_again(morning):
    _, _, days, env, _ = morning
    tenant = env["access"].tenant_id
    first = days.open_due(tenant, salt_version=SALT)
    assert [r.status for r in first] == ["opened"]
    assert days.open_due(tenant, salt_version=SALT) == (), "nothing is due the second time"
    barrier = Barrier(4)

    def race(_):
        barrier.wait()
        return days.open_due(tenant, salt_version=SALT)

    with ThreadPoolExecutor(max_workers=4) as pool:
        raced = list(pool.map(race, range(4)))
    assert sum(len(r) for r in raced) == 0, "the day already has its one witness"
    assert len(rows(env, "SELECT * FROM agent_manager_morning_days")) == 1
    assert (
        len(rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'")) == 1
    )


def test_competing_workers_on_a_fresh_day_open_exactly_one_check(morning):
    _, _, days, env, _ = morning
    tenant = env["access"].tenant_id
    barrier = Barrier(4)

    def race(_):
        barrier.wait()
        return days.open_due(tenant, salt_version=SALT)

    with ThreadPoolExecutor(max_workers=4) as pool:
        raced = list(pool.map(race, range(4)))
    assert sum(r.status == "opened" for batch in raced for r in batch) == 1
    assert len(rows(env, "SELECT * FROM agent_manager_morning_days")) == 1
    assert len(rows(env, "SELECT * FROM agent_manager_wakeups WHERE kind='morning_check'")) == 1
    assert (
        len(rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'")) == 1
    )
    assert len(rows(env, "SELECT * FROM graph_runs WHERE capability='mgr01'")) == 1


def test_days_nobody_ran_are_never_opened_only_today_is(morning):
    _, _, days, env, _ = morning
    tenant = env["access"].tenant_id
    assert [r.status for r in days.open_due(tenant, salt_version=SALT)] == ["opened"]
    backdate_day(env, 3)  # the last check was three days ago; nothing ran since
    [again] = days.open_due(tenant, salt_version=SALT)
    assert again.status == "opened" and again.business_date == today_kst()
    dates = sorted(
        r["business_date"]
        for r in rows(env, "SELECT business_date FROM agent_manager_morning_days")
    )
    assert dates == [today_kst() - timedelta(days=3), today_kst()], "no backfill of the gap"


def test_a_check_before_its_time_opens_nothing_then_opens_when_the_time_comes(fresh):
    _, settings, days, env, store = fresh
    tenant = env["access"].tenant_id
    if kst_minute_now(env) >= 1430:
        pytest.skip("the last minute of the Korean day has no later check time")
    turn_on(env, settings, store, due=False)
    start_yesterday(env)
    set_check_minute(env, 1439)
    assert days.open_due(tenant, salt_version=SALT) == ()
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'") == []
    set_check_minute(env, 0)
    assert [r.status for r in days.open_due(tenant, salt_version=SALT)] == ["opened"]


def test_turning_it_off_stops_todays_check_and_no_later_check_opens(morning):
    _, settings, days, env, store = morning
    tenant = env["access"].tenant_id
    [opened] = days.open_due(tenant, salt_version=SALT)
    view = save(
        env,
        settings,
        store,
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="off-1",
    )
    assert (view.state, view.version, view.epoch) == ("off", 2, 2)
    [run] = rows(env, "SELECT status FROM graph_runs WHERE run_id=%s", opened.run_id)
    assert run["status"] in {"cancelled", "cancelling"}
    [case] = rows(env, "SELECT lifecycle FROM manager_cases WHERE case_id=%s", opened.child_case_id)
    assert case["lifecycle"] in {"cancelled", "needs_takeover"}
    backdate_day(env, 1)
    assert days.open_due(tenant, salt_version=SALT) == (), "an off store opens no next check"
    assert len(rows(env, "SELECT * FROM agent_manager_morning_days")) == 1
    [audit] = rows(env, "SELECT action FROM audit_log WHERE action='manager.morning_check.off'")
    assert audit["action"] == "manager.morning_check.off"


def test_turning_it_on_again_is_explicit_and_cannot_reopen_a_day_that_already_ran(morning):
    _, settings, days, env, store = morning
    tenant = env["access"].tenant_id
    days.open_due(tenant, salt_version=SALT)
    off = dict(enabled=False, check_minute=None, monthly_budget_krw=None, basis_confirmed=False)
    save(env, settings, store, expected_version=1, expected_epoch=1, idempotency_key="off-1", **off)
    on = dict(enabled=True, check_minute=None, monthly_budget_krw=None, expected_version=2)
    with pytest.raises(MorningCheckInvalid) as unconfirmed:
        save(
            env,
            settings,
            store,
            basis_confirmed=False,
            expected_epoch=2,
            idempotency_key="on-0",
            **on,
        )
    assert unconfirmed.value.code == "morning_check_basis_required", (
        "each turn-on is confirmed again"
    )
    back = save(
        env, settings, store, basis_confirmed=True, expected_epoch=2, idempotency_key="on-1", **on
    )
    assert (back.state, back.version, back.epoch) == ("on", 3, 3)
    assert back.monthly_budget_krw == CAP, "the owner's earlier limit is kept"
    assert days.open_due(tenant, salt_version=SALT) == (), "today's check was already made"
    assert len(rows(env, "SELECT * FROM agent_manager_morning_days")) == 1
    backdate_day(env, 1)
    start_yesterday(env)  # a morning later: the first day the re-enabled check may open has come
    [next_day] = days.open_due(tenant, salt_version=SALT)
    assert next_day.status == "opened"
    [latest] = rows(
        env, "SELECT epoch FROM agent_manager_morning_days WHERE business_date=%s", today_kst()
    )
    assert latest["epoch"] == 3, "the new day belongs to the new epoch"


def test_a_stale_toggle_conflicts_and_a_replayed_key_does_not_change_it_twice(morning):
    _, settings, _, env, store = morning
    args = dict(
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
    )
    first = save(env, settings, store, idempotency_key="same-key", **args)
    replay = save(env, settings, store, idempotency_key="same-key", **args)
    assert replay == first
    with pytest.raises(ManagerContractConflict):
        save(env, settings, store, idempotency_key="other-key", **args)
    [row] = rows(env, "SELECT version,epoch FROM agent_manager_morning_settings")
    assert (row["version"], row["epoch"]) == (2, 2)


@pytest.mark.parametrize("role", ["store_manager", "staff"])
def test_only_an_owner_or_head_office_admin_can_change_it(morning, role):
    _, settings, _, env, store = morning
    member = add_member(env, role, store_id=store)
    with pytest.raises(PermissionDenied):
        settings.change(
            member,
            store_id=store,
            enabled=False,
            check_minute=None,
            monthly_budget_krw=None,
            basis_confirmed=False,
            expected_version=1,
            expected_epoch=1,
            idempotency_key="no-way",
        )
    [row] = rows(env, "SELECT state,version FROM agent_manager_morning_settings")
    assert (row["state"], row["version"]) == ("on", 1)


def test_a_store_manager_can_read_the_state_but_an_outsider_cannot(morning):
    _, settings, days, env, store = morning
    manager = add_member(env, "store_manager", store_id=store)
    view = settings.read(manager, store_id=store)
    assert view.state == "on" and view.monthly_budget_krw == CAP and view.last_check is None
    days.open_due(env["access"].tenant_id, salt_version=SALT)
    seen = settings.read(manager, store_id=store)
    assert seen.last_check is not None and seen.last_check.outcome == "opened"
    outsider = ProductIdentity(env["access"].tenant_id, str(uuid4()), "owner")
    with pytest.raises(PermissionDenied):
        settings.read(outsider, store_id=store)


def test_without_a_current_owner_nothing_opens_and_the_store_stays_dormant(morning):
    _, _, days, env, _ = morning
    tenant = env["access"].tenant_id
    env["admin"].execute("UPDATE tenant_memberships SET status='revoked'")
    results = days.open_due(tenant, salt_version=SALT)
    assert [(r.status, r.reason) for r in results] == [("dormant", "no_current_owner")]
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []
    assert rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'") == []
    assert rows(env, "SELECT * FROM graph_runs WHERE capability='mgr01'") == []
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='active' WHERE user_id=%s", (env["access"].actor_id,)
    )
    assert [r.status for r in days.open_due(tenant, salt_version=SALT)] == ["opened"]


def test_without_the_service_principal_nothing_opens(morning):
    _, _, days, env, _ = morning
    env["admin"].execute(
        "UPDATE proactive_service_principals SET active=false,revocation_epoch=revocation_epoch+1,"
        "change_reason_ref='audit://revocation'"
    )
    results = days.open_due(env["access"].tenant_id, salt_version=SALT)
    assert [(r.status, r.reason) for r in results] == [("dormant", "service_unavailable")]
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []
    assert rows(env, "SELECT * FROM graph_runs WHERE capability='mgr01'") == []


def test_when_two_owners_exist_the_lowest_id_is_the_acting_owner(wakeups, env):
    _, settings, days = build(wakeups, env)
    store = env["conversation"].store_ids[0]
    turn_on(env, settings, store)
    [opened] = days.open_due(env["access"].tenant_id, salt_version=SALT)
    [day] = rows(env, "SELECT acting_for_actor_id FROM agent_manager_morning_days")
    assert str(day["acting_for_actor_id"]) == min(env["access"].actor_id, env["other"].actor_id)
    assert opened.status == "opened"


def test_a_store_over_its_limit_calls_no_model_and_the_fact_is_recorded(morning):
    _, settings, days, env, store = morning
    tenant = env["access"].tenant_id
    [first] = days.open_due(tenant, salt_version=SALT)
    backdate_day(env, 1)
    seed_spend(env, first.run_id, store, CAP)  # an earlier check already used the whole limit
    runs_before = len(rows(env, "SELECT run_id FROM graph_runs"))
    [skipped] = days.open_due(tenant, salt_version=SALT)
    assert skipped.status == "budget_exhausted" and skipped.run_id is None
    assert skipped.child_case_id is None
    [today] = rows(
        env, "SELECT * FROM agent_manager_morning_days WHERE business_date=%s", today_kst()
    )
    assert today["outcome"] == "budget_exhausted" and today["child_case_id"] is None
    assert today["spent_krw"] == CAP and today["cap_krw"] == CAP
    assert len(rows(env, "SELECT run_id FROM graph_runs")) == runs_before, (
        "no run, so no model call"
    )
    assert len(rows(env, "SELECT * FROM agent_manager_wakeups WHERE kind='morning_check'")) == 1
    assert (
        len(rows(env, "SELECT * FROM manager_cases WHERE source_type='manager_morning_check'")) == 1
    )
    [audit] = rows(
        env, "SELECT diff_ref FROM audit_log WHERE action='manager.morning_check.budget_exhausted'"
    )
    assert str(CAP) in audit["diff_ref"]
    view = settings.read(owner_identity(env), store_id=store)
    assert view.last_check.outcome == "budget_exhausted" and view.spent_krw == CAP
    assert days.open_due(tenant, salt_version=SALT) == (), "the skipped day is not retried today"


def test_spend_below_the_limit_still_opens_and_an_earlier_months_spend_does_not_count(morning):
    _, _, days, env, store = morning
    tenant = env["access"].tenant_id
    [first] = days.open_due(tenant, salt_version=SALT)
    backdate_day(env, 1)
    seed_spend(env, first.run_id, store, CAP - 1)
    [second] = days.open_due(tenant, salt_version=SALT)
    assert second.status == "opened", "one won under the limit still fits"
    last_month = (today_kst().replace(day=1) - timedelta(days=1)).replace(day=1)
    seed_spend(env, first.run_id, store, CAP * 5, month_start=last_month, tag="req-old")
    backdate_day(env, 1)  # both witnesses move one day back; their dates stay distinct
    [third] = days.open_due(tenant, salt_version=SALT)
    assert third.status == "opened", "an earlier month's spend no longer counts"


def forged_day_sql(business_date, tenant, store, case_id, actor, outcome, spent):
    return (
        "INSERT INTO agent_manager_morning_days(tenant_id,day_id,setting_id,store_id,epoch,"
        "business_date,slot_at,outcome,child_case_id,acting_for_actor_id,acting_for_role,"
        "spent_krw,cap_krw,created_at,expires_at,retention_policy_ref) "
        "SELECT tenant_id,gen_random_uuid(),setting_id,store_id,epoch,%s::date,"
        "(%s||' 00:00:00+09')::timestamptz,%s,%s,%s,'owner',%s,monthly_budget_krw,"
        "clock_timestamp(),clock_timestamp()+interval '1 day','retention:morning-check-test' "
        "FROM agent_manager_morning_settings WHERE tenant_id=%s AND store_id=%s",
        (
            business_date,
            business_date,
            outcome,
            case_id,
            actor,
            spent,
            tenant,
            store,
        ),
    )


def test_the_database_refuses_a_day_witness_that_misstates_the_spend_or_the_date(morning):
    sources, _, days, env, store = morning
    tenant, actor = env["access"].tenant_id, env["access"].actor_id
    [first] = days.open_due(tenant, salt_version=SALT)
    backdate_day(env, 1)
    seed_spend(env, first.run_id, store, CAP)
    forgeries = (
        # claims the store was under its limit when its recorded spend was the whole limit
        (today_kst(), "opened", 0, first.child_case_id),
        # states the whole limit as spent but names a day that is not the database's today
        (today_kst() + timedelta(days=1), "budget_exhausted", CAP, None),
    )
    for business_date, outcome, spent, case in forgeries:
        with (
            pytest.raises(Exception, match="morning check"),
            sources.session(env["access"], store) as cur,
        ):
            sql, args = forged_day_sql(business_date, tenant, store, case, actor, outcome, spent)
            cur.execute(sql, args)
    assert len(rows(env, "SELECT * FROM agent_manager_morning_days")) == 1


def test_a_day_witness_cannot_be_changed_or_deleted_after_it_is_written(morning):
    sources, _, days, env, store = morning
    days.open_due(env["access"].tenant_id, salt_version=SALT)
    for statement in (
        "UPDATE agent_manager_morning_days SET outcome='budget_exhausted'",
        "DELETE FROM agent_manager_morning_days",
    ):
        # The application role holds no such privilege, and even a superuser meets the trigger.
        with (
            pytest.raises(Exception, match="permission denied"),
            sources.session(env["access"], store) as cur,
        ):
            cur.execute(statement)
        with pytest.raises(Exception, match="append-only"):
            env["admin"].execute(statement)


def test_turning_on_after_the_time_has_passed_starts_tomorrow_so_no_surprise_run_happens(fresh):
    _, settings, days, env, store = fresh
    tenant = env["access"].tenant_id
    save(env, settings, store, enabled=False, basis_confirmed=False)
    set_check_minute(env, 0)  # this morning's time has certainly passed
    view = save(
        env,
        settings,
        store,
        check_minute=None,
        monthly_budget_krw=None,
        expected_version=1,
        idempotency_key="on-late",
    )
    assert view.state == "on" and view.starts_on == today_kst() + timedelta(days=1)
    assert days.open_due(tenant, salt_version=SALT) == (), (
        "no model cost on the day it was turned on"
    )
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []
    start_yesterday(env)  # tomorrow morning has come
    assert [r.status for r in days.open_due(tenant, salt_version=SALT)] == ["opened"]


def test_turning_on_before_the_time_starts_today_but_opens_nothing_until_that_time(fresh):
    _, settings, days, env, store = fresh
    if kst_minute_now(env) >= 11 * 60 + 30:
        pytest.skip("the latest allowed check time (11:30) has already passed in Korea")
    view = save(env, settings, store, check_minute=11 * 60 + 30)
    assert view.starts_on is None, "it starts today, so there is no future start day to show"
    [row] = rows(env, "SELECT active_from FROM agent_manager_morning_settings")
    assert row["active_from"] == today_kst()
    assert days.open_due(env["access"].tenant_id, salt_version=SALT) == ()
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []


def test_a_new_check_time_applies_from_tomorrow_and_todays_check_keeps_the_old_time(morning):
    _, settings, days, env, store = morning
    tenant = env["access"].tenant_id
    view = save(
        env,
        settings,
        store,
        check_minute=11 * 60 + 30,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="time-1",
    )
    assert (view.state, view.version, view.epoch) == ("on", 2, 1), "a value change keeps the epoch"
    assert view.check_time == "00:00", "today still follows the time in force"
    assert view.next_check_time == "11:30" and view.next_check_from == today_kst() + timedelta(
        days=1
    )
    [row] = rows(env, "SELECT * FROM agent_manager_morning_settings")
    assert (row["check_minute"], row["previous_check_minute"]) == (690, 0)
    assert row["check_minute_effective_from"] == today_kst() + timedelta(days=1)
    [opened] = days.open_due(tenant, salt_version=SALT)
    assert opened.status == "opened", "today's check opens at the old time even before 11:30"
    [day] = rows(
        env,
        "SELECT timezone('Asia/Seoul',slot_at)::time AS slot FROM agent_manager_morning_days",
    )
    assert str(day["slot"]) == "00:00:00"


def test_a_day_that_reached_the_new_time_uses_it_and_the_database_agrees(morning):
    sources, settings, days, env, store = morning
    tenant, actor = env["access"].tenant_id, env["access"].actor_id
    save(
        env,
        settings,
        store,
        check_minute=11 * 60 + 30,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="time-1",
    )
    # The effective day has come, and the new time is the end of the day (a fixture value).
    admin = env["admin"]
    admin.execute("ALTER TABLE agent_manager_morning_settings DISABLE TRIGGER USER")
    try:
        admin.execute(
            "UPDATE agent_manager_morning_settings SET check_minute=1439,"
            "check_minute_effective_from=(timezone('Asia/Seoul',now()))::date"
        )
    finally:
        admin.execute("ALTER TABLE agent_manager_morning_settings ENABLE TRIGGER USER")
    assert settings.read(owner_identity(env), store_id=store).check_time == "23:59"
    if kst_minute_now(env) < 1439:
        assert days.open_due(tenant, salt_version=SALT) == ()
    forged_slot = forged_day_sql(today_kst(), tenant, store, None, actor, "budget_exhausted", CAP)
    with pytest.raises(Exception, match="set time"), sources.session(env["access"], store) as cur:
        cur.execute(*forged_slot)
    assert rows(env, "SELECT * FROM agent_manager_morning_days") == []


def test_changing_the_limit_while_on_keeps_the_epoch_the_running_check_and_applies_next_time(
    morning,
):
    _, settings, days, env, store = morning
    tenant = env["access"].tenant_id
    [opened] = days.open_due(tenant, salt_version=SALT)
    view = save(
        env,
        settings,
        store,
        monthly_budget_krw=5000,
        check_minute=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="limit-1",
    )
    assert (view.state, view.version, view.epoch, view.monthly_budget_krw) == ("on", 2, 1, 5000)
    [run] = rows(env, "SELECT status FROM graph_runs WHERE run_id=%s", opened.run_id)
    assert run["status"] not in {"cancelled", "cancelling"}, "a limit change does not stop today"
    [row] = rows(env, "SELECT basis_confirmed_at,active_from FROM agent_manager_morning_settings")
    assert row["active_from"] == today_kst() - timedelta(days=1)
    backdate_day(env, 1)
    [next_day] = days.open_due(tenant, salt_version=SALT)
    assert next_day.status == "opened"
    [latest] = rows(
        env,
        "SELECT cap_krw,epoch FROM agent_manager_morning_days WHERE business_date=%s",
        today_kst(),
    )
    assert (latest["cap_krw"], latest["epoch"]) == (5000, 1)


def test_turning_it_off_keeps_the_owners_values_and_the_last_confirmation_on_record(morning):
    _, settings, _, env, store = morning
    [before] = rows(env, "SELECT basis_confirmed_at FROM agent_manager_morning_settings")
    view = save(
        env,
        settings,
        store,
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="off-1",
    )
    assert view.state == "off" and view.monthly_budget_krw == CAP and view.starts_on is None
    assert view.basis_confirmed_at == before["basis_confirmed_at"]
    [row] = rows(
        env, "SELECT active_from,previous_check_minute FROM agent_manager_morning_settings"
    )
    assert row["active_from"] is None and row["previous_check_minute"] is None


def test_saving_the_same_values_again_is_not_a_change(morning):
    _, settings, _, env, store = morning
    with pytest.raises(IllegalTransition):
        save(
            env,
            settings,
            store,
            check_minute=None,
            monthly_budget_krw=CAP,
            expected_version=1,
            expected_epoch=1,
            idempotency_key="same-1",
        )
    [row] = rows(env, "SELECT version FROM agent_manager_morning_settings")
    assert row["version"] == 1


def test_a_store_manager_of_one_store_cannot_read_or_set_another_store(morning):
    _, settings, _, env, store = morning
    second = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'분점')",
        (second, env["access"].tenant_id),
    )
    manager = add_member(env, "store_manager", store_id=store)
    assert settings.read(manager, store_id=store).state == "on"
    with pytest.raises(PermissionDenied):
        settings.read(manager, store_id=second)
    with pytest.raises(PermissionDenied):
        settings.change(
            manager,
            store_id=second,
            enabled=True,
            check_minute=NINE_THIRTY,
            monthly_budget_krw=CAP,
            basis_confirmed=True,
            expected_version=0,
            expected_epoch=0,
            idempotency_key="other-store",
        )
    assert [
        str(r["store_id"]) for r in rows(env, "SELECT store_id FROM agent_manager_morning_settings")
    ] == [store]


def test_a_store_of_another_tenant_or_one_that_does_not_exist_is_refused(fresh):
    _, settings, _, env, _ = fresh
    foreign_tenant, foreign_store = str(uuid4()), str(uuid4())
    env["admin"].execute("INSERT INTO tenants(id,name) VALUES (%s,'B')", (foreign_tenant,))
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'남의 가게')",
        (foreign_store, foreign_tenant),
    )
    for unreachable in (foreign_store, str(uuid4())):
        with pytest.raises(PermissionDenied):
            settings.read(owner_identity(env), store_id=unreachable)
        with pytest.raises(PermissionDenied):
            save(env, settings, unreachable)
    assert rows(env, "SELECT * FROM agent_manager_morning_settings") == []


def test_a_staff_member_cannot_read_the_setting(morning):
    _, settings, _, env, store = morning
    staff = add_member(env, "staff", store_id=store)
    with pytest.raises(PermissionDenied):
        settings.read(staff, store_id=store)


def test_the_database_itself_refuses_changes_that_skip_the_owners_rules(morning):
    sources, settings, _, env, store = morning
    common = (
        "version=version+1,changed_at=clock_timestamp(),changed_by=%s,changed_by_role='owner',"
        "change_idempotency_key='sql-x'"
    )
    attacks = (
        "monthly_budget_krw=300001",
        "check_minute=541",
        "check_minute=NULL",
        "monthly_budget_krw=NULL",
        "epoch=epoch+1",
        "policy_ref='other'",
        "active_from=NULL",
        "basis_confirmed_by=NULL,basis_confirmed_at=NULL,basis_confirmed_role=NULL,basis_ref=NULL",
    )
    for attack in attacks:
        with (
            pytest.raises(Exception, match="morning"),
            sources.session(env["access"], store) as cur,
        ):
            cur.execute(
                f"UPDATE agent_manager_morning_settings SET {attack},{common}",
                (env["access"].actor_id,),
            )
    with (
        pytest.raises(Exception, match="permission denied|kept"),
        sources.session(env["access"], store) as cur,
    ):
        cur.execute("DELETE FROM agent_manager_morning_settings")
    [row] = rows(
        env,
        "SELECT version,epoch,check_minute,monthly_budget_krw FROM agent_manager_morning_settings",
    )
    assert (row["version"], row["epoch"], row["monthly_budget_krw"]) == (1, 1, CAP)


def test_the_database_refuses_to_turn_it_on_again_with_the_confirmation_of_an_earlier_time(morning):
    sources, settings, _, env, store = morning
    save(
        env,
        settings,
        store,
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="off-1",
    )
    with pytest.raises(Exception, match="morning"), sources.session(env["access"], store) as cur:
        cur.execute(
            "UPDATE agent_manager_morning_settings SET state='on',version=version+1,"
            "epoch=epoch+1,changed_at=clock_timestamp(),changed_by=%s,changed_by_role='owner',"
            "change_idempotency_key='sql-on',"
            "active_from=(timezone('Asia/Seoul',now()))::date+1",
            (env["access"].actor_id,),
        )
    [row] = rows(env, "SELECT state,version FROM agent_manager_morning_settings")
    assert (row["state"], row["version"]) == ("off", 2)


def test_the_database_accepts_a_fresh_turn_on_that_starts_today_or_tomorrow_only(morning):
    sources, settings, _, env, store = morning
    save(
        env,
        settings,
        store,
        enabled=False,
        check_minute=None,
        monthly_budget_krw=None,
        basis_confirmed=False,
        expected_version=1,
        expected_epoch=1,
        idempotency_key="off-1",
    )
    turn_on_sql = (
        "UPDATE agent_manager_morning_settings SET state='on',version=version+1,epoch=epoch+1,"
        "changed_at=clock_timestamp(),changed_by=%s,changed_by_role='owner',"
        "change_idempotency_key=%s,basis_confirmed_by=%s,basis_confirmed_at=clock_timestamp(),"
        "basis_confirmed_role='owner',basis_ref=%s,"
        "active_from=(timezone('Asia/Seoul',now()))::date+%s"
    )
    actor = env["access"].actor_id
    for offset in (-1, 2):  # a past start day and a start day beyond tomorrow
        with (
            pytest.raises(Exception, match="morning"),
            sources.session(env["access"], store) as cur,
        ):
            cur.execute(turn_on_sql, (actor, f"sql-{offset}", actor, MORNING_BASIS_REF, offset))
    [row] = rows(env, "SELECT state,version FROM agent_manager_morning_settings")
    assert (row["state"], row["version"]) == ("off", 2)
    with sources.session(env["access"], store) as cur:  # the start day the real path may pick
        cur.execute(turn_on_sql, (actor, "sql-today", actor, MORNING_BASIS_REF, 0))
    [row] = rows(env, "SELECT state,version,active_from FROM agent_manager_morning_settings")
    assert (row["state"], row["version"], row["active_from"]) == ("on", 3, today_kst())
