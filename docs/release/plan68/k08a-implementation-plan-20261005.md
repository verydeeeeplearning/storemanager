# Implementation Plan: PLAN68 K08-A 새 사실 재판단

**Status**: Complete (2026-10-05 사용자 승인, Phase 0~4 구현). 실행 대장의 P68-K08 은 K08-B·C 가 남아 in_progress 다
**Started**: 2026-10-05
**Last Updated**: 2026-10-05

**CRITICAL INSTRUCTIONS**: 각 단계를 마치면 체크박스를 갱신하고, 품질 게이트를 모두 통과한 뒤에만 다음 단계로 간다. 실패한 검사를 건너뛰지 않는다.

## Overview

### Feature Description

K07 은 새 자료가 오면 업무별 `source.fact_changed` 사건을 기록하고 결정론 재확인을 앞당긴다. 따라서 확정 때 선택한 판단(head)은 basis 충돌로 거절된다. 그러나 거절 뒤 다시 판단하는 경로는 production 코드에 없다(K08 조사 3.2절). K08-A 는 이 공백을 메운다. 먼저 K06 재확인이 원천 변화(`read_changed`)를 확인하고 완료가 아니면 재판단 약속을 K05 원장에 예약한다. 다음으로 tick 이 그 약속을 claim 해 접수자 대리 권한의 mgr01 `reassess` run 을 만든다. 마지막으로 run 은 F05 읽기·계산 도구를 실제로 호출해 판단하고, 결과를 `decision_version=n+1`, `supersedes_decision_id` 로 저장한 뒤 head CAS 로 선택한다. 근거는 PLAN_68A P68-K08 절, R68-19, 2026-10-05 사용자 결정 5건이다.

### 사용자 결정 (2026-10-05)

| 질문 | 결정 |
|---|---|
| K08 범위 | 하위 작업으로 나눈다. K08-A(새 사실 재판단)만 M2 게이트에 포함하고, K08-B(지시 충돌·HOLD·change 의도 소유자)와 K08-C(초안 revision·후보·교정)는 M3 에서 관련 화면과 함께 진행한다 |
| stale 처리 | 사건으로만 재판단한다. 선택된 판단은 즉시 dispatch 할 때만 유효하며, 재확인 회차마다 모델을 부르지 않는다 |
| 도구 | 재판단 run 에서 F05 읽기·계산 도구(`manager_margin_evidence`, `manager_margin_compute`)를 실제로 호출하고, 최종 출력은 `ToolStrategy` 로 받는다 |
| 예약 시점 | K06 재확인 결과가 `read_changed` 이고 완료(resolve)가 아닐 때만 예약한다 |
| 실행 주체 | 접수자 대리(K06 과 같다). 권한을 잃었으면 판단하지 않고 사람에게 넘긴다 |

### Success Criteria

- [x] 같은 업무에 서로 다른 근거(판매량만, 판매량과 원가)를 주면 재판단 결정의 다음 행동(`action_kind`, `tool_name`, 대기 조건)이 달라진다. 결정 ID, 검증 결과, 원장 약속 ID 가 원천 사건 ID 로 추적된다.
- [x] 재판단 run 의 기록에 모델의 실제 도구 호출과 결과, 최종 구조화 출력이 같은 run 에 남는다. 카탈로그 밖 도구는 거절되어 기록된다.
- [x] `read_unchanged`, `read_failed`, `no_baseline`, `stale` 회차와 resolve 회차는 재판단을 예약하지 않는다. 사람 확인 대기(attention), needs_takeover, 종료 업무도 예약하지 않는다.
- [x] 같은 basis 의 재판단 요청은 원장 약속 1개로 수렴한다. 재판단 약속은 재확인 회차 상한을 쓰지 않는다.
- [x] 판단 중 새 사건이 도착하면 head 선택 CAS 가 거절되고, 새 basis 의 재판단이 다시 예약된다. 같은 basis 에서 같은 행동이 반복되면 사람에게 넘긴다.
- [x] 재판단 run 생성 직후 프로세스가 바뀌어도 같은 run 이 회수된다(K06 복구 경로 재사용).
- [x] `MANAGER_REASSESSMENT_ENABLED` 가 꺼져 있으면 K06·K07 의 기존 동작이 바뀌지 않는다.

## Architecture Decisions (Clean Architecture)

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `manager_reassessment.py`(촉발 규칙, 재판단 키, 반복·무진전 판정), `wakeup_commitment.py`(`case_reassessment` 목적) | 순수 규칙 |
| Application | `reassess_manager_case.py`(현재 사실 조회, 판단 포트 호출, 결정론 검증, 결정 append·select CAS, CAS 실패 시 재예약), 포트 `manager_reassessment.py` | 순서 조정 |
| Infrastructure | migration 0153, 재판단 예약·claim 어댑터(K05 원장과 K06 claim 재사용), mgr01 `reassess` 지시와 실제 도구 공급, `manager_reassess_consumer.py`, `_producer` 의 stage·subject 허용 확장, K06 consumer 의 예약 연결, tick 조립 | DB, run, tick |
| Presentation | 변경 없음 | |

| Decision | Rationale | Trade-offs |
|---|---|---|
| 재판단 예약은 K05 원장에 `case_reassessment` 목적으로 둔다(조사 4.1 C안) | 재개 약속의 단일 소유자를 유지하고, K06 claim·복구·heartbeat 를 그대로 쓴다. `UNIQUE(tenant,purpose,source_ref)` 로 같은 basis 요청이 수렴한다 | 0145 의 binding·취소 트리거를 목적별로 재정의하므로 0051·0145·0147·0151 가드 회귀를 모두 실행한다 |
| 재판단 run 은 mgr01 `reassess` 단계, subject 는 Case | D68-18(재확인은 모델을 부르지 않는다)을 지키며, 결정 생산자 규칙을 단계별로 확장한다 | `_producer` 와 `require_private_*_pins` 를 넓히므로 결정 PG 시험 전체를 회귀로 실행한다 |
| 실제 도구는 `create_agent(tools=[...], response_format=ToolStrategy(...))` 로 공급 | 에이전트 루프와 구조화 출력은 생태계 계약이 정본이다(AGENTS.md 1·2번). 자체 반복 루프를 만들지 않는다 | 모델 호출이 2회 이상이 될 수 있다. 호출 수는 기존 `ModelCallBudget` 과 예산 계약으로 제한한다 |
| 재판단 키는 `reassess:{case}:{변화를 확인한 약속}:{원천 watermark digest}` (Phase 2 에서 변경) | 같은 회차의 재실행은 약속 1개로 수렴하고, 자료가 A→B→A 로 돌아와도 마지막 변화가 다시 예약된다 | 재확인 transaction 은 결정 basis 를 계산할 수 없으므로 원천 digest 를 쓴다. 판단 시점의 사실은 재판단 run 이 다시 읽는다 |
| 실행 대장의 P68-K08 은 한 항목을 유지한다 | 49개 작업 목록과 Q03 의존 표를 바꾸지 않는다. K08-A 완료를 근거로 기록하고, K08-B·C 가 남았음을 limitations 에 적는다 | 대장 상태는 K08-B·C 가 끝날 때까지 in_progress 로 남는다 |

## Implementation Phases

### Phase 0: 설치본 동작 확인
- 설치본 langchain 1.3.15, langgraph 1.2.11, langchain-core 1.5.4 에서 `create_agent` 가 실제 tool 호출과 `ToolStrategy` 최종 출력을 같은 run 에서 처리하는지 확인한다. context7 공식 문서와 대조하고, `uv run` 으로 controlled fake model 탐침을 실행한다.
- 결과를 계획서 Notes 에 기록한다. 동작이 다르면 Phase 3 설계를 고친 뒤 승인을 다시 받는다.

### Phase 1: 재판단 도메인 규칙
- RED: `test/unit/domain/test_manager_reassessment.py`. `read_changed` 만 촉발한다. resolve, attention, needs_takeover, 종료 업무는 제외한다. 같은 basis digest 는 같은 키다. 같은 basis 에서 같은 행동이 반복되면 escalate 한다. 변화 없이 상한에 도달하면 no_progress 다.
- GREEN: `manager_reassessment.py`, `wakeup_commitment.py` 목적 추가.

### Phase 2: 0153 원장 목적과 예약
- RED: `test/integration/test_manager_reassessment_requests_pg.py`. 같은 basis 요청 2회는 약속 1개로 수렴한다. 재확인 약속과 재판단 약속이 공존한다. monitoring 을 떠나면 재판단 약속도 취소된다. 재판단은 재확인 회차 상한을 쓰지 않는다. 다른 tenant 는 거절된다.
- GREEN: 0153(목적 CHECK, binding·취소 트리거의 목적별 분기, owner 조회의 목적 확장), 예약 어댑터, K06 consumer 의 `read_changed` 예약 연결. claim 대상 확장은 소비자가 생기는 Phase 4 에서 한다.

### Phase 3: 재판단 use case, 결정 CAS, 실제 도구
- RED: `test/unit/application/test_reassess_manager_case.py`, `test/unit/agents/test_manager_reassess_intelligence.py`. 수직 시험은 Phase 4 의 `test/integration/test_manager_reassessment_tick_e2e_pg.py` 로 합쳤다(Notes 참조). controlled model 로 자료 부족은 대기·자료 요청, 자료 충족은 계산으로 분기한다. 결정은 `decision_version=n+1` 과 `supersedes_decision_id` 를 가진다. 판단 중 새 사건이 오면 select CAS 거절 뒤 재예약 1회가 일어난다. 카탈로그 밖 도구는 거절 기록, 예산 소진은 escalate 다.
- GREEN: use case, 포트, `reassess` 지시와 도구 공급, `_producer` 확장.

### Phase 4: tick 연결과 수직 e2e
- RED: `test/integration/test_manager_reassessment_tick_e2e_pg.py`. 판매량만 저장하고 tick 을 실행하면 재판단 결과는 대기다. 원가를 저장하고 tick 을 실행하면 결과는 계산과 다른 다음 행동이다(R68-19 수용 관측). 재판단 run 생성 직후 프로세스를 바꿔도 같은 run 이 회수된다. 완료 projection 을 fixture 로 만들지 않는다.
- GREEN: `manager_reassess_consumer.py`, 재판단 목적 claim 쿼리, 0149 heartbeat backlog 의 목적 확장, composition(`MANAGER_REASSESSMENT_ENABLED`, 기본 꺼짐).
- 기록: simplify, verify 서브에이전트, 실행 대장, TESTING.md, acceptance-matrix(R68-19).

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| 설치본의 tool 호출과 ToolStrategy 동시 사용이 문서와 다르다 | Med | High | Phase 0 에서 먼저 확인하고, 다르면 설계를 고쳐 다시 승인받는다 |
| 원장 트리거 재정의가 K05·K06·K07 동작을 바꾼다 | Med | High | 목적별 분기만 추가하고, 가드·원장·재확인·inbox PG 시험 전체를 회귀로 실행한다 |
| 결정 생산자 규칙 확장이 다른 subject 의 결정을 허용한다 | Low | High | stage `reassess` 와 subject `case` 의 조합만 허용하고, 기존 거절 시험을 유지한다 |
| 재판단 반복으로 모델 비용이 늘어난다 | Med | Med | `read_changed` 만 촉발하고, 같은 basis 는 1회로 수렴하며, 반복 행동은 사람에게 넘긴다 |
| 실제 경로의 완료는 여전히 점주 확인을 요구한다 | High | Low | K06·K07 과 같은 seam 으로 확인하고 limitations 에 기록한다 |

## Rollback Strategy

- `MANAGER_REASSESSMENT_ENABLED` 를 끄면 재판단 약속은 claim 되지 않고 원장에 남는다. K06 consumer 는 예약하지 않는다.
- 0153·0154 는 forward-only 이다. 코드 커밋을 되돌려도 목적 CHECK, 결과 표, 재정의된 함수는 남는다. 재판단 약속이 없으면 기존 동작과 같다.
- 플래그를 끄거나 코드를 되돌리면 이미 예약된 active 재판단 약속이 원장에 남는다. 또한 0154 의 heartbeat 함수는 재판단 약속도 대기 시간에 포함하므로, 남은 약속이 '처리 지연' 표시를 계속 켤 수 있다. 따라서 되돌린 뒤에는 운영자가 maintenance 역할로 남은 재판단 약속을 취소해야 한다. 대상은 `agent_wakeup_commitments` 의 `purpose='case_reassessment' AND status='active'` 행이며, 업무를 사람에게 넘기는 방식(needs_takeover 전환)을 쓰면 0153 트리거가 약속을 함께 취소한다.
- 0154 의 결정 생산자 트리거는 `reassess` 단계를 추가로 허용할 뿐이다. 재판단 run 이 없으면 plan 단계의 판정은 0140 과 같다.

## Progress Tracking

- Phase 0: 100%
- Phase 1: 100%
- Phase 2: 100%
- Phase 3~4: 100%

## Notes & Learnings

- Phase 0(2026-10-05). 설치본 langchain 1.3.15, langgraph 1.2.11, langchain-core 1.5.4 에서 순서가 정해진 가짜 모델로 탐침을 실행했다. 먼저 `create_agent(tools=[도구], response_format=ToolStrategy(스키마, handle_errors=False))` 는 도구와 구조화 출력 도구를 함께 bind 한다. 다음으로 모델의 첫 도구 호출이 실제로 실행되고, 그 ToolMessage 를 받은 뒤의 호출이 `structured_response` 로 반환된다. 또한 카탈로그 밖 도구 호출은 실행되지 않고 `status=error` ToolMessage('is not a valid tool')로 남으며 run 은 계속된다. 따라서 거절 기록은 이 메시지에서 추출한다. 반면 최종 출력의 `tool_name` 이 카탈로그 밖을 가리키는 경우는 프레임워크가 막지 않으므로 결정론 검증이 거절해야 한다. context7 공식 문서의 설명과 일치한다. 설계 변경은 없다.
- Phase 1~2(2026-10-05). 재판단 도메인 규칙, 0153 원장 목적, K06 consumer 의 예약 연결을 구현했다. 먼저 검증 서브에이전트가 0153 의 함수 재정의를 0145·0148 정의와 줄 단위로 비교했고, 재확인 행의 판정이 바뀌지 않음을 확인했다. 다음으로 단순화 제안 가운데 원장 예약 공통 본문 추출, 예약 판단 전 조건 확인, 시험 상수·헬퍼 정리를 반영했다. 마지막으로 PG 회귀(원장, 재확인, inbox, 업무 API)를 다시 실행했다.
- 계획과 다른 점 1(재판단 키). 계획은 키를 결정 basis digest 로 정했지만, 재확인 transaction 은 결정 basis 를 계산할 수 없다. 따라서 키는 원천 watermark digest 와 변화를 확인한 원장 약속 ID 로 만든다. 또한 약속 ID 를 키에 넣어, 자료가 A→B→A 로 돌아온 경우에도 마지막 변화가 다시 예약되게 했다(검증 R3). 결정 basis digest 함수는 production 호출처가 없어 제거했다.
- 계획과 다른 점 2(범위). Phase 2 문장은 0153 이 claim 대상을 확장한다고 적었지만, 소비자가 없는 상태에서 확장하면 처리되지 않는 claim 이 생긴다. 따라서 claim 대상 확장과 0149 heartbeat backlog 의 목적 확장은 Phase 4 로 옮겼다(검증 R2). Phase 4 가 끝날 때까지 모든 배포 환경에서 `MANAGER_REASSESSMENT_ENABLED` 를 끈 상태로 유지해야 한다.
- 예약 실패 처리. 재판단 예약은 재확인 결과와 같은 transaction 에서 기록한다. 따라서 예약이 실패하면 회차 결과 전체가 롤백되고, K06 이 그 회차를 사람에게 넘긴다. 반면 예약만 분리하면 결과 표에 `read_changed` 가 남아 다음 회차가 `read_unchanged` 로 분류되므로, 새 사실이 기록 없이 재판단 기회를 잃는다. 이 경로는 `test_a_failed_reservation_rolls_the_whole_round_back` 으로 확인한다(검증 R4).
- 남긴 항목. 0153 binding 에 알 수 없는 목적을 거절하는 분기가 없다. 현재는 목적 CHECK 가 막으므로, 다음 목적을 추가하는 migration 에서 함께 둔다(검증 R6). 다른 엔티티 모듈의 비공개 검증 함수를 import 하는 것은 저장소 관례이므로 유지한다(검증 R7).
- Phase 3~4(2026-10-05). 재판단 use case, 포트, 결과 저장, tick 연결을 구현했다. 계획은 Phase 3 에서 use case 와 결정 CAS 를, Phase 4 에서 tick 연결을 나눠 만들도록 정했다. 그러나 결정 CAS 는 실제 run 과 claim 이 있어야 검증할 수 있으므로 두 단계를 함께 구현했다. 따라서 수직 시험은 `test_manager_adaptive_next_action_pg.py` 가 아니라 `test/integration/test_manager_reassessment_tick_e2e_pg.py` 하나로 두었다. 단위 시험은 `test_reassess_manager_case.py`(use case 순서), `test_manager_reassess_intelligence.py`(실제 도구 호출, 카탈로그 밖 도구, 선택지 제한, 기록 상한, run 결합)다.
- 계획과 다른 점 3(결과 표). 재판단 결과는 재확인 결과 표(0147)에 넣지 않고 0154 `agent_manager_reassessment_results` 에 둔다. 재확인 결과는 원천 조회 상태를 기록하지만, 재판단 결과는 모델의 최종 후보 코드와 도구 호출 기록(최대 32건)을 남겨야 하기 때문이다. 결과 행은 결정 저장, head 선택, 약속 소비, claim 완료와 같은 transaction 에서 기록한다. 재실행된 run 은 이 행을 먼저 확인하므로 모델을 다시 부르지 않는다.
- 계획과 다른 점 4(결정 생산자 트리거). 0140 트리거는 plan 단계만 mgr01 결정 생산자로 허용했다. 따라서 0154 가 `reassess` 단계를 Case subject, 인수 handoff 없음, 업무별 재판단 지시 ref 조합으로만 허용하도록 재정의한다. Python `_producer` 도 같은 규칙을 적용한다.
- 모델에 주는 사실. 원천 값은 프롬프트에 넣지 않는다. 대신 업무 basis 에 묶인 고정 문장 1개('원천 자료가 바뀌어 접수된 업무를 다시 판단합니다.')를 주고, 바뀐 값은 run 의 읽기 도구로 읽게 한다. 새 basis 항목을 사실로 추가하면 select 의 basis 비교가 깨지기 때문이다. 도구 미들웨어는 레지스트리가 만든 sanitized `trusted_projection` 만 모델에 돌려준다.
- 판단 중 재예약과 이전 약속의 종료. 판단 중 새 사실이 도착하면 head 선택이 거절되고 같은 회차에서 재판단을 다시 예약한다. 그런데 같은 사실을 읽은 K06 회차가 먼저 자기 재판단을 예약하면 키가 달라 이전 약속이 대체될 수 있다. 이 경우 이전 약속은 판단 없이 `commitment_closed` 로 닫히고, 남은 약속 1개가 새 사실을 반영한다. 시험은 두 순서를 모두 허용한다.
- 반복·상한 규칙에는 선택된 결과와 재예약된 결과를 모두 넣는다(검증 R2). 따라서 판단 중 사실이 계속 바뀌어도 상한에 도달하면 사람에게 넘긴다. 반면 모델에 주는 이전 행동은 선택된 head 의 행동이다. 재예약된 판단은 선택되지 않았기 때문이다.
- 오류 분류(검증 R4, R9). 접수자 권한을 잃은 경우만 `owner_access_lost` 로 사람에게 넘긴다. run lease 상실이나 다른 run 의 회차는 InvalidValue 로 run 을 실패시키며, 약속이 먼저 닫혔거나 업무가 monitoring 을 떠난 경우는 판단 없이 닫는다. `hand_over` 와 `reserve_again` 도 run lease 를 transaction 안에서 다시 확인한다. 닫힘 사유는 `case_not_monitoring` 과 `commitment_closed` 로 구분한다(검증 R6).
- 도구 선택지(검증 R3, R7). 영업일이 없는 F03·F05 run 은 도구 선택지가 비어 있다. 판단기는 run 의 도구 공급자가 만든 도구 가운데 입력의 선택지에 있는 도구만 모델에 bind 하고, 미들웨어도 같은 목록으로 제한한다. 레지스트리가 지원하더라도 선택지 밖 도구는 카탈로그 밖 호출로 기록하고 실행하지 않는다. 선택지가 비어 있어도 기록 미들웨어는 유지하므로, 모델이 이름으로 부른 도구도 거절 기록에 남는다(재검증 N2). 또한 도구 호출 기록은 결과 행 상한인 32건에서 멈추고, 그 뒤 호출은 실행하지 않는다.
- 잠금 순서(검증 R8). `current_case_basis` 는 select 와 같은 순서(업무 행, 다음으로 correlation)로 잠근다. 또한 select 는 binding 검토를 먼저 하고 그 뒤에 basis 와 신선도 판정 시각을 읽는다. 따라서 binding 거절이 원천 만료보다 먼저 나며, K08-A 이전 동작과 같다(재검증 N1).
- 판단 전 충돌과 판단 뒤 충돌의 처리(재검증 N3). 판단 전 `load` 에서 나는 충돌(선택된 head 없음, 접수 목표 조회 실패, 최신 원천 세대 만료)은 모델을 부르지 않고 `case_unavailable` 로 사람에게 넘긴다. 약속이 닫혔거나 업무가 monitoring 을 떠났으면 결과 포트가 현재 상태로 사유를 다시 정해 닫는다. 반면 판단 뒤 head 선택이 거절되면 판단 중 사실이 바뀐 것이므로 재판단을 다시 예약한다. 원천 세대 만료는 다음 재확인이 해소할 수도 있지만, 판단 전에 이미 만료된 근거로는 판단할 수 없으므로 사람에게 넘기는 것을 의도된 동작으로 둔다. 원인별 사유 코드 분리는 운영 기록을 보고 후속으로 정한다.
- 남은 한계. 먼저 크래시가 결과 commit 직전에 일어나면 재실행된 run 이 모델을 한 번 더 부를 수 있다. 결과 행은 1개만 남는다. 다음으로 재판단으로 선택된 head 를 실행하는 dispatcher 는 아직 없다. 선택된 계산·대기 행동은 다음 K06 회차와 화면이 읽는다. 마지막으로 K08-B(지시 충돌·HOLD·change 의도 소유자)와 K08-C(초안 revision·후보·교정)는 M3 에서 진행한다.
- 단순화 제안 가운데 반영하지 않은 항목. 재확인 run 과 재판단 run 생성 클래스를 합치는 제안(S2)은 커밋된 K06 경로를 바꾸므로 보류했다. plan 과 재판단의 후보 검증을 합치는 제안(S5, S6)은 plan 오류 메시지와 입력 형식을 바꾸므로 보류했다.
