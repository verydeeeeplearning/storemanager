from __future__ import annotations

from dataclasses import replace

from src.domain.services.soft_memory import MemoryProposalCandidate
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.memory.hooks import RunSoftMemoryProposalHook
from test.builders import make_run_context


class _Service:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[object, object]] = []

    def propose_candidate(self, identity: object, body: object) -> dict[str, object]:
        self.calls.append((identity, body))
        if self.fail:
            raise ConnectionError("database unavailable")
        return {
            "memory_id": "11111111-1111-1111-1111-111111111111",
            "version": 1,
        }


def _candidate(value: str = "concise") -> MemoryProposalCandidate:
    return MemoryProposalCandidate(
        kind="communication",
        key="response_length",
        value=value,
        confidence=0.9,
        ttl_days=30,
        evidence_refs=("fact:user-preference-1",),
    )


def test_runtime_hook_binds_candidate_to_run_artifacts_and_deduplicates(monkeypatch) -> None:
    service = _Service()
    policy = StaticToolPolicyGateway()
    hook = RunSoftMemoryProposalHook(service, lambda: None, policy)
    monkeypatch.setattr(
        hook,
        "_consent_ref",
        lambda identity: "consent:22222222-2222-2222-2222-222222222222",
    )
    ctx = make_run_context(
        actor_role="owner",
        actor_id="user-1",
        allowed_tools={"propose_soft_memory": "R1"},
    )

    refs = hook.propose(ctx, (_candidate(), _candidate()))

    assert refs == ("memory:11111111-1111-1111-1111-111111111111:v1",)
    assert len(service.calls) == 1
    identity, body = service.calls[0]
    assert identity.tenant_id == ctx.identity.tenant_id
    assert identity.actor_id == "user-1"
    assert body.consent_ref == "consent:22222222-2222-2222-2222-222222222222"
    assert body.provenance_ref.startswith(f"run:{ctx.identity.run_id}/")
    assert len(body.source_digest) == 64

    changed = replace(ctx, identity=replace(ctx.identity, prompt_version="p2"))
    hook.propose(changed, (_candidate(),))
    assert service.calls[1][1].source_digest != body.source_digest


def test_runtime_hook_is_fail_safe_and_never_promotes(monkeypatch) -> None:
    service = _Service(fail=True)
    hook = RunSoftMemoryProposalHook(
        service,
        lambda: None,
        StaticToolPolicyGateway(),
    )
    monkeypatch.setattr(
        hook,
        "_consent_ref",
        lambda identity: "consent:22222222-2222-2222-2222-222222222222",
    )

    assert (
        hook.propose(
            make_run_context(
                actor_role="owner",
                actor_id="user-1",
                allowed_tools={"propose_soft_memory": "R1"},
            ),
            (_candidate("person@example.com"),),
        )
        == ()
    )
    assert len(service.calls) == 1


def test_runtime_hook_missing_frozen_allowlist_persists_zero_candidates(monkeypatch) -> None:
    service = _Service()
    policy = StaticToolPolicyGateway()
    hook = RunSoftMemoryProposalHook(service, lambda: None, policy)
    monkeypatch.setattr(hook, "_consent_ref", lambda identity: "consent:1")
    ctx = make_run_context(actor_role="owner", actor_id="user-1", allowed_tools={})

    assert hook.eligible(ctx) is False
    assert hook.propose(ctx, (_candidate(),)) == ()
    assert service.calls == []
    assert policy.audit == []


def test_runtime_hook_quota_denial_persists_zero_candidates(monkeypatch) -> None:
    class DenyQuota:
        def admit(self, call, *, per_run_limit, tenant_daily_limit):  # noqa: ANN001, ANN201
            return False

    service = _Service()
    policy = StaticToolPolicyGateway(quota=DenyQuota())
    hook = RunSoftMemoryProposalHook(service, lambda: None, policy)
    monkeypatch.setattr(hook, "_consent_ref", lambda identity: "consent:1")
    ctx = make_run_context(
        actor_role="owner",
        actor_id="user-1",
        allowed_tools={"propose_soft_memory": "R1"},
    )
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            autonomy_limits={"max_tool_calls": 1, "max_tool_calls_per_day": 1},
        ),
    )

    assert hook.propose(ctx, (_candidate(),)) == ()
    assert service.calls == []
    assert [event["event"] for event in policy.audit] == ["deny"]


def test_runtime_hook_audit_failure_persists_zero_candidates(monkeypatch) -> None:
    class BrokenAuditSink:
        def record(self, entry):  # noqa: ANN001, ANN201
            raise OSError("audit database unavailable")

    service = _Service()
    policy = StaticToolPolicyGateway(audit_sink=BrokenAuditSink())
    hook = RunSoftMemoryProposalHook(service, lambda: None, policy)
    monkeypatch.setattr(hook, "_consent_ref", lambda identity: "consent:1")
    ctx = make_run_context(
        actor_role="owner",
        actor_id="user-1",
        allowed_tools={"propose_soft_memory": "R1"},
    )

    assert hook.propose(ctx, (_candidate(),)) == ()
    assert service.calls == []
    assert [event["event"] for event in policy.audit] == ["authorize", "deny"]
