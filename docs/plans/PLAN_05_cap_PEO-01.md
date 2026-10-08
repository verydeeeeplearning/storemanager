# 구현 계획 — PLAN_05 PEO-01 AI 스케줄러

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: Accepted · **Impl Complete (전 Phase GREEN, seam)** + 실 PG staff/shifts 배선(0010, 2026-06-25) · **Started**: 2026-06-14 · **Last Updated**: 2026-06-25
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반·룰), PLAN_02(notify)
**SPEC**: §8.2 (PEO-01) · **MVP**(페인포인트 1위 인력관리) · C2 확정: 포함

> **2026-10-08 PLAN_70 개정.** 이 문서의 Phase별 체크박스는 착수 시점의 작업 목록입니다. 체크 표시가 구현 상태와 일치하지 않으므로 진척의 기준으로 읽지 않습니다. 구현 상태는 Status 줄과 센서, 코드로 확인합니다. 2026-10-07 PLAN_70 Phase 2에서 지운 코드는 해당 줄에 '제거'로 표시했습니다.

**Required before implementation**
- PLAN_27 Tasks 0-5 contract-green and PLAN_28 authority/readiness contract reflected.
- Any async/outbox/eval/subagent/VFS path in this capability must wait for PLAN_27 Tasks 6-7 contract presence in SPEC/PLAN/ports/tests.
- Production release still waits for PLAN_27 Tasks 0-7 and readiness manifest green.

> **범위 경계**: 본 문서는 **스케줄 생성 + 근로기준법 *제약 체크*** 까지. 정확한 급여·4대보험 *계산*(PEO-02)은 MVP 제외(별도). 제약 룰도 PLAN_01의 룰엔진 2-레이어(코드+한도테이블 / 법제처 근거) 원칙을 따른다(리서치 §10.3).
>
> **회의 반영(2026-06-17)** — 추적: [PLAN_24](./PLAN_24_meeting_20260617.md) §3 D5·D6:
> - **현장제약 수용(CSF 3)**: AI 제안 스케줄을 현장에서 그대로 실행 못함(직원 생계상 더 많은 시간 요구). → 기본 자율성은 **의견 제공(L1)**, 확정은 사람(L2). **직원별 가중치·선호도를 입력받아 생성 알고리즘을 동적 조정**.
> - **직원 정보(CSF 2, 개인정보보호법)**: **고용된 직원만**, **본인 동의 후** 등록. **제3자(지원자) 정보를 사장이 임의 입력 금지**.

---

## 0. 개요

### 0.1 Feature Description
직원 가용시간·피크타임·매장 규칙(OKF)을 입력받아 **근로기준법 제약(주52h·휴게·연속근무·야간)을 충족하는 스케줄 draft 생성** → 충돌 자동 감지 → 1-click 확정(L2) → 직원 모바일웹 공유. 인력 부족 시 대체 인력 추천 + 미충족 슬롯 명시.

### 0.2 Success Criteria
- [x] 생성 스케줄 **근로기준법 위반 0건** (`MUST`, 제약 룰엔진 결정적) — SPEC §8.2
- [x] 충돌(중복 배정·휴게 미준수) 자동 감지·경고
- [x] 확정 전 사람 승인 필수(**기본 L1 의견제공**, 확정 L2), cross-tenant 스케줄 누출 0
- [x] **직원별 가중치·선호도 입력 → 생성 알고리즘 동적 조정**(현장제약 수용) — 회의 D5
- [x] **직원 본인 동의 등록 + 제3자 임의 입력 차단**(개인정보보호법) — 회의 D6
- [x] 인력 부족 시 미충족 슬롯 명시 + 대체 추천
- [x] 제약 위반 시 LLM 추정으로 대체 금지(룰엔진 실패 → 사람 입력 요청) — SPEC §14.2

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `Shift`·`Availability`·`StaffPreference`(가중치·선호도)·`StaffingDemand` 엔티티, **근로기준법 제약 규칙(결정적)**: 주52h·휴게·연속근무·야간 (코드+한도 테이블 `effective_from`) |
| Application | `GenerateSchedule`(가중치 반영)·`DetectConflict`·`SuggestSubstitute` 유스케이스 |
| Infrastructure | `shifts` repo(RLS), OKF 매장규칙, POS(피크, Phase 2)/USER-INPUT, notify, 법제처→OKF RuleReference(근거) |

**Key**: 제약 체크는 **결정적 코드**(LLM 아님), 한도·요율은 테이블 버전관리, 근로기준법 조문은 OKF RuleReference(근거·면책). 스케줄 *생성*은 제약 만족 탐색(최적화/휴리스틱) + 사람 확정.

---

## 2. Dependencies
- PLAN_01: `StateRepository`·RLS·autonomy(L2 상한 L3)·룰엔진 2-레이어 기반
- PLAN_02: `notify_send`(모바일웹), POS(Phase 2)
- OKF: 매장 운영 규칙, RuleReference(근로기준법)
- 한도 데이터: 주52h·휴게(4h/30분,8h/1h)·연속근무 — RULE-DATA 테이블(고시/법령 기준)

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit(domain) | 제약 규칙(주52h·휴게·연속·야간), 충돌 감지, 미충족 슬롯 (케이스 표) |
| Integration | 입력→생성→확정→공유, RLS, 룰엔진 실패 시 사람 요청 |
| Security | cross-tenant·권한(확정은 store_mgr+) |

## 4. Implementation Phases

### Phase 1: 스케줄 도메인 + 근로기준법 제약 룰
#### RED
- [ ] `test/unit/peo/test_labor_constraints.py`: 주52h 초과·휴게 미준수·연속근무·야간 위반 케이스 표 전수, 위반 0 보장
- [ ] `test/unit/peo/test_conflict.py`: 중복 배정·휴게 미준수 충돌 감지
#### GREEN
- [ ] `src/domain/entities/shift.py`, `src/domain/services/labor_constraints.py`(결정적), 한도 테이블(`effective_from`)
#### Quality Gate
- [ ] 단위 ≥90%, 위반 0건, 도메인 외부 import 0, 한도 테이블 버전관리
- [ ] **[PLAN_31 T5-F2 반영] interpreter-skill 캡슐화 정적검증**: 근로기준법 제약 체크 로직이 `src/domain/services/labor_constraints.py` 단일 모듈에 캡슐화되고 우회 호출 경로가 없는지 정적검증. 검증 방법: `grep -r "labor_constraints" src/` 출력이 `labor_constraints.py` 자신과 `generate_schedule.py`(호출처) 두 파일에만 한정되는지 확인 + `import graph`(예: `pydeps` 또는 `mypy --show-column-numbers`) 로 도메인 서비스가 infrastructure 레이어를 역방향 import하지 않음을 확인. 제약 실패 시 LLM 추정 대체 금지(사람 입력 요청) 원칙도 이 게이트에서 재확인 — 테스트 `test_labor_constraints.py`에 "입력 불충분 → `InsufficientInputError` raise, LLM fallback 경로 없음" 케이스 포함 필수.

### Phase 2: 입력 수집 (가용시간 + 가중치·선호도 + 동의)
#### RED
- [ ] `test/integration/test_schedule_input.py`: 가용시간(USER-INPUT)·**직원별 가중치·선호도**·피크(POS/입력)·매장규칙(OKF) 수집, 결측 시 degrade
- [ ] `test/security/test_staff_consent.py`: **고용 직원만·본인 동의 플래그 필수** 등록, **제3자/미동의 입력 거부**(개인정보보호법) — 회의 D6
#### GREEN
- [ ] `src/application/use_cases/collect_scheduling_input.py`(가중치·선호도 포함), `register_staff.py`(동의 게이트) (2026-10-07 PLAN_70에서 `register_staff.py` 제거: 직원 등록과 동의 게이트는 `api/invitations.py` 와 도메인 `StaffRegistration` 이 소유한다)
#### Quality Gate
- [ ] 입력 수집·결측 처리 통과, **미동의/제3자 등록 거부 검증**

### Phase 3: 스케줄 생성 (제약 충족, 기본 L1 의견제공 → L2 확정)
#### RED
- [ ] `test/integration/test_generate_schedule.py`: 제약 충족 `Shift[]` draft, **직원별 가중치·선호도 반영(동적 조정)**, 인력부족 시 미충족 슬롯 명시, 룰엔진 입력 부족 시 사람 요청(LLM 추정 금지)
#### GREEN
- [ ] `src/application/use_cases/generate_schedule.py`(`schedule_draft_generate`, **기본 autonomy L1/R2 의견제공**, 가중치 반영 휴리스틱), 대체 인력 추천
#### Quality Gate
- [ ] 위반 0·충돌 경고·미충족 명시, 가중치 반영 확인, 룰엔진 실패 fallback(SPEC §14.2)

### Phase 4: 확정 + 공유
#### RED
- [ ] `test/integration/test_confirm_schedule.py`: `schedule_confirm` 1-click 확정(L2/R3, store_mgr+ approval) → `notify_send` outbox notify 직원 모바일웹, audit
#### GREEN
- [ ] `src/application/use_cases/confirm_schedule.py`(`schedule_confirm`, Shift commit + outbox notify)
#### Quality Gate
- [ ] 확정 전 사람 승인 강제, 권한·audit·cross-tenant 통과 ([Phase 2: 카카오 발송])

### Phase 5: Learn + E2E
#### RED
- [ ] `test/e2e/test_peo01_loop.py`: 입력→생성→확정→공유, telemetry(작성시간 절감) → 규칙 개선 propose (2026-10-07 PLAN_70에서 telemetry 와 규칙 개선 propose 단계 제거)
#### GREEN
- [ ] `src/application/use_cases/improve_scheduling.py`(propose→approve) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 운영 루프 닫힘, 개선 propose→approve
- [ ] **[PLAN_31 T8-F7 반영] PEO-01 per-capability eval rubric override**: 공통 6항목 rubric에 `rule_constraint_satisfied` 차원을 PEO-01 전용 override로 추가. 근로기준법 위반 = **즉시 FAIL**(점수 산술 평균 불가, 단락 실패). `EvalRubricRegistry.rubric_overrides['peo_01']['rule_constraint_satisfied']` 항목을 `cheap_grader`(code-based, target-state CI 머지 차단; 현재 차단 여부는 TESTING.md §2.4)로 분류. 점수는 binary(PASS/FAIL) — 연속값 사용 금지. 이 차원이 FAIL이면 나머지 항목 점수와 무관하게 해당 eval run은 실패 처리.
- [ ] **[PLAN_31 T12-F9 반영] Phase 5 telemetry 최소 필드 스키마**: `test/e2e/test_peo01_loop.py`의 telemetry 검증은 아래 최소 필드 스키마를 단언(assert)해야 함 (2026-10-07 PLAN_70에서 해당 검증 제거):
  ```
  # 스케줄 작성시간 절감 이벤트
  {
    "event_type": "schedule_draft_generated",   # 필수
    "tenant_id": str,                            # 필수, RLS 귀속
    "run_id": str,                               # 필수, trace 결박
    "policy_snapshot_hash": str,                 # 필수, 재현 보장
    "draft_generation_ms": int,                  # 작성시간(ms) 절감 측정 기준
    "constraint_violations_found": int,          # 0 이어야 pass
    "staff_preference_weight_applied": bool,     # 가중치 반영 여부
  }

  # 규칙 개선 propose 이벤트
  {
    "event_type": "rule_improvement_proposed",   # 필수
    "tenant_id": str,                            # 필수
    "run_id": str,                               # 필수
    "policy_snapshot_hash": str,                 # 필수
    "proposed_rule_ref": str,                    # 개선 대상 규칙 ID
    "approval_required": True,                   # propose-only; LLM 자동 commit 금지
  }
  ```
  누락 필드가 있으면 telemetry 테스트 FAIL. `run_id`·`tenant_id`·`policy_snapshot_hash` 3필드는 NOT NULL 계약.

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 근로기준법 위반 산출 | 저 | 높음 | 결정적 제약 룰+케이스 표 전수, 위반 0 게이트 |
| 한도·법 개정 누락 | 중 | 높음 | 한도 테이블 effective_from·담당자 갱신 |
| POS 부재로 피크 저품질 | 중 | 중 | USER-INPUT fallback, 품질 score 게이트 |

Rollback: 자동 생성 비활성 → 수동 스케줄 입력 + 제약 체크만(L1).

## 6. Progress Tracking
- P1 제약룰:100% P2 입력:100% P3 생성:100% P4 확정:100% P5 Learn/E2E:100% · **Overall 100% (seam GREEN)**
  - **2026-10-08 PLAN_70 개정.** P5 Learn 구간의 스케줄 개선 use case(`improve_scheduling`)는 PLAN_70 Phase 2(C3)에서 제거했습니다. 위 비율은 제거 전 상태입니다.

구현 산출물(seam — fake adapter 검증, 실 어댑터는 composition root):
- 도메인: `src/domain/entities/shift.py`(Shift·StaffProfile·Availability·StaffPreference·StaffingDemand·StaffRegistration·제약/충돌 VO) · `src/domain/services/labor_constraints.py`(결정적 룰엔진, 단일 캡슐화) · `src/domain/errors`(InsufficientInputError·ConsentRequired·ThirdPartyDataRejected)
- use case: `register_staff`·`collect_scheduling_input`·`generate_schedule`·`confirm_schedule`·`improve_scheduling` (`register_staff`·`improve_scheduling` 은 2026-10-07 PLAN_70 Phase 2에서 제거)
- 테스트(50): `test/unit/peo/test_{labor_constraints,conflict}.py` · `test/integration/test_{schedule_input,generate_schedule,confirm_schedule}.py` · `test/security/test_staff_consent.py` · `test/e2e/test_peo01_loop.py`

## 7. Notes
- 제약 *체크*(MVP)와 급여 *계산*(PEO-02, 후속) 경계 명확.
- 제약 룰도 2-레이어: 코드+한도테이블 / 법제처 근거.
- 회의 반영(2026-06-17): 효율(AI 최적해) vs 현장(생계상 더 많은 시간 요구)의 gap을 **가중치·선호도 + L1 의견제공**으로 흡수. 직원 동의·제3자 금지는 PLAN_06 PII 매트릭스와 정합.
- **적대적 검증(2026-06-24, 4렌즈 워크플로)에서 거짓 0(위반 누락) 4건 발견·수정**: ① 주52h/연소자 주35h가 ISO 월요일주에 고정 → **임의 연속 7일 슬라이딩 윈도우**(주 정의 무가정, zero false-negative)로 교체; ② 자정 넘는 교대 실근로를 **점유 캘린더 날짜별 분해**(`_worked_by_date`)로 올바른 날·주 귀속; ③ `generate_schedule` 중복배정 미검출 → 채택 시 시간겹침 가드 + `detect_conflicts` 결선(draft.conflicts) + confirm 게이트 추가; ④ 연속근무(주휴일)가 시작일만 세던 것 → 점유 전 날짜 union. 회귀 RED 추가(주경계 66h·overnight 연속·중복배정·연소자 주한도 격리).
- **[2026-06-25] 실 PG 배선**: `migration 0010_peo01_staff.sql`(staff 테이블 RLS·UNIQUE(tenant_id,staff_id) + shifts 컬럼 보강 staff_id/break_minutes/status + audit_log.ts DEFAULT) + `confirm_schedule` store_id 필수화 + audit_log 컬럼 정합. 신규 `test/integration/test_peo01_real_repo.py`(register_staff·confirm→shifts/audit 영속, 복합 FK·RLS GREEN).
- 잔여(비-blocking): POS 피크 연동(Phase 2), 카카오 발송(R3, Phase 2)은 composition root.

---
*내 가게 매니저 · PLAN_05 PEO-01 · 2026-06-14*
