"""K-Startup 공고 수집이 실제 PG 의 전역 카탈로그에 적재된다 (연동 백로그 L6 / F030).

드라이버는 고정 응답 대역이고 저장소와 개정 쓰기는 실제 PG(service-role 경로)다. 확인하는 것은
세 가지다. 전역 행(tenant_id NULL)으로 적재되는지, 읽지 못한 필드가 있는 공고가 낮은 신뢰도로
남는지, 같은 공고가 바뀌어 다시 오면 개정으로 반영되는지다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.value_objects.grant_source import GRANT_SOURCES
from src.infrastructure.composition.open_data import ingest_kstartup_grants
from src.infrastructure.drivers.kstartup import KStartupDriver
from src.infrastructure.persistence.grant_catalog_revisions import PostgresGrantCatalogRevisions

from test.support.data_go_kr_fakes import json_response, make_base

pytestmark = pytest.mark.integration

_AT = "2026-10-10T00:00:00+00:00"
_FULL = {
    "pbanc_sn": 900001,
    "biz_pbanc_nm": "예비창업패키지",
    "pbanc_rcpt_bgng_dt": "20261001",
    "pbanc_rcpt_end_dt": "20261031",
    "detl_pg_url": "https://www.k-startup.go.kr/900001",
    "supt_biz_clsfc": "사업화",
}
_SPARSE = {"pbanc_sn": 900002, "biz_pbanc_nm": "마감일 없는 공고", "detl_pg_url": "https://x/2"}


def _driver(rows: list[dict[str, Any]]) -> KStartupDriver:
    body = {"data": rows, "totalCount": len(rows)}
    return KStartupDriver(base=make_base(lambda _r: json_response(body)))


def _ingest(env: Any, rows: list[dict[str, Any]], *, at: str = _AT) -> Any:
    return ingest_kstartup_grants(
        repo=env["repo"],
        scope=env["scope"],
        extracted_at=at,
        revisions=PostgresGrantCatalogRevisions(env["factory"]),
        driver=_driver(rows),
    )


@pytest.fixture
def env(platform_repo, platform_scope, admin_conn_factory, pg_admin) -> dict[str, Any]:
    return {
        "repo": platform_repo,
        "scope": platform_scope,
        "factory": admin_conn_factory,
        "admin": pg_admin,
    }


def _rows(env: dict[str, Any]) -> dict[str, dict[str, Any]]:
    cursor = env["admin"].execute("SELECT * FROM grants_catalog WHERE source='kstartup'")
    return {r["external_id"]: r for r in cursor.fetchall()}


def test_rows_land_as_global_kstartup_rows_with_registry_metadata(env: dict[str, Any]) -> None:
    report = _ingest(env, [_FULL, _SPARSE])
    assert (report.complete.inserted, report.flagged.inserted) == (1, 1)

    rows = _rows(env)
    assert set(rows) == {"kstartup-900001", "kstartup-900002"}
    spec = GRANT_SOURCES["kstartup"]
    for row in rows.values():
        assert row["tenant_id"] is None  # 매장 데이터와 섞이지 않는 전역 행
        assert row["source"] == "kstartup"
        assert row["source_type"] == spec.source_type
        assert row["trust_level"] == spec.trust_level
        assert row["injection_policy"] == spec.injection_policy
    assert float(rows["kstartup-900001"]["confidence"]) == pytest.approx(spec.base_confidence)
    assert float(rows["kstartup-900002"]["confidence"]) < 0.6  # 초안 생성 기준 아래
    assert rows["kstartup-900001"]["apply_end"] == "20261031"
    assert rows["kstartup-900002"]["apply_end"] is None  # 마감일을 지어내지 않는다


def test_the_same_announcement_again_inserts_nothing(env: dict[str, Any]) -> None:
    _ingest(env, [_FULL, _SPARSE])
    again = _ingest(env, [_FULL, _SPARSE], at="2026-10-11T00:00:00+00:00")
    assert (again.complete.inserted, again.flagged.inserted) == (0, 0)
    assert len(_rows(env)) == 2


def test_an_extended_deadline_revises_the_row_and_keeps_history(env: dict[str, Any]) -> None:
    _ingest(env, [_FULL])
    before = _rows(env)["kstartup-900001"]

    extended = {**_FULL, "pbanc_rcpt_end_dt": "20261130"}
    report = _ingest(env, [extended], at="2026-10-12T00:00:00+00:00")

    assert report.complete.revised == 1
    after = _rows(env)["kstartup-900001"]
    assert after["id"] == before["id"]
    assert after["apply_end"] == "20261130"
    assert after["revision"] == 2
    kept = (
        env["admin"]
        .execute(
            "SELECT snapshot->>'apply_end' AS apply_end FROM grants_catalog_revisions "
            "WHERE catalog_id=%s",
            (before["id"],),
        )
        .fetchall()
    )
    assert [r["apply_end"] for r in kept] == ["20261031"]
