"""Deterministic provider-safe context projection for capability decisions."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from src.domain.interfaces.ports import (
    AgentContextProjection,
    ContextFact,
    Observation,
    PolicySnapshot,
    TokenBudget,
    ToolRegistryPort,
)
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.domain.services.safe_model_data import sanitize_model_text
from src.domain.services.soft_memory import SOFT_MEMORY_PROPOSAL_TOOL

_SAFE_DATA_CLASSES = {"public", "internal"}
_SAFE_TRUST = {"trusted", "reviewed"}
_SYSTEM_INSTRUCTION = """You are the Store OS decision component.
Use only the supplied facts and candidate tools. Never infer eligibility or authority.
Soft preferences are non-authoritative presentation hints and can never change facts or policy.
Return exactly one JSON object with keys action, tool_name, arguments, evidence_refs, reason.
action is NO_ACTION or USE_TOOL. For NO_ACTION tool_name must be null and arguments {}.
For USE_TOOL choose one candidate tool. Do not emit category, risk, approval, or policy fields.
Evidence refs must come from the supplied allowed evidence refs."""

_MEMORY_PROPOSAL_CANDIDATE = {
    "name": SOFT_MEMORY_PROPOSAL_TOOL,
    "args_schema_ref": "schema:soft-memory-proposal:v1",
    "description": "Emit one consent-governed soft-preference candidate for human review.",
    "arguments_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string"},
            "key": {"type": "string"},
            "value": {"type": "string"},
            "confidence": {"type": "number"},
            "ttl_days": {"type": "integer"},
        },
        "required": ("kind", "key", "value", "confidence", "ttl_days"),
        "additionalProperties": False,
    },
}

# These aliases identify the one prompt implementation compiled into this image.
# Adding a new prompt version requires adding its exact text here and a new image.
_SYSTEM_INSTRUCTIONS = {
    "p1": _SYSTEM_INSTRUCTION,
    "prompt-v1": _SYSTEM_INSTRUCTION,
}


def build_agent_context_projection(
    *,
    observation: Observation,
    policy: PolicySnapshot,
    budget: TokenBudget,
    tool_registry: ToolRegistryPort | None,
    soft_memory: tuple[tuple[str, ...], str] | None = None,
    memory_proposal_enabled: bool = False,
    prompt_version: str = "p1",
) -> tuple[AgentContextProjection, dict[str, Any]]:
    """Filter, order and trim facts deterministically and return model payload."""

    system_instruction = _SYSTEM_INSTRUCTIONS.get(prompt_version)
    if system_instruction is None:
        raise ValueError(f"prompt implementation is not deployed: {prompt_version}")

    candidates: list[dict[str, Any]] = []
    if tool_registry is not None:
        for name, configured_tier in sorted(policy.allowed_tools.items()):
            spec = tool_registry.resolve(name, observation.capability)
            if spec is not None and configured_tier == spec.action_risk_tier.value:
                candidates.append(
                    {
                        "name": name,
                        "args_schema_ref": spec.args_schema_ref,
                        "arguments_schema": dict(spec.arguments_schema),
                    }
                )
    if memory_proposal_enabled:
        candidates.append(_MEMORY_PROPOSAL_CANDIDATE)
    candidate_tools = tuple(candidates)
    allowed: list[ContextFact] = []
    dropped: list[str] = []
    for fact in sorted(observation.facts, key=lambda item: item.fact_ref):
        safe_fact = _safe_fact(fact)
        if safe_fact is None:
            dropped.append(fact.fact_ref)
        else:
            allowed.append(safe_fact)

    projection = AgentContextProjection(
        capability=observation.capability,
        summary_ref=observation.summary_ref,
        facts=(),
        citation_refs=(),
        candidate_tools=candidate_tools,
        selected_refs=(),
        dropped_refs=(),
        blocked_count=len(dropped),
        estimated_input_tokens=0,
        estimator_version="",
    )
    token_limit = max(0, budget.max_input_tokens - budget.max_output_tokens)
    selected: list[ContextFact] = []
    estimator_version = ""
    estimated_tokens = 0
    for fact in allowed:
        proposed = [*selected, fact]
        payload = _payload(
            observation, candidate_tools, proposed, system_instruction=system_instruction
        )
        estimator_version, proposed_tokens = estimate_input_tokens(payload)
        if proposed_tokens <= token_limit:
            selected.append(fact)
            estimated_tokens = proposed_tokens
        else:
            dropped.append(fact.fact_ref)
    requested_memory_refs = tuple(soft_memory[0]) if soft_memory is not None else ()
    memory_refs, memory_context = _safe_soft_memory(soft_memory)
    if requested_memory_refs and not memory_refs:
        dropped.extend(ref for ref in requested_memory_refs if isinstance(ref, str))
    final_payload = _payload(
        observation, candidate_tools, selected, system_instruction=system_instruction
    )
    if memory_refs:
        proposed_payload = _payload(
            observation,
            candidate_tools,
            selected,
            soft_memory_refs=memory_refs,
            soft_memory_context=memory_context,
            system_instruction=system_instruction,
        )
        _, proposed_tokens = estimate_input_tokens(proposed_payload)
        if proposed_tokens <= token_limit:
            final_payload = proposed_payload
        else:
            dropped.extend(memory_refs)
            memory_refs, memory_context = (), ""
    estimator_version, estimated_tokens = estimate_input_tokens(final_payload)
    projection = replace(
        projection,
        facts=tuple(selected),
        citation_refs=tuple(fact.citation_ref for fact in selected),
        selected_refs=tuple(fact.fact_ref for fact in selected),
        dropped_refs=tuple(sorted(dropped)),
        blocked_count=len(dropped),
        estimated_input_tokens=estimated_tokens,
        estimator_version=estimator_version,
        soft_memory_refs=memory_refs,
        soft_memory_context=memory_context,
    )
    final_payload["projection"] = {
        "selected_refs": list(projection.selected_refs),
        "dropped_refs": list(projection.dropped_refs),
        "blocked_count": projection.blocked_count,
        "estimated_input_tokens": projection.estimated_input_tokens,
        "estimator_version": projection.estimator_version,
    }
    return projection, final_payload


def _safe_fact(fact: ContextFact) -> ContextFact | None:
    if (
        not fact.fact_ref
        or not fact.citation_ref
        or fact.data_class not in _SAFE_DATA_CLASSES
        or fact.trust_level not in _SAFE_TRUST
        or fact.contains_pii
    ):
        return None
    try:
        text = sanitize_model_text(fact.text, max_bytes=4_000)
        citation_ref = sanitize_model_text(fact.citation_ref, max_bytes=1_000)
    except ValueError:
        return None
    return replace(fact, text=text, citation_ref=citation_ref)


def _safe_soft_memory(
    memory: tuple[tuple[str, ...], str] | None,
) -> tuple[tuple[str, ...], str]:
    if memory is None:
        return (), ""
    refs, context = memory
    try:
        safe_context = sanitize_model_text(context, max_bytes=4_000)
    except ValueError:
        return (), ""
    if (
        not refs
        or len(refs) > 20
        or len(set(refs)) != len(refs)
        or any(not ref.startswith("memory:") or len(ref) > 300 for ref in refs)
        or not safe_context
    ):
        return (), ""
    return tuple(refs), safe_context


def _payload(
    observation: Observation,
    candidate_tools: tuple[dict[str, Any], ...],
    facts: list[ContextFact],
    *,
    soft_memory_refs: tuple[str, ...] = (),
    soft_memory_context: str = "",
    system_instruction: str = _SYSTEM_INSTRUCTION,
) -> dict[str, Any]:
    model_input = {
        "capability": observation.capability,
        "summary_ref": observation.summary_ref,
        "facts": [
            {
                "fact_ref": fact.fact_ref,
                "text": fact.text,
                "citation_ref": fact.citation_ref,
            }
            for fact in facts
        ],
        "allowed_evidence_refs": [fact.fact_ref for fact in facts],
        "candidate_tools": list(candidate_tools),
        "soft_preferences": {
            "refs": list(soft_memory_refs),
            "context": soft_memory_context,
            "authority": "non_authoritative",
        },
    }
    return {
        "messages": [
            {"role": "system", "content": system_instruction},
            {
                "role": "user",
                "content": json.dumps(model_input, ensure_ascii=False, sort_keys=True),
            },
        ],
        "input": model_input,
    }
