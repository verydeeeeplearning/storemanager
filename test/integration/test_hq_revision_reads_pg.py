"""Real HQ read APIs separate execution-effective declarations from revision heads."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkGate
from src.domain.entities.work_plan_draft import WorkPlanDraft
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operation_standards import ManualPlanBody
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

from test.conftest import _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_hq_work_plan_authoring_pg import _body

pytestmark = pytest.mark.integration
ROOT = "/v1/operations/standards"
STORE_A2 = "aaaaaaaa-2222-4444-8888-aaaaaaaaaaaa"


@pytest.fixture
def reads(seed_tenants, pg_admin, admin_conn_factory, monkeypatch):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,%s)", (STORE_A2, DB_TENANT_A, "A2")
    )
    identities = {
        "hq": ProductIdentity(DB_TENANT_A, "read-hq", "hq_admin"),
        "owner": ProductIdentity(DB_TENANT_A, "read-owner", "owner"),
        "bound": ProductIdentity(DB_TENANT_A, "read-bound", "hq_admin", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, "read-manager", "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, "read-staff", "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, "read-auditor", "auditor"),
        "foreign": ProductIdentity(DB_TENANT_B, "read-foreign", "hq_admin"),
    }
    for identity in identities.values():
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                identity.tenant_id,
                identity.actor_id,
                identity.store_id,
                identity.role,
                "active",
            ),
        )
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    app = create_app(
        product_identity_resolver=lambda token: identities[token],
        plan40_feature_flags=Plan40FeatureFlags({"F02_OPERATION_SESSIONS": True}),
    )

    def plant(plan):
        PostgresStandardsWriter(admin_conn_factory).plant(plan)
        return plan

    with TestClient(app, headers={"Authorization": "Bearer hq"}) as client:
        yield client, plant


def plan(*, store=None, version=1, at=None, tenant=DB_TENANT_A):
    body = _body("First source item")
    body["operationKind"] = "open"
    first = dict(body["items"][0], itemId="z-first")
    body["items"] = [
        first,
        dict(first, itemId="a-second", label="Second source item", dependsOn=["z-first"]),
    ]
    return WorkPlanDraft(
        tenant_id=tenant,
        draft_id=str(uuid4()),
        template_id=str(uuid5(NAMESPACE_URL, f"{tenant}:{store}:open")),
        store_id=store,
        base_version=version - 1,
        revision=1,
        body=ManualPlanBody.model_validate(body).domain(),
        created_by="source-author",
    ).candidate(effective_from=at or datetime(2000, 1, 1, tzinfo=UTC))


def source_url(value):
    return f"{ROOT}/sources/{value.template_id}/{value.version}"


def test_empty_head_is_explicit_and_performs_no_authoring_writes(reads, pg_admin):
    client, _ = reads
    for params in ({"operationKind": "open"}, {"operationKind": "open", "storeId": DB_STORE_A}):
        response = client.get(f"{ROOT}/head", params=params)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["head"] is None and result["effective"] is None
        assert result["layer"] == "none" and result["overridden"] is False
        assert result["storeId"] == params.get("storeId")
        assert datetime.fromisoformat(result["observedAt"]).tzinfo is not None
    for table in (
        "operation_templates",
        "hq_work_plan_drafts",
        "hq_work_plan_reviews",
        "hq_work_plan_publications",
    ):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


@pytest.mark.parametrize("actor", ["hq", "owner"])
def test_future_head_and_historical_source_are_separate_from_current(reads, actor):
    client, plant = reads
    current = plant(plan())
    future = plant(plan(version=2, at=datetime.now(UTC) + timedelta(days=365)))
    response = client.get(
        f"{ROOT}/head",
        params={"operationKind": "open"},
        headers={"Authorization": f"Bearer {actor}"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["head"]["templateVersion"] == 2
    assert result["effective"]["templateVersion"] == 1
    assert result["effective"]["declaration"]["contentSha256"] == current.content_sha256
    assert result["head"]["declaration"]["contentSha256"] == future.content_sha256
    assert result["layer"] == "brand"
    historical = client.get(source_url(current))
    assert historical.status_code == 200, historical.text
    original = historical.json()
    assert [item["itemId"] for item in original["declaration"]["items"]] == ["z-first", "a-second"]
    assert original["unsupportedFields"] == []
    body = ManualPlanBody.model_validate(original["manualBody"]).domain()
    reconstructed = WorkPlanDraft(
        tenant_id=current.tenant_id,
        draft_id=str(uuid4()),
        template_id=current.template_id,
        store_id=current.store_id,
        base_version=current.version - 1,
        revision=1,
        body=body,
        created_by="different-draft-author",
    ).candidate(effective_from=current.effective_from)
    assert reconstructed.canonical_payload() == current.canonical_payload()
    assert reconstructed.content_sha256 == current.content_sha256


def test_store_selection_reports_inheritance_then_override_and_future_only_head(reads):
    client, plant = reads
    brand = plant(plan())
    inherited = client.get(f"{ROOT}/head", params={"operationKind": "open", "storeId": DB_STORE_A})
    assert inherited.status_code == 200, inherited.text
    assert inherited.json()["head"] is None
    assert inherited.json()["effective"]["templateId"] == brand.template_id
    assert inherited.json()["layer"] == "brand"
    future = plant(plan(store=DB_STORE_A, at=datetime.now(UTC) + timedelta(days=365)))
    selected = client.get(
        f"{ROOT}/head", params={"operationKind": "open", "storeId": DB_STORE_A}
    ).json()
    assert selected["head"]["templateId"] == future.template_id
    assert selected["effective"]["templateId"] == brand.template_id
    assert selected["overridden"] is False
    local = plant(plan(store=DB_STORE_A, version=2))
    selected = client.get(
        f"{ROOT}/head", params={"operationKind": "open", "storeId": DB_STORE_A}
    ).json()
    assert selected["head"]["templateVersion"] == 2
    assert selected["effective"]["templateId"] == local.template_id
    assert selected["layer"] == "store" and selected["overridden"] is True


def test_backdated_highest_version_does_not_replace_later_effective_date(reads):
    client, plant = reads
    plant(plan())
    plant(plan(version=2, at=datetime(1999, 1, 1, tzinfo=UTC)))
    response = client.get(f"{ROOT}/head", params={"operationKind": "open"})
    assert response.status_code == 200, response.text
    assert response.json()["head"]["templateVersion"] == 2
    assert response.json()["effective"]["templateVersion"] == 1


@pytest.mark.parametrize(
    "patch,unsupported",
    [
        ({"gates": (WorkGate("g1", "manual evaluation required", "warn"),)}, ["gates"]),
        ({"recurrence": Recurrence.DAILY}, ["recurrence"]),
        ({"recurrence_expr": "custom-expression"}, ["recurrenceExpr"]),
        ({"trigger_kind": TriggerKind.MANUAL}, ["triggerKind"]),
        ({"anchor": Anchor.BACKWARD}, ["anchor"]),
        ({"lead_days": (1, 7)}, ["leadDays"]),
    ],
)
def test_nonmanual_options_remain_visible_and_are_not_silently_lost(reads, patch, unsupported):
    client, plant = reads
    original = plant(replace(plan(), **patch))
    response = client.get(source_url(original))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["manualBody"] is None
    assert result["unsupportedFields"] == unsupported
    assert result["declaration"]["contentSha256"] == original.content_sha256
    for field in unsupported:
        assert result["declaration"][field] is not None


def test_provisional_origin_is_preserved_and_not_promoted_to_manual_fact(reads):
    client, plant = reads
    original = plan()
    original = plant(
        replace(
            original,
            items=(
                replace(original.items[0], provisional=True, default_source="catalog:synthetic"),
                original.items[1],
            ),
        )
    )
    response = client.get(source_url(original))
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["manualBody"] is None
    assert value["unsupportedFields"] == [
        "items.z-first.provisional",
        "items.z-first.defaultSource",
    ]
    assert value["declaration"]["items"][0]["provisional"] is True
    assert value["declaration"]["items"][0]["defaultSource"] == "catalog:synthetic"


@pytest.mark.parametrize("actor", ["manager", "staff", "auditor"])
def test_non_hq_roles_cannot_read_authoring_heads_or_sources(reads, actor):
    client, plant = reads
    original = plant(plan())
    headers = {"Authorization": f"Bearer {actor}"}
    assert (
        client.get(f"{ROOT}/head", params={"operationKind": "open"}, headers=headers).status_code
        == 403
    )
    assert client.get(source_url(original), headers=headers).status_code == 403


def test_source_checks_its_actual_store_for_bound_identity_and_tenant(reads):
    client, plant = reads
    brand, own, other, foreign = (
        plant(plan()),
        plant(plan(store=DB_STORE_A)),
        plant(plan(store=STORE_A2)),
        plant(plan(store=DB_STORE_B, tenant=DB_TENANT_B)),
    )
    bound = {"Authorization": "Bearer bound"}
    for allowed in (brand, own):
        assert client.get(source_url(allowed), headers=bound).status_code == 200
    assert client.get(source_url(other), headers=bound).status_code == 403
    assert (
        client.get(
            f"{ROOT}/head", params={"operationKind": "open", "storeId": STORE_A2}, headers=bound
        ).status_code
        == 403
    )
    assert client.get(source_url(foreign)).status_code == 404
    assert (
        client.get(
            f"{ROOT}/head", params={"operationKind": "open", "storeId": DB_STORE_B}
        ).status_code
        == 403
    )
    assert (
        client.get(source_url(foreign), headers={"Authorization": "Bearer foreign"}).status_code
        == 200
    )


def test_revocation_blocks_reading_previously_accessible_source(reads, pg_admin):
    client, plant = reads
    original = plant(plan())
    assert client.get(source_url(original)).status_code == 200
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='read-hq'")
    assert client.get(source_url(original)).status_code == 403
    assert client.get(f"{ROOT}/head", params={"operationKind": "open"}).status_code == 403


def test_missing_source_invalid_version_and_invalid_kind_are_distinct(reads):
    client, _ = reads
    assert client.get(f"{ROOT}/sources/{uuid4()}/1").status_code == 404
    assert client.get(f"{ROOT}/sources/{uuid4()}/0").status_code == 422
    assert client.get(f"{ROOT}/head", params={"operationKind": ""}).status_code == 422


def test_future_only_brand_has_a_revision_head_but_no_effective_declaration(reads):
    client, plant = reads
    future = plant(plan(at=datetime.now(UTC) + timedelta(days=365)))
    response = client.get(f"{ROOT}/head", params={"operationKind": "open"})
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["head"]["templateId"] == future.template_id
    assert value["effective"] is None and value["layer"] == "none"


def test_read_rejects_a_body_that_no_longer_matches_the_stored_declaration_sha(reads, pg_admin):
    client, plant = reads
    original = plant(plan())
    # This unexecuted/undistributed legacy source is not sealed yet. A late item
    # exposes why readback must compare computed canonical content to DB SHA.
    pg_admin.execute(
        "INSERT INTO operation_template_items(tenant_id,store_id,template_id,"
        "template_version,item_id,label,required_role,due_offset_minutes,severity_on_miss,"
        "allowed_evidence_kinds,minimum_evidence_count,acknowledgment_required,privacy_class,"
        "declaration_position) SELECT tenant_id,store_id,template_id,template_version,'late',"
        "label,required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
        "minimum_evidence_count,acknowledgment_required,privacy_class,2 "
        "FROM operation_template_items WHERE item_id='z-first'"
    )
    assert client.get(source_url(original)).status_code == 409
    assert client.get(f"{ROOT}/head", params={"operationKind": "open"}).status_code == 409


def test_lossy_manual_converter_is_detected_by_canonical_roundtrip(reads, monkeypatch):
    client, plant = reads
    original = plant(plan())
    candidate = WorkPlanDraft.candidate

    def reverse_items(self, **kwargs):
        produced = candidate(self, **kwargs)
        return replace(produced, items=tuple(reversed(produced.items)))

    monkeypatch.setattr(WorkPlanDraft, "candidate", reverse_items)
    response = client.get(source_url(original))
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["manualBody"] is None and value["unsupportedFields"] == ["items"]
    assert [item["itemId"] for item in value["declaration"]["items"]] == ["z-first", "a-second"]
    assert value["declaration"]["contentSha256"] == original.content_sha256
