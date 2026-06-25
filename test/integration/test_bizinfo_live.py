"""MON-03 bizinfo 라이브 스모크 — 실 기업마당 API 호출(BIZINFO_CRTFC_KEY 필요).

키 미설정 시 graceful skip(CI/포크 보호). composition.build_bizinfo_driver로 실 HttpxTransport +
crtfcKey 주입 경로를 end-to-end 검증한다. PLAN_04 MON-03 실배선.
"""

import os

import pytest
from src.infrastructure.composition import build_bizinfo_driver

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.environ.get("BIZINFO_CRTFC_KEY"),
    reason="BIZINFO_CRTFC_KEY 미설정 — 라이브 스모크 skip",
)
def test_bizinfo_live_fetch_page():
    driver = build_bizinfo_driver()
    items, total = driver.fetch_page(
        credential_ref="cred://bizinfo/crtfcKey", page=1, rows=3
    )

    assert total > 0  # totCnt
    assert len(items) >= 1
    grant = items[0]
    assert grant.external_id.startswith("PBLN")  # 실 pblancId 형식
    assert grant.title
    assert grant.field  # 분야(pldirSportRealmLclasCodeNm) 매핑 확인
    assert grant.tenant_id is None  # 전역 카탈로그
