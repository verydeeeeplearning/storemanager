"""Native E2E oracles read bound rows and current projections without inventing legacy results."""

import importlib.util
import sys
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import pytest
from scripts.e2e import manager_native_oracle as oracle
from src.domain.errors import PermissionDenied

from test.builders import make_identity

CASE = str(uuid4())
OWNER = str(uuid4())


class Connection:
    def __init__(self, *, origin=True):
        self.calls, self.row, self.rows = [], None, []
        self.origin = origin
        self.role = "postgres"
        self.gucs = {}
        self.writes = []
        self.transaction_events = []

    @contextmanager
    def transaction(self, *, force_rollback=False):
        before = (self.role, self.gucs.copy(), self.writes.copy())
        self.transaction_events.append(("enter", force_rollback))
        try:
            yield
        finally:
            self.role, self.gucs, self.writes = before
            self.transaction_events.append(("rollback", force_rollback))

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        self.rows = []
        if sql == "SET LOCAL ROLE app":
            self.role = "app"
        elif sql.startswith("SELECT case_id"):
            self.row = {"case_id": CASE, "lifecycle": "monitoring", "version": 5}
        elif sql.startswith(
            ("SELECT id,units_sold", "SELECT id,unit_cost_krw", "SELECT r.receipt_id")
        ):
            self.rows = []
        elif sql.startswith("SELECT commitment_id"):
            self.rows = [{"status": "cancelled", "purpose": "case_agent_followup"}]
        elif sql.startswith("SELECT r.run_id"):
            self.rows = [{"run_id": "actual-run", "status": "completed"}]
        elif sql.startswith("SELECT receipt_id"):
            self.rows = [{"action": "record_result", "run_id": "actual-run"}]
        elif sql.startswith("SELECT (payload"):
            self.row = {"required": True}
        elif sql.startswith("SELECT count(*)"):
            self.row = {"count": 0}
        elif sql.startswith("SELECT s.accepted_by"):
            self.row = (
                None
                if not self.origin
                else {
                    "accepted_by": OWNER,
                    "runtime_identity": asdict(
                        make_identity(
                            tenant_id=oracle.DEV_TENANT_ID,
                            store_id=oracle.DEV_STORE_ID,
                            actor_id="service-original",
                            actor_role="platform_service_account",
                            authority_context={"acting_for_role": "owner"},
                        )
                    ),
                }
            )
        elif sql.startswith("SELECT b.run_id"):
            assert self.role == "postgres" and self.gucs == {}
            self.rows = [
                {"run_id": "actual-run", "result_ref": "state:manager-work-context:actual"}
            ]
        elif sql.startswith("SELECT set_config"):
            self.gucs[sql] = params
            self.row = None
        else:
            raise AssertionError(sql)
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


def test_native_control_oracle_reads_actual_rows_with_exact_case_tenant_store():
    conn = Connection()
    value = oracle.native_work(conn, CASE)
    assert value["case"]["case_id"] == CASE
    assert value["tool_receipts"][0]["action"] == "record_result"
    assert value["human_confirmation_required"] is True
    assert value["human_confirmation_count"] == 0
    assert all(
        params == (oracle.DEV_TENANT_ID, oracle.DEV_STORE_ID, CASE) for _, params in conn.calls
    )
    assert all(sql.startswith("SELECT") for sql, _ in conn.calls)
    assert "rechecks" not in value and "reassessments" not in value


def test_margin_oracle_uses_real_original_actor_and_date_then_reads_durable_tool_digest(
    monkeypatch,
):
    conn, seen = Connection(), []

    def read(_sources, cur, identity, scope):
        assert cur.role == "app"
        assert cur.transaction_events[-1] == ("enter", True)
        cur.writes.append("accidental-source-write")
        seen.append((cur, identity, scope))
        return {
            "feature_id": "F05",
            "coverage": "partial",
            "missing_inputs": ["input:cost_coverage"],
            "data": {"business_date": "2026-10-08", "input_completeness_ratio": 0.5},
        }

    monkeypatch.setattr(oracle.PostgresManagerWorkSources, "read_from_cursor", read)
    value = oracle.native_margin(conn, CASE, "2026-10-08")
    _, identity, scope = seen[0]
    assert identity.actor_id == identity.caller_actor_id == OWNER
    assert identity.actor_role == "owner" and scope.actor_id == OWNER
    assert identity.authority_context["manager_business_date"] == "2026-10-08"
    assert value["current_source"]["coverage"] == "partial"
    assert value["current_source"]["expected_read_ref"].startswith("state:manager-work-context:")
    assert value["read_observations"][0]["run_id"] == "actual-run"
    audit_sql, params = conn.calls[-1]
    assert params == (oracle.DEV_TENANT_ID, oracle.DEV_STORE_ID, CASE, "2026-10-08")
    assert "manager_margin_evidence" in audit_sql and "tool_policy.record_result" in audit_sql
    assert conn.role == "postgres" and conn.gucs == {} and conn.writes == []
    assert conn.transaction_events == [("enter", True), ("rollback", True)]
    assert OWNER not in repr(value) and "runtime_identity" not in value


def test_native_oracle_never_falls_back_to_legacy_metadata_when_origin_is_absent():
    with pytest.raises(RuntimeError, match="real accepted producer"):
        oracle.native_margin(Connection(origin=False), CASE, "2026-10-09")


@pytest.mark.parametrize("error", [RuntimeError("source failure"), PermissionDenied("revoked")])
def test_source_failure_rolls_back_role_scope_and_writes_and_skips_audit(monkeypatch, error):
    conn = Connection()

    def read(_sources, cur, identity, scope):
        assert cur.role == "app"
        cur.writes.append("accidental-source-write")
        raise error

    monkeypatch.setattr(oracle.PostgresManagerWorkSources, "read_from_cursor", read)
    with pytest.raises(type(error), match=str(error)):
        oracle.native_margin(conn, CASE, "2026-10-08")
    assert conn.role == "postgres" and conn.gucs == {} and conn.writes == []
    assert conn.transaction_events == [("enter", True), ("rollback", True)]
    assert not any(sql.startswith("SELECT b.run_id") for sql, _ in conn.calls)


@pytest.mark.parametrize(
    "error", [None, RuntimeError("probe failure"), PermissionDenied("revoked")]
)
def test_probe_rolls_back_all_reads_on_success_and_failure(monkeypatch, capsys, error):
    path = Path("e2e/manager/fixtures/margin_reobserve.py")
    spec = importlib.util.spec_from_file_location("margin_fixture_test", path)
    assert spec is not None and spec.loader is not None
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    conn = Connection()

    @contextmanager
    def connect(*args, **kwargs):
        yield conn

    def probe(connection, case_id, day):
        assert connection.transaction_events[-1] == ("enter", True)
        connection.writes.append("accidental-probe-write")
        if error is not None:
            raise error
        return {"case": {"case_id": case_id}}

    monkeypatch.setattr(fixture, "connect", connect)
    monkeypatch.setattr(fixture, "native_margin", probe)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(path),
            "probe",
            "postgresql://postgres:postgres@127.0.0.1:1/storeos_dev_plan70_e2e",
            CASE,
            "2026-10-08",
            "q03-menu",
        ],
    )
    if error is None:
        fixture.main()
        assert CASE in capsys.readouterr().out
    else:
        with pytest.raises(type(error), match=str(error)):
            fixture.main()
    assert conn.writes == []
    assert conn.transaction_events == [("enter", True), ("rollback", True)]
    assert not any("READ ONLY" in sql for sql, _ in conn.calls)
