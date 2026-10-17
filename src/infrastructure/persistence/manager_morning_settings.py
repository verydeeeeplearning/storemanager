"""Morning check settings set by the owner: read, first save, turn on or off, change values.

PLAN_70 Phase 7.8 and user decision D2-10. No setting exists until an owner or head office
saves one, so the system default is off and nothing is adopted by the tick. Turning on needs
the check time, the store's monthly limit and the basis and consent confirmation; who confirmed
it and when is stored on the row and in the audit log. Every change is a version
compare-and-set and the epoch moves only when the state flips. Turning off stops the store's
still-running check Cases and runs in the same transaction (lock order: setting -> Cases, the
same prefix the day opener takes).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import UniqueViolation

from src.domain.entities.manager_case import ManagerCase, transition_manager_case
from src.domain.entities.manager_morning_check import (
    MORNING_POLICY_REF,
    MORNING_ROLES,
    MorningCheckInvalid,
    MorningCheckSetting,
    MorningCheckState,
    change_morning_check,
    format_check_time,
)
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, ManagerContractConflict, PermissionDenied
from src.domain.interfaces.ports.manager_morning_check import MorningCheckView, MorningLastCheck
from src.domain.services.korea_time import kst_date
from src.domain.services.manager_authority import select_case_control_target
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_morning_check import ManagerMorningSettingsPort

SETTING_COLUMNS = (
    "tenant_id,setting_id,store_id,state,version,epoch,check_minute,monthly_budget_krw,"
    "policy_ref,created_at,changed_at,changed_by,changed_by_role,change_idempotency_key,"
    "previous_check_minute,check_minute_effective_from,active_from,basis_confirmed_by,"
    "basis_confirmed_at,basis_confirmed_role,basis_ref"
)
_STOPPABLE = frozenset(
    {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
        CaseLifecycle.FAILED,
    }
)


def _text(value: Any) -> str | None:
    return str(value) if value is not None else None


def decode_morning_setting(row: Any) -> MorningCheckSetting:
    return MorningCheckSetting(
        tenant_id=str(row["tenant_id"]),
        store_id=str(row["store_id"]),
        state=MorningCheckState(row["state"]),
        version=row["version"],
        epoch=row["epoch"],
        check_minute=row["check_minute"],
        monthly_budget_krw=row["monthly_budget_krw"],
        created_at=row["created_at"],
        changed_at=row["changed_at"],
        changed_by=_text(row["changed_by"]),
        changed_by_role=row["changed_by_role"],
        previous_check_minute=row["previous_check_minute"],
        check_minute_effective_from=row["check_minute_effective_from"],
        active_from=row["active_from"],
        basis_confirmed_by=_text(row["basis_confirmed_by"]),
        basis_confirmed_at=row["basis_confirmed_at"],
        basis_confirmed_role=row["basis_confirmed_role"],
        basis_ref=row["basis_ref"],
    )


class PostgresManagerMorningSettings:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._cases = PostgresManagerCaseRepository(conn_factory)
        self._coordinator = PostgresManagerCaseControlCoordinator(conn_factory, cases=self._cases)

    # --- read -------------------------------------------------------------------------------

    def read(self, identity: Any, *, store_id: str) -> MorningCheckView:
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            self._store_state(cur, identity.tenant_id, store_id)
            setting = self._load(cur, identity.tenant_id, store_id, lock=False)
            return self._view(cur, identity, store_id, setting)

    @staticmethod
    def _store_state(cur: Any, tenant_id: str, store_id: str) -> str:
        """The store must belong to the caller's tenant; another tenant's store id is refused."""
        cur.execute(
            "SELECT onboarding_state FROM stores WHERE tenant_id=%s AND id=%s",
            (tenant_id, store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("the store is not available to this account")
        return str(row["onboarding_state"])

    @staticmethod
    def _load(cur: Any, tenant_id: str, store_id: str, *, lock: bool) -> MorningCheckSetting | None:
        cur.execute(
            f"SELECT {SETTING_COLUMNS} FROM agent_manager_morning_settings "
            "WHERE tenant_id=%s AND store_id=%s" + (" FOR UPDATE" if lock else ""),
            (tenant_id, store_id),
        )
        row = cur.fetchone()
        return decode_morning_setting(row) if row is not None else None

    @staticmethod
    def _view(
        cur: Any, identity: Any, store_id: str, setting: MorningCheckSetting | None
    ) -> MorningCheckView:
        today: date = kst_date(db_now(cur))
        cur.execute(
            "SELECT business_date,outcome FROM agent_manager_morning_days "
            "WHERE tenant_id=%s AND store_id=%s ORDER BY business_date DESC LIMIT 1",
            (identity.tenant_id, store_id),
        )
        last = cur.fetchone()
        cur.execute(
            "SELECT app.morning_check_store_spend(%s,%s) AS spent", (identity.tenant_id, store_id)
        )
        spent = int(cur.fetchone()["spent"])
        last_check = MorningLastCheck(last["business_date"], last["outcome"]) if last else None
        if setting is None:
            return MorningCheckView(
                store_id=store_id,
                configured=False,
                state="off",
                version=0,
                epoch=0,
                check_time=None,
                next_check_time=None,
                next_check_from=None,
                starts_on=None,
                monthly_budget_krw=None,
                spent_krw=spent,
                last_check=last_check,
                changed_at=None,
                changed_by_role=None,
                changed_by_self=False,
                basis_confirmed_at=None,
                basis_confirmed_role=None,
                basis_confirmed_by_self=False,
            )
        in_force = setting.check_minute_on(today)
        pending = (
            setting.check_minute_effective_from is not None
            and setting.check_minute_effective_from > today
            and setting.check_minute is not None
        )
        return MorningCheckView(
            store_id=store_id,
            configured=True,
            state=setting.state.value,
            version=setting.version,
            epoch=setting.epoch,
            check_time=None if in_force is None else format_check_time(in_force),
            next_check_time=(
                format_check_time(setting.check_minute)
                if pending and setting.check_minute is not None
                else None
            ),
            next_check_from=setting.check_minute_effective_from if pending else None,
            starts_on=(
                setting.active_from
                if setting.state is MorningCheckState.ON
                and setting.active_from is not None
                and setting.active_from > today
                else None
            ),
            monthly_budget_krw=setting.monthly_budget_krw,
            spent_krw=spent,
            last_check=last_check,
            changed_at=setting.changed_at,
            changed_by_role=setting.changed_by_role,  # type: ignore[arg-type]
            changed_by_self=setting.changed_by == identity.actor_id,
            basis_confirmed_at=setting.basis_confirmed_at,
            basis_confirmed_role=setting.basis_confirmed_role,  # type: ignore[arg-type]
            basis_confirmed_by_self=setting.basis_confirmed_by == identity.actor_id,
        )

    # --- save: first save, turn on or off, change values ---------------------------------------

    def change(  # noqa: PLR0913 - one owner request carries all of these facts
        self,
        identity: Any,
        *,
        store_id: str,
        enabled: bool,
        check_minute: int | None,
        monthly_budget_krw: int | None,
        basis_confirmed: bool,
        expected_version: int,
        expected_epoch: int,
        idempotency_key: str,
    ) -> MorningCheckView:
        key = idempotency_key.strip() if isinstance(idempotency_key, str) else ""
        if not 1 <= len(key) <= 200:
            raise InvalidValue("a morning check change needs its idempotency key")
        if identity.role not in MORNING_ROLES:
            raise PermissionDenied("only an owner or head office can change the morning check")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        try:
            with self._access.session(scope, actor) as cur:
                return self._change_in_session(
                    cur,
                    identity,
                    scope,
                    key=key,
                    enabled=enabled,
                    check_minute=check_minute,
                    monthly_budget_krw=monthly_budget_krw,
                    basis_confirmed=basis_confirmed,
                    expected_version=expected_version,
                    expected_epoch=expected_epoch,
                )
        except UniqueViolation as exc:
            # Two first saves raced: the loser observed no row, so its compare-and-set is stale.
            raise ManagerContractConflict(
                "morning check changed before it could be updated"
            ) from exc

    def _change_in_session(  # noqa: PLR0913
        self,
        cur: Any,
        identity: Any,
        scope: ManagerWorkScope,
        *,
        key: str,
        enabled: bool,
        check_minute: int | None,
        monthly_budget_krw: int | None,
        basis_confirmed: bool,
        expected_version: int,
        expected_epoch: int,
    ) -> MorningCheckView:
        store_id = scope.store_id
        if store_id is None:
            raise InvalidValue("a morning check belongs to one store")
        store_state = self._store_state(cur, identity.tenant_id, store_id)
        # 1. setting (exclusive). A check being opened holds the same first lock.
        current = self._load(cur, identity.tenant_id, store_id, lock=True)
        if current is not None and self._is_replay(cur, current, identity, key):
            return self._view(cur, identity, store_id, current)  # the same request, already applied
        now = db_now(cur)
        changed = change_morning_check(
            current,
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
            enabled=enabled,
            check_minute=check_minute,
            monthly_budget_krw=monthly_budget_krw,
            basis_confirmed=basis_confirmed,
            expected_version=expected_version,
            expected_epoch=expected_epoch,
            now=now,
        )
        was_on = current is not None and current.state is MorningCheckState.ON
        if changed.state is MorningCheckState.ON and not was_on and store_state != "STORE_ACTIVE":
            raise MorningCheckInvalid(
                "morning_check_store_inactive", "the morning check needs an active store"
            )
        if current is None:
            self._insert(cur, changed, key)
        else:
            self._update(cur, changed, current, key)
        if was_on and changed.state is MorningCheckState.OFF:
            self._stop_checks(cur, changed, scope, identity.actor_id, key, now)
        self._audit(cur, identity, changed, was_on=was_on, now=now)
        return self._view(cur, identity, store_id, changed)

    @staticmethod
    def _is_replay(cur: Any, current: MorningCheckSetting, identity: Any, key: str) -> bool:
        cur.execute(
            "SELECT change_idempotency_key FROM agent_manager_morning_settings "
            "WHERE tenant_id=%s AND setting_id=%s",
            (current.tenant_id, current.setting_id),
        )
        stored = cur.fetchone()["change_idempotency_key"]
        return bool(stored == key and current.changed_by == identity.actor_id)

    @staticmethod
    def _values(changed: MorningCheckSetting) -> dict[str, Any]:
        return {
            "state": changed.state.value,
            "version": changed.version,
            "epoch": changed.epoch,
            "check_minute": changed.check_minute,
            "monthly_budget_krw": changed.monthly_budget_krw,
            "changed_at": changed.changed_at,
            "changed_by": changed.changed_by,
            "changed_by_role": changed.changed_by_role,
            "previous_check_minute": changed.previous_check_minute,
            "check_minute_effective_from": changed.check_minute_effective_from,
            "active_from": changed.active_from,
            "basis_confirmed_by": changed.basis_confirmed_by,
            "basis_confirmed_at": changed.basis_confirmed_at,
            "basis_confirmed_role": changed.basis_confirmed_role,
            "basis_ref": changed.basis_ref,
        }

    def _insert(self, cur: Any, changed: MorningCheckSetting, key: str) -> None:
        values = {
            **self._values(changed),
            "tenant_id": changed.tenant_id,
            "setting_id": changed.setting_id,
            "store_id": changed.store_id,
            "policy_ref": MORNING_POLICY_REF,
            "created_at": changed.created_at,
            "change_idempotency_key": key,
        }
        columns = SETTING_COLUMNS.split(",")
        cur.execute(
            f"INSERT INTO agent_manager_morning_settings({SETTING_COLUMNS}) "
            f"VALUES ({','.join(['%s'] * len(columns))})",
            tuple(values[column] for column in columns),
        )

    def _update(
        self, cur: Any, changed: MorningCheckSetting, current: MorningCheckSetting, key: str
    ) -> None:
        values = {**self._values(changed), "change_idempotency_key": key}
        assignments = ",".join(f"{column}=%s" for column in values)
        cur.execute(
            f"UPDATE agent_manager_morning_settings SET {assignments} "
            "WHERE tenant_id=%s AND setting_id=%s AND version=%s AND epoch=%s",
            (
                *values.values(),
                changed.tenant_id,
                changed.setting_id,
                current.version,
                current.epoch,
            ),
        )
        if cur.rowcount != 1:
            raise ManagerContractConflict("morning check changed before it could be updated")

    @staticmethod
    def _audit(
        cur: Any, identity: Any, changed: MorningCheckSetting, *, was_on: bool, now: datetime
    ) -> None:
        """Every change leaves one audit row; turning on adds who confirmed the basis and when."""
        turning_on = changed.state is MorningCheckState.ON and not was_on
        if turning_on:
            action = "manager.morning_check.on"
        elif changed.state is MorningCheckState.OFF and was_on:
            action = "manager.morning_check.off"
        else:
            action = "manager.morning_check.update"
        base = f"{identity.tenant_id}:morning-check:{changed.setting_id}:v{changed.version}"
        detail = {
            "version": changed.version,
            "epoch": changed.epoch,
            "state": changed.state.value,
            "check_time": (
                None if changed.check_minute is None else format_check_time(changed.check_minute)
            ),
            "monthly_budget_krw": changed.monthly_budget_krw,
            "role": identity.role,
        }
        rows = [(uuid5(NAMESPACE_URL, base), action, detail)]
        if turning_on:
            rows.append(
                (
                    uuid5(NAMESPACE_URL, f"{base}:basis"),
                    "manager.morning_check.basis_confirmed",
                    {
                        "basis_ref": changed.basis_ref,
                        "role": changed.basis_confirmed_role,
                        "confirmed_at": now.isoformat(),
                        "epoch": changed.epoch,
                    },
                )
            )
        for row_id, row_action, row_detail in rows:
            cur.execute(
                "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (
                    str(row_id),
                    identity.tenant_id,
                    identity.actor_id,
                    row_action,
                    changed.setting_id,
                    now,
                    json.dumps(row_detail),
                ),
            )

    def _stop_checks(
        self,
        cur: Any,
        setting: MorningCheckSetting,
        scope: ManagerWorkScope,
        actor_id: str,
        key: str,
        now: datetime,
    ) -> None:
        cur.execute(
            "SELECT child_case_id::text AS case_id FROM agent_manager_morning_days "
            "WHERE tenant_id=%s AND store_id=%s AND child_case_id IS NOT NULL "
            "ORDER BY child_case_id",
            (setting.tenant_id, setting.store_id),
        )
        for case_id in [row["case_id"] for row in cur.fetchall()]:
            case = self._cases.lock_in_transaction(cur, case_id, scope, store_id=setting.store_id)
            if case.lifecycle in _STOPPABLE:
                self._stop_case(cur, case, scope, setting, actor_id, key, now)

    def _stop_case(
        self,
        cur: Any,
        case: ManagerCase,
        scope: ManagerWorkScope,
        setting: MorningCheckSetting,
        actor_id: str,
        key: str,
        now: datetime,
    ) -> None:
        coordinator = self._coordinator
        approved = coordinator._cancel_pending_approvals(cur, case, scope, now)
        runs_stopped = coordinator._stop_runs(cur, case, scope, "stop", actor_id, now)
        outcomes, outbox_approvals = coordinator._cancel_outbox(cur, case, scope, now)
        confirmed = (
            runs_stopped
            and not case.receipt_refs
            and all(outcome.value == "confirmed" for outcome in outcomes)
            and approved.issubset(outbox_approvals)
        )
        base = f"morning-off:{setting.setting_id}:e{setting.epoch}:{case.case_id}"
        evidence = (
            "manager-control:stop",
            f"morning-check:{setting.setting_id}",
        )
        version = case.version
        if case.lifecycle is CaseLifecycle.DETECTED and not confirmed:
            # Work may still be running: keep both legal transitions instead of a false cancel.
            assessing = transition_manager_case(
                case=case,
                expected_tenant_id=scope.tenant_id,
                expected_store_id=scope.store_id,
                target=CaseLifecycle.ASSESSING,
                event_id=str(uuid5(NAMESPACE_URL, f"{base}:assessing")),
                idempotency_key=f"{base}:assessing:{key}",
                actor_type="product_user",
                actor_ref=actor_id,
                occurred_at=now,
                evidence_refs=(*evidence, f"manager-case-version:{version + 1}"),
            )
            case = self._cases.compare_and_set_in_transaction(
                cur, assessing, version, scope, store_id=scope.store_id
            )
            version = case.version
        target = select_case_control_target(
            case.lifecycle, "stop", cancellation_confirmed=confirmed
        )
        change = transition_manager_case(
            case=case,
            expected_tenant_id=scope.tenant_id,
            expected_store_id=scope.store_id,
            target=target,
            event_id=str(uuid5(NAMESPACE_URL, f"{base}:stop")),
            idempotency_key=f"{base}:stop:{key}",
            actor_type="product_user",
            actor_ref=actor_id,
            occurred_at=now,
            evidence_refs=(*evidence, f"manager-case-version:{version + 1}"),
        )
        self._cases.compare_and_set_in_transaction(
            cur, change, version, scope, store_id=scope.store_id
        )


if TYPE_CHECKING:

    def _settings_conformance(
        adapter: PostgresManagerMorningSettings,
    ) -> ManagerMorningSettingsPort:
        return adapter
