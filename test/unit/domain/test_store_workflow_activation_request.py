"""Operational activation from chat needs an explicit request in the owner's own words."""

import pytest
from src.domain.entities.store_workflow_change import requests_activation


@pytest.mark.parametrize(
    "text",
    [
        "조건을 추가하고 바로 적용해 주세요.",
        "매일 아침 9시에 돌아가게 해 줘",
        "이제 운영에 반영해 주세요",
        "자동으로 실행되게 켜 줘",
    ],
)
def test_explicit_requests_allow_activation(text):
    assert requests_activation(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "조건만 추가해 주세요.",
        "수정만 하고 적용하지 마세요.",
        "아직 적용은 하지 말고 초안만 바꿔 줘",
        "운영에는 반영하지 말아 주세요",
        "",
    ],
)
def test_edits_without_or_against_activation_do_not_activate(text):
    assert requests_activation(text) is False
