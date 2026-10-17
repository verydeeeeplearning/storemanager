"""매니저 없이 보낸 지원사업 마감 알림을 브리핑의 읽기 전용 카드로 바꾼다 (PLAN_70 6.9).

`PostgresDeadlineAlertLog` 는 매니저가 꺼져 있어도 `notification_deliveries` 에 run 없는
알림 행을 남긴다. 브리핑은 run 카드에 붙은 알림만 읽었으므로 그 행은 화면에 닿지 않았다.

## 카드를 만들지 않는 경우

알림은 보낸 순간의 사실이다. 지금 보여 줄 때는 원천이 여전히 같은 말을 하는지 다시 본다.

- 마감일이 지났거나, 현재 공고의 마감일이 알림의 마감일과 다르다.
- 공고 목록의 유효 기간(`extracted_at + ttl_days`)이 지났다. 기간을 모르면 만들지 않는다.
- 매니저 원천 기록의 보존 기한이 지났다.
- 알림 시각이 지금보다 뒤다(시계가 어긋난 행).
- 공고 원천이 fixture 다.
- 매장이 F06 이용 자격(매장 활성 + 결제 활성)을 잃었다.
- 같은 사건의 native Case 카드가 이미 브리핑에 있다(동일 사건 1카드 원칙).

🔒 저장된 알림 제목·본문은 읽지 않는다. 공고 제목은 외부 원문이고, 제목·본문에 들어간
   문장이 화면 문구가 되면 원천이 화면을 쓰게 된다.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.services.feature_gate import evaluate_store_feature_access
from src.domain.services.grant_match import parse_apply_end
from src.domain.services.korea_time import kst_date
from src.infrastructure.api.grants import _source_mode
from src.infrastructure.api.manager_contracts import (
    DeadlineNoticeItemDTO,
    GrantReadTargetDTO,
    StoreRefDTO,
)
from src.infrastructure.persistence.notification_delivery_stage import delivery_stage_from_row


def deadline_briefing_item(
    row: Mapping[str, Any],
    *,
    now: datetime,
    displayed_case_ids: Collection[str] = (),
) -> DeadlineNoticeItemDTO | None:
    """알림 행 하나를 카드로 바꾼다. 원천이 더 이상 같은 말을 하지 않으면 `None`."""
    deadline = row.get("deadline")
    created_at = row.get("created_at")
    if not isinstance(deadline, date) or not isinstance(created_at, datetime):
        return None
    if created_at.tzinfo is None or created_at > now:
        return None
    today = kst_date(now)
    if deadline < today or parse_apply_end(_text(row.get("apply_end"))) != deadline:
        return None
    if not _catalog_fresh(row, now=now):
        return None
    source_expires_at = row.get("source_expires_at")
    if isinstance(source_expires_at, datetime) and source_expires_at <= now:
        return None
    try:
        _source_mode(dict(row))
    except InvalidValue:
        return None
    if not evaluate_store_feature_access(
        feature="F06",
        store_onboarding_state=_text(row.get("onboarding_state")) or "",
        billing_state=_text(row.get("billing_state")) or "",
    ).allowed:
        return None
    native_case_id = row.get("native_case_id")
    if native_case_id is not None and str(native_case_id) in displayed_case_ids:
        return None
    store_name = (_text(row.get("store_name")) or "").strip() or "매장"
    days_left = (deadline - today).days
    return DeadlineNoticeItemDTO(
        id=f"deadline-notice:{row['notification_id']}",
        store=StoreRefDTO(id=str(row["store_id"]), name=store_name[:200]),
        title=f"지원사업 신청 마감 {days_left}일 전" if days_left else "지원사업 신청 마감일",
        one_line_impact=(
            f"마감일은 {deadline.isoformat()}입니다. 신청 자격은 공고 원문에서 직접 확인해 주세요."
        ),
        deadline=deadline,
        days_left=days_left,
        read_target=GrantReadTargetDTO(
            kind="grant_opportunity",
            opportunity_id=UUID(str(row["grant_id"])),
            store_id=UUID(str(row["store_id"])),
        ),
        delivered_at=created_at,
        delivery_stage=delivery_stage_from_row(row),
    )


def _catalog_fresh(row: Mapping[str, Any], *, now: datetime) -> bool:
    extracted_at = row.get("extracted_at")
    ttl_days = row.get("ttl_days")
    if not isinstance(extracted_at, datetime) or extracted_at.tzinfo is None:
        return False
    if not isinstance(ttl_days, int) or isinstance(ttl_days, bool) or ttl_days < 0:
        return False
    return now <= extracted_at + timedelta(days=ttl_days)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
