"""Rolling-write contract for executable-bound runtime JSON."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.types.json import Jsonb
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION

from test.builders import make_identity, make_policy
from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DIGEST = "sha256:" + "a" * 64
#: 🔴 **디렉터리 전체다.** 예전에는 `0048` 하나만 다시 적용해서, 이 파일이 teardown 을
#:   마치면 DB 에 **v3 시절 함수**가 남았다. 그 뒤에 도는 모든 PG 테스트가 그 낡은 가드를
#:   보고 실패했고(2026-08-22 실측 39건), 증상은 이 파일과 아무 상관 없어 보였다 —
#:   세션 스코프 스키마를 건드리는 fixture 는 **자기가 되돌리는 범위**가 곧 계약이다.
_CONTRACTS = tuple(sorted(Path("src/infrastructure/persistence/contracts").glob("*.sql")))


def _drop_contract(pg_admin) -> None:
    for table, trigger in (
        ("graph_runs", "graph_runs_executable_digest_guard"),
        ("model_versions", "model_versions_executable_digest_guard"),
        ("runtime_canary_assignments", "runtime_canary_executable_digest_guard"),
        ("promotion_proposals", "promotion_proposals_executable_digest_guard"),
        ("automation_registry", "automation_registry_executable_digest_guard"),
        ("deep_agent_jobs", "deep_agent_executable_digest_guard"),
        ("deep_agent_jobs", "deep_agent_executable_digest_immutable"),
    ):
        pg_admin.execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
    for function in (
        "enforce_graph_run_executable_digest",
        "enforce_runtime_executable_digest_columns",
        "enforce_deep_agent_executable_digest",
        "enforce_deep_agent_executable_digest_update",
    ):
        pg_admin.execute(f"DROP FUNCTION IF EXISTS {function}()")


def _apply_contract(pg_admin) -> None:
    for path in _CONTRACTS:
        pg_admin.execute(path.read_text(encoding="utf-8"))


@pytest.fixture
def expand_phase(pg_admin):
    _drop_contract(pg_admin)
    try:
        yield pg_admin
    finally:
        active = pg_admin.execute(
            "SELECT 1 FROM pg_trigger WHERE tgname='graph_runs_executable_digest_guard'"
        ).fetchone()
        if active is None:
            _apply_contract(pg_admin)


def _identity(run_id: str, *, digest: str | None) -> dict[str, object]:
    value = asdict(
        make_identity(
            tenant_id=DB_TENANT_A,
            store_id=DB_STORE_A,
            run_id=run_id,
        )
    )
    if digest is None:
        value.pop("executable_digest", None)
    else:
        value["executable_digest"] = digest
    return value


def _insert_graph_snapshot(
    pg_admin,
    *,
    run_id: str,
    schema_version: int,
    digest: str | None,
) -> None:
    pg_admin.execute(
        "INSERT INTO graph_runs("
        "run_id,tenant_id,store_id,run_version,status,capability,runtime_identity,"
        "policy_snapshot,snapshot_schema_version) VALUES "
        "(%s,%s,%s,0,'created','mon03',%s,%s,%s)",
        (
            run_id,
            DB_TENANT_A,
            DB_STORE_A,
            Jsonb(_identity(run_id, digest=digest)),
            Jsonb(asdict(make_policy(tenant_id=DB_TENANT_A))),
            schema_version,
        ),
    )


def test_expand_keeps_legacy_rows_but_contract_allows_only_active_schema_runs(
    seed_tenants, expand_phase
) -> None:
    pg_admin = expand_phase
    legacy_run_id = str(uuid4())
    _insert_graph_snapshot(
        pg_admin,
        run_id=legacy_run_id,
        schema_version=1,
        digest=None,
    )
    # The old writer remains live during expand.
    _insert_graph_snapshot(
        pg_admin,
        run_id=str(uuid4()),
        schema_version=1,
        digest=None,
    )
    # The new writer is bound immediately even before the contract phase.
    with pytest.raises(CheckViolation, match="runtime_executable_digest_v2"):
        _insert_graph_snapshot(
            pg_admin,
            run_id=str(uuid4()),
            schema_version=2,
            digest=None,
        )
    v2_run_id = str(uuid4())
    _insert_graph_snapshot(
        pg_admin,
        run_id=v2_run_id,
        schema_version=2,
        digest=_DIGEST,
    )

    _apply_contract(pg_admin)

    with pytest.raises(CheckViolation, match="only terminalize"):
        pg_admin.execute(
            "UPDATE graph_runs SET lease_owner='old-worker',run_version=run_version+1 "
            "WHERE tenant_id=%s AND run_id=%s",
            (DB_TENANT_A, legacy_run_id),
        )
    pg_admin.execute(
        "UPDATE graph_runs SET status='failed',termination_reason='version_unavailable',"
        "run_version=run_version+1 WHERE tenant_id=%s AND run_id=%s",
        (DB_TENANT_A, legacy_run_id),
    )
    # 🔒 활성 버전 문구를 **상수에서** 만든다 — 리터럴로 두면 버전이 오를 때 이 단언이
    #    옛 문구를 기다리며 빨개지고, 그 실패가 마치 가드가 사라진 것처럼 보인다.
    with pytest.raises(
        CheckViolation,
        match=f"schema v{ACTIVE_SNAPSHOT_SCHEMA_VERSION} delegation binding",
    ):
        _insert_graph_snapshot(
            pg_admin,
            run_id=str(uuid4()),
            schema_version=1,
            digest=None,
        )
    _insert_graph_snapshot(
        pg_admin,
        run_id=str(uuid4()),
        schema_version=ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        digest=_DIGEST,
    )

    stored = pg_admin.execute(
        "SELECT status,termination_reason,snapshot_schema_version,runtime_identity "
        "FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
        (DB_TENANT_A, legacy_run_id),
    ).fetchone()
    assert stored["status"] == "failed"
    assert stored["termination_reason"] == "version_unavailable"
    assert stored["snapshot_schema_version"] == 1
    assert "executable_digest" not in stored["runtime_identity"]


def test_registry_and_proposal_legacy_metadata_updates_do_not_replace_json(
    seed_tenants, pg_admin
) -> None:
    candidate_version = f"candidate-{uuid4()}"
    known_version = f"known-{uuid4()}"
    candidate_id, known_id = str(uuid4()), str(uuid4())
    dataset_id, eval_run_id, proposal_id = str(uuid4()), str(uuid4()), str(uuid4())
    legacy_bundle = {"graph_version": "legacy-graph"}

    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL session_replication_role = replica")
        pg_admin.execute(
            "INSERT INTO model_versions("
            "id,tenant_id,capability,version,model_name,status,traffic_percent,"
            "version_bundle) VALUES "
            "(%s,%s,'mon03',%s,'deepseek-chat','candidate',0,%s),"
            "(%s,%s,'mon03',%s,'deepseek-chat','known_good',0,%s)",
            (
                candidate_id,
                DB_TENANT_A,
                candidate_version,
                Jsonb(legacy_bundle),
                known_id,
                DB_TENANT_A,
                known_version,
                Jsonb(legacy_bundle),
            ),
        )
        pg_admin.execute(
            "INSERT INTO eval_datasets("
            "id,tenant_id,capability,version,sha256,as_of,redacted) "
            "VALUES (%s,%s,'mon03',%s,%s,now(),true)",
            (dataset_id, DB_TENANT_A, f"dataset-{uuid4()}", "b" * 64),
        )
        pg_admin.execute(
            "INSERT INTO eval_runs("
            "id,tenant_id,capability,candidate_version,dataset_id,passed,total,"
            "lower_bound,verdict) VALUES (%s,%s,'mon03',%s,%s,1,1,1,'go')",
            (eval_run_id, DB_TENANT_A, candidate_version, dataset_id),
        )
        pg_admin.execute(
            "INSERT INTO promotion_proposals("
            "id,tenant_id,capability,eval_run_id,proposal_key,from_level,to_level,"
            "mutability_tier,candidate_version,known_good_version,candidate_bundle,"
            "known_good_bundle,runtime_identity,policy_snapshot,proposed_by) VALUES "
            "(%s,%s,'mon03',%s,%s,'L1','L2','T1',%s,%s,%s,%s,%s,%s,'maker')",
            (
                proposal_id,
                DB_TENANT_A,
                eval_run_id,
                f"proposal-{uuid4()}",
                candidate_version,
                known_version,
                Jsonb(legacy_bundle),
                Jsonb(legacy_bundle),
                Jsonb({"legacy": True}),
                Jsonb({}),
            ),
        )

    pg_admin.execute(
        "UPDATE model_versions SET traffic_percent=1 WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, candidate_id),
    )
    pg_admin.execute(
        "UPDATE promotion_proposals SET status='rejected',decided_by='checker',"
        "audit_ref='audit:legacy-rejection',decided_at=now() "
        "WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, proposal_id),
    )
    assert (
        pg_admin.execute(
            "SELECT status FROM promotion_proposals WHERE tenant_id=%s AND id=%s",
            (DB_TENANT_A, proposal_id),
        ).fetchone()["status"]
        == "rejected"
    )

    with pytest.raises(CheckViolation, match="version_bundle"):
        pg_admin.execute(
            "UPDATE model_versions SET version_bundle=%s WHERE tenant_id=%s AND id=%s",
            (Jsonb({"graph_version": "replacement"}), DB_TENANT_A, candidate_id),
        )
    with pytest.raises(CheckViolation, match="model_versions"):
        pg_admin.execute(
            "INSERT INTO model_versions("
            "id,tenant_id,capability,version,model_name,status,traffic_percent,"
            "version_bundle) VALUES (%s,%s,'mon03',%s,'deepseek-chat','candidate',0,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                f"new-missing-{uuid4()}",
                Jsonb(legacy_bundle),
            ),
        )
    with pytest.raises(CheckViolation, match="candidate_bundle"):
        pg_admin.execute(
            "INSERT INTO promotion_proposals("
            "id,tenant_id,capability,eval_run_id,proposal_key,from_level,to_level,"
            "mutability_tier,candidate_version,known_good_version,candidate_bundle,"
            "known_good_bundle,runtime_identity,policy_snapshot,proposed_by) VALUES "
            "(%s,%s,'mon03',%s,%s,'L1','L2','T1',%s,%s,%s,%s,%s,%s,'maker')",
            (
                str(uuid4()),
                DB_TENANT_A,
                eval_run_id,
                f"new-proposal-{uuid4()}",
                candidate_version,
                known_version,
                Jsonb(legacy_bundle),
                Jsonb({"executable_digest": _DIGEST}),
                Jsonb({"executable_digest": _DIGEST}),
                Jsonb({}),
            ),
        )

    pg_admin.execute(
        "INSERT INTO model_versions("
        "id,tenant_id,capability,version,model_name,status,traffic_percent,version_bundle) "
        "VALUES (%s,%s,'mon03',%s,'deepseek-chat','candidate',0,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            f"new-bound-{uuid4()}",
            Jsonb({"executable_digest": _DIGEST}),
        ),
    )


def test_automation_and_canary_guards_cover_legacy_update_and_new_insert(
    seed_tenants, pg_admin
) -> None:
    automation_id = str(uuid4())
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL session_replication_role = replica")
        pg_admin.execute(
            "INSERT INTO automation_registry("
            "id,tenant_id,store_id,capability,trigger_kind,cron_expr,"
            "max_action_risk_tier,identity_snapshot,policy_snapshot,created_by,updated_by) "
            "VALUES (%s,%s,%s,'mon03','schedule','0 * * * *','R1',%s,%s,'maker','maker')",
            (
                automation_id,
                DB_TENANT_A,
                DB_STORE_A,
                Jsonb({"legacy": True}),
                Jsonb({}),
            ),
        )

    pg_admin.execute(
        "UPDATE automation_registry SET enabled=false,updated_by='operator',updated_at=now() "
        "WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, automation_id),
    )
    assert not pg_admin.execute(
        "SELECT enabled FROM automation_registry WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, automation_id),
    ).fetchone()["enabled"]

    with pytest.raises(CheckViolation, match="identity_snapshot"):
        pg_admin.execute(
            "UPDATE automation_registry SET identity_snapshot=%s WHERE tenant_id=%s AND id=%s",
            (Jsonb({"legacy": "replacement"}), DB_TENANT_A, automation_id),
        )
    with pytest.raises(CheckViolation, match="automation_registry"):
        pg_admin.execute(
            "INSERT INTO automation_registry("
            "id,tenant_id,store_id,capability,trigger_kind,cron_expr,"
            "max_action_risk_tier,identity_snapshot,policy_snapshot,created_by,updated_by) "
            "VALUES (%s,%s,%s,'mon03','schedule','0 * * * *','R1',%s,%s,'maker','maker')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                Jsonb({"legacy": True}),
                Jsonb({}),
            ),
        )

    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) VALUES (%s,%s,0,'created')",
        (run_id, DB_TENANT_A),
    )
    with pytest.raises(CheckViolation, match="baseline_variant"):
        pg_admin.execute(
            "INSERT INTO runtime_canary_assignments("
            "id,tenant_id,run_id,capability,assignment,bucket,rollout_percent,salt_version,"
            "baseline_variant,candidate_variant,selected_variant,selected_variant_hash) "
            "VALUES (%s,%s,%s,'mon03','baseline',0,0,'salt:v1',%s,NULL,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                run_id,
                Jsonb({"variant_ref": "legacy"}),
                Jsonb({"variant_ref": "legacy"}),
                "c" * 64,
            ),
        )
    bound_variant = {"variant_ref": "bound", "executable_digest": _DIGEST}
    pg_admin.execute(
        "INSERT INTO runtime_canary_assignments("
        "id,tenant_id,run_id,capability,assignment,bucket,rollout_percent,salt_version,"
        "baseline_variant,candidate_variant,selected_variant,selected_variant_hash) "
        "VALUES (%s,%s,%s,'mon03','baseline',0,0,'salt:v1',%s,NULL,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            run_id,
            Jsonb(bound_variant),
            Jsonb(bound_variant),
            "d" * 64,
        ),
    )
