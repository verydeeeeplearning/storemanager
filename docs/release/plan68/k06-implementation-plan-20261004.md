# Implementation Plan: PLAN68 K06 재개 약속 소비자와 worker heartbeat

**Status**: In Progress
**Started**: 2026-10-04
**Last Updated**: 2026-10-04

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
| Application | `consume_manager_wakeups.py`(claim → 접수자 권한 → run 생성 → link), 포트 `WakeupClaimPort`, `RecheckRunPort`, `CaseOwnerAuthorityPort` | 순서 조정만 한다 |
| Infrastructure | migration 0147, `wakeup_claim_repository.py`, recheck run producer, `manager_recheck_consumer.py`, tick 단계 조립, heartbeat 저장 | DB, run 큐, 원천 재조회 |
| Presentation | 접수 화면의 '처리 지연' 표시, `scripts/workers/run_manager_wakeups.py`(1회 실행) | 입출력 |

| Decision | Rationale | Trade-offs |
|---|---|---|
| claim은 별도 표 `agent_wakeup_claims` | 0145 원장은 close-only이며 active 1개 부분 unique 인덱스의 의미를 바꾸지 않는다 | 표가 1개 늘어난다 |
| run 멱등 키는 `wakeup:{commitment_id}`(generation 제외) | §4.2의 'run 생성 뒤 죽어도 같은 key로 같은 run 회수'와 맞는다 | 재claim 시 기존 run을 찾아 link해야 한다 |
| 0147에서 monitoring→monitoring 갱신을 좁게 허용 | 현재 가드(0051)는 이 전이를 금지한다. next_check_at 변경과 run_refs·evidence_refs 추가 외에는 바꾸지 않을 때만 허용한다 | 0051 함수를 재정의하므로 기존 전이 시험 전체를 회귀로 돌린다 |
| recheck는 새 evidence 버전을 남긴다 | 확정 시점 재조회와 같은 근거 사슬을 재사용하고, 다음 회차와 K08이 비교 기준을 가진다 | 근거 행이 회차마다 늘어난다(보존은 K15) |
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
- Phase 3~6: 0%
