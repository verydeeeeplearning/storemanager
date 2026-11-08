"""Authored local-PG slice: synthetic fixture, scripted provider, real product state.

Requires STOREOS_FEATURE_EVAL_DATABASE=storeos_plan71_eval_* and three matching
explicit loopback test DSNs with STOREOS_REQUIRE_PG=1. Uses the existing
full manager composition fixture; no product code imports pytest or these helpers.
"""

import hashlib
import os
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import psycopg
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import EvalCandidateManifestV1, FeatureEvalCaseV1, ModelToolCall
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
)
from src.infrastructure.evaluation.feature_registry import load_feature_registry
from src.infrastructure.evaluation.manager_admission_scenario import (
    ADMISSION_ASSERTIONS,
    ManagerAdmissionScenario,
    TrustedManagerAdmissionFixture,
)
from src.infrastructure.evaluation.message_resend_scenario import (
    ACCEPTED_UNCHANGED,
    EDGE_CASE_ID,
    LINEAGE,
    MESSAGE_REPLAYED,
    NO_DISPATCH,
    NO_DUPLICATE_WORK,
    resend_edge_case,
)
from src.infrastructure.evaluation.product_path_runner import (
    DeclaredEffects,
    ProductPathScenario,
    TrustedProductPathFixture,
)
from src.infrastructure.evaluation.scenario_slot_ledger import build_scenario_slot_ledger

from test import conftest as pg_support
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    env as env,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_composition_pg import (
    wakeups as wakeups,
)
from test.integration.test_manager_agent_intake_mixed_pg import (
    edge_script,
    message_summary,
    resend_hooks,
)

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def isolated_migration(approved_database, targets, connect, migrate):
    """Check actual inherited fixture targets before allowing any reset/migration SQL."""
    loopback = {"127.0.0.1", "::1", "localhost"}
    if not approved_database or not approved_database.startswith("storeos_plan71_eval_"):
        raise PermissionDenied("explicit approved isolated evaluation database is required")
    parsed = []
    for role, dsn in targets:
        endpoint = urlsplit(dsn)
        options = parse_qs(endpoint.query)
        if (
            endpoint.scheme not in {"postgresql", "postgres"}
            or endpoint.hostname not in loopback
            or endpoint.username != role
            or endpoint.path != "/" + approved_database
            or set(options) - {"hostaddr"}
            or any(address not in {"127.0.0.1", "::1"} for address in options.get("hostaddr", []))
        ):
            raise PermissionDenied("migration target differs from approved local database/role")
        parsed.append((role, dsn))
    endpoints = set()
    for role, dsn in parsed:
        conn = connect(dsn, connect_timeout=2)
        try:
            info = conn.info
            if (
                info.host not in loopback
                or getattr(info, "hostaddr", "") not in {"127.0.0.1", "::1"}
                or info.dbname != approved_database
                or info.user != role
            ):
                raise PermissionDenied(
                    "actual migration endpoint is not the approved isolated target"
                )
            endpoints.add((info.hostaddr, info.port, info.dbname))
        finally:
            conn.close()
    if len(endpoints) != 1:
        raise PermissionDenied("admin/application migration endpoints differ")
    yield from migrate()


@pytest.fixture(scope="session")
def pg_migrated(request: pytest.FixtureRequest):
    # Validate before resolving the parent: its body includes DROP SCHEMA.
    approved = os.environ.get("STOREOS_FEATURE_EVAL_DATABASE", "")
    if not approved and os.environ.get("STOREOS_REQUIRE_PG", "").lower() not in {"1", "true", "on"}:
        pytest.skip("dedicated isolated manager admission evaluation profile is not configured")

    def inherited_migration():
        yield request.getfixturevalue("pg_migrated")

    yield from isolated_migration(
        approved,
        (
            ("postgres", pg_support._ADMIN_DSN),
            ("app", pg_support._APP_DSN),
            ("sandbox_control", pg_support._SANDBOX_CONTROL_DSN),
        ),
        psycopg.connect,
        inherited_migration,
    )


def digest_paths(paths):
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def scenario(production, kind):
    services, _, _, _, _, context, env = production
    catalog = load_feature_registry(
        ROOT / "docs/design/adlc-engine-application-design-20261010.json",
        ROOT / "docs/design/adlc-engine-feature-inventory-20261010.json",
    )
    source_digest = digest_paths((ROOT / "src").rglob("*.py"))
    dirty = subprocess.run(
        ["git", "diff", "HEAD", "--binary", "--", "src", "pyproject.toml", "uv.lock"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    dataset_digest = hashlib.sha256(("synthetic-manager-admission:" + kind).encode()).hexdigest()
    candidate = EvalCandidateManifestV1(
        source_tree_digest=source_digest,
        dirty_file_manifest_digest=hashlib.sha256(dirty + source_digest.encode()).hexdigest(),
        lockfile_digest=hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        schema_digest=digest_paths((ROOT / "src/infrastructure/persistence").rglob("*.sql")),
        runtime_artifact_ref="runtime:" + context.identity.executable_digest,
        model_profile_ref="model:scripted-deepseek-v4-flash",
        prompt_skill_digest=digest_paths(
            (ROOT / "src/infrastructure/agents/skills/manager").rglob("*.md")
        ),
        tool_registry_ref="tools:" + context.identity.tool_registry_version,
        policy_ref="policy:existing-manager-admission-fixture",
        dataset_content_digest=dataset_digest,
        dataset_vendor_version_pin="dataset:synthetic-v1",
        grader_version="grader:manager-admission-v1",
        environment_manifest=("env:isolated-local-pg",),
        substitution_manifest=("substitution:scripted-model", "substitution:synthetic-data"),
        baseline_candidate_ref="candidate:uncompared",
        preregistered_threshold_ref="threshold:case-only",
    )
    case = FeatureEvalCaseV1(
        case_id="view-001.admission." + ("normal" if kind == "normal" else "confirm-replay"),
        case_revision="admission-v1",
        view_key="view-001",
        canonical_ids=catalog.feature("view-001").canonical_ids,
        fixture_ref="fixture:synthetic-owner-message",
        initial_state_ref="fixture:no-accepted-message-work",
        authority_fixture_ref="fixture:current-manager-membership",
        clock_fixture_ref="fixture:db-clock",
        connector_behavior_ref="fixture:scripted-provider-real-local-gateway",
        expected_state_assertions=ADMISSION_ASSERTIONS[:2],
        forbidden_effect_assertions=ADMISSION_ASSERTIONS[2:]
        if kind == "edge"
        else ADMISSION_ASSERTIONS[3:],
        semantic_rubric_ref=None,
        no_judge_scope=True,
        dataset_content_digest=dataset_digest,
        retention_policy_ref="retention:synthetic-local-source",
        review_attestation_ref="review:local-test-composition",
    )
    principal = AuthenticatedEvalPrincipal(
        "principal:synthetic-owner-session",
        context.identity.tenant_id,
        "auth:trusted-test-composition",
    )
    identity = ProductIdentity(
        principal.tenant_id, env["access"].actor_id, env["access"].role, context.identity.store_id
    )
    database_name = urlsplit(pg_support._APP_DSN).path.removeprefix("/")
    fixture = TrustedManagerAdmissionFixture(
        principal=principal,
        case=case,
        candidate=candidate,
        environment_ref="env:isolated-local-pg",
        approval_ref="approval:synthetic-reviewed-local-executor",
        fixture_refs=case.fixture_refs,
        identity=identity,
        context=context,
        message_id=env["message"].message_id,
        database_name=database_name,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    gateway, calls = gateway_for(
        production,
        [
            ("", (ModelToolCall("manager_grant_context", {}, "grant-read"),)),
            (
                "",
                (
                    ModelToolCall(
                        "manager_propose_intents",
                        {
                            "items": [
                                {
                                    "kind": "task",
                                    "feature_id": "F06",
                                    "work_summary": "지원사업 확인",
                                }
                            ],
                            "goal_title": None,
                        },
                        "draft-one",
                    ),
                ),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer", {"text": "검토 초안을 만들었습니다."}, "answer-one"
                    ),
                ),
            ),
        ],
    )
    adapter = ManagerAdmissionScenario(
        fixture=fixture,
        app_factory=env["app"],
        intents=services.intents,
        assert_current=services.wakeups.assert_current,
        drive=lambda: drive(production, gateway),
    )
    runner = ApplicationScenarioRunner(
        registry=catalog.with_authored_cases((case,)),
        fixture_resolver=adapter,
        executors=(adapter.binding(),),
    )
    return runner, fixture, calls


@pytest.mark.parametrize("kind", ["normal", "edge"])
def test_real_product_admission_and_human_confirmation_replay_have_persisted_oracles(
    production, kind
):
    runner, fixture, calls = scenario(production, kind)
    result = runner.run(
        case=fixture.case,
        candidate=fixture.candidate,
        principal=fixture.principal,
        repetition_id="one",
        environment_ref=fixture.environment_ref,
    )
    assert result.passes(fixture.case)
    assert len(calls) == 3
    assert result.real_effects and not result.real_data and not result.real_model
    assert result.unknown_cost and result.judge_results == ()
    assert result.observed_state_ref.startswith("case:")
    assert result.receipt_refs[0].startswith("receipt:")
    # The real product-path run executes only its own extra case. The 142 design slots stay
    # unexecuted, and no manager workload becomes supported by this registration.
    assert runner.executed_case_ids == (fixture.case.case_id,)
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    counts = ledger.counts()
    assert (counts["executed"], counts["extra_executed"]) == (0, 1)
    assert [(e.case_id, e.state, e.passed) for e in ledger.extra_cases] == [
        (fixture.case.case_id, "executed", True)
    ]


def test_current_original_membership_revocation_prevents_any_provider_or_acceptance(production):
    runner, fixture, calls = scenario(production, "edge")
    env = production[-1]
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (fixture.identity.tenant_id, fixture.identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        runner.run(
            case=fixture.case,
            candidate=fixture.candidate,
            principal=fixture.principal,
            repetition_id="revoked",
            environment_ref=fixture.environment_ref,
        )
    assert calls == []
    assert runner.executed_case_ids == ()


def resend_edge_runner(production, *, judged=True, resend=None):
    """view-001.edge: 제품 경로 실행기. 접수 시나리오와 같은 신뢰된 조립 형식을 쓴다."""
    # feature_eval_support는 이 파일의 pg_migrated를 import하므로 순환을 피하려고 늦게 import한다.
    from test.integration.feature_eval_support import (
        SUBSTITUTIONS,
        admin_reader,
        build_candidate,
        dataset_digest,
        feature_catalog,
        isolated_database_name,
    )

    context, value = production[5], production[-1]
    admin, access = value["admin"], value["access"]
    hooks, held = resend_hooks(production, resend=resend)
    case = resend_edge_case(
        canonical_ids=feature_catalog().feature("view-001").canonical_ids,
        dataset_content_digest=dataset_digest("message-resend-edge"),
    )
    candidate = build_candidate(
        runtime_ref="runtime:" + context.identity.executable_digest,
        tool_registry_ref="tools:" + context.identity.tool_registry_version,
        label="message-resend-edge",
    )
    script = edge_script(production, hooks)
    if not judged:
        script = replace(script, judge=lambda probe: None)
    fixture = TrustedProductPathFixture(
        principal=AuthenticatedEvalPrincipal(
            "principal:synthetic-owner-session",
            access.tenant_id,
            "auth:trusted-test-composition",
        ),
        case=case,
        candidate=candidate,
        environment_ref="env:isolated-local-pg",
        approval_ref="approval:synthetic-reviewed-local-executor",
        database_name=isolated_database_name(),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        effects=DeclaredEffects(
            model="scripted", state_writes="isolated_local_pg", substitutions=SUBSTITUTIONS
        ),
    )

    def assert_current() -> None:
        row = admin.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND status='active'",
            (access.tenant_id, access.actor_id),
        ).fetchone()
        if row is None:
            raise PermissionDenied("the accepting owner is no longer an active member")

    adapter = ProductPathScenario(
        fixture=fixture,
        reader=lambda: admin_reader(admin),
        script=script,
        assert_current=assert_current,
    )
    runner = ApplicationScenarioRunner(
        registry=feature_catalog().with_authored_cases((case,)),
        fixture_resolver=adapter,
        executors=(adapter.binding(),),
    )
    return runner, fixture, held["calls"]


def run_resend(runner, fixture):
    return runner.run(
        case=fixture.case,
        candidate=fixture.candidate,
        principal=fixture.principal,
        repetition_id="one",
        environment_ref=fixture.environment_ref,
    )


def edge_slot(runner):
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    [slot] = [s for s in ledger.slots if s.case_id == EDGE_CASE_ID]
    return (slot.state, slot.passed), ledger.counts()


def test_view_001_edge_resend_after_response_loss_keeps_accepted_count_with_persisted_oracles(
    production,
):
    runner, fixture, calls = resend_edge_runner(production)
    result = run_resend(runner, fixture)

    assert result.passes(fixture.case), (result.oracle_results, result.error_codes)
    assert {r.assertion_ref: r.status for r in result.oracle_results} == dict.fromkeys(
        (MESSAGE_REPLAYED, ACCEPTED_UNCHANGED, LINEAGE, NO_DUPLICATE_WORK, NO_DISPATCH), "passed"
    )
    assert result.real_effects and not result.real_data and not result.real_model
    assert result.unknown_cost and result.judge_results == ()
    assert result.observed_state_ref.startswith("state:")
    # 첫 확인, 재전송된 메시지, 재전송된 확인 영수증이 모두 증거로 남는다.
    assert len(result.receipt_refs) == 3
    assert all(ref.startswith("receipt:") for ref in result.receipt_refs)
    # 답변 저장 뒤 종료하며 재전송과 재배달에서 모델을 더 부르지 않는다.
    assert len(calls) == 3
    slot, counts = edge_slot(runner)
    assert slot == ("executed", True)
    # 142개 설계 슬롯 중 이 시나리오가 실행한 것은 view-001.edge 하나뿐이다.
    assert (counts["executed"], counts["extra_executed"]) == (1, 0)


def test_view_001_edge_fails_instead_of_passing_when_the_resend_creates_a_new_message(production):
    from test.integration.test_manager_conversations_pg import append_text

    value = production[-1]

    def as_new_message():
        version = value["admin"].execute("SELECT max(version) AS v FROM agent_conversations")
        receipt = append_text(
            value,
            expected_version=version.fetchone()["v"],
            idempotency_key="not-the-original-key",
            client_message_id=str(uuid4()),
            now=datetime.now(UTC),
        )
        return message_summary(receipt)

    runner, fixture, _ = resend_edge_runner(production, resend=as_new_message)
    result = run_resend(runner, fixture)

    statuses = {r.assertion_ref: r.status for r in result.oracle_results}
    assert statuses[MESSAGE_REPLAYED] == "failed" and statuses[NO_DUPLICATE_WORK] == "failed"
    assert not result.passes(fixture.case)
    assert edge_slot(runner)[0] == ("executed", False)


def test_view_001_edge_driving_the_resend_without_reading_state_executes_nothing(production):
    runner, fixture, _ = resend_edge_runner(production, judged=False)
    result = run_resend(runner, fixture)

    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert not result.passes(fixture.case)
    assert edge_slot(runner)[0] == ("authored", None)


def test_view_001_edge_revoked_membership_stops_before_any_provider_call(production):
    runner, fixture, calls = resend_edge_runner(production)
    value = production[-1]
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (value["access"].tenant_id, value["access"].actor_id),
    )
    with pytest.raises(PermissionDenied):
        run_resend(runner, fixture)
    assert calls == []
    assert runner.executed_case_ids == ()
