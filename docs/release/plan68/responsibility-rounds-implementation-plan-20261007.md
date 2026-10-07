# 구현 계획: 반복 책임 회차, 조회, 중지

**Status**: 승인(2026-10-07). 사용자 결정: Q1 고정 범위(업무 날짜는 4.4 의 D5 에 따라 회차 날짜), Q2 plan 결정 복사로 head 까지, Q3 API 와 웹 상세 화면
**Started**: 2026-10-07
**Last Updated**: 2026-10-07
**근거**: [HANDOFF_next_agent_20261007.md](HANDOFF_next_agent_20261007.md) 3·4·8절, [과잉설계 평가](evidence/design-audit-handoff-20261007/overengineering/assessment.md) F1, [종합 진단](evidence/design-audit-handoff-20261007/assessment.md)
**관련 대장 작업**: P68-K05·K06(재개 원장·소비 worker 확장), P68-K10(부모 중지의 첫 단계), P68-U05(책임 상세)

**CRITICAL INSTRUCTIONS**: 각 Phase 를 마치면 체크박스를 갱신하고, 품질 게이트를 통과한 뒤에만 다음 Phase 로 넘어갑니다. 커밋 메시지에는 실행한 숫자만 적습니다.

## 1. 개요

### 1.1 무엇을 만드는가

반복 책임은 지금 검토와 접수 저장까지만 구현되어 있습니다. 접수하면 ACTIVE 또는 SCHEDULED 부모(`agent_responsibilities`)와 첫 `responsibility_round` 약속이 저장되지만, 기본 tick 에는 그 약속을 소비하는 단계가 없습니다. 따라서 약속은 due 가 지나도 원장에 active 로 남고, 사용자는 부모를 조회하거나 중지할 수 없습니다.

이 계획은 다음 흐름 하나를 끝까지 연결합니다.

1. 점주가 반복 요청을 검토하고 접수합니다(기존 구현).
2. 기본 tick 이 due 가 된 회차를 모델 호출 없이 처리합니다. 회차마다 자식 업무(Case) 1개와 회차 기록 1행을 만들고, 다음 회차 약속을 등록합니다.
3. 자식 업무는 접수 때의 plan 결정을 복사한 head 결정을 가지고 monitoring 으로 시작합니다. 따라서 기존 K06 재확인(모델 없음)이 완료 기준을 확인하고, 원천 자료가 바뀌면 기존 K08-A 재판단(모델)이 다음 행동을 다시 고릅니다.
4. 같은 회차를 다시 처리해도 자식 업무와 회차 기록이 늘지 않습니다.
5. 접수자가 권한을 잃으면 회차를 만들지 않고 사람 확인(attention)으로 넘깁니다.
6. 점주가 부모 책임을 조회하고 중지할 수 있습니다. 중지하면 새 회차가 만들어지지 않습니다.

### 1.2 성공 기준

- [x] 기존 RED 시험 `test/integration/test_manager_responsibility_rounds_pg.py` 3건이 통과합니다.
- [x] 자식 업무가 복사된 head 결정을 가지고, 실제로 K06 재확인을 거쳐 완료되거나 사람에게 인계되는 PG 시험이 통과합니다.
- [x] 자식 업무의 원천 자료가 바뀌면 기존 K08-A 재판단이 그 자식 업무의 다음 행동을 다시 고르는 PG 시험이 통과합니다.
- [x] 회차 사이에 정책이나 실행 artifact 가 바뀌어 복사한 head 를 선택할 수 없으면, 자식 업무를 조용히 실패시키지 않고 사람 확인으로 넘기는 PG 시험이 통과합니다.
- [ ] 부모 중지 뒤 다음 tick 에서 새 회차와 새 자식 업무가 생기지 않는 PG 시험이 통과합니다.
- [x] DB 가 app 역할의 직접 SQL 로 만든 회차 기록, 자식 업무, 다음 회차 약속을 거절합니다.
- [ ] 회차 소비 단계와 중지 명령이 조립되지 않은 환경에서는 반복 접수가 `accepted` 로 응답하지 않습니다.
- [ ] 완료선 끝에서 `verify:full` 1회와 해당 브라우저 critical flow(화면을 포함하는 경우)를 실행합니다.

### 1.3 이 완료선이 하지 않는 것

다음은 이 완료선의 범위 밖이며, 화면과 응답에서 지원하지 않는다고 표시합니다. 범위에서 지우는 것이 아니라 뒤 작업으로 남깁니다.

- 중지한 책임의 재개(resume). 재개 요청은 '지원하지 않음'으로 거절합니다. 재개 계약(새 검토 revision 인지, 같은 검토의 새 제어 영수증인지)은 재개 작업에서 정합니다.
- 부모 STOPPED 확정과 자식 업무의 일괄 제어. 이 완료선의 중지 결과는 '중지 요청됨'이며, 진행 중인 자식 업무는 각 업무 화면의 기존 중지·인계 경로를 씁니다(PLAN_68A:443-444, K10).
- 회차별로 다른 업무 기간을 맡는 반복(예: 매주 새 근무 주). 사용자가 고정 범위를 골랐으므로(Q1) 모든 회차는 접수 때 검토한 대상과 완료 기준을 그대로 씁니다. 다만 4.4 의 D5(사용자 결정 2026-10-07)에 따라 업무 날짜는 회차마다 그 회차의 한국 날짜입니다. 따라서 접수 결과와 화면의 안내는 '같은 범위를 반복 확인합니다'가 아니라 '같은 대상과 완료 기준을 회차 날짜마다 확인합니다'의 뜻이어야 합니다. 정확한 문구는 Phase 5 의 안내 키에서 정합니다.

승인 질문에는 '자식 업무의 모델 재판단 제외'가 함께 적혀 있었습니다. 그러나 사용자가 Q2 에서 고른 선택지는 'head 를 복사해 모델 재판단까지 기존 경로로 동작하게 한다'입니다. 따라서 Q2 선택을 우선해 자식 업무의 K08-A 재판단을 이 완료선에 넣습니다(2026-10-07).

## 2. 계약 결정

조사 3건(wakeup 소비 경로, 부모 데이터 모델, 자식 Case 생성 경로)의 결과를 근거로 합니다. 조사 보고서는 이 세션의 scratchpad 에 있고, 핵심 근거는 아래 표에 파일과 줄 번호로 옮깁니다.

| 번호 | 결정 | 근거 | 대가 |
|---|---|---|---|
| C1 | 회차 처리는 부모 행을 쓰지 않습니다. 회차 기록과 wakeup 원장에만 씁니다. 회차 키는 `(tenant, responsibility_id, snapshot_id, stop_epoch, ordinal)` 입니다. 부모의 `wakeup_ref` 는 접수 때 등록한 첫 약속의 증거로 남고, 현재 다음 확인 시각은 원장의 active 약속에서 읽습니다. | 접수 부모의 UPDATE 는 3곳에서 막혀 있습니다(`0139:608-613`, `0170:93-96`, `0170:341-342`). 회차 키에 acceptance 와 ordinal 을 넣어야 한다는 계약이 코드 주석에 있습니다(`manager_recurring_intent.py:81-82`). | 조회와 화면이 `wakeup_ref` 를 현재 약속으로 읽으면 틀린 시각을 보여 줍니다. 따라서 조회 시험으로 원장 기준임을 고정합니다. |
| C2 | 고정 범위(사용자 결정 Q1). 모든 회차가 접수 때 검토한 같은 범위를 다시 확인합니다. 회차 시점에 접수 근거를 읽을 수 없으면 자식 업무를 만들지 않고 사람 확인으로 넘깁니다. 업무 날짜는 4.4 의 D5 에 따라 회차 날짜로 바뀌었고, 대상과 완료 기준은 그대로 고정입니다. | schedule 에는 업무 기간 필드가 없습니다(`manager_recurring_intent.py:20-40`). 기존 K06 재확인도 접수 근거의 같은 날짜를 읽습니다(`manager_wakeup_store.py:303-306`). | '매주 새 근무 주' 같은 요청을 표현하지 못합니다. 화면과 접수 결과에 표시합니다. |
| C3 | 반복 접수는 회차 소비 단계와 중지 명령이 조립된 경우에만 `accepted` 로 응답합니다. 그렇지 않으면 기존 결과 코드로 거절합니다. | PLAN_68:427 "후속 소비자가 준비되지 않았다면 활성 책임으로 성공 응답하지 않는다". 현재 접수는 플래그 1개로만 열립니다(`parts.py:1192`). | 플래그 조합이 하나 늘어납니다. |
| C4 | 회차는 기존 claim 경로(`ConsumeManagerWakeups` + purpose 별 claim 인스턴스 + `PostgresAgentRunFactory`)로 모델 없는 run 을 만들고, 새 driver stage `round` 가 처리합니다. 새 scheduler 나 agent loop 를 만들지 않습니다. | K08-A 가 같은 확장 방식을 이미 썼습니다(`runtime.py:1336-1427`). claim 표의 `done` 은 `run_id` 를 요구합니다(`0147:23`). | driver 분기, run 생성기, private context 확인 함수가 1개씩 늘어납니다. |
| C5 | plan 결정 복사로 head 까지(사용자 결정 Q2). 회차 트랜잭션에서 자식 업무를 만들고, 자식 업무를 monitoring 으로 옮기고 `case_monitoring_recheck` 약속을 등록한 뒤, 접수 때 고정한 plan 결정(`snapshot.round_plan`, D1)을 자식 업무 주체로 복사해 head 로 선택합니다. 복사 결정은 원본 결정(`snapshot.initial_decision_id`)을 대체 대상으로 적습니다. 복사 결정은 새 handoff 종류(`round_handoff_ref` → 회차 기록)로 출처를 묶습니다. 모델은 호출하지 않습니다. | 일회 업무 접수가 같은 복사 방식을 씁니다(`manager_intent_acceptance_repository.py:944-1004`). head 가 있어야 K08-A 재판단이 동작합니다(`manager_reassessment_store.py:255-260`). | 'plan run 은 맨 Case 결정을 만들지 않는다'(`manager_decision_repository.py:292-293`)는 경계를 회차 handoff 에 한해 넓힙니다. head 선택은 현재 정책·runtime artifact·모델/프롬프트 참조가 접수 때와 같아야 하므로(`manager_next_action.py:279-292`), 바뀌면 자식 업무를 사람 확인으로 넘깁니다. 도구 인자와 기대 결과가 접수 때 고정되므로 C2 의 고정 범위와만 맞습니다. |
| C6 | 중지는 접수 부모를 `ACTIVE/SCHEDULED v1/e0` 에서 `STOP_REQUESTED v2/e1` 로 옮기고, 같은 트랜잭션에서 부모의 active 회차 약속을 취소합니다. 새 회차는 wakeup 바인딩의 `stop_epoch` 조건으로 막힙니다. | 이 모양은 기존 fence 의 CAS 조건(`0139:609`)과 같습니다. 도메인 전이도 이미 이렇게 정의합니다(`manager_responsibility.py:253-254`, `:274`). | 중지 결과를 '중지 요청됨'으로 표시해야 합니다. STOPPED 는 K10 에서 확정합니다. |
| C7 | 공용 SQL 함수를 다시 정의할 때는 최신 정의 본문에서 시작하고, 직전 정의와 diff 해서 의도한 차이만 있는지 확인합니다. 그 diff 결과를 커밋 전 검증 항목으로 둡니다. | P1 회귀(0170 이 0154 의 분기를 지움). | 없음 |

### 2.1 사용자에게 묻는 결정

**Q1. 업무 기간의 의미(C2)**

- **고정 범위(권장)**: 모든 회차가 접수 때 검토한 같은 범위(대상, 업무 날짜, 완료 기준)를 다시 확인합니다. schedule, 검토 hash, 해석 schema 를 바꾸지 않습니다. 기존 K06 재확인과 같은 방식입니다(`manager_wakeup_store.py:303-306`). 대신 '매주 새 근무 주를 맡아 주세요' 같은 요청은 표현하지 못하므로, 화면과 접수 결과에 '같은 범위를 반복 확인합니다'를 표시합니다. 회차 시점에 접수 근거를 읽을 수 없으면 자식 업무를 만들지 않고 사람 확인으로 넘깁니다.
- **회차별 업무 날짜 파생**: schedule 에 사람이 검토하는 닫힌 규칙(예: `scope_rule: fixed | slot_business_date`)을 추가하고, 자식 업무의 업무 날짜를 회차 시각의 한국 날짜로 정합니다. schedule 타입, SQL 검증 함수와 그 사용처 5곳, 디코더, API DTO, 해석 schema, 검토 화면, preview hash 를 함께 바꿔야 합니다.

Q1 의 후속 결정입니다. 4.4 착수 때 사용자는 D5 로 자식 업무의 업무 날짜만 회차 날짜로 바꿨습니다. schedule 규칙, 해석 schema, 검토 화면, preview hash 는 바꾸지 않았으므로 두 번째 선택지와는 다릅니다. 모든 반복 검토가 같은 날짜 규칙을 따르며, 작업 증거가 날짜를 정하지 않은 검토(0173 에서 고정 날짜가 null)도 회차 날짜를 받습니다.

**Q2. 자식 업무가 회차에서 하는 일(C5)**

- **모델 없는 재확인까지(권장)**: 자식 업무를 만든 트랜잭션에서 monitoring 으로 옮기고 `case_monitoring_recheck` 약속을 등록합니다. 다음 tick 부터 기존 K06 재확인이 완료 기준을 원천 자료와 대조해 완료 또는 인계합니다. 필요한 확장은 재확인 소유자 조회 2곳(`0153:62-89`, `manager_wakeup_store.py:276-306`)과 자식 업무 결합 제약입니다. 모델 재판단은 지원하지 않습니다.
- **자식 업무 행만 생성**: RED 시험은 통과하지만, 그 자식 업무를 구동하는 소비자가 없습니다. 설계 진단은 이 형태를 '이름만 있는 행'으로 보고 완료로 인정하지 않았습니다.
- **plan 결정을 복사해 head 까지 생성**: 접수 때의 plan 결정을 자식 업무의 head 로 복사하면 모델 재판단까지 기존 경로로 동작할 수 있습니다. 대신 'plan run 은 맨 Case 결정을 만들지 않는다'는 현재 경계(`manager_decision_repository.py:282-283`)를 넓히고, 결정 handoff 종류, DB FK 와 트리거, 현재 basis 규칙을 새로 정의해야 합니다. 배포나 정책이 회차 사이에 바뀌면 head 선택이 실패합니다.

**Q3. 조회·중지 화면 범위**

- **API 와 웹 상세 화면(권장)**: `GET /v1/manager/responsibilities/{id}` 와 중지 명령 API 에 더해, PLAN_68B:77 이 제안한 `/manager/responsibilities/[id]` 상세 화면과 대화 화면의 연결을 만듭니다. 웹을 바꾸므로 `verify:web` 과 Playwright critical flow 가 완료선 검증에 들어갑니다.
- **API 만**: 화면은 다음 완료선(U05 확장)으로 미룹니다. 이 경우 사용자가 화면에서 부모를 조회하거나 중지할 수 없으므로 '지속 책임 사용자 제공 완료'로 보고하지 않습니다.

## 3. 아키텍처 (Clean Architecture 배치)

| 계층 | 구성 요소 | 책임 |
|---|---|---|
| Domain | `src/domain/services/manager_responsibility_round.py`(새), 기존 `latest_reviewed_slot`, `open_manager_case`, `transition_manager_responsibility` | 회차 번호·시각·다음 due 계산, 자식 업무 식별자와 출처 문자열, 중지 전이 규칙. 외부 의존 없음 |
| Domain ports | `src/domain/interfaces/ports/manager_wakeups.py` | 대상 해석 포트를 subject 중립으로 넓힙니다. 기존 Case 호출처 이름은 유지합니다 |
| Application | `ConsumeManagerWakeups`(재사용), 중지 use case(새, 포트에만 의존) | claim → 권한 확인 → run 생성 → link, 중지 명령 조율 |
| Infrastructure persistence | 회차 대상 해석기, 회차 기록 저장, 중지 저장, 마이그레이션 0172·0173 | DB 쓰기와 방어 |
| Infrastructure runtime/composition | `round` run 생성기, 회차 consumer(driver stage), `runtime.py` 조립, `parts.py` 접수 결합 | tick 배선 |
| Presentation | `src/infrastructure/api/` 책임 조회·명령 라우트, (Q3 에 따라) `web/app/manager/responsibilities/[id]`, BFF | 입력과 출력 변환 |

## 4. 테스트 전략

| 종류 | 대상 | 위치 |
|---|---|---|
| 단위(도메인) | 회차 계산, 다음 due, 기간 끝, 놓친 회차 병합, 중지 전이, 자식 업무 식별자 | `test/unit/domain/test_manager_responsibility_round.py`(새) |
| PG 계약 | 회차 표·자식 업무 결합·다음 약속 바인딩·소유자 조회 함수의 거절 경로, 중지 원자성 | `test/integration/test_manager_responsibility_round_contract_pg.py`(새) |
| PG 흐름 | 기본 tick 회차(기존 RED 3건), 자식 재확인, 중지 뒤 회차 차단, stop 과 회차 경합 | 기존 `test_manager_responsibility_rounds_pg.py` 확장, 회차 head 복사는 `test_manager_round_head_pg.py`(새), 자식 업무의 K06·K08-A 는 `test_manager_round_child_recheck_pg.py`(새) |
| API | 조회 DTO(원장 기준 다음 확인), 중지 CAS, 재개 거절, 범위 밖 접근 거절 | `test/integration/` 의 API 시험(새) |
| 웹(Q3 에 따라) | 상세 화면 상태 표시, 중지 미리보기 문구, 반복 범위 안내(D5 반영) | vitest, `e2e/` critical flow |

영향 회귀 목록(각 Phase 끝에 실행): 반복 접수·preview PG, K06 재확인·K08-A 재판단 PG, 결정 저장·업무 binding PG, wakeup claim PG, `test/harness/`, `test_clean_arch_boundaries.py`. 공용 SQL 함수를 다시 정의한 Phase 는 그 함수의 기존 호출 시험을 모두 포함합니다(P1 교훈).

## 5. 구현 단계

### Phase 1: 도메인 회차 규칙
**Goal**: 회차 계산과 자식 업무 식별자, 중지 전이를 순수 함수로 고정합니다.

- [x] RED 1.1: 단위 시험. 기간 안의 회차 번호와 시각, 놓친 회차는 최신 1개로 병합, 다음 due 가 `ends_at` 이상이면 다음 약속 없음, SCHEDULED 부모라도 `starts_at <= now` 이면 회차 생성, `stop_epoch` 가 키에 들어감, 자식 업무 `source_ref`·fingerprint 가 회차마다 다르고 `goal_ref` 는 같음, 접수 부모 중지는 `v1/e0 → v2/e1` 이고 `wakeup_ref` 가 비워짐. 결과: 12 failed(모듈 없음), 1 passed(중지 전이 sentinel 은 기존 도메인이 이미 만족).
- [x] GREEN 1.2: `src/domain/services/manager_responsibility_round.py`. 결과: 관련 단위 시험과 Clean Architecture 센서 52 passed.
- [x] 독립 검증의 관찰 O-1~O-5 반영: 다른 tenant 부모 거절(CrossTenantAccess), `ResponsibilityRound` 생성자 검증(저장 행에서 다시 만들 때 대비), 자식 업무는 회차 시각 이전에 열 수 없음, 나누어떨어지지 않는 주기·PAUSED·STOPPED 부모·두 회차의 자식 업무 구분 시험 추가. RED 10 failed 를 확인한 뒤 GREEN 으로 바꿨습니다.
- [x] REFACTOR 1.3: slot 계산은 `latest_reviewed_slot` 을 그대로 쓰고 다음 due 덧셈 1줄만 남았으므로 추가 정리는 없습니다.
- [x] 품질 게이트: 단위 시험과 Clean Architecture 센서 112 passed, ruff check(변경 파일)·format·mypy(760 files) 통과.

### Phase 2: 회차 저장과 DB 방어(마이그레이션 0172)
**Goal**: 회차 기록, 자식 업무 결합, 다음 회차 약속, tick 쪽 소유자 조회를 DB 가 강제합니다.

회차 기록 함수의 정상 경로는 claim 에 연결된 회차 run 과 접수자 세션의 proof 가 있어야 실행됩니다. 따라서 Phase 2 RED 는 거절 경로를 확인하고, 정상 경로는 Phase 3 의 tick RED 로 확인합니다. Phase 2 와 3 은 한 커밋으로 묶을 수 있습니다.

- [x] RED 2.1: PG 계약 시험을 `test_manager_responsibility_rounds_pg.py` 에 추가했습니다(계획의 별도 계약 파일 대신 같은 파일에 두었습니다). 시험 내용은 4가지입니다. 회차 기록이 없는 `source_type='manager_responsibility'` 자식 업무는 commit 때 거절됩니다. app 역할은 회차 기록과 다음 회차 약속을 직접 쓸 수 없습니다. 소유자 조회 함수는 사람 세션에서 거절됩니다. heartbeat 는 due 인 부모 회차를 대기 업무로 셉니다. 기존 3건과 함께 실행한 RED 결과는 7 failed, 1 passed 입니다. 통과한 1건은 미래 예약 시험이며, 회차 단계가 없어도 기존 동작으로 통과합니다.
  - 계획과 달라진 점: '같은 회차 재기록은 기존 행 재생'은 기록 함수에 두지 않았습니다. 같은 회차를 다시 처리하면 claim 확인 단계가 기록 함수 호출 전에 run 을 끝냅니다(기본 tick 시험의 두 번째 tick). 이 단계를 우회해도 약속이 이미 닫혀 있으므로 기록 함수가 거절합니다. 정상 경로가 닿지 않는 분기를 남기지 않기 위해서입니다.
  - `stop_epoch` 불일치와 기간 밖 약속 거절은 서명이 유효한 위조 본문 시험 4건으로 확인합니다(다음 slot, 다음 약속 생략, 다른 `stop_epoch`, 없는 자식 업무). 4건 모두 기록 함수가 `42501` 로 거절하고, 회차 기록·자식 업무·약속 변경이 모두 롤백됩니다.
- [x] GREEN 2.2: `0172_manager_responsibility_rounds.sql`
  - `agent_responsibility_rounds`: 시험 열(`responsibility_id`, `case_id`, `ordinal`, `stop_epoch`, `slot_at`)과 `snapshot_id`, `commitment_id`, `next_commitment_id`, `run_id`. UNIQUE 회차 키, UNIQUE `(tenant, case_id)`, UNIQUE `(tenant, commitment_id)`, UPDATE·DELETE 거절, FORCE RLS. INSERT 권한은 `manager_decision_writer` 에만 있습니다.
  - 자식 업무 결합 지연 제약 `responsibility_round_case`(0140 `accepted_case_snapshot` 과 같은 모양). 회차 기록의 `case_id`, 매장, 회차 키 `source_ref`, `goal_ref`, 검토의 업무·capability 가 모두 일치해야 합니다.
  - `app.require_wakeup_commitment_binding` 의 responsibility 분기에 다음 회차 경로를 추가했습니다(0170 본문에서 시작). 다음 약속은 같은 트랜잭션에서 기록한 회차가 이름을 적은 약속이어야 하고, due 는 그 회차 slot 에 주기를 더한 값이어야 합니다.
  - 회차 기록 함수 `app.append_manager_responsibility_round`(SECURITY DEFINER, 기존 결정 proof 방식 재사용, `search_path` 에 `pg_temp` 포함). slot, 다음 slot, 회차 키, 자식 업무 존재를 본문 값이 아니라 검토 schedule 에서 다시 계산해 확인합니다.
  - tick 세션 전용 소유자 조회 함수 `app.manager_responsibility_round_owner`(0153 `manager_recheck_owner` 와 같은 모양).
  - `app.record_manager_worker_heartbeat` 대기 목록에 `responsibility_round` 추가(0154 본문에서 시작).
- [x] REFACTOR 2.3: 다시 정의한 함수 2개를 직전 정의와 diff 했습니다. `require_wakeup_commitment_binding` 은 0170 대비 responsibility 분기만 다릅니다(첫 약속 조건은 `supersedes_id IS NULL` 경로로 그대로 두고, 다음 약속 경로를 추가). `record_manager_worker_heartbeat` 는 0154 대비 purpose 목록 1줄만 다릅니다.
- [x] 품질 게이트: 최종 코드 기준으로 회차 PG 14건을 포함한 영향 PG 22개 파일 227 passed 입니다. 이 목록에는 다시 정의한 함수의 기존 호출 시험(K06 재확인, K08-A 재판단, wakeup claim·복구, heartbeat)이 들어 있습니다. `test/harness` 는 733 passed, 3 failed 이며, 실패 3건은 Notes 의 기존 실패와 같습니다.

### Phase 3: 기본 tick 회차 소비
**Goal**: 기존 RED 3건을 통과시킵니다.

- [x] RED 3.1: 기존 RED 3건과 기간 마지막 회차 시험(다음 약속 없이 현재 약속을 consumed 로 닫음)은 GREEN 전에 실패를 확인했습니다. link 전에 worker 가 죽는 시험(같은 run 으로 회수)은 GREEN 뒤에 추가했고 처음 실행에서 통과했습니다. 따라서 이 시험은 RED 를 거치지 않았습니다. 같은 모양의 K06 시험(`test_manager_wakeup_recovery_pg.py`)을 옮겨 왔으며, 실패 단계는 `PostgresManagerWakeupClaims.link` 에서 `BaseException` 으로 tick 을 멈추는 방식입니다.
- [x] GREEN 3.2: 다음 파일로 구현했습니다.
  - 도메인: `ResponsibilityRound.next_commitment_id`(회차마다 고정되는 다음 약속 ID, 단위 시험 1건 RED 확인 뒤 GREEN).
  - 포트: `ManagerWakeupTargetPort`·`ManagerWakeupRunPort` 를 대상 타입에 대해 일반화하고 `ResponsibilityRoundTarget` 을 추가했습니다. 기존 `ManagerRecheck*Port` 이름은 그대로 둡니다. `ConsumeManagerWakeups` 는 대상 타입을 type parameter 로 받습니다.
  - 저장: `manager_responsibility_round_store.py` 에 회차 대상 해석기(소유자 조회, 현재 멤버십 재확인, 사람 세션으로 snapshot 읽기), handover(claim 만 attention), 회차 반영(claim 확인 단계, 접수자 세션 트랜잭션 하나에서 자식 업무 생성·서명 회차 기록·claim `done`)을 두었습니다. 서명은 `PostgresManagerDecisionRepository.record_responsibility_round_in_transaction` 이 기존 `_commit` proof 로 만듭니다.
  - runtime: `manager_round_runs.py`(멱등 키 `manager-wakeup:{commitment}:round`), `manager_round_consumer.py`, `require_private_round_context`(K06 재확인과 공용 검사 함수 `_model_free_profile` 사용), 정책 제공자의 `round` stage 무위임 처리, `runtime.py` 조립과 driver 분기, tick 보고 키 `manager_rounds_configured`.
  - 시험 정리 목록 `test/conftest.py` 의 `_DB_TABLES` 에 새 표를 추가했습니다.
- [x] 독립 검증(verify 하위 에이전트)의 발견 사항 가운데 4건을 이 커밋에서 고쳤습니다.
  - F4: link 전에 worker 가 죽은 뒤 재claim 단계에서 접수자의 권한 상실이 확인되면, claim 은 `run_id` 없이 attention 이 됩니다. 이때 남은 회차 run 이 `InvalidValue` 로 실패했습니다(K06 재확인은 정상 종료). claim 확인 단계가 `run_id` 없는 attention claim 을 '닫힘'으로 끝내도록 고쳤습니다. 시험 `test_an_unlinked_round_run_ends_quietly_after_its_acceptor_lost_access` 로 RED(run `failed`)를 확인한 뒤 고쳤습니다.
  - F6: 접수자 세션 안에서 검토를 읽지 못하면 run 이 실패하고, 나중에 `run_ended_unapplied` 로 넘어갔습니다. 이제 쓰기 트랜잭션 전에 권한과 검토 읽기를 확인하고, 실패하면 같은 run 에서 `owner_access_lost` 로 넘깁니다.
  - F3: 회차 트랜잭션이 약속을 먼저 잠그고 기록 함수가 부모를 나중에 잠가, Phase 5 중지(부모 다음 약속)와 순서가 반대였습니다. 회차 트랜잭션이 부모를 `FOR SHARE OF r` 로 먼저 잠그도록 바꿨습니다.
  - L1: Python 은 `clock_timestamp()` 로, 기록 함수는 그보다 뒤의 `clock_timestamp()` 로 회차를 골라 slot 경계에서 서로 다른 회차를 고를 수 있었습니다. 두 쪽 모두 `transaction_timestamp()` 를 쓰도록 바꿨습니다.
- [x] REFACTOR 3.3: K06 consumer 의 `_before_apply` 를 공용 함수로 추출하지 않았습니다. 재확인, 재판단, 회차의 claim 확인 단계는 닫는 방식이 서로 다릅니다(재확인 결과 표, 재판단 결과 표, 회차는 결과 표 없이 claim 만). 따라서 공용 함수로 묶으면 분기 인자가 늘어납니다. 단순화 하위 에이전트의 제안 14건 가운데 새 코드만 바꾸는 7건을 적용했습니다(P2 tick wakeup 단계 반복문, P5 포트의 PEP 695 문법, P6·P7 model-free 단계 표 `MODEL_FREE_STAGES` 1곳 관리와 위임 목적 변수 1개, P9 모듈 전용 함수 이름, P10 결과 값 분기, P12 K06 단계 조건 1번 검사). 기존 K06·K08-A 코드를 함께 바꾸는 4건(P1 조립 helper, P3·P4 claim 확인 공용화, P11 반환 타입 별칭)은 이 기능과 무관한 PG 시험을 다시 돌려야 하므로 별도 리팩터로 남깁니다. 나머지 3건(P8, P13, P14)은 효과가 작아 적용하지 않았습니다.
- [x] 품질 게이트: 최종 코드 기준으로 영향 PG 22개 파일 227 passed(회차 PG 14건 포함), 관련 단위 시험과 Clean Architecture 센서 220 passed 입니다. `verify:static` 과 같은 명령(`uv lock --check`, 전체 ruff check·format, 전체 mypy 763 files)도 모두 통과했습니다. 처음 실행에서는 새 단위 시험 파일의 import 순서 1건이 걸려 고쳤습니다.

### Phase 4: 자식 업무의 head 결정과 재확인·재판단(마이그레이션 0173~0176)
**Goal**: 자식 업무가 복사된 head 결정을 가지고 기존 K06 재확인, K08-A 재판단, K07 원천 사건 경로로 구동됩니다.

**Phase 4 착수 조사와 사용자 결정(2026-10-07).** 착수 전 조사 3건(DB 방어, 결정 저장소 규칙, 접수 근거를 일회 업무로 가정하는 읽는 곳)에서 승인된 설계로는 동작하지 않는 지점이 나왔습니다. 핵심은 보존 기간의 차이입니다. 반복 접수 snapshot 은 반복 기간 끝까지 보존되지만, 복사할 원본 plan 결정(`intent_draft` 주체)과 작업 증거의 업무 날짜는 비공개 대화 보존 기간을 따릅니다(시험 환경 기준 비공개 1시간, 반복 7일). 따라서 뒤 회차에서는 원본을 읽을 수 없습니다. 사용자는 다음 4가지를 결정했습니다.

| 번호 | 결정 | 내용 |
|---|---|---|
| D1 | 접수 때 고정 | 반복 접수 트랜잭션에서 원본 plan 결정 payload 전체와 업무 날짜를 접수 snapshot 에 함께 고정합니다. 서명 접수 함수가 원본 결정 행과 작업 증거로 두 값을 다시 확인합니다. 0173 이전에 접수된 부모는 고정 값이 없으므로, 그 회차는 자식 업무를 만들지 않고 사람 확인으로 넘깁니다. |
| D2 | 회차 시각 기준 이동 | 원본 plan 이 재확인(recheck) 행동이면, 원본의 '만든 시각에서 다음 확인까지의 간격'을 회차 시각에 더해 새 `next_check_at` 으로 씁니다. 다른 필드는 원본 그대로 둡니다. |
| D3 | 접수와 회차만 인용 | 자식 업무 결정의 basis 는 자식 업무, 반복 접수 snapshot, 회차 기록만 인용합니다. 원본 대화의 원천 자료는 인용하지 않습니다. |
| D4 | K07 포함 | 원천 자료 수신이 자식 업무의 재확인을 앞당기는 K07 경로를 이 Phase 에 넣습니다. 같은 책임의 자식들이 사건 correlation 을 공유하지 않도록 자식별 correlation 을 씁니다. |
| D5 | 회차 날짜 사용(4.4 착수 때 추가 결정) | D1 의 고정 날짜를 그대로 쓰면 모든 회차 자식 업무가 접수일 하루만 재확인합니다. 따라서 자식 업무의 업무 날짜는 그 회차 slot_at 의 한국 날짜로 씁니다. 회차 기록에 slot_at 이 있으므로 비공개 작업 증거가 필요 없습니다. D1 의 고정 날짜는 접수 근거 확인(0173)에만 남습니다. |
| D6 | 직원 답장 제외(4.4 착수 때 추가 결정) | F03 연락 준비는 일회 접수 업무만 읽으므로(`manager_contact_preparations.py` 의 `_require_reviewed_period`) 회차 자식 업무를 이름으로 가진 회신이 생길 수 없습니다. 따라서 0168 직원 답장 대상의 회차 분기는 이번 완료선에서 만들지 않고 공백으로 등재합니다. 연락 준비가 회차 자식에 닿으면 센서 시험이 실패합니다. |

Phase 4 는 다음 4단계로 나누고, 단계마다 마이그레이션 1개와 커밋 1개를 둡니다.

#### 4.1 접수 때 고정(0173)
- [x] RED: 반복 접수 PG 시험이 snapshot 의 `round_plan`(원본 plan 결정 payload)과 `business_date` 를 확인합니다. 서명이 유효해도 원본 결정과 다른 `round_plan`, 작업 증거와 다른 `business_date` 는 접수 함수가 거절합니다. 도메인 단위 시험은 두 값이 없는 snapshot(0173 이전 접수)을 허용하고 디코더가 왕복합니다.
- [x] GREEN: `0173_manager_responsibility_round_plan.sql`(`app.append_accepted_manager_responsibility` 를 0170 본문에서 시작해 두 값 확인만 추가). `ManagerAcceptedResponsibilitySnapshot` 의 선택 필드 2개, `accept_parent` 의 고정, `decode_parent_snapshot`.

#### 4.2 회차 head 복사와 monitoring 진입(0174)
- [x] RED: 회차 트랜잭션이 자식 업무 주체의 복사 결정을 append·select 하고, 자식 업무를 monitoring 으로 옮기며, `case_monitoring_recheck` 약속을 등록합니다. DB 는 회차 기록·snapshot·고정 plan·producer run 이 일치하지 않는 회차 handoff 결정, app 직접 INSERT, 같은 회차의 두 번째 복사 결정, 빈 문자열이나 null 인 handoff, 약속 없는 자식 업무 monitoring 진입을 거절합니다. 정책·실행 artifact 가 바뀌어 head 를 선택할 수 없거나 고정 plan 이 없으면, 자식 업무를 만들지 않고 claim 을 사유 코드와 함께 attention 으로 넘깁니다. 재확인 행동 plan 은 D2 로 시각을 옮깁니다. 정상 복사 시험은 제안, 재확인, 대기, 계산 4가지 plan 으로 실행합니다.
- [x] GREEN: `0174_manager_responsibility_round_head.sql`(`round_handoff_ref` 생성 열과 FK, 세 handoff 의 상호 배타 CHECK 와 handoff 값 모양 CHECK, 검증 트리거, `manager_decision_binding` WHEN 절, 접수자와 service 주체용 회차 handoff 조회 함수. 공유 정의는 최신 본문에서 시작), 결정 하위 타입, `_decode`·`_producer`·`_current_basis` 의 회차 분기, 회차 저장소의 복사·전환·약속 등록.

#### 4.3 자식 업무의 K06 재확인과 K08-A 재판단(0175)
- [x] RED: 자식 업무가 다음 tick 에 재확인되어 완료 기준을 만족하면 resolved, 자료가 없으면 대기, 접수자 권한 상실이면 인계됩니다. 원천 변화를 찾은 재확인이 K08-A 재판단을 예약하고, 재판단이 자식 업무의 다음 행동을 다시 고릅니다. 업무 날짜는 고정 값을 씁니다(4.3 커밋 시점. 4.4 의 D5 에서 회차 날짜로 바꿨습니다).
- [x] GREEN: `0175_manager_round_child_owner.sql`(자식 업무 소유자 조회. 반환 열을 바꾸면 기존 함수를 DROP 후 재생성해야 하므로 별도 함수로 둡니다), `PostgresManagerRecheckTargets` 의 회차 자식 분기. 재판단 저장소는 바꿀 필요가 없었습니다(9절 Notes).

#### 4.4 자식 업무의 K07 원천 사건(0176)
- [x] RED: 회차 날짜의 원천 자료 수신이 자식 업무의 재확인을 앞당기고, 사건을 자식 업무 자신의 correlation 으로 기록합니다. 다른 날짜의 수신은 자식 업무에 닿지 않고, 같은 검토의 두 자식 업무는 correlation 을 공유하지 않습니다. K06 재확인은 회차 날짜(D5)를 씁니다. 직원 답장(0168)은 D6 에 따라 이번에 넣지 않고, 연락 준비가 회차 자식 업무에 닿지 않는다는 센서 시험을 둡니다. RED 결과는 3 failed, 2 passed 입니다. 실패 3건은 수신 시험(`no_target`), 두 자식 시험(`no_target`, 처음에는 fixture 의 주기 단언 오류로 실패해 고친 뒤 다시 확인), 회차 날짜 재확인 시험(D1 날짜)입니다. 통과 2건은 다른 날짜 수신 시험과 D6 센서이며, 둘 다 현재 동작을 고정하는 시험입니다. 재판단 시험의 K07 전환은 GREEN 뒤에 바꿨으므로 RED 를 거치지 않았습니다.
- [x] GREEN: `0176_manager_round_child_source_events.sql`(0151 을 다시 정의하지 않고 같은 열의 회차 자식 조회 함수를 따로 둡니다. 9절 Notes), `SourceEventTarget.round_child` 와 `case:<자식 업무>` correlation, 회차 자식 업무의 업무 날짜 `round_business_date`(D5).

#### 공통
- [x] REFACTOR: 일회 접수의 결정 복사 코드와 공용 부분 추출(실제 중복이 있는 경우만). 4.2 단순화 검토의 S12 와 S13 을 적용했습니다(9절 Notes). S13 은 기능과 무관한 모듈 4개를 함께 고치므로 별도 작업으로 분리하는 안을 권했으나, 사용자가 이번 Phase 4 에서 적용하기로 결정했습니다(2026-10-07).
- [x] 품질 게이트(단계마다): 해당 PG, K06·K08-A·K07·결정 저장·업무 binding 영향 PG 회귀, `verify:static`. 공용 SQL 함수를 다시 정의한 단계는 그 함수의 기존 호출 시험을 모두 포함합니다.

### Phase 5: 부모 조회와 중지(마이그레이션 0177)
**Goal**: 점주가 부모 책임을 조회하고 중지할 수 있습니다.

- [ ] RED 5.1: 조회 DTO 의 다음 확인은 원장 active 약속 기준, 회차와 자식 업무 목록, 고정 범위 안내 키, 준비 상태. 중지 CAS(버전 불일치 409), 중지 뒤 tick 에서 새 회차 없음, 중지와 회차 처리 경합에서 한쪽만 성공, 재개 요청 거절, 다른 매장·권한 없는 사용자 거절.
  - Phase 2·3 검증에서 넘어온 항목(F2): 회차 claim 이 attention 이 되면(접수자 권한 상실, 회차 run 실패) 부모의 약속은 active 로 남고 새 회차가 열리지 않습니다. 지금은 이 상태가 사용자에게 보이지 않습니다. 따라서 조회 DTO 와 화면은 현재 회차가 사람 확인 상태이고 그 사유가 무엇인지 보여 줘야 하며, 그 상태에서도 중지가 동작해야 합니다. 권한을 되찾은 뒤 자동으로 다시 시도할지, 사람이 다시 접수해야 하는지는 Phase 5 계획 때 사용자 결정을 받습니다.
  - Phase 2·3 검증에서 넘어온 항목(F5): app 역할은 0145 의 UPDATE 권한으로 부모의 active 회차 약속을 직접 닫을 수 있습니다. 이 경우 새 약속을 만들 수 없으므로 반복 책임이 멈추기만 합니다. 중지 명령을 설계할 때 부모 약속을 닫는 쓰기를 서명된 함수로만 허용할지 함께 정합니다.
- [ ] GREEN 5.2: `0177_manager_responsibility_stop.sql`(fence·상태 CHECK·감사 트리거를 접수 부모의 중지에 한해 넓힘, 최신 본문에서 시작), 중지 use case, 조회·명령 API, OpenAPI 재생성.
- [ ] 품질 게이트: API·PG 시험, 반복 접수 PG 회귀(같은 감사 트리거를 씁니다), `verify:static`.

### Phase 6: 접수 결합과 화면
**Goal**: 준비되지 않은 환경에서 반복 접수를 막고, (Q3 에 따라) 화면을 연결합니다.

- [ ] RED 6.1: 회차 단계나 중지 명령이 조립되지 않으면 반복 접수가 `accepted` 가 아님. `.env.example` 키 parity. (화면 포함 시) 상세 화면의 상태·다음 확인·고정 범위 안내·중지 미리보기 vitest.
- [ ] GREEN 6.2: `parts.py` 접수 결합, `.env.example` 에 `MANAGER_RESPONSIBILITIES_ENABLED` 추가, (화면 포함 시) 상세 페이지·BFF·대화 화면 연결.
- [ ] 품질 게이트: 웹을 바꿨다면 `verify:sensors` 와 `verify:web`, 하네스 전체.

### Phase 7: 완료선 검증과 기록
- [ ] `verify:full` 1회(사용자 결정 2026-10-07). 실패하면 원인별로 기록하고, 이번 변경 원인이면 고친 뒤 다시 실행합니다.
- [ ] (화면 포함 시) 브라우저 critical flow: 검토 → 접수 → tick 회차 → 상세 조회 → 중지 → 다음 tick 회차 없음. 브라우저 DB 는 reset 하지 않고 전용 DB 를 씁니다.
- [ ] `TESTING.md` 절 추가, `implementation-status.json` 의 limitations 갱신(상태 승격은 증거 범위 안에서만), 다음 인계 문서.

## 6. 위험

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 공용 SQL 함수 재정의가 기존 조건을 지움 | 중간 | 높음 | C7. 함수마다 최신 본문에서 시작하고 diff 를 기록합니다. 기존 호출 시험을 영향 목록에 넣습니다 |
| tick 세션이 사람 GUC 없이 snapshot 을 읽지 못함 | 높음 | 중간 | K06 과 같은 순서(정의자 소유자 조회 → 멤버십 재확인 → 사람 세션 읽기)를 씁니다 |
| 회차 기록 함수의 proof 키를 tick 프로세스가 쓰지 못함 | 중간 | 중간 | Phase 2 RED 에서 먼저 확인합니다. 막히면 계획을 고치고 사용자에게 알립니다 |
| 중지와 회차 처리 경합 | 중간 | 높음 | 회차 기록과 다음 약속이 부모 `stop_epoch` 를 DB 에서 다시 확인합니다. 경합 시험을 Phase 5 에 둡니다 |
| 자식 업무 재확인 근거 만료 | 중간 | 중간 | 근거를 읽을 수 없으면 자식 업무를 만들지 않고 attention 으로 넘깁니다 |
| 회차 사이의 배포·정책 변경으로 복사한 head 를 선택하지 못함 | 높음 | 중간 | 회차 처리가 자식 업무를 만들지 않고 claim 을 attention 으로 넘기며 사유 코드를 남깁니다. Phase 4 RED 로 고정합니다 |
| 회차 handoff 가 결정 producer 경계를 넓힘 | 중간 | 높음 | 회차 기록·snapshot·초기 결정·producer run 4가지를 DB 트리거와 Python 양쪽에서 대조하고, 거절 경로를 PG 시험으로 고정합니다 |
| 범위 확장 | 중간 | 중간 | 1.3 절의 제외 항목을 화면과 응답에 표시하고, 이 완료선에서 새 업무 종류나 보고·음성으로 넓히지 않습니다 |
| 이미 있는 하네스 실패 3건이 `verify:full` 을 빨갛게 만듦 | 높음 | 낮음 | env 키는 Phase 6 에서 고칩니다. 보안 기준선과 이진 자산 상한은 Phase 7 전에 사용자 결정을 받습니다 |

## 7. 롤백

- Phase 1, 3, 6: 해당 커밋을 되돌립니다. 기능 플래그가 꺼져 있으면 tick 조립에서 빠집니다.
- Phase 2, 4, 5: 마이그레이션은 forward-only 입니다. 되돌릴 때는 새 마이그레이션으로 함수 본문을 직전 정의로 돌리고, 새 표는 비워 둔 채 남깁니다. 반복 접수는 C3 결합으로 자동으로 닫힙니다.

## 8. 진행 기록

- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100%
- Phase 4: 100%(4.1~4.4, 공통 REFACTOR 완료)
- Phase 5~7: 0%

## 9. Notes

- 이미 있는 하네스 실패(HEAD 6b70a39f): env 키 parity, 보안 기준선 11% 차이, 이진 자산 25.34MB. 앞의 것은 Phase 6 에서 고치고, 뒤의 두 가지는 사용자 결정이 필요합니다([P1 계획서](p1-reassess-binding-restore-plan-20261007.md) 7절).
- Phase 2·3 뒤 보안 기준선 차이는 12%(실측 950건, 기준 846건)입니다. 이번 변경이 security 표지 시험을 추가해 실측 수가 늘었습니다. 같은 기존 실패이며, 기준선을 다시 고정할지는 Phase 7 전에 사용자 결정을 받습니다. 4.2 뒤에는 15%(실측 969건, 기준 846건), 4.3 뒤에는 15%(실측 974건), 4.4 뒤에는 16%(실측 978건)입니다.
- `checkpoint retention sweep failed ...: UndefinedTable` 경고의 원인을 확인했습니다. 보존 정리 함수는 LangGraph saver 표(`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`)를 읽습니다(`src/infrastructure/runtime/checkpoint_retention.py:78-86`). 그런데 시험용 새 schema 에는 saver `setup()` 이 만드는 이 표가 없습니다(`test/conftest.py` 의 `_RUNTIME_DB_TABLES` 설명). 같은 경고가 이 작업 전의 Mac 증거 로그(`evidence/design-audit-handoff-20261007/phases/recurringround-red1/run.txt`)에도 있습니다. 따라서 회차 변경이 만든 결함이 아니라 시험 환경 조건입니다. 다만 이 경고는 tick 보고의 `errors` 에 `checkpoint-retention:` 표지를 남기므로, 그 tick 은 heartbeat 성공으로 기록되지 않습니다.
- Phase 5 중지 구현 때 지킬 순서: 회차 트랜잭션은 부모를 `FOR SHARE` 로 먼저 잠그고, 그 다음 현재 약속을 `FOR UPDATE` 로 잠급니다(F3 수정 뒤). 4.2 부터 회차 트랜잭션은 두 잠금을 가진 채 정책 advisory lock 과 `delegation-revocation` lock 도 기다립니다(head 선택 검증의 `review_binding`). 따라서 중지 명령은 부모를 먼저 잠그고 갱신한 뒤 active 약속을 새 statement 로 취소해야 하며, 정책 확인도 부모 잠금 뒤에 해야 합니다. 그렇지 않으면 교착이 생기거나, 회차가 같은 순간에 만든 다음 약속을 중지가 놓칠 수 있습니다. Phase 5 의 경합 시험으로 확인합니다.
- 독립 검증의 F1(0139 의 결정 proof 검증 함수 `search_path` 에 `pg_temp` 가 없음)은 이번 변경 전부터 있던 정의이며, 별도 작업으로 분리한 `pg_temp` 전수 점검의 범위입니다.
- 회차 기록 함수는 `round_id` 를 다시 계산하지 않습니다. DB 에 uuid v5 함수가 없기 때문입니다. 회차의 중복은 회차 키 UNIQUE 와 `commitment_id` UNIQUE 가 막으므로, `round_id` 는 서명된 접수자 세션이 정하는 식별자로 둡니다.
- 4.1 독립 검증에서 높음·중간 발견은 없었습니다. 낮음 발견 가운데 4.2 이후에 다룰 항목은 다음과 같습니다.
  - 서명 접수 함수는 `initial_decision_id` 를 결정 행의 주체 필드(초안, 초안 버전, producer run, 매장)로 확인합니다. 그러나 `agent_intent_publication_items.initial_decision_id` 와 대조하지는 않습니다. 이 형태는 0140 의 일회 접수와 0170 에서 이어진 것입니다. Python 은 publication item 으로 원본 결정을 고르므로 정상 경로에서는 같은 결정이 고정됩니다. 서명 키를 가진 호출자가 같은 초안 버전의 다른 결정을 지정하는 경우만 남으며, 이를 막으려면 접수 함수를 다시 정의해야 합니다. 같은 초안 버전에 intent_draft 결정이 여러 개 생기는지 확인한 뒤, 접수 함수를 다시 정의하는 다음 기회에 함께 고칩니다.
  - 고정 plan 은 비공개 결정의 메타데이터를 운영 보존 기간(최대 365일) 동안 snapshot 에 남깁니다. 이것은 D1 의 결정입니다. 다만 이 snapshot 표를 지우는 코드는 아직 없으므로, K15 삭제 범위에 넣을지 결정이 필요합니다.
  - 고정 plan 의 디코드는 현재 코드의 `MANAGER_WORKLOAD_ROUTES` 를 따릅니다. 따라서 업무 경로를 목록에서 빼는 변경은 고정 plan 을 가진 부모를 함께 점검해야 합니다. 4.3 부터는 이미 열린 자식 업무의 재확인도 snapshot 전체를 디코드하므로 같은 영향을 받습니다. 이 실패는 `PermissionDenied` 가 아니므로 즉시 인계되지 않고 claim 의 일반 오류 경로로 갑니다(코드를 읽고 추정했으며 시험하지 않았습니다).
  - `round_plan` 비교는 결정 저장소의 `_payload` 직렬화에 의존합니다. 이 함수는 이름이 private 이지만 이제 0173 의 jsonb 비교가 의존하는 계약입니다. 코덱 단위 시험이 두 직렬화의 일치를 고정합니다. 4.2 의 회차 복사도 같은 계약에 의존합니다. 0174 트리거가 복사 결정 payload 를 고정 plan 과 jsonb 로 비교하기 때문입니다. 따라서 접수와 회차 사이에 `_payload` 의 키 규칙이나 `ManagerNextAction` 필드가 바뀌면 회차는 쓰기 단계에서 실패합니다. 운영 배포에서는 artifact 변경이 먼저 `round_runtime_changed` 로 사람에게 넘기지만, `executable_digest` 를 고정한 환경에서는 run 실패로 드러납니다.
- 4.1 단순화 검토를 반영해, 원본 결정 불일치 단위 시험이 plan 을 `pytest.raises` 밖에서 만들도록 고쳤습니다. 따라서 plan 생성 실패로 시험이 공허하게 통과하는 경우가 없습니다. 또한 작업 증거가 업무 날짜를 정하지 않는 접수(null 고정)의 PG 시험을 추가했습니다.
- 4.2 구현에서 계획과 달라진 점은 다음과 같습니다.
  - 자식 업무가 약속 없이 monitoring 에 들어가는 것을 막는 새 지연 트리거는 만들지 않았습니다. 회차는 자식 업무를 detected 에서 monitoring 으로 바로 옮기는데, 이 전이는 0151 의 지연 트리거(`manager_case_source_wait_matches_ledger`)가 이미 원장 약속을 요구합니다. PG 시험이 약속 등록을 빼면 회차 전체가 23514 로 롤백되는 것을 확인합니다.
  - 회차당 복사 결정 1개를 위한 부분 UNIQUE 색인은 넣었다가 뺐습니다. 검증 트리거가 `decision_version=1` 을 요구하고, 자식 업무는 회차마다 1개이며, 기존 `UNIQUE(subject, decision_version)` 가 같은 자식의 두 번째 1번 결정을 막습니다. 따라서 그 색인은 발화할 경로가 없었습니다. PG 시험은 두 번째 복사 결정이 검증 트리거에서 거절되는 것을 확인합니다.
- BEFORE 트리거에서는 저장 생성 열(`producer_handoff_ref`, `responsibility_handoff_ref`, `round_handoff_ref`)이 아직 계산되지 않아 NULL 입니다. 따라서 0174 의 검증 트리거는 payload 키를 읽습니다. 같은 이유로 0170 의 부모 결정 검증 트리거에 있는 `NEW.producer_handoff_ref IS NULL` 조건은 항상 참입니다. 0174 가 추가한 CHECK(`decision_single_handoff`)는 생성 뒤에 평가되므로, 세 handoff 의 상호 배타는 이제 이 CHECK 가 보장합니다.
- 회차가 쓰기 전에 사람에게 넘기는 사유 코드는 3가지입니다. 고정 plan 이 없는 접수(0173 이전)는 `round_plan_unavailable`, 위임 정책이나 authorization digest 가 바뀐 경우는 `round_policy_changed`, 실행 artifact·모델·프롬프트·도구 묶음이 바뀌었거나 plan run 을 확인할 수 없는 경우는 `round_runtime_changed` 입니다. 이 판정은 쓰기 전 검사에서만 예외를 사유로 바꿉니다. 쓰기 단계의 거절은 결함이나 경합이므로 run 실패로 드러납니다.
- 4.2 시점에는 자식 업무의 재확인 소유자 조회(`app.manager_recheck_owner`, 0153)가 반복 책임 자식을 찾지 못했습니다. 이 함수는 일회 접수 snapshot 만 조인하기 때문입니다. 그 결과 접수자가 권한을 가지고 있어도 자식 업무가 `owner_access_lost` 로 인계되었습니다(4.3 RED 에서 확인). 4.3 의 0175 가 이 상태를 해결했습니다.
- 4.2 독립 검증에서 중간 발견 2건을 고쳤습니다.
  - M1: 빈 문자열 `round_handoff_ref` 는 결정의 바인딩 검증과 handoff 검증을 모두 건너뛰었습니다. 빈 문자열은 NULL 이 아니므로 일반 바인딩 트리거의 WHEN 절이 실행되지 않습니다. 반면 handoff 트리거, 생성 열, FK 는 NULLIF 로 빈 문자열을 NULL 로 바꾸므로 역시 실행되지 않습니다. 업무 binding 트리거(`manager_business_capability_binding`)만 실행됩니다. 0170 의 `responsibility_handoff_ref` 에도 같은 틈이 있었습니다. 따라서 0174 에 CHECK(`decision_handoff_not_blank`)를 추가해, 세 handoff 키가 있으면 빈 문자열이 아닌 JSON 문자열이어야 한다고 정합니다. 이 CHECK 는 재검증 R3 도 함께 막습니다. JSON null 인 `round_handoff_ref` 는 일반 결정으로 검증되어 저장될 수 있었지만, 저장 뒤에는 `_decode` 가 키의 존재로 회차 결정 타입을 골라 디코드에 실패했습니다. 정상 payload 는 None 인 `producer_handoff_ref` 를 지우고(`_payload`), 나머지 두 키는 하위 타입에서 필수이므로 이 규칙을 이미 따릅니다. `producer_handoff_ref` 빈 문자열은 0140 트리거가 NULLIF 없이 uuid 로 변환하므로 원래부터 22P02 로 거절되었습니다. PG 시험이 각 경우를 확인하고, CHECK 로 거절되는 경우는 제약 이름까지 확인합니다.
  - M2: 정상 복사 PG 시험은 제안 plan 1가지만 실행했습니다. 따라서 재확인(D2 시각 이동), 대기(`wait_condition_ref`), 계산(`arguments_ref`) 분기는 DB 트리거와 함께 실행된 적이 없었습니다. 이제 시험 모델이 plan 단계에서 4가지 행동을 답하도록 정상 복사 시험을 나눕니다. 재확인 plan 은 자식 업무의 `next_check_at` 과 원장 약속이 `회차 시각 + (원본 next_check_at - 원본 created_at)` 인지 확인합니다.
- 4.2 독립 검증의 낮음 발견 가운데 다음 항목은 고치지 않고 기록합니다.
  - L1: 쓰기 전 검사의 예외 분기와 도구 허용 분기를 실행하는 시험이 없습니다. PG 시험은 `review_binding` 의 반환값을 바꾸므로 비교 분기만 지납니다. 또한 사유 코드가 의미와 다른 경우가 3가지 있습니다. 정책 버전 3종의 변경은 `round_runtime_changed`, 지시·도구 profile 의 코드 변경은 `round_policy_changed`, 접수자 멤버십의 짧은 경합 상실은 `round_policy_changed` 로 기록됩니다. 사유 코드는 Phase 6 화면에 표시되므로, Phase 6 전에 매핑을 다시 정합니다.
  - L2: `_hold_reason` 은 결정 저장소의 private 메서드 `_producer` 를 부릅니다. 같은 infrastructure 레이어 안이므로 의존 규칙 위반은 아닙니다. 다만 `_producer` 의 계약을 바꾸면 회차의 쓰기 전 검사도 함께 바뀝니다.
  - L3: 0174 트리거는 basis 항목의 버전, 관측 시각, 만료 시각과 `manager-event:` 참조의 실재를 확인하지 않습니다. 또한 `decision_id` 의 결정적 값과, head 의 `next_check_at` 이 자식 업무의 값과 같은지도 확인하지 않습니다. 서명 키를 가진 호출자가 이 값을 바꾸면 head 는 dispatch 검증에서 거절되므로, 결과는 효과가 아니라 그 자식 업무의 선택 실패입니다. D3 의 '원본 대화를 인용하지 않는다'는 DB 에서 `manager-event:` 접두어 수준까지만 보장됩니다. 그래도 basis 를 전혀 확인하지 않는 0140 의 일회 접수보다 엄격합니다.
  - L5: 회차 handoff 조회 함수(`app.manager_responsibility_round_handoff_metadata`)는 부모의 중지 상태를 보지 않습니다. 따라서 부모를 중지해도 snapshot 이 만료되기 전에는 자식 head 의 선택과 basis 확인이 통과합니다. 자식 업무를 함께 멈출지는 Phase 5 에서 정합니다. 4.3 의 자식 업무 소유자 조회(0175)도 부모 상태를 보지 않으므로 같은 결정의 대상입니다. 또한 이 함수는 접수자와 service 주체만 읽을 수 있으므로, 4.3 의 자식 업무 재판단은 접수자 세션에서 실행해야 합니다. 재판단 run 은 접수자로 실행되므로 이 조건을 만족합니다.
- 4.2 독립 검증의 L6(`start_round_case_monitoring` 의 범위 검사가 자기 자신과 비교함)은 단순화 S10 으로 고쳤습니다. 이제 회차의 tenant 를 기대값으로 받습니다. 매장은 `ResponsibilityRound` 에 없으므로 자식 업무의 값을 넘기며, 실제 매장 범위는 CAS 의 scope 가 지킵니다.
- 4.2 단순화 검토에서 S1, S2, S3, S4, S6, S7, S8, S10, S15, S19 를 반영했습니다. 특히 S1 로 Python 이 바꾸는 필드 목록이 0174 트리거의 `copied` 배열과 같은 14개가 되었습니다. 따라서 고정 plan 의 `stop_epoch` 가 0 이 아니면 DB 보다 Python 이 먼저 거절합니다. S12(일회 접수와 회차의 Case 복사 필드)와 S13(`decision.accepted` 감사 이벤트 생성)은 4.3 의 K08-A 자식 업무 결정까지 본 뒤 Phase 4 공통 REFACTOR 에서 다룹니다. S14(정책 binding 변환 10곳)는 별도 작업입니다.
- 4.2 리뷰 항목의 처리 위치는 다음과 같습니다. 독립 검증 L4 는 'Phase 5 중지 구현 때 지킬 순서' 항목에, L7 은 4.1 의 `_payload` 계약 항목에 반영했습니다. L8 은 C5 행과 4.2 GREEN 줄을 고쳐 반영했습니다. 단순화 제안 가운데 S5(`open_round` 분기 평탄화), S9(`_current_basis` 의 상수 사용), S11(`review_binding` 반환 타입), S16(시험의 `COPY_FIELDS` 공유), S17(0174 의 interval 비교), S18(0174 의 basis 참조 묶기)은 적용하지 않았습니다. S5 는 읽기 이득이 작고, S9 는 일회 접수 분기와 함께 바꿀지 판단이 필요하며, S11 은 기존 호출처 3곳의 mypy 범위가 넓어집니다. S16 은 두 시험이 Python 과 DB 계약을 독립적으로 확인하도록 남기고, S17·S18 은 지금 식이 정확하고 기존 마이그레이션의 표기 관례와 같습니다.
- 재검증 R5: 0174 트리거의 producer run 불일치 조건을 직접 실행하는 변조 시험은 없습니다. 이 시험은 같은 업무에 유효한 다른 plan run 을 만들어야 하고, 업무 소유자 트리거가 먼저 다른 메시지로 거절할 수 있습니다. 따라서 조건은 코드 검토로만 확인했으며, 회차 handoff 를 다시 정의하는 다음 기회에 시험을 추가합니다.
- 4.3 구현 기록입니다.
  - 재판단 저장소는 바꿀 필요가 없었습니다. K08-A 의 claim 과 대상 해석은 K06 과 같은 `PostgresManagerRecheckTargets` 를 쓰므로 0175 분기를 그대로 받습니다. 재판단 run 은 접수자로 실행되므로 4.2 의 `_current_basis` 회차 분기가 회차 handoff 조회 함수를 읽을 수 있습니다. 또한 4.2 가 복사한 head 가 있으므로 재판단 `load` 의 head 조건도 만족합니다. 새 재판단 결정은 handoff 가 없는 일반 결정이므로 기존 바인딩 트리거와 0171 업무 binding 트리거를 그대로 거칩니다.
  - 4.3 커밋 시점의 자식 업무 업무 날짜는 snapshot 에 고정한 값(D1)이었습니다. 4.4 에서 D5 에 따라 회차 날짜로 바꾸었습니다. 두 시점 모두 작업 증거를 다시 읽지 않으며, 시험이 `work_evidence_business_dates` 호출을 거절하도록 바꿔 확인합니다.
  - 0175 는 0153 과 같은 열을 돌려줍니다. 자식 업무와 회차 기록은 `UNIQUE(tenant_id, case_id)` 로 1:1 이고 회차 기록은 변경할 수 없으므로, 접수자 세션의 다시 읽기는 `case_id` 와 snapshot 으로 회차를 고정합니다.
  - 배포 순서: Python 은 일회 접수 조회가 0행이면 0175 함수를 부릅니다. 따라서 0175 가 없는 DB 에서는 일회 접수 업무의 권한 상실이 `UndefinedFunction` 반복으로 바뀝니다. 보조 DB(`storeos_dev`, `live`, `qa`)를 포함해 0175 를 코드보다 먼저 적용해야 합니다.
  - 시험 DB 에서 알게 된 점: 시험 fixture 는 `public` schema 만 다시 만들고 `app` schema 의 함수는 남깁니다. 따라서 커밋 전에 마이그레이션 함수의 반환 열을 바꾸면 다음 세션의 `CREATE OR REPLACE` 가 실패합니다. 이번에는 시험 DB(`storeos_k05`)에서 이전 함수를 한 번 DROP 했습니다.
- 4.3 독립 검증에서 높음·중간 발견은 없었습니다. 낮음 발견 가운데 고치지 않고 기록하는 항목은 다음과 같습니다.
  - F2: snapshot 이나 회차 기록이 만료되면 0175 가 0행을 돌려주므로, 자식 업무가 `owner_access_lost` 라는 실제와 다른 사유로 인계됩니다. 일회 접수도 같은 동작이지만, 반복 책임은 접수 보존이 `ends_at` 이상만 보장되므로 마지막 회차의 자식 업무에서 더 쉽게 생깁니다. 결과 방향은 사람 확인이므로 안전합니다. 다만 사유 코드는 Phase 6 화면에 표시되므로, Phase 6 전에 보존 여유나 사유 코드를 정합니다.
  - F6: 재판단 시험은 자식 업무의 다음 재확인을 앞당기려고 `_force_due`(replica 모드로 트리거를 끄고 시각만 옮김)를 씁니다. 4.4 에서 자식 업무의 K07 앞당김이 생기면 그 경로로 바꿉니다.
  - F8: 다음 경로는 시험하지 않았습니다. snapshot·회차 기록 만료 뒤 재확인과 재판단, 부모 중지 뒤 자식 업무(Phase 5), 재판단의 인계·재예약, 재확인 횟수 상한, F03·F06 자식 업무(반복 접수 fixture 는 F05 1종)입니다.
- 새 시험 파일 2개(`test_manager_round_head_pg.py`, `test_manager_round_child_recheck_pg.py`)는 `security` 표지를 가지므로 보안 기준선 차이(기존 실패)의 실측 수가 늘어납니다.
- 4.4 구현 기록입니다.
  - 0151 의 `app.manager_source_event_targets` 를 다시 정의하지 않고 별도 함수(`app.manager_round_child_source_event_targets`, 0176)를 두었습니다. 회차 자식임을 알리려면 반환 열이 하나 더 필요한데, `CREATE OR REPLACE` 는 `RETURNS TABLE` 열을 바꿀 수 없습니다. 또한 시험 fixture 는 `app` schema 함수를 남긴 채 모든 마이그레이션을 다시 적용하므로, 0151 이 옛 반환 열로 다시 실행되면 다음 세션부터 실패합니다. 따라서 0175 와 같은 이유로 같은 열의 별도 함수를 두고, Python 이 그 행을 회차 자식으로 표시합니다. 계획의 '최신 본문에서 시작' 조건은 공용 정의를 바꾸지 않으므로 해당하지 않습니다.
  - 회차 자식의 사건 correlation 은 `case:<자식 업무>` 입니다(D4). `_current_basis` 는 모든 Case 에 대해 `case:<업무>` correlation 의 원천 사건을 이미 읽으므로, 자식 업무의 basis 에 자기 사건만 들어갑니다. 일회 접수 업무의 correlation(`intent_draft:<지시>`)은 바꾸지 않았습니다.
  - Python 의 `round_business_date` 와 0176 의 `timezone('Asia/Seoul', o.slot_at)::date` 는 같은 규칙을 두 곳에서 계산합니다. 단위 시험이 KST 자정 경계를, PG 시험이 0176 과 재확인 run 의 날짜가 같은지를 확인합니다.
  - 배포 순서: Python 은 F05 원천마다 0176 함수를 부릅니다. 따라서 0176 이 없는 DB 에서는 매출·원가 원천 사건 처리 전체가 실패합니다. 0175 와 함께 코드보다 먼저 적용해야 합니다.
  - 4.3 독립 검증 F6 을 반영해, 재판단 시험은 `_force_due` 대신 K07 앞당김으로 자식 업무의 재확인을 앞당깁니다.
  - 두 자식 시험은 5분 주기와 이미 지난 첫 slot 을 써서 두 번째 회차를 빨리 엽니다. `declared_window` 는 메시지를 만들 때 DB 시계로 시작 시각을 '그 시각 - 240초'로 정하므로, 둘째 slot 은 메시지 생성 60초 뒤입니다. 따라서 메시지 생성부터 첫 회차 tick 까지(해석, 검토, 접수, worker 생성)가 60초 안에 끝나야 회차 번호가 0, 1 이 됩니다. 넘기면 놓친 slot 이 합쳐져 회차 번호가 1, 2 가 되고, `[0, 1]` 단언에서 실패하므로 조용히 통과하지는 않습니다. 두 번째 회차의 run 은 한 tick 에서 연결되고 다음 tick 에서 실행될 수 있으므로 최대 3 tick 을 돕니다.
- 4.4 독립 검증에서 높음 발견은 없었습니다. 처리한 항목은 다음과 같습니다.
  - F1(중간): D5 가 Q1 '고정 범위'의 설명과 Phase 5·6 의 '같은 범위를 반복 확인합니다' 안내와 어긋났습니다. Status, 1.3, C2, Q1 뒤 후속 결정 문단, 시험 전략, 4.3 RED 를 고쳤습니다. 안내 문구 자체는 Phase 5 RED 5.1 의 안내 키에서 정합니다. 검토 화면이 검토 때의 업무 날짜(D1)를 보여 주는지는 확인하지 않았으므로, 그 화면을 고칠지도 Phase 5·6 에서 함께 봅니다.
  - F2: 4.4 의 RED·GREEN 줄을 실제 구현(별도 함수, 0168 제외)으로 고쳤습니다.
  - F3: 두 자식 시험의 시간 여유 서술을 고쳤습니다(위 항목).
  - F5: K07 앞당김의 재확인 시각은 '이동 시각 + 1초'이고 tick 은 원천 사건 단계 바로 뒤에 wakeup 단계를 실행합니다. 따라서 원천 단계 뒤 claim 까지 1초 넘게 걸리면 앞당긴 재확인이 같은 tick 에서 실행됩니다. 기존 `_next_round` 는 결과 수 기준을 앞당긴 tick 뒤에 세므로 이 경우를 처리하지 못했습니다. 이번 변경은 `_next_round` 에 기준 결과 수를 넘기는 선택 인자를 더하고, 새 수신 시험과 재판단 시험이 앞당기는 tick 전에 기준을 세도록 했습니다. 새 수신 시험은 앞당긴 약속을 active 상태가 아니라 `source-event:` 출처로 찾습니다. 기존 K07 시험의 호출은 바꾸지 않았습니다.
  - F6: 재판단 시험이 새 결정 basis 에 K07 사건(`manager-event:<사건>`)이 들어가는지 확인합니다.
- 4.4 독립 검증의 낮음 발견 가운데 고치지 않고 기록하는 항목은 다음과 같습니다.
  - F4: 두 slot 이 한국 자정을 사이에 두면(하루 중 5분 구간) 두 자식 시험의 기대 집합이 자식 1개로 줄어듭니다. 이때 시험은 '다른 날짜의 자식에는 닿지 않는다'만 확인하고 통과합니다.
  - F8: 0176 은 접수자의 멤버십을 확인하지 않으므로, 접수자가 권한을 잃은 뒤에도 K07 이 회차 자식 업무의 재확인을 앞당깁니다. 그 결과는 다음 tick 의 K06 인계(`owner_access_lost`)이며 비공개 자료를 읽지 않습니다. 0151 도 멤버십을 확인하지 않는 같은 동작입니다.
  - F9: 영수증 1건의 대상 수에는 상한이 없습니다. 반복 주기의 최솟값은 300초이므로, 5분 주기 책임의 자식 업무가 하루 동안 열린 채 남으면 그날의 영수증 1건이 최대 288개의 사건과 재확인 이동을 만들 수 있습니다(추정, 측정하지 않았습니다). D5 는 이 범위를 하루로 줄입니다. 짧은 주기를 제품에서 허용할지 정할 때 함께 봅니다.
  - F10: D6 센서는 연락 준비의 `_require_reviewed_period` 입구만 감시합니다. 0168 조회에 회차 분기를 직접 추가하거나, 그 메서드를 거치지 않는 새 연락 준비 경로는 감지하지 못합니다. 0168 을 고칠 때 회차 자식 회신 시험을 따로 둡니다.
  - F11: 작업 증거가 날짜를 정하지 않은 반복 검토도 회차 날짜를 받습니다. 시험은 이 경우를 실행하지 않습니다. Q1 뒤 후속 결정 문단에 적었습니다.
- Phase 4 공통 REFACTOR 기록입니다.
  - S12: `accepted_case_head`(`src/domain/entities/manager_next_action.py`)가 일회 접수와 회차가 plan 을 업무의 첫 head 로 복사할 때 공통으로 바꾸는 필드(주체, 식별자, 시각, basis, 접수 키 아래의 ref 3개, 대체 대상)를 정합니다. 값을 모두 키워드로 받아 `replace` 를 한 번만 부르므로, mypy 의 dataclass 검사가 유지되고 중간 객체 검증(재확인 plan 의 `next_check_at` 이 새 `created_at` 보다 늦어야 함)에 걸리지 않습니다. 회차의 대체 대상은 `snapshot.initial_decision_id` 대신 `plan.decision_id` 이며, 두 값은 `_validate_frozen_round_plan` 이 같게 보장합니다.
  - S13: `decision_audit_event`(`src/infrastructure/persistence/manager_decision_repository.py`)가 `decision.accepted` 감사 이벤트를 만듭니다. `_audit` 와 DB 트리거가 결정과 대조하는 필드(scope, 버전, payload, 시각, 정책)는 결정에서만 읽습니다. 호출처는 plan 발행, 일회 접수, 반복 접수, K08-A 재판단, 회차 5곳이며, 이미 저장된 감사 이벤트의 `event_id` 생성 방식은 그대로입니다.
  - 독립 검증에서 높음·중간 결함은 없었습니다. L1(새 함수 docstring 이 일회 접수 트리거도 ref 3개를 확인한다고 잘못 적음)은 고쳤습니다. L2: 일회 접수의 감사 이벤트가 이제 `action.scope` 를 쓰므로, 초안 scope 와 plan scope 가 다른 가상의 경우 거절 지점이 Python 의 `CrossTenantAccess` 에서 DB 트리거(0142 의 매장 비교)로 바뀝니다. 두 scope 가 달라지는 경로는 찾지 못했습니다. L3: 새 감사 함수는 `actor_kind="product_user"` 를 고정하므로 서비스 주체의 감사에는 쓸 수 없습니다. 이전 5곳도 같은 상수였습니다.
  - 단순화 검토의 P1(매개변수 이름 `acceptance_key`), P2·P3(새 시험의 표현)을 적용했습니다. P4~P8 은 효과가 작거나 이번 변경 밖의 줄을 고쳐야 하므로 적용하지 않았고, P9~P14 는 권장되지 않았습니다.
- Phase 5 착수 조사에서 확인한 사실입니다(2026-10-07, 사용자 결정 대기). 실행 digest 는 `src` 트리 전체의 해시이고(`src/infrastructure/runtime/executable_digest.py`), 배포 manifest 는 모든 artifact 에 그 배포의 digest 를 찍으며(`src/infrastructure/runtime/artifact_manifest.py:75`), artifact 조회기는 현재 manifest 의 artifact 만 찾습니다(`src/infrastructure/runtime/artifacts.py:191-226`). 회차의 쓰기 전 검사는 고정 plan 의 producer run identity 로 실행 binding 을 다시 풀고 pin 5개를 비교합니다. 따라서 `src` 를 바꾼 배포 뒤에는 모든 반복 책임이 다음 회차에서 `round_runtime_changed` 로 사람 확인에 멈추고, 멈춘 책임을 다시 시작할 경로는 없습니다. 이 동작은 C5 의 '바뀌면 사람 확인'이 정한 것이지만, 그 빈도가 '배포마다'라는 점은 승인 때 적지 않았습니다. 따라서 C5 를 다시 정할지 Phase 5 착수 전에 사용자 결정을 받습니다.
