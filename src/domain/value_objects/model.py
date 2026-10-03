"""Shared model-boundary scalar contracts."""

from typing import Literal

ModelPurpose = Literal[
    "manager_intake",
    "manual_check",
    "grant_match",
    "grant_draft",
    "schedule_explain",
    "support_reply",
    "margin_explain",
    "review_reply",
    "campaign_preview",
    "store_monitor",
    "demand_forecast",
    "order_proposal",
    "eval",
    "okf_ingest",
    # 대화 표면의 질문 하나 (PLAN_58 Phase 2).
    #
    # 🔒 **`margin_explain` 을 빌리지 않는다.** 이 표면이 받는 질문은 마진만이 아니다
    #    (*"오늘 뭐부터 봐야 해요?"* · *"매장 몇 개예요?"*). 가장 가까운 이름을 빌리면
    #    redaction·retention·감사가 전부 **그 기능의 것**으로 기록되고, 나중에 목적별로
    #    무엇이 나갔는지 되짚을 때 마진 설명이 실제보다 넓어 보인다.
    #
    # 🔒 capability 가 아니다 — 이것은 run 을 만들지 않는 **비-그래프** 호출이고,
    #    정책은 `platform_snapshot_for(purpose=...)` 로 얼린다(도구 전부 거부).
    "assistant_query",
]

ModelDataClass = Literal["public", "internal", "confidential", "restricted"]
