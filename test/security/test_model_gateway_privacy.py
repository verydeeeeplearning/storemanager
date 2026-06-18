import pytest

pytestmark = [pytest.mark.security, pytest.mark.awaiting_impl]


def test_model_call_requires_privacy_policy_decision():
    """Provider calls require data class, purpose, consent, redaction, and trace policy."""
    raise NotImplementedError("ModelGatewayPort must reject ModelRequest without PrivacyDecision")


def test_confidential_raw_payload_cannot_be_sent_to_provider():
    """Confidential+ data must be masked unless transfer is explicitly allowed."""
    raise NotImplementedError("ModelGatewayPort must enforce data classification policy")
