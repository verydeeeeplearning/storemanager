"""HQ01 app-role authoring service with one-transaction reviewed publication."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.resolve_work_plan import resolve_work_plan
from src.domain.entities.work_plan import Anchor, TriggerKind, WorkPlan
from src.domain.entities.work_plan_draft import (
    ManualItemDraft,
    ManualWorkPlanBody,
    WorkPlanDraft,
    WorkPlanReplacement,
    WorkPlanReview,
    WorkPlanSessionImpact,
    WorkPlanStorePreview,
    _digest,
    require_current_review,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.infrastructure.api.authz import require_store_exists
from src.infrastructure.persistence.declaration_distributions import (
    _INSERT_DISTRIBUTION,
    _INSERT_TARGET,
)
from src.infrastructure.persistence.operation_session_snapshot import plan_view
from src.infrastructure.persistence.operation_session_versions import (
    capture_session_impacts,
    replace_reviewed_sessions,
)
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.work_plan_drafts import (
    _SELECT,
    PostgresWorkPlanDrafts,
    WorkPlanDraftConflict,
    _draft,
    _require_draft_scope,
    _require_hq,
)
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

_DISTRIBUTION_NAMESPACE = UUID("cc062546-f2f1-4d8e-8e3e-4a47b3378f1e")


class _CursorRepository:
    def __init__(self, cur: Any, candidate: WorkPlan | None = None) -> None:
        self._cur = cur
        self._candidate = candidate

    def find(self, *, tenant_id: str, store_id: str | None, operation_kind: str, at: datetime):
        actual = PostgresWorkPlanRepository.find_in_transaction(
            self._cur,
            tenant_id=tenant_id,
            store_id=store_id,
            operation_kind=operation_kind,
            at=at,
        )
        candidate = self._candidate
        if candidate is not None and (
            candidate.tenant_id == tenant_id
            and candidate.store_id == store_id
            and candidate.operation_kind == operation_kind
            and candidate.effective_from <= at
        ):
            if actual is None or (candidate.effective_from, candidate.version) >= (
                actual.effective_from,
                actual.version,
            ):
                return candidate
        return actual

    def find_pinned(self, *, tenant_id: str, declaration_ref: str):
        return PostgresWorkPlanRepository.find_pinned_in_transaction(
            self._cur, tenant_id=tenant_id, declaration_ref=declaration_ref
        )


def _preview_view(item: WorkPlanStorePreview) -> dict[str, Any]:
    return {
        "storeId": item.store_id,
        "layer": item.layer,
        "overridden": item.overridden,
        "declarationRef": item.declaration_ref,
        "contentSha256": item.content_sha256,
    }


def _manual_source_body(plan: WorkPlan) -> tuple[ManualWorkPlanBody | None, tuple[str, ...]]:
    """Only return a manual body after checking the existing candidate roundtrip."""
    unsupported = []
    for field, value, default in (
        ("recurrence", plan.recurrence, None),
        ("recurrenceExpr", plan.recurrence_expr, None),
        ("triggerKind", plan.trigger_kind, TriggerKind.SCHEDULE),
        ("anchor", plan.anchor, Anchor.FORWARD),
        ("leadDays", plan.lead_days, ()),
        ("gates", plan.gates, ()),
    ):
        if value != default:
            unsupported.append(field)
    for item in plan.items:
        if item.provisional:
            unsupported.append(f"items.{item.item_id}.provisional")
        if item.default_source is not None:
            unsupported.append(f"items.{item.item_id}.defaultSource")
    if unsupported:
        return None, tuple(unsupported)
    try:
        body = ManualWorkPlanBody(
            operation_kind=plan.operation_kind,
            timezone=plan.timezone,
            calendar_rule=plan.calendar_rule,
            items=tuple(
                ManualItemDraft(
                    item_id=item.item_id,
                    label=item.label,
                    required_role=item.required_role,
                    due_offset_minutes=item.due_offset_minutes,
                    severity_on_miss=item.severity_on_miss,
                    evidence_rule=item.evidence_rule,
                    privacy_class=item.privacy_class,
                    standard_text=item.standard_text,
                    depends_on=item.depends_on,
                )
                for item in plan.items
            ),
        )
        # This value is never persisted. Reuse the actual authoring conversion,
        # holding identity/version/time fixed so only body semantics are compared.
        roundtrip = WorkPlanDraft(
            tenant_id=plan.tenant_id,
            draft_id=plan.template_id,
            template_id=plan.template_id,
            store_id=plan.store_id,
            base_version=plan.version - 1,
            revision=1,
            created_by=plan.created_by,
            body=body,
        ).candidate(effective_from=plan.effective_from)
    except InvalidValue:
        return None, ("manualBody",)
    original, restored = plan.canonical_payload(), roundtrip.canonical_payload()
    changed = tuple(
        key
        for key in sorted(original.keys() | restored.keys())
        if key not in {"template_id", "version"} and original.get(key) != restored.get(key)
    )
    return (None, changed) if changed else (body, ())


def _require_authoring_read_scope(
    cur: Any, identity: AuthoringIdentity, store_id: str | None, operation_kind: str
) -> None:
    bound_store = str(UUID(identity.store_id)) if identity.store_id is not None else None
    if bound_store is not None and store_id not in {None, bound_store}:
        raise PermissionDenied("declaration is outside the verified store scope")
    # Follow current scheduling's brand-before-store order. The same scope lock
    # also covers empty/future heads; no review wait or network call holds it.
    scopes = ("brand", store_id) if store_id is not None else ("brand",)
    for scope in scopes:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
            (f"{identity.tenant_id}:{scope}:{operation_kind}",),
        )
    for selected in dict.fromkeys(value for value in (bound_store, store_id) if value is not None):
        require_store_exists(cur, identity, selected)


def _source_view(cur: Any, plan: WorkPlan) -> dict[str, Any]:
    cur.execute(
        "SELECT content_sha256 FROM operation_templates WHERE tenant_id=%s "
        "AND template_id=%s AND version=%s",
        (plan.tenant_id, plan.template_id, plan.version),
    )
    stored = cur.fetchone()
    if stored is None or stored["content_sha256"] != plan.content_sha256:
        raise WorkPlanDraftConflict("declaration source differs from its stored digest")
    body, unsupported = _manual_source_body(plan)
    return {
        "templateId": plan.template_id,
        "templateVersion": plan.version,
        "storeId": plan.store_id,
        "effectiveFrom": plan.effective_from.isoformat(),
        "declaration": plan_view(plan),
        "manualBody": body.payload() if body is not None else None,
        "unsupportedFields": unsupported,
    }


class PostgresWorkPlanAuthoringService(PostgresWorkPlanDrafts):
    """Live membership + draft CAS + reviewed resolution + atomic publication.

    No constructor performs database/network calls. The app role retains RLS;
    authorization and all writes use the same scoped connection and transaction.
    """

    def head(
        self, identity: AuthoringIdentity, *, store_id: str | None, operation_kind: str
    ) -> dict[str, Any]:
        """Latest published scope version is the CAS head; effective uses inheritance."""
        if not operation_kind.strip() or len(operation_kind) > 100:
            raise InvalidValue("operation kind must be non-empty and bounded")
        store_id = str(UUID(store_id)) if store_id is not None else None
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            _require_authoring_read_scope(cur, identity, store_id, operation_kind)
            now = datetime.now(UTC)
            cur.execute(
                "SELECT template_id::text,version FROM operation_templates "
                "WHERE tenant_id=%s AND store_id IS NOT DISTINCT FROM %s::uuid "
                "AND operation_kind=%s ORDER BY version DESC LIMIT 1",
                (identity.tenant_id, store_id, operation_kind),
            )
            row = cur.fetchone()
            repo = _CursorRepository(cur)
            head = (
                repo.find_pinned(
                    tenant_id=identity.tenant_id,
                    declaration_ref=f"template:{row['template_id']}@{row['version']}",
                )
                if row is not None
                else None
            )
            if store_id is None:
                effective = repo.find(
                    tenant_id=identity.tenant_id,
                    store_id=None,
                    operation_kind=operation_kind,
                    at=now,
                )
                layer, overridden = ("brand" if effective else "none"), False
            else:
                resolved = resolve_work_plan(
                    repo=repo,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    operation_kind=operation_kind,
                    at=now,
                )
                effective = resolved.plan if resolved else None
                layer = resolved.layer.value if resolved else "none"
                overridden = resolved.overridden if resolved else False
            return {
                "storeId": store_id,
                "operationKind": operation_kind,
                "observedAt": now.isoformat(),
                "layer": layer,
                "overridden": overridden,
                "effective": _source_view(cur, effective) if effective else None,
                "head": _source_view(cur, head) if head else None,
            }

    def source(
        self, identity: AuthoringIdentity, *, template_id: str, version: int
    ) -> dict[str, Any]:
        """Read the exact historical declaration; never replace it with today's head."""
        template_id = str(UUID(template_id))
        if version < 1:
            raise InvalidValue("declaration version must be positive")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            cur.execute(
                "SELECT store_id::text,operation_kind FROM operation_templates "
                "WHERE tenant_id=%s AND template_id=%s AND version=%s",
                (identity.tenant_id, template_id, version),
            )
            row = cur.fetchone()
            if row is None:
                raise KeyError("declaration source")
            _require_authoring_read_scope(cur, identity, row["store_id"], row["operation_kind"])
            plan = PostgresWorkPlanRepository.find_pinned_in_transaction(
                cur,
                tenant_id=identity.tenant_id,
                declaration_ref=f"template:{template_id}@{version}",
            )
            if plan is None:
                raise KeyError("declaration source")
            return _source_view(cur, plan)

    def publication(self, identity: AuthoringIdentity, *, draft_id: str) -> dict[str, Any] | None:
        """Recover the immutable result without a browser's lost review state."""
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            cur.execute(_SELECT, (identity.tenant_id, str(UUID(draft_id))))
            draft = _draft(cur.fetchone())
            _require_draft_scope(identity, draft.store_id)
            cur.execute(
                "SELECT receipt FROM hq_work_plan_publications WHERE tenant_id=%s AND draft_id=%s",
                (draft.tenant_id, draft.draft_id),
            )
            row = cur.fetchone()
        return None if row is None else dict(row["receipt"])

    @staticmethod
    def _locked_draft(cur: Any, identity: AuthoringIdentity, draft_id: str):
        cur.execute(_SELECT, (identity.tenant_id, str(UUID(draft_id))))
        initial = _draft(cur.fetchone())
        _require_draft_scope(identity, initial.store_id)
        for scope in ("brand",) if initial.store_id is None else ("brand", initial.store_id):
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
                (f"{initial.tenant_id}:{scope}:{initial.body.operation_kind}",),
            )
        cur.execute(_SELECT + " FOR UPDATE", (identity.tenant_id, initial.draft_id))
        return _draft(cur.fetchone())

    @staticmethod
    def _head(cur: Any, draft: Any) -> int:
        cur.execute(
            "SELECT template_id::text,version FROM operation_templates "
            "WHERE tenant_id=%s AND store_id IS NOT DISTINCT FROM %s::uuid "
            "AND operation_kind=%s ORDER BY version DESC LIMIT 1",
            (draft.tenant_id, draft.store_id, draft.body.operation_kind),
        )
        head = cur.fetchone()
        version = int(head["version"]) if head is not None else 0
        if version != draft.base_version or (
            head is not None and str(head["template_id"]) != draft.template_id
        ):
            raise WorkPlanDraftConflict("published head identity or version changed")
        return version

    @staticmethod
    def _preview(
        cur: Any, plan: WorkPlan, targets: tuple[str, ...]
    ) -> tuple[WorkPlanStorePreview, ...]:
        # Parent row locks also order legacy store-template INSERTs, whose
        # composite FK takes KEY SHARE on the same store. No HTTP call holds them.
        cur.execute(
            "SELECT id::text AS store_id FROM stores WHERE tenant_id=%s "
            "AND (%s::uuid IS NULL OR id=%s::uuid) ORDER BY id FOR UPDATE",
            (plan.tenant_id, plan.store_id, plan.store_id),
        )
        store_ids = tuple(row["store_id"] for row in cur.fetchall())
        if len(store_ids) > 1000:
            raise InvalidValue("manual review supports at most 1000 current stores")
        if not set(targets).issubset(store_ids):
            raise PermissionDenied("notification recipient is outside the declaration tenant/scope")
        repo = _CursorRepository(cur, plan)
        result = []
        for store_id in store_ids:
            resolved = resolve_work_plan(
                repo=repo,
                tenant_id=plan.tenant_id,
                store_id=store_id,
                operation_kind=plan.operation_kind,
                at=plan.effective_from,
            )
            result.append(
                WorkPlanStorePreview(
                    store_id=store_id,
                    layer=resolved.layer.value if resolved else "none",
                    overridden=resolved.overridden if resolved else False,
                    declaration_ref=(
                        f"template:{resolved.plan.template_id}@{resolved.plan.version}"
                        if resolved
                        else None
                    ),
                    content_sha256=resolved.plan.content_sha256 if resolved else None,
                )
            )
        return tuple(result)

    @staticmethod
    def _review_view(review: WorkPlanReview) -> dict[str, Any]:
        return {
            "reviewId": review.review_id,
            "draftId": review.draft.draft_id,
            "draftRevision": review.draft.revision,
            "reviewDigest": review.review_digest,
            "publicationVersion": review.plan.version,
            "contentSha256": review.plan.content_sha256,
            "effectiveFrom": review.plan.effective_from.isoformat(),
            "applicationScope": "all_tenant_stores" if review.plan.store_id is None else "store",
            "storeId": review.plan.store_id,
            "notificationStoreIds": list(review.notification_store_ids),
            "inFlightPolicy": review.in_flight_policy,
            "sessionImpactDigest": review.session_impact_digest,
            "sessionImpacts": [
                {
                    "sessionId": item.session_id,
                    "storeId": item.store_id,
                    "sessionVersion": item.session_version,
                    "lifecycle": item.lifecycle,
                    "businessDate": item.business_date,
                    "dueAt": item.due_at,
                    "declarationRef": item.declaration_ref,
                    "contentSha256": item.content_sha256,
                    "replacementEligible": item.replacement_eligible,
                }
                for item in review.session_impacts or ()
            ],
            "switchReason": review.switch_reason,
            "replacements": [
                {
                    "sessionId": item.session_id,
                    "dueAt": item.due_at.isoformat(),
                    "assignments": [
                        {"itemId": key, "assigneeId": value} for key, value in item.assignments
                    ],
                }
                for item in review.replacements
            ],
            "stores": [_preview_view(item) for item in review.store_previews],
            # Manual publishing does not create confirmation evidence or M2.
            "items": [
                {"itemId": item.item_id, "maturity": "M0", "canBlock": False}
                for item in review.plan.items
            ],
        }

    @staticmethod
    def _read_review(cur: Any, draft: Any, review_id: str) -> WorkPlanReview:
        cur.execute(
            "SELECT draft_revision,review_digest,review_envelope,draft_body,reviewed_by "
            "FROM hq_work_plan_reviews WHERE tenant_id=%s AND draft_id=%s AND review_id=%s",
            (draft.tenant_id, draft.draft_id, str(UUID(review_id))),
        )
        row = cur.fetchone()
        if row is None:
            raise WorkPlanDraftConflict("review does not belong to this draft")
        envelope = row["review_envelope"]
        item_order = envelope.get("item_order", "item_id")
        if item_order not in ("authored", "item_id"):
            raise WorkPlanDraftConflict("stored review has an unknown item order")
        # Absence identifies the previous immutable envelope format, whose
        # declaration was reviewed in item-ID order. New reviews mark authored.
        item_order = cast(Literal["authored", "item_id"], item_order)
        historical = replace(
            draft,
            revision=int(row["draft_revision"]),
            body=ManualWorkPlanBody.from_payload(row["draft_body"]),
        )
        reviewed_plan = historical.candidate(
            effective_from=datetime.fromisoformat(envelope["effective_from"]),
            item_order=item_order,
        )
        review = WorkPlanReview(
            draft=historical,
            plan=reviewed_plan,
            notification_store_ids=tuple(envelope["notification_store_ids"]),
            reviewed_by=row["reviewed_by"],
            store_previews=tuple(
                WorkPlanStorePreview(**item) for item in envelope["store_previews"]
            ),
            in_flight_policy=envelope["in_flight_policy"],
            item_order=item_order,
            session_impacts=tuple(
                WorkPlanSessionImpact(**item) for item in envelope["session_impacts"]
            )
            if "session_impacts" in envelope
            else None,
            replacements=tuple(
                WorkPlanReplacement(
                    session_id=item["session_id"],
                    due_at=datetime.fromisoformat(item["due_at"]),
                    assignments=tuple((pair[0], pair[1]) for pair in item["assignments"]),
                )
                for item in envelope.get("replacements", ())
            ),
            switch_reason=envelope.get("switch_reason"),
        )
        if (
            review.review_id != str(UUID(review_id))
            or review.review_digest != row["review_digest"]
            or _digest(envelope) != review.review_digest
        ):
            raise WorkPlanDraftConflict("stored review seal is inconsistent")
        return review

    def review(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        expected_revision: int,
        expected_body_digest: str,
        effective_from: datetime,
        notification_store_ids: tuple[str, ...],
        in_flight_policy: str = "keep",
        expected_impact_digest: str | None = None,
        replacements: tuple[WorkPlanReplacement, ...] = (),
        switch_reason: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            draft = self._locked_draft(cur, identity, draft_id)
            if (
                draft.revision != expected_revision
                or draft.body.body_digest != expected_body_digest
            ):
                raise WorkPlanDraftConflict("draft changed before review")
            cur.execute(
                "SELECT 1 FROM hq_work_plan_publications WHERE tenant_id=%s AND draft_id=%s",
                (draft.tenant_id, draft.draft_id),
            )
            if cur.fetchone() is not None:
                raise WorkPlanDraftConflict("published draft cannot be reviewed again")
            self._head(cur, draft)
            plan = draft.candidate(effective_from=effective_from)
            targets = tuple(sorted({str(UUID(store_id)) for store_id in notification_store_ids}))
            previews = self._preview(cur, plan, targets)
            # A legacy store-template writer may have committed before these
            # parent-row locks were acquired. Recheck even future/gap versions.
            self._head(cur, draft)
            now = datetime.now(UTC)
            impacts = capture_session_impacts(cur, plan, _CursorRepository(cur, plan), now=now)
            self._validate_switch(cur, identity, plan, impacts, in_flight_policy, replacements, now)
            digest = _digest({"sessions": [asdict(item) for item in impacts]})
            if in_flight_policy == "switch" and expected_impact_digest != digest:
                raise WorkPlanDraftConflict("reviewed session impact changed")
            reviewed = WorkPlanReview(
                draft,
                plan,
                targets,
                identity.actor_id,
                previews,
                in_flight_policy=in_flight_policy,
                session_impacts=impacts,
                replacements=replacements,
                switch_reason=switch_reason,
            )
            cur.execute(
                "INSERT INTO hq_work_plan_reviews(tenant_id,review_id,draft_id,draft_revision,"
                "review_digest,review_envelope,draft_body,reviewed_by) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(tenant_id,review_id) DO NOTHING",
                (
                    draft.tenant_id,
                    reviewed.review_id,
                    draft.draft_id,
                    draft.revision,
                    reviewed.review_digest,
                    Jsonb(reviewed.payload()),
                    Jsonb(draft.body.payload()),
                    identity.actor_id,
                ),
            )
            stored = self._read_review(cur, draft, reviewed.review_id)
            if stored != reviewed:
                raise WorkPlanDraftConflict("review identity already has different contents")
            result = self._review_view(stored)
        return result

    @staticmethod
    def _validate_switch(
        cur: Any,
        identity: AuthoringIdentity,
        plan: WorkPlan,
        impacts: tuple[WorkPlanSessionImpact, ...],
        policy: str,
        replacements: tuple[WorkPlanReplacement, ...],
        now: datetime,
    ) -> None:
        if identity.store_id is not None and (
            plan.store_id != identity.store_id
            or any(item.store_id != identity.store_id for item in impacts)
        ):
            raise PermissionDenied("publication is outside the verified store binding")
        if policy != "switch":
            return
        if plan.effective_from > now or plan.gates:
            raise InvalidValue("switch requires an effective declaration with evaluated gates")
        from src.infrastructure.api.operation_sessions import PostgresOperationSessionService

        by_id = {item.session_id: item for item in impacts if item.replacement_eligible}
        for replacement in replacements:
            if replacement.session_id not in by_id:
                raise InvalidValue("replacement session is outside the effective scope")
            PostgresOperationSessionService._require_assignees(
                cur,
                plan,
                store_id=by_id[replacement.session_id].store_id,
                assignments=replacement.assignments,
            )

    @staticmethod
    def _record_distribution(
        cur: Any, review: WorkPlanReview, distribution_id: str, actor_id: str
    ) -> None:
        # Reuse the existing distribution SQL but keep it on the publication cursor.
        cur.execute(
            _INSERT_DISTRIBUTION,
            (
                review.draft.tenant_id,
                distribution_id,
                review.plan.template_id,
                review.plan.version,
                review.plan.effective_from,
                review.in_flight_policy,
                actor_id,
                list(review.notification_store_ids),
            ),
        )
        cur.execute(
            "SELECT template_id::text,template_version,effective_from,"
            "in_flight_policy,distributed_by,notification_store_ids::text[] "
            "FROM declaration_distributions WHERE tenant_id=%s AND distribution_id=%s",
            (review.draft.tenant_id, distribution_id),
        )
        header = cur.fetchone()
        expected = {
            "template_id": review.plan.template_id,
            "template_version": review.plan.version,
            "effective_from": review.plan.effective_from,
            "in_flight_policy": review.in_flight_policy,
            "distributed_by": actor_id,
            "notification_store_ids": list(review.notification_store_ids),
        }
        if header != expected:
            raise WorkPlanDraftConflict("distribution identity already has another header")
        for store_id in review.notification_store_ids:
            cur.execute(_INSERT_TARGET, (review.draft.tenant_id, distribution_id, store_id))
        cur.execute(
            "SELECT store_id::text FROM declaration_distribution_targets "
            "WHERE tenant_id=%s AND distribution_id=%s ORDER BY store_id",
            (review.draft.tenant_id, distribution_id),
        )
        actual_targets = tuple(row["store_id"] for row in cur.fetchall())
        if actual_targets != review.notification_store_ids:
            raise WorkPlanDraftConflict("distribution identity already has other targets")

    def publish(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        review_id: str,
        expected_draft_revision: int,
        expected_review_digest: str,
        expected_base_version: int,
    ) -> dict[str, Any]:
        command_digest = _digest(
            {
                "draft_id": str(UUID(draft_id)),
                "review_id": str(UUID(review_id)),
                "draft_revision": expected_draft_revision,
                "review_digest": expected_review_digest,
                "base_version": expected_base_version,
            }
        )
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            draft = self._locked_draft(cur, identity, draft_id)
            cur.execute(
                "SELECT command_digest,receipt FROM hq_work_plan_publications "
                "WHERE tenant_id=%s AND draft_id=%s",
                (draft.tenant_id, draft.draft_id),
            )
            previous = cur.fetchone()
            if previous is not None:
                if previous["command_digest"] != command_digest:
                    raise WorkPlanDraftConflict("draft already published with another command")
                return dict(previous["receipt"])
            review = self._read_review(cur, draft, review_id)
            version = self._head(cur, draft)
            plan = require_current_review(
                draft=draft,
                review=review,
                expected_draft_revision=expected_draft_revision,
                expected_review_digest=expected_review_digest,
                expected_base_version=expected_base_version,
                current_head_version=version,
            )
            current_previews = self._preview(cur, plan, review.notification_store_ids)
            self._head(cur, draft)
            if current_previews != review.store_previews:
                raise WorkPlanDraftConflict("effective store resolution changed; review again")
            now = datetime.now(UTC)
            impacts = capture_session_impacts(cur, plan, _CursorRepository(cur, plan), now=now)
            if review.session_impacts is not None and impacts != review.session_impacts:
                raise WorkPlanDraftConflict("session state or impact set changed; review again")
            self._validate_switch(
                cur, identity, plan, impacts, review.in_flight_policy, review.replacements, now
            )
            # Authorship and review provenance remain in their immutable rows.
            # The declaration is created by the verified publisher. This is
            # metadata only: the reviewed content digest must remain unchanged.
            plan = replace(plan, created_by=identity.actor_id)
            if plan.content_sha256 != review.plan.content_sha256:
                raise WorkPlanDraftConflict("publisher metadata changed reviewed content")
            try:
                PostgresStandardsWriter.plant_in_transaction(cur, plan)
            except InvalidValue as exc:
                raise WorkPlanDraftConflict("immutable declaration identity conflicts") from exc
            saved = PostgresWorkPlanRepository.find_pinned_in_transaction(
                cur,
                tenant_id=plan.tenant_id,
                declaration_ref=f"template:{plan.template_id}@{plan.version}",
            )
            if saved != plan:
                raise WorkPlanDraftConflict("stored declaration differs from reviewed candidate")
            distribution_id = str(uuid5(_DISTRIBUTION_NAMESPACE, review.review_id))
            self._record_distribution(cur, review, distribution_id, identity.actor_id)
            replacements = replace_reviewed_sessions(
                cur, review, actor_id=identity.actor_id, now=now, published_plan=plan
            )
            # keep means no mutation of already-open session versions/snapshots.
            receipt = {
                "draftId": draft.draft_id,
                "reviewId": review.review_id,
                "distributionId": distribution_id,
                "templateId": plan.template_id,
                "templateVersion": plan.version,
                "contentSha256": plan.content_sha256,
                "effectiveFrom": plan.effective_from.isoformat(),
                "applicationScope": "all_tenant_stores" if plan.store_id is None else "store",
                "notificationStoreIds": list(review.notification_store_ids),
                "inFlightPolicy": review.in_flight_policy,
                "stores": [_preview_view(item) for item in review.store_previews],
                "cancelledSessionIds": [item["oldSessionId"] for item in replacements],
                **(
                    {"replacementSessions": replacements}
                    if review.session_impacts is not None
                    else {}
                ),
            }
            cur.execute(
                "INSERT INTO hq_work_plan_publications(tenant_id,draft_id,review_id,command_digest,"
                "template_id,template_version,content_sha256,distribution_id,effective_from,"
                "published_by,receipt) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    draft.tenant_id,
                    draft.draft_id,
                    review.review_id,
                    command_digest,
                    plan.template_id,
                    plan.version,
                    plan.content_sha256,
                    distribution_id,
                    plan.effective_from,
                    identity.actor_id,
                    Jsonb(receipt),
                ),
            )
        return receipt
