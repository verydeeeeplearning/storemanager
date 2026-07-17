"""Shared model-boundary scalar contracts."""

from typing import Literal

ModelPurpose = Literal[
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
]

ModelDataClass = Literal["public", "internal", "confidential", "restricted"]
