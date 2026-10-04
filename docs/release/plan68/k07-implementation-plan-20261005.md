# Implementation Plan: PLAN68 K07 원천 사건 정규화와 inbox (첫 producer: 마진 자료 보완)

**Status**: Complete (로컬 기준, 2026-10-05)
**Started**: 2026-10-05
**Last Updated**: 2026-10-05

**CRITICAL INSTRUCTIONS**: 각 단계를 마치면 체크박스를 갱신하고, 품질 게이트를 모두 통과한 뒤에만 다음 단계로 간다. 실패한 검사를 건너뛰지 않는다.

## Overview

### Feature Description

점주가 오늘 같은 매장·영업일의 누락 메뉴 원가나 판매량을 보완하면, 그 사실을 사건으로 남기고 같은 매장·영업일의 F05 마진 업무를 다시 확인하게 한다. 먼저 finance 저장 함수 2개(`record_menu_cost`, `record_sales_entry`)가 같은 트랜잭션에 수신 영수증 1행을 남긴다. 다음으로 /tick의 inbox 단계가 영수증을 claim해 업무마다 `source.fact_changed` 사건을 기록하고, 대상 업무의 재확인을 앞당긴다. 마지막으로 K06 재확인이 최신 원가·판매량 coverage를 접수자 권한으로 다시 읽고, 회차마다 원천 조회 상태를 기록한다. 근거는 PLAN_68A P68-K07 절과 2026-10-05 사용자 결정 4건이다.

### 사용자 결정 (2026-10-05)

| 질문 | 결정 |
|---|---|
| 저장과 사건 기록을 묶는 방식 | 저장과 같은 트랜잭션에 수신 영수증을 넣는다(transactional outbox) |
| 사건 단위 | 업무(Case)마다 기록한다. 따라서 새 자료 이전에 만든 판단·확정은 basis 충돌로 거절되고 다시 판단된다 |
| monitoring이 아닌 F05 업무 | 자료가 도착하면 '자료 대기 monitoring'으로 전환하고 재확인 약속을 건다 |
| 앞당긴 회차 | 회차 상한에 포함하고, 원래 확인 간격을 보존한다 |

### Success Criteria

- [ ] 원가·판매량 저장과 영수증이 같은 commit에 남는다. 저장 직후 서버가 죽어도 다음 tick이 영수증을 처리한다.
- [ ] 같은 영수증이 여러 번 처리되거나 역순으로 처리되어도 업무마다 사건 1개, 재확인 앞당김 1회로 수렴한다.
- [ ] `source=user_input`과 기존 판매 멱등 키 동작이 바뀌지 않는다. 판매 중복 저장(200)은 새 영수증을 만들지 않는다.
- [ ] 다른 매장·다른 영업일·다른 tenant의 업무는 선택되지 않는다.
- [ ] detected, assessing, planned 상태의 F05 업무는 자료 도착 시 monitoring으로 전환되고, 사람에게 넘어간 업무(needs_takeover)와 종료된 업무는 바뀌지 않는다.
- [ ] 원가만 저장되면 업무는 자료 대기 monitoring을 유지하고, 판매량까지 저장되면 같은 Case ID에서 complete coverage로 판정된다.
- [ ] 재확인 결과 행에 원천 조회 상태(조회 성공·변화 없음, 조회 성공·변화 있음, 조회 실패, 자료 오래됨, 초기 기준 미확보)가 남는다. 조회 실패와 기준 미확보는 '변화 없음'으로 집계되지 않는다.
- [ ] 형식이 잘못된 영수증은 격리되고 다음 영수증 처리를 막지 않는다.

## Architecture Decisions (Clean Architecture)

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `manager_event_mapping.py`(영수증 → 업무별 사건 키와 영향 영업일), `manager_source_read_state.py`(조회 상태 판정), `manager_case.py`에 `advance_manager_case_recheck`, `await_manager_case_source_data` 추가, `source_event_receipt.py`(영수증 수명) | 순수 규칙 |
| Application | `consume_manager_source_events.py`(claim → 정규화 → 사건 기록 → 대상 업무 → 앞당김 또는 전환 → 완료), 포트 `manager_source_events.py` | 순서 조정 |
| Infrastructure | migration 0150~0152, finance 저장 함수의 영수증 INSERT, `manager_event_inbox.py`, 대상 조회 어댑터, tick 단계 조립, K06 consumer의 조회 상태 기록 | DB, tick |
| Presentation | 변경 없음(업무 상세는 기존 next_check 표시를 쓴다) | |

| Decision | Rationale | Trade-offs |
|---|---|---|
| 영수증 표 `agent_source_event_receipts`(0150), tenant RLS만으로 INSERT | finance 저장은 사람 GUC 없이 tenant 범위로 실행된다. POS webhook의 수신 행 방식과 같다 | 저장 경로에 INSERT 1문이 늘어난다. 영수증 실패는 저장 실패가 된다(의도된 원자성) |
| 정규화된 사건은 기존 `agent_manager_events`에 서비스 actor로 기록 | 키 함수 `manager_source_event_id`, replay 규칙, CAS basis 연결이 이미 있다 | 서비스 주체(`proactive_service_principals`) 프로비저닝이 활성화 조건이 된다 |
| 대상 업무 조회는 SECURITY DEFINER 함수(0151) | tick은 접수 스냅숏과 업무 근거를 직접 읽을 수 없다. 0148과 같은 좁은 조회이다 | actor GUC가 없는 tenant 세션에만 답하고 case_id, business_date, lifecycle, active commitment만 돌려준다 |
| detected·assessing·planned → monitoring 전환은 전용 도메인 함수와 0151 가드 분기 | 일반 전이 표를 넓히지 않는다. 바뀌는 열을 lifecycle, next_check_at, evidence_refs로 고정한다 | 0147 가드 함수를 한 번 더 재정의하므로 기존 전이 시험 전체를 회귀로 돌린다 |
| 앞당김은 K05 원장 supersede, 출처 `source-event:{receipt}:{case}` | 같은 영수증의 재처리가 같은 약속으로 수렴한다 | 진행 중(claim된) 회차가 있으면 영수증을 다음 tick으로 미룬다 |
| 회차 계산과 간격 | 앞당긴 약속도 회차에 포함하고, 간격은 supersedes 사슬에서 사건이 아닌 가장 가까운 약속의 간격을 쓴다 | K06 `consecutive_rounds_in_transaction`과 간격 계산을 함께 바꾼다 |
| 원가 영수증의 영향 영업일 | 원가는 effective_from 이후 영업일에 영향을 주지만, 첫 producer는 effective_from 당일 업무만 선택한다 | 이후 영업일 업무는 K08 재판단이나 다음 정기 재확인이 처리한다(Notes에 기록) |
| 조회 상태는 결과 표에 열 추가(0152) | K06 결과 행이 회차 기록의 원본이다. 표는 append-only라 열 추가로 충분하다 | 같은 업무의 이전 결과 digest를 읽어야 한다 |

## Implementation Phases

### Phase 1: 도메인 규칙
- RED: `test/unit/domain/test_manager_event_mapping.py`(업무별 키, 두 매장·두 영업일, 원가 effective_from), `test/unit/domain/test_manager_source_read_state.py`(5가지 상태), `test/unit/domain/test_manager_case_source_data.py`(앞당김, 자료 대기 전환과 거부 상태), `test/unit/domain/test_source_event_receipt.py`(claim, 격리)
- GREEN: 위 도메인 파일
- Quality Gate: 단위 시험, ruff, mypy, clean-arch 센서

### Phase 2: 0150 영수증과 저장 원자성
- RED: `test/integration/test_margin_entry_manager_events_pg.py` 앞부분(실제 HTTP 저장 → 영수증 1행, 판매 409·422 실패 시 영수증 없음, 판매 중복 저장은 영수증 그대로, staff·다른 tenant 거부)
- GREEN: 0150, finance 저장 함수 2곳
- Quality Gate: 기존 finance PG 회귀(`test_margin_manual_entry_pg.py` 등)

### Phase 3: inbox claim, 정규화, 사건 기록
- RED: `test/integration/test_manager_source_inbox_pg.py`(같은 영수증 경합, lease 만료 회수, 업무마다 사건 1개 수렴, hash 충돌 격리, 삭제된 원천, 미지원 source)
- GREEN: use case, 포트, inbox 저장소, 서비스 actor 사건 기록
- Quality Gate: `test_manager_events_pg.py` 회귀

### Phase 4: 0151 대상 조회, 앞당김과 자료 대기 전환
- RED: 같은 매장·영업일의 F05 업무만 선택, monitoring 업무 앞당김, detected·assessing·planned 전환, needs_takeover와 종료 업무 불변, claim된 회차가 있으면 보류, 0147 지연 트리거 통과
- GREEN: 0151(대상 조회 함수, 가드 분기), 도메인 함수 연결, tick 단계(`MANAGER_SOURCE_EVENTS_ENABLED`)
- Quality Gate: 업무 전이 PG 회귀 전체(0051 가드)

### Phase 5: 0152 조회 상태 기록과 회차·간격
- RED: 첫 회차 기준 미확보, 같은 digest 변화 없음, 다른 digest 변화 있음, stale, 조회 실패 기록, 앞당긴 회차 포함, 간격 보존
- GREEN: 0152, K06 consumer의 digest와 조회 상태, 회차·간격 계산
- Quality Gate: K06 PG 시험 전체 회귀

### Phase 6: 수직 e2e와 검증
- RED: 원가만 저장 → tick → 자료 대기 유지, 저장 commit 직후 프로세스 교체 후 회수, 판매 역순·중복 저장 → 같은 Case ID에서 complete. 완료 projection을 fixture로 만들지 않는다
- 기록: simplify, verify 서브에이전트, 실행 대장, TESTING.md, acceptance-matrix(R68-05), PLAN_68A 399행 줄 번호 정정(현재 1613, 1773, 1968, 2009)

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| 영수증 INSERT 실패가 점주 저장 실패가 된다 | Low | High | 영수증 표 제약을 최소로 두고, 저장 회귀 시험을 실제 HTTP로 돌린다 |
| 업무별 사건이 진행 중 확정을 basis 충돌로 거절한다 | Med | Med | 사용자 결정으로 수용한 동작이다. 거절 후 재판단 경로를 시험으로 확인한다 |
| 자료 대기 전환이 업무 전이를 넓힌다 | Med | High | 전용 함수와 열 단위 가드 분기만 추가하고, needs_takeover와 종료 상태는 거부한다 |
| 서비스 주체가 없는 배포에서 inbox가 멈춘다 | Med | Med | 조립 시 서비스 주체 확인, 없으면 단계를 조립하지 않고 tick 보고에 남긴다 |
| stale 기준(24시간)이 시연 자료를 인계로 보낸다 | Med | Low | 이번 범위에서 기준을 바꾸지 않고 Notes에 기록한다 |

## Rollback Strategy

- Phase 1, 3~6: 해당 커밋을 되돌리거나 `MANAGER_SOURCE_EVENTS_ENABLED`를 끈다. 영수증은 보존되며 재활성화 시 같은 키로 replay된다.
- Phase 2: forward-only이므로 영수증 표는 남긴다. finance 저장 함수의 INSERT를 되돌리면 영수증만 더 생기지 않는다.

## Progress Tracking

- Phase 1~5: 100% (로컬 시험 기준)
- Phase 6: 100% (로컬 시험·독립 검증 2회 기준)

## Notes & Learnings

- 계획과 다른 점 1. Phase 3과 Phase 4를 함께 구현했다. 사건의 correlation 이 대상 업무의 접수 지시이므로, 사건을 기록하려면 0151 대상 조회가 먼저 필요했다. 따라서 0151 은 대상 조회 함수와 자료 대기 전환 가드를 함께 담는다.
- 계획과 다른 점 2. 서비스 주체가 없는 tenant 는 조립 시점이 아니라 tick 의 tenant 처리 시점에 확인한다. 서비스 주체는 tenant 마다 있으므로 조립 시점에 판단할 수 없다. 이 경우 영수증을 claim 하지 않고 시도 횟수를 쓰지 않으며, tick 보고에 `service_principal_missing` 을 남긴다. 오류로 보고하지 않으므로 접수 화면의 '처리 지연'은 표시되지 않는다.
- 계획과 다른 점 3. 원천 조회 실패(권한 상실 외의 예외)는 이전에는 run 실패로 끝나 회차가 사람에게 넘어갔다. 지금은 `read_failed` 로 기록하고 monitoring 을 유지하며 다음 회차에 다시 읽는다. 실패 회차도 회차 상한에 포함되므로 반복 실패는 결국 사람에게 넘어간다.
- 계획과 다른 점 4. 수직 e2e 는 시드가 이미 m1 원가·판매량을 넣으므로, 새 메뉴 m2 의 판매량을 먼저 저장해 부분 상태를 만들고 원가를 나중에 저장해 완결 상태를 만든다. 판정 원리는 계획과 같다.
- 자료 대기 monitoring 은 사람이 정한 확인 간격이 없으므로 기본 1시간(`DATA_WAIT_RECHECK_INTERVAL`)을 쓴다. 앞당긴 약속 뒤의 회차는 앞당기기 전 약속의 간격으로 돌아간다.
- 대상 회차가 진행 중이면 영수증을 미루며 시도 횟수를 쓰지 않는다. 사건은 미루기 전에 기록하므로 진행 중인 판단·확정은 basis 충돌로 거절된다. 대상 회차가 사람 확인을 기다리면(attention) 업무 상태를 바꾸지 않고 사건만 기록한다.
- 독립 검증(Phase 1~2)은 차단 결함 0건이었다. 권고 R1(만료 lease 로 완료 금지), R2(미룸은 미래 시각만), R3(lease 길이 300초 이하), R5(설명 문구), R6(트리거 분기 시험, sales 의 source 확인, RESOLVED 거부 시험)을 반영했다.
- 독립 검증(Phase 3~6)도 차단 결함 0건이었다. 먼저 R1 에 따라 0151 영업일 판정이 접수자가 아직 읽을 수 있는 근거(소유자, 만료)만 쓰도록 고쳤다. 다음으로 R4 에 따라 조회 뒤 업무 상태가 바뀌면 `target_changed` 로 영수증을 미뤄 대상을 다시 조회한다. 또한 R3 에 따라 앞당김과 K06 claim 의 실제 보호 근거(due 재확인)를 주석에 적었고, 시험 공백 T1(사람이 맡은 업무의 가드), T2(완료 계약 조회 실패는 read_failed 가 아니다), T3(planned 업무 전환)을 시험으로 메웠다.
- 검증 권고 R2 는 반영하지 않았다. planned 업무의 자료 대기 전환은 0147 의 넓은 planned→monitoring 분기를 쓰므로 DB 가 원장 약속을 요구하지 않는다. 지연 트리거에 planned 를 넣으면 기존 사람 경로(revise-plan 뒤 monitoring)에도 약속을 요구하게 되므로, 이번 범위에서는 어댑터가 같은 트랜잭션에서 약속을 추가하는 것으로 보호하고 T3 시험으로 확인한다.
- 검증 권고 R5 에 따라 기록한다. heartbeat 성공 판정에는 원천 사건 단계의 오류를 넣지 않았다. heartbeat 는 접수 메시지 처리 지연을 표시하는 근거이고, 원천 사건 오류는 메시지 처리를 늦추지 않기 때문이다. 원천 사건 오류는 tick 보고의 `manager_source_event_errors` 와 tick 오류 목록에 남는다.
- 검증 권고 C1(domain 서비스가 `wakeup_commitment._uuid` 를 import)은 같은 방식의 선례가 있어 이번 범위에서 정리하지 않았다.
- 후속 1. 영수증 표에는 보존 기한이 없다(검증 권고 R4). 영수증은 입력자 식별자를 담고, DELETE 는 트리거가 막는다. 보존 기한과 정리 경로는 K15 보존 정책과 함께 정한다.
- 후속 2. 원가 영수증은 effective_from 당일 업무만 선택한다. 이후 영업일 업무는 K08 재판단이나 정기 재확인이 처리한다.
- 후속 3. PLAN_68A 의 K07 범위 가운데 직원 회신, 업무 상태, provider receipt adapter 는 이번 첫 producer 범위 밖이다. 같은 영수증 표와 inbox 단계에 source 를 추가하는 방식으로 확장한다.
- 후속 4. 미룸 횟수에는 상한이 없다. 대상 회차가 끝나지 않으면 영수증이 계속 pending 으로 남는다. 미룸 횟수와 영수증 경과 시간을 운영 보고에 노출하는 일은 운영 실측 뒤에 정한다.
