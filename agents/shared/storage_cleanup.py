"""API 가시성을 먼저 확인한 뒤 삭제합니다. 사용자 요청이나 모델을 다시 실행하지 않습니다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from agents.shared.storage import StorageBinding


@dataclass(frozen=True, slots=True)
class PurgeReceipt:
    thread_id: str
    binding_ref: str
    status: str
    confirmed: bool
    checked_at: datetime


def purge_thread(
    client: httpx.Client,
    binding: StorageBinding,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PurgeReceipt:
    now = clock()

    def receipt(status: str, confirmed: bool = False) -> PurgeReceipt:
        return PurgeReceipt(binding.thread_id, binding.ref, status, confirmed, clock())

    if now < binding.input_expires_at:
        return receipt("not_due")
    path = f"/threads/{binding.thread_id}"
    try:
        visible = client.head(path, follow_redirects=False)
        if visible.status_code != 200:
            # A hidden 404 does not prove deletion. Store OS may reconcile a previous receipt.
            return receipt("not_observed" if visible.status_code == 404 else "probe_rejected")
        deleted = client.delete(path, follow_redirects=False)
        if deleted.status_code not in (200, 202, 204, 404):
            return receipt("delete_deferred" if deleted.status_code == 409 else "delete_rejected")
        absent = client.head(path, follow_redirects=False)
        if absent.status_code == 404:
            return receipt("thread_absent_after_delete", True)
        return receipt("still_present" if absent.status_code == 200 else "confirmation_unavailable")
    except httpx.HTTPError:
        return receipt("transport_unavailable")
