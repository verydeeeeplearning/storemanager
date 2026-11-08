"""상태 조회도 현재 멤버십과 원본의 매장 범위를 확인해야 합니다.

SQL 연결은 엄격한 대역이며 실제 PG의 RLS 동작을 입증하지 않습니다.
"""

from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.value_objects.knowledge import IngestStatus
from src.infrastructure.api.knowledge import PostgresKnowledgeUploadService

TENANT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
FIRST = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SECOND = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
TRACK = str(uuid4())


class Connection:
    def __init__(self, *, store, role, member, exists):
        self.store, self.role, self.member, self.exists = store, role, member, exists
        self.rows = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def transaction(self):
        return nullcontext()

    def cursor(self, **kwargs):
        return nullcontext(self)

    def execute(self, sql, args):
        if sql.startswith("SELECT set_config("):
            return self
        if "FROM okf_ingest_jobs" in sql:
            assert args == (TENANT, TRACK)
            self.rows = (
                [{"track_id": TRACK, "store_id": self.store, "status": "processed"}]
                if self.exists
                else []
            )
        elif "FROM tenant_memberships" in sql:
            self.rows = [{"store_id": FIRST}] if self.member and args[2] == self.role else []
        elif "FROM stores" in sql:
            self.rows = [{"exists": 1}]
        else:
            raise AssertionError(f"unexpected status SQL: {sql}")
        return self

    def fetchone(self):
        return next(iter(self.rows), None)

    def fetchall(self):
        return self.rows


def service(*, store=FIRST, role="owner", member=True, exists=True):
    connection = Connection(store=store, role=role, member=member, exists=exists)
    # 이전 tenant-only 포트의 성공만으로 상태 조회를 허용해서는 안 됩니다.
    queue = SimpleNamespace(status=lambda *args: IngestStatus.PROCESSED)
    return PostgresKnowledgeUploadService(lambda: connection, storage=object(), ingestion=queue)


@pytest.mark.parametrize("role", ["owner", "store_manager"])
def test_own_current_scope_returns_the_actual_state_and_bound_store(role):
    result = service(role=role).status(ProductIdentity(TENANT, "synthetic", role), TRACK)
    assert result["ingestStatus"] == "processed"
    assert result.get("storeId") == FIRST


@pytest.mark.parametrize(
    "values,role",
    [
        ({"store": SECOND, "role": "store_manager"}, "store_manager"),
        ({"store": None, "role": "store_manager"}, "store_manager"),
        ({"role": "staff"}, "owner"),
        ({"member": False}, "owner"),
        ({"store": None, "member": False}, "owner"),
        ({"store": None, "role": "staff"}, "owner"),
        ({"exists": False}, "owner"),
    ],
)
def test_inaccessible_jobs_are_unknown_despite_tenant_only_port_success(values, role):
    with pytest.raises(LookupError):
        service(**values).status(ProductIdentity(TENANT, "synthetic", role), TRACK)


def test_an_active_tenant_owner_can_read_a_different_store_and_a_global_job():
    identity = ProductIdentity(TENANT, "synthetic", "owner")
    assert service(store=SECOND).status(identity, TRACK).get("storeId") == SECOND
    assert service(store=None).status(identity, TRACK).get("storeId") is None


def test_staff_and_malformed_tracks_keep_the_closed_boundary():
    with pytest.raises(PermissionDenied):
        service().status(ProductIdentity(TENANT, "synthetic", "staff"), TRACK)
    with pytest.raises(LookupError):
        service().status(ProductIdentity(TENANT, "synthetic", "owner"), "not-a-track")
