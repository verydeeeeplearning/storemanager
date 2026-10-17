"""P71-F050/F051 유스케이스: 매출 파일 미리보기, 확정, 이력, 원천 대사.

미리보기는 아무것도 쓰지 않는다. 확정은 점주가 본 미리보기와 같은 내용인지 `approval_digest`로
확인한 뒤에만 저장소에 넘긴다. 권한과 트랜잭션은 `SalesImportStore` 구현이 책임진다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import uuid4

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.interfaces.ports.sales_import import (
    BatchDetail,
    BatchSummary,
    BatchToCommit,
    SalesImportActor,
    SalesImportStore,
)
from src.domain.services.korea_time import kst_date
from src.domain.services.sales_source_reconciliation import DayReconciliation, reconcile_day
from src.domain.value_objects.sales_import import ImportPreview, PreviewRow, build_preview

MAX_RECONCILIATION_DAYS = 62


class ImportRejected(InvalidValue):
    """파일 전체를 가져올 수 없다. `codes`는 파일 수준 오류 코드다."""

    def __init__(self, codes: tuple[str, ...]) -> None:
        self.codes = codes
        super().__init__("file cannot be imported: " + ",".join(codes))


class ImportHasInvalidRows(InvalidValue):
    """오류 행이 있고 점주가 제외하고 가져오기를 선택하지 않았다."""


class ImportDigestMismatch(IllegalTransition):
    """점주가 본 미리보기와 지금 계산한 미리보기가 다르다."""


@dataclass(frozen=True)
class PreviewOutcome:
    preview: ImportPreview
    existing_keys: frozenset[str]
    other_source_pairs: frozenset[tuple[str, str]]
    previous_batch: BatchSummary | None

    def row_state(self, row: PreviewRow) -> str:
        if not row.is_valid:
            return "invalid"
        if row.idempotency_key in self.existing_keys:
            return "already_imported"
        return "new"

    @property
    def already_imported_count(self) -> int:
        return sum(self.row_state(row) == "already_imported" for row in self.preview.rows)

    @property
    def other_source_pair_count(self) -> int:
        return len(self.other_source_pairs)

    @property
    def can_confirm(self) -> bool:
        counts = self.preview.counts
        return not self.preview.file_errors and counts["total"] > 0 and counts["invalid"] == 0

    @property
    def can_confirm_valid_rows_only(self) -> bool:
        counts = self.preview.counts
        return not self.preview.file_errors and counts["valid"] > 0


class SalesImportService:
    def __init__(self, store: SalesImportStore, *, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._clock = clock

    def _build(
        self,
        *,
        store_id: str,
        raw: bytes,
        source_label: str,
        format_key: str | None,
        column_mapping: dict[str, str] | None,
    ) -> ImportPreview:
        return build_preview(
            raw,
            store_id=store_id,
            source_label=source_label,
            today=kst_date(self._clock()),
            format_key=format_key,
            column_mapping=column_mapping,
        )

    def preview(
        self,
        actor: SalesImportActor,
        *,
        store_id: str,
        raw: bytes,
        source_label: str,
        format_key: str | None = None,
        column_mapping: dict[str, str] | None = None,
    ) -> PreviewOutcome:
        preview = self._build(
            store_id=store_id,
            raw=raw,
            source_label=source_label,
            format_key=format_key,
            column_mapping=column_mapping,
        )
        valid = preview.valid_rows()
        keys = [row.idempotency_key for row in valid if row.idempotency_key is not None]
        pairs = sorted(
            {(row.business_date, row.menu_id) for row in valid if row.business_date and row.menu_id}
        )
        state = self._store.lookup_existing(actor, store_id=store_id, keys=keys, pairs=pairs)
        previous = self._store.find_batch(
            actor,
            store_id=store_id,
            file_sha256=preview.file_sha256,
            label_key=preview.source_label_key,
        )
        return PreviewOutcome(
            preview=preview,
            existing_keys=state.existing_keys,
            other_source_pairs=state.other_source_pairs,
            previous_batch=previous,
        )

    def confirm(
        self,
        actor: SalesImportActor,
        *,
        store_id: str,
        raw: bytes,
        source_label: str,
        approval_digest: str,
        format_key: str | None = None,
        column_mapping: dict[str, str] | None = None,
        accept_invalid_rows: bool = False,
    ) -> BatchSummary:
        preview = self._build(
            store_id=store_id,
            raw=raw,
            source_label=source_label,
            format_key=format_key,
            column_mapping=column_mapping,
        )
        # 권한 판정이 먼저다. 저장소가 역할과 매장 범위를 확인한 뒤에야 파일 내용에 대한 오류를
        # 돌려주므로, 권한이 없는 호출자는 항상 403만 받는다.
        previous = self._store.find_batch(
            actor,
            store_id=store_id,
            file_sha256=preview.file_sha256,
            label_key=preview.source_label_key,
        )
        if preview.file_errors:
            raise ImportRejected(preview.file_errors)
        if preview.approval_digest != approval_digest:
            raise ImportDigestMismatch("the file or mapping differs from the approved preview")
        counts = preview.counts
        if counts["invalid"] and not accept_invalid_rows:
            raise ImportHasInvalidRows("invalid rows must be fixed or explicitly skipped")
        if counts["valid"] == 0:
            raise ImportRejected(("no_valid_rows",))
        if previous is not None:
            return replace(previous, deduplicated=True)
        return self._store.commit_batch(
            actor,
            store_id=store_id,
            batch=BatchToCommit(
                batch_id=str(uuid4()),
                preview=preview,
                original_bytes=raw,
                accepted_invalid_rows=bool(counts["invalid"]) and accept_invalid_rows,
                committed_at=self._clock(),
            ),
        )

    def history(
        self, actor: SalesImportActor, *, store_id: str, limit: int = 20
    ) -> list[BatchSummary]:
        return self._store.list_batches(actor, store_id=store_id, limit=limit)

    def detail(self, actor: SalesImportActor, *, batch_id: str) -> BatchDetail | None:
        return self._store.get_batch(actor, batch_id=batch_id)

    def reconciliation(
        self, actor: SalesImportActor, *, store_id: str, date_from: date, date_to: date
    ) -> list[DayReconciliation]:
        if date_from > date_to:
            raise ImportRejected(("date_range_reversed",))
        if date_to - date_from > timedelta(days=MAX_RECONCILIATION_DAYS):
            raise ImportRejected(("date_range_too_long",))
        rows = self._store.sales_rows_for_range(
            actor, store_id=store_id, date_from=date_from, date_to=date_to
        )
        by_day: dict[str, list] = {}
        for row in rows:
            by_day.setdefault(str(row["business_date"]), []).append(row)
        return [
            reconcile_day(by_day[day], business_date=day) for day in sorted(by_day, reverse=True)
        ]
