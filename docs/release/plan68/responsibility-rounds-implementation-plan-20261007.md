# 구현 계획: 반복 책임 회차, 조회, 중지

**Status**: 승인(2026-10-07). 사용자 결정: Q1 고정 범위, Q2 plan 결정 복사로 head 까지, Q3 API 와 웹 상세 화면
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

- [ ] 기존 RED 시험 `test/integration/test_manager_responsibility_rounds_pg.py` 3건이 통과합니다.
- [ ] 자식 업무가 복사된 head 결정을 가지고, 실제로 K06 재확인을 거쳐 완료되거나 사람에게 인계되는 PG 시험이 통과합니다.
- [ ] 자식 업무의 원천 자료가 바뀌면 기존 K08-A 재판단이 그 자식 업무의 다음 행동을 다시 고르는 PG 시험이 통과합니다.
- [ ] 회차 사이에 정책이나 실행 artifact 가 바뀌어 복사한 head 를 선택할 수 없으면, 자식 업무를 조용히 실패시키지 않고 사람 확인으로 넘기는 PG 시험이 통과합니다.
- [ ] 부모 중지 뒤 다음 tick 에서 새 회차와 새 자식 업무가 생기지 않는 PG 시험이 통과합니다.
- [ ] DB 가 app 역할의 직접 SQL 로 만든 회차 기록, 자식 업무, 다음 회차 약속을 거절합니다.
- [ ] 회차 소비 단계와 중지 명령이 조립되지 않은 환경에서는 반복 접수가 `accepted` 로 응답하지 않습니다.
- [ ] 완료선 끝에서 `verify:full` 1회와 해당 브라우저 critical flow(화면을 포함하는 경우)를 실행합니다.

### 1.3 이 완료선이 하지 않는 것

다음은 이 완료선의 범위 밖이며, 화면과 응답에서 지원하지 않는다고 표시합니다. 범위에서 지우는 것이 아니라 뒤 작업으로 남깁니다.

- 중지한 책임의 재개(resume). 재개 요청은 '지원하지 않음'으로 거절합니다. 재개 계약(새 검토 revision 인지, 같은 검토의 새 제어 영수증인지)은 재개 작업에서 정합니다.
- 부모 STOPPED 확정과 자식 업무의 일괄 제어. 이 완료선의 중지 결과는 '중지 요청됨'이며, 진행 중인 자식 업무는 각 업무 화면의 기존 중지·인계 경로를 씁니다(PLAN_68A:443-444, K10).
- 회차별로 다른 업무 기간을 맡는 반복(예: 매주 새 근무 주). 사용자가 고정 범위를 골랐으므로(Q1) 접수 결과와 화면에 '같은 범위를 반복 확인합니다'를 표시합니다.

승인 질문에는 '자식 업무의 모델 재판단 제외'가 함께 적혀 있었습니다. 그러나 사용자가 Q2 에서 고른 선택지는 'head 를 복사해 모델 재판단까지 기존 경로로 동작하게 한다'입니다. 따라서 Q2 선택을 우선해 자식 업무의 K08-A 재판단을 이 완료선에 넣습니다(2026-10-07).

## 2. 계약 결정

조사 3건(wakeup 소비 경로, 부모 데이터 모델, 자식 Case 생성 경로)의 결과를 근거로 합니다. 조사 보고서는 이 세션의 scratchpad 에 있고, 핵심 근거는 아래 표에 파일과 줄 번호로 옮깁니다.

| 번호 | 결정 | 근거 | 대가 |
|---|---|---|---|
| C1 | 회차 처리는 부모 행을 쓰지 않습니다. 회차 기록과 wakeup 원장에만 씁니다. 회차 키는 `(tenant, responsibility_id, snapshot_id, stop_epoch, ordinal)` 입니다. 부모의 `wakeup_ref` 는 접수 때 등록한 첫 약속의 증거로 남고, 현재 다음 확인 시각은 원장의 active 약속에서 읽습니다. | 접수 부모의 UPDATE 는 3곳에서 막혀 있습니다(`0139:608-613`, `0170:93-96`, `0170:341-342`). 회차 키에 acceptance 와 ordinal 을 넣어야 한다는 계약이 코드 주석에 있습니다(`manager_recurring_intent.py:81-82`). | 조회와 화면이 `wakeup_ref` 를 현재 약속으로 읽으면 틀린 시각을 보여 줍니다. 따라서 조회 시험으로 원장 기준임을 고정합니다. |
| C2 | 고정 범위(사용자 결정 Q1). 모든 회차가 접수 때 검토한 같은 범위를 다시 확인합니다. 회차 시점에 접수 근거를 읽을 수 없으면 자식 업무를 만들지 않고 사람 확인으로 넘깁니다. | schedule 에는 업무 기간 필드가 없습니다(`manager_recurring_intent.py:20-40`). 기존 K06 재확인도 접수 근거의 같은 날짜를 읽습니다(`manager_wakeup_store.py:303-306`). | '매주 새 근무 주' 같은 요청을 표현하지 못합니다. 화면과 접수 결과에 표시합니다. |
| C3 | 반복 접수는 회차 소비 단계와 중지 명령이 조립된 경우에만 `accepted` 로 응답합니다. 그렇지 않으면 기존 결과 코드로 거절합니다. | PLAN_68:427 "후속 소비자가 준비되지 않았다면 활성 책임으로 성공 응답하지 않는다". 현재 접수는 플래그 1개로만 열립니다(`parts.py:1192`). | 플래그 조합이 하나 늘어납니다. |
| C4 | 회차는 기존 claim 경로(`ConsumeManagerWakeups` + purpose 별 claim 인스턴스 + `PostgresAgentRunFactory`)로 모델 없는 run 을 만들고, 새 driver stage `round` 가 처리합니다. 새 scheduler 나 agent loop 를 만들지 않습니다. | K08-A 가 같은 확장 방식을 이미 썼습니다(`runtime.py:1336-1427`). claim 표의 `done` 은 `run_id` 를 요구합니다(`0147:23`). | driver 분기, run 생성기, private context 확인 함수가 1개씩 늘어납니다. |
| C5 | plan 결정 복사로 head 까지(사용자 결정 Q2). 회차 트랜잭션에서 자식 업무를 만들고, 접수 때의 plan 결정(`snapshot.initial_decision_id`)을 자식 업무 주체로 복사해 head 로 선택한 뒤, monitoring 으로 옮기고 `case_monitoring_recheck` 약속을 등록합니다. 복사 결정은 새 handoff 종류(`round_handoff_ref` → 회차 기록)로 출처를 묶습니다. 모델은 호출하지 않습니다. | 일회 업무 접수가 같은 복사 방식을 씁니다(`manager_intent_acceptance_repository.py:944-1004`). head 가 있어야 K08-A 재판단이 동작합니다(`manager_reassessment_store.py:255-260`). | 'plan run 은 맨 Case 결정을 만들지 않는다'(`manager_decision_repository.py:282-283`)는 경계를 회차 handoff 에 한해 넓힙니다. head 선택은 현재 정책·runtime artifact·모델/프롬프트 참조가 접수 때와 같아야 하므로(`manager_next_action.py:279-292`), 바뀌면 자식 업무를 사람 확인으로 넘깁니다. 도구 인자와 기대 결과가 접수 때 고정되므로 C2 의 고정 범위와만 맞습니다. |
| C6 | 중지는 접수 부모를 `ACTIVE/SCHEDULED v1/e0` 에서 `STOP_REQUESTED v2/e1` 로 옮기고, 같은 트랜잭션에서 부모의 active 회차 약속을 취소합니다. 새 회차는 wakeup 바인딩의 `stop_epoch` 조건으로 막힙니다. | 이 모양은 기존 fence 의 CAS 조건(`0139:609`)과 같습니다. 도메인 전이도 이미 이렇게 정의합니다(`manager_responsibility.py:253-254`, `:274`). | 중지 결과를 '중지 요청됨'으로 표시해야 합니다. STOPPED 는 K10 에서 확정합니다. |
| C7 | 공용 SQL 함수를 다시 정의할 때는 최신 정의 본문에서 시작하고, 직전 정의와 diff 해서 의도한 차이만 있는지 확인합니다. 그 diff 결과를 커밋 전 검증 항목으로 둡니다. | P1 회귀(0170 이 0154 의 분기를 지움). | 없음 |

### 2.1 사용자에게 묻는 결정

**Q1. 업무 기간의 의미(C2)**

- **고정 범위(권장)**: 모든 회차가 접수 때 검토한 같은 범위(대상, 업무 날짜, 완료 기준)를 다시 확인합니다. schedule, 검토 hash, 해석 schema 를 바꾸지 않습니다. 기존 K06 재확인과 같은 방식입니다(`manager_wakeup_store.py:303-306`). 대신 '매주 새 근무 주를 맡아 주세요' 같은 요청은 표현하지 못하므로, 화면과 접수 결과에 '같은 범위를 반복 확인합니다'를 표시합니다. 회차 시점에 접수 근거를 읽을 수 없으면 자식 업무를 만들지 않고 사람 확인으로 넘깁니다.
- **회차별 업무 날짜 파생**: schedule 에 사람이 검토하는 닫힌 규칙(예: `scope_rule: fixed | slot_business_date`)을 추가하고, 자식 업무의 업무 날짜를 회차 시각의 한국 날짜로 정합니다. schedule 타입, SQL 검증 함수와 그 사용처 5곳, 디코더, API DTO, 해석 schema, 검토 화면, preview hash 를 함께 바꿔야 합니다.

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
| PG 흐름 | 기본 tick 회차(기존 RED 3건), 자식 재확인, 중지 뒤 회차 차단, stop 과 회차 경합 | 기존 `test_manager_responsibility_rounds_pg.py` 확장 |
| API | 조회 DTO(원장 기준 다음 확인), 중지 CAS, 재개 거절, 범위 밖 접근 거절 | `test/integration/` 의 API 시험(새) |
| 웹(Q3 에 따라) | 상세 화면 상태 표시, 중지 미리보기 문구, 고정 범위 안내 | vitest, `e2e/` critical flow |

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

- [ ] RED 2.1: PG 계약 시험. app 역할 직접 INSERT 거절(회차 기록, `source_type='manager_responsibility'` 자식 업무, 다음 회차 약속), 같은 회차 재기록은 기존 행 재생, `stop_epoch` 불일치 거절, `ends_at` 이후 약속 거절, 소유자 조회 함수가 사람 세션에서는 행을 주지 않음, heartbeat 가 회차 대기를 셈.
- [ ] GREEN 2.2: `0172_manager_responsibility_rounds.sql`
  - `agent_responsibility_rounds`: 시험 열(`responsibility_id`, `case_id`, `ordinal`, `stop_epoch`, `slot_at`)과 `snapshot_id`, `commitment_id`, `next_commitment_id`. UNIQUE 회차 키와 UNIQUE `(tenant, case_id)`, UPDATE·DELETE 거절, RLS.
  - 자식 업무 결합 지연 제약(0140 `accepted_case_snapshot` 과 같은 모양).
  - `app.require_wakeup_commitment_binding` 의 responsibility 분기에 다음 회차 경로 추가(0170 본문에서 시작).
  - 회차 기록 함수(SECURITY DEFINER, 기존 결정 proof 방식 재사용)와 tick 세션 전용 소유자 조회 함수.
  - `app.record_manager_worker_heartbeat` 대기 목록에 `responsibility_round` 추가(0154 본문에서 시작).
- [ ] REFACTOR 2.3: 다시 정의한 함수마다 직전 정의와 diff 해서 의도한 차이만 있는지 계획서 Notes 에 기록.
- [ ] 품질 게이트: PG 계약 시험, 다시 정의한 함수의 기존 호출 시험, 하네스 마이그레이션 센서.

### Phase 3: 기본 tick 회차 소비
**Goal**: 기존 RED 3건을 통과시킵니다.

- [ ] RED 3.1: 기존 RED 3건(이미 있음). 추가로 회차 run 이 link 전에 worker 가 죽어도 같은 run 으로 회수, 기간 마지막 회차는 다음 약속 없이 현재 약속을 consumed 로 닫음.
- [ ] GREEN 3.2: 회차 대상 해석기(소유자 조회 → 현재 멤버십 재확인 → 사람 세션으로 snapshot 읽기), `round` run 생성기(멱등 키 `manager-wakeup:{commitment}:round`), handover(claim 만 attention), 회차 consumer(한 트랜잭션에서 자식 업무, 회차 기록, 다음 약속, claim `done`), `runtime.py` 조립과 driver 분기, private context 확인 함수, tick 보고 항목.
- [ ] REFACTOR 3.3: K06 consumer 의 `_before_apply` 규칙과 중복되는 부분을 공용 함수로 추출(필요한 경우만).
- [ ] 품질 게이트: 회차 PG, K06·K08-A·wakeup claim 영향 회귀, `verify:static`.

### Phase 4: 자식 업무의 head 결정과 재확인·재판단(마이그레이션 0173)
**Goal**: 자식 업무가 복사된 head 결정을 가지고 기존 K06 재확인과 K08-A 재판단 경로로 구동됩니다.

- [ ] RED 4.1(결정 handoff): 회차 트랜잭션이 자식 업무 주체의 복사 결정을 추가하고 head 로 선택함. DB 는 회차 기록·snapshot·초기 결정·producer run 이 일치하지 않는 회차 handoff 결정을 거절함. app 직접 INSERT 거절. 회차 사이에 정책이 바뀌어 head 를 선택할 수 없으면 자식 업무를 만들지 않고 claim 을 attention 으로 넘김(조용한 실패 없음).
- [ ] RED 4.2(구동): 자식 업무가 다음 tick 에 재확인되어 완료 기준을 만족하면 resolved, 자료가 없으면 대기, 접수자 권한 상실이면 인계. 원천 자료가 바뀌면 K08-A 재판단이 자식 업무의 다음 행동을 다시 고름.
- [ ] GREEN 4.3: `0173_manager_responsibility_round_decisions.sql`(회차 handoff FK·검증 트리거, `manager_decision_binding` WHEN 절, `app.manager_recheck_owner` 의 회차 자식 업무 분기. 모두 최신 본문에서 시작), 도메인 결정 하위 타입, `manager_decision_repository._producer` 의 회차 handoff 분기와 `_current_basis` 의 자식 업무 basis, `PostgresManagerRecheckTargets._accepted` 의 회차 자식 업무 분기, 회차 consumer 에 head 복사·monitoring 전환 추가.
- [ ] REFACTOR 4.4: 일회 접수의 결정 복사 코드와 공용 부분 추출(실제 중복이 있는 경우만).
- [ ] 품질 게이트: K06·K08-A·결정 저장·업무 binding 전체 PG 회귀(이 Phase 는 공유 함수와 consumer 를 바꿉니다), `verify:static`.

### Phase 5: 부모 조회와 중지(마이그레이션 0174)
**Goal**: 점주가 부모 책임을 조회하고 중지할 수 있습니다.

- [ ] RED 5.1: 조회 DTO 의 다음 확인은 원장 active 약속 기준, 회차와 자식 업무 목록, 고정 범위 안내 키, 준비 상태. 중지 CAS(버전 불일치 409), 중지 뒤 tick 에서 새 회차 없음, 중지와 회차 처리 경합에서 한쪽만 성공, 재개 요청 거절, 다른 매장·권한 없는 사용자 거절.
- [ ] GREEN 5.2: `0174_manager_responsibility_stop.sql`(fence·상태 CHECK·감사 트리거를 접수 부모의 중지에 한해 넓힘, 최신 본문에서 시작), 중지 use case, 조회·명령 API, OpenAPI 재생성.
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
- Phase 2~7: 0%

## 9. Notes

- 이미 있는 하네스 실패(HEAD 6b70a39f): env 키 parity, 보안 기준선 11% 차이, 이진 자산 25.34MB. 앞의 것은 Phase 6 에서 고치고, 뒤의 두 가지는 사용자 결정이 필요합니다([P1 계획서](p1-reassess-binding-restore-plan-20261007.md) 7절).
- 회차 RED 실행 로그의 `checkpoint retention sweep failed ...: UndefinedTable` 경고는 Phase 3 에서 원인을 확인합니다.
