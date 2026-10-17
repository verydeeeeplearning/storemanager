"""기업마당 감시 항목이 수집과 같은 내용 지문을 싣는다 (P71-F030 후보 2, 과제 1)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.services.grant_revision import content_fingerprint, row_content
from src.domain.value_objects.driver_data import GrantCatalog
from src.infrastructure.agents.batch.bizinfo_source import BizinfoWatchSource

from test.fakes import FakeTenantScope, InMemoryStateRepository


def _catalog(**kw: Any) -> GrantCatalog:
    base: dict[str, Any] = dict(
        external_id="PBLN-1",
        title="지원 공고",
        field="창업",
        apply_start="2026-07-01",
        apply_end="2026-07-30",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/x",
    )
    base.update(kw)
    return GrantCatalog(**base)


def _item(catalog: GrantCatalog) -> Any:
    source = BizinfoWatchSource(source_id="bizinfo", fetch=lambda: [catalog])
    return source.list_items()[0]


def test_the_watched_item_carries_a_fingerprint_of_the_notice_content() -> None:
    assert _item(_catalog()).fingerprint
    assert _item(_catalog()).fingerprint == _item(_catalog()).fingerprint


def test_a_changed_deadline_changes_the_fingerprint_and_the_item_deadline() -> None:
    before, after = _item(_catalog()), _item(_catalog(apply_end="2026-08-15"))

    assert before.fingerprint != after.fingerprint
    assert (before.deadline, after.deadline) != (None, None)
    assert before.deadline != after.deadline


def test_the_fingerprint_matches_the_one_computed_from_the_stored_row() -> None:
    """감시가 본 공고와 수집이 저장한 공고가 같은 지문을 가진다 - 두 판단이 어긋나지 않는다."""
    catalog = _catalog()
    report = ingest_grants(
        catalogs=[catalog],
        source="bizinfo",
        repo=InMemoryStateRepository(),
        scope=FakeTenantScope("11111111-1111-1111-1111-111111111111"),
        extracted_at="2026-10-10T00:00:00Z",
    )

    stored = content_fingerprint(row_content(report.rows[0]))

    assert _item(catalog).fingerprint == stored
    assert _item(replace(catalog, apply_end="2026-08-15")).fingerprint != stored
