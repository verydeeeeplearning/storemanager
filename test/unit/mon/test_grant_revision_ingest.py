"""공고 수집이 같은 `external_id` 의 개정을 반영한다 (P71-F030 후보 2, 과제 1).

예전 수집은 이미 아는 `external_id` 를 무조건 건너뛰었다. 그래서 마감일이 바뀐 공고를 다시 수집해도
카탈로그와 `_version` 이 그대로였다. 이제 내용이 다를 때만 개정하고, 내용이 같으면 지금처럼 아무것도
바꾸지 않는다. 개정은 별도 포트(`GrantCatalogRevisionPort`)로만 쓴다 - 공용 `StateRepository` 에는
update 가 없다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.value_objects.driver_data import GrantCatalog

from test.fakes import FakeTenantScope, InMemoryStateRepository

_TENANT = "11111111-1111-1111-1111-111111111111"
_FIRST = "2026-10-01T00:00:00Z"
_SECOND = "2026-10-05T00:00:00Z"


def _catalog(external_id: str = "g1", **kw: Any) -> GrantCatalog:
    base: dict[str, Any] = dict(
        external_id=external_id,
        title="소상공인 지원",
        field="금융",
        apply_start="20261001",
        apply_end="20261231",
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/x",
    )
    base.update(kw)
    return GrantCatalog(**base)


@dataclass
class FakeRevisions:
    """`GrantCatalogRevisionPort` 대역. 호출을 기록하고 행을 제자리에서 바꾼다."""

    repo: InMemoryStateRepository
    calls: list[dict[str, Any]] = field(default_factory=list)
    lose_race: bool = False

    def apply_revision(
        self,
        *,
        catalog_id: str,
        expected_revision: int,
        changes: dict[str, Any],
        changed_fields: tuple[str, ...],
        revised_at: str,
    ) -> dict[str, Any] | None:
        self.calls.append(
            {
                "catalog_id": catalog_id,
                "expected_revision": expected_revision,
                "changes": dict(changes),
                "changed_fields": changed_fields,
                "revised_at": revised_at,
            }
        )
        if self.lose_race:
            return None
        row = next(r for r in self.repo.rows if r["id"] == catalog_id)
        row.update(changes)
        row["revision"] = expected_revision + 1
        row["revised_at"] = revised_at
        return row


class _Env:
    def __init__(self) -> None:
        self.repo = InMemoryStateRepository()
        self.scope = FakeTenantScope(_TENANT)
        self.revisions = FakeRevisions(self.repo)

    def ingest(
        self,
        catalogs: list[GrantCatalog],
        *,
        at: str = _FIRST,
        source: str = "bizinfo",
        revisions: Any = "default",
    ) -> Any:
        return ingest_grants(
            catalogs=catalogs,
            source=source,
            repo=self.repo,
            scope=self.scope,
            extracted_at=at,
            revisions=self.revisions if revisions == "default" else revisions,
        )

    def catalog_rows(self) -> list[dict[str, Any]]:
        return [r for r in self.repo.rows if r["_entity"] == "grants_catalog"]


def test_the_same_content_is_still_skipped_and_nothing_is_touched() -> None:
    env = _Env()
    env.ingest([_catalog()])
    before = dict(env.catalog_rows()[0])

    report = env.ingest([_catalog()], at=_SECOND)

    assert (report.inserted, report.skipped, report.revised) == (0, 1, 0)
    assert env.catalog_rows() == [before]
    assert env.revisions.calls == []


def test_a_changed_deadline_revises_the_existing_row_instead_of_skipping() -> None:
    env = _Env()
    env.ingest([_catalog(apply_end="20261231")])
    row_id = env.catalog_rows()[0]["id"]

    report = env.ingest([_catalog(apply_end="20270131")], at=_SECOND)

    assert (report.inserted, report.skipped, report.revised) == (0, 0, 1)
    assert len(env.catalog_rows()) == 1
    row = env.catalog_rows()[0]
    assert row["id"] == row_id
    assert row["apply_end"] == "20270131"
    assert row["deadline"] == "20270131"
    assert row["extracted_at"] == _SECOND
    (call,) = env.revisions.calls
    assert call["catalog_id"] == row_id
    assert call["changed_fields"] == ("apply_end",)
    assert call["expected_revision"] == 1
    assert call["revised_at"] == _SECOND


def test_a_revision_carries_every_changed_content_field_and_the_fresh_provenance() -> None:
    env = _Env()
    env.ingest([_catalog()])

    env.ingest(
        [_catalog(title="소상공인 지원 (연장)", field="기술", apply_start="20261101")], at=_SECOND
    )

    (call,) = env.revisions.calls
    assert call["changed_fields"] == ("title", "support_field", "apply_start")
    assert call["changes"]["title"] == "소상공인 지원 (연장)"
    assert call["changes"]["support_field"] == "기술"
    assert call["changes"]["extracted_at"] == _SECOND
    # 식별자와 출처는 개정으로 바뀌지 않는다.
    for key in ("id", "external_id", "tenant_id", "source"):
        assert key not in call["changes"]


def test_a_date_written_in_another_format_is_not_a_revision() -> None:
    env = _Env()
    env.ingest([_catalog(apply_end="20261231")])

    report = env.ingest([_catalog(apply_end="2026-12-31")], at=_SECOND)

    assert (report.skipped, report.revised) == (1, 0)
    assert env.revisions.calls == []
    assert env.catalog_rows()[0]["apply_end"] == "20261231"


def test_without_a_revision_port_a_changed_notice_is_reported_not_silently_ignored() -> None:
    env = _Env()
    env.ingest([_catalog(apply_end="20261231")])

    report = env.ingest([_catalog(apply_end="20270131")], at=_SECOND, revisions=None)

    assert report.revised == 0
    assert report.revision_unapplied == 1
    assert env.catalog_rows()[0]["apply_end"] == "20261231"


def test_a_lost_race_is_reported_and_leaves_the_row_alone() -> None:
    env = _Env()
    env.ingest([_catalog(apply_end="20261231")])
    env.revisions.lose_race = True

    report = env.ingest([_catalog(apply_end="20270131")], at=_SECOND)

    assert (report.revised, report.revision_conflicts) == (0, 1)
    assert env.catalog_rows()[0]["apply_end"] == "20261231"


def test_a_notice_from_another_source_is_not_overwritten() -> None:
    """같은 `external_id` 를 다른 원천이 주면 다른 공고일 수 있다. 덮어쓰지 않는다."""
    env = _Env()
    env.ingest([_catalog()], source="bizinfo")

    report = env.ingest([_catalog(apply_end="20270131")], source="kstartup", at=_SECOND)

    assert (report.skipped, report.revised) == (1, 0)
    assert env.revisions.calls == []


def test_a_tenant_owned_row_is_not_revised_by_the_global_ingest() -> None:
    env = _Env()
    env.repo.insert(
        "grants_catalog",
        {"id": "t1", "tenant_id": _TENANT, "external_id": "g1", "source": "bizinfo"},
        env.scope,
    )

    report = env.ingest([_catalog(apply_end="20270131")], at=_SECOND)

    assert (report.inserted, report.revised) == (0, 0)
    assert env.revisions.calls == []


def test_the_same_notice_twice_in_one_batch_is_handled_once() -> None:
    env = _Env()

    report = env.ingest([_catalog(apply_end="20261231"), _catalog(apply_end="20270131")])

    assert (report.inserted, report.skipped, report.revised) == (1, 1, 0)
    assert env.catalog_rows()[0]["apply_end"] == "20261231"


def test_new_notices_and_revised_notices_in_one_batch() -> None:
    env = _Env()
    env.ingest([_catalog("g1"), _catalog("g2")])

    report = env.ingest(
        [_catalog("g1"), _catalog("g2", apply_end="20270131"), _catalog("g3")], at=_SECOND
    )

    assert (report.inserted, report.skipped, report.revised) == (1, 1, 1)
    assert [row["external_id"] for row in report.revised_rows] == ["g2"]
