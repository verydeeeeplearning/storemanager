"""Q03 attention admission: actual SQL fairness, a real process exit, and the raw-SQL guards.

PLAN70 8.4 removed the tests that drove the old K06 recheck handover and the recheck worker
(`PostgresManagerRecheckHandover`, `recheck_worker`). The claim adapter itself is the native
`PostgresManagerWakeupClaims`, so the tests that need only that adapter stay.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from src.domain.entities.manager_case import CaseChange
from src.domain.entities.wakeup_claim import hold_claim_for_attention
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import PostgresWakeupClaims

from test.conftest import _APP_DSN
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_next_check_owner_pg import _commitments, _resume, _seed
from test.integration.test_manager_wakeup_claims_pg import _claim, _row, _tx
from test.integration.test_manager_wakeup_claims_pg import due as due
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration
_ROOT = Path(__file__).resolve().parents[2]
_PAST_DUE = datetime(2026, 7, 14, 5, 0, tzinfo=UTC)


def _prepare_attention(app_conn_factory, tenant):
    [claimed] = _claim(app_conn_factory, tenant)
    with _tx(app_conn_factory, tenant) as cur:
        stored = PostgresWakeupClaims().save_in_transaction(
            cur,
            hold_claim_for_attention(claimed.stored.claim, error_code="owner_access_lost"),
            claimed.stored,
        )
    assert stored.claim.attention_attempts == 0 and stored.claim.attention_retry_at is None
    return stored


def _claim_one(adapter, tenant):
    return adapter.claim_due(
        tenant, owner="synthetic:q03-attention", lease_seconds=60, limit=1, max_attempts=3
    )


@pytest.mark.parametrize("limit", [1, 5])
def test_more_failing_attention_than_the_cap_does_not_starve_a_normal_due(
    pg_admin, app_conn_factory, seed_tenants, limit
):
    client, first_case = _seed(pg_admin, app_conn_factory, seed_tenants)
    tenant, store = first_case.tenant_id, first_case.store_id
    cases = [first_case]
    case_repo = PostgresManagerCaseRepository(app_conn_factory)
    for _index in range(1, 6):
        opened = make_case_change(tenant, store, source_fingerprint=uuid4().hex * 2)
        cases.append(
            case_repo.create(
                CaseChange(
                    case=replace(opened.case, lifecycle=CaseLifecycle.NEEDS_TAKEOVER, run_refs=()),
                    event=opened.event,
                ),
                GucTenantScope(tenant),
                store_id=store,
            )
        )
    commitments = []
    for index, case in enumerate(cases):
        _resume(
            client,
            case,
            (_PAST_DUE + timedelta(minutes=index)).isoformat(),
            key=f"q03-fair-resume:{index}",
        )
        [commitment] = _commitments(pg_admin, case.case_id)
        commitments.append(commitment)
    claims = PostgresWakeupClaims()
    with _tx(app_conn_factory, tenant) as cur:
        oldest = claims.claim_due_in_transaction(
            cur, tenant, owner="synthetic:first-five", lease_seconds=60, limit=5
        )
        assert len(oldest) == 5
        for selected in oldest:
            claims.save_in_transaction(
                cur,
                hold_claim_for_attention(selected.stored.claim, error_code="owner_access_lost"),
                selected.stored,
            )
    normal_id = str(commitments[-1]["commitment_id"])
    adapter = PostgresManagerWakeupClaims(app_conn_factory)
    seen_normal = []
    for _ in range(6):
        selected = adapter.claim_due(
            tenant, owner="synthetic:fair-restart", lease_seconds=60, limit=limit, max_attempts=3
        )
        for item in selected:
            # The old K06 handover (deleted in PLAN70 8.4) always failed here, which left the row
            # in attention. Claiming already persisted the admission, so the state is the same.
            if item.commitment.commitment_id == normal_id:
                seen_normal.append(item)
        if seen_normal:
            break
    assert len(seen_normal) == 1, (
        "five old failing attention rows must yield to the sixth normal due"
    )
    assert (
        seen_normal[0].claim.status.value,
        seen_normal[0].claim.claim_generation,
        seen_normal[0].claim.attempts,
    ) == ("claimed", 1, 1)
    for commitment in commitments[:-1]:
        row = _row(pg_admin, commitment["commitment_id"])
        assert (row["status"], row["attention_attempts"]) == ("attention", 1)
        assert row["run_id"] is None


def test_two_workers_skip_the_locked_occurrence_and_only_one_admission_commits(
    due, app_conn_factory, pg_admin
):
    tenant = due["tenant"]
    _prepare_attention(app_conn_factory, tenant)
    claims = PostgresWakeupClaims()
    with _tx(app_conn_factory, tenant) as held:
        [first] = claims.claim_due_in_transaction(
            held, tenant, owner="synthetic:a", lease_seconds=60, limit=1
        )
        assert _claim_one(PostgresManagerWakeupClaims(app_conn_factory), tenant) == []
    row = _row(pg_admin, due["commitment"]["commitment_id"])
    assert row["attention_attempts"] == 1 and row["version"] == first.stored.version
    assert _claim_one(PostgresManagerWakeupClaims(app_conn_factory), tenant) == []


_DIE_AFTER_ADMISSION = """
import os, psycopg, sys
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
adapter = PostgresManagerWakeupClaims(lambda: psycopg.connect(os.environ['Q03_ATTENTION_TEST_DSN']))
items = adapter.claim_due(sys.argv[1], owner='synthetic:dead-after-admission',
                         lease_seconds=60, limit=1, max_attempts=3)
if len(items) != 1 or items[0].claim.attention_attempts != 1:
    sys.exit(3)
os._exit(137)
"""


def test_a_real_process_exit_after_admission_cannot_replenish_the_retry_budget(
    due, app_conn_factory, pg_admin
):
    _prepare_attention(app_conn_factory, due["tenant"])
    with app_conn_factory() as conn:
        assert conn.execute("SELECT current_user").fetchone()[0] == "app"
    # ConnectionInfo.dsn omits the password; use the same explicit fixture config
    # as app_conn_factory for this local child, without logging its connection string.
    test_dsn = _APP_DSN
    child = subprocess.run(
        [sys.executable, "-c", _DIE_AFTER_ADMISSION, due["tenant"]],
        cwd=_ROOT,
        env={**os.environ, "Q03_ATTENTION_TEST_DSN": test_dsn},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert child.returncode == 137, child.stderr[-2000:]
    saved = _row(pg_admin, due["commitment"]["commitment_id"])
    assert (saved["status"], saved["attention_attempts"]) == ("attention", 1)
    assert saved["attention_retry_at"] is not None
    assert _claim_one(PostgresManagerWakeupClaims(app_conn_factory), due["tenant"]) == []


@pytest.mark.security
@pytest.mark.parametrize(
    "assignments",
    [
        "attention_attempts=2,attention_retry_at=clock_timestamp()+interval '60 seconds'",
        "attention_attempts=1,attention_retry_at=clock_timestamp()+interval '3601 seconds'",
        "attention_attempts=1,attention_retry_at=clock_timestamp()-interval '1 second'",
        "attention_attempts=1,attention_retry_at=clock_timestamp()+interval '60 seconds',"
        "attempts=4",
        "attention_attempts=1,attention_retry_at=clock_timestamp()+interval '60 seconds',"
        "claim_generation=4",
        "attention_attempts=1,attention_retry_at=clock_timestamp()+interval '60 seconds',"
        "error_code='changed'",
        "status='claimed',lease_owner='x',lease_until=clock_timestamp()+interval '60 seconds'",
    ],
)
def test_raw_sql_cannot_skip_budget_change_core_fields_or_set_arbitrary_retry(
    due, app_conn_factory, pg_admin, assignments
):
    _prepare_attention(app_conn_factory, due["tenant"])
    cid = due["commitment"]["commitment_id"]
    before = _row(pg_admin, cid)
    with pytest.raises(psycopg.Error), _tx(app_conn_factory, due["tenant"]) as cur:
        cur.execute(
            f"UPDATE agent_wakeup_claims SET {assignments},version=version+1,"
            "updated_at=clock_timestamp() WHERE commitment_id=%s",
            (cid,),
        )
    assert _row(pg_admin, cid) == before


@pytest.mark.security
def test_raw_sql_cannot_reset_or_early_retry_a_spent_admission(
    due, app_conn_factory, pg_admin, seed_tenants
):
    _prepare_attention(app_conn_factory, due["tenant"])
    [first] = _claim_one(PostgresManagerWakeupClaims(app_conn_factory), due["tenant"])
    cid = first.commitment.commitment_id
    before = _row(pg_admin, cid)
    for assignment in (
        "attention_attempts=0,attention_retry_at=NULL",
        "attention_attempts=2,attention_retry_at=clock_timestamp()+interval '60 seconds'",
    ):
        with pytest.raises(psycopg.Error), _tx(app_conn_factory, due["tenant"]) as cur:
            cur.execute(
                f"UPDATE agent_wakeup_claims SET {assignment},version=version+1,"
                "updated_at=clock_timestamp() WHERE commitment_id=%s",
                (cid,),
            )
    assert _row(pg_admin, cid) == before
    assert _claim_one(PostgresManagerWakeupClaims(app_conn_factory), seed_tenants["tenant_b"]) == []
    with _tx(app_conn_factory, seed_tenants["tenant_b"]) as cur:
        cur.execute("SELECT count(*) n FROM agent_wakeup_claims")
        assert cur.fetchone()["n"] == 0
