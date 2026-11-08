"""Read canonical inventory effects; model result prose never establishes execution."""

from collections.abc import Callable, Sequence
from typing import Any

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.value_objects.manager import CaseOwnerKind, EffectCapability
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class PostgresManagerInternalEffects:
    def __init__(self, connect: Callable[[], Any]) -> None:
        self._connect = connect

    def read_many(self, identity: ProductIdentity, cases: Sequence[ManagerCase]) -> frozenset[str]:
        selected = {
            case.case_id: case
            for case in cases
            if case.tenant_id == identity.tenant_id
            and case.store_id
            and case.feature_id == "F07"
            and case.effect_capability is EffectCapability.INTERNAL_WRITE
            and case.owner_kind is CaseOwnerKind.AGENT
            and case.source_type in {"manager_intent", "manager_derived_task"}
            and any(ref.startswith("manager-run:") for ref in case.run_refs)
        }
        if not selected:
            return frozenset()
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            stores = {case.store_id for case in selected.values() if case.store_id is not None}
            for store_id in sorted(stores):
                require_store_in_scope(cur, identity, store_id)
            cur.execute(
                "WITH visible AS (SELECT * FROM unnest(%s::uuid[],%s::int[],%s::uuid[]) "
                "AS v(case_id,version,store_id)) "
                "SELECT c.case_id,EXISTS(SELECT 1 FROM ("
                "SELECT tenant_id,store_id,case_id,created_by_run_id,authority_basis "
                "FROM inventory_supply_apportionments UNION ALL "
                "SELECT tenant_id,store_id,case_id,created_by_run_id,authority_basis "
                "FROM inventory_pending_reallocations) e "
                "JOIN graph_runs g ON g.tenant_id=e.tenant_id AND g.run_id=e.created_by_run_id "
                "WHERE e.tenant_id=c.tenant_id AND e.store_id=c.store_id AND e.case_id=c.case_id "
                "AND e.authority_basis='standing_delegation' AND g.capability='mgr01' "
                "AND g.store_id=c.store_id "
                "AND g.runtime_identity->'authority_context'->>'manager_case_id'=c.case_id::text) "
                "AS recorded FROM visible v JOIN manager_cases c ON c.case_id=v.case_id "
                "AND c.version=v.version AND c.store_id=v.store_id WHERE c.tenant_id=%s "
                "AND c.feature_id='F07' AND c.effect_capability='INTERNAL_WRITE' "
                "AND c.owner_kind='agent'",
                (
                    list(selected),
                    [case.version for case in selected.values()],
                    [case.store_id for case in selected.values()],
                    identity.tenant_id,
                ),
            )
            rows = cur.fetchall()
            if {str(row["case_id"]) for row in rows} != set(selected):
                raise ManagerContractConflict("Case changed while reading its internal effect")
            return frozenset(str(row["case_id"]) for row in rows if row["recorded"])
