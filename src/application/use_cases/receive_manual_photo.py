"""사진 캡처 수신 use case — manual_checks append-only insert (PLAN_03 Phase 2 · SPEC §12.2).

업로드(StoredFile)는 PLAN_02 UploadDriver가 만든 무결성 메타(서버 captured_at·sha256·tenant
prefix)를 가진다. 이 use case는 그것을 manual_checks에 **insert만** 한다(append-only, 진단
§D-3). RLS는 scope GUC가 강제 — 타 테넌트 tenant_id는 WITH CHECK로 거부된다. 포트에만 의존.
"""

from __future__ import annotations

from uuid import uuid4

from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.value_objects.driver_data import StoredFile


def receive_manual_photo(
    *,
    stored: StoredFile,
    store_id: str,
    manual_id: str,
    submitted_by: str,
    repo: StateRepository,
    scope: TenantScope,
) -> Row:
    """업로드 메타를 manual_checks에 append-only로 적재하고 적재된 행을 반환."""
    row: Row = {
        "id": str(uuid4()),
        "tenant_id": stored.tenant_id,
        "store_id": store_id,
        "manual_id": manual_id,
        "submitted_by": submitted_by,
        "photo_object_path": stored.key,
        "captured_at": stored.captured_at,  # 서버 시각(클라이언트 신뢰 금지)
        "content_sha256": stored.sha256,
        "status": "received",
    }
    return repo.insert("manual_checks", row, scope)
