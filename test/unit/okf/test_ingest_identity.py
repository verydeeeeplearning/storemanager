"""인입 RuntimeIdentity는 잡별 고유 trace_id/run_id를 가져야 한다 (PLAN_38 ingest-identity).

감사 infra-mod-okf-10: 상수 'okf-ingest'면 동시 인입 잡의 trace가 뭉친다.
호출자 주입(job_id) 기반 — 내부 시각/난수 생성 없이 결정적으로 검증 가능.
"""

import uuid

from src.infrastructure.composition import OKF_INGEST_WORKER_ACTOR_ID, _ingest_identity


def test_ingest_identity_unique_per_job():
    a = _ingest_identity("job-A")
    b = _ingest_identity("job-B")

    assert a.trace_id != b.trace_id
    assert a.run_id != b.run_id
    assert "job-A" in a.trace_id
    assert "job-B" in b.run_id


def test_ingest_identity_preserves_worker_meta():
    ident = _ingest_identity("job-X")

    # 🔴 **UUID 다 — 예전엔 `"okf-ingest-worker"` 문자열이었고 그것이 결함이었다**
    #    (실측 2026-08-19). 감사 싱크가 조문마다 *"invalid input syntax for type uuid"* 로
    #    죽었는데 그 실패는 격리돼 삼켜져서, **적재는 성공하고 감사만 조용히 비었다.**
    #    🔒 상수다 — 워커는 사람이 아니므로 실행마다 새 id 면 감사에서 같은 주체로 못 묶는다.
    assert ident.actor_id == OKF_INGEST_WORKER_ACTOR_ID
    uuid.UUID(ident.actor_id)  # 감사 컬럼이 uuid 라 파싱돼야 한다
    assert ident.actor_role == "platform_service_account"
    assert ident.tenant_id == ""
