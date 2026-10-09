"""PLAN_70 5.15: 현재 store membership으로 실제 프로필 원천을 읽습니다."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.value_objects.identifiers import StoreId
from src.infrastructure.persistence.manager_agent_profile import PostgresManagerAgentProfile

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def _data(pg_admin: Any) -> dict[str, str]:
    values = {
        key: str(uuid4()) for key in ("actor", "store", "other_store", "staff", "other_staff")
    }
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'A2')",
        (values["store"], DB_TENANT_A, values["other_store"], DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, values["actor"]),
    )
    for staff, store, name in (
        (values["staff"], values["store"], "김민수"),
        (values["other_staff"], values["other_store"], "이다른"),
    ):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status) "
            "VALUES (%s,%s,%s,%s,'cashier','employed')",
            (str(uuid4()), DB_TENANT_A, staff, name),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, staff, store),
        )
    for store, name, price in (
        (values["store"], "커피", 4000),
        (values["other_store"], "다른 메뉴", 9999),
    ):
        pg_admin.execute(
            "INSERT INTO menu_costs(id,tenant_id,store_id,menu_id,name,"
            "sell_price_krw,priced,effective_from) "
            "VALUES (%s,%s,%s,'coffee',%s,%s,true,'2000-01-01')",
            (str(uuid4()), DB_TENANT_A, store, name, price),
        )
    pg_admin.execute(
        "INSERT INTO pos_connections(id,tenant_id,store_id,provider,merchant_ref,"
        "credential_ref,consent_version) "
        "VALUES (%s,%s,%s,'tossplace','merchant-never-return','cred://secret-never-return','v1')",
        (str(uuid4()), DB_TENANT_A, values["store"]),
    )
    return values


def _profile(app_conn_factory: Any, values: dict[str, str]) -> PostgresManagerAgentProfile:
    return PostgresManagerAgentProfile(
        app_conn_factory,
        access=ConversationAccess(
            DB_TENANT_A,
            values["actor"],
            frozenset({values["store"], values["other_store"]}),
            "owner",
        ),
    )


def test_current_profile_reads_real_store_rows_and_honestly_reports_missing_hours(
    app_conn_factory: Any, _data: dict[str, str]
) -> None:
    result = _profile(app_conn_factory, _data).load(StoreId(_data["store"]))
    assert result["menu"] == [{"menu_key": "coffee", "name": "커피"}]
    assert result["prices"] == [{"menu_key": "coffee", "sell_price_krw": 4000}]
    assert result["staff"] == [{"alias": "직원 1", "display_name": "김**", "role": "cashier"}]
    assert result["sources"] == [{"kind": "pos", "provider": "tossplace", "status": "active"}]
    assert result["opening_hours"] == []
    assert result["availability"]["opening_hours"] == "unknown"
    assert result["provenance"]["opening_hours"] is None
    assert not any(
        value in repr(result)
        for value in ("김민수", "이다른", _data["staff"], "9999", "cred://", "merchant-never")
    )


def test_existing_projected_hours_are_used_with_their_actual_provenance(
    pg_admin: Any, app_conn_factory: Any, _data: dict[str, str]
) -> None:
    pg_admin.execute(
        "INSERT INTO agent_store(tenant_id,namespace,key,value) "
        "VALUES (%s,%s,'/profile/store.json',%s)",
        (
            DB_TENANT_A,
            ["store", _data["store"]],
            Jsonb({"content": json.dumps({"attributes": {"영업시간": "09:00~18:00"}})}),
        ),
    )
    result = _profile(app_conn_factory, _data).load(StoreId(_data["store"]))
    assert result["opening_hours"] == ["09:00~18:00"]
    assert result["provenance"]["opening_hours"] == "agent_store:/profile/store.json"


def test_revoked_owner_membership_blocks_a_previously_bound_loader(
    pg_admin: Any, app_conn_factory: Any, _data: dict[str, str]
) -> None:
    profile = _profile(app_conn_factory, _data)
    assert profile.load(StoreId(_data["store"]))["menu"]
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _data["actor"]),
    )
    with pytest.raises(PermissionDenied):
        profile.load(StoreId(_data["store"]))


def test_tenant_rls_still_rejects_a_forged_cross_tenant_store_in_access(
    pg_admin: Any, app_conn_factory: Any, _data: dict[str, str]
) -> None:
    store_b = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'B')", (store_b, DB_TENANT_B)
    )
    profile = PostgresManagerAgentProfile(
        app_conn_factory,
        access=ConversationAccess(DB_TENANT_A, _data["actor"], frozenset({store_b}), "owner"),
    )
    with pytest.raises(PermissionDenied):
        profile.load(StoreId(store_b))
