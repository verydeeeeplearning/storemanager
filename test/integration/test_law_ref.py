"""Law reference adapter contract.

PLAN: PLAN_02 Phase 4
GREEN: LawRefDriver가 법제처 조문(OC=credential_ref)을 LawText로 정규화해 OKF RuleReference로
적재한다. 계산/모델 경로 미사용(근거 전용). httpx.MockTransport로 검증.
"""

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.law_ref import LawRefDriver

from test.builders import make_policy

pytestmark = [pytest.mark.integration]

# egress fail-closed(F-I): law.go.kr allowlist policy 필수.
_POLICY = make_policy(provider_allowlist=("www.law.go.kr",))


def _handler(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "법령ID": "011357",
            "조문번호": "제54조",
            "조문제목": "휴게시간",
            "조문내용": "사용자는 근로시간이 4시간인 경우 30분 이상의 휴게시간을 주어야 한다",
            "공포일자": "20210413",
            "법령명_한글": "근로기준법",
        },
    )


def _driver(stored: list) -> LawRefDriver:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return LawRefDriver(
        base=base,
        okf_writer=lambda concept: stored.append(concept) or f"okf:law:{concept['law_id']}",
    )


def test_law_service_text_stores_okf_rule_reference_without_using_llm_for_calculation():
    stored: list = []
    driver = _driver(stored)
    law, concept_id = driver.fetch_and_store(
        oc_ref="cred://law/OC", law_id="011357", jo="005400", policy=_POLICY
    )
    assert law.law_id == "011357"
    assert law.article_no == "제54조"
    assert "휴게시간" in law.body
    assert law.source_url.endswith("ID=011357")
    assert concept_id == "okf:law:011357"

    # OKF에 RuleReference 타입으로 적재 — 계산이 아니라 '근거'.
    assert len(stored) == 1
    assert stored[0]["type"] == "RuleReference"
    assert law.body in stored[0]["body"]
    assert stored[0]["law_id"] == "011357"


def test_law_ref_rejects_raw_oc_credential():
    driver = _driver([])
    with pytest.raises(DriverError):  # allowlist 통과 후 raw OC 거부 경로 실검증
        driver.fetch_and_store(oc_ref="RAW-OC-VALUE", law_id="011357", policy=_POLICY)
