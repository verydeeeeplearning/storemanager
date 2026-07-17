"""Durable exact replay boundary for outer model completions."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from src.domain.interfaces.ports import (
    EmbeddingResult,
    ModelGatewayPort,
    ModelRequest,
    ModelResult,
    PolicySnapshot,
    TokenBudget,
)
from src.infrastructure.agents.model_replay import (
    InnerModelReplayStore,
    ModelReplayConflict,
)


def outer_model_replay_binding(
    request: ModelRequest,
    policy: PolicySnapshot,
    budget: TokenBudget,
    *,
    operation: str = "complete",
) -> str:
    """Bind one logical outer call without persisting its prompt or lease claim."""

    if operation != "complete":
        raise ModelReplayConflict("outer model replay operation is invalid")
    request_payload = asdict(request)
    request_payload.pop("lease_owner")
    request_payload.pop("run_version")
    raw_payload = request_payload.pop("raw_payload")
    context_projection = request_payload.pop("context_projection")
    request_payload["raw_payload_digest"] = _canonical_digest(raw_payload)
    request_payload["context_projection_digest"] = _canonical_digest(context_projection)
    return _canonical_digest(
        {
            "schema": "outer-model-replay-binding.v1",
            "operation": operation,
            "model_request": request_payload,
            "policy_snapshot": asdict(policy),
            "token_budget": asdict(budget),
        }
    )


@dataclass(frozen=True)
class ReplayModelGateway:
    """Replay ``complete`` exactly; leave classify/embed on their existing paths."""

    gateway: ModelGatewayPort
    replay_store: InnerModelReplayStore

    def complete(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> ModelResult:
        binding = outer_model_replay_binding(request, policy, budget)
        claim = self.replay_store.claim(request, policy, binding)
        if claim.result is not None:
            return claim.result
        if claim.owner_token is None:
            raise ModelReplayConflict("outer model replay claim has no owner")
        fresh = self.gateway.complete(request, policy, budget)
        return self.replay_store.complete(
            request,
            policy,
            binding,
            claim.owner_token,
            fresh,
        )

    def classify(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> ModelResult:
        return self.gateway.classify(request, policy, budget)

    def embed(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
    ) -> EmbeddingResult:
        return self.gateway.embed(request, policy, budget)


def _canonical_digest(value: Any) -> str:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ModelReplayConflict("outer model replay binding is invalid") from exc
    return hashlib.sha256(encoded).hexdigest()
