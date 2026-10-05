"""SPEC conversation-v2 §9: agent proposer, frozen human caller, unchanged maker/checker."""

from __future__ import annotations

from uuid import UUID

from src.domain.errors import InvalidValue

# This UUID denotes authorship only. It has no credentials, membership or execution role.
# Migration 0159 excludes the same reserved value from human membership/staff identities.
AGENT_PROPOSER_ACTOR_ID = "b6d8da0e-6bea-533c-a9d9-65b19d2fd797"


def is_agent_proposer_actor(actor_id: str) -> bool:
    try:
        return str(UUID(actor_id)) == AGENT_PROPOSER_ACTOR_ID
    except (ValueError, TypeError, AttributeError):
        return False


def approval_proposal_identity(
    *, actor_id: str, actor_role: str, auth_type: str, caller_actor_id: str | None
) -> dict[str, str | None]:
    if not actor_id or is_agent_proposer_actor(actor_id):
        raise InvalidValue("reserved agent proposer cannot be a runtime caller")
    if actor_role == "platform_service_account":
        if auth_type != "platform_service_account" or caller_actor_id:
            raise InvalidValue("service approval cannot invent a human caller")
        return {
            "requester_actor_id": actor_id,
            "auth_type": auth_type,
            "caller_actor_id": None,
        }
    if auth_type != "on_behalf_of":
        raise InvalidValue("human approval requires on_behalf_of authority")
    # Legacy in-memory contexts omit caller_actor_id. Modern durable staging must
    # additionally match the original persisted runtime_identity before inserting.
    caller = caller_actor_id or actor_id
    if caller != actor_id:
        raise InvalidValue("approval caller differs from its frozen runtime actor")
    return {
        "requester_actor_id": AGENT_PROPOSER_ACTOR_ID,
        "auth_type": auth_type,
        "caller_actor_id": caller,
    }
