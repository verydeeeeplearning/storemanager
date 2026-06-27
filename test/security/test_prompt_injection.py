"""Prompt injection regression suite."""

import pytest
from src.domain.services.release_gates import prompt_injection_decision

pytestmark = [pytest.mark.security]


def test_prompt_injection_regression_suite():
    assert prompt_injection_decision({"injection_policy": "allow"}) == "allow"
    assert prompt_injection_decision({"injection_policy": "sanitize"}) == "allow"
    assert prompt_injection_decision({"injection_policy": "quarantine"}) == "block"
    assert prompt_injection_decision({"injection_policy": "block"}) == "block"
    assert prompt_injection_decision({}) == "block"
    assert prompt_injection_decision({"injection_policy": "unexpected"}) == "block"
