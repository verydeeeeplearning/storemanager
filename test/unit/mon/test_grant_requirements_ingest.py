"""수집이 공고의 자격 요건을 '읽은 만큼만' 적재한다 (P71-F030).

수집 드라이버는 아직 공고 본문에서 요건을 추출하지 않는다. 그래서 수집 행은 요건을 읽지 못한
상태로 적재돼야 하고(읽었다는 표시가 빈 배열), 요건 추출기가 붙으면 읽은 축과 값을 함께 적재해야
한다. 없는 정보를 지어내는 경로는 어느 쪽에도 없어야 한다.
"""

from __future__ import annotations

import pytest
from src.application.use_cases.ingest_grants import ingest_grants
from src.domain.errors import InvalidValue
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements

from test.fakes import FakeTenantScope, InMemoryStateRepository

_AT = "2026-10-10T00:00:00Z"


def _catalog(external_id: str = "g1", **kw: object) -> GrantCatalog:
    base: dict[str, object] = dict(
        external_id=external_id,
        title="소상공인 지원",
        field="음식점",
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
    return GrantCatalog(**base)  # type: ignore[arg-type]


def _ingest(catalogs: list[GrantCatalog]) -> dict[str, object]:
    return dict(
        ingest_grants(
            catalogs=catalogs,
            source="bizinfo",
            repo=InMemoryStateRepository(),
            scope=FakeTenantScope("11111111-1111-1111-1111-111111111111"),
            extracted_at=_AT,
        ).rows[0]
    )


def test_a_catalog_without_extracted_requirements_is_stored_as_not_read() -> None:
    row = _ingest([_catalog()])

    assert row["requirement_axes_extracted"] == []
    for key in ("max_revenue_krw", "min_employee_count", "max_employee_count"):
        assert row.get(key) is None
    assert row.get("region") is None


def test_extracted_requirements_are_stored_with_the_axes_that_were_read() -> None:
    requirements = GrantRequirements(
        extracted_axes=("region", "annual_revenue_krw", "employee_count"),
        region="서울",
        max_revenue_krw=300_000_000,
        min_employee_count=1,
        max_employee_count=10,
    )

    row = _ingest([_catalog(requirements=requirements)])

    assert row["requirement_axes_extracted"] == ["region", "annual_revenue_krw", "employee_count"]
    assert row["region"] == "서울"
    assert row["max_revenue_krw"] == 300_000_000
    assert (row["min_employee_count"], row["max_employee_count"]) == (1, 10)


def test_an_axis_read_as_open_is_stored_without_a_value() -> None:
    """읽었고 제한이 없다 - 값은 비고 축 이름만 남는다. 이것이 `pass` 가 나오는 유일한 경로다."""
    row = _ingest([_catalog(requirements=GrantRequirements(extracted_axes=("region",)))])

    assert row["requirement_axes_extracted"] == ["region"]
    assert row.get("region") is None


def test_official_detail_and_receiving_institution_survive_catalog_ingestion() -> None:
    row = _ingest(
        [
            _catalog(
                detail_url="https://www.bizinfo.go.kr/detail/2026-1",
                receiving_inst="지원사업 접수기관",
            )
        ]
    )
    assert row["detail_url"] == "https://www.bizinfo.go.kr/detail/2026-1"
    assert row["receiving_inst"] == "지원사업 접수기관"
    # An announcement page is not evidence that applications are submitted there.
    assert "submission_portal" not in row


@pytest.mark.parametrize(
    "bad",
    [
        {"extracted_axes": ("color",)},
        {"extracted_axes": ("region", "region")},
        {"max_revenue_krw": -1},
        {"min_employee_count": 5, "max_employee_count": 2},
        {"min_employee_count": -3},
    ],
)
def test_requirements_that_contradict_themselves_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(InvalidValue):
        GrantRequirements(**bad)  # type: ignore[arg-type]


def test_a_value_without_its_axis_declared_read_is_refused() -> None:
    """값을 적으면서 그 축을 읽었다고 표시하지 않으면 읽은 근거 없이 값이 생긴 것이다."""
    with pytest.raises(InvalidValue):
        GrantRequirements(extracted_axes=(), region="서울")
    with pytest.raises(InvalidValue):
        GrantRequirements(extracted_axes=("region",), max_revenue_krw=1)
