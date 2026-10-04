# Implementation Plan: PLAN68 K06 재개 약속 소비자와 worker heartbeat

**Status**: Complete (local evidence; K07 4-state record open)
**Started**: 2026-10-04
**Last Updated**: 2026-10-05

**CRITICAL INSTRUCTIONS**: 각 단계를 마치면 체크박스를 갱신하고, 품질 게이트를 모두 통과한 뒤에만 다음 단계로 간다. 실패한 검사를 건너뛰지 않는다.

## Overview

### Feature Description

K05가 만든 재개 약속 원장(`agent_wakeup_commitments`)의 active 약속을 due 시각에 소비한다. 먼저 /tick의 새 단계가 약속을 claim하고 mgr01 'recheck' run을 만든다. 다음으로 같은 tick의 run_tick이 그 run을 실행하며, recheck consumer는 모델 없이 접수자 대리 권한으로 업무 원천을 다시 읽는다. 마지막으로 결과에 따라 업무를 monitoring 유지와 다음 약속, needs_takeover, 또는 resolved로 옮긴다. 근거 결정은 D68-17(heartbeat)과 D68-18(위치, 권한, 모델 범위, 상태 반영)이다.

### Success Criteria

- [ ] due 약속 1회차는 run 1개만 만든다. claim 직후, run 생성 직후 hard exit와 두 worker 경합에서도 같다.
- [ ] 접수자가 권한을 잃으면 원천을 읽지 않고 업무를 needs_takeover(사유 포함)로 옮긴다.
- [ ] 재조회 자료가 완결이고 `CompletionContract.unmet`이 비어 있을 때만 resolved가 된다. 점주 확인이 필요한 계약은 자동 완료되지 않는다.
- [ ] 그 밖의 경우 monitoring을 유지하고, 업무의 next_check_at과 새 약속(supersedes 연결)이 같은 transaction에서 바뀐다.
- [ ] 재시도 소진은 needs_takeover로 끝나며 failed는 자동으로 만들지 않는다.
- [ ] tick 보고와 저장소에 worker heartbeat(마지막 성공 tick, 처리 중 lease 수, 가장 오래된 due 대기 시간)가 남고, 기한을 넘기면 접수 화면이 '처리 지연'을 표시한다.

## Architecture Decisions (Clean Architecture)

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `wakeup_claim.py`(claim 수명), `manager_recheck.py`(재조회 결과 → 업무 결과 판정, 다음 회차 시각) | 순수 규칙. lease·generation·attempts, 결과 판정 |
| Application | `consume_manager_wakeups.py`(claim → 접수자 권한 → run 생성 → link), 포트 `ManagerWakeupClaimsPort`, `ManagerRecheckTargetPort`, `ManagerRecheckRunPort`, `ManagerRecheckHandoverPort` | 순서 조정만 한다 |
| Infrastructure | migration 0147, `wakeup_claim_repository.py`, recheck run producer, `manager_recheck_consumer.py`, tick 단계 조립, heartbeat 저장 | DB, run 큐, 원천 재조회 |
| Presentation | 접수 화면의 '처리 지연' 표시, `scripts/workers/run_manager_wakeups.py`(1회 실행) | 입출력 |

| Decision | Rationale | Trade-offs |
|---|---|---|
| claim은 별도 표 `agent_wakeup_claims` | 0145 원장은 close-only이며 active 1개 부분 unique 인덱스의 의미를 바꾸지 않는다 | 표가 1개 늘어난다 |
| run 멱등 키는 `manager-wakeup:{commitment_id}:recheck`(generation 제외) | §4.2의 'run 생성 뒤 죽어도 같은 key로 같은 run 회수'와 맞는다 | 재claim 시 기존 run을 찾아 link해야 한다 |
| 0147에서 monitoring→monitoring 갱신을 좁게 허용 | 현재 가드(0051)는 이 전이를 금지한다. next_check_at 변경과 run_refs·evidence_refs 추가 외에는 바꾸지 않을 때만 허용한다 | 0051 함수를 재정의하므로 기존 전이 시험 전체를 회귀로 돌린다 |
| recheck는 결과 행에 판정과 원천 coverage를 남긴다(구현 시 변경, Notes 참조) | 업무 근거 표는 메시지·대화에 결속되어 있어 회차 재조회를 같은 표에 쓰면 결속 규칙을 넓혀야 한다 | 변화 비교 기준은 K07·K08이 정한다 |
| heartbeat는 tick 단위 행 1개(tenant 무관 전역 표, maintenance 역할만 쓰기) | 접수 화면이 '처리 지연'을 판단할 수 있어야 한다 | 새 역할 권한 시험이 필요하다 |

## Implementation Phases

### Phase 1: 도메인 규칙 (claim, 재조회 판정)
- RED: `test/unit/domain/test_wakeup_claim.py`(due 아님, lease 중, 만료 회수, attempts 소진 → attention, generation 증가), `test/unit/domain/test_manager_recheck.py`(권한 상실, 원천 오래됨, 자료 부족, 완결이지만 점주 확인 필요, 완결이고 unmet 비어 있음, 다음 회차 시각 상한)
- GREEN: `src/domain/entities/wakeup_claim.py`, `src/domain/services/manager_recheck.py`
- Quality Gate: 단위 시험, ruff, mypy, clean-arch 센서

### Phase 2: migration 0147과 저장소
- RED: `test/integration/test_manager_wakeup_claims_pg.py`(RLS, 두 연결 경합 시 claim 1개, close-only 원장 불변, monitoring 재확인 갱신 허용과 그 밖의 monitoring 자기 전이 거부)
- GREEN: 0147(claims 표, 가드 함수 재정의, 원장 일치 지연 트리거), `wakeup_claim_repository.py`. heartbeat 표는 Phase 5의 별도 migration이다
- Quality Gate: PG 시험(비공개 DB), 0051 전이 회귀, forward-only 확인

### Phase 3: 소비 use case와 tick 단계
- RED: `test/unit/application/test_consume_manager_wakeups.py`(fake 포트), `test/integration/test_manager_wakeup_recovery_pg.py`(claim 직후 hard exit, run 생성 직후 hard exit, 두 worker 경합, 오래된 lease 반환)
- GREEN: use case, run producer(stage 'recheck'), tick 조립, `scripts/workers/run_manager_wakeups.py`
- Quality Gate: 회차→run 1개, staged admission 밖에서 조립되지 않음

### Phase 4: recheck consumer와 업무 결과
- RED: `test/integration/test_manager_recheck_tick_e2e_pg.py`(resume-monitoring → due → recheck → 3가지 결과, 모델 호출 0)
- GREEN: `manager_recheck_consumer.py`, driver의 mgr01 'recheck' 분기
- Quality Gate: 결과 반영과 약속 교체가 한 transaction, 업무 상세의 next_check_state가 scheduled 유지

### Phase 5: worker heartbeat와 '처리 지연' 표시
- RED: heartbeat 기록·조회 PG 시험, 접수 화면 vitest('처리 지연' 문장)
- GREEN: tick 보고 기록, 대화 API의 처리 상태 projection, 웹 표시
- Quality Gate: 설정 존재만으로 정상을 표시하지 않음

### Phase 6: 검증과 기록
- /simplify, /verify 서브에이전트, 실행 대장, TESTING.md, acceptance-matrix(R68-05) 갱신

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| 0051 가드 재정의가 기존 전이를 넓힌다 | Med | High | 허용 조건을 열 단위로 고정하고 기존 전이 시험 전체를 회귀로 돌린다 |
| 약속은 사람이 takeover 뒤 재개한 업무에서만 생긴다 | High | Med | 시험 fixture는 resume-monitoring 경로로 만든다. 접수 직후 약속은 K10 범위로 남긴다 |
| tick 예산을 live run과 나눈다 | Med | Med | 소비 단계는 claim과 run 생성까지만 하고 tenant당 상한을 둔다 |
| 결과 사실 writer가 없다 | High | Low | 재조회 완결을 결과 사실로 기록하는 규칙을 도메인 판정에 명시한다. 점주 확인 계약은 자동 완료되지 않는다 |

## Rollback Strategy

- Phase 1, 3, 4, 5: 해당 커밋을 되돌린다. 조립 flag가 꺼지면 소비 단계는 실행되지 않는다.
- Phase 2: forward-only이므로 되돌리지 않고, 새 표를 쓰지 않는 상태로 둔다. 가드 재정의는 다음 migration으로 원래 본문을 다시 적용한다.

## Progress Tracking

- Phase 1: 100% (도메인 규칙)
- Phase 2: 100% (0147, claim 저장소, 원장 일치 지연 트리거)
- Phase 3: 100% (소비 use case, 포트 어댑터, 'recheck' 단계 정책, tick 조립, 복구 PG 시험 4건)
- Phase 4: 100% (0148 결과 표와 접수자 조회 함수, recheck consumer, tick e2e PG 시험 3건)
- Phase 5: 100% (0149 heartbeat 표와 기록·조회 함수, tick 보고, 대화 이력 API의 processing_delayed, 접수 화면 안내)
- Phase 6: 100% (simplify·verify 2회, 실행 대장, TESTING.md, acceptance-matrix R68-05 시험 목록)

## Notes & Learnings

- 접수 직후 업무는 detected 상태다. 따라서 재개 약속은 확인(acknowledge), 인계(takeover), monitoring 재개를 거친 업무에서만 생긴다. tick e2e 시험은 이 순서를 실제 API로 실행한다.
- tick 단계는 사람 GUC 없이 tenant 범위로 실행되므로 접수 스냅숏을 직접 읽을 수 없다. 따라서 0148에 접수자와 역할 후보만 돌려주는 SECURITY DEFINER 조회 함수를 추가했다. 멤버십과 매장 범위는 그 뒤 사람 세션에서 다시 검증한다.
- 계획에 적은 1회 실행 스크립트(`scripts/workers/run_manager_wakeups.py`)는 만들지 않았다. 스크립트가 만든 재확인 run도 결국 tick이 구동해야 하므로, 별도 진입점은 tick과 같은 단계를 한 번 더 두는 결과가 된다. 또한 진입점이 둘이면 한쪽만 실행되는 운영 상태가 생길 수 있다.
- claim 조회는 약속이 active인 동안 attention claim(사람에게 넘기는 단계가 끝나지 않은 회차)과 종료된 run에 연결된 claim도 다시 돌려준다. 이 두 경우를 제외하면 회차가 어떤 worker에게도 다시 배정되지 않는다.
- 현재 모든 접수 업무의 완료 계약은 점주 확인을 요구한다(K11 전까지 유지하는 보호 장치). 따라서 실제 경로의 자동 완료는 아직 일어나지 않으며, resolve 분기는 그 요구만 제거한 시험으로 확인했다.
- 연결 전에 버려진 재확인 run을 tick이 lease 만료 전에 구동하면 consumer는 원천을 읽지 않고 run을 큐로 돌려보낸다(done=False). 그 이유는 실패로 끝내면 회차가 사람에게 넘어가기 때문이다. 재claim이 같은 멱등 키로 그 run을 연결하면 다음 구동이 결과를 반영한다(복구 시험 2번).
- 독립 검증(2026-10-05)이 차단 결함 2건을 찾았고 같은 변경에서 고쳤다. 먼저 `MANAGER_RESULT_FACTS` 이름 변경이 단위 시험 import 를 깨뜨렸다. 다음으로 run 을 연결하기 전에 점주가 업무를 인계받아 약속이 닫히면 남은 run 이 매 tick 큐로 돌아가며 끝나지 않았다. 따라서 consumer 는 약속이 닫힌 미연결 claim 을 attention(`commitment_closed`)으로 닫고 반영 없이 run 을 끝낸다.
- 같은 검증의 보안 권고에 따라 0148 조회 함수를 좁혔다. 함수는 사람 actor GUC 가 없는 세션에만 답하고, claim 이 있는 active 약속의 업무에 대해서만 행을 돌려준다. 또한 재확인 회차 수는 사람이 마지막으로 재개한 약속 이후 이어진 재확인 약속만 센다. 따라서 상한에 닿아 사람에게 넘어간 업무를 다시 재개하면 회차가 0부터 시작한다.
- 결과 행에 `source_coverage`(complete, partial, unknown, stale)를 남긴다. 원천을 읽지 않은 회차는 비워 둔다. PLAN_68A K06 추가 수용 조건의 'K07 4가지 상태' 기록은 K07이 어휘를 정한 뒤 이 값에서 대응시킨다. 따라서 그 조건은 K07 완료 전까지 열린 항목이다.
- 후속 항목은 다음과 같다. 첫째, 사람에게 넘기는 단계가 계속 실패하면 같은 회차가 매 tick 다시 반환되며 backoff 가 없다. 또한 그런 회차가 tenant 상한(기본 5) 이상이면 뒤의 due 회차가 claim 되지 않는다. 둘째, 접수 스냅숏 보존 기한이 지난 업무도 사유 `owner_access_lost` 로 넘어간다. 보존 만료와 권한 상실을 구분하는 사유는 K15 보존 정책과 함께 정한다.
- Phase 5의 heartbeat는 tenant와 무관한 전역 1행이다. 기록은 maintenance 역할만 실행할 수 있는 함수가 처리 중 lease 수와 가장 오래된 대기 시간을 직접 측정해 남기고, 접수 화면은 마지막 성공 시각만 읽는다. 따라서 어떤 경로도 tenant, 매장, actor, 메시지 식별자를 다루지 않는다. 오류가 있던 tick은 시도 시각만 남기고 마지막 성공 시각을 옮기지 않는다.
- '처리 지연'은 대화 이력 응답의 `processing_delayed`로 전달한다. 대기 중인 메시지가 있을 때만 판정하고, 판정이 실패하면 정상으로 표시하지 않고 지연으로 표시한다. 메시지 행의 상태 문구는 바꾸지 않는다. 그 이유는 지연이 메시지가 아니라 처리 작업자의 상태이기 때문이다. 업무 상세의 '자동 재확인 연결' 표시(K05가 남긴 제한)는 이 heartbeat를 근거로 바꿀 수 있으나 이번 Phase에는 포함하지 않았다.
- Phase 5 독립 검증(2026-10-05)은 차단 결함 0건이었다. 권고에 따라 tenant를 하나도 처리하지 않은 tick은 성공으로 기록하지 않도록 고쳤고(`manager_tick_succeeded`, 단위 시험 포함), 대기 시간 측정에 연결된 run이 결과 없이 끝난 회차를 넣었다. 또한 새 SECURITY DEFINER 함수의 search_path 끝에 pg_temp를 명시했다. 기존 migration의 같은 항목은 레포 공통 후속이다.
- 설계상 선택한 trade-off는 다음과 같다. 먼저, heartbeat는 전역 1행이므로 manager와 무관한 tenant 오류나 tick 기한 초과도 성공을 막는다. 따라서 한 tenant의 run이 계속 실패하면 모든 접수 화면이 '처리 지연'을 표시할 수 있다. 이 방향은 지연을 숨기는 것보다 안전하므로 유지하며, tenant별 판정은 운영 실측 뒤에 정한다. 다음으로, heartbeat 기록 실패는 tick 작업을 중단시키지 않지만 tick 오류 목록에 남아 /tick 응답이 500이 된다. 기록 실패를 운영 경보로 드러내려는 의도다.
