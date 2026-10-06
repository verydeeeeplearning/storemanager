# Independent PLAN68 architecture review

Read-only review of canonical working tree `/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager`, branch `codex/plan68-u05`, with uncommitted recurring work. No product edits, tests, migrations, servers, external actions, or further agents. Findings below are source-derived; they do not establish the state of a deployed database. The prior pause diagnosis was context, not a conclusion adopted without inspection.

## Verdict

PLAN68's central separation is sound: a durable responsibility groups concrete Cases; Cases own business outcomes; policy/approval/outbox remain execution authority; conversation and checkpoint have different lifetimes. A second generic agent loop or replacing these with one mutable conversation object would remove useful safety and recovery semantics.

The implementation nevertheless has a real architecture weakness: invariant definitions and supported lifecycle states are manually maintained across domain, Python adapters, SQL function replacements, and composition. This is more than excessive prose or an unfinished callback. There is already a concrete existing-flow regression demonstrating drift. The remedy can remain local; a broad rewrite is not supported by this review.

## Findings

### 1. P1 / high current code regression: the new parent migration regresses an existing Case producer contract

`0170_manager_recurring_acceptance.sql:394` replaces `app.validate_manager_business_capability_binding`. Its final producer predicate at lines 424–431 requires `manager_stage='plan'` and the original plan instruction. It drops the reassess branch explicitly introduced by `0154_manager_reassessment_results.sql:138–149`.

The current producer emits `manager_stage='reassess'` at `src/infrastructure/runtime/manager_reassess_runs.py:34`. Python explicitly permits this Case-only producer at `src/infrastructure/persistence/manager_decision_repository.py:282–294`. Publishing a new reassessment decision calls the same decision append writer at `src/infrastructure/persistence/manager_reassessment_store.py:395`. The existing table trigger invokes this function (`0140_manager_intent_pipeline.sql:577–578`). Consequently, after applying 0170, a valid reassessment producer accepted by Python fails the SQL predicate and raises SQLSTATE 23503 at 0170:432.

This is a high-confidence static contradiction, not a newly executed failing test. It is confined to the uncommitted migration; no claim that production has regressed. Existing reassessment integration files available for later authorized verification include `test/integration/test_manager_reassessment_tick_e2e_pg.py` and `test/integration/test_manager_reassessment_source_clock_pg.py`.

Architectural implication: manually replacing shared, increasingly broad SQL guard bodies lets an unrelated feature erase earlier admitted behavior. Here the Python and database validation surfaces really disagree; this is stronger evidence than counting the number of snapshots or checks.

Smallest repair: preserve the latest 0154 producer predicate, add only the parent subject branch, and retain cross-producer regression coverage. Longer-term local improvement: split subject lookup from common producer eligibility, or express reviewed routing metadata in a protected catalog consumed by both guards. Keep DB constraints and RLS; do not delete them to reduce duplication.

### 2. P2 / medium contract-evolution issue: accepted responsibility lifecycle is not evolvable under the current storage contract

The domain transition contract allows resumed responsibilities and requires a new acceptance reference for a non-proposed resume (`src/domain/entities/manager_responsibility.py:249–252`). It permits changing the policy binding during acceptance/resume at lines 235–238. PLAN68 explicitly requires a new revision/epoch, current authority, and no resurrection of old approvals (`docs/plans/PLAN_68A_agent_manager_contracts.md:440`).

Current acceptance storage permits exactly one immutable snapshot per parent: `0170_manager_recurring_acceptance.sql:24` has `UNIQUE(tenant_id,responsibility_id)` and lines 64–67 install immutable update/delete behavior. The parent's acceptance FK is generated from its acceptance reference (lines 84–87). A second reviewed acceptance for the same responsibility therefore cannot be persisted under this schema. Generating a new parent ID changes the product identity and loses same-responsibility revision semantics; that is not the domain contract currently written.

There are also deliberate stage restrictions: accepted parents are only version 1, epoch 0 (0170:93–96); accepted-parent command audit refuses UPDATE (0170:341–342); the older update fence still only admits PROPOSED→STOP_REQUESTED and treats policy and all non-state payload fields as immutable (`0139_manager_conversation_foundation.sql:597–611`); the responsibility repository only supports proposed/stop-requested objects with no accepted references (`manager_responsibility_repository.py:159–174`). These restrictions are safe failure closures while K10 remains unfinished. They should not individually be misrepresented as unexpected regressions. Together with the one-snapshot cardinality they establish that finishing control requires a contract migration, not merely runtime wiring. A future resume owner could introduce another kind of owned acceptance/control receipt and change these bindings; that is an explicit contract extension. There is no completed resume implementation being regressed here, unlike finding 1.

Smallest coherent model: stable parent identity + immutable acceptance revisions + separate mutable lifecycle version/stop epoch. Key an accepted revision by parent and acceptance revision; let parent point to the current reviewed revision; round identity binds reviewed revision, epoch, and ordinal. Preserve initial receipt and old reviews. An alternative is to resume the same immutable review under a new authorization/control receipt rather than new acceptance; that is smaller only if changing goals/schedule/policy stays unsupported and the domain contract is explicitly narrowed.

### 3. Medium, conditional activation defect: a durable promise can be accepted with no assembled consumer

The only source use of `MANAGER_RESPONSIBILITIES_ENABLED` is the acceptance-repository construction (`src/infrastructure/composition/parts.py:1192`). `accept_parent` constructs ACTIVE/SCHEDULED parent and real first wakeup and returns ACCEPTED (`manager_recurring_acceptance_owner.py:105–139,225–235`). Tick assembly consumes Case monitoring and Case reassessment passes only (`composition/runtime.py:2992–2995,3031–3050`). Existing target resolution requires a Case and `ManagerAcceptedIntentSnapshot` (`manager_wakeup_store.py:152–158,252–306`). The new recurring decision cannot even be selected by the common mgr01 responsibility selector yet (`manager_decision_repository.py:528–530`).

The main plan specifically forbids active responsibility success while the follow-up consumer is unprepared (`docs/plans/PLAN_68_agent_first_manager.md:427`). An environment can enable the parent acceptance producer independently of consumer readiness; a durable ledger row proves registration, not eventual execution.

Qualification: this is staged, unreleased work with an explicit feature flag and intentionally RED round tests. It is not evidence of already shipped false promises. The absent consumer itself is normal unfinished implementation; the lack of a capability/readiness coupling is a design defect in how activation is exposed.

Smallest correction: admission must require an assembled responsibility-round consumer and control barrier contract, or leave the reviewed request pending activation. One bounded parent handler should reuse the existing claim/lease/run-factory machinery; do not coerce a responsibility ID into `case_id`, invent an umbrella Case, or start another scheduler.

### 4. Medium future extensibility risk: cadence is typed; recurring business scope is not yet typed

`ManagerResponsibilitySchedule` contains only start/end/seconds/latest-only restart (`manager_recurring_intent.py:21–40`). The accepted parent retains a single `ManagerIntentPayload` with target refs, per-task completion contract and tool arguments (`manager_intent.py:39–55`); it does not encode whether business dates/periods are fixed or roll forward per occurrence. The original evidence date is injected into authority (`manager_work_evidence.py:71–78`). Current source adapters require `manager_business_date` for F03/F05, and staffing maps that date to exactly one week (`manager_work_sources.py:75–103,171–176`).

Thus “recheck this week's staffing every day” and “manage the new staffing week every week” need different reviewed templates. The current schedule alone cannot express that distinction. No wrong future child has been observed because the round consumer is absent. This is an underspecified extensibility boundary, not a demonstrated execution bug. The first round RED at `test/integration/test_manager_responsibility_rounds_pg.py:31–69` tests identity/reservation and absence of a completed result; it does not establish later rounds use the appropriate business scope or actual work driver.

Smallest choices: explicitly restrict repeated requests to the same reviewed business scope initially; or add a small typed per-workload scope rule reviewed by the human (fixed period versus period derived from slot). Reject unsupported rolling semantics. Do not ask the model to silently rewrite dates each round or introduce a generic arbitrary argument-template language.

## What is justified complexity

- Historical policy version/hash bindings are references, not copied policy definitions (`manager_responsibility.py:69–80`). Current policy is reread before selection (`manager_decision_repository.py:540–569`) and acceptance (`manager_intent_acceptance_repository.py:830–843`). A review-time check and a later execution-time check close different races. Deleting one globally would change security behavior.
- Draft, accepted operational review, selected decision, wakeup, claim, run, and receipt have different owners and lifetimes. Immutable evidence is not automatically a second source of current state.
- `manager_cases.next_check_at` is explicitly a display projection while the wakeup ledger owns actual due (`wakeup_commitment.py:1–6`). Their disagreement is deliberately observable. That is not two competing schedulers.
- Parent stop barrier plus durable child-by-child cancellation is appropriate. Pretending all external children stop in one ACID transaction would be incorrect; the plan already avoids this (`PLAN_68A:440–445`).
- Closed workload/tool catalogs and denial of unsupported capabilities are appropriate. Hard-coded route/instruction maps repeated in Python and SQL make extensions expensive (`manager_workload_catalog.py:15–23`, 0170:420–430), but replacing them with unrestricted model-supplied routing would lose reviewed ownership.

## Recommended scope of redesign

Retain the core model. First fix the shared SQL predicate regression, decide accepted-revision cardinality, and couple activation to consumer readiness. Then complete one end-to-end parent→round→real child→existing execution→visible result flow with stop/retry behavior. These are bounded contract repairs, not a new orchestrator. If speed requires reducing scope, restrict recurring work to a supported fixed-scope workload and show unsupported rolling/revision behavior honestly; the behavior sacrificed must be explicit.

The source review establishes change-coupling and contract inconsistencies. It does not establish production latency, workload scale, real-model quality, or that all repeated test time was wasted. No new runtime evidence was generated.
