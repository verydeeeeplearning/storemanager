"""sec-okf-cypher 동적 검증 — 악성 본문이 inert data로 저장됨 (PLAN_38 9A). kp-db 미가용 시 skip.

concept body에 cypher 탈출 + mass DETACH DELETE를 심어도, 값은 $param(agtype)로만 전달되므로
inert 문자열로 저장될 뿐 실행되지 않는다 — 기존 정점이 보존됨(대량 삭제 0)을 실 kp-db로 단언한다.
"""

import pytest

from test.fakes import FakeTenantScope

pytestmark = [pytest.mark.security, pytest.mark.integration]

_A = "11111111-1111-1111-1111-111111111111"

_EVIL_BODY = (
    "x'}) DETACH DELETE (n) // $$, '{}') AS (v agtype); "
    "MATCH (m:Concept) DETACH DELETE m RETURN m //"
)


def _concept(cid: str, title: str, body: str = "") -> dict:
    return dict(concept_id=cid, title=title, body=body, source_type="manual")


def test_malicious_body_is_inert_no_mass_detach(kp_okf_adapter):
    scope = FakeTenantScope(_A)
    # baseline 정점 — 인젝션이 실행되면 이들이 DETACH DELETE 된다.
    kp_okf_adapter.upsert(_concept("safe1", "안전1", "정상 본문 1"), scope)
    kp_okf_adapter.upsert(_concept("safe2", "안전2", "정상 본문 2"), scope)

    # 악성 본문 upsert — cypher 탈출/대량삭제 시도.
    kp_okf_adapter.upsert(_concept("evil1", "악성", _EVIL_BODY), scope)

    # 1) 악성 본문은 inert data로 저장(파라미터 값) — 본문 verbatim 조회(실행 안 됨).
    node = kp_okf_adapter.view("evil1", scope)
    assert node is not None
    assert node["body"] == _EVIL_BODY

    # 2) mass DETACH 0 — 기존 정점 보존(인젝션 미실행).
    assert kp_okf_adapter.view("safe1", scope) is not None
    assert kp_okf_adapter.view("safe2", scope) is not None
