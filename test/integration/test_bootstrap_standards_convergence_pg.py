"""Repeated default provisioning preserves first publication time and immutable content."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.bootstrap_standards import bootstrap_standards
from src.domain.errors import InvalidValue
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

pytestmark = pytest.mark.integration
_FIRST = datetime(2026, 8, 1, tzinfo=UTC)
_LATER = _FIRST + timedelta(days=1)


def _bootstrap(factory: Any, seed: dict[str, str], at: datetime | None, catalog: Any = None):
    return bootstrap_standards(
        tenant_id=seed["tenant_a"],
        store_id=seed["store_a"],
        industry="cafe",
        catalog=catalog if catalog is not None else JsonIndustryDefaults(),
        writer=PostgresStandardsWriter(factory),
        at=at,
    )


def _snapshot(admin: Any, seed: dict[str, str]) -> dict[str, Any]:
    return {
        "templates": admin.execute(
            "SELECT template_id::text,version,effective_from,content_sha256,created_by "
            "FROM operation_templates WHERE tenant_id=%s AND store_id=%s ORDER BY template_id",
            (seed["tenant_a"], seed["store_a"]),
        ).fetchall(),
        "groundings": admin.execute(
            "SELECT grounding_id::text,template_id::text,template_version,item_id,kind,"
            "default_source FROM work_item_groundings WHERE tenant_id=%s ORDER BY grounding_id",
            (seed["tenant_a"],),
        ).fetchall(),
    }


def _first_plan(factory: Any, admin: Any, seed: dict[str, str]):
    _bootstrap(factory, seed, _FIRST)
    row = _snapshot(admin, seed)["templates"][0]
    plan = PostgresWorkPlanRepository(factory).find_pinned(
        tenant_id=seed["tenant_a"],
        declaration_ref=f"template:{row['template_id']}@{row['version']}",
    )
    assert plan is not None
    return plan


@pytest.mark.parametrize("next_at", [None, _LATER])
def test_repeated_bootstrap_keeps_initial_time_digest_and_default_groundings(
    seed_tenants, pg_admin, admin_conn_factory, next_at
):
    first = _bootstrap(admin_conn_factory, seed_tenants, _FIRST)
    before = _snapshot(pg_admin, seed_tenants)
    again = _bootstrap(admin_conn_factory, seed_tenants, next_at)
    assert first and again == first
    assert _snapshot(pg_admin, seed_tenants) == before
    assert {row["effective_from"] for row in before["templates"]} == {_FIRST}
    assert len(before["groundings"]) == len(first)
    assert {row["kind"] for row in before["groundings"]} == {"default"}


def test_concurrent_first_bootstraps_converge_without_rewriting_the_winner(
    seed_tenants, pg_admin, admin_conn_factory
):
    barrier = Barrier(2)

    def invoke(at):
        barrier.wait(timeout=5)
        return _bootstrap(admin_conn_factory, seed_tenants, at)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(invoke, at) for at in (_FIRST, _LATER)]
        results = [future.result(timeout=20) for future in futures]
    assert results[0] and results[0] == results[1]
    before = _snapshot(pg_admin, seed_tenants)
    assert {row["effective_from"] for row in before["templates"]} <= {_FIRST, _LATER}
    assert len(before["groundings"]) == len(results[0])
    assert _bootstrap(admin_conn_factory, seed_tenants, _LATER + timedelta(days=1)) == results[0]
    assert _snapshot(pg_admin, seed_tenants) == before


@pytest.mark.parametrize("entrypoint", ["port", "shared_cursor"])
def test_regular_publication_still_rejects_a_different_effective_time(
    seed_tenants, pg_admin, admin_conn_factory, entrypoint
):
    plan = _first_plan(admin_conn_factory, pg_admin, seed_tenants)
    before = _snapshot(pg_admin, seed_tenants)
    later = replace(plan, effective_from=_LATER)
    with pytest.raises(InvalidValue, match="different content"):
        if entrypoint == "port":
            PostgresStandardsWriter(admin_conn_factory).plant(later)
        else:
            with (
                admin_conn_factory() as conn,
                conn.transaction(),
                conn.cursor(row_factory=dict_row) as cur,
            ):
                PostgresStandardsWriter.plant_in_transaction(cur, later)
    assert _snapshot(pg_admin, seed_tenants) == before


def test_bootstrap_rejects_changed_catalog_content_for_the_same_version(
    seed_tenants, pg_admin, admin_conn_factory
):
    _bootstrap(admin_conn_factory, seed_tenants, _FIRST)
    before = _snapshot(pg_admin, seed_tenants)

    class ChangedCatalog:
        def load(self, industry):
            return tuple(
                replace(item, label=f"Changed {item.label}")
                for item in JsonIndustryDefaults().load(industry)
            )

    with pytest.raises(InvalidValue, match="different content"):
        _bootstrap(admin_conn_factory, seed_tenants, _LATER, ChangedCatalog())
    assert _snapshot(pg_admin, seed_tenants) == before


def test_repeated_default_plant_rechecks_the_original_stored_effective_time(
    seed_tenants, pg_admin, admin_conn_factory, monkeypatch
):
    _bootstrap(admin_conn_factory, seed_tenants, _FIRST)
    before = _snapshot(pg_admin, seed_tenants)
    original = PostgresWorkPlanRepository.find_pinned_in_transaction

    def wrong_time(cur, **kwargs):
        saved = original(cur, **kwargs)
        assert saved is not None
        return replace(saved, effective_from=_LATER)

    monkeypatch.setattr(
        PostgresWorkPlanRepository, "find_pinned_in_transaction", staticmethod(wrong_time)
    )
    with pytest.raises(InvalidValue, match="stored declaration"):
        _bootstrap(admin_conn_factory, seed_tenants, _LATER)
    assert _snapshot(pg_admin, seed_tenants) == before


@pytest.mark.parametrize("invalid", ["manual", "later_version", "brand"])
def test_initial_time_preservation_is_limited_to_first_store_defaults(
    seed_tenants, pg_admin, admin_conn_factory, invalid
):
    plan = _first_plan(admin_conn_factory, pg_admin, seed_tenants)
    before = _snapshot(pg_admin, seed_tenants)
    if invalid == "manual":
        plan = replace(
            plan,
            items=tuple(
                replace(item, provisional=False, default_source=None) for item in plan.items
            ),
        )
    elif invalid == "later_version":
        plan = replace(plan, version=2)
    else:
        plan = replace(plan, store_id=None)
    with pytest.raises(InvalidValue, match="initial.*defaults"):
        PostgresStandardsWriter(admin_conn_factory).plant(
            plan, preserve_initial_effective_from=True
        )
    assert _snapshot(pg_admin, seed_tenants) == before
