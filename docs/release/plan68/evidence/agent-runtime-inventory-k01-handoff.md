# K01 responsibility / next-action / event contracts

2026-10-03. Partial K01 implementation only; no claim of PLAN_68 completion.

## Owned implementation

- `src/domain/entities/manager_responsibility.py`: exact tenant/store scope, policy reference binding, frozen responsibility, version/stop-epoch CAS, activation/pause/stop/resume/completion transitions.
- `src/domain/entities/manager_next_action.py`: immutable evidence/version/freshness binding, read/compute tool argument refs and hashes, non-executable proposal/wait/recheck/completion candidates, current-context selection guard.
- `src/domain/entities/manager_events.py`: normalized source-bound envelope and replay conflict guard; transport ID/receive time may change on replay, authority and payload may not.
- `src/domain/interfaces/ports/manager_responsibilities.py`: persistence protocols; no adapter, queue, graph or endpoint implementation.

## Integration exports requested

Port package re-exports (root owns `ports/__init__.py`):

- `ManagerResponsibilityRepositoryPort`
- `ManagerDecisionRepositoryPort`
- `ManagerEventRepositoryPort`

DTO/function symbols for callers and the root-owned contract sentinel:

- `ManagerWorkScope`, `ResponsibilityPolicyBinding`, `ResponsibilityState`, `ManagerResponsibility`, `ManagerContractConflict`, `transition_manager_responsibility`
- `NextActionKind`, `NextActionSubjectKind`, `ManagerActionBasis`, `ManagerNextAction`, `validate_manager_next_action_selection`
- `ManagerEventType`, `ManagerEvent`, `validate_manager_event_replay`

`ManagerContractConflict` derives from existing `IllegalTransition`. Reference verification is owned by canonical application/repository boundaries: the pure domain cannot confirm that a wakeup/control/completion ref actually exists. The repository contract explicitly requires atomic CAS plus audit and canonical reference checks. A `completion_candidate` does not complete a Case. A draft decision cannot dispatch. No direct tool execution exists in these models.

Selection uses current server-supplied scope, subject version, stop epoch, policy, toolset digest, allowed tool names, evidence versions and time. ToolPolicyGateway remains mandatory after this guard. The guard does not grant external-effect authority. No `mgr01` capability was registered by this subtask.

`ManagerDecisionRepositoryPort.selected` returns `(head_version, decision)` or None. `select` returns the new head version and requires expected head/subject/stop versions; a nonexistent head uses expected version 0. Database transaction/reference enforcement is future K02/K04 work.

## Evidence

1. `agent-runtime-inventory-k01-red.json/.log`: initial targeted collection failed with three missing implementation modules, exit 2.
2. `agent-runtime-inventory-k01-context-red.json/.log`: additional boundary tests exposed mutable/string tool allowlist and malformed current context admission, 4 failed / 25 passed, exit 1.
3. `agent-runtime-inventory-k01-green.json/.log`: 107 passed, exit 0; 76 new domain cases plus related ManagerCase, delegation-policy compiler and clean-architecture regression.
4. `agent-runtime-inventory-k01-ruff.json/.log`: seven owned files pass lint and format check.
5. `agent-runtime-inventory-k01-mypy.json/.log`: four owned source files pass mypy with `--follow-imports=silent`.

No PostgreSQL, browser, model provider, cloud or full-suite test was run in this subtask. Root owns ports re-exports, the runtime-contract sentinel, TESTING synchronization and integrated full contract gates. Conversation/intent models, other agents' files and existing product code were not edited.

## Independent QA follow-up fixes

The earlier 107-pass result predates these fixes; it is not a post-fix full-suite claim.

- Executable bundle identity now uses the existing `require_executable_digest` contract (`sha256:<64 lowercase hex>`). Toolset/arguments/policy content hashes retain their raw 64-hex representation. Digest RED: 2 failed; next-action GREEN: 34 passed. See `agent-runtime-inventory-k01-digest-*` evidence.
- Selection now requires `admission: ManagerActionAdmission` supplied by the server's current lifecycle/authority projection. BLOCKED and RECONCILIATION_ONLY reject every new dispatch even when version and stop epoch match. Existing-effect reconciliation stays in the canonical outbox/receipt path; it is not a new model action.
- `basis_versions` was replaced with `current_basis: tuple[ManagerActionBasis, ...]`. The guard compares canonical ref/version/observed_at/stale_after exactly before using canonical freshness. A proposal cannot extend an evidence TTL without changing source metadata.
- Every repository method now requires keyword-only `actor: ManagerRepositoryActor`. This actor is separate from `ManagerWorkScope` and `event.actor_ref`. Implementations must revalidate current human membership/store/role access or service credential/revocation on every operation and replay. The DTO validates shape and tenant consistency, not live authorization.
- Additional root-owned export: `ManagerRepositoryActor` from `ports.manager_responsibilities`. Additional domain symbol: `ManagerActionAdmission` from `entities.manager_next_action`. Runtime entity imports were not introduced in the port module.
- Admission/basis/actor RED: 21 failed, 11 passed, 51 deselected. GREEN after fixes: **105 owned domain cases passed**. Ruff/format on four changed files and mypy on two changed source files passed. See `agent-runtime-inventory-k01-admission-*` evidence. No DB/full pytest was started alongside the root's full run.
