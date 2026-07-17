# PLAN_40C — F01~F04 일상 운영·직원 기능 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — PLAN_23/03/37/05/35/36에 흡수 |
| 대상 | F01 통합 브리핑, F02 오픈·마감, F03 근무표·결원, F04 출퇴근·급여 준비 |
| 공통 계약 | `PLAN_40A_shared_runtime_architecture.md`, `PLAN_40B_product_surface_data_api.md` |
| 중요 경계 | 직원 메시지·근무 공유는 R3/A1, 근태 정정·급여·노무는 R4/A2 |

## 0. 구현 원칙

- F01은 신규 capability가 아니라 기존 결과를 묶는 cross-cutting read/control slice다.
- F02는 EXE-01, F03은 PEO-01, F04는 PEO-02+LAB-01의 기존 도메인과 runtime을 확장한다.
- 직원에게 영향을 주는 행동은 점주 편의만으로 자동화하지 않는다.
- 정상 상태는 점주 알림을 만들지 않고 briefing으로 접는다.
- 직원의 미응답·지각·사진 미제출은 징계나 책임 판단으로 자동 연결하지 않는다.
- 계산·제약·시간 비교는 deterministic code가 소유한다.

---

# 1. F01 — 통합 예외 브리핑·위임 정책

## 1.1 사용자 완료 계약

점주는 매장별 기능을 순회하지 않고 한 화면에서 다음만 처리한다.

- 오늘 본인이 내려야 하는 결정
- Agent가 진행 중이며 기다려도 되는 업무
- 중단·takeover가 필요한 실패
- 정상적으로 끝난 업무의 짧은 요약

F01의 완료는 “알림을 많이 보여줌”이 아니다. 사용자가 같은 사실을 여러 화면에서 확인하지 않고,
지금 처리할 action이 0개 또는 명확한 소수로 줄어든 상태다.

## 1.2 기존 자산과 소유권

| 범위 | 기존 자산 | 계획 |
|---|---|---|
| run 상태 | `graph_runs`, `src/infrastructure/api/agent_runs.py` | technical state를 user case state로 projection |
| 승인 | `approval_requests`, `/v1/approvals`, `product_approvals.py` | 단일 결정함 권위 유지 |
| 실행 | `outbox`, `driver_calls`, runtime trace | receipt/실패/재시도 timeline input |
| dashboard | `src/infrastructure/api/dashboard.py` | 초기 집계 재사용, user attention 기준으로 확장 |
| automation | `automation_registry`, `automation_inbox`, API | 예정 감지와 review item input |
| tenant policy | `/v1/control/tenant-policy`, `tenant_policies` | server policy source 유지 |
| web | `/owner`, `/hq`, `/ops`, `/approvals` | briefing과 policy drawer 추가 |

Owning PLAN은 PLAN_23 presentation, PLAN_07/33 automation, PLAN_08 tenant policy, PLAN_27/39
runtime이다. F01용 별도 Agent graph를 만들지 않는다.

## 1.3 입력과 감지

F01 projector가 소비할 event:

```text
capability_observation_created
case_attention_changed
run_started / run_waiting_approval / run_failed / run_completed
approval_created / approved / rejected / expired / cancelled
outbox_queued / dispatched / dead_letter / outcome_unknown
external_receipt_received
automation_review_created
source_became_stale / source_recovered
user_takeover / case_reopened
```

각 event는 tenant/store scope와 stable ref를 가져야 한다. 동일 run의 여러 technical event를 그대로
사용자 item으로 만들지 않고 case 하나에 접는다.

## 1.4 우선순위 계산

정렬은 deterministic `AttentionPolicy`가 소유한다.

```text
priority inputs
  severity policy
  user decision required 여부
  deadline proximity
  impact scope: people / money / privacy / safety / operation
  blocked downstream count
  current owner
  source freshness
  previous reminder count
```

하드 규칙:

- safety/privacy/employee-rights/R4는 모델 점수로 낮출 수 없다.
- deadline이 없는 low-risk normal item은 즉시 알림 대상이 아니다.
- 같은 root cause와 required action이면 하나로 그룹화한다.
- 사용자가 이미 보류한 item은 정책상 다음 reminder 전까지 재노출하지 않는다.
- stale source에서 나온 action proposal은 결정함보다 `데이터 확인 필요`로 우선 전환한다.

모델은 “왜 중요한지” 문장 초안을 만들 수 있지만 순위·severity·deadline을 정하지 않는다.

## 1.5 상태 projection

| source 상태 | 사용자 섹션 | 문구 원칙 |
|---|---|---|
| 정상 완료 | 문제 없이 끝남 | 개별 카드 없이 count·주요 결과 |
| 진행 중, 사용자 action 없음 | Agent가 진행 중 | 다음 확인 시각 표시 |
| pending approval | 지금 결정할 것 | 승인 범위·미응답 안전 동작 |
| input missing | 지금 결정할 것 또는 진행 중 | 묶음 질문 하나 |
| retrying | 진행 중 | 마지막 성공 단계와 retry 시각 |
| dead-letter/outcome unknown | 직접 확인 필요 | 자동 재실행 중지와 takeover |
| policy blocked | 직접 확인 필요 | 어떤 방침이 막았는지 |

## 1.6 Delegation policy UX

사용자가 설정할 수 있는 것:

- morning/closing/weekly briefing 시각
- normal 결과 접기 여부
- attention threshold와 reminder cadence
- A0 내부 처리 허용 범위
- 질문 묶음 최대 대기 시간
- 매장·기능별 escalation chain
- 비용·빈도·대상 cap 안의 **preview 생성 범위**

사용자가 설정할 수 없는 것:

- R3/R4 approval 제거
- 직원 권리·개인정보 목적 제한 완화
- 법적/노무 전문가 gate 우회
- connector credential scope 확대
- cross-tenant visibility

정책 저장 시 `before/after`, 적용 시각, 영향받는 automation, pending run 처리 방식을 보여준다.

## 1.7 API와 UI

공통 manager API 외 F01 응답은 다음을 포함한다.

```text
GET /v1/manager/briefings/today
  decisions[]
  in_progress[]
  normal_summary
  connection_warnings[]
  next_briefing_at
```

Web:

- `/owner`, `/hq`: `BriefingBoard`
- `/approvals`: product proposal과 runtime approval badge 분리
- `/policies`: version/diff/effective-at
- `/cases/{id}`: timeline/evidence/stop/takeover

## 1.8 실패·복구

| 실패 | 동작 |
|---|---|
| projection lag | as-of 시각과 updating 표시, stale mutation 차단 |
| 같은 예외 중복 | source fingerprint로 merge, event는 보존 |
| 잘못 merge | 사용자가 분리; correlation rule 개선 후보 |
| approval 후 UI timeout | 완료 단정 금지, approval/read model 재조회 |
| outbox outcome unknown | 재발송 금지, direct takeover card |
| 정책 version conflict | 409와 최신 diff, 사용자 변경 재적용 |
| source stale | 해당 source 기반 proposal 실행 차단 |

## 1.9 구현 단계

### F01-P1 — 기존 데이터 read-only 통합

- dashboard가 이미 읽는 run/approval/outbox/automation/store metrics를 `BriefingItemDTO`로 projection
- DB write 없이 owner/hq에 decisions/in-progress/normal summary 표시
- 실제 없는 capability item은 fixture로 섞지 않음

RED:

- `test/integration/test_briefing_projection_pg.py`
- `e2e/tests/owner-briefing.spec.ts`

수용:

- pending approval 1건이 카드 1개로 보임
- run+outbox technical event가 중복 카드가 아님
- 정상 20건이 알림 20개가 아닌 summary 1개

### F01-P2 — ManagerCase와 timeline

- common case/event persistence
- run/approval/outbox link
- case detail/evidence/timeline
- reopen/outcome unknown

### F01-P3 — 위임 정책

- versioned policy, diff, effective-at
- policy compiler→frozen `PolicySnapshot`
- old run은 original snapshot 유지
- 일반 policy version 변경은 old run 유지; 권한·동의·kill-switch safety revocation만 pending approval 만료

### F01-P4 — stop/takeover와 briefing cadence

- scheduler worker hosted wiring
- stop/cancel/takeover CAS
- digest/push delivery
- multi-store HQ grouping

## 1.10 테스트와 지표

대표 기존 회귀:

- `test/integration/test_dashboard_api_pg.py`
- `test/integration/test_product_approval_bridge.py`
- `test/integration/test_automation_registry_api_pg.py`
- runtime state/approval/outbox security tests

신규 지표:

- daily monitoring touches per owner
- decisions shown / actual decisions required precision
- duplicate cards per root cause
- normal events suppressed ratio
- median decision time
- stale-card action attempt
- takeover/reopen/false-positive rate
- briefing open 없이도 정상 운영된 날 비율

## 1.11 F01 DoD

- [ ] 사용자가 기능별 화면을 열지 않아도 오늘 책임을 파악한다.
- [ ] 정상 결과는 summary, 예외만 card다.
- [ ] 결정 card마다 근거·범위·미응답 동작이 있다.
- [ ] stop/takeover와 actual execution status가 있다.
- [ ] policy 변경이 pending payload를 조용히 바꾸지 않는다.
- [ ] 신규 capability/runtime을 만들지 않고 기존 source를 projection한다.

---

# 2. F02 — 오픈·마감 운영관제

## 2.1 사용자 완료 계약

점주는 오픈·마감 체크리스트를 직접 독촉하지 않는다. Agent는 예정 세션을 열고 담당자에게 해야 할
일과 증빙 기준을 전달하며, 완료·누락·불확실을 정리한다. 정상 마감은 briefing 한 줄로 끝나고,
점주는 영업·안전·금전 영향이 있는 예외만 본다.

MVP가 보장하지 않는 것:

- Agent가 물리적 안전 상태를 확정하지 않는다.
- 직원 메시지를 승인 없이 외부 채널로 보내지 않는다.
- 사진 판정만으로 폐기·수리·폐점 결정을 하지 않는다.

## 2.2 기존 자산

| 기존 | 재사용 |
|---|---|
| EXE-01 manual check·photo·grading·repeat miss | item 결과와 exception signal |
| `receive_manual_photo.py`, `grade_manual_check.py`, `evaluate_manual_check.py` | 증빙 ingest·판정 |
| `RenderedResultStore`, Postgres rendered result | 점주용 결과 reference |
| Vision gateway·image sanitizer·StoragePort | 사진 안전 ingest |
| `/v1/staff-tasks`, Expo staff task | 담당자 전달·완료 상태 |
| PEO-02 attendance | 예정 담당자 근무 여부 |
| PLAN_37 item별·다중 사진 amendment | 증빙 UX 계약 |

신규 “오픈·마감 Agent”를 만들지 않고 EXE-01의 session/template/read-model lifecycle을 확장한다.

## 2.3 신규 도메인 모델

```text
OperationTemplate
  template_id, store_id, operation_kind(open|close), version,
  effective_from, timezone, calendar_rule, items[], created_by

OperationItemDefinition
  item_id, label, completion_type, evidence_rule,
  required_role, due_offset, severity_on_miss,
  retry_rule, escalation_rule, privacy_class

OperationSession
  session_id, business_date, template_version,
  lifecycle(scheduled|open|collecting|assessing|exception|closed|cancelled),
  opened_at, due_at, closed_at, completion_contract

OperationItemResult
  assignment_ref, submitted_by, submitted_at,
  evidence_refs[], deterministic_checks, vision_judgment_ref?,
  status(done|missing|uncertain|rejected|waived), override_ref?
```

템플릿 version은 세션 생성 시 freeze한다. 템플릿을 수정해도 이미 시작된 마감의 기준이 바뀌지 않는다.

## 2.4 감지와 시작

1. store calendar/timezone/business date로 scheduled event 생성
2. 휴무·임시 영업·이미 열린 세션 여부 확인
3. template version과 담당자/shift/attendance hydration
4. 필수 담당자가 없으면 assignment exception 생성
5. 내부 task 생성은 R2; 직원 push/Kakao 전송은 R3/A1 preview
6. due 전에는 정상 진행을 점주에게 알리지 않음

dedupe key:

```text
(tenant_id, store_id, operation_kind, business_date, template_version)
```

## 2.5 판단과 실행

결정론 코드:

- 제출 시각/기한
- 필수 item·evidence count
- file integrity와 source identity
- 동일 사진 hash 재사용 후보
- 근무자/담당자 일치
- required acknowledgment
- repeat miss threshold

Vision/model:

- sanitized photo의 제한된 rubric 판단
- confidence 미달이면 `uncertain`, 완료 확정 금지
- 설명 초안만 생성 가능

외부/직원 행동:

- task 내부 저장: R2/A0
- 직원에게 새 업무 공유·reminder: R3/A1 bundle
- 수리·폐기·영업중단: R4/A2 사람 결정

## 2.6 전체 loop

```text
schedule 감지
→ 휴무/중복/템플릿 확인
→ OperationSession 생성
→ 담당자와 item task 준비
→ 필요하면 직원 공유 preview 승인
→ 제출·사진 수집
→ 결정론/vision 평가
→ 정상 item 접기
→ 누락·불확실만 보완 요청 계획
→ 필요하면 보완 메시지 bundle 승인
→ 재평가
→ completion contract 충족 시 close
→ F01 정상 summary 또는 exception card
```

## 2.7 API와 화면

계획 API:

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/operations/daily-status?store_id&date` | 점주 open/close summary |
| GET | `/v1/operations/sessions/{session_id}` | item/evidence/status detail |
| POST | `/v1/operations/templates` | 새 template version |
| GET | `/v1/operations/templates/{kind}/versions` | diff/history |
| POST | `/v1/operations/sessions/{id}/items/{item_id}/evidence` | 직원 증빙 metadata 등록; object upload 별도 |
| POST | `/v1/operations/sessions/{id}/items/{item_id}/waive` | manager 사유와 audit |
| POST | `/v1/operations/sessions/{id}/reassign` | 담당자 변경; 메시지는 approval flow |

점주 화면:

- 오늘 오픈/마감 상태
- 정상 item은 접힘
- 누락/불확실/override만 상단
- template version과 evidence 기준
- 담당자/다음 확인 시각

직원 화면:

- 해야 할 item과 deadline
- 항목별 사진/텍스트/체크 제출
- 왜 필요한지와 누가 볼 수 있는지
- 전송 중/동기화 대기/접수됨 구분

## 2.8 예외와 복구

| 상황 | 동작 |
|---|---|
| 담당자 결근 | F03 vacancy와 link, 재배정 proposal; 자동 근무 변경 금지 |
| 사진 upload 실패 | local pending queue, 동일 idempotency key 재전송 |
| Vision unavailable | `uncertain`, 사람 확인; 완료로 간주하지 않음 |
| template 변경 | 진행 세션은 old version, 다음 세션부터 new version |
| 영업일 timezone 오류 | session 자동 close 금지, manager correction |
| 동일 사진 반복 | fraud 확정 금지, 재확인 요청 후보 |
| 늦은 제출 | 원 시각·수신 시각 보존, 정책대로 late exception |
| 이미 closed 후 새 증거 | case reopen 또는 supplemental event |

## 2.9 구현 단계

### F02-P1 — read model과 web/Expo 일치

- existing manual checks/staff tasks/attendance를 daily status로 집계
- web `/staff`도 Expo와 같은 API 사용
- owner F01에는 누락만 projection

### F02-P2 — template/session 계약

- versioned template, business calendar, session state machine
- item completion contract
- RED: invalid transition, template drift, duplicate session

### F02-P3 — item별 다중 evidence

- PLAN_37 기준 object model
- upload sanitizer, consent/retention
- item-level result와 override

### F02-P4 — reminder/보완 bundle

- 내부 task와 external notification 분리
- immutable recipient/message/deadline preview
- approval/outbox/receipt

### F02-P5 — hosted schedule/pilot

- scheduler timezone/DST/holiday
- one store shadow→3 store pilot
- false miss와 점주 override 측정

## 2.10 테스트

기존 회귀:

- `test/e2e/test_exe01_loop.py`
- EXE-01 domain/vision/upload/security tests
- `test/integration/test_employee_operations_api_pg.py`
- `e2e/tests/staff-flow.spec.ts`

신규:

- `test/unit/exe/test_operation_session.py`
- `test/integration/test_operation_session_pg.py`
- `test/security/test_operation_evidence_scope.py`
- `test/e2e/test_open_close_session_loop.py`
- Playwright owner exception→staff evidence→resolved flow

핵심 지표:

- 점주 수동 독촉 횟수
- 정상 session의 점주 touch 0 비율
- missing detection precision
- evidence resubmission/override
- session close latency
- 잘못된 완료 claim 0

## 2.11 F02 DoD

- [ ] scheduled session이 중복 생성되지 않는다.
- [ ] 진행 세션의 template version이 고정된다.
- [ ] 정상 item은 briefing을 만들지 않는다.
- [ ] 직원 메시지는 internal task와 R3 notification으로 분리된다.
- [ ] Vision failure/low confidence가 완료로 바뀌지 않는다.
- [ ] 점주는 증거·기준·override·timeline을 이해할 수 있다.

---

# 3. F03 — 근무표·결원 코디네이터

## 3.1 사용자 완료 계약

Agent는 직원 가능 시간과 운영 제약을 모아 근무표 초안을 만들고 충돌을 설명한다. 확정·공유 전에는
점주가 변경 diff와 권리 영향을 검토한다. 결원이 생기면 가능한 후보를 계산하고 순차 문의를 준비하며,
응답을 반영해 제약을 다시 검증한다.

Agent가 하지 않는 것:

- 직원의 휴가·근무 가능 응답을 무시하지 않는다.
- 초과근무·계약·권리 영향을 자동 승인하지 않는다.
- 무응답 직원을 불성실로 판단하지 않는다.
- 점주 승인 없이 근무를 확정·공유하지 않는다.

## 3.2 기존 자산

| 기존 | 재사용 |
|---|---|
| `collect_scheduling_input.py` | 직원/운영 입력 정규화 seam |
| `generate_schedule.py` | deterministic draft |
| `confirm_schedule.py` | confirm/commit seam |
| `staff`, `shifts` PG·RLS | canonical 직원/근무 데이터 |
| `tool_execution.py` PEO-01 handler | outer runtime tool boundary |
| PEO-02 attendance | 결근/실제 근무 signal |
| INT-02 forecast | 향후 demand input; 없으면 manual demand |
| NotifyPort/Kakao policy | 직원 공유 transport; 현재 부분 개방 gate |

현재 schedule HTTP read model과 직원 availability/response lifecycle은 부족하다.

현재 `confirm_schedule.py`는 shift를 commit한 뒤 `NotifyPort.send()`를 같은 use case에서 직접 호출한다.
이는 기존 수동 L2 flow의 구현 자산이지만, Agent가 durable approval/outbox 없이 호출할 수 있는 handler로
사용해서는 안 된다. PLAN_40 채택 시 다음처럼 분리한다.

```text
prepare_schedule_commit(draft_version)    # pure validation + immutable commit plan
confirm_and_share_schedule aggregate job  # approved outbox one-row saga
  step 1: idempotent shift version commit
  step 2..N: immutable staff notification child steps + receipts
```

refactor 전 `confirm_schedule()`은 Agent tool registry와 public mutation API에 직접 bind하지 않는다.

## 3.3 도메인 모델

```text
ScheduleCycle
  store_id, week_start, timezone, status,
  input_deadline, planning_deadline, current_draft_version, confirmed_version?

AvailabilitySubmission
  staff_id, available_windows, unavailable_windows,
  preferences, submitted_at, source, version

ScheduleConstraint
  code, source(policy|contract|availability|operation),
  hard_or_soft, subject_ref, effective_range, rule_ref

ScheduleDraftVersion
  assignments[], uncovered_slots[], cost_estimate?,
  hard_violations[], soft_tradeoffs[], input_watermark,
  ruleset_version, created_at

VacancyCase
  affected_shift, reason, detected_at,
  candidate_order[], contact_state, selected_candidate?, state

CandidateResponse
  staff_id, vacancy_id, response(available|unavailable|question|no_response),
  received_at, channel_receipt_ref?
```

## 3.4 입력 수집

- 직원은 주간 availability와 기존 제출의 변경분을 본인 scope에서 입력한다.
- 점주는 영업시간, 역할별 최소 인원, 수요 수준, 우선순위를 설정한다.
- 계약/법정/내부 정책 제약은 canonical rule ref로 hydrate한다.
- 제출이 없으면 “가능”으로 추정하지 않고 missing input으로 표시한다.
- demand forecast가 stale/미연동이면 manual demand source를 사용하고 label한다.

한 번의 묶음 질문:

```text
다음 주 근무표를 만들려면 2가지만 확인해 주세요.
1) 토요일 영업시간
2) 민지님의 가능 시간 미제출 처리: 제외 / 직접 확인
```

## 3.5 근무표 생성

hard constraints를 먼저 충족한다.

- 역할/자격
- availability/unavailability
- 중복 shift
- 최소 휴식·최대 근무 등 검증된 ruleset
- 매장 membership

soft objectives:

- 수요 coverage
- 선호 반영
- 시간/비용 균형
- 반복되는 불리한 배정 완화
- 변경 최소화

solver는 결과와 함께 constraint evidence와 unfilled slots를 반환한다. 해가 없을 때 임의 위반안을
확정하지 않고 최소 충돌 집합과 선택지를 점주에게 보여준다.

LLM은 자연어 입력을 constraint 후보로 parsing할 수 있지만 사용자가 확인하거나 deterministic parser가
검증하기 전 hard constraint가 되지 않는다.

## 3.6 승인과 공유

draft 생성은 R2/A0다. confirm/share는 R3/A1이며 다음 preview를 고정한다.

- 대상 주/매장/draft version
- 직원별 shift diff
- hard constraint pass 결과
- 미해결 slot
- 신규/변경 notification 수신자와 문구
- 예상 발송 시각·채널·비용

승인 후 draft version이 달라지면 old approval을 사용할 수 없다. confirm commit과 notification outbox는
동일 runtime plan에 속하지만, shift commit의 성공과 외부 알림 receipt를 별도 상태로 보고한다.

현재 outbox의 approval당 row 1개 계약을 유지하기 위해 `confirm_and_share_schedule`은 PLAN_40A의
immutable aggregate saga job으로 구현한다. 승인 후 수신자나 shift를 추가할 수 없고, 각 child step은
고유 idempotency key와 receipt를 가진다.

## 3.7 결원 대응 loop

```text
absence/manager report 감지
→ affected shift와 coverage 영향 계산
→ eligible candidates deterministic filter
→ 공정성·최근 부담·availability 기반 순서 생성
→ 점주에게 연락 bundle preview
→ 승인 후 후보 1명씩 또는 정책상 작은 batch로 문의
→ 응답 receipt와 deadline monitoring
→ available 응답을 받아 전체 constraint 재검사
→ 점주가 replacement 확정
→ schedule new version과 관계자 공유 승인
→ vacancy close 또는 uncovered escalation
```

연락 순서와 제외 이유를 audit한다. 직원이 답하지 않았다는 이유로 다음 주 배정에 불이익을 자동 적용하지
않는다.

## 3.8 API와 화면

계획 API:

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/schedules?store_id&week_start` | confirmed/draft summary |
| GET | `/v1/schedules/cycles/{id}` | inputs, constraints, versions |
| POST | `/v1/schedules/cycles` | planning cycle 시작 |
| PUT | `/v1/schedules/cycles/{id}/availability/me` | 직원 본인 availability version |
| POST | `/v1/schedules/cycles/{id}/drafts` | deterministic generate run 요청 |
| GET | `/v1/schedules/drafts/{id}` | diff/violations/evidence |
| POST | `/v1/schedules/drafts/{id}/approval-request` | runtime approval 생성 |
| POST | `/v1/vacancies` | manager/attendance signal로 vacancy 생성 |
| GET | `/v1/vacancies/{id}` | candidate/response/constraint state |
| POST | `/v1/vacancies/{id}/responses/me` | 직원 본인 응답 |

실 confirm은 generic direct endpoint나 resume node가 기존 use case를 직접 호출하는 방식이 아니다. 승인
transaction에서 생성된 `confirm_and_share_schedule` aggregate outbox job을 authorized dispatcher가
복원해 idempotent commit/notification step을 실행한다.

화면:

- `/schedule`: 주간 cycle, input completeness, draft diff, uncovered slots
- 직원 mobile: 내 가능 시간, 내 확정 근무, 결원 가능 여부 응답
- F01: 입력 deadline·확정 승인·uncovered urgent case만 projection

## 3.9 실패·복구

| 상황 | 동작 |
|---|---|
| 직원 입력이 draft 후 변경 | draft stale, approval 만료, 재계산 |
| 동시에 두 manager 수정 | draft version CAS conflict |
| confirm 성공·notify 실패 | 근무표 확정 유지, 알림 실패 case와 재전송 승인 |
| solver infeasible | 위반 확정 금지, 충돌 집합과 manual choice |
| candidate가 수락 후 취소 | vacancy reopen, 다른 후보 재계산 |
| demand source stale | manual/default source label, 자동 확정 금지 |
| 휴가/계약 데이터 불명확 | scoped specialist/manager review; 모델 추정 금지 |

## 3.10 구현 단계

### F03-P1 — schedule read model

- existing staff/shifts/generate/confirm 결과를 HTTP DTO로 노출
- static `/schedule`을 live read로 교체
- draft/confirmed와 delivery/data/effect evidence 상태 분리

### F03-P2 — availability와 versioned draft

- 본인 입력 RLS
- input watermark, draft diff, stale invalidation
- hard/soft constraint evidence

### F03-P3 — confirm approval integration

- preview hash에 draft version 포함
- 기존 `confirm_schedule()`의 commit/direct-notify 결합 제거
- runtime approval→`confirm_and_share_schedule` aggregate outbox job
- idempotent shift commit과 staff별 notification receipt
- approval+outbox+step journal atomicity와 step별 ToolPolicyGateway/kill-switch 재검사
- partial failure timeline

### F03-P4 — vacancy lifecycle

- PEO-02 absence signal과 manual report
- candidate filter/order, employee response, revalidation
- 연락은 A1 bundle

### F03-P5 — demand/fairness pilot

- INT-02 live gate 전 manual demand
- schedule override와 fairness review
- pilot에서 employee objection/manager edit 측정

## 3.11 테스트와 지표

기존 회귀:

- `test/unit/peo/test_conflict.py`
- `test/unit/peo/test_labor_constraints.py`
- generate/confirm integration tests
- `test/e2e/test_peo01_loop.py`
- direct `confirm_schedule()`/NotifyPort가 Agent tool 또는 public mutation에 배선되지 않는 architecture test

신규:

- `test/unit/peo/test_schedule_cycle.py`
- `test/unit/peo/test_vacancy_candidates.py`
- `test/integration/test_schedule_api_pg.py`
- `test/security/test_schedule_subject_scope.py`
- `test/e2e/test_vacancy_coordination_loop.py`
- Playwright draft→approval→confirmed diff

지표:

- 근무표 작성/수정 시간
- 직원 입력 재질문 수
- hard constraint violation 0
- approval 후 draft drift execution 0
- vacancy fill time
- candidate contact count
- manager override/employee objection
- 직원별 불리한 배정 편차 review

## 3.12 F03 DoD

- [ ] 직원 미제출을 availability로 추정하지 않는다.
- [ ] hard constraint와 soft tradeoff가 구분된다.
- [ ] confirm은 exact draft version approval과 결합된다.
- [ ] 결원 연락은 immutable A1 bundle이다.
- [ ] 수락 후 전체 제약을 재검사한다.
- [ ] 무응답/거절이 자동 불이익으로 이어지지 않는다.

---

# 4. F04 — 출퇴근·급여 준비 클로저

## 4.1 사용자 완료 계약

Agent는 출퇴근 기록을 매일 비교해 정상 기록을 접고, 누락·지각·조퇴·중복·기기 시각 문제 후보를
정리한다. 직원 correction과 점주 검토를 반영해 월말 기록부와 급여 검토용 초안을 준비한다.

### 4.1.1 `ABSENT`·무단결근 의미 Gate

clock-in이 없다는 사실만으로 `무단결근`이나 직원 과실을 확정하지 않는다. 현재 PLAN_35/code의
`ABSENT`가 단순 planned-shift 대비 기록 부재인지, 사용자에게 노출되는 징계성 상태인지 contract audit를
먼저 수행한다. 권고 canonical 상태는 `ATTENDANCE_RECORD_MISSING` 또는 `ABSENCE_UNVERIFIED`이고,
병가·휴가·승인 결근·시스템 누락·무단결근은 사람의 사실 확인 뒤 별도 reason으로 기록한다.

채택 시 enum/API/DB historical row migration, notification 문구, 급여 영향, 직원 이의제기, F03 vacancy
signal을 한 contract PR에서 동기화한다. migration 전에도 사용자 화면은 중립적 `기록 누락·확인 필요`를
사용하고 자동 불이익·징계·대체 확정을 금지한다.

완료 표현:

- `출퇴근 예외 검토 완료`
- `급여 검토용 초안 준비`
- `전문가 검수 상태`

금지 표현:

- `급여 확정/지급 완료`
- `연차·퇴직금 자격 확정`
- `법적 판단 완료`
- `직원 과실 확정`

## 4.2 기존 자산

| 기존 | 재사용 |
|---|---|
| PEO-02 attendance entities/classifier | 5분 grace 포함 deterministic classification |
| `/v1/attendance/sessions`, clock-in/out, today/list | 직원 실제 기록 API |
| Postgres attendance persistence | canonical time records |
| `notify_attendance.py` | 점주 notification seam |
| LAB-01 payroll/eligibility/rate set | 결정론 참고 계산 |
| payslip API | draft persistence/read model source |
| review package + Ed25519 provenance | 전문가 signoff gate |
| automation inbox | exception review input |

새 급여 계산 Agent를 만들지 않는다. F04는 PLAN_35와 PLAN_36 결과를 묶는 closer와 correction/read
model이다.

## 4.3 도메인 모델 확장

```text
AttendanceException
  record_ref, planned_shift_ref,
  type(missing_in|missing_out|late|early|duplicate|clock_skew|unmatched),
  deterministic_basis, impact_scope, state

AttendanceCorrectionRequest
  employee_id, original_record_ref, proposed_change,
  reason, evidence_refs, submitted_at,
  status(pending|approved|rejected|withdrawn), decision_ref

PayrollCloseCycle
  store_id, month, attendance_watermark,
  rate_set_version, holiday_calendar_version,
  exception_counts, unresolved_refs,
  draft_refs, expert_review_refs, state

PayrollDraft
  employee_subject_ref, calculation_lines,
  source_record_refs, rule_refs, warnings,
  external_effect=false
```

원 attendance event는 수정하지 않는다. correction 승인 시 superseding record/event를 추가하고 audit
chain으로 연결한다.

## 4.4 일일 loop

```text
clock event 또는 daily cutoff
→ schedule와 실제 record 비교
→ deterministic exception 분류
→ 정상 record 접기
→ 직원이 스스로 보완 가능한 누락은 correction request 안내 준비
→ 외부 메시지면 A1 승인
→ correction 수집
→ 급여/권리 영향 있는 정정은 A2 manager review
→ 승인/거절과 근거 기록
→ F01에는 unresolved high-impact만 표시
```

직원에게 “지각 확정” 대신 “예정 시간과 12분 차이가 있어 확인이 필요해요”처럼 사실과 확인 요청을
분리한다.

## 4.5 월 마감 loop

1. month/tenant/store/timezone 동결
2. attendance watermark와 unresolved exception count 확인
3. approved correction 반영, pending은 명시적 warning
4. signed `labor_rate_set`과 holiday calendar version 확인
5. deterministic payroll/reference calculation
6. line별 source/rule/provenance 구성
7. 직원별/매장별 draft 저장
8. LAB-01 readiness와 independent review signature 확인
9. 점주에게 검토용 package 제공
10. export/manual handoff; payment·filing·contract effect 없음

rate set 또는 expert signature가 준비되지 않으면 `BLOCKED` 또는 `검토 대기`로 표시하고 fallback 숫자를
임의 사용하지 않는다.

## 4.6 권한과 직원 권리

- 직원: 본인 원기록·correction·본인 draft만 조회
- manager: 소속 매장 exception과 correction 결정
- owner: tenant scope summary와 허용된 detail
- scoped_specialist: 만료·목적 제한 access grant로 공유된 review package만
- platform admin: raw payroll detail 기본 접근 금지

근태 정정, 임금, 연차, 퇴직금, 징계는 R4/A2다. standing approval과 자동 승급을 금지한다.

## 4.7 API와 화면

기존 attendance/payslip API를 유지하고 추가한다.

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/labor/close?store_id&month` | PayrollCloseDTO |
| GET | `/v1/attendance/exceptions?store_id&date_from&date_to` | exception inbox |
| POST | `/v1/attendance/corrections` | 직원/manager correction request |
| GET | `/v1/attendance/corrections/{id}` | original/proposed/evidence/status |
| POST | `/v1/attendance/corrections/{id}/decision` | R4/A2 decision record |
| POST | `/v1/labor/close/{month}/prepare` | deterministic draft run 요청 |
| GET | `/v1/labor/review-packages/{id}` | provenance/signature/readiness |

`/v1/labor/payslips`는 지급 API가 아니다. response에 `draft=true`, `external_effect=false`,
`calculation_scope`, `rate_set_version`, `review_status`를 포함한다.

F04의 모든 summary/detail은 PLAN_40B `FeatureEnvelopeDTO`로 감싼다. 일일 attendance exception item은
PEO-02를 primary로, 월 payroll draft item은 LAB-01을 primary로 두며 다른 쪽이 실제 계산 근거를 공급한
경우에만 `contributing_capability_refs`에 넣는다. PEO-02 live record와 수기 correction, LAB-01 signed
rule을 함께 쓴 결과는 `data_source_mode=MIXED`와 source별 watermark를 반환한다. 3축은 Web이 아니라
FastAPI가 매장·item별로 계산한다.

화면:

- `/labor`: 오늘 예외, correction 대기, 월 마감 readiness, draft 목록
- 직원 mobile: 원기록/예정 비교, correction, 상태, 이의제기
- F01: deadline이 있는 high-impact correction와 readiness blocker만

## 4.8 LAB-01 특별 gate

다음 exact target은 maker와 독립된 노무 전문가 Ed25519 서명이 필요하다.

- `lab01_calc_accuracy`
- `lab01_eligibility_exposure`

서명 전:

- 관련 사용자 surface를 숨기거나 명확한 검수 대기 상태
- readiness를 코드 Agent가 임의 변경하지 않음
- 숫자를 확정값처럼 노출하지 않음
- 급여 확정/지급 workflow에 연결하지 않음

서명 후에도 A2 사람 경계는 유지한다.

## 4.9 실패·복구

| 상황 | 동작 |
|---|---|
| offline clock duplicate | idempotency key로 dedupe, device/server time 보존 |
| 잘못된 store clock | membership·store scope validation, manual correction |
| shift 변경이 늦게 도착 | affected exceptions 재계산, old decision supersede |
| correction 동시 결정 | expected version CAS conflict |
| rate set missing/stale | calculation block, scoped specialist/owner·hq_admin task |
| expert signature invalid | package quarantine, 사용자 노출 금지 |
| 일부 직원 unresolved | 전체 완료로 표시하지 않고 employee-level warning |
| payroll export 후 correction | 새 draft version, old export superseded 표시 |

## 4.10 구현 단계

### F04-P1 — 점주 live attendance read model

- existing attendance API를 `/labor`에 연결
- normal hidden, exceptions grouped
- employee mobile original record 표시

### F04-P2 — correction lifecycle

- append-only request/decision/supersede
- employee/manager RLS
- payroll impact flag와 A2 gate

### F04-P3 — PayrollClose projection

- month watermark, unresolved, rate/calendar version
- existing LAB-01/payslip 결과를 composite DTO로 노출
- draft/review/external effect label

### F04-P4 — expert readiness UX

- signed review provenance validation
- fail-closed feature flag
- package export/audit

### F04-P5 — notification/hosted pilot

- correction request preview bundle
- in-app first, approved Kakao scope only
- employee objection and privacy audit

## 4.11 테스트와 지표

기존 회귀:

- `test/e2e/test_peo02_loop.py`
- PEO-02 classifier/entities/notify tests
- LAB-01 payroll/headcount/holiday/rate/review package tests
- labor security/readiness tests
- `test/integration/test_employee_operations_api_pg.py`

신규:

- `test/unit/peo02/test_attendance_correction.py`
- `test/integration/test_attendance_correction_pg.py`
- `test/integration/test_payroll_close_read_model_pg.py`
- `test/security/test_employee_labor_subject_scope.py`
- `test/e2e/test_attendance_to_payroll_close_loop.py`
- web Playwright correction review flow
- mobile typecheck + backend subject-scope integration + 실기기 correction smoke checklist

지표:

- daily owner attendance touches
- unresolved exception age
- correction turnaround
- false late/missing rate
- employee objection rate
- payroll draft preparation time
- unsigned/stale rate exposure 0
- pay/filing external effect 0

## 4.12 F04 DoD

- [ ] 정상 근태는 접고 예외만 보인다.
- [ ] 원본 record는 수정하지 않고 correction chain을 남긴다.
- [ ] 급여 영향 정정은 A2 사람 검토다.
- [ ] rate/calendar/rule/source provenance가 line별로 있다.
- [ ] 독립 전문가 서명 전 fail-closed다.
- [ ] payslip/draft가 지급·확정으로 표현되지 않는다.

---

# 5. F01~F04 종속 순서

```text
F01 read-only briefing foundation
  ├─ F02 daily status projection
  ├─ F03 schedule draft/approval projection
  └─ F04 attendance/payroll close projection

F02 operation session ──uses──> F03 assignment/vacancy
F03 confirmed shifts ──input──> F04 attendance comparison
F04 absence signal ──reopens──> F03 vacancy
```

권고 구현 순서:

1. F01-P1 공통 read-only projection
2. F04-P1과 F02-P1의 기존 API 실표면 연결
3. F03-P1 schedule read model
4. F02 template/session
5. F03 availability/version/confirm
6. F04 correction/close/readiness
7. F03 vacancy와 F02 assignment 연동
8. 공통 notification bundle과 hosted cadence

각 단계는 이전 기능 전체 완료를 기다리지 않고 vertical slice로 진행할 수 있지만, 공통 approval/outbox와
case projection을 복제해서는 안 된다.
