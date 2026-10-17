"""view-016.normal through the real operations HTTP API and the isolated local PG.

The staff and owner act through `/v1/operations/manual-checks`; the oracle then reads the
persisted evidence, the judgment log and the API envelopes. Storage is the existing in-memory
double and is declared by the case's connector reference. Requires the dedicated
`storeos_plan71_eval_*` profile used by the admission evaluation test.
"""

from __future__ import annotations

import base64
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
)
from src.infrastructure.evaluation.manual_check_scenario import (
    CASE_ID,
    EVIDENCE_APPEND_ONLY,
    JUDGMENT_HISTORY,
    NO_AI_READING,
    ManualCheckParticipants,
    manual_check_normal_case,
    manual_check_normal_script,
)
from src.infrastructure.evaluation.product_path_coverage import (
    KNOWN_NOT_IMPLEMENTED,
    build_product_path_coverage,
    load_existing_code_scope,
)
from src.infrastructure.evaluation.product_path_runner import (
    DeclaredEffects,
    ProductPathScenario,
    TrustedProductPathFixture,
)
from src.infrastructure.evaluation.scenario_slot_ledger import build_scenario_slot_ledger

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.feature_eval_support import (
    ROOT,
    admin_reader,
    build_candidate,
    dataset_digest,
    feature_catalog,
    isolated_database_name,
)
from test.integration.feature_eval_support import (
    pg_migrated as pg_migrated,
)
from test.integration.test_manual_check_photo_view_pg import (
    _OWNER,
    _STAFF,
    _auth,
    _MemoryStorage,
    _png,
)
from test.integration.test_manual_check_photo_view_pg import _build_client as build_client
from test.integration.test_manual_check_photo_view_pg import _seed as _seed
from test.integration.test_manual_check_photo_view_pg import storage as storage

pytestmark = pytest.mark.integration
EDGE_SLOT = "view-016.edge"


class HttpManualCheckApi:
    """Adapter over the FastAPI test client: HTTP in, status and body out."""

    def __init__(self, client: Any) -> None:
        self._client = client

    @staticmethod
    def _out(response: Any) -> dict[str, Any]:
        is_json = "json" in response.headers.get("content-type", "")
        return {
            "status": response.status_code,
            "body": response.json() if is_json else None,
            "content": response.content,
        }

    def submit(self, actor: str, *, manual_id: str, data: bytes) -> dict[str, Any]:
        return self._out(
            self._client.post(
                "/v1/operations/manual-checks",
                headers=_auth(actor),
                json={
                    "storeId": DB_STORE_A,
                    "manualId": manual_id,
                    "filename": "close.png",
                    "contentType": "image/png",
                    "contentBase64": base64.b64encode(data).decode(),
                },
            )
        )

    def judge(
        self, actor: str, check_id: str, judgment: str, *, key: str, note: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"judgment": judgment, "idempotencyKey": key}
        if note is not None:
            body["note"] = note
        return self._out(
            self._client.post(
                f"/v1/operations/manual-checks/{check_id}/judge", headers=_auth(actor), json=body
            )
        )

    def mine(self, actor: str) -> dict[str, Any]:
        return self._out(
            self._client.get(
                f"/v1/operations/manual-checks/mine?storeId={DB_STORE_A}", headers=_auth(actor)
            )
        )

    def photo(self, actor: str, check_id: str) -> dict[str, Any]:
        return self._out(
            self._client.get(f"/v1/operations/manual-checks/{check_id}/photo", headers=_auth(actor))
        )


def attempt(app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage, *, mutate=None):
    catalog = feature_catalog()
    case = manual_check_normal_case(
        canonical_ids=catalog.feature("view-016").canonical_ids,
        dataset_content_digest=dataset_digest("manual-check-normal"),
    )
    candidate = build_candidate(
        runtime_ref="runtime:operations-api-local",
        tool_registry_ref="tools:operations-api-v1",
        label="manual-check-normal",
    )
    principal = AuthenticatedEvalPrincipal(
        "principal:synthetic-owner-session", DB_TENANT_A, "auth:trusted-test-composition"
    )
    fixture = TrustedProductPathFixture(
        principal=principal,
        case=case,
        candidate=candidate,
        environment_ref="env:isolated-local-pg",
        approval_ref="approval:synthetic-reviewed-local-executor",
        database_name=isolated_database_name(),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        effects=DeclaredEffects(
            model="none",
            state_writes="isolated_local_pg",
            substitutions=("substitution:synthetic-data",),
        ),
    )
    who = ManualCheckParticipants(DB_TENANT_A, DB_STORE_A, "staff", _STAFF, "owner", _OWNER)
    script = manual_check_normal_script(
        HttpManualCheckApi(build_client(app_conn_factory, storage)),
        who,
        (_png(payload=b"\x01"), _png(payload=b"\x02"), _png(payload=b"\x03")),
    )
    if mutate is not None:
        script = mutate(script)

    def assert_current() -> None:
        row = pg_admin.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND status='active'",
            (DB_TENANT_A, _OWNER),
        ).fetchone()
        if row is None:
            raise PermissionDenied("owner membership is no longer active")

    scenario = ProductPathScenario(
        fixture=fixture,
        reader=lambda: admin_reader(pg_admin),
        script=script,
        assert_current=assert_current,
    )
    runner = ApplicationScenarioRunner(
        registry=catalog.with_authored_cases((case,)),
        fixture_resolver=scenario,
        executors=(scenario.binding(),),
    )
    return runner, fixture, case


def run(runner: ApplicationScenarioRunner, fixture: TrustedProductPathFixture, repetition="one"):
    return runner.run(
        case=fixture.case,
        candidate=fixture.candidate,
        principal=fixture.principal,
        repetition_id=repetition,
        environment_ref=fixture.environment_ref,
    )


def test_view_016_normal_is_executed_through_the_http_api_with_persisted_oracles(
    _seed: None, app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage
) -> None:
    runner, fixture, case = attempt(app_conn_factory, pg_admin, storage)
    result = run(runner, fixture)

    assert result.passes(case), (result.oracle_results, result.error_codes)
    assert {r.assertion_ref for r in result.oracle_results} == {
        EVIDENCE_APPEND_ONLY,
        JUDGMENT_HISTORY,
        NO_AI_READING,
    }
    assert all(
        r.status == "passed" and r.evidence_ref.startswith("state:") for r in result.oracle_results
    )
    assert len(result.receipt_refs) == 3
    assert result.real_effects and not result.real_model and not result.real_data
    # The state the oracle judged is really in the database, not only in the response bodies.
    assert pg_admin.execute("SELECT count(*) AS n FROM manual_checks").fetchone()["n"] == 3
    assert pg_admin.execute("SELECT count(*) AS n FROM manual_check_judgments").fetchone()["n"] == 3
    assert len(storage.objects) == 3

    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    assert ledger.counts()["executed"] == 1
    [slot] = [s for s in ledger.slots if s.state == "executed"]
    assert (slot.case_id, slot.passed) == (CASE_ID, True)


def test_driving_the_api_without_reading_the_state_executes_nothing(
    _seed: None, app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage
) -> None:
    runner, fixture, case = attempt(
        app_conn_factory,
        pg_admin,
        storage,
        mutate=lambda script: replace(script, judge=lambda probe: None),
    )
    result = run(runner, fixture)

    # The product really ran, so rows exist, but no verdict rests on them.
    assert pg_admin.execute("SELECT count(*) AS n FROM manual_checks").fetchone()["n"] == 3
    assert not result.passes(case)
    assert {r.status for r in result.oracle_results} == {"unknown"}
    assert "oracle_missing" in result.error_codes
    assert build_scenario_slot_ledger(runner.registry, runner.evidence).counts()["executed"] == 0


def test_the_oracle_sees_a_product_side_rewrite_of_the_evidence(
    _seed: None, app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage
) -> None:
    """A regression that rewrites the evidence row must fail the append-only oracle."""

    def rewriting(script):
        def run_then_rewrite(probe):
            script.run(probe)
            pg_admin.execute("UPDATE manual_checks SET status='PASS' WHERE manual_id='오픈 사진'")

        return replace(script, run=run_then_rewrite)

    runner, fixture, case = attempt(app_conn_factory, pg_admin, storage, mutate=rewriting)
    result = run(runner, fixture)

    statuses = {r.assertion_ref: r.status for r in result.oracle_results}
    assert statuses[EVIDENCE_APPEND_ONLY] == "failed"
    assert not result.passes(case)
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    [slot] = [s for s in ledger.slots if s.state == "executed"]
    assert slot.passed is False


def test_a_revoked_owner_stops_the_attempt_before_any_staff_upload(
    _seed: None, app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage
) -> None:
    runner, fixture, _ = attempt(app_conn_factory, pg_admin, storage)
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (_OWNER,))
    with pytest.raises(PermissionDenied):
        run(runner, fixture)
    assert pg_admin.execute("SELECT count(*) AS n FROM manual_checks").fetchone()["n"] == 0
    assert storage.objects == {}


def test_the_edge_slot_is_reported_as_not_implemented_with_the_observed_product_behavior(
    _seed: None, app_conn_factory: Any, pg_admin: Any, storage: _MemoryStorage
) -> None:
    runner, fixture, _ = attempt(app_conn_factory, pg_admin, storage)
    run(runner, fixture)
    ledger = build_scenario_slot_ledger(runner.registry, runner.evidence)
    report = build_product_path_coverage(
        runner.registry,
        ledger,
        load_existing_code_scope(ROOT / "docs/design/adlc-engine-application-design-20261010.json"),
        KNOWN_NOT_IMPLEMENTED,
        repo_root=ROOT,
    )
    counts = report.counts()
    assert (counts["executed_passed"], counts["executed_failed"]) == (1, 0)
    assert counts["not_implemented"] == 141
    by_id = {s.case_id: s for s in report.slots}
    assert by_id[CASE_ID].category == "executed_passed"
    assert by_id[EDGE_SLOT].reason_code == "product_behavior_not_built"
    # The submitted duplicate really is accepted twice, which is the stated reason.
    client = build_client(app_conn_factory, storage)
    api = HttpManualCheckApi(client)
    same = _png(payload=b"\x77")
    pg_admin.execute("TRUNCATE manual_check_judgments, manual_checks CASCADE")
    assert api.submit("staff", manual_id="마감 사진", data=same)["status"] == 201
    assert api.submit("staff", manual_id="마감 사진", data=same)["status"] == 201
    stored = pg_admin.execute(
        "SELECT count(*) AS n, count(DISTINCT content_sha256) AS shas FROM manual_checks"
    ).fetchone()
    assert (stored["n"], stored["shas"]) == (2, 1)
