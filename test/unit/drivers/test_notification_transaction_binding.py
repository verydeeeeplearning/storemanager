"""기존 저장소·outbox를 제공된 트랜잭션에 묶고 연결 소유권을 유지합니다."""

from contextlib import contextmanager
from types import SimpleNamespace

from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository


class Connection:
    def __init__(self):
        self.closed = False
        self.transactions = 0

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield

    @contextmanager
    def cursor(self, **kwargs):
        yield SimpleNamespace(
            execute=lambda *a: None,
            fetchone=lambda: {"id": "existing"},
            fetchall=lambda: [{"id": "existing"}],
        )

    def __exit__(self, *args):
        self.closed = True


def forbidden_connection():
    raise AssertionError("bound dispatch must not open another connection")


def test_repository_operations_keep_the_supplied_connection_open() -> None:
    conn = Connection()
    scope = SimpleNamespace(tenant_id="tenant", apply=lambda _: None)
    repo = PostgresStateRepository(forbidden_connection, connection=conn)
    assert repo.query("notification_deliveries", {}, scope) == [{"id": "existing"}]
    assert repo.insert("notification_deliveries", {"id": "existing"}, scope) == {"id": "existing"}
    assert conn.closed is False and conn.transactions == 2


def test_outbox_enqueue_keeps_the_supplied_connection_open() -> None:
    conn = Connection()
    scope = SimpleNamespace(tenant_id="tenant", apply=lambda _: None)
    outbox = OutboxService(forbidden_connection, enqueue_connection=conn)
    assert (
        outbox.enqueue(
            idempotency_key="key", job_type="agent_notify", payload_ref="ref", scope=scope
        )
        == "existing"
    )
    assert conn.closed is False and conn.transactions == 1
