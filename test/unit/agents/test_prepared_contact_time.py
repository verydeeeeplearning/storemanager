"""Transport seam and in-memory owner queue only; no product contact permission proof."""

import pytest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import validate_manager_contact_approval_source
from src.infrastructure.agents.prepared_decision_seam import PreparedDecisionDriver

from test.builders import make_run_context
from test.fakes import FakeTenantScope
from test.unit.agents.test_prepared_decision_seam import _binding, _decision, _Stager
from test.unit.domain.test_manager_contact_preview import NOW, selected
from test.unit.infrastructure.test_manager_contact_approval_staging import (
    Database,
    identity,
    queue,
    rows,
)
from test.unit.infrastructure.test_manager_contact_approval_time import prepared


def test_existing_seam_transports_exact_public_payload_and_semantic_hash():
    value, _ = prepared()
    ctx = make_run_context(capability="peo01")
    binding = _binding(**value.stager_fields())
    stager = _Stager()
    outcome = PreparedDecisionDriver(lambda *_: (_decision(ctx), binding), stager)(
        ctx, FakeTenantScope(ctx.identity.tenant_id)
    )
    assert outcome.termination_reason == "waiting_approval" and outcome.done is False
    [(_, _, intent)] = stager.calls
    for key in [
        "manager_contact_preview",
        "manager_contact_semantic_hash",
        "execute_before",
        "preview_ref",
        "action_preview",
    ]:
        assert intent[key] == binding[key]


@pytest.mark.parametrize("removed", ["manager_contact_preview", "manager_contact_semantic_hash"])
def test_partial_typed_binding_is_refused_before_stager(removed):
    value, _ = prepared()
    ctx = make_run_context(capability="peo01")
    binding = _binding(**value.stager_fields())
    binding.pop(removed)
    stager = _Stager()
    with pytest.raises(InvalidValue, match="both typed"):
        PreparedDecisionDriver(lambda *_: (_decision(ctx), binding), stager)(
            ctx, FakeTenantScope(ctx.identity.tenant_id)
        )
    assert stager.calls == []


def test_blocked_policy_never_reaches_the_transport_stager():
    value, _ = prepared()
    ctx = make_run_context(capability="peo01")
    stager = _Stager()
    outcome = PreparedDecisionDriver(
        lambda *_: (_decision(ctx, blocked=True), _binding(**value.stager_fields())), stager
    )(ctx, FakeTenantScope(ctx.identity.tenant_id))
    assert outcome.termination_reason == "policy_denied" and stager.calls == []


def contact_rows(db):
    rows(db)
    value, current = prepared()
    db.runs[-1].update(value.stager_fields())
    return value, current


def test_current_v2_queue_uses_the_existing_reviewer_guard(monkeypatch):
    db = Database()
    value, current = contact_rows(db)
    seen = []

    def guard(cur, reviewer, public):
        assert cur is db and reviewer == identity()
        validate_manager_contact_approval_source(
            public, current_selected=selected(), current_contact=current, at=NOW
        )
        seen.append(public)

    result = queue(db, monkeypatch, guard)[-1]
    assert seen == [value.public_preview]
    assert result["review_state"] == "ready"
    assert result["manager_contact_preview"] == value.public_preview.to_payload()
    assert result["preview_ref"] == value.stager_fields()["preview_ref"]


@pytest.mark.parametrize("configured", [False, True])
def test_unavailable_v2_queue_keeps_only_safe_operational_reference(monkeypatch, configured):
    db = Database()
    value, _ = contact_rows(db)

    def deny(*_):
        raise PermissionDenied("private source unavailable")

    result = queue(db, monkeypatch, deny if configured else None)[-1]
    assert result["review_state"] == "unavailable"
    assert (
        result["manager_contact_preview"] is None
        and result["manager_contact_semantic_hash"] is None
    )
    assert result["preview_ref"] == value.stager_fields()["preview_ref"]
    assert value.public_preview.contact.message not in str(result)
    assert "private source unavailable" not in str(result)
