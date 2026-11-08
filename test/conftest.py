"""Shared pytest fixtures and RED-stub handling for the backend harness."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from test.fakes import FakeActor, InMemoryApprovalGate

# ───────────────────────── Phase 2 State Plane (Postgres/RLS) DB fixtures ─────────────────────────
# 로컬 Postgres(Docker) 대상. 미가용 시 graceful skip — DB 없는 CI/머신에서도 나머지 suite는 green.
# ⚠️ 호스트는 반드시 127.0.0.1 — 'localhost'는 [::1] 우선 해석되어 Windows에서 wslrelay.exe가
# 점유한 [::1]:5433/5432 릴레이 홉을 경유한다(주소 폴백 비결정 + 과거 DSN hang 의심 경로).
# docker 직결(127.0.0.1)로 고정해 경로를 결정론화한다(2026-07-18 플레이크 조사). 또한 이 DB는
# 체크아웃 간 공유라 두 pytest 세션을 동시에 돌리면 truncate/pg_migrated가 서로를 파괴한다 —
# 동시 실행 금지. 모든 테스트 DSN 기본값이 이 규칙을 따른다.
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")
#: 🔒 제어 평면은 **다른 역할**로 접속한다. `app` 은 이 표에 아무 권한이 없다
#:    (마이그레이션 0107). 같은 역할로 재면 그 분리가 재지지 않는다.
_SANDBOX_CONTROL_DSN = os.environ.get(
    "STOREOS_TEST_SANDBOX_CONTROL_DSN",
    "postgresql://sandbox_control:sandbox_control@127.0.0.1:5433/storeos",
)
#: 🔒 **동시 실행 금지를 문장이 아니라 자물쇠로 집행한다** (2026-08-23).
#:
#: 위 주석은 2026-07-18 부터 "동시 실행 금지" 라고 적혀 있었지만 **아무것도 강제하지
#: 않았다.** 실제로 두 세션이 겹치면 이렇게 된다(실측):
#:
#:     .EFEFF.....FFFEEEFEEFEFEFE.....FFFFFFFF...F.F.....E....  [ 14%]
#:
#: 이 그림은 **코드 결함과 구별되지 않는다.** 한쪽 세션의 `pg_migrated` 가
#: `DROP SCHEMA public CASCADE` 를 실행하면 다른 세션이 이미 만든 표가 통째로 사라지고,
#: 그 실패는 무관한 테스트에서 무관한 모양으로 나타난다. 사람은 개별 실패를 읽기 시작한다.
#:
#: advisory lock 은 이 질문을 **판정 가능**하게 만든다 — 세션 연결이 끊기면 자동으로
#: 풀리므로 크래시한 실행이 다음 실행을 영구히 막는 일도 없다.
_DB_SESSION_LOCK = (0x5705, 0x0DB1)  # 임의 상수 — 이 레포의 storeos 테스트 DB 전용

_MIGRATIONS = Path(__file__).resolve().parents[1] / "src/infrastructure/persistence/migrations"
_CONTRACTS = Path(__file__).resolve().parents[1] / "src/infrastructure/persistence/contracts"
_DB_TABLES = (
    "store_workflow_change_sets",
    "store_workflow_trials",
    "store_workflow_worker_health",
    "store_workflow_run_steps",
    "store_workflow_runs",
    "store_workflow_activations",
    "store_workflow_commands",
    "store_workflow_revisions",
    "store_workflows",
    "notification_reminder_attempts",
    "tax_handoff_owner_reports",
    "tax_handoff_packet_approvals",
    "tax_handoff_packets",
    "tax_handoff_evidence_link_changes",
    "tax_handoff_evidence_links",
    "tax_handoff_document_sources",
    "tax_handoff_original_storage_attempts",
    "tax_handoff_originals",
    "tax_handoff_evidence_policies",
    "tax_handoff_recipient_revocations",
    "tax_handoff_recipients",
    # PLAN71 R2/R3: 판단·목표·재고 원장도 테스트 사이에 비운다.
    "agent_manager_decision_calls",
    "agent_manager_derived_tasks",
    "forecast_evaluations",
    "inventory_delivery_promises",
    "inventory_demand_specs",
    "inventory_movements",
    "inventory_order_allocations",
    "inventory_order_reconciliations",
    "inventory_pending_reallocations",
    "inventory_reallocation_settlements",
    "inventory_reservation_events",
    "inventory_reservations",
    "inventory_snapshot_coverage",
    "inventory_stock_heads",
    "inventory_supplier_events",
    "inventory_supply_apportionments",
    "inventory_supply_receipts",
    "manager_demand_allocations",
    "manager_demands",
    "manager_goal_criteria_versions",
    "manager_goal_outcome_evaluations",
    "manager_goal_outcome_observations",
    "manager_goal_plan_heads",
    "manager_goal_plan_revisions",
    "manager_goal_plan_steps",
    "grant_application_sources",
    "grant_dossier_fact_values",
    "grant_dossier_result_rejections",
    # P71-F024 (0284): 점주가 입력한 정산서와 은행 입금 원장.
    "settlement_ledger_entries",
    # P71-F050 (0254/0255): 가져오기 행은 배치에, 배치는 매장에 기댄다. 가장 먼저 비운다.
    "sales_file_import_rows",
    "sales_file_import_batches",
    # PLAN_70 7.4/7.5 (0196~0198): 직원 연락 영수증·보류·결속은 준비본에 기댄다.
    "manager_staff_contact_receipts",
    "manager_staff_contact_deferrals",
    "manager_staff_contact_grants",
    "manager_staff_contact_preparations",
    # PLAN_70 7.8 (0218~0220, 0252~0253): 하루 점검 증거는 매장 설정보다 먼저 비운다.
    "agent_manager_morning_days",
    "agent_manager_morning_settings",
    # PLAN_70 7.1~7.3 (0192/0193): 회차는 native 반복 책임 부모에 기댄다.
    "agent_manager_native_rounds",
    "agent_manager_native_responsibilities",
    # PLAN_70 Phase 6 private artifacts and exact source/run/tool witnesses.
    "agent_manager_action_choices",
    "agent_manager_operational_outputs",
    "agent_manager_question_replies",
    "agent_manager_case_notes",
    "agent_manager_human_attestations",
    "agent_manager_case_tool_receipts",
    "agent_manager_case_run_bindings",
    "agent_manager_deadline_sources",
    # PLAN_70 Phase 3 D-03 (0179): 마감 점검 기록은 알림 행과 매장에 기대므로 가장 먼저 비운다.
    "grant_deadline_alerts",
    "grant_deadline_sweeps",
    "agent_manager_message_publications",
    "agent_manager_wakeups",
    "agent_manager_intent_proposals",
    "manager_goals",
    "agent_source_event_receipts",
    "agent_manager_worker_heartbeats",
    "agent_wakeup_claims",
    "agent_wakeup_commitments",
    "agent_intent_dismissals",
    "agent_intent_revisions",
    "agent_intent_drafts",
    "agent_accepted_intent_links",
    "agent_accepted_intent_snapshots",
    "agent_intent_commands",
    "agent_responsibility_commands",
    "agent_responsibilities",
    "agent_conversation_commands",
    "agent_manager_events",
    "agent_message_processing",
    "agent_conversation_messages",
    "agent_conversation_contents",
    "agent_conversation_stores",
    "agent_conversations",
    "operation_session_replacements",
    "hq_work_plan_publications",
    "hq_work_plan_reviews",
    "hq_work_plan_drafts",
    # 🔴 **아래 42개는 목록에 없어서 비워지지 않고 있었다** (2026-08-25, PLAN_57 Phase 2).
    #
    #    대부분은 부모 표의 `TRUNCATE ... CASCADE` 에 딸려 우연히 비워졌다 — 그래서
    #    아무도 몰랐다. 부모가 안 더러운 실행에서는 그 행이 **다음 테스트로 샌다**.
    #
    # 🥇 사람이 세지 않는다: `test/integration/test_db_isolation_covers_every_table.py`
    #    가 카탈로그와 이 목록을 맞대고, 새 표를 만들면서 여기 더하는 것을 잊으면
    #    **그 자리에서** 빨개진다([[sync-list-cannot-count-itself]]).
    "agent_store",
    "campaign_inventory_unit_acknowledgements",
    "campaign_observations",
    "campaign_opportunities",
    "campaign_plan_versions",
    "customer_profiles",
    "customer_segment_members",
    "incident_closure_attestations",
    "incident_events",
    "incident_facts",
    "incident_runbook_versions",
    "incident_step_attestations",
    "incidents",
    "location_scenarios",
    "manual_campaign_result_attestations",
    "margin_exceptions",
    "margin_snapshots",
    "menu_variable_costs",
    "notification_preferences",
    "okf_ingest_jobs",
    "okf_upload_events",
    # PLAN_61 Phase 7 (0105). 자식 → 부모 순서로 적는다 — 셋 다 `operation_templates`
    # /`operation_template_items` 를 참조하므로 그 위에 온다.
    "declaration_acknowledgements",
    "declaration_distribution_targets",
    "declaration_distributions",
    "standard_revision_reviews",
    "document_page_manifests",
    "standard_document_sources",
    "standard_source_withdrawals",  # P71-F053 (0287)
    "document_revision_requests",
    "standard_document_review_decisions",
    "store_return_artifacts",
    "operation_item_evidence",
    "operation_notification_previews",
    "operation_session_audit_events",
    "operation_session_items",
    "operation_sessions",
    "operation_template_items",
    "operation_templates",
    # PLAN_61 Phase 2 (0099) · Phase 5 (0101).
    # ⚠️ 둘 다 **`app` 롤에는 DELETE 가 REVOKE 돼 있다**(append-only). 그래도 여기 넣는 것이
    # 맞다 — 비우는 것은 superuser 커넥션이다(`_ADMIN_DSN`). 🔴 빠뜨리면 행이 다음 테스트로
    # 새고 실패는 무관한 곳에서 난다(Phase 2 가 실제로 그랬다).
    "work_item_groundings",
    "standard_confirmations",
    "work_plan_gates",
    "redacted_summaries",
    "sandbox_execution_attempts",
    "manager_vacancy_contact_availability_observations",
    "manager_vacancy_contact_receipts",
    "manager_vacancy_contact_runtime_links",
    "manager_vacancy_contact_preparations",
    "schedule_approval_preparations",
    "schedule_approval_runtime_links",
    "schedule_availability_versions",
    # Append-only participant receipts are still cleaned through the test admin.
    "schedule_objection_responses",
    "schedule_participant_objections",
    "schedule_participant_acknowledgements",
    "schedule_confirmations",
    "schedule_cycles",
    "schedule_draft_versions",
    "store_staffing_demand_versions",
    "schedule_vacancies",
    "schedule_vacancy_artifacts",
    "staff_invitations",
    "store_fixed_costs",
    "store_onboarding_events",
    "tenant_daily_run_usage",
    "tenant_run_quota_charges",
    "watch_detection_queue",
    "watch_source_health",
    "grant_requirement_confirmations",
    "grant_dossier_preparations",
    "grant_dossier_results",
    "grant_dossier_supplements",
    "grant_dossier_manual_attestations",
    "grant_dossier_reviews",
    "grant_dossier_artifacts",
    "grant_dossier_document_selections",
    "grant_dossier_document_candidates",
    "grant_dossier_answers",
    "grant_dossier_questions",
    "grant_dossier_cases",
    "order_arrival_events",
    "manual_order_attestations",
    "order_proposal_exports",
    "order_proposal_versions",
    "inventory_snapshots",
    "inventory_policies",
    "customer_case_quarantine_refs",
    "customer_case_resolutions",
    "customer_case_provider_receipts",
    "customer_case_manual_attestations",
    "customer_case_drafts",
    "customer_case_interactions",
    "customer_cases",
    "manager_case_links",
    "manager_case_events",
    "manager_cases",
    "delegation_policy_revocations",
    "delegation_policy_versions",
    "golden_eval_jobs",
    "eval_experiment_evidence",
    "eval_experiment_reviews",
    "eval_experiment_specs",
    "sandbox_executions",
    "deep_agent_job_events",
    "deep_agent_results",
    "deep_agent_jobs",
    "agent_soft_memory_events",
    "agent_soft_memories",
    "soft_memory_retention_health",
    "agent_tool_authorizations",
    "inner_model_results",
    "model_budget_reservations",
    "tenant_monthly_model_budget_reservations",
    "model_budget_reconciliation_queue",
    "model_spend_events",
    "runtime_canary_evidence_consumptions",
    "runtime_canary_evidence",
    "eval_run_evidence",
    "eval_case_results",
    "eval_golden_case_scopes",
    "eval_golden_cases",
    "runtime_feedback_events",
    "runtime_canary_assignments",
    "agent_trajectory_events",
    "agent_trace_baselines",
    "promotion_proposals",
    "promotion_decisions",
    "eval_runs",
    "eval_datasets",
    "eval_candidate_attestations",
    "model_versions",
    "proactive_service_principal_audit",
    "proactive_service_principals",
    "automation_registry",
    "automation_inbox",
    "billing_collection_dispatch_attempts",
    "billing_collection_authorizations",
    "billing_charges",
    "billing_period_charge_inputs",
    "billing_store_lifecycle_events",
    "billing_policy_revisions",
    "billing_subscription_operations",
    "billing_subscriptions",
    "commercial_cost_evidence",
    "commercial_cost_allocations",
    "commercial_cost_reports",
    "pos_reconciliation_links",
    "pos_reconciliation_operations",
    "store_map_candidates",
    "notification_deliveries",
    "pos_webhook_events",
    "pos_connections",
    # GRO-01 리뷰 웹훅 (진단 A13). 🔒 이벤트가 연결을 복합 FK 로 참조하므로
    #    **자식이 먼저**다 — 순서를 뒤집으면 CASCADE 에 기대게 되고, 부모가
    #    안 더러운 실행에서는 자식 행이 다음 테스트로 샌다.
    "review_webhook_events",
    "review_connections",
    "consent_records",
    # PLAN_66 governance children must be cleared before their request/terms
    # parents; the append-only evidence remains tenant-scoped between tests.
    "governance_purge_effects",
    "okf_purge_receipts",
    "okf_purge_admission_receipts",
    "okf_purge_admissions",
    "governance_purge_reconciliations",
    "governance_purge_tombstones",
    "governance_purge_items",
    "governance_purge_requests",
    "store_offboarding_manifest_items",
    "store_offboarding_events",
    "store_offboarding_requests",
    "consent_current_projection",
    "consent_event_history",
    "consent_term_revisions",
    "tenant_memberships",
    "tenant_policies",
    "social_posts",
    "customer_segments",
    "store_metrics",
    "inventory_items",
    "franchise_roadmaps",
    "staff_tasks",
    "inquiry_threads",
    "inquiry_events",
    "inquiry_messages",
    "telemetry",
    "sandbox_control_requests",
    "sales",
    "menu_costs",
    "shifts",
    # 판정 로그는 증빙보다 **먼저** 온다(자식 → 부모). TRUNCATE 는 CASCADE 라 순서가
    # 강제는 아니지만, 목록을 읽는 사람에게 의존 방향을 보여 준다.
    "manual_check_judgments",
    "manual_checks",
    "users",
    "staff",
    "stores",
    "attendance_correction_events",
    "attendance_corrections",
    "work_sessions",
    "attendance_manual_entries",
    "attendance_records",
    "payslips",
    "labor_rate_set",
    "holiday_calendar",
    "pending_writes",
    "autonomy_state",
    "grants_catalog_revisions",
    "grants_catalog",
    "labor_calcs",
    "grant_applications",
    "reviews",
    "review_replies",
    "campaigns",
    "orders",
    "forecasts",
    "locations",
    "audit_log",
    "driver_calls",
    "approved_action_steps",
    "outbox",
    "graph_resumes",
    "approval_requests",
    "graph_checkpoints",
    "graph_runs",
    "tenants",
)

DB_TENANT_A = "11111111-1111-1111-1111-111111111111"
DB_TENANT_B = "22222222-2222-2222-2222-222222222222"
DB_STORE_A = "aaaaaaaa-1111-1111-1111-111111111111"
DB_STORE_B = "bbbbbbbb-2222-2222-2222-222222222222"

# LangGraph가 saver.setup() 때만 만드는 사용자 checkpoint 표.  migration으로
# 고정된 표 목록과 분리해 ghost sensor가 ``setup`` 전의 정상 부재를 오탐하지 않게 한다.
_RUNTIME_DB_TABLES = ("checkpoint_blobs", "checkpoint_writes", "checkpoints")


def _pg_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(_ADMIN_DSN, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def _claim_db_or_fail(psycopg_module: Any) -> Any:
    """이 pytest 세션이 공유 DB 를 **혼자** 쓰는지 확정한다.

    🔒 반환한 연결을 **열어 둔 채로** 들고 있어야 자물쇠가 유지된다. 연결이 닫히는
       순간 PostgreSQL 이 advisory lock 을 자동으로 푼다 — 그래서 세션 스코프 픽스처의
       teardown 까지 살려 둔다.
    """

    lock_conn = psycopg_module.connect(_ADMIN_DSN, autocommit=True)
    row = lock_conn.execute("SELECT pg_try_advisory_lock(%s, %s)", _DB_SESSION_LOCK).fetchone()
    if row is not None and row[0]:
        return lock_conn

    holder = lock_conn.execute(
        "SELECT a.pid, to_char(a.backend_start, 'HH24:MI:SS')"
        " FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid"
        " WHERE l.locktype = 'advisory' AND l.classid = %s AND l.objid = %s AND l.granted",
        _DB_SESSION_LOCK,
    ).fetchone()
    lock_conn.close()
    who = f"pid {holder[0]} (시작 {holder[1]})" if holder else "다른 프로세스"
    pytest.fail(
        f"이 공유 테스트 DB 를 {who} 가 이미 잡고 있다 — pytest 세션 둘이 겹쳤다.\n\n"
        "  두 세션을 동시에 돌리면 한쪽의 `pg_migrated` 가 DROP SCHEMA public CASCADE 를\n"
        "  실행해 다른 쪽이 만든 표를 통째로 지운다. 그 실패는 무관한 테스트에서 무관한\n"
        "  모양으로 나타나므로 **코드 결함과 구별되지 않는다.**\n\n"
        "  → 먼저 돌던 세션이 끝난 뒤 다시 돌려라. 남은 유령이면 그 pid 를 종료한다.\n"
        "  → 병행이 꼭 필요하면 다른 DB 를 준다: STOREOS_TEST_ADMIN_DSN/APP_DSN"
    )
    raise AssertionError("unreachable")  # pragma: no cover - pytest.fail 이 먼저 던진다


@pytest.fixture(scope="session")
def pg_migrated() -> Iterator[bool]:
    if not _pg_available():
        # 감사 sec-tests-fidelity-6: PG 미가용 시 실 RLS 테스트가 silent skip되면 기본 suite에
        # 실 RLS 검증이 0건이 되어 cross-tenant 회귀가 거짓 GREEN으로 머지될 수 있다. CI는
        # STOREOS_REQUIRE_PG=1로 skip을 **실패**로 승격해 PG 게이트를 강제한다(로컬은 skip 유지).
        if os.environ.get("STOREOS_REQUIRE_PG", "").lower() in {"1", "true", "on"}:
            pytest.fail(
                "STOREOS_REQUIRE_PG=1인데 Postgres 미가용 — 실 RLS 보안 테스트가 skip될 수 없다"
                " (거짓 GREEN 방지). STOREOS_TEST_ADMIN_DSN/APP_DSN과 PG 서비스를 확인하라."
            )
        pytest.skip("local Postgres 미가용 (STOREOS_TEST_ADMIN_DSN) — Phase 2 DB 테스트 skip")
    import psycopg

    # 🔒 **부수기 전에 잡는다.** 이 줄이 DROP SCHEMA 뒤로 내려가면 자물쇠는 이미 부순
    #    뒤에 걸리므로 아무것도 막지 못한다 — 순서 자체가 계약이다.
    lock_conn = _claim_db_or_fail(psycopg)
    try:
        with psycopg.connect(_ADMIN_DSN, autocommit=True) as conn:
            conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            for sql_file in sorted(_MIGRATIONS.glob("*.sql")):
                conn.execute(sql_file.read_text(encoding="utf-8"))
            # Tests exercise the final post-cutover schema.  Production activates
            # these separately only after the previous revision is drained.
            for sql_file in sorted(_CONTRACTS.glob("*.sql")):
                conn.execute(sql_file.read_text(encoding="utf-8"))
        yield True
    finally:
        lock_conn.close()


#: 121개 표 중 **행이 있는 것만** 한 번의 왕복으로 찾는다.
#:
#: 🔴 예전에는 테스트마다 121개를 전부 `TRUNCATE` 했다. 실측(2026-08-23):
#:
#:      연결 + TRUNCATE 121개   **781ms**
#:      연결 재사용만            740ms   ← 비용은 연결이 아니라 TRUNCATE 자체다
#:      연결만                    21ms
#:      이 탐지 질의(빈 상태)      **2.7ms**
#:
#: 대부분의 테스트는 2~5개 표만 더럽힌다. 그런데 TRUNCATE 는 데이터가 없어도 표마다
#: ACCESS EXCLUSIVE 락과 카탈로그 작업을 하므로, 나머지 116개가 순수한 낭비였다.
#:
#: 🔒 **통계가 아니라 `EXISTS` 다.** `pg_stat_user_tables.n_live_tup` 은 지연·근사라
#:    더러운 표를 놓칠 수 있고, 놓치면 **테스트 격리가 조용히 깨진다** — 그 실패는
#:    다음 테스트에서 엉뚱한 모양으로 나타난다. `EXISTS` 는 첫 행에서 멈추므로 빈 표에서
#:    사실상 공짜이면서 정확하다.
_DIRTY_PROBE = " UNION ALL ".join(
    f"SELECT '{table}' WHERE EXISTS(SELECT 1 FROM {table})" for table in _DB_TABLES
)


@pytest.fixture
def clean_db(pg_migrated: bool) -> bool:
    """각 DB 테스트 전 **더럽혀진** 테넌트 표만 truncate (테스트 간 격리).

    ⚠️ `RESTART IDENTITY` 의 의미가 좁아졌다: 비어 있는 표는 시퀀스가 되돌지 않는다.
       graph_checkpoints와 agent_manager_action_choices의 순번은 더럽혀진 표를
       비울 때 되돌립니다. 시험은 전역 시작 숫자가 아니라 저장된 순서를 대조합니다.
    """
    import psycopg

    with psycopg.connect(_ADMIN_DSN, autocommit=True) as conn:
        dirty = [row[0] for row in conn.execute(_DIRTY_PROBE).fetchall()]
        # Runtime saver tables are absent on a fresh schema, so they cannot be
        # part of the static UNION probe above.  Once setup() creates them, they
        # are user data and must be truncated between tests just like migrated tables.
        for table in _RUNTIME_DB_TABLES:
            exists = conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0]
            if exists and conn.execute(f"SELECT EXISTS(SELECT 1 FROM {table})").fetchone()[0]:
                dirty.append(table)
        if dirty:
            # CASCADE 는 그대로 둔다 — 목록 밖에서 참조하는 표까지 비워야 FK 가 남지 않는다.
            conn.execute(f"TRUNCATE {', '.join(dirty)} RESTART IDENTITY CASCADE")
    return True


@pytest.fixture
def pg_admin(clean_db: bool) -> Iterator[Any]:
    """superuser 커넥션 — 시딩용(RLS 우회)."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(_ADMIN_DSN, row_factory=dict_row, autocommit=True) as conn:
        yield conn


@pytest.fixture
def app_conn_factory(clean_db: bool) -> Callable[[], Any]:
    """`app` role(NOBYPASSRLS) 커넥션 팩토리 — repo가 사용."""
    import psycopg

    def _factory() -> Any:
        return psycopg.connect(_APP_DSN)

    return _factory


@pytest.fixture
def sandbox_control_conn_factory(clean_db: bool) -> Callable[[], Any]:
    """`sandbox_control` role 커넥션 팩토리 — 제어 서비스의 요청 원장이 쓴다."""
    import psycopg

    def _factory() -> Any:
        return psycopg.connect(_SANDBOX_CONTROL_DSN)

    return _factory


@pytest.fixture
def pg_repo(app_conn_factory: Callable[[], Any]) -> Any:
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

    return PostgresStateRepository(app_conn_factory)


@pytest.fixture
def admin_conn_factory(clean_db: bool) -> Callable[[], Any]:
    """superuser(service-role 대체) 커넥션 팩토리 — 전역 자산 적재(RLS 우회) 경로."""
    import psycopg

    def _factory() -> Any:
        return psycopg.connect(_ADMIN_DSN)

    return _factory


@pytest.fixture
def platform_repo(admin_conn_factory: Callable[[], Any]) -> Any:
    """플랫폼 service-role repo — grants_catalog 등 전역(tenant_id NULL) 행 적재용."""
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

    return PostgresStateRepository(admin_conn_factory)


@pytest.fixture
def platform_scope() -> Any:
    """전역 자산 경로 — 테넌트 술어 없이(NoTenantScope) superuser 커넥션에서 전역 read/write."""
    from src.infrastructure.persistence.tenant_scope import NoTenantScope

    return NoTenantScope()


@pytest.fixture
def run_store(app_conn_factory: Callable[[], Any]) -> Any:
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

    return PostgresRunStateStore(app_conn_factory)


@pytest.fixture
def scope_a() -> Any:
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    return GucTenantScope(DB_TENANT_A)


# ───── Knowledge Plane (kp-db: PG16+AGE+pgvector) fixtures ─────
_KP_DSN = os.environ.get("KP_DATABASE_URL", "postgresql://kp:kp@127.0.0.1:5432/kp")


def _kp_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(_KP_DSN, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def _kp_fake_embed(text: str) -> list[float]:
    """결정론 토큰-백 임베딩(테스트용) — 공유 토큰이 많을수록 cosine 유사. 1536차원."""
    vec = [0.0] * 1536
    for tok in text.split():
        vec[abs(hash(tok)) % 1536] += 1.0
    return vec


@pytest.fixture
def kp_okf_adapter() -> Any:
    """AgeOKFAdapter(실 kp-db) + schema 보장 + 테스트 간 graph/embedding clean.

    미가용 시 skip — 단 STOREOS_REQUIRE_PG=1이면 fail로 승격(보안 스위트 silent-skip 차단).
    """
    if not _kp_available():
        if _require_pg():
            pytest.fail("STOREOS_REQUIRE_PG=1인데 kp-db 미가용 — OKF AGE(보안) 테스트 skip 불가")
        pytest.skip("kp-db(AGE) 미가용 (KP_DATABASE_URL) — OKF AGE 테스트 skip")
    import psycopg
    from src.infrastructure.okf.age_adapter import _GRAPH, AgeOKFAdapter

    def factory() -> Any:
        return psycopg.connect(_KP_DSN)

    adapter = AgeOKFAdapter(
        factory,
        embedder=_kp_fake_embed,
        writer_conn_factory=factory,
    )
    adapter.ensure_schema()
    with psycopg.connect(_KP_DSN, autocommit=True) as conn:
        conn.execute("LOAD 'age'")
        conn.execute("SET search_path = ag_catalog, public")
        conn.execute(
            f"SELECT * FROM cypher('{_GRAPH}', $$ MATCH (n) DETACH DELETE n $$) AS (v agtype)"
        )
        conn.execute("TRUNCATE okf_embeddings")
    return adapter


# kp_app(NOBYPASSRLS) reader role — 9B sec-okf-rls. service-role(superuser kp)는 RLS 우회.
_KP_APP_DSN = os.environ.get("KP_APP_DATABASE_URL", "postgresql://kp_app:kp_app@127.0.0.1:5432/kp")


def _apply_kp_migrations() -> None:
    """kp-db 마이그레이션을 **번호순 전부** 적용(멱등). superuser 경로.

    🔒 **파일 이름을 손으로 나열하지 않는다.** 예전엔 `0001`·`0002` 를 박아 뒀는데,
    그러면 새 마이그레이션을 추가해도 **아무 테스트도 그것을 적용하지 않는다** — 실패가
    아니라 침묵이다(0003 을 추가하다 실제로 밟을 뻔했다). 디렉터리를 읽어 정렬한다.
    """
    import psycopg

    mig = Path(__file__).resolve().parents[1] / "src/infrastructure/persistence/kp_migrations"
    files = sorted(mig.glob("[0-9]*.sql"))
    assert files, f"kp 마이그레이션을 하나도 못 찾았다: {mig}"
    with psycopg.connect(_KP_DSN, autocommit=True) as conn:
        conn.execute("LOAD 'age'")
        conn.execute("SET search_path = ag_catalog, public")
        for path in files:
            conn.execute(path.read_text(encoding="utf-8"))


def _require_pg() -> bool:
    return os.environ.get("STOREOS_REQUIRE_PG", "").lower() in {"1", "true", "on"}


@pytest.fixture
def kp_app_conn_factory() -> Any:
    """kp_app(NOBYPASSRLS) reader 팩토리 — 0001/0002 마이그레이션 적용 후. 미가용 시 skip/fail."""
    if not _kp_available():
        if _require_pg():
            pytest.fail("STOREOS_REQUIRE_PG=1인데 kp-db 미가용 — KP RLS 테스트가 skip될 수 없다")
        pytest.skip("kp-db 미가용 — KP RLS 테스트 skip")
    import psycopg

    _apply_kp_migrations()

    def factory() -> Any:
        return psycopg.connect(_KP_APP_DSN, autocommit=True)

    return factory


@pytest.fixture
def kp_writer_conn_factory() -> Any:
    """service-role(superuser) writer 커넥션 팩토리 — 전역/corpus 쓰기·시드(RLS 우회)."""
    if not _kp_available():
        if _require_pg():
            pytest.fail("STOREOS_REQUIRE_PG=1인데 kp-db 미가용")
        pytest.skip("kp-db 미가용 — KP RLS 테스트 skip")
    import psycopg

    def factory() -> Any:
        return psycopg.connect(_KP_DSN, autocommit=True)

    return factory


@pytest.fixture
def outbox_service(app_conn_factory: Callable[[], Any]) -> Any:
    from src.infrastructure.outbox.worker import OutboxService

    return OutboxService(app_conn_factory)


@pytest.fixture
def make_approval(pg_admin: Any) -> Callable[..., str]:
    """pending approval_requests 1행 시딩 → id 반환."""

    def _make(tenant_id: str, *, idem: str, run_id: str | None = None) -> str:
        appr_id = str(uuid.uuid4())
        resolved_run_id = run_id or str(uuid.uuid4())
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
            "VALUES (%s, %s, 0, 'created') "
            "ON CONFLICT (run_id) DO NOTHING",
            (resolved_run_id, tenant_id),
        )
        pg_admin.execute(
            "INSERT INTO approval_requests(id, tenant_id, run_id, tool_call_id, "
            "requester_actor_id, required_role, action_risk_tier, target_kind, target_id, "
            "action_hash, preview_hash, idempotency_key, status) "
            "VALUES (%s,%s,%s,%s,%s,'tenant','R3','okf',%s,'h','p',%s,'pending')",
            (
                appr_id,
                tenant_id,
                resolved_run_id,
                str(uuid.uuid4()),
                str(uuid.uuid4()),
                f"target-{appr_id}",
                idem,
            ),
        )
        return appr_id

    return _make


@pytest.fixture
def seed_tenants(pg_admin: Any) -> dict[str, str]:
    """테넌트 A/B + store A/B + sales 각 1행 시딩(superuser, RLS 우회)."""
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1'), (%s, %s, 'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO sales(id, tenant_id, store_id, amount) "
        "VALUES (gen_random_uuid(), %s, %s, 100), (gen_random_uuid(), %s, %s, 200)",
        (DB_TENANT_A, DB_STORE_A, DB_TENANT_B, DB_STORE_B),
    )
    return {
        "tenant_a": DB_TENANT_A,
        "tenant_b": DB_TENANT_B,
        "store_a": DB_STORE_A,
        "store_b": DB_STORE_B,
    }


def pytest_configure(config: pytest.Config) -> None:
    """live opt-in일 때만 `.env`의 provider 크레덴셜을 env로 올린다.

    ⚠️ **`pytest_collection_modifyitems`로는 늦다**(실측). live 테스트의
    `@pytest.mark.skipif(not os.environ.get("DEEPSEEK_API_KEY"))`는 **모듈 import 시점**,
    즉 수집 중에 평가된다. 수집이 끝난 뒤 env를 채우면 이미 skip이 확정돼 있다.

    평상시 스위트에는 올리지 않는다 — 개발자의 `.env`가 새어들면 머신마다 결과가 달라진다.
    `load_local_env`는 기존 env를 덮지 않고, allowlist(크레덴셜)만 통과시킨다.
    """
    if os.environ.get("STORE_OS_LIVE_TESTS") == "1":
        from src.infrastructure.composition import load_local_env

        load_local_env()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip_red = pytest.mark.skip(
        reason="awaiting_impl RED stub; activate when src implementation starts"
    )
    # `live`는 실 크레덴셜로 외부에 나가는 테스트다. 기본은 skip — opt-in이 아니면
    # CI가 조용히 실 API를 때리고 비용·rate limit·데이터 유출이 발생한다(PLAN_45 Phase 2.7).
    live_opt_in = os.environ.get("STORE_OS_LIVE_TESTS") == "1"
    skip_live = pytest.mark.skip(reason="live test; set STORE_OS_LIVE_TESTS=1 to opt in")
    for item in items:
        if item.get_closest_marker("awaiting_impl"):
            item.add_marker(skip_red)
        if not live_opt_in and item.get_closest_marker("live"):
            item.add_marker(skip_live)


@pytest.fixture
def make_actor() -> Callable[..., FakeActor]:
    def _make_actor(
        *,
        role: str = "tenant",
        tenant_id: str = "tenant-a",
        actor_id: str = "actor-1",
        store_scope: tuple[str, ...] = (),
    ) -> FakeActor:
        return FakeActor(id=actor_id, role=role, tenant_id=tenant_id, store_scope=store_scope)

    return _make_actor


@pytest.fixture
def fake_approval_gate() -> InMemoryApprovalGate:
    return InMemoryApprovalGate()
