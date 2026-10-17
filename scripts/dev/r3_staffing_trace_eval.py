"""기존 실제 API·tick·모델·단일 sink 평가기에 결원 회신 사례 K를 연결합니다.

기존 r1_live_trace_eval.py의 격리·예산·종료·수신 조회를 그대로 사용합니다.
합성 직원 3명과 결근 근거를 심고, 가능 시간·후보 스냅샷·회신은 실제 일정 서비스를 거칩니다.
실제 직원 연락과 근무표 확정은 실행하지 않습니다.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dev import r1_live_trace_eval as evaluation  # noqa: E402


def seed_staffing(admin_dsn: str) -> None:
    import psycopg
    from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.schedules import (
        AvailabilityWindowDTO,
        CreateScheduleCycleBody,
        DetectVacanciesBody,
        PostgresScheduleService,
        PutAvailabilityBody,
        VacancyResponseBody,
    )

    evaluation.guard_dsn(admin_dsn)
    day = date.fromisoformat(os.environ["STOREOS_MANAGER_DEMO_BUSINESS_DATE"])
    start = datetime.combine(day, time(9), evaluation.KST)
    end = start + timedelta(hours=8)
    tag = f"r3-staffing-eval:{day}"

    def identifier(name: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"{tag}:{name}"))

    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID)
    app_dsn = evaluation.app_dsn_for(admin_dsn)
    service = PostgresScheduleService(lambda: psycopg.connect(app_dsn))
    with psycopg.connect(admin_dsn) as conn, conn.transaction():
        for who in ("absent", "candidate-b", "candidate-c"):
            actor = identifier(who)
            conn.execute(
                "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,self_consent_ref,"
                "is_minor) VALUES (%s,%s,%s,%s,'employed','consent:synthetic-r3-eval',false) "
                "ON CONFLICT DO NOTHING",
                (actor, DEV_TENANT_ID, actor, f"합성 직원 {who}"),
            )
            conn.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "VALUES (%s,%s,%s,%s,'staff','active') ON CONFLICT DO NOTHING",
                (identifier(f"member:{who}"), DEV_TENANT_ID, actor, DEV_STORE_ID),
            )
        conn.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            "break_minutes,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,60,'committed') ON CONFLICT DO NOTHING",
            (identifier("shift"), DEV_TENANT_ID, DEV_STORE_ID, identifier("absent"), start, end),
        )
        conn.execute(
            "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
            "VALUES (%s,%s,%s,%s,%s,'confirmed_absence') ON CONFLICT DO NOTHING",
            (identifier("attendance"), DEV_TENANT_ID, DEV_STORE_ID, day, identifier("absent")),
        )
    cycle = service.create_cycle(
        owner,
        CreateScheduleCycleBody(
            store_id=UUID(DEV_STORE_ID),
            week_start=day - timedelta(days=day.weekday()),
            timezone="Asia/Seoul",
            idempotency_key=f"{tag}:cycle",
        ),
    )
    for who in ("candidate-b", "candidate-c"):
        staff_identity = ProductIdentity(DEV_TENANT_ID, identifier(who), "staff", DEV_STORE_ID)
        service.put_availability(
            staff_identity,
            cycle_id=cycle.id,
            body=PutAvailabilityBody(
                expected_version=0,
                available_windows=(AvailabilityWindowDTO(start_at=start, end_at=end),),
                idempotency_key=f"{tag}:availability:{who}",
            ),
        )
    vacancies = service.detect_vacancies(
        owner,
        DetectVacanciesBody(
            store_id=UUID(DEV_STORE_ID),
            date_from=day,
            date_to=day,
        ),
    )
    [vacancy] = [v for v in vacancies.data.items if v.affected_shift_id == identifier("shift")]
    replies: tuple[tuple[str, Literal["available", "unavailable", "partially_available"]], ...] = (
        ("candidate-b", "available"),
        ("candidate-b", "unavailable"),
        ("candidate-c", "partially_available"),
    )
    for who, answer in replies:
        staff_identity = ProductIdentity(DEV_TENANT_ID, identifier(who), "staff", DEV_STORE_ID)
        service.submit_vacancy_response(
            staff_identity,
            vacancy_id=vacancy.id,
            body=VacancyResponseBody(
                response=answer,
                note="private synthetic medical reason",
                available_windows=(
                    AvailabilityWindowDTO(start_at=start + timedelta(hours=1), end_at=end),
                )
                if answer == "partially_available"
                else (),
                idempotency_key=f"{tag}:response:{who}:{answer}",
            ),
        )


def main() -> int:
    previous = evaluation.prepare_database

    def prepare(admin_dsn: str, *, case: str, monthly_cap_krw: int) -> None:
        if case != "K":
            raise SystemExit("이 실행기는 합성 결원 사례 K만 지원합니다.")
        previous(admin_dsn, case=case, monthly_cap_krw=monthly_cap_krw)
        seed_staffing(admin_dsn)

    evaluation.CASE_TEXT["K"] = (
        "{day} 결원에 대한 직원들의 현재 회신과 가능한 시간을 확인해줘. "
        "이전 회신과 최신 회신을 구분하고 전체 근무를 맡을 사람이 있는지 알려줘. "
        "조회한 근거로만 설명하고 업무 접수나 연락은 하지 마."
    )
    evaluation.RM05_FILES += (
        "src/infrastructure/runtime/manager_work_sources.py",
        "src/infrastructure/agents/tools/manager_reads.py",
        "src/infrastructure/agents/skills/manager/shift-gap/SKILL.md",
        "src/infrastructure/api/schedules.py",
        "src/infrastructure/agents/tools/manager_answer.py",
        "src/infrastructure/agents/tools/manager_operational_answer.py",
    )
    evaluation.prepare_database = prepare
    return evaluation.main()


if __name__ == "__main__":
    raise SystemExit(main())
