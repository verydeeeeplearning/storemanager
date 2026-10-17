"""Open each store's morning check for today: one witness, one child Case, one scoped service run.

PLAN_70 Phase 7.8. The tick's tenant worker only discovers who is due and who the current owner
is. Everything that writes happens in that owner's own bound session, in the lock order setting
(exclusive) -> child Case -> day witness -> wake, run and binding. The day witness is unique per
store and Korean day, so a second pass, a restart or a competing worker finds today already
witnessed and opens nothing. The store's model-cost limit is compared before any run exists: a
store at its limit gets a witness that says so and no Case, run or model call.
"""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup, ManagerAgentWakeupKind
from src.domain.entities.manager_case import CaseFreshness, ManagerCaseKind, open_manager_case
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_morning_check import (
    MORNING_CASE_FEATURE_ID,
    MORNING_CASE_SOURCE_TYPE,
    MORNING_CASE_TITLE,
    MorningCheckSetting,
    MorningDayOutcome,
    decide_morning_budget,
    morning_case_id,
    morning_day_id,
    morning_source_ref,
    plan_morning_day,
)
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.interfaces.ports.manager_morning_check import MorningDayResult
from src.domain.services.capability_catalog import require_runtime_capability
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_morning_settings import (
    SETTING_COLUMNS,
    decode_morning_setting,
)
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_morning_check import ManagerMorningDaysPort

_CANDIDATES = (
    "SELECT s.store_id::text AS store_id FROM agent_manager_morning_settings s "
    "JOIN stores st ON st.tenant_id=s.tenant_id AND st.id=s.store_id "
    "WHERE s.tenant_id=%s AND s.state='on' AND st.onboarding_state='STORE_ACTIVE' "
    "AND s.active_from IS NOT NULL "
    "AND s.active_from<=(timezone('Asia/Seoul',clock_timestamp()))::date "
    "AND NOT EXISTS(SELECT 1 FROM agent_manager_morning_days d WHERE d.tenant_id=s.tenant_id "
    "AND d.store_id=s.store_id "
    "AND d.business_date=(timezone('Asia/Seoul',clock_timestamp()))::date) "
    "ORDER BY s.store_id LIMIT %s"
)


class PostgresManagerMorningDays:
    def __init__(
        self,
        sources: PostgresManagerAgentOperationalSources,
        runs: PostgresAgentRunFactory,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
    ) -> None:
        if not retention_policy_ref.strip() or not 3600 <= retention_seconds <= 31_536_000:
            raise InvalidValue("morning check day requires bounded operational retention")
        self._sources, self._runs = sources, runs
        self._retention_ref, self._retention_seconds = retention_policy_ref, retention_seconds
        self._cases = PostgresManagerCaseRepository(sources._connect)

    # --- discovery (tenant worker, writes nothing) ---------------------------------------------

    def open_due(
        self, tenant_id: str, *, salt_version: str, limit: int = 20
    ) -> tuple[MorningDayResult, ...]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("morning check opening must be bounded")
        with tenant_transaction(self._sources._connect, tenant_id) as cur:
            cur.execute(_CANDIDATES, (tenant_id, limit))
            stores = [row["store_id"] for row in cur.fetchall()]
            if not stores:
                return ()
            try:
                resolve_platform_service_principal_from_cursor(cur, tenant_id)
            except PermissionDenied:
                return tuple(
                    MorningDayResult("dormant", s, reason="service_unavailable") for s in stores
                )
            owners: dict[str, Any] = {}
            for store_id in stores:
                cur.execute(
                    "SELECT * FROM app.manager_agent_deadline_owner(%s,%s)", (tenant_id, store_id)
                )
                owners[store_id] = cur.fetchone()
        results: list[MorningDayResult] = []
        for store_id in stores:
            owner = owners[store_id]
            if owner is None:
                results.append(MorningDayResult("dormant", store_id, reason="no_current_owner"))
                continue
            try:
                access = self._sources._access.resolve(
                    SimpleNamespace(
                        tenant_id=tenant_id,
                        actor_id=str(owner["accepted_by"]),
                        role=owner["acting_for_role"],
                        store_id=None,
                    )
                )
            except PermissionDenied:
                results.append(MorningDayResult("dormant", store_id, reason="no_current_owner"))
                continue
            value = self._open_store(access, store_id, salt_version)
            if value is not None:
                results.append(value)
        return tuple(results)

    # --- one store, in the owner's bound session -------------------------------------------------

    def _open_store(
        self, access: ConversationAccess, store_id: str, salt_version: str
    ) -> MorningDayResult | None:
        with self._sources.session(access, store_id) as cur:
            # 1. setting (exclusive): turning it off holds the same first lock.
            cur.execute(
                f"SELECT {SETTING_COLUMNS} FROM agent_manager_morning_settings "
                "WHERE tenant_id=%s AND store_id=%s FOR UPDATE",
                (access.tenant_id, store_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            setting = decode_morning_setting(row)
            now = db_now(cur)
            plan = plan_morning_day(setting, now=now)
            if plan is None:
                return None
            if setting.monthly_budget_krw is None:
                raise InvalidValue("an on morning check always has the limit its owner set")
            day_id = morning_day_id(access.tenant_id, store_id, plan.business_date)
            cur.execute(
                "SELECT 1 FROM agent_manager_morning_days WHERE tenant_id=%s AND store_id=%s "
                "AND business_date=%s",
                (access.tenant_id, store_id, plan.business_date),
            )
            if cur.fetchone() is not None:
                return None  # today is already witnessed, by any worker, in any epoch
            cur.execute(
                "SELECT app.morning_check_store_spend(%s,%s) AS spent", (access.tenant_id, store_id)
            )
            spent = int(cur.fetchone()["spent"])
            outcome = decide_morning_budget(spent_krw=spent, cap_krw=setting.monthly_budget_krw)
            expires_at = now + timedelta(seconds=self._retention_seconds)
            if outcome is MorningDayOutcome.BUDGET_EXHAUSTED:
                self._insert_day(
                    cur, access, setting, day_id, plan, outcome, None, spent, now, expires_at
                )
                self._audit_budget(
                    cur, access, setting, day_id, plan.business_date.isoformat(), spent
                )
                return MorningDayResult(
                    "budget_exhausted",
                    store_id,
                    business_date=plan.business_date,
                    day_id=day_id,
                    reason="store_limit",
                )
            require_runtime_capability("mgr01", staged_admission=self._runs._staged_admission)
            principal = resolve_platform_service_principal_from_cursor(cur, access.tenant_id)
            child = self._create_child(
                cur, access, setting, day_id, plan.business_date, principal, now
            )
            self._insert_day(
                cur, access, setting, day_id, plan, outcome, child.case_id, spent, now, expires_at
            )
            run_id = self._open_run(
                cur,
                access,
                setting,
                day_id,
                plan.business_date,
                child,
                principal,
                now,
                expires_at,
                salt_version,
            )
            return MorningDayResult(
                "opened",
                store_id,
                business_date=plan.business_date,
                run_id=run_id,
                child_case_id=child.case_id,
                day_id=day_id,
            )

    def _insert_day(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        setting: MorningCheckSetting,
        day_id: str,
        plan: Any,
        outcome: MorningDayOutcome,
        child_case_id: str | None,
        spent: int,
        now: Any,
        expires_at: Any,
    ) -> None:
        cur.execute(
            "INSERT INTO agent_manager_morning_days(tenant_id,day_id,setting_id,store_id,epoch,"
            "business_date,slot_at,outcome,child_case_id,acting_for_actor_id,acting_for_role,"
            "spent_krw,cap_krw,created_at,expires_at,retention_policy_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                day_id,
                setting.setting_id,
                setting.store_id,
                setting.epoch,
                plan.business_date,
                plan.slot_at,
                outcome.value,
                child_case_id,
                access.actor_id,
                access.role,
                spent,
                setting.monthly_budget_krw,
                now,
                expires_at,
                self._retention_ref,
            ),
        )

    def _audit_budget(
        self,
        cur: Any,
        access: ConversationAccess,
        setting: MorningCheckSetting,
        day_id: str,
        day: str,
        spent: int,
    ) -> None:
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                str(uuid5(NAMESPACE_URL, f"{access.tenant_id}:morning-budget:{day_id}")),
                access.tenant_id,
                access.actor_id,
                "manager.morning_check.budget_exhausted",
                setting.setting_id,
                json.dumps(
                    {
                        "business_date": day,
                        "spent_krw": spent,
                        "cap_krw": setting.monthly_budget_krw,
                    }
                ),
            ),
        )

    def _create_child(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        setting: MorningCheckSetting,
        day_id: str,
        business_date: Any,
        principal: Any,
        now: Any,
    ) -> Any:
        """A read-only, agent-owned Case per day. No accepted review or contract exists for it."""
        ref = morning_source_ref(setting.setting_id, business_date)
        goal_ref = f"goal:morning-check:{setting.setting_id}"
        change = open_manager_case(
            case_id=morning_case_id(day_id),
            tenant_id=access.tenant_id,
            store_id=setting.store_id,
            kind=ManagerCaseKind.TASK,
            feature_id=MORNING_CASE_FEATURE_ID,
            primary_capability_id="mgr01",
            contributing_capability_refs=(),
            source_type=MORNING_CASE_SOURCE_TYPE,
            source_ref=ref,
            source_fingerprint=source_payload_hash({"morning_day": day_id}),
            goal_ref=goal_ref,
            title=MORNING_CASE_TITLE,
            severity=CaseSeverity.INFO,
            user_attention=UserAttention.NONE,
            next_user_action=None,
            owner_kind=CaseOwnerKind.AGENT,
            owner_ref="manager",
            due_at=None,
            next_check_at=None,
            confidence=1.0,
            confidence_basis="store_default_morning_check",
            freshness=CaseFreshness(now, ref, now + timedelta(days=1)),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.LIVE,
            effect_capability=EffectCapability.READ_ONLY,
            canonical_refs=(goal_ref,),
            run_refs=(),
            approval_refs=(),
            outbox_refs=(),
            receipt_refs=(),
            evidence_refs=(ref,),
            opened_at=now,
            event_id=str(uuid5(NAMESPACE_URL, f"store-os:morning-case-event:{day_id}")),
            idempotency_key=f"morning-case:{day_id}",
            actor_type="platform_service_account",
            actor_ref=principal.principal_id,
        )
        service = ManagerRepositoryActor(
            access.tenant_id,
            principal.principal_id,
            "service",
            f"proactive-credential:{principal.credential_version}",
            now,
            principal.revocation_epoch,
        )
        # The service creates the Case; the owner's binding is restored for everything else.
        self._sources._metadata.bind_in_transaction(
            cur, ManagerWorkScope(access.tenant_id, setting.store_id), service
        )
        created = self._cases.create_in_transaction(
            cur,
            change,
            SimpleNamespace(tenant_id=access.tenant_id),
            store_id=setting.store_id,
        )
        bind_operational_actor(cur, access, setting.store_id, self._sources._metadata)
        return created

    def _open_run(  # noqa: PLR0913
        self,
        cur: Any,
        access: ConversationAccess,
        setting: MorningCheckSetting,
        day_id: str,
        business_date: Any,
        child: Any,
        principal: Any,
        now: Any,
        expires_at: Any,
        salt_version: str,
    ) -> str:
        origin_hash = source_payload_hash(
            {
                "business_date": business_date.isoformat(),
                "day_id": day_id,
                "epoch": setting.epoch,
                "setting_id": setting.setting_id,
            }
        )
        digest = source_payload_hash(
            {
                "case_id": child.case_id,
                "snapshot_id": None,
                "review_hash": None,
                "source_hash": origin_hash,
                "business_date": business_date.isoformat(),
            }
        )
        wake = ManagerAgentWakeup(
            access.tenant_id,
            ManagerAgentWakeupKind.MORNING_CHECK,
            day_id,
            access.actor_id,
            access.role,
            setting.store_id,
            digest,
            now,
            min(now + timedelta(seconds=self._sources._input_ttl_seconds), expires_at),
            subject_id=child.case_id,
            occurrence_key=f"d{business_date:%Y%m%d}",
        )
        self._runs._create_live_from_cursor(
            cur,
            tenant_id=access.tenant_id,
            run_id=wake.run_id,
            store_id=setting.store_id,
            actor_id=principal.principal_id,
            actor_role="platform_service_account",
            session_id=f"manager-case:{child.case_id}",
            event_id=f"manager-morning_check:{day_id}",
            capability="mgr01",
            idempotency_key=wake.idempotency_key,
            salt_version=salt_version,
            auth_type="platform_service_account",
            caller_actor_id=access.actor_id,
            authority_context=self._sources.authority(
                wake, principal, child.version, business_date
            ),
        )
        cur.execute(
            "INSERT INTO agent_manager_wakeups(tenant_id,kind,source_id,subject_id,occurrence_key,"
            "store_id,acting_for_actor_id,acting_for_role,source_sha256,prepared_at,expires_at,"
            "idempotency_key,run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.kind.value,
                wake.source_id,
                child.case_id,
                wake.occurrence_key,
                setting.store_id,
                access.actor_id,
                access.role,
                digest,
                wake.prepared_at,
                wake.expires_at,
                wake.idempotency_key,
                wake.run_id,
            ),
        )
        cur.execute(
            "INSERT INTO agent_manager_case_run_bindings(tenant_id,run_id,case_id,store_id,"
            "morning_day_id,frozen_case_version,business_date,source_payload_sha256,"
            "retention_policy_ref,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                wake.run_id,
                child.case_id,
                setting.store_id,
                day_id,
                child.version,
                business_date,
                origin_hash,
                self._retention_ref,
                wake.expires_at,
            ),
        )
        return wake.run_id


if TYPE_CHECKING:

    def _days_conformance(adapter: PostgresManagerMorningDays) -> ManagerMorningDaysPort:
        return adapter
