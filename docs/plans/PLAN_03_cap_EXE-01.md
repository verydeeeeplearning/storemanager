# 구현 계획 — PLAN_03 EXE-01 매뉴얼 디지털화 + 사진 인증

**My Shop Manager · Capability 수직 슬라이스 (MVP)**

**Status**: ✅ Impl Complete for EXE-01 core seam + rendered_result PG (0009). Workpaper sink seam is GREEN; real VFS/subagent/async workpaper adapter remains pending. PLAN_37 item-level/multi-photo redesign is a separate follow-up · **Started**: 2026-06-14 · **Last Updated**: 2026-06-28
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(기반), PLAN_02(업로드+Vision·notify)
**SPEC**: §12.2 (EXE-01) · 운영루프 §6.2 · **MVP 1순위**(외부 의존 0, 가치 즉시)

> **2026-10-08 PLAN_70 개정.** 이 문서의 Phase별 체크박스는 착수 시점의 작업 목록입니다. 체크 표시가 구현 상태와 일치하지 않으므로 진척의 기준으로 읽지 않습니다. 구현 상태는 Status 줄과 센서, 코드로 확인합니다. 2026-10-07 PLAN_70 Phase 2에서 지운 코드는 해당 줄에 '제거'로 표시했습니다.

**Required before implementation**
- PLAN_27 Tasks 0-5 contract-green and PLAN_28 authority/readiness contract reflected.
- Any async/outbox/eval/subagent/VFS path in this capability must wait for PLAN_27 Tasks 6-7 contract presence in SPEC/PLAN/ports/tests.
- Production release still waits for PLAN_27 Tasks 0-7 and readiness manifest green.

---

## 0. 개요

### 0.1 Feature Description
직원이 **모바일웹 매직링크**로 마감/청소 등 사진을 업로드 → OKF 매뉴얼 정의(공간×시간 체크리스트) 대비 **이행 판정**(Vision) → 미완료 시 관리자 대시보드 알림 + 직원 링크 → 본사 커스텀 매뉴얼 배포. 운영 루프 Sense→Orient→Decide→Act→Learn의 첫 완결 capability.

**Phase 1 non-goal**: EXE-01은 발주/reorder proposal을 생성하지 않는다. `order_recommend`는 EXE-02 inventory/POS contract 뒤에서만 동작한다.

#### 0.1.1 PLAN_37 피드백 반영 — 사진 인증 재설계 (현장 피드백 2026-06-25)
> 출처: 현장 F&B 슈퍼바이저 피드백([PLAN_37](./PLAN_37_phase1_feedback_amendments.md) §1·결정3). 기존 "체크리스트 완료 후 사진 1회"를 항목 단위로 재설계한다.
- **항목별 사진 플래그**: `ChecklistItem`에 `requires_photo: bool`(기본값 **off** — 점주가 업무 지시 시 항목별 체크박스로 켠다) + `photos: list[ref]` + `status` 추가.
- **판정 규칙**: `requires_photo=True` 항목은 **사진 인증 → 자동 체크**, `False` 항목은 그냥 체크. "지시"와 "인증"이 짝.
- **다중 사진**: 한 항목에 **여러 장 업로드** 허용(홀·화장실·주방 등) — `StoragePort` append-only 다중 키.
- 영향: 도메인 `Manual`/`ChecklistItem` 모델·`judge()` 룰·`evaluate_manual_check` use case·`StoragePort` 계약·E2E(`test_exe01_loop`) 갱신. 단일 사진 제한 해제.
- ⚠️ 팀 확인(공수, 민수): 본 capability는 현재 seam GREEN(✅ Impl Complete) 상태라 재설계는 후속 작업으로 RED→GREEN 재진입한다.

### 0.2 Success Criteria
- [ ] 타임스탬프 무결성: 서버 `captured_at` + `sha256` + append-only (수정 불가 보장) — SPEC §12.2, 진단 §D-3
- [ ] 이행 판정은 기록·검토·롤백 가능(audit 근거) — SPEC §12.2
- [ ] 사진 누락/흐림 → invalid + 재요청
- [ ] 미완료 알림 L3(자동) + 사후 검토, cross-tenant 사진 접근 0
- [ ] 운영 루프 1개 capability에서 닫힘(Learn: 반복 미이행 패턴 → skill 개선 제안) — SPEC §18.1
- [ ] EXE-01에서 `order_recommend`/reorder proposal 생성 0건. 발주 신호는 EXE-02로만 연결.

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `Manual`(공간×시간 체크리스트)·`ManualCheck`(photo·ts·status)·`ChecklistItem` 엔티티, 이행판정 규칙(VO), `ManualPolicy`, **`ManualCheckEvalResult`(frozen dataclass — 구조화 출력 계약)** |
| Application | `EvaluateManualCheck`·`DistributeManual`·`DetectRepeatMiss`(Learn) 유스케이스 (포트 의존) |
| Infrastructure | `manual_checks` repo(RLS), OKF Manual concept, web_upload/Vision/notify 어댑터(PLAN_02), cron 트리거, **workpaper sink seam**(real VFS adapter는 후속) |

**Key**: 판정은 Vision LLM이지만 **결과는 draft/기록**이며 audit·롤백 가능(룰 위반 0 보장 아님 — 사람 검토 L3). 매뉴얼 정의는 OKF(테넌트), 사진 raw는 State Plane(이관 금지, SPEC §7.3).

**PLAN_31 반영 — 구조화 출력 계약** [T3-F5]: subagent → parent 반환은 자유텍스트 금지. `ManualCheckEvalResult` frozen dataclass가 유일한 반환 계약이며 `finalize_projection` 노드가 이것만 소비한다. 필드: `{check_id, status: Literal['PASS','FAIL','INVALID'], confidence: float, checklist_results: list[ItemResult], grader_rounds: int, escalated: bool}`.

**PLAN_31 반영 — 렌더결과 공유상태** [T12-F5]: 대시보드에 렌더된 판정결과는 사장 후속질문 시 agent가 `state_query(entity='rendered_result', run_id=...)` 호출로 재조회 가능해야 한다. `ManualCheckEvalResult`를 `RunStateStore`에 `rendered_result` 키로 persist하는 요건을 Phase 3 GREEN에 포함한다.

---

## 2. Dependencies
- PLAN_01: `StateRepository`·`OKFPort`·`NotifyPort`·audit·RLS
- PLAN_02: `web_upload_fetch`·Vision·`notify_send`
- OKF: `Manual` type, 테넌트 매뉴얼 번들

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit(domain) | 체크리스트 대비 이행판정 규칙, invalid 조건, 상태전이 |
| Integration | 업로드→판정→알림 경로, 무결성(해시·서버시각·append-only), RLS |
| E2E | 매직링크 업로드 → 대시보드 반영 → 미완료 알림 → 사후검토 |
| Security | cross-tenant 사진/판정 접근 차단 |

## 4. Implementation Phases

### Phase 1: 매뉴얼 정의 도메인 + OKF Manual
#### RED
- [ ] `test/unit/exe/test_manual_domain.py`: `Manual`(space×slot×checklist), `ChecklistItem`, 이행판정 규칙(완료/미완료/invalid)
#### GREEN
- [ ] `src/domain/entities/manual.py`·`manual_check.py`, OKF `Manual` concept 로딩(`okf_view`)
#### Quality Gate
- [ ] 단위 통과 ≥90%, 도메인 외부 import 0

### Phase 2: 사진 업로드 수신 + 무결성
#### RED
- [ ] `test/integration/test_manual_capture.py`: 매직링크 업로드 → `manual_checks` insert(tenant_id·store_id), 서버 `captured_at`·`sha256`·append-only, 변경 시도 거부
#### GREEN
- [ ] `src/application/use_cases/receive_manual_photo.py`(web_upload_fetch 사용)
#### Quality Gate
- [ ] 무결성·RLS 테스트 통과(진단 §D-3)

### Phase 3: 이행 판정 (Vision, L3)
#### RED
- [ ] `test/integration/test_manual_eval.py`: 사진+체크리스트 → 판정 status+confidence, 흐림/누락 → invalid, 결과 audit
- [ ] **[PLAN_31 T3-F5]** `test/unit/domain/test_manual_eval_result.py`: `ManualCheckEvalResult` frozen dataclass 계약 — 필드 존재(check_id·status·confidence·checklist_results·grader_rounds·escalated), status Literal 검증, `finalize_projection`이 dict/자유텍스트 입력 시 TypeError 발생
- [ ] **[PLAN_31 T12-F5]** `test/integration/test_rendered_result_state.py`: 판정 완료 후 `state_query(entity='rendered_result', run_id=...)` 호출 시 `ManualCheckEvalResult` 반환 확인(RLS 경계 검증 포함) (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/evaluate_manual_check.py`(`manual_check_eval`, Vision), autonomy L3 게이트(부족 시 강등) (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T3-F5]** `src/domain/entities/manual_check_eval_result.py`: `ManualCheckEvalResult` frozen dataclass 정의. subagent는 이 타입만 반환; `finalize_projection`은 이 타입만 소비(자유텍스트 경로 제거)
- [ ] **[PLAN_31 T12-F5]** `evaluate_manual_check` use case 완료 시점에 `RunStateStore`에 `rendered_result` 키로 `ManualCheckEvalResult` persist — 사장 후속질문 시 agent 재조회 경로 확보 (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T3-F7]** Vision 판정결과를 workpaper sink seam으로 전달: `{run_id, tenant_id, store_id, check_id, eval_result: ManualCheckEvalResult, captured_at}`. Real VFS row/OKF proposal adapter는 후속.
#### Quality Gate
- [ ] 판정 기록·검토·롤백 가능, 오판 재요청 경로
- [ ] **[PLAN_31 T3-F5]** `ManualCheckEvalResult`만 subagent 반환 타입으로 사용됨(자유텍스트 반환 경로 0건) — `grep -r "return.*str" src/` 에서 판정 관련 0건
- [ ] **[PLAN_31 T3-F7]** workpaper sink 호출 확인. Real VFS persist(row 존재, `run_id`·`tenant_id` NOT NULL)는 후속.
- [ ] **[PLAN_31 T12-F5]** `state_query(entity='rendered_result', ...)` 경로 테스트 통과, cross-tenant 조회 시 0건 반환 (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)

### Phase 4: Verification Loop (grader 노드) + 미완료 알림 + 매뉴얼 배포

> **PLAN_31 반영 — Verification Loop (Loop 2)** [T2-F3]: `finalize_projection` 이전에 grader 노드 삽입. Vision confidence 임계 미달 시 재투입(≤N회) 또는 L3 human 에스컬레이션을 **프롬프트가 아닌 코드/조건부 엣지로 강제**. "prompt로 품질 보장" 대신 "graph 구조로 품질 보장"(CH-02/23 RubricMiddleware 패턴).

#### RED
- [ ] `test/integration/test_manual_notify.py`: 마감 cron + 미수신 → 관리자 대시보드 알림 + 직원 모바일웹 링크(notify_send), opt-out (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] `test/integration/test_manual_distribute.py`: 본사 커스텀 매뉴얼 버전 배포(L2) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T2-F3]** `test/integration/test_grader_loop.py`: (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - confidence ≥ 임계(기본 0.75) → grader pass → `finalize_projection` 직행
  - confidence < 임계, 재투입 횟수 < N → grader 재투입(최대 N회)
  - confidence < 임계, 재투입 횟수 = N → L3 human 에스컬레이션(`escalated=True`, notify L3)
  - 프롬프트 수정 없이 graph 조건부 엣지 분기만으로 동작 검증
#### GREEN
- [ ] `src/application/use_cases/notify_missing.py`·`distribute_manual.py` (`notify_missing.py`, `distribute_manual.py` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T2-F3]** `src/infrastructure/graph/nodes/grader_node.py`: confidence 임계 비교 → `PASS` / `RETRY` / `ESCALATE` 반환. graph에 조건부 엣지 추가: `grader_node → finalize_projection`(PASS) / `grader_node → evaluate_manual_check`(RETRY, counter ≤ N) / `grader_node → l3_escalate`(ESCALATE). 상수 `GRADER_CONFIDENCE_THRESHOLD`·`GRADER_MAX_ROUNDS` config화. (2026-10-08 확인: 이 경로의 grader_node.py는 만든 적이 없습니다. 채점 재시도 루프는 grade_manual_check.py와 grader.py로 구현했다가 PLAN_70 Phase 2에서 제거했고, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 알림 경로·배포 버전관리 통과 ([Phase 2: 카카오 알림톡])
- [ ] **[PLAN_31 T2-F3]** grader 미달 시 재투입/에스컬레이션 동작 검증:
  - [ ] confidence 임계 미달 + rounds < N → 재투입 엣지 실행(프롬프트 변경 0)
  - [ ] rounds = N → `ManualCheckEvalResult.escalated=True` + L3 notify 발송
  - [ ] 재투입 횟수가 N 초과하지 않음(무한루프 방어)
  - [ ] grader 로직이 graph 조건부 엣지에만 존재(프롬프트 내 "if confidence..." 표현 0건)

### Phase 5: Learn 루프 + E2E + Telemetry
#### RED
- [ ] `test/e2e/test_exe01_loop.py`: 업로드→판정→알림→사후검토 전체, 반복 미이행 → "사전 알림 30분 전" skill 개선 **제안**(propose, admin 승인) — SPEC §6.2 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T12-F9]** `test/unit/test_exe01_telemetry.py`: `manual_check.evaluated` 이벤트 스키마 검증 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 필수 필드: `event='manual_check.evaluated'`, `run_id`, `tenant_id`, `status: Literal['PASS','FAIL','INVALID']`, `confidence: float`, `is_repeat_miss: bool`
  - 필드 누락 시 `ValueError` / 타입 불일치 시 `TypeError`
  - `is_repeat_miss=True` 인 경우 `detect_repeat_miss` use case 호출 확인 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
#### GREEN
- [ ] `src/application/use_cases/detect_repeat_miss.py`(telemetry → propose_skill) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] **[PLAN_31 T12-F9]** `src/domain/events/manual_check_evaluated.py`: telemetry 이벤트 frozen dataclass 정의 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  ```
  @dataclass(frozen=True)
  class ManualCheckEvaluatedEvent:
      event: Literal['manual_check.evaluated']
      run_id: str
      tenant_id: str
      status: Literal['PASS', 'FAIL', 'INVALID']
      confidence: float
      is_repeat_miss: bool
  ```
  `evaluate_manual_check` use case 완료 시 emit — `ObservabilityEnvelope`에 바인딩(PLAN_31 §2.4). (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
#### Quality Gate
- [ ] 운영 루프 닫힘(SPEC §18.1), 개선은 propose→approve(직접 쓰기 금지, 진단 §E-6)
- [ ] **[PLAN_31 T12-F9]** telemetry 이벤트 스키마 준수:
  - [ ] 5개 필드 모두 NOT NULL, status 3종 Literal 외 값 거부
  - [ ] `is_repeat_miss=True` → `detect_repeat_miss` 호출 연결 확인 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - [ ] 이벤트가 `ObservabilityEnvelope`와 동일 trace에 기록됨(run_id 결박)

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| Vision 오판 | 중 | 중 | confidence 임계·invalid 재요청·L3 사람검토 / **[PLAN_31 T2-F3] grader 노드가 코드 조건부 엣지로 재투입(≤N) 또는 에스컬레이션 강제 — 프롬프트 의존 0** |
| grader 무한루프 | 저 | 높음 | **[PLAN_31 T2-F3]** `GRADER_MAX_ROUNDS` config 상수 + counter 검사로 N 초과 차단; 초과 시 `ESCALATE` 강제 |
| subagent 자유텍스트 반환 | 저 | 중 | **[PLAN_31 T3-F5]** `ManualCheckEvalResult` frozen dataclass만 허용; `finalize_projection`이 dict/str 수신 시 TypeError |
| 판정결과 audit 누락 | 저 | 높음 | **[PLAN_31 T3-F7]** WorkpaperSink seam으로 audit payload 전달; real VFS row/OKF proposal adapter는 후속 |
| 사진 무결성 위변조 | 저 | 높음 | 서버시각+sha256+append-only |
| 직원 미설치(접근성) | 중 | 중 | 매직링크(앱 0) — 채널 결정으로 해소 |

Rollback: 판정 자동화 비활성 → 사람 수동 체크(L1)로 강등, 알림은 대시보드 표시만.

## 6. Progress Tracking
- P1 도메인:**✅** (Manual·judge) P2 캡처:**✅** (manual_checks append-only) P3 판정:**✅** (ManualCheckEvalResult·rendered_result·workpaper sink seam) P4 알림/배포:**✅** (grader·notify·distribute) P5 Learn/E2E:**✅** (telemetry·detect_repeat_miss·e2e loop) · **Overall ✅ core seam GREEN** (real VFS adapter는 후속)
  - **2026-10-08 PLAN_70 개정.** P5 Learn/E2E 구간의 `detect_repeat_miss`, telemetry 이벤트(`manual_check_evaluated`), e2e 루프 시험(`test/e2e/test_exe01_loop.py`)은 PLAN_70 Phase 2(C4)에서 제거했습니다. 위 표시는 제거 전 상태입니다.
- **[2026-06-25] 실 PG 판정결과 공유상태 배선**: `migration 0009_exe01_rendered.sql`(rendered_results, RLS tenant_isolation) + `PostgresRenderedResultStore`(jsonb↔ManualCheckEvalResult 가역 매핑) + `test/integration/test_exe01_real_repo.py`(evaluate→persist→state_query 재조회·멱등 upsert·cross-tenant 격리 GREEN). T12-F5 실 어댑터 충족. (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- 잔여(비-blocking): real VFS/subagent/async adapter pending. 현재 WorkpaperSink seam/구조화 계약은 GREEN. 실 Vision provider·Supabase Storage는 composition root. EXE-01 사진 재설계(항목별·다중)는 PLAN_37 §1 후속.

## 7. Notes
- MVP 1순위 — 외부 API 의존 0(자체 업로드+Vision), PMF 즉시 체감.
- 사진=State Plane, 매뉴얼정의=OKF 경계 유지.
- **[2026-06-19] EXE-01 전 Phase 구현 완료(첫 capability 수직 슬라이스).** 19 신규 테스트 GREEN(161→180), ruff/mypy(63 files) 0·도메인 외부 import 0·application→infra import 0.
  - 구현: domain(Manual·judge·CheckStatus·ManualCheckEvalResult·grader·ManualCheckEvaluatedEvent), application use_cases(receive_manual_photo·evaluate_manual_check·grade_manual_check·notify_missing·distribute_manual·detect_repeat_miss + finalize_projection·state_query·emit), migration 0004(manual_checks append-only). (이 중 `grader`·`ManualCheckEvaluatedEvent`·`grade_manual_check`·`notify_missing`·`detect_repeat_miss`·`distribute_manual` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) (PLAN_70 Phase 3에서 `evaluate_manual_check`·`finalize_projection`·`state_query` 도 제거, 필요하면 git 이력에서 복원)
  - **결정 — Vision 경계 추상화**: `VisionJudgment`를 domain으로 이동 + `VisionEvaluator` 포트 도입 → evaluate use case가 infra(VisionDriver)가 아니라 포트에 의존(Clean Arch). 이행 status는 도메인 `judge()`가 결정적으로 정하고 Vision은 confidence/photo유효성만 제공(오판과 룰 분리). (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
  - **결정 — grader는 코드 강제(T2-F3)**: confidence 임계 → PASS/RETRY/ESCALATE를 `grade()` 순수함수 + `run_grader_loop`로 구현. 프롬프트 의존 0, `GRADER_MAX_ROUNDS`로 무한루프 구조 방어. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - **결정 — 구조화 출력(T3-F5)**: 판정 반환은 `ManualCheckEvalResult`뿐, `finalize_projection`이 dict/str 수신 시 TypeError. rendered_result(T12-F5)·workpaper(T3-F7)·telemetry(T12-F9)는 seam(포트/sink)으로 검증.
  - **연기(비-blocking)**: real VFS/subagent/async adapter, 실 Vision provider·Supabase Storage·cron 트리거는 후속/composition root. 본 슬라이스는 그 경계를 seam으로 검증.
  - **Learn 안전(진단 §E-6)**: 반복 미이행 → skill 개선은 **propose→admin 승인**만, 직접 쓰기 0.

### PLAN_31 흡수 요약 (2026-06-19)
5개 항목을 외과적으로 흡수. 기존 Phase 번호·구조 변경 없음.

| finding | 흡수 위치 | 핵심 변경 |
|---|---|---|
| T2-F3 Verification Loop | Phase 4 RED/GREEN/QG | grader 노드(조건부 엣지) `finalize_projection` 이전 삽입 — confidence 미달 시 재투입(≤N) or L3 에스컬레이션, 코드 강제 |
| T3-F5 구조화 출력 | §1 Architecture + Phase 3 RED/GREEN/QG | `ManualCheckEvalResult` frozen dataclass 계약; 자유텍스트 반환 경로 제거 |
| T3-F7 workpaper seam | Phase 3 GREEN/QG | Vision 판정결과를 WorkpaperSink seam으로 전달 → audit payload → future VFS/OKF proposal 경로 |
| T12-F5 렌더결과 공유상태 | §1 Architecture + Phase 3 RED/GREEN/QG | `state_query(entity='rendered_result', run_id=...)` 경로 — 사장 후속질문 시 agent 재조회 | (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
| T12-F9 telemetry 스키마 | Phase 5 RED/GREEN/QG | `ManualCheckEvaluatedEvent` frozen dataclass `{event, run_id, tenant_id, status, confidence, is_repeat_miss}` |

---
*내 가게 매니저 · PLAN_03 EXE-01 · 2026-06-14*
