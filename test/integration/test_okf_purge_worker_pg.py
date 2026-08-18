"""파기 워커 drain — 실 PostgreSQL (PLAN_32 §3 · #7 full lifecycle).

## 🔴 이 파일의 정본 단언

**파기 요청이 표시에서 끝나지 않고 행이 실제로 사라진다.**

`delete()` 는 행을 `purge_pending` 으로 바꾸는 것까지만 한다. 그 뒤를 잇는 코드가 없으면
GDPR 파기는 *"접수됨"* 에서 영원히 멈추고, **아무도 그것을 관측할 수 없다** — 실패가 아니라
침묵이기 때문이다. 그래서 여기서는 상태 전이가 아니라 **행의 소멸**을 단언한다.
"""

from __future__ import annotations

import pytest
from src.domain.value_objects.knowledge import DocumentRef, IngestStatus
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion
from src.infrastructure.okf.ingest_worker import drain_ingest_jobs, drain_purge_jobs
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


def _ref(tenant: str, doc_id: str) -> DocumentRef:
    return DocumentRef(
        tenant_id=tenant,
        scope="tenant",
        doc_id=doc_id,
        storage_key=f"{tenant}/knowledge/_tenant/{doc_id}.pdf",
        content_type="application/pdf",
        content_hash=doc_id,
        source_type="manual",
        trust_level="tenant_admin",
        review_status="approved",
        sensitivity="internal",
    )


@pytest.fixture
def queue(app_conn_factory) -> PostgresKnowledgeIngestion:
    return PostgresKnowledgeIngestion(app_conn_factory)


@pytest.fixture
def seed_tenant(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'파기 워커') ON CONFLICT DO NOTHING",
        (DB_TENANT_A,),
    )


def _row_count(pg_admin, track_id: str) -> int:
    row = pg_admin.execute(
        "SELECT count(*) AS n FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
    ).fetchone()
    return int(row["n"])


@pytest.fixture
def admin_conn(admin_conn_factory):
    """service-role 연결 — 파기 claim 은 전 테넌트를 본다(RLS 우회)."""
    conn = admin_conn_factory()
    try:
        yield conn
    finally:
        conn.close()


def test_a_purge_request_actually_removes_the_job(seed_tenant, queue, pg_admin, admin_conn) -> None:
    """🔒 **표시가 아니라 소멸을 본다.**

    상태만 확인하면 '파기됨' 이 영원히 `purge_pending` 이어도 통과한다.
    """
    track_id = queue.enqueue(_ref(DB_TENANT_A, "purge-me"), idempotency_key="purge-me")
    queue.delete("purge-me", GucTenantScope(DB_TENANT_A))
    assert _row_count(pg_admin, track_id) == 1, "파기 표시 단계에서 이미 행이 없다 — 전제가 틀렸다"

    seen: list[str] = []
    result = drain_purge_jobs(
        admin_conn, purge=lambda job: seen.append(str(job["doc_id"])), worker_id="w1"
    )

    assert seen == ["purge-me"], "파기 핸들러가 문서를 못 받았다"
    assert (result.claimed, result.purged, result.failed) == (1, 1, 0)
    assert _row_count(pg_admin, track_id) == 0, "파기가 끝났는데 잡 행이 남아 있다"


def test_a_drain_with_nothing_to_do_is_a_no_op(seed_tenant, admin_conn) -> None:
    """양성 대조 — 위 1건이 '아무거나 집는' 탓이 아님을 고정한다."""
    result = drain_purge_jobs(admin_conn, purge=lambda job: None, worker_id="w-empty")
    assert (result.claimed, result.purged, result.failed) == (0, 0, 0)


def test_a_pending_ingest_job_is_left_untouched(seed_tenant, queue, pg_admin, admin_conn) -> None:
    """🔒 **인입 잡은 집지 않는다.** claim 은 `attempts` 를 올리므로, 처리 못 할 잡을 집었다
    놓으면 회계 갈래가 정해지기 전에 재시도 카운터만 오른다.
    """
    track_id = queue.enqueue(_ref(DB_TENANT_A, "leave-me"), idempotency_key="leave-me")

    result = drain_purge_jobs(admin_conn, purge=lambda job: None, worker_id="w2")

    assert result.claimed == 0, "파기 워커가 인입 잡을 집었다"
    row = pg_admin.execute(
        "SELECT status, attempts FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
    ).fetchone()
    assert row["status"] == IngestStatus.PENDING.value
    assert row["attempts"] == 0, "집지 않았는데 attempts 가 올랐다"


def test_a_failing_purge_leaves_the_job_reclaimable(
    seed_tenant, queue, pg_admin, admin_conn
) -> None:
    """실패는 행을 지우지 않는다 — 리스가 만료되면 다시 집힌다(크래시가 스스로 낫는다)."""
    track_id = queue.enqueue(_ref(DB_TENANT_A, "boom"), idempotency_key="boom")
    queue.delete("boom", GucTenantScope(DB_TENANT_A))

    def _explode(job: object) -> None:
        raise RuntimeError("문서 본문 조각이 섞인 메시지")

    result = drain_purge_jobs(admin_conn, purge=_explode, worker_id="w3")

    assert (result.claimed, result.purged, result.failed) == (1, 0, 1)
    assert _row_count(pg_admin, track_id) == 1, "실패했는데 행이 사라졌다 — 파기가 유실된다"
    row = pg_admin.execute(
        "SELECT status, error FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
    ).fetchone()
    status, error = row["status"], row["error"]
    assert status == "purging"
    # 🔒 예외 **클래스 이름만** 남는다. 파기하려는 데이터를 파기 실패 로그에 남기면 안 된다.
    assert error == "RuntimeError"
    assert "문서 본문" not in (error or "")


def test_one_bad_job_does_not_stop_the_drain(seed_tenant, queue, pg_admin, admin_conn) -> None:
    """한 잡의 실패가 뒤의 파기를 막으면, 나쁜 잡 하나가 파기 큐 전체를 잠근다."""
    for doc in ("bad", "good"):
        queue.enqueue(_ref(DB_TENANT_A, doc), idempotency_key=doc)
        queue.delete(doc, GucTenantScope(DB_TENANT_A))

    def _selective(job: object) -> None:
        if str(job["doc_id"]) == "bad":  # type: ignore[index]
            raise RuntimeError("nope")

    result = drain_purge_jobs(admin_conn, purge=_selective, worker_id="w4")

    assert result.claimed == 2
    assert (result.purged, result.failed) == (1, 1)


def test_the_drain_respects_its_cap(seed_tenant, queue, admin_conn) -> None:
    """한 번의 drain 이 무한히 돌지 않는다 — 스케줄러가 주기를 소유한다."""
    for doc in ("a", "b", "c"):
        queue.enqueue(_ref(DB_TENANT_A, doc), idempotency_key=doc)
        queue.delete(doc, GucTenantScope(DB_TENANT_A))

    result = drain_purge_jobs(admin_conn, purge=lambda job: None, worker_id="w5", max_jobs=2)

    assert result.claimed == 2


class TestTheIngestDrain:
    """인입 소비 — 결정 (c)로 회계 벽이 사라진 뒤의 나머지 절반 (2026-08-18).

    🔒 **실패를 두 갈래로 나눈다.** 일시 장애를 영구 실패로 굳히면 네트워크 한 번에 문서가
    죽고, 반대로 영원히 재시도하면 못 읽는 문서 하나가 큐를 계속 돈다.
    """

    def test_a_pending_job_is_processed(self, seed_tenant, queue, pg_admin, admin_conn) -> None:
        track_id = queue.enqueue(_ref(DB_TENANT_A, "ok-doc"), idempotency_key="ok-doc")

        seen: list[str] = []
        result = drain_ingest_jobs(
            admin_conn, ingest=lambda job: seen.append(str(job["doc_id"])), worker_id="i1"
        )

        assert seen == ["ok-doc"]
        assert (result.claimed, result.processed, result.failed) == (1, 1, 0)
        row = pg_admin.execute(
            "SELECT status, lease_owner FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "processed"
        assert row["lease_owner"] is None, "끝났는데 리스를 쥐고 있다"

    def test_a_transient_failure_is_retryable_not_terminal(
        self, seed_tenant, queue, pg_admin, admin_conn
    ) -> None:
        """🔒 첫 실패는 `failed` 가 아니다 — 리스만 놓아 만료 뒤 다시 집히게 한다."""
        track_id = queue.enqueue(_ref(DB_TENANT_A, "flaky"), idempotency_key="flaky")

        def _boom(job: object) -> None:
            raise RuntimeError("문서 조각이 섞인 메시지")

        result = drain_ingest_jobs(admin_conn, ingest=_boom, worker_id="i2")

        assert (result.claimed, result.retryable, result.failed) == (1, 1, 0)
        row = pg_admin.execute(
            "SELECT status, error, lease_expires_at FROM okf_ingest_jobs WHERE track_id = %s",
            (track_id,),
        ).fetchone()
        assert row["status"] == "processing", "일시 실패가 종단 실패로 굳었다"
        # 🔒 예외 **클래스 이름만** — 인입 실패 로그가 그 문서의 사본이 되면 안 된다.
        assert row["error"] == "RuntimeError"
        assert "문서 조각" not in (row["error"] or "")

    def test_the_retry_budget_eventually_gives_up(
        self, seed_tenant, queue, pg_admin, admin_conn
    ) -> None:
        """🔴 **이 테스트가 죽은 분기를 잡았다.** `_CLAIM_SQL` 의 RETURNING 에 `attempts` 가
        없어서 예산이 항상 0 으로 읽혔고, 종단 실패가 영원히 오지 않았다.
        """
        track_id = queue.enqueue(_ref(DB_TENANT_A, "broken"), idempotency_key="broken")

        def _boom(job: object) -> None:
            raise RuntimeError("nope")

        # 리스를 만료시켜 가며 예산을 태운다(운영에서는 10분 뒤 스케줄러가 하는 일).
        for _ in range(4):
            drain_ingest_jobs(admin_conn, ingest=_boom, worker_id="i3")
            pg_admin.execute(
                "UPDATE okf_ingest_jobs SET lease_expires_at = now() - interval '1 min' "
                "WHERE track_id = %s AND status = 'processing'",
                (track_id,),
            )

        row = pg_admin.execute(
            "SELECT status, attempts FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "failed", (
            f"{row['attempts']}회 시도했는데 아직 종단 실패가 아니다 — 재시도 예산이 죽었다"
        )

    def test_the_ingest_drain_leaves_purge_jobs_alone(
        self, seed_tenant, queue, pg_admin, admin_conn
    ) -> None:
        """양성 대조 — 두 큐가 서로를 집으면 파기 대상이 인입되고 인입 대상이 지워진다."""
        track_id = queue.enqueue(_ref(DB_TENANT_A, "to-purge"), idempotency_key="to-purge")
        queue.delete("to-purge", GucTenantScope(DB_TENANT_A))

        result = drain_ingest_jobs(admin_conn, ingest=lambda job: None, worker_id="i4")

        assert result.claimed == 0, "인입 drain 이 파기 대기 잡을 집었다"
        row = pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "purge_pending"
