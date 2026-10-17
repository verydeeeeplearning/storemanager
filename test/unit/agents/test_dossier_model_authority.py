"""Case authority is checked on each call, before delegation to the model gateway."""

from types import SimpleNamespace

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.dossier_model_authority import (
    DossierAuthorityModelGateway,
    PostgresDossierModelAuthority,
)

from test.builders import make_model_request


def test_each_model_call_is_checked_before_the_existing_gateway_can_reserve_or_send():
    allowed, calls = [True], []

    def check(request):
        assert request == "request"
        if not allowed[0]:
            raise PermissionDenied("purpose consent revoked")

    gateway = DossierAuthorityModelGateway(
        SimpleNamespace(complete=lambda *_args: calls.append("provider") or "result"), check
    )
    assert gateway.complete("request", "policy", "budget") == "result"
    allowed[0] = False
    with pytest.raises(PermissionDenied):
        gateway.complete("request", "policy", "budget")
    assert calls == ["provider"]


def test_a_foreign_scope_is_rejected_before_opening_a_database_connection():
    authority = PostgresDossierModelAuthority(lambda: pytest.fail("foreign scope reached DB"))
    request = make_model_request()
    with pytest.raises(PermissionDenied, match="binding changed"):
        authority({"tenant_id": "foreign"}, SimpleNamespace(tenant_id="foreign"), request)
