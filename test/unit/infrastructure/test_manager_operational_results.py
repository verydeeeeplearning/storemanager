"""Retained private results use current owner/store and source retention, not input TTL."""

import hashlib
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)

NOW = datetime(2026, 10, 9, tzinfo=UTC)
STORE, CASE, ACTOR, TENANT = (str(uuid4()) for _ in range(4))
IDENTITY = SimpleNamespace(tenant_id=TENANT, actor_id=ACTOR, role="owner")
case = SimpleNamespace(tenant_id=TENANT, store_id=STORE, case_id=CASE, version=4)


@pytest.fixture
def reader(monkeypatch):
    value = dict(
        ready=True,
        current=True,
        authorized=True,
        rows=[
            dict(
                output_id=str(uuid4()),
                tenant_id=TENANT,
                store_id=STORE,
                case_id=CASE,
                owner_actor_id=ACTOR,
                owner_role="owner",
                case_version=2,
                body="기록된 지원사업 확인 결과",
                created_at=NOW - timedelta(seconds=10),
                content_sha256=hashlib.sha256("기록된 지원사업 확인 결과".encode()).hexdigest(),
                retained_until=NOW + timedelta(hours=1),
            )
        ],
        queries=[],
    )

    class Cursor:
        def execute(self, sql, params=()):
            value["queries"].append((sql, params))
            self.sql = sql

        def fetchone(self):
            if "to_regclass" in self.sql:
                return {"ready": value["ready"]}
            return {"version": 4} if value["current"] else None

        def fetchall(self):
            return value["rows"]

    class Access:
        def resolve_human(self, identity, *, scope):
            if not value["authorized"]:
                raise PermissionDenied("revoked")
            assert identity is IDENTITY and scope.store_id == STORE
            return object()

        @contextmanager
        def session(self, scope, actor):
            yield Cursor()

    instance = PostgresManagerOperationalResults(lambda: None)
    instance._access = Access()
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_operational_results.db_now", lambda cur: NOW
    )
    return instance, value


def test_retained_record_survives_input_expiry_and_later_case_versions_without_claiming_completion(
    reader,
):
    result = reader[0].read(IDENTITY, case)
    assert result.body == "기록된 지원사업 확인 결과"
    assert result.result_ref.startswith("manager-operational-output:")
    assert set(result.__dataclass_fields__) == {"result_ref", "body", "created_at"}
    query = next(sql for sql, _ in reader[1]["queries"] if "WITH retained" in sql)
    assert "w.expires_at>" not in query and "b.expires_at>" not in query
    assert "o.case_version<=c.version" in query and "FOR SHARE" in reader[1]["queries"][1][0]


@pytest.mark.parametrize(
    "field", ["tenant_id", "store_id", "case_id", "owner_actor_id", "owner_role"]
)
def test_changed_current_identity_or_scope_never_returns_private_body(reader, field):
    reader[1]["rows"][0][field] = "hq_admin" if field == "owner_role" else str(uuid4())
    assert reader[0].read(IDENTITY, case) is None


def test_current_revocation_missing_table_and_stale_case_each_return_none(reader):
    value = reader[1]
    value["authorized"] = False
    assert reader[0].read(IDENTITY, case) is None
    value["authorized"], value["ready"] = True, False
    assert reader[0].read(IDENTITY, case) is None
    value["ready"], value["current"] = True, False
    assert reader[0].read(IDENTITY, case) is None


def test_post_lock_expired_record_and_wrong_content_hash_are_not_visible(reader):
    row = reader[1]["rows"][0]
    row["retained_until"] = NOW
    assert reader[0].read(IDENTITY, case) is None
    row["retained_until"] = NOW + timedelta(hours=1)
    row["content_sha256"] = "0" * 64
    assert reader[0].read(IDENTITY, case) is None
