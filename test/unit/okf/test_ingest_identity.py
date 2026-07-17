"""인입 RuntimeIdentity는 잡별 고유 trace_id/run_id를 가져야 한다 (PLAN_38 ingest-identity).

감사 infra-mod-okf-10: 상수 'okf-ingest'면 동시 인입 잡의 trace가 뭉친다.
호출자 주입(job_id) 기반 — 내부 시각/난수 생성 없이 결정적으로 검증 가능.
"""

from src.infrastructure.composition import _ingest_identity


def test_ingest_identity_unique_per_job():
    a = _ingest_identity("job-A")
    b = _ingest_identity("job-B")

    assert a.trace_id != b.trace_id
    assert a.run_id != b.run_id
    assert "job-A" in a.trace_id
    assert "job-B" in b.run_id


def test_ingest_identity_preserves_worker_meta():
    ident = _ingest_identity("job-X")

    assert ident.actor_id == "okf-ingest-worker"
    assert ident.actor_role == "platform_service_account"
    assert ident.tenant_id == ""
