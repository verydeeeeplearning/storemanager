"""Message worker renewal retains one generation and cannot revive an expired owner."""

from datetime import UTC, datetime
from time import sleep

import pytest
from src.domain.errors import IllegalTransition, PermissionDenied

from test.integration.test_manager_message_processing_pg import claim
from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


def renew(env, receipt, **changes):
    values = dict(
        owner="worker-one",
        expected_generation=receipt.claim_generation,
        now=datetime.now(UTC),
        lease_seconds=60,
    )
    values.update(changes)
    return env["processing"].renew(env["message"].message_id, env["access"], **values)


def test_message_heartbeat_extends_only_its_current_claim(env):
    first = claim(env)
    renewed = renew(env, first)
    assert renewed.lease_until > first.lease_until
    assert renewed.claim_generation == first.claim_generation and renewed.attempts == first.attempts
    assert claim(env, owner="another-worker") is None


@pytest.mark.security
@pytest.mark.parametrize("change", ["owner", "generation", "membership", "expired"])
def test_expired_or_rebound_message_claim_cannot_be_renewed(env, change):
    first = claim(env, lease_seconds=1 if change == "expired" else 30)
    changes = {}
    if change == "owner":
        changes["owner"] = "another-worker"
    elif change == "generation":
        changes["expected_generation"] = first.claim_generation + 1
    elif change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    else:
        sleep(1.05)
    with pytest.raises((IllegalTransition, PermissionDenied)):
        renew(env, first, **changes)
