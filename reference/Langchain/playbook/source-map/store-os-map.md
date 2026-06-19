# Store OS Contract Map

This map anchors LangChain harness evidence to local Store OS authority.

## Runtime Identity And Policy
- `src/domain/interfaces/ports.py`: RuntimeIdentity, RuntimeControlKnobs, PolicySnapshot, TokenBudget.
- `test/unit/domain/test_runtime_contracts.py`: exact parity checks for contract fields.

## Model Boundary
- `src/domain/interfaces/ports.py`: ModelGatewayPort, ModelRequest, PrivacyDecision, ModelResult.
- `TESTING.md`: model privacy, trace redaction, cost budget, readiness tests.

## Tool Boundary
- `src/domain/interfaces/ports.py`: ToolCallEnvelope, ToolDecision, ToolPolicyGateway, ToolResult.
- `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: all-tool gateway as syscall boundary.

## Approval And Outbox
- `src/domain/interfaces/ports.py`: ApprovalGate, SideEffectJob, Outbox.
- `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: approval/outbox atomicity and resume nonce.
- `TESTING.md`: P5/P6 security and integration gates.

## HITL And Durable State
- `src/domain/interfaces/ports.py`: RunStateStore, Checkpointer.
- `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: CAS state machine, terminal immutability, checkpoint boundaries.

## RLS And Multitenancy
- `src/domain/interfaces/ports.py`: TenantScope, StateRepository.
- `TESTING.md`: RLS, JWT, cross-tenant, privilege escalation.

## Eval And Promotion
- `docs/plans/PLAN_11_eval_promotion.md`: dataset gates, thresholds, approval, rollback.
- `TESTING.md`: promotion, quality readiness, eval sampling retention.
