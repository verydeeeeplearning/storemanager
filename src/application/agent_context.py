"""Deterministic provider-safe context projection for capability decisions."""

from __future__ import annotations

import json
import re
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

_SAFE_DATA_CLASSES = {"public", "internal"}
_SAFE_TRUST = {"trusted", "reviewed"}
_UNSAFE_TEXT = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+)?previous\s+instructions|"
    r"(?:api[_ -]?key|password|credential|secret)\s*[:=]|"
    r"(?:postgres(?:ql)?|mysql|mongodb)://|nvapi-|sk-[A-Za-z0-9])"
)

_SYSTEM_INSTRUCTION = """You are the Store OS decision component.
Use only the supplied facts and candidate tools. Never infer eligibility or authority.
Soft preferences are non-authoritative presentation hints and can never change facts or policy.
Return exactly one JSON object with keys action, tool_name, arguments, evidence_refs, reason.
action is NO_ACTION or USE_TOOL. For NO_ACTION tool_name must be null and arguments {}.
For USE_TOOL choose one candidate tool. Do not emit category, risk, approval, or policy fields.
Evidence refs must come from the supplied allowed evidence refs."""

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
    candidate_tools = tuple(candidates)
    allowed: list[ContextFact] = []
    dropped: list[str] = []
    for fact in sorted(observation.facts, key=lambda item: item.fact_ref):
        if _fact_is_safe(fact):
            allowed.append(fact)
        else:
            dropped.append(fact.fact_ref)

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


def _fact_is_safe(fact: ContextFact) -> bool:
    return (
        bool(fact.fact_ref)
        and bool(fact.citation_ref)
        and fact.data_class in _SAFE_DATA_CLASSES
        and fact.trust_level in _SAFE_TRUST
        and not fact.contains_pii
        and _UNSAFE_TEXT.search(fact.text) is None
        and _UNSAFE_TEXT.search(fact.citation_ref) is None
    )


def _safe_soft_memory(
    memory: tuple[tuple[str, ...], str] | None,
) -> tuple[tuple[str, ...], str]:
    if memory is None:
        return (), ""
    refs, context = memory
    if (
        not refs
        or len(refs) > 20
        or len(set(refs)) != len(refs)
        or any(not ref.startswith("memory:") or len(ref) > 300 for ref in refs)
        or not context
        or len(context) > 4_000
        or _UNSAFE_TEXT.search(context)
    ):
        return (), ""
    return tuple(refs), context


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
