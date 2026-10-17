"""직원 회신 시험이 쓰는 결원 환경: 사업장, 주간 일정, 직원 3명, 확정 결근과 결원 1건 (p8c2).

옛 직원 연락 준비 경로의 시험 fixture(`inquiry`)를 지우면서, 그 fixture가 만들던 일정 쪽 전제
조건만 분리했다. 이 환경은 연락 준비, Decision, 매니저 run을 만들지 않는다. 직원 비공개 payload
차단(K15)과 직원 회신 영수증(K07)은 일정 서비스와 DB 권한의 계약이므로 연락 경로와 무관하다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.korea_time import KST
from src.infrastructure.api.schedules import (
    CreateScheduleCycleBody,
    PostgresScheduleService,
    PutAvailabilityBody,
)


@pytest.fixture
def vacancy_env(
    seed_tenants: dict[str, str],
    pg_admin: Any,
    app_conn_factory: Any,
    request: pytest.FixtureRequest,
) -> SimpleNamespace:
    """`indirect` 매개변수 `{"shift_hour": 23}`으로 결원 근무 시작 시각(UTC 시)을 바꾼다."""
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    admin = pg_admin
    owner_id = str(uuid4())
    admin.execute("INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (owner_id, tenant))
    admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), tenant, owner_id),
    )
    owner = ProductIdentity(tenant, owner_id, "owner", store)
    service = PostgresScheduleService(app_conn_factory)
    recipients = tuple(sorted(str(uuid4()) for _ in range(2)))
    absent, shift, attendance, vacancy = (str(uuid4()) for _ in range(4))
    params = getattr(request, "param", {})
    hour = params.get("shift_hour", 8) if isinstance(params, dict) else 8
    start = (datetime.now(UTC) + timedelta(days=2)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(hours=4)
    day = start.astimezone(KST).date()
    week = day - timedelta(days=day.weekday())
    cycle = service.create_cycle(
        owner,
        CreateScheduleCycleBody(
            store_id=store, week_start=week, timezone="Asia/Seoul", idempotency_key="vacancy:cycle"
        ),
    )
    for staff in (*recipients, absent):
        admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,'합성 직원','employed','synthetic',false)",
            (str(uuid4()), tenant, staff),
        )
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), tenant, staff, store),
        )
        service.put_availability(
            ProductIdentity(tenant, staff, "staff", store),
            cycle_id=cycle.id,
            body=PutAvailabilityBody(
                expected_version=0,
                available_windows=[{"start_at": start, "end_at": end}],
                idempotency_key=f"avail:{staff}",
            ),
        )
    admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,break_minutes,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,30,'committed')",
        (shift, tenant, store, absent, start, end),
    )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'confirmed_absence')",
        (attendance, tenant, store, day, absent),
    )
    admin.execute(
        "INSERT INTO schedule_vacancies(id,tenant_id,store_id,affected_shift_id,"
        "attendance_record_id,absence_evidence_ref,staff_id,shift_start_at,shift_end_at,"
        "payload_hash,idempotency_key,detected_by) "
        "VALUES (%s,%s,%s,%s,%s,'synthetic:absence',%s,%s,%s,%s,'vacancy:seed',%s)",
        (vacancy, tenant, store, shift, attendance, absent, start, end, "a" * 64, owner_id),
    )
    return SimpleNamespace(
        admin=admin,
        app=app_conn_factory,
        owner=owner,
        service=service,
        recipients=recipients,
        vacancy=vacancy,
        cycle=cycle.id,
    )
