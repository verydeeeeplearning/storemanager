"""P71-F050/F051 유스케이스: 미리보기, 확정, 이력, 원천 대사. 저장소는 포트의 메모리 대역이다.

대역은 실제 저장소가 지켜야 하는 계약(같은 파일 재확정은 새 쓰기가 없음, 권한은 저장소가 판정)만
흉내 낸다. 실제 PostgreSQL 동작은 `test/integration/test_sales_import_pg.py`가 확인한다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from src.application.use_cases.sales_import import (
    ImportDigestMismatch,
    ImportHasInvalidRows,
    ImportRejected,
    SalesImportService,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.sales_import import (
    BatchDetail,
    BatchSummary,
    BatchToCommit,
    ExistingSalesState,
    SalesImportActor,
)

STORE = "11111111-1111-4111-8111-111111111111"
ACTOR = SalesImportActor(tenant_id="t-1", actor_id="owner-1", role="owner", store_id=STORE)
NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)  # 한국 시간 2026-10-10 12:00
HEADER = "business_date,menu_id,units_sold,source_row_id\n"
FILE = (HEADER + "2026-09-01,americano,3,r1\n2026-09-01,latte,2,r2\n2026-09-02,tea,x,r3\n").encode()
CLEAN = (HEADER + "2026-09-01,americano,3,r1\n2026-09-01,latte,2,r2\n").encode()


class FakeStore:
    def __init__(self) -> None:
        self.existing_keys: set[str] = set()
        self.other_pairs: set[tuple[str, str]] = set()
        self.batches: dict[tuple[str, str], BatchSummary] = {}
        self.commits: list[BatchToCommit] = []
        self.sales_rows: list[dict] = []
        self.deny = False

    def _guard(self) -> None:
        if self.deny:
            raise PermissionDenied("denied")

    def lookup_existing(self, actor, *, store_id, keys, pairs):
        self._guard()
        return ExistingSalesState(
            existing_keys=frozenset(set(keys) & self.existing_keys),
            other_source_pairs=frozenset(set(pairs) & self.other_pairs),
        )

    def find_batch(self, actor, *, store_id, file_sha256, label_key):
        self._guard()
        return self.batches.get((file_sha256, label_key))

    def commit_batch(self, actor, *, store_id, batch):
        self._guard()
        key = (batch.preview.file_sha256, batch.preview.source_label_key)
        if key in self.batches:
            return replace(self.batches[key], deduplicated=True)
        self.commits.append(batch)
        valid = batch.preview.valid_rows()
        applied = [row for row in valid if row.idempotency_key not in self.existing_keys]
        summary = BatchSummary(
            batch_id=batch.batch_id,
            store_id=store_id,
            source_label=batch.preview.source_label,
            format_key=batch.preview.format_key or "",
            format_status=str(batch.preview.format_status),
            basis=str(batch.preview.basis),
            file_sha256=batch.preview.file_sha256,
            byte_size=batch.preview.byte_size,
            encoding=batch.preview.encoding or "",
            identity_basis=batch.preview.identity_basis,
            row_total=len(batch.preview.rows),
            row_applied=len(applied),
            row_skipped_existing=len(valid) - len(applied),
            row_invalid=len(batch.preview.rows) - len(valid),
            accepted_invalid_rows=batch.accepted_invalid_rows,
            created_by=actor.actor_id,
            created_at=batch.committed_at,
        )
        self.batches[key] = summary
        return summary

    def list_batches(self, actor, *, store_id, limit):
        self._guard()
        return list(self.batches.values())[:limit]

    def get_batch(self, actor, *, batch_id):
        self._guard()
        for summary in self.batches.values():
            if summary.batch_id == batch_id:
                return BatchDetail(summary=summary, rows=())
        return None

    def sales_rows_for_range(self, actor, *, store_id, date_from, date_to):
        self._guard()
        return [
            row
            for row in self.sales_rows
            if date_from <= date.fromisoformat(row["business_date"]) <= date_to
        ]


@pytest.fixture
def parts():
    store = FakeStore()
    return store, SalesImportService(store, clock=lambda: NOW)


def _preview(service, raw=FILE, **kwargs):
    return service.preview(ACTOR, store_id=STORE, raw=raw, source_label="합성-파일", **kwargs)


def test_preview_is_read_only_and_reports_rows_already_imported_and_overlaps(parts):
    store, service = parts
    first = _preview(service)
    store.existing_keys.add(first.preview.rows[0].idempotency_key)
    store.other_pairs.add(("2026-09-01", "latte"))

    outcome = _preview(service)

    assert store.commits == []
    assert outcome.row_state(outcome.preview.rows[0]) == "already_imported"
    assert outcome.row_state(outcome.preview.rows[1]) == "new"
    assert outcome.row_state(outcome.preview.rows[2]) == "invalid"
    assert outcome.already_imported_count == 1
    assert outcome.other_source_pair_count == 1
    assert outcome.previous_batch is None
    assert outcome.can_confirm is False, "오류 행이 있으면 그대로는 확정할 수 없다"


def test_preview_flags_a_file_that_was_already_confirmed_for_the_same_source(parts):
    store, service = parts
    preview = _preview(service, CLEAN).preview
    service.confirm(
        ACTOR,
        store_id=STORE,
        raw=CLEAN,
        source_label="합성-파일",
        approval_digest=preview.approval_digest,
    )
    again = _preview(service, CLEAN)
    assert again.previous_batch is not None and again.previous_batch.row_applied == 2


def test_future_dates_are_judged_with_the_korean_calendar_day(parts):
    _, service = parts
    # NOW 는 UTC 03:00, 한국은 같은 날 12:00. 내일 날짜는 오류다.
    raw = (HEADER + "2026-10-10,a,1,r1\n2026-10-11,a,1,r2\n").encode()
    rows = _preview(service, raw).preview.rows
    assert rows[0].error_codes == () and rows[1].error_codes == ("date_in_future",)


def test_confirm_requires_the_exact_digest_the_user_saw(parts):
    store, service = parts
    with pytest.raises(ImportDigestMismatch):
        service.confirm(
            ACTOR, store_id=STORE, raw=CLEAN, source_label="합성-파일", approval_digest="0" * 64
        )
    assert store.commits == []


def test_confirm_rejects_invalid_rows_unless_the_user_accepts_skipping_them(parts):
    store, service = parts
    preview = _preview(service).preview
    with pytest.raises(ImportHasInvalidRows):
        service.confirm(
            ACTOR,
            store_id=STORE,
            raw=FILE,
            source_label="합성-파일",
            approval_digest=preview.approval_digest,
        )
    assert store.commits == []
    summary = service.confirm(
        ACTOR,
        store_id=STORE,
        raw=FILE,
        source_label="합성-파일",
        approval_digest=preview.approval_digest,
        accept_invalid_rows=True,
    )
    assert (summary.row_applied, summary.row_invalid, summary.accepted_invalid_rows) == (2, 1, True)
    assert store.commits[0].original_bytes == FILE, "원본 바이트를 그대로 보존한다"


def test_confirm_refuses_a_file_with_file_level_errors(parts):
    store, service = parts
    raw = b"a,b\n1,2\n"
    preview = _preview(service, raw).preview
    assert "mapping_required" in preview.file_errors
    with pytest.raises(ImportRejected) as caught:
        service.confirm(
            ACTOR,
            store_id=STORE,
            raw=raw,
            source_label="합성-파일",
            approval_digest=preview.approval_digest,
        )
    assert "mapping_required" in caught.value.codes
    assert store.commits == []


def test_reconfirming_the_same_file_writes_nothing_new(parts):
    store, service = parts
    digest = _preview(service, CLEAN).preview.approval_digest
    kwargs = dict(store_id=STORE, raw=CLEAN, source_label="합성-파일", approval_digest=digest)
    first = service.confirm(ACTOR, **kwargs)
    second = service.confirm(ACTOR, **kwargs)
    assert first.deduplicated is False and second.deduplicated is True
    assert second.batch_id == first.batch_id
    assert len(store.commits) == 1


def test_overlapping_file_skips_rows_that_exist_and_applies_the_rest(parts):
    store, service = parts
    base = _preview(service, CLEAN).preview
    store.existing_keys.add(base.rows[0].idempotency_key)
    overlap = (HEADER + "2026-09-01,americano,3,r1\n2026-09-03,mocha,4,r9\n").encode()
    digest = _preview(service, overlap).preview.approval_digest
    summary = service.confirm(
        ACTOR, store_id=STORE, raw=overlap, source_label="합성-파일", approval_digest=digest
    )
    assert (summary.row_applied, summary.row_skipped_existing) == (1, 1)


def test_authorization_is_delegated_to_the_store_and_surfaces_unchanged(parts):
    store, service = parts
    store.deny = True
    with pytest.raises(PermissionDenied):
        _preview(service)
    with pytest.raises(PermissionDenied):
        service.history(ACTOR, store_id=STORE, limit=5)
    with pytest.raises(PermissionDenied):
        service.reconciliation(
            ACTOR, store_id=STORE, date_from=date(2026, 9, 1), date_to=date(2026, 9, 2)
        )


def test_history_and_detail_pass_through(parts):
    store, service = parts
    digest = _preview(service, CLEAN).preview.approval_digest
    summary = service.confirm(
        ACTOR, store_id=STORE, raw=CLEAN, source_label="합성-파일", approval_digest=digest
    )
    assert [item.batch_id for item in service.history(ACTOR, store_id=STORE, limit=10)] == [
        summary.batch_id
    ]
    assert service.detail(ACTOR, batch_id=summary.batch_id).summary.batch_id == summary.batch_id
    assert service.detail(ACTOR, batch_id="missing") is None


def test_reconciliation_groups_rows_by_day_and_limits_the_range(parts):
    store, service = parts
    store.sales_rows = [
        {
            "id": "1",
            "business_date": "2026-09-01",
            "menu_id": "a",
            "units_sold": 2,
            "qty": 2,
            "amount": None,
            "source": "tossplace",
            "pos_quality_blocked": False,
        },
        {
            "id": "2",
            "business_date": "2026-09-01",
            "menu_id": "a",
            "units_sold": 3,
            "qty": 3,
            "amount": None,
            "source": "csv",
            "pos_quality_blocked": False,
        },
        {
            "id": "3",
            "business_date": "2026-09-02",
            "menu_id": "b",
            "units_sold": 1,
            "qty": 1,
            "amount": None,
            "source": "user_input",
            "pos_quality_blocked": False,
        },
    ]
    days = service.reconciliation(
        ACTOR, store_id=STORE, date_from=date(2026, 9, 1), date_to=date(2026, 9, 3)
    )
    assert [(day.business_date, day.status) for day in days] == [
        ("2026-09-02", "single_source"),
        ("2026-09-01", "difference"),
    ]
    with pytest.raises(ImportRejected):
        service.reconciliation(
            ACTOR, store_id=STORE, date_from=date(2026, 1, 1), date_to=date(2026, 9, 3)
        )
    with pytest.raises(ImportRejected):
        service.reconciliation(
            ACTOR, store_id=STORE, date_from=date(2026, 9, 3), date_to=date(2026, 9, 1)
        )
