# 구현 계획 — PLAN_35 PEO-02 출퇴근·근태 (Attendance)

**Status**: In Progress — 도메인·분류기·영속(0007)·실 PG 루프·점주 알림·e2e GREEN (2026-06-25) · **Started**: 2026-06-25 · **Last Updated**: 2026-06-25 · **Owner**: 태환(AI)+민수(SWE)
**출처**: 현장 피드백(F&B 슈퍼바이저 권기현 + 본사 운영총괄) 반영, 2026-06-25.

> 충돌 위계: 제품SPEC·TESTING.md > `ports.py` > PLAN_27/28/29 > 본 PLAN. PEO-01(PLAN_05) 스케줄과 한 쌍(계획 vs 실제).

## 0. 개요

### 0.1 Feature Description
직원이 **실제 근무 시간**을 직접 입력/기록하고(출근·퇴근), 시스템이 점주가 짠 **PEO-01 스케줄(계획)** 과 **크로스체크**해 근태 상태를 결정론으로 분류한다. 일별 기록이 **출퇴근 기록부**로 자동 누적되어 월말 노무 처리(LAB-01)의 입력이 된다.

- 직원 "내 근무시간 입력": 예 "오전 10시~오후 4시 근무 완료" → 대표·점주 알림("이알바 오늘 10–16시 완료")
- 출근·퇴근 시 알림 + 그날 상태 기록
- 근태 상태 분류(결정론): **정시출근 / 지각 / 기록 누락·확인 필요 / 사람 확인 결근 / 병결 / 조기퇴근**
- 조기퇴근 시 **사유** 입력 필수
- 출퇴근 기록도 **사진**으로 남길 수 있음(선택, 다중)
- 계획(스케줄) vs 실제(입력) 차이를 점주가 한눈에 크로스체크

### 0.2 Success Criteria
- [ ] 직원이 근무시간 입력 → 점주/대표에 알림 전달
- [ ] 근태 상태가 **deterministic 룰**로 분류된다(프롬프트 아님, SPEC §5.1)
- [ ] 스케줄 vs 실제 차이가 기록·표시된다
- [ ] 월 출퇴근 기록부가 자동 집계되고 **노무사 친화 스키마**(LAB-01 입력)로 export 가능
- [ ] 모든 데이터는 TenantScope RLS로 격리(직원은 본인+소속 매장 범위)

## 1. Architecture Decisions (Clean Architecture)
| 레이어 | 컴포넌트 | 책임 |
|---|---|---|
| Domain | `WorkSession`(엔티티), `AttendanceRecord`, `AttendanceLedger`(집계), `AttendanceStatus`(VO enum), `attendance_classifier`(도메인 서비스) | 근태 상태 분류·기록부 집계 (외부의존 0, 결정론) |
| Application | `record_clock_in/out`, `submit_work_hours`, `crosscheck_schedule`, `build_attendance_ledger` use case | 포트 오케스트레이션 |
| Infrastructure | StateRepository(근태 엔티티 persistence)·StoragePort(사진)·NotifyPort(알림) 어댑터 | 외부 I/O |

**핵심 결정**
- **D1. 근태 분류 = 결정론 룰엔진**: 지각=`actual_in > planned_in + grace`, 조기퇴근=`actual_out < planned_out - grace`, clock-in 없음 ∧ 병결/사유 없음=`RECORD_MISSING`. `CONFIRMED_ABSENCE`는 사람 확인/정정 절차 뒤에만 기록한다. AI 아님(SPEC §5.1 — 코드/테스트 강제).
- **D2. Phase 1 출근 방식 = 자기입력 + 사진(선택)**. GPS/QR/생체는 Phase 2(조작 방지 강화). Phase 1은 사진이 증빙.
- **D3. grace period(지각 허용)·근무 라운딩 정책 = 점주 설정값**(테넌트 config). 기본값은 정책 결정 필요(0분).
- **D4. 기록부 스키마는 노무사 친화**: status·근무시간·연장/야간 구분 필드를 LAB-01이 그대로 소비.
- **D5. 격리**: 직원 role은 본인 WorkSession + 소속 store만. 점주는 매장 전체, 본사 운영총괄은 tenant 전체(RLS + RBAC).

**신규 포트 후보(ports.py 단일 PR 동기화 — §5)**: `AttendancePort`(또는 StateRepository entity로 흡수), 집계는 도메인 서비스.

## 2. Dependencies
- PEO-01(PLAN_05) 스케줄 데이터(계획) — 크로스체크 입력. StateRepository·NotifyPort·StoragePort.
- 후속 소비처: **LAB-01(PLAN_36)** 노무 — 기록부가 급여/근태 계산 입력.

## 3. Test Strategy
| 유형 | 대상 |
|---|---|
| Unit(도메인) | `attendance_classifier` 상태 분류 전 케이스(정시/지각/기록 누락/병결/조기퇴근·경계값) ≥90%; clock-in 부재→결근 확정 0 |
| Integration | 입력→RLS persistence→스케줄 크로스체크→기록부 집계, 사진 다중 업로드 |
| Security | cross-tenant 격리(직원 본인 범위), 타 매장 근태 열람 차단 |
| E2E loop | 입력→분류→알림→기록부 누적 (`test/e2e/test_peo02_loop.py`) |

## 4. Implementation Phases (TDD)
### Phase 1: 근태 도메인 + 분류 룰 (RED→GREEN→REFACTOR)
- RED: `test/unit/peo02/test_attendance_classifier.py` — 상태 분류 경계값
- GREEN: `src/domain/value_objects/attendance.py`, `src/domain/services/attendance_classifier.py`
- Gate: 도메인 외부의존 0, 분기 커버리지, mypy/ruff
### Phase 2: 근무시간 입력 + 출퇴근 기록 + 사진(다중)
- RED: integration — clock-in/out·submit_work_hours·다중 사진(StoragePort)
- GREEN: use cases + StateRepository/StoragePort 배선(포트)
### Phase 3: 스케줄 크로스체크 (계획 vs 실제)
- RED: PEO-01 스케줄과 diff·플래그
- GREEN: `crosscheck_schedule` use case
### Phase 4: 출퇴근 기록부 자동 집계 (노무사 스키마)
- RED: 월 집계·export 형식(LAB-01 입력 계약)
- GREEN: `build_attendance_ledger`
### Phase 5: 알림 + Learn + E2E
- RED: 입력→점주/대표 알림(NotifyPort), 전체 루프
- GREEN: 알림 배선 + `test/e2e/test_peo02_loop.py`

각 Phase: RED→GREEN→REFACTOR + 품질 게이트(빌드·테스트·ruff·mypy·Clean Arch 종속·보안 불변식).

## 5. Risk / Rollback
| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 시간 조작(자기입력) | 중 | 중 | Phase1 사진 증빙 + 점주 확인, Phase2 GPS/QR |
| 근로시간 = 노무 계산 입력(법적 민감) | 중 | 고 | LAB-01 W0.5 게이트와 연결, 기록은 사실만(판정은 LAB-01) |
| 직원 프라이버시(위치·사진) | 중 | 고 | PII 매트릭스(PLAN_06)·동의(W0.4)·RLS |
- 롤백: capability seam 독립 → PEO-02 use case/엔티티 제거로 격리 롤백.

## 6. Progress Tracking
- Phase 1(도메인·결정론 분류): ✅ · Phase 2(영속 0007·실 PG 루프): ✅ · Phase 5(점주/대표 알림·e2e): ✅ · Phase 3~4(사진 다중·crosscheck UI 등): web 표면 시. (`crosscheck` 함수는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) 신규 테스트: `test/unit/peo02/*`·`test/e2e/test_peo02_loop.py`·`test/integration/test_peo02_persistence.py`.
- **사람 결정 필요**: D3 grace/라운딩 정책값(기본 5분 적용), 직원 위치/사진 동의(W0.4), 카카오 알림톡(PLAN_37 §3).

## 7. 상세 설계 (2026-06-25 확정)

> 기존 도메인 규약 준수: frozen dataclass · StrEnum · naive datetime 주입(now() 금지) · `__post_init__` 불변식 · 결정론 룰엔진 · `rule_ref` 면책. `entities/shift.py`(Shift·TimeWindow·StaffProfile)·`services/labor_constraints.py` 재사용.

### 7.1 도메인 모델 (신규)
```python
# value_objects/attendance.py
class AttendanceStatus(StrEnum):
    ON_TIME = "on_time"; LATE = "late"; RECORD_MISSING = "record_missing"
    CONFIRMED_ABSENCE = "confirmed_absence"  # 사람 확인 뒤에만
    SICK_LEAVE = "sick_leave"; EARLY_LEAVE = "early_leave"
    UNSCHEDULED = "unscheduled"   # 스케줄 미배정 → 근태평가 제외(기록만)

# entities/attendance.py
@dataclass(frozen=True)
class WorkSession:        # 실제 근무 1건 (직원 입력)
    session_id: str; staff_id: str; store_id: str; work_date: date
    planned: TimeWindow | None         # PEO-01 Shift 투영(계획)
    actual_in: datetime | None; actual_out: datetime | None
    break_minutes: int = 0
    early_leave_reason: str | None = None
    photos: tuple[str, ...] = ()       # 다중(StoragePort ref)
    source: str = "self_report"        # self_report | clock
    # __post_init__: out>in(둘 다 있으면); 음수 break 금지

@dataclass(frozen=True)
class AttendanceRecord:   # 분류된 일별 기록(영속)
    work_date: date; staff_id: str; status: AttendanceStatus
    late_minutes: int = 0; early_minutes: int = 0
    worked_hours: float = 0.0; planned_hours: float = 0.0
    early_leave_reason: str | None = None; rule_ref: str = ""

@dataclass(frozen=True)
class AttendanceLedger:   # 월 집계(노무사 친화 export → LAB-01 입력)
    staff_id: str; month: str          # "YYYY-MM"
    by_status: Mapping[AttendanceStatus, int]
    total_worked_hours: float
    records: tuple[AttendanceRecord, ...]
```

### 7.2 결정론 분류 (`services/attendance_classifier.py`)
```
classify(session, *, grace_minutes=5) -> AttendanceRecord:     # grace 기본 5분(점주 설정값)
  planned 없음                                  → UNSCHEDULED (기록만)
  planned 있음 ∧ actual_in 없음 ∧ ¬sick/leave   → RECORD_MISSING (확인 필요)
  sick 선언                                      → SICK_LEAVE (점주 정정 가능)
  actual_in > planned.start + grace             → LATE(late_minutes)
  actual_out < planned.end  - grace             → EARLY_LEAVE(reason 필수, 없으면 InsufficientInput)
  그 외                                          → ON_TIME
crosscheck(shift, session) -> diff   # 계획 vs 실제 (PEO-01 Shift.worked_hours·TimeWindow 재사용) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
build_ledger(records, month) -> AttendanceLedger
```
- grace는 테넌트 config(`attendance_grace_minutes`, 기본 5). 라운딩 정책 동일 경로.
- 연장/야간 *수당*은 PEO-02 미산정 — 사실(시간·상태)만. 수당=LAB-01.

### 7.3 포트 전략 — 신규 포트 0 (재사용)
- `StateRepository`(엔티티 `work_sessions`·`attendance_records`) + `StoragePort`(사진 다중) + `NotifyPort`(점주·대표 알림). 마이그레이션 신규 테이블만 추가(기존 capability 패턴 동일).

### 7.4 확정 결정
- grace 기본 **5분**(점주 테넌트 설정) · 포트 **재사용**(신규 0) · 출근방식 Phase1 **자기입력+사진**(D2) · 격리 RLS(직원 본인+소속 매장).

## Notes
- PEO-01(계획)–PEO-02(실제)는 인사(People Ops) 도메인 쌍. 기록부는 LAB-01 노무의 단일 입력원.
