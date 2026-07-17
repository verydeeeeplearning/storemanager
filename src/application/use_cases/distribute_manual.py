"""매뉴얼 배포 use case — 본사 커스텀 버전 배포(L2) (PLAN_03 Phase 4).

본사(admin)가 커스텀 매뉴얼 새 버전을 대상 매장에 배포한다. 배포는 admin 권한이 필요하며
(RBAC commit 게이트), 버전을 증가시켜 추적 가능하게 한다. 비-admin은 거부. 포트/도메인 의존.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from src.application.rbac import authorize_tool_for_role
from src.domain.entities.manual import Manual


def distribute_manual(
    *, actor: Any, manual: Manual, target_store_ids: list[str]
) -> tuple[Manual, list[str]]:
    """매뉴얼 버전을 올려 대상 매장에 배포. (새 Manual, 배포 매장 목록) 반환."""
    authorize_tool_for_role(actor.role, "commit")  # L2 배포 = admin 권한 server-side 강제
    new_manual = replace(manual, version=manual.version + 1)
    return new_manual, list(target_store_ids)
