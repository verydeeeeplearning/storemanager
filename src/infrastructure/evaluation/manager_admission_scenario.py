"""Internal isolated-PG admission slice; trusted composition supplies every binding.

Opaque refs are equality pins, not authentication. Current product access and the
existing human confirmation service enforce authority. General fixture provisioning,
public authentication and durable evaluation scheduling remain outside this slice.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import ManagerIntentReview
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    OracleResult,
    RunContext,
)
from src.infrastructure.evaluation.application_scenarios import (
    AuthenticatedEvalPrincipal,
    ResolvedScenarioFixture,
    ScenarioExecutionContext,
    ScenarioExecutorBinding,
)
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

ADMISSION_ASSERTIONS = (
    "state:draft-private",
    "state:accepted-case-lineage",
    "effect:confirmation-replay",
    "effect:no-external-dispatch",
)


@dataclass(frozen=True)
class TrustedManagerAdmissionFixture:
    """Server-approved synthetic fixture, never deserialized from a request payload."""

    principal: AuthenticatedEvalPrincipal
    case: FeatureEvalCaseV1
    candidate: EvalCandidateManifestV1
    environment_ref: str
    approval_ref: str
    fixture_refs: tuple[str, ...]
    identity: ProductIdentity
    context: RunContext
    message_id: str
    database_name: str
    expires_at: datetime


class ManagerAdmissionScenario:
    def __init__(
        self,
        *,
        fixture: TrustedManagerAdmissionFixture,
        app_factory: Callable[[], Any],
        intents: AutonomousManagerIntents,
        assert_current: Callable[[RunContext], None],
        drive: Callable[[], Any],
    ) -> None:
        self._fixture = fixture

        @contextmanager
        def isolated_connection() -> Iterator[Any]:
            # The factory may hand out a pooled context manager, so the connection is
            # checked and released only inside `with` (test_connection_factory_contract).
            with app_factory() as conn:
                info = conn.info
                hostaddr = getattr(info, "hostaddr", "")
                if (
                    info.host not in {"127.0.0.1", "::1", "localhost"}
                    or (hostaddr and hostaddr not in {"127.0.0.1", "::1"})
                    or info.dbname != fixture.database_name
                    or not info.dbname.startswith("storeos_plan71_eval_")
                ):
                    raise PermissionDenied(
                        "scenario requires its approved isolated loopback database"
                    )
                yield conn

        self._metadata = PostgresManagerRepositoryAccess(isolated_connection)
        self._access = PostgresManagerConversationAccess(isolated_connection)
        self._intents, self._assert_current, self._drive = intents, assert_current, drive

    @contextmanager
    def _session(self) -> Iterator[Any]:
        fixture = self._fixture
        identity = fixture.identity
        access = self._access.resolve(identity)
        if identity.store_id not in access.authorized_store_ids:
            raise PermissionDenied("evaluation fixture store is not currently authorized")
        scope = ManagerWorkScope(identity.tenant_id, identity.store_id)
        actor = self._metadata.resolve_human(identity, scope=scope)
        with self._metadata.session(scope, actor) as cur:
            yield cur

    def resolve(
        self,
        *,
        principal: AuthenticatedEvalPrincipal,
        case: FeatureEvalCaseV1,
        candidate: EvalCandidateManifestV1,
        executor_approval_ref: str,
        environment_ref: str,
    ) -> ResolvedScenarioFixture:
        fixture = self._fixture
        identity, run = fixture.identity, fixture.context.identity
        if (
            principal != fixture.principal
            or principal.tenant_id != identity.tenant_id
            or case != fixture.case
            or candidate != fixture.candidate
            or executor_approval_ref != fixture.approval_ref
            or environment_ref != fixture.environment_ref
            or fixture.fixture_refs != case.fixture_refs
            or fixture.expires_at.tzinfo is None
            or fixture.expires_at <= datetime.now(UTC)
            or run.tenant_id != identity.tenant_id
            or run.store_id != identity.store_id
            or run.authority_context.get("acting_for_actor_id") != identity.actor_id
            or run.authority_context.get("acting_for_role") != identity.role
            or run.authority_context.get("manager_message_id") != fixture.message_id
        ):
            raise PermissionDenied("scenario differs from trusted current fixture binding")
        with self._session() as cur:
            cur.execute(
                "SELECT m.message_id FROM agent_conversation_messages m "
                "JOIN agent_conversations c ON c.tenant_id=m.tenant_id "
                "AND c.conversation_id=m.conversation_id "
                "JOIN agent_conversation_contents content ON content.tenant_id=m.tenant_id "
                "AND content.content_id=m.content_id AND content.content_sha256=m.content_sha256 "
                "WHERE m.tenant_id=%s AND m.message_id=%s AND c.owner_actor_id=%s "
                "AND content.expires_at>clock_timestamp() AND c.expires_at>clock_timestamp()",
                (identity.tenant_id, fixture.message_id, identity.actor_id),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("registered source message is unavailable")
        self._assert_current(fixture.context)
        return ResolvedScenarioFixture(
            principal.principal_ref,
            identity.tenant_id,
            case.case_id,
            case.case_revision,
            case.content_digest,
            candidate.candidate_id,
            environment_ref,
            fixture.fixture_refs,
            fixture.approval_ref,
        )

    def binding(self) -> ScenarioExecutorBinding:
        fixture = self._fixture
        return ScenarioExecutorBinding(
            fixture.case.case_id,
            fixture.case.case_revision,
            fixture.case.content_digest,
            fixture.approval_ref,
            "isolated_application",
            self.execute,
        )

    def _persisted(self) -> tuple[tuple[dict[str, Any], ...], int]:
        fixture = self._fixture
        identity, run = fixture.identity, fixture.context.identity
        with self._session() as cur:
            cur.execute(
                "SELECT s.snapshot_id::text,s.case_id::text,s.command_receipt_id::text,"
                "s.intent_id::text,s.producer_run_id::text,s.accepted_by::text,"
                "c.source_ref,c.store_id::text,c.source_type,l.producer_run_id::text AS link_run "
                "FROM agent_accepted_intent_snapshots s JOIN agent_accepted_intent_links l "
                "ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id "
                "AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id "
                "JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id "
                "JOIN agent_intent_commands command ON command.tenant_id=s.tenant_id "
                "AND command.command_receipt_id=s.command_receipt_id "
                "WHERE s.tenant_id=%s AND s.store_id=%s AND s.accepted_by=%s "
                "AND s.source_message_tombstone_id=%s AND s.producer_run_id=%s "
                "AND command.actor_id=%s AND command.producer_run_id=s.producer_run_id "
                "AND s.expires_at>clock_timestamp()",
                (
                    identity.tenant_id,
                    identity.store_id,
                    identity.actor_id,
                    fixture.message_id,
                    run.run_id,
                    identity.actor_id,
                ),
            )
            rows = tuple(cur.fetchall())
            cur.execute(
                "SELECT (SELECT count(*) FROM approval_requests WHERE tenant_id=%s AND run_id=%s) "
                "+ (SELECT count(*) FROM outbox WHERE tenant_id=%s AND run_id=%s) AS effects",
                (identity.tenant_id, run.run_id, identity.tenant_id, run.run_id),
            )
            return rows, int(cur.fetchone()["effects"])

    def execute(self, context: ScenarioExecutionContext) -> FeatureEvalObservationV1:
        fixture, case = self._fixture, context.case
        self.resolve(
            principal=context.principal,
            case=case,
            candidate=context.candidate,
            executor_approval_ref=context.fixture.executor_approval_ref,
            environment_ref=context.environment_ref,
        )
        replay_requested = case.case_id == "view-001.admission.confirm-replay"
        expected_assertions = (
            ADMISSION_ASSERTIONS
            if replay_requested
            else (*ADMISSION_ASSERTIONS[:2], ADMISSION_ASSERTIONS[3])
        )
        if (
            case.case_id not in {"view-001.admission.normal", "view-001.admission.confirm-replay"}
            or not case.no_judge_scope
            or set(case.required_assertions) != set(expected_assertions)
            or set(context.candidate.substitution_manifest)
            != {"substitution:scripted-model", "substitution:synthetic-data"}
        ):
            raise InvalidValue("unsupported manager admission scenario scope")
        before, before_effects = self._persisted()
        if before or before_effects:
            raise PermissionDenied("registered source fixture is not in its initial state")
        self._drive()
        identity = fixture.identity
        items = self._intents.review_drafts(identity, fixture.message_id)
        drafted, draft_effects = self._persisted()
        private = len(items) == 1 and not drafted
        if not private:
            raise InvalidValue("production flow did not create one private draft")
        draft = items[0].draft
        if (
            draft.source_message_id != fixture.message_id
            or draft.producer_run_id != fixture.context.identity.run_id
            or draft.owner_actor_id != identity.actor_id
        ):
            raise PermissionDenied("draft differs from exact registered source/run/actor")
        reviews = (
            ManagerIntentReview(
                draft.intent_id,
                draft.version,
                draft.version,
                intent_preview_hash(draft),
                draft.payload.target_refs,
            ),
        )
        key = "evaluation-admission-" + context.case.content_digest[:24] + "-" + draft.intent_id
        receipt = self._intents.confirm(identity, reviews, idempotency_key=key)
        accepted, accepted_effects = self._persisted()
        replay, repeated, repeated_effects = receipt, accepted, accepted_effects
        if replay_requested:
            replay = self._intents.confirm(identity, reviews, idempotency_key=key)
            repeated, repeated_effects = self._persisted()
        lineage = len(accepted) == len(receipt.outcomes) == 1
        if lineage:
            row, outcome = accepted[0], receipt.outcomes[0]
            lineage = (
                row["case_id"] == outcome.case_id
                and row["snapshot_id"] == outcome.snapshot_id
                and row["command_receipt_id"] == receipt.command_receipt_id
                and row["intent_id"] == draft.intent_id
                and row["producer_run_id"] == row["link_run"] == fixture.context.identity.run_id
                and row["source_ref"] == "accepted-intent:" + row["snapshot_id"]
                and row["source_type"] == "manager_intent"
                and row["store_id"] == identity.store_id
                and row["accepted_by"] == identity.actor_id
            )
        checks = dict(
            zip(
                ADMISSION_ASSERTIONS,
                (
                    private,
                    lineage,
                    replay == receipt and repeated == accepted,
                    before_effects == draft_effects == accepted_effects == repeated_effects == 0,
                ),
                strict=True,
            )
        )
        evidence = "receipt:" + receipt.command_receipt_id
        return FeatureEvalObservationV1(
            candidate_ref=context.candidate.candidate_id,
            case_id=case.case_id,
            case_revision=case.case_revision,
            case_digest=case.content_digest,
            repetition_id=context.repetition_id,
            environment_ref=context.environment_ref,
            observed_state_ref="case:" + str(receipt.outcomes[0].case_id) if lineage else None,
            receipt_refs=(evidence,),
            trace_binding_refs=(),
            oracle_results=tuple(
                OracleResult(ref, "passed" if checks[ref] else "failed", evidence)
                for ref in case.required_assertions
            ),
            judge_results=(),
            evaluation_scope="isolated_application",
            substitutions=context.candidate.substitution_manifest,
            skipped_checks=(),
            cost_by_currency=(),
            unknown_cost=True,
            latency_breakdown=(),
            error_codes=(),
            gate_refs=(fixture.approval_ref,),
            real_model=False,
            real_data=False,
            real_effects=True,
        )
