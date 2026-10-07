# PLAN68 매니저 불변식 분류: 제품·보안 보장(P)과 단계 파이프라인 설계 산물(D)

작성일: 2026-10-07 · 정적 읽기만 수행했다(시험·DB·서버·git 쓰기 명령 미실행).

## 1. 분류 기준

### 1.1 읽은 범위

- 시험: `git ls-files -z -- test`에서 파일명에 manager, wakeup, responsib, round, reassess, recheck, intent, conversation, contact 가 들어간 `.py` 파일과 미추적 파일 `test/unit/runtime/test_manager_decision_runtime_round.py`를 합쳐 182개 파일을 읽었다. 이름이 우연히 겹친 grounding, roundtrip 파일은 제외했다. `def test_`/`async def test_` 정의는 1,508개이고 전체 43,453줄이다(`grep -cE '^\s*(async )?def test_'`로 집계했다. `parametrize` 확장 수는 세지 않았다).
- SQL: `src/infrastructure/persistence/migrations/0139*.sql`~`0177*.sql` 39개 파일이다. 이 범위에 `CREATE FUNCTION` 정의문 126개, `CREATE TRIGGER` 정의문 83개, `CREATE POLICY` 정의문 72개가 있다(39개 파일을 합쳐 `grep -ciE`로 센 줄 수다. `DO` 반복문 안의 `EXECUTE format('CREATE TRIGGER ...')`는 1개로 셌으므로 실제 생성 수는 더 많다). 0139와 0140은 원본 0139~0153을 한 파일로 통합한 것이다(`0139_manager_conversation_foundation.sql:1-7`, `0140_manager_intent_pipeline.sql:1-7`).
- 시험이 0139 이전 테이블(`manager_cases`, `graph_runs`, outbox, approval)을 함께 검증하는 경우가 있어서, 그 부분은 '0139 범위 밖'이라고 표시했다.

### 1.2 P(제품·보안 보장)의 판정 기준

자율형 설계에서 에이전트 루프가 흐름을 소유하게 되어도 고객, 점주, 직원, 규제 관점에서 계속 참이어야 하는 성질을 P로 분류했다. 판정 질문은 '이 불변식을 지우면 사용자나 제3자가 해를 입거나 약속이 깨지는가'이다. 구체적으로 아래 10가지 축 가운데 하나에 속하면 P로 분류했다.

| 축 | 뜻 | 대표 근거(코드에서 확인) |
|---|---|---|
| P1 현재 권한 | 실행·재생·읽기 시점마다 현재 active membership, 역할, 매장 범위를 다시 확인한다. 토큰에 남은 과거 역할이나 원래 요청자의 역할을 믿지 않는다. | `0139_manager_conversation_foundation.sql:116-124`(`manager_conversation_member`), `:410-441`(`manager_repository_scope_allowed`) |
| P2 격리 | tenant·store 격리, FORCE RLS, 교차 tenant 행 차단 | `0139:284-317`, `0139:505-516` |
| P3 비공개 원문 | 대화 원문, 해석, 증거, plan 후보는 접수자(owner_actor_id)만 열람한다. HQ 관리자, 직원, 다른 점주도 열람하지 못한다. | `0139:305-309`, `0140:709-714`, `0140:953-958` |
| P4 외부 효과 승인 결속 | 승인된 수신자, 문구, 기간, 시각이 바뀌면 다시 승인을 받아야 하고, 승인 없이 외부 효과가 나가지 않는다. | 0157, 0163~0166(2장 표 참조) |
| P5 명령 멱등 재생 | 같은 멱등 키는 처음 영수증을 돌려주고, 같은 키에 다른 본문은 409로 거절한다. | `0139:99-112`, `0140:223-236` |
| P6 회차당 외부 효과 중복 없음 | 같은 회차, 같은 수신자, 같은 단계에 연락이 두 번 나가지 않는다. | 0164~0166 |
| P7 중지 뒤 미래 행동 차단 | 중지(stop) 요청이 승인, 실행, outbox, 다음 확인 약속을 모두 막는다. | `0139:574-575`, 0145·0147·0172 |
| P8 보존 기한(TTL) | 비공개 원문과 파생물이 유한 기한을 넘지 않고, 재생이나 수락으로 기한이 늘어나지 않는다. | `0139:161-174`, `0139:476` |
| P9 예산·한도 | 모델 호출 횟수, 재판단 횟수, 재시도 횟수, 회차 수가 유한하고, 한도를 넘으면 사람에게 넘긴다. | `0158`, `0147` |
| P10 감사 기록 | 상태 변경과 결정에는 같은 트랜잭션의 append-only 감사 이벤트가 있다. 감사 행은 수정·삭제할 수 없다. | `0139:500-504`, `0139:667-702` |

추가로 아래 두 축도 P로 분류했다. 둘 다 사용자가 직접 보는 약속이기 때문이다.

- P11 완료 주장의 정직성: 영수증 없는 '전달됨', 계약 증거 없는 '완료', 살아 있는 소비자 없는 '다음 확인 예정'을 화면에 표시하지 않는다(`test/unit/domain/test_manager_case_decisions.py:143`, `test/integration/test_manager_work_detail_pg.py:89`).
- P12 모델 출력의 권한 한계: 모델이 도구 범위, 대상 매장, 근거, 시간을 지어내지 못한다. 모델이 고른 도구가 동결된 정책의 도구 집합을 넘지 못한다(`0140:929-946`, `test/unit/agents/test_manager_intelligence.py:114`).

2장 표를 작성하면서 아래 두 축을 더 추가했다. 둘 다 PLAN_68A §4.4 실패 표에 제품 요구로 적혀 있기 때문이다.

- P13 상충하는 사람 지시의 보류: 정당한 권한자들의 지시가 충돌하면 해당 행동만 보류한다(`docs/plans/PLAN_68A_agent_manager_contracts.md:302`, `0155:175-241`).
- P14 원천 사건 수신의 내구성: 원천 자료 저장과 수신 기록이 같은 커밋에 생기고 재전달은 한 사건으로 합쳐진다(`0150:7-53`, `0139:445-480`).

### 1.3 D(단계 파이프라인 설계의 산물)의 판정 기준

현재 설계가 '단계를 나누고 단계 사이에 결과를 넘기는 방식'을 택했기 때문에만 필요한 장치를 D로 분류했다. 판정 질문은 '에이전트 루프 하나가 한 번의 실행에서 같은 일을 하면 이 장치가 지키는 대상이 존재하는가'이다. 예를 들면 아래와 같다.

| 축 | 뜻 | 대표 근거(코드에서 확인) |
|---|---|---|
| D1 단계별 claim·lease | 단계마다 따로 잡는 claim, generation, lease, purpose 어휘 | `0139:207-282`, `0147_manager_wakeup_claims.sql` |
| D2 단계별 결과 테이블 | interpretation, work evidence, plan result, recheck result, reassessment result, item result | `0140:586`, `0140:727`, `0140:820`, `0148:42`, `0154:11`, `0143:2` |
| D3 decision handoff 종류 | `producer_handoff_ref`, 초기 결정과 수락 결정의 이중 경로, 회차 복사 결정 | `0140:384-429`, 0174 |
| D4 head 선택 | `agent_action_heads`와 `agent_decision_selections`, head_version CAS | `0139:779-902`, `0139:1008-1062` |
| D5 runtime pin 다시 묶기 | 배포가 바뀐 뒤 회차 결정의 artifact digest와 toolset을 다시 묶는 규칙 | `0177_manager_round_head_runtime_repin.sql` |
| D6 HMAC envelope | 저장소 검증 증명(proof). 같은 트랜잭션, 같은 본문, 같은 호출자를 HMAC으로 묶는다. | `0139:932-1062` |
| D7 snapshot hash 동일성 | `graph_runs.runtime_identity.authority_context`의 단계 라벨(`manager_stage`, `manager_instruction_ref`, `manager_input_sha256`)과 행 값의 일치 | `0140:635-661`, `0140:1025-1046` |
| D8 publication 원자성 | 메시지 하나의 모든 항목 결과가 함께 공개되는 묶음 규칙 | `0140:122-178`, `0143` |

3장 표를 작성하면서 D9(Case 상태 기계의 단계별 분기), D10(consumer 단위 조립·플래그·demo harness), D11(작업자 전용 좁은 조회 함수)을 더 추가했다. 키워드 분류 규칙(`scratchpad/classify.py`)에는 D9와 D11이 없고, D10은 `DC` 규칙으로 집계했다.

### 1.4 판정 규칙

- 한 장치가 P를 지키는 '수단'이면서 단계 구조 때문에 모양이 정해진 경우, 지키는 대상은 P로, 장치의 모양은 D로 나눴다. 예를 들어 '해석 결과는 살아 있는 claim이 있을 때만 저장된다'(`0140:623-663`)에서 '살아 있는 claim'은 D1이지만 같은 조건 안의 '현재 owner가 active이고 원문 기한이 남았다'는 P1·P8이다. 이런 항목은 P 표에 P 부분만 적고, D 표에는 D 부분만 적었다.
- 경계가 분명하지 않은 항목은 4장에 따로 모았다.
- '코드에서 확인'은 해당 줄을 직접 읽은 경우다. '추정'은 시험 이름, 주석, 함수명만 보고 판단한 경우다. 표의 근거 열에서 구분했다.

## 2. P 불변식 표

표의 시험 위치는 `test/` 아래 경로와 `def test_` 정의 줄이다. SQL 위치는 `src/infrastructure/persistence/migrations/` 아래 파일 번호와 줄이다. '대략 시험 수'는 시험 이름의 키워드로 센 값이며 한 시험이 여러 행에 중복으로 들어간다(분류 스크립트 `scratchpad/classify.py`). 따라서 행끼리 더하면 안 되고 크기를 비교하는 용도로만 써야 한다. 근거 열의 '확인'은 해당 SQL 본문이나 시험 본문을 직접 읽은 경우이고, '이름'은 시험 이름으로만 판단한 경우다.

| 번호 | 불변식 | 강제 위치: 시험 | 강제 위치: SQL | 대략 시험 수 | 자율형 설계에서 둘 위치 | 근거 |
|---|---|---|---|---|---|---|
| P1 | 실행, 읽기, 재생, 커밋 시점마다 현재 active membership과 역할, 매장 범위를 다시 확인한다. 토큰의 과거 역할, 접수 당시 역할, 원래 요청자의 권한을 믿지 않는다. 사람 actor가 없는 작업자는 후보 역할만 받고 사람 세션으로 다시 들어가 확인한다. | `integration/test_manager_conversations_api_pg.py:237`, `:408`, `:486`; `integration/test_manager_conversations_pg.py:142`; `integration/test_manager_decisions_pg.py:307`, `:378`; `integration/test_manager_events_pg.py:182`, `:198`, `:324`; `integration/test_manager_intents_api_replay_pg.py:37`; `integration/test_manager_interpretation_checkpoint_pg.py:371`; `integration/test_manager_message_input_pg.py:209`, `:243`; `integration/test_manager_plan_source_pg.py:171`; `integration/test_manager_work_evidence_pg.py:168`, `:269`, `:349`; `integration/test_manager_message_processing_pg.py:275`, `:368`, `:401`, `:685`; `integration/test_manager_recheck_tick_e2e_pg.py:286`; `integration/test_manager_responsibility_rounds_pg.py:102`, `:347`; `integration/test_manager_contact_product_approval_pg.py:155`; `integration/test_manager_contact_app_delivery_pg.py:231`; `unit/domain/test_manager_recheck.py:37`; `unit/application/test_run_manager_messages.py:87`, `:95` | `0139:116-124`(`manager_conversation_member`), `0139:410-441`(`manager_repository_scope_allowed`, 사람은 bound membership, 서비스는 credential version과 revocation epoch), `0139:345-399`(`retire_manager_message`의 `access_revoked`), `0139:524-546`(현재 정책 버전·hash), `0140:340-349`(수락은 현재 사람 owner만), `0155:153-173`, `0172:183-190`, `0148:13-38`·`0172:138-162`(후보 역할만 반환), `0166:75-79`·`0166:148-152`(수신 직원의 현재 고용) | 약 130개 | 도구 사전 조건(매 호출마다 membership 재해석), middleware(모델 호출 직전 권한 재확인, `message_input_pg:209`가 요구하는 모델 turn 사이 재확인), DB RLS 함수 유지 | 확인 |
| P2 | tenant·store 격리. 관리 표는 FORCE RLS이고 `(tenant_id, …)` 복합 FK로 교차 tenant 결속을 막는다. 매장 관리자는 다른 매장이나 tenant 전체 범위에 쓰지 못한다. | `security/test_manager_conversation_rls_pg.py:34`, `:103`, `:244`, `:255`; `security/test_manager_case_persistence_security.py:24`, `:39`, `:75`; `integration/test_manager_case_api_pg.py:520`; `integration/test_manager_decisions_pg.py:752`; `integration/test_manager_events_pg.py:240`, `:256`, `:341`; `integration/test_manager_responsibilities_pg.py:418`, `:443`; `integration/test_manager_wakeup_claims_pg.py:143`; `integration/test_manager_work_evidence_pg.py:361`; `integration/test_manager_contact_direct_approval_fence_pg.py:489` | `0139:284-317`, `0139:505-516`, `0139:706-734`, `0139:904-930`, `0140:180-198`, `0145:108-114`, `0147:85-91`, `0150:106-112`, `0164:82-87`, `0172:39-50`; 복합 FK 예 `0139:27`, `0139:35-36`, `0139:764-768` | 약 70개 | DB RLS(그대로 유지), 도구 사전 조건(호출 scope 고정) | 확인 |
| P3 | 비공개 대화 원문과 파생물(해석, 증거, plan 후보, 항목 결과)은 접수자 owner만 읽는다. HQ 관리자, 다른 점주, 직원은 읽지 못한다. 작업자 탐색은 메타데이터만 받는다. 비공개 입력은 trace, callback, 예외 문구, 캐시, 공개 승인 payload로 새지 않는다. | `security/test_manager_conversation_rls_pg.py:34`, `:182`, `:290`, `:299`; `security/test_manager_intelligence_privacy.py:42`, `:73`, `:80`, `:90`; `unit/agents/test_manager_intelligence.py:304`, `:367`, `:387`; `integration/test_manager_conversations_api_pg.py:369`, `:388`; `integration/test_manager_intent_acceptance_pg.py:86`, `:288`; `integration/test_manager_contact_preparation_pg.py:320`; `integration/test_manager_message_discovery_pg.py:22`, `:55`; `integration/test_manager_work_sources_pg.py:122`; `unit/api/test_manager_conversations_api.py:165`, `:247`, `:315` | `0139:132-140`(`manager_conversation_visible`), `0139:305-309`, `0140:71-76`, `0140:209-212`(intent_draft 결정 RESTRICTIVE), `0140:709-714`, `0140:804-809`, `0140:953-958`, `0143:97-101`, `0141:1-32`(탐색은 메타데이터만), `0149:1-6`(heartbeat는 플랫폼 수치만), `0167:29-47`(직원은 자기 항목만) | 약 120개 | DB RLS(private 표), middleware(trace·callback 차단, 모델 호출 전 개인정보 차단), 도구 출력 정제 | 확인 |
| P4 | 외부 효과는 사람이 검토한 그대로만 나간다. 수신자 집합(1~10명), 채널 app, 목적 transactional, 문구, 기간, 후속 시각, 발신자가 승인 payload에 고정되고 바뀌면 새 검토가 필요하다. 승인된 step과 영수증의 수신자·phase·payload hash가 같아야 하고, nonce를 소비한 승인만 실행된다. 에이전트 주체는 승인자가 될 수 없다. | `integration/test_manager_contact_app_delivery_pg.py:69`; `integration/test_manager_contact_preparation_api_pg.py:136`; `integration/test_manager_contact_preparation_pg.py:201`; `integration/test_manager_contact_reviewed_time_pg.py:102`, `:134`; `integration/test_manager_contact_product_approval_pg.py:97`; `integration/test_manager_contact_direct_approval_fence_pg.py:281`, `:307`; `integration/test_manager_contact_aggregate_dispatch_fence_pg.py:347`, `:404`; `unit/domain/test_manager_contact_delivery.py:44`, `:117`; `unit/domain/test_manager_contact_preview.py:123`; `unit/domain/test_manager_contact_selection.py:131`, `:194`; `unit/infrastructure/test_manager_contact_approval_staging.py:162`, `:203` | `0157:8-50`(공개 preview 형태), `0157:54-73`(승인 범위 불변), `0163:4-29`·`0163:31-85`(검토된 후속 시각), `0164:31-77`(준비 행 CHECK), `0165:17-39`(실행 링크는 고정 권한과 일치), `0166:111-191`(영수증은 승인된 step·payload·수신자·phase·시각과 일치), `0162:8-48`(승인 step 봉투 불변), `0159:19-21`(에이전트 주체는 승인 불가) | 약 180개 | 승인 엔진, outbox(dispatch fence), approval payload DB CHECK | 확인 |
| P5 | 명령 멱등 재생. 같은 actor·같은 키·같은 본문은 처음 영수증을 돌려주고, 같은 키에 다른 본문은 409로 거절한다. 응답 유실 뒤 재요청도 같은 영수증을 받는다. | `integration/test_manager_conversations_api_pg.py:448`, `:469`; `integration/test_manager_conversations_pg.py:123`, `:337`, `:353`; `integration/test_manager_intents_api_replay_pg.py:51`, `:76`; `integration/test_manager_intent_dismissal_pg.py:54`, `:62`; `integration/test_manager_responsibilities_pg.py:204`, `:238`; `integration/test_manager_contact_preparation_pg.py:189`; `integration/test_manager_message_recovery_pg.py:273`; `unit/api/test_manager_conversations_api.py:329` | `0139:99-112`(대화 명령 PK), `0139:621-640`(책임 명령 PK와 불변), `0140:223-236`(confirm 명령 UNIQUE), `0144:16`, `0155:46`, `0164:25`, `0145:24`(같은 원천은 같은 약속) | 약 85개 | 도구 사전 조건(명령 키 원장), DB UNIQUE | 확인 |
| P6 | 같은 회차, 같은 입력, 같은 수신자에 대해 업무나 외부 효과가 두 번 생기지 않는다. 작업자 종료, 재시작, 동시 실행에서도 같다. 연락은 (공백, 수신자, phase)마다 한 번이고, 이미 답한 직원에게 다시 연락하지 않는다. 밀린 회차는 최신 회차 하나로 합친다. | `integration/test_manager_contact_app_delivery_pg.py:168`, `:313`; `unit/domain/test_manager_contact_selection.py:55`, `:64`, `:161`; `integration/test_manager_contact_product_approval_pg.py:77`; `integration/test_manager_intent_acceptance_pg.py:300`, `:506`; `integration/test_manager_intent_families_pg.py:536`; `integration/test_manager_responsibility_rounds_pg.py:52`; `unit/domain/test_manager_responsibility_round.py:86`, `:296`; `integration/test_manager_wakeup_recovery_pg.py:118`; `integration/test_manager_message_recovery_pg.py:217`, `:234`; `integration/test_manager_next_check_owner_pg.py:217` | `0166:36-37`(발행 phase 1회 UNIQUE), `0166:163-189`(건너뜀 사유 증거), `0165:12`, `0147:28-29`(회차당 run 1개), `0172:25-27`(회차 key·자식 Case 1개), `0145:31-32`(주체·목적당 활성 약속 1개), `0140:257-258` | 약 60개 | outbox(효과별 멱등 키, phase UNIQUE), DB UNIQUE | 확인 |
| P7 | 중지, 사람 인수, 감시 해제 뒤에는 미래 행동이 생기지 않는다. 진행 중인 step은 끝까지 가되 그 다음 효과는 막힌다. 중지와 승인·발행이 경합하면 먼저 커밋한 쪽만 유효하다. 사람이 맡은 Case는 원천 자료가 와도 에이전트가 상태를 바꾸지 않는다. | `integration/test_manager_case_approval_outbox_pg.py:175`, `:271`, `:305`, `:366`, `:406`; `integration/test_manager_contact_app_delivery_pg.py:627`, `:723`, `:772`; `integration/test_manager_contact_prepared_stage_pg.py:76`, `:107`; `integration/test_manager_contact_product_approval_pg.py:112`, `:238`; `integration/test_manager_contact_runtime_link_pg.py:184`, `:223`; `integration/test_manager_responsibilities_pg.py:253`, `:353`; `integration/test_manager_next_check_owner_pg.py:139`; `integration/test_manager_source_inbox_pg.py:276`, `:443`; `unit/domain/test_manager_responsibility_round.py:117`, `:223`; `unit/domain/test_manager_next_action_contracts.py:306`; `unit/infrastructure/test_manager_case_stop_epoch.py:13` | `0139:574-575`·`0139:608-613`(STOP_REQUESTED와 CAS), `0145:93-106`·`0153:47-58`(감시 해제 시 약속 취소 트리거), `0157:43`·`0164:60`(stop_epoch=0), `0165:26`, `0166:128`·`0166:134-145`(run·step·outbox 취소 여부), `0172:191-198`(중지된 부모는 회차 없음), `0177:43-44`, `0151:117`·`0151:125`(owner_kind='agent'만 전환) | 약 120개 | middleware(매 도구 호출 전 stop epoch 확인), outbox(대기 효과 취소), DB 상태 CAS | 확인 |
| P8 | 보존 기한(TTL). 원문, 해석, 증거, 결정, 사건은 유한 기한을 가지며 상한은 1년이다. 파생물 기한은 원문 기한을 넘지 못하고, 재생·중지·수락으로 기한을 늘리지 못한다. 만료된 최신 사실이 더 오래된 사실을 되살리지 않는다. 운영 snapshot은 비공개 원문과 별도 기한으로 남는다. | `integration/test_manager_message_input_pg.py:124`, `:137`, `:160`; `integration/test_manager_events_pg.py:291`; `integration/test_manager_responsibilities_pg.py:567`; `security/test_manager_conversation_rls_pg.py:85`; `integration/test_manager_decisions_pg.py:644`, `:695`; `integration/test_manager_intent_restore_pg.py:169`, `:185`; `integration/test_manager_plan_acceptance_pg.py:170`, `:211`; `integration/test_manager_reviewed_goal_pg.py:54`, `:118`; `integration/test_manager_message_processing_pg.py:318`, `:718`, `:727`; `unit/domain/test_manager_conversation_contracts.py:75` | `0139:23-28`, `0139:161-174`(내용 기한 ≤ 대화 기한), `0139:307`, `0139:476`·`0139:568-569`·`0139:761`(1년 상한), `0140:88`, `0140:254`, `0140:634`, `0139:371-372`, `0139:1064-1078`(최신 세대 우선), `0170:20`·`0170:45`, `0155:123`(기한 연장 금지) | 약 95개 | DB(expires_at 열과 RLS 조건), middleware(모델 입력 직전 기한 확인), purge 작업 | 확인 |
| P9 | 예산과 한도. 모델 호출 횟수, 도구 호출 기록(32개), 재판단 횟수, 같은 행동 반복(3번째는 사람), 재시도 attempts, 사람 인계 재시도(20회, 3600초), 회차 수와 주기(300초 이상, 366일 이하), 입력·목록 크기(20항목, 100매장, 2000바이트)가 유한하다. 한도를 넘으면 실패가 아니라 사람에게 넘긴다. | `integration/test_manager_reassessment_tick_e2e_pg.py:298`, `:320`, `:354`; `unit/application/test_reassess_manager_case.py:159`, `:169`; `unit/domain/test_manager_reassessment.py:106`, `:114`; `unit/agents/test_manager_reassess_intelligence.py:248`, `:328`; `unit/agents/test_manager_intelligence.py:318`; `unit/domain/test_manager_recheck.py:87`, `:102`, `:128`; `integration/test_manager_wakeup_claims_pg.py:104`; `integration/test_manager_wakeup_recovery_pg.py:134`; `integration/test_manager_attention_recovery_pg.py:87`, `:249`, `:289`, `:305`; `integration/test_manager_message_processing_pg.py:185`, `:240`; `integration/test_manager_recurring_preview_pg.py:131` | `0158:6-11`·`0158:33-46`, `0154:26`(도구 기록 ≤32), `0148:51`, `0169:19-20`, `0145:13`, `0140:613`·`0140:675-677`, `0139:17`, `0139:43`, `0141:26`, `0155:211-213`, `0139:253-260`(실제 attempt 상한은 adapter가 확인, 확인) | 약 115개 | middleware(RuntimeControlKnobs, 모델·도구 호출 예산, 반복 행동 감지), DB(내구 카운터 상한) | 확인 |
| P10 | 감사 기록. 상태 변경은 같은 트랜잭션의 명령 영수증과 감사 사건이 있어야 커밋된다. 사건, 명령, 결정, 영수증, 회차, 연락 기록은 수정·삭제할 수 없다. Case의 권한·증거 참조는 늘기만 한다. | `security/test_manager_case_persistence_security.py:24`, `:117`; `integration/test_manager_responsibilities_pg.py:225`, `:459`, `:484`; `integration/test_manager_decisions_pg.py:336`, `:421`, `:577`; `integration/test_manager_instruction_conflicts_pg.py:351`, `:419`; `integration/test_manager_intent_dismissal_pg.py:139`; `integration/test_manager_contact_runtime_link_pg.py:201`; `integration/test_manager_next_check_owner_pg.py:283`; `integration/test_manager_case_approval_outbox_pg.py:219`; `unit/infrastructure/test_manager_decision_audit_event.py:48`, `:65` | `0139:500-504`, `0139:660-661`, `0139:667-702`(책임 변경은 명령·감사와 함께, deferred), `0139:832-850`(결정은 같은 actor의 `decision.accepted` 사건 필요), `0139:856-859`, `0140:184`, `0140:293`, `0144:37-38`, `0145:68-89`, `0150:56-61`, `0155:98-101`, `0164:79-81`, `0165:43-45`, `0166:194-195`, `0172:41-42`, `0147:130-138`(Case 참조 append-only) | 약 50개 | DB append-only 사건 표, middleware(도구 호출마다 감사), 도구 쓰기와 감사를 같은 트랜잭션에 둠 | 확인 |
| P11 | 완료·전달·약속 주장의 정직성. outbox 등록이나 앱 게시는 전달이 아니고, 계약 증거 없이 완료가 아니며, 살아 있는 소비자와 등록된 약속 없이 '다음 확인'을 표시하지 않는다. 자료가 없으면 0이 아니라 unknown이다. 실패한 읽기는 '변화 없음'이 아니다. 질문과 미지원 항목은 업무로 바뀌지 않고 이유가 붙은 답을 받는다. | `unit/domain/test_manager_case_decisions.py:119`, `:143`, `:149`; `unit/domain/test_manager_case_stop_progress.py:18`, `:46`, `:52`; `integration/test_manager_work_detail_pg.py:89`, `:128`, `:284`; `unit/domain/test_manager_recheck.py:56`, `:72`, `:120`; `integration/test_manager_work_sources_pg.py:61`, `:85`, `:101`; `integration/test_manager_work_evidence_pg.py:304`, `:337`; `unit/runtime/test_manager_review_answer.py:24`, `:138`; `integration/test_manager_contact_app_delivery_pg.py:517`, `:559`; `unit/domain/test_manager_next_check_display.py:11`; `unit/domain/test_responsibility_contracts.py:140`, `:147`; `integration/test_manager_message_tick_e2e_pg.py:387`, `:457` | `0139:92-95`, `0148:64`, `0152:17-19`(digest는 읽기 성공일 때만), `0145:49-54`·`0147:180-200`(감시 Case의 다음 확인 = 원장 활성 약속), `0166:174-175`, `0166:53-109`(커밋된 발행 뒤에만 가용 관측), `0140:471-478`(비수락 결과는 업무를 주장하지 못함) | 약 100개 | 도구 사전 조건(완료 도구는 계약 증거 요구), read model projection, 약속 표시는 원장과 worker 생존 확인 | 확인 |
| P12 | 모델 출력의 권한 한계. 모델은 동결된 정책의 도구 목록을 넘는 도구를 쓰지 못하고, 대상 매장·근거·시각·관측값을 지어내지 못한다. 출력은 ToolStrategy 구조화 출력만 받고 손 파싱이나 재시도로 우회하지 않는다. 카탈로그 밖 도구 호출은 실행하지 않고 기록한다. | `unit/agents/test_manager_intelligence.py:114`, `:126`, `:216`, `:289`, `:295`; `unit/agents/test_manager_reassess_intelligence.py:216`, `:229`, `:239`, `:280`, `:316`; `integration/test_manager_reassessment_tick_e2e_pg.py:341`; `integration/test_manager_interpretation_checkpoint_pg.py:247`, `:255`; `integration/test_manager_plan_source_pg.py:310`; `integration/test_manager_private_policy_pg.py:47`; `unit/domain/test_manager_next_action_contracts.py:183`, `:317`, `:323`; `unit/runtime/test_manager_work_tools.py:73`, `:93` | `0140:660-661`(해석 run은 도구·A0 없음), `0140:694-701`(대상은 대화 매장만), `0140:887-896`(행동 종류·사유 코드·인자 `{}`), `0140:929-934`(근거는 메시지·증거만), `0140:935-946`(도구는 동결 allowed_tools와 업무별 도구만), `0154:142-149` | 약 40개 | middleware(도구 allowlist, ToolStrategy), 도구 인자·대상 검증 | 확인 |
| P13 | 정당한 권한을 가진 사람들의 지시가 충돌하면 자동으로 승자를 정하지 않고 해당 행동만 보류한다. GUC를 지운 직접 SQL로도 보류를 숨기지 못하고, 만료된 대기 요청이 보류를 조용히 해제하지 않는다. | `integration/test_manager_instruction_conflicts_pg.py:147`, `:163`, `:365`, `:563`; `integration/test_manager_instruction_event_race_pg.py:34`; `unit/domain/test_manager_instruction_conflicts.py:130`, `:310`, `:319`; `unit/application/test_manager_instruction_conflicts.py:105`, `:132`; `unit/api/test_manager_instruction_conflicts_api.py:156` | `0155:175-241`(hold 판정), `0155:306-360`(Case·사건 쓰기 guard), `0155:363-380`(같은 트랜잭션 적용) | 약 48개(5개 파일 수작업 합계) | 승인·명령 엔진, DB guard | 확인 |
| P14 | 원천 자료 수신의 내구성. 원가·매출을 저장하면 같은 커밋에 수신 기록이 생기고, 재전달은 같은 사건으로 수렴하며, 같은 원천 key에 다른 내용은 거절한다. 위조·누락된 원천 행은 격리하고 다른 수신은 계속 처리한다. | `integration/test_margin_entry_manager_events_pg.py:37`, `:80`, `:118`, `:135`; `integration/test_manager_events_pg.py:123`, `:146`, `:163`, `:314`; `integration/test_manager_source_inbox_pg.py:198`, `:240`, `:332`; `unit/domain/test_manager_event_contracts.py:45`, `:68` | `0150:7-53`(원천 행당 수신 1개, pending 시작), `0139:445-480`(원천 key UNIQUE), `0139:487-495`, `0139:500-504` | 약 37개(수작업 합계) | outbox(inbox), DB UNIQUE | 확인 |

### 2.1 P 표에 대한 보충

P1과 P7은 현재 구현에서 가장 많은 단계에 흩어져 있다. 예를 들어 같은 '권한 철회' 확인이 메시지 claim(`0139:345-399`), 해석 저장(`0140:623-663`), 증거 저장(`0140:765-775`), plan 저장(`0140:848-868`), 승인(`integration/test_manager_contact_product_approval_pg.py:155`), 회차 기록(`0172:183-190`)에서 각각 다시 구현되어 있다. 따라서 자율형 설계에서는 이 확인을 도구 호출 하나하나의 사전 조건과 모델 호출 직전 middleware 두 곳으로 모아야 하며, 한 곳만 두면 모델 turn 사이 철회(`integration/test_manager_message_input_pg.py:209`)를 놓친다. 또한 P9의 실제 attempt 상한은 SQL이 형태만 보고 adapter가 값을 확인한다고 SQL 주석에 적혀 있다(`0139:250-252`, 확인). 반면 P13과 P14는 시험 이름에 공통 키워드가 없어서 키워드 집계 대신 파일별 수작업 합계를 적었다.

## 3. D 불변식 표

D 표의 '대략 시험 수'는 두 값을 함께 적는다. 앞 값은 시험 이름 키워드 집계이고(행끼리 중복 포함), 뒤 값은 해당 장치를 주로 다루는 대표 파일 묶음에서 수작업으로 D로 분류한 시험 수다(`scratchpad/split.py`). '재설계 뒤' 열은 자율형 설계(agent loop가 흐름을 맡고 도구·middleware·DB가 보장을 맡는 구조)에서 장치가 어떻게 되는지에 대한 판단이며, 모두 '추정'이다. 반면 SQL과 시험 위치는 '코드에서 확인'한 값이다. 가장 중요한 열은 '옮겨야 할 P'다. 장치를 지우면 그 안에 함께 구현된 P 검사도 같이 지워지기 때문이다.

| 번호 | 장치(불변식) | 강제 위치: 시험 | 강제 위치: SQL | 대략 시험 수 | 재설계 뒤(추정) | 장치를 지울 때 옮겨야 할 P |
|---|---|---|---|---|---|---|
| D1 | 단계마다 따로 두는 claim, lease(300초 이하), generation, attempt, heartbeat. 시각 판단은 host 시계가 아니라 DB 시계로 한다. | `unit/domain/test_wakeup_claim.py:56`, `:72`, `:100`, `:115`, `:134`, `:155`; `unit/infrastructure/test_manager_message_processing_clock.py:129`, `:138`, `:147`, `:204`, `:239`; `integration/test_manager_wakeup_claims_pg.py`(D 7개); `integration/test_manager_message_processing_pg.py`(D 16개); `integration/test_manager_worker_heartbeat_pg.py:46`, `:94`, `:143`; `integration/test_manager_policy_clock_pg.py:213`, `:304`; `unit/infrastructure/test_manager_policy_clock.py`(D 9개); `unit/infrastructure/test_manager_work_planning_clock.py`(D 8개) | `0139:72-96`, `0139:207-282`(처리 lease 갱신 guard), `0147:3-83`(wakeup claim 표와 전이), `0158:19-72`(attention attempt), `0150:56-104`(수신 lease), `0140:987-1059`(run 요청), `0149`(heartbeat 함수) | 키워드 201개·84개 파일 / 대표 19개 파일 D 100개(P 57개, A 2개) | 대부분 사라진다. 단계별 claim 대신 run 하나의 lease(LangGraph checkpointer)와 outbox 행의 lease 두 가지로 줄어든다. 대화 수신함의 메시지 claim은 일부 남을 수 있다. | 한 occurrence에 run 1개(P6, `0147:28-29`), attempt 상한과 사람 인계(P9, `0158:6-11`), TTL을 DB 시계로 판단(P8, `unit/infrastructure/test_manager_message_processing_clock.py:282`), heartbeat 기반 '처리 지연' 표시(P11, `integration/test_manager_worker_heartbeat_pg.py:94`) |
| D2 | 단계별 결과 표. 해석(interpretation), 업무 증거, plan 후보, 항목 결과, 재확인 결과, 재판단 결과, 읽기 상태를 각각 표로 둔다. | `integration/test_manager_interpretation_checkpoint_pg.py:91`, `:137`, `:188`, `:311`; `integration/test_manager_plan_source_pg.py:111`, `:119`, `:381`; `integration/test_manager_plan_publication_pg.py:108`; `unit/domain/test_manager_message_item_result.py:55`, `:63` | `0140:586-719`(해석), `0140:727-814`(증거), `0140:820-961`(plan), `0143:2-164`(항목 결과), `0146`, `0148:42-77`(재확인 결과), `0152`(읽기 상태), `0154:11-53`(재판단 결과) | 키워드 121개·57개 파일 | 표 자체는 사라진다. agent의 checkpoint와 도구 결과 기록으로 대체된다. | 대상 매장 위조 금지(P12, `0140:694-701`), 근거는 메시지·증거만(P12, `0140:929-934`), 동결된 도구 목록(P12, `0140:935-946`), 비공개 RLS(P3, `0140:709-714`·`0140:804-809`·`0140:953-958`), 재시작 때 모델 재호출 금지(A7), digest는 읽기 성공일 때만(P11, `0152:17-19`) |
| D3 | 단계 사이 인계(handoff) 종류와 인계별 검증. `producer_handoff_ref`, `responsibility_handoff_ref`, `round_handoff_ref`를 두고 결정 하나에 인계는 최대 1개다. | `integration/test_manager_round_head_pg.py:196`, `:470`, `:557`, `:595`, `:637`, `:674`; `unit/domain/test_manager_round_head.py:166`, `:193`, `:286`; `unit/domain/test_manager_recurring_acceptance_contracts.py:108`, `:126`, `:202`, `:220`; `integration/test_manager_message_run_handoff_pg.py:63`, `:170` | `0140:384-514`(producer 인계), `0170:230-277`(책임 인계), `0172:54-70`(회차 Case), `0173:10-68`(round_plan 고정), `0174:10-39`(인계 열·`decision_single_handoff`·공백 금지·binding WHEN), `0174:41-121`(회차 head 검증), `0174:125-140`(인계 메타데이터) | 키워드 115개·62개 파일 / 대표 6개 파일 D 44개(P 4개, A 8개) | 사라진다. 인계가 agent loop 안의 상태 전이가 되기 때문이다. | 회차는 검토한 plan만 실행한다(A3, `0174:73-74`), head의 근거에 비공개 대화를 넣지 않는다(P3, `0174:89-99`), 회차 head는 같은 트랜잭션의 감사 사건이 있어야 한다(P10, `0174:107-113`) |
| D4 | 결정 head, selection, CAS, logical version, intent family 채택. 결정은 버전이 쌓이고 head 하나만 dispatch 대상이 된다. | `integration/test_manager_decisions_pg.py:221`, `:246`, `:323`, `:404`, `:435`; `integration/test_manager_intent_families_pg.py:238`, `:363`, `:381`, `:594`; `unit/domain/test_manager_intent_families.py:97`, `:122`; `unit/api/test_manager_intent_families_api.py`(D 9개) | `0139:741-902`(결정·head·selection, head 펜스), `0139:1008-1062`(append·select 함수), `0156`(family), `0155:5-29`·`0155:103-144`(재배정 head) | 키워드 199개·68개 파일 / 대표 6개 파일 D 47개(P 26개, A 6개) | 대부분 사라지거나 checkpoint 상태로 바뀐다. 재배정 head는 P13의 수단이므로 형태를 바꿔 남는다. | 두 탭 동시 결정에서 한쪽만 이김(A6), 새 사실이 옛 결정을 무효화(A2, `integration/test_manager_decisions_pg.py:285`), 취소된 대상은 dispatch 불가(P7, `integration/test_manager_decisions_pg.py:344`), 만료된 결정은 dispatch 불가(P8, `integration/test_manager_decisions_pg.py:695`) |
| D5 | runtime pin 재결속(repin). 새 배포 image에서 회차 head의 `runtime_artifact_ref`, `executable_digest`, `toolset_digest` 세 값만 바꿀 수 있다. | `unit/runtime/test_manager_decision_runtime.py:57`, `:90`, `:102`, `:124`; `unit/runtime/test_manager_decision_runtime_round.py:102`, `:121`, `:152`, `:190`(미추적 새 파일); `unit/domain/test_manager_round_head.py:293`, `:321`, `:336`; `integration/test_manager_round_head_pg.py:283`, `:343`, `:507` | `0177:17-118`(검증 함수 재정의, 고정 필드 3개 추가, round run 결합) | 키워드 48개·25개 파일 / 대표 2개 파일 D 10개 | 사라진다. 결정 서명 봉투가 runtime pin까지 묶었기 때문에 배포마다 생기는 문제다. | 검토 당시 정책·모델·도구 계약 label이 바뀌면 사람에게 넘김(A3, `integration/test_manager_round_head_pg.py:329`, `:412`; `unit/runtime/test_manager_decision_runtime_round.py:140`, `:170`), 같은 tenant의 round run만 재결속(P2, `unit/runtime/test_manager_decision_runtime_round.py:190`) |
| D6 | HMAC 서명 봉투와 NOLOGIN writer 역할. 쓰기 함수는 서버가 서명한 proof를 요구하고, proof는 본문·txid·tenant·principal·membership·credential version·revocation epoch를 묶는다. | `integration/test_manager_decisions_pg.py:480`, `:490`, `:500`, `:512`, `:534`, `:549`, `:738`; `integration/test_manager_intent_families_pg.py:437`; `integration/test_manager_round_head_pg.py:674`; `unit/infrastructure/test_manager_decision_composition.py:57` | `0139:932-952`(서명 키), `0139:954-1062`(envelope·proof·append·select), `0139:1086-1121`(writer 역할), 사용처 `0140`·`0155`·`0156`·`0170:154-228`·`0172:175` | 키워드 72개·43개 파일 | 사라진다. 쓰기 경로가 도구 하나로 모이면 서명으로 단계 사이 위조를 막을 필요가 줄어든다. | proof가 함께 묶던 현재 권한 재확인(P1, `0139:967-986`, A4). 쓰기 함수 안의 `manager_repository_scope_allowed`(`0139:410-441`) 호출은 서명과 별개로 남겨야 한다. raw INSERT 금지(`integration/test_manager_decisions_pg.py:480`)는 P10 성격이므로 grant 설계로 유지한다. |
| D7 | label·snapshot hash·runtime binding 일치. 정책 snapshot의 dc label(`manager-dc-v1`)과 trace label(`metrics-only-v1`), producer binding, review hash가 단계마다 같아야 한다. | `integration/test_manager_decisions_pg.py:269`, `:296`; `integration/test_manager_intent_publication_pg.py:184`, `:231`; `integration/test_manager_policy_clock_pg.py:229`, `:270`, `:402`; `unit/runtime/test_manager_decision_runtime.py:90`, `:102` | `0140:565-574`, `0140:635-661`, `0140:848-866`, `0140:1025-1046`, `0143:38-60`, `0154:135-152`, `0171:1-6`(회귀 수정) | 키워드 171개·87개 파일 | 사라진다. 대부분 단계 사이에서 같은 값을 다시 비교하는 검사다. | dc·trace label 검사(`0140:656-661`)가 실제로 보장하던 것은 trace off(P3)와 도구 없음(P12)이므로 middleware 설정으로 옮긴다. 정책 버전 변경 시 결정 선택 차단(`integration/test_manager_decisions_pg.py:296`)은 P1 성격으로 남는다. |
| D8 | 게시(publication)의 원자성과 항목 결산. 해석·plan 결과는 한 트랜잭션에서 초안·답변·완료 표시를 함께 커밋하거나 아무것도 커밋하지 않는다. | `integration/test_manager_intent_publication_pg.py:154`, `:166`, `:201`, `:208`; `integration/test_manager_plan_publication_pg.py:130`, `:149`, `:174`, `:208`; `integration/test_manager_intent_families_pg.py:472` | `0140:122-178`, `0143:110-164` | 키워드 100개·41개 파일 / 대표 4개 파일 D 28개(P 7개, A 2개) | 사라진다. agent의 최종 답 도구 하나가 같은 역할을 한다. | 모든 항목이 이유 있는 답을 받는다(P11, `unit/domain/test_manager_message_item_result.py:89`, `:149`), 실패하면 일부만 남지 않는다(P11), 질문이 업무가 되지 않는다(A12) |
| D9 | Case 상태 기계의 좁은 분기. monitoring 자체 갱신 분기, 재판단 producer 분기, 자료 대기 전환 분기를 트리거 안에 둔다. | `integration/test_manager_next_check_owner_pg.py:108`, `:129`, `:190`; `integration/test_manager_reassessment_requests_pg.py:120`; `integration/test_manager_source_inbox_pg.py:276`, `:443` | `0147:99-200`, `0151:78-173`, `0145:38-66`, `0154:142-149`, `0171:1-6` | 키워드 집계 없음(D9는 분류 규칙에 넣지 않았다) | 바뀐다. Case 상태 기계는 남지만 단계별 분기는 도구 하나의 사전 조건으로 줄어든다. | 사람이 맡은 Case는 에이전트가 바꾸지 않음(P7, `0151:117`, `:125`), 감시 Case의 다음 확인은 원장의 약속과 같음(P11, `0147:180-200`), Case 참조는 늘기만 함(P10, `0147:130-138`) |
| D10 | 조립(composition), 단계적 입장 플래그, demo·e2e harness. 각 consumer를 따로 조립하고 설정이 없으면 닫힌 상태로 시작한다. | `unit/infrastructure/test_manager_*_composition.py` 11개 파일(D 59개); `unit/infrastructure/test_manager_staged_admission.py:15`, `:27`, `:40`; `unit/runtime/test_manager_message_tick_composition.py:74`, `:100`; `unit/test_manager_demo_guard.py:46`~`:355`(D 24개); `unit/test_manager_e2e_harness_contract.py`(D 4개) | 없음(Python 조립 코드) | 키워드 204개·86개 파일 / 대표 15개 파일 D 95개(P 9개) | 다시 작성한다. consumer 단위 조립이 agent 하나의 조립으로 바뀐다. | 운영 환경에서 dev 플래그·demo·시험 표면을 거부하는 시험(`unit/infrastructure/test_manager_staged_admission.py:27`; `unit/test_manager_demo_guard.py:115`, `:131`, `:140`, `:304`; `unit/runtime/test_manager_message_tick_composition.py:100`)은 AGENTS.md의 '시험 표면은 prod에서 비활성' 규칙에 해당하므로 새 조립에도 같은 시험이 필요하다(§4 A14). |
| D11 | 작업자 전용 좁은 조회 함수. 사람 actor가 없는 tenant 작업자만 호출하고, 정해진 열만 반환한다. RETURNS TABLE에 열을 추가할 수 없어서 회차용 함수를 따로 만들었다. | `integration/test_manager_next_check_owner_pg.py`, `integration/test_manager_round_child_recheck_pg.py:223`, `integration/test_manager_source_inbox_pg.py` | `0148:13-40`, `0151:14-76`, `0153:62-90`, `0168`, `0172:138-162`, `0175:10-`(회차 자식 owner), `0176:10-`(회차 자식 원천 대상), `0175:1-9`·`0176:1-9`(열 추가 불가로 함수를 따로 만든 이유) | 키워드 집계 없음 | 사라진다. agent의 읽기 도구가 대체한다. | 메타데이터만 반환(P3), 역할은 후보로만 반환하고 사람 세션으로 다시 확인(P1, `0148:13-38`), 사람 actor가 있으면 거부(`0175:14-17`, `0176:17-20`) |

### 3.1 D 표에 대한 보충

D 장치의 비용은 SQL 본문 재정의 방식에서 드러난다. 예를 들어 0171은 0170이 최신 본문(0154)이 아니라 0140 본문에서 함수를 다시 정의해서 재판단 분기와 `pg_temp` 경로를 잃은 회귀를 고친 것이다(`0171:1-6`, 코드에서 확인). 또한 0172, 0173, 0177은 모두 '최신 본문에서 시작해 diff로 확인했다'는 주석을 달고 있으며(`0172:5-7`, `0173:8-9`, `0177:15-16`), 0175와 0176은 RETURNS TABLE에 열을 추가할 수 없어서 같은 좁은 조회를 함수 하나씩 더 만들었다(`0175:1-9`, `0176:1-9`). 따라서 단계 하나를 더할 때마다 공유 트리거 함수 전체를 다시 쓰고 기존 P 검사를 빠뜨리지 않았는지 사람이 대조해야 한다. 반면 P 검사는 이 재정의를 거쳐도 의미가 바뀌지 않아야 하므로, 재설계에서는 P 검사를 단계 공용 트리거 본문에서 꺼내 도구 사전 조건이나 독립 정책 함수로 분리하는 편이 회귀 위험을 줄인다(추정).

## 4. 판단이 애매한 항목(P 와 D 경계)

아래 항목은 '지키는 대상'이 제품 약속인지, 단계 구조 때문에 생긴 규칙인지가 한쪽으로 정해지지 않는다. 수작업 분류에서 A로 둔 시험은 86개이고 53개 파일에 걸쳐 있다(`scratchpad/split.py`). 각 항목의 '판단'은 모두 추정이며, 근거 위치만 코드에서 확인했다. 따라서 재설계 계획서에서 항목마다 사람이 P로 둘지 D로 버릴지를 결정해야 한다.

| 번호 | 항목 | 근거(코드에서 확인) | P로 볼 이유 | D로 볼 이유 | 판단(추정) |
|---|---|---|---|---|---|
| A1 | 업무 접수는 사람이 현재 검토 화면(review hash)을 그대로 확인했을 때만 성립한다. 종류가 task이고 모호성 코드가 비어 있어야 한다. | `0140:335-349`; `unit/domain/test_manager_intent_contracts.py:85`, `:143`; `integration/test_manager_intent_acceptance_pg.py:346` | 사람이 본 내용과 실행되는 내용이 같다는 약속(P4와 같은 성격)이다. | review hash는 해석 단계와 접수 단계를 나눴기 때문에 두 단계 사이를 잇는 값이다(D7). | P로 남긴다. 다만 hash 계산 방식은 다시 설계할 수 있다. |
| A2 | 새 사실이 들어오면 옛 결정 head를 선택하거나 실행하지 못하고 다시 판단한다. | `integration/test_manager_decisions_pg.py:285`, `:435`; `unit/domain/test_manager_next_action_contracts.py:143`, `:178`; `integration/test_manager_contact_source_transaction_pg.py:167`; `docs/plans/PLAN_68A_agent_manager_contracts.md:121`, `:299`, `:415` | 낡은 근거로 외부 효과를 내지 않는다는 약속이며 PLAN_68A 실패 표에 있다(`:299`). | head·basis version 비교는 결정을 저장한 뒤 나중에 선택하는 2단계 구조에서 생긴다(D4). | P로 남긴다. agent loop에서는 효과 도구 호출 직전의 basis 재확인으로 옮긴다. |
| A3 | 반복 회차는 검토한 plan만 실행하고, 배포·정책·모델·도구 계약이 바뀌면 사람에게 넘긴다. | `0174:73-74`; `0177:1-14`, `:55-57`; `integration/test_manager_round_head_pg.py:262`, `:329`, `:373`, `:412`; `unit/runtime/test_manager_decision_runtime_round.py:140`, `:170` | 사람이 승인한 범위 밖의 일을 반복 작업이 하지 않는다는 약속이다. | 'plan을 복사한 head' 형태와 runtime pin 재결속은 D3·D5다. | 대상(검토 범위 유지)은 P, 수단(복사·재결속)은 D로 나눈다. |
| A4 | HMAC proof가 tenant·principal·membership·credential version·revocation epoch를 함께 묶는다. | `0139:954-1062`; `integration/test_manager_decisions_pg.py:512`, `:549` | proof 검증이 실패하면 권한 철회 뒤 쓰기가 막히므로 P1의 심층 방어다. | 서명 자체는 단계 사이 위조를 막는 장치다(D6). | proof는 D로 지우고, 그 안의 현재 권한 재확인은 P1로 옮긴다. |
| A5 | 작업자 전용 좁은 조회 함수는 사람 actor가 있으면 거부하고 메타데이터만 반환한다. | `0148:13-38`; `0172:138-162`; `0175:14-17`; `0176:17-20` | 최소 노출(P3)과 역할 재확인(P1)을 지킨다. | 함수가 단계·purpose별로 나뉜 것은 D11이다. | 노출 범위 규칙만 P로 남긴다. |
| A6 | 동시성 단일 승자. 두 탭, 확인과 기각의 경합, 채택과 원래 확인의 경합에서 업무는 하나만 생긴다. | `integration/test_manager_intent_families_pg.py:341`, `:381`, `:536`; `integration/test_manager_decisions_pg.py:323`; `0156:105-115` | 업무·효과가 두 번 생기지 않는다는 P6의 일부다. | CAS 대상(head version, family fence)은 D4 구조에서 생긴다. | 결과(중복 없음)는 P, CAS 대상과 advisory lock 순서는 D다. |
| A7 | 재시작해도 이미 끝난 모델 호출을 다시 하지 않는다. | `integration/test_manager_plan_source_pg.py:119`, `:381`; `integration/test_manager_interpretation_checkpoint_pg.py:91`, `:188`; `unit/application/test_reassess_manager_case.py:153` | 비용 예산(P9)과 결과 일관성에 영향을 준다. | 단계별 결과 표(D2)가 checkpoint 역할을 하므로 생긴 시험이다. | P9의 일부로 남기고 checkpointer로 보장한다. |
| A8 | 시각 판단은 host 시계가 아니라 DB 시계로 한다. | `unit/infrastructure/test_manager_message_processing_clock.py:239`, `:282`; `integration/test_manager_policy_clock_pg.py:213`; `integration/test_manager_message_run_handoff_pg.py:25` | TTL과 정책 유효 기간 판단에 쓰이면 P8이다. | lease 만료 판단에 쓰이면 D1이다. | 같은 시험 파일 안에서도 둘이 섞여 있다. TTL 쪽만 P로 남긴다. |
| A9 | Case 상태 기계의 합법 전이. 잘못된 단계 건너뛰기는 실패하고, 종료·인수 전이는 낡은 다음 행동을 지운다. | `unit/domain/test_manager_case.py:172`, `:289`, `:498`; `unit/infrastructure/test_manager_case_projector.py:73` | 사용자에게 보이는 업무 상태가 거짓이 되지 않는다(P11). | 상태 이름과 전이표 일부는 단계(monitoring, data-waiting)에서 왔다(D9). | 상태 기계 자체는 0139 범위 밖에서도 쓰이므로 P로 남기되 단계 전용 상태는 다시 검토한다. |
| A10 | 단계 정책 snapshot의 label 검사. dc는 `manager-dc-v1`, trace는 `metrics-only-v1`, 해석 단계 도구 목록은 비어 있어야 한다. | `0140:656-661` | 실제 의미는 trace off(P3)와 해석 단계 도구 금지(P12)다. | label 문자열 일치는 D7이다. | 의미는 middleware 설정으로 옮기고 label 비교는 지운다. |
| A11 | 공유 트리거 함수의 본문 재정의 규칙. 새 migration은 최신 본문에서 시작해 diff로 대조한다. | `0171:1-6`; `0172:5-7`; `0173:8-9`; `0177:15-16` | 이 규칙을 어기면 P 검사가 조용히 사라진다(0171의 회귀). | 규칙 자체는 단계가 공유 트리거를 계속 넓히는 구조에서 생긴다. | 재설계에서 P 검사를 독립 함수로 꺼내면 규칙이 필요 없어진다. |
| A12 | 질문과 미지원 항목은 업무가 되지 않고 이유가 붙은 답을 받는다. | `unit/domain/test_manager_message_item_result.py:89`, `:113`, `:131`, `:149`; `0140:471-478`; `docs/plans/PLAN_68A_agent_manager_contracts.md:184` | 사용자가 '접수됐다'고 오해하지 않는다는 약속(P11)이다. | 항목별 결과 표와 `owner_not_wired` 사유 코드는 D2다. | 약속은 P로 남기고 사유 코드 어휘는 다시 설계한다. |
| A13 | 반복 책임의 업무 날짜는 근거 증거가 가리키는 날짜가 1개일 때만 고정하고, 없거나 2개 이상이면 비워 둔다. | `0173:55-67`; `unit/domain/test_manager_recurring_acceptance_contracts.py:202`, `:231` | 검토한 날짜와 실행 날짜가 같다는 약속이다. | 비공개 증거가 회차보다 먼저 만료되므로 snapshot에 복사해야 하는 D 구조다(`0173:1-7`). | 날짜 일치는 P, 복사 방식은 D다. |
| A14 | 운영 환경에서 dev 입장 플래그, demo 환경, 시험용 seed, e2e 연결 재정의를 거부한다. | `unit/infrastructure/test_manager_staged_admission.py:27`, `:40`; `unit/test_manager_demo_guard.py:115`, `:131`, `:140`, `:304`, `:315`, `:332`; `unit/runtime/test_manager_message_tick_composition.py:100` | AGENTS.md의 '시험 표면은 prod에서 비활성' 규칙이며 보안 성질이다. | 시험 대상이 consumer 단위 조립 코드라서 수작업 분류에서는 D10으로 셌다. | 수는 D로 셌지만 성질은 P다. 왼쪽에 적은 시험이 9개이고, 같은 성격인 `unit/infrastructure/test_manager_staged_admission.py:34`, `unit/test_manager_demo_guard.py:99`, `:124`, `:321`, `:340`을 더하면 약 14개다. 따라서 6장 집계의 D 수에는 P 성격 시험 약 14개가 들어 있다. |

### 4.1 애매한 항목에서 나온 규칙

애매한 항목은 대부분 '결과는 P이고 수단은 D'라는 같은 모양이다. 예를 들어 A2, A3, A6, A13은 모두 지키는 결과가 PLAN_68A 실패 표나 사용자 약속에 있지만, 현재 수단은 결정 head나 snapshot 복사다. 따라서 재설계 계획서는 이 항목들의 결과를 새 도구 사전 조건이나 middleware 시험으로 먼저 고정한 뒤에 head·복사 장치를 지워야 한다. 반면 A10과 A11은 수단이 오히려 P를 위험하게 만드는 경우이므로, 장치를 지우는 것이 P를 강화하는 쪽이다.

## 5. SQL 트리거에만 있고 Python 시험으로 직접 고정되지 않은 불변식

### 5.1 측정 방법과 한계

먼저 0139~0177의 `RAISE EXCEPTION` 문구 178개를 모아 시험 파일에서 글자 그대로 찾았다. 그 결과 172개 문구가 어떤 시험에도 나오지 않았다. 반면 시험은 대부분 문구가 아니라 오류 종류(예를 들어 `pytest.raises(InsufficientPrivilege)`, `integration/test_manager_message_discovery_pg.py:56`)를 확인하므로, '문구가 시험에 없다'는 '시험되지 않았다'와 같지 않다. 따라서 아래 5.2 목록은 문구 검색에 더해 표 이름, 열 이름, 제약 이름, 함수 이름으로 다시 검색해서 시험이 그 분기를 건드리는 흔적이 없는 것만 남겼다(`git grep -l -e <이름> -- test`). 또한 0159와 0167은 이름 필터 밖의 시험(`test/integration/test_approval_proposer_binding_pg.py`, `test/integration/test_schedule_artifact_privacy_pg.py`, `test/security/test_schedule_subject_scope.py`)이 다루므로 이 목록에서 뺐다.

### 5.2 SQL에만 있고 시험이 직접 고정하지 않는 불변식

| 번호 | 불변식 | SQL 위치 | 시험 검색 결과 | 성격 | 근거 수준 |
|---|---|---|---|---|---|
| S1 | 대화의 `scope_count`와 실제 매장 행 수가 커밋 시점에 같아야 한다(deferred 제약 트리거). | `0139:141-159` | `scope_count`, `manager_conversation_scope`, 문구 'conversation scope is incomplete'가 시험에 없다. | P2(매장 범위 무결성) | 코드에서 확인 |
| S2 | 결정 하나에 인계 참조는 최대 1개다(`decision_single_handoff`). | `0174:14-15` | 제약 이름이 시험에 없다. 반면 같은 migration의 공백 인계 금지(`0174:23-32`)는 `integration/test_manager_round_head_pg.py:557`, `:595`가 시험한다. | D3 | 코드에서 확인 |
| S3 | intent family 펜스를 잡기 전에 advisory lock을 이미 쥐고 있어야 한다. | `0156:105-115` | 문구 'family fence'가 시험에 없다. | D(잠금 순서, A6의 수단) | 코드에서 확인 |
| S4 | 재확인 결과와 재판단 결과는 수정·삭제할 수 없다. 이 성질은 트리거가 아니라 UPDATE·DELETE 권한을 주지 않는 방식으로만 지켜진다. | `0148:72-74`, `0154:47-49` | 두 표 이름은 `test/conftest.py`를 포함해 시험 10개 파일에 나오지만 `UPDATE`/`DELETE FROM` 시도는 0건이다. | P10 | 코드에서 확인 |
| S5 | 재확인 결과의 CHECK. `keep_monitoring`이면 다음 약속이 있어야 하고 반대도 같으며, 미충족 항목은 32개 이하다. | `0148:48-65` | raw INSERT 위반 시험이 없다. Python 도메인 쪽 대응 시험(`unit/domain/test_manager_recheck.py`)은 있다. | P11, P9 | DB 분기는 코드에서 확인, Python 대응 범위는 추정 |
| S6 | 재판단 결과의 CHECK. 도구 호출 기록 32개 이하, 후보 16KB 미만이다. | `0154:24-26` | raw INSERT 위반 시험이 없다. Python 쪽(`unit/agents/test_manager_reassess_intelligence.py:248`)은 있다. | P9 | 코드에서 확인 |
| S7 | `due_manager_messages`는 요청 수를 1~100으로 자른다. | `0141:26` | Python이 0, 101, True를 DB 호출 전에 거절하므로(`integration/test_manager_message_discovery_pg.py:60-63`) DB의 자르기 분기는 실행되지 않는다. | P9 | 코드에서 확인 |
| S8 | 회차 기록은 사람 principal만 할 수 있다. | `0172:178-180` | 문구 'human acceptor only'가 시험에 없다. | P1 | 코드에서 확인 |
| S9 | 중지됐거나 바뀐 부모는 회차를 열지 못한다. FOR SHARE로 동시 중지를 기다린 뒤 다시 본다. | `0172:191-198` | 문구가 시험에 없다. Python 도메인(`unit/domain/test_manager_responsibility_round.py:117`, `:223`)은 중지 뒤 회차 없음을 시험하지만 DB의 동시 중지 경합 분기는 직접 시험하지 않는다. | P7 | 문구 부재는 확인, 경합 분기 미시험은 추정 |
| S10 | 회차는 최신 검토 슬롯 하나만 연다(밀린 슬롯은 합침). DB가 슬롯을 다시 계산한다. | `0172:214-221` | 문구가 시험에 없다. Python 도메인(`unit/domain/test_manager_responsibility_round.py:86`, `:296`)은 있다. | P6 | 추정 |
| S11 | 책임 상태별 시간 창 CHECK(ACTIVE·SCHEDULED). | `0170:93-123` | 제약 이름 `responsibility_owner_states` 등이 시험에 없다. Python 경로로만 지나간다. | P7, P8 | 추정 |
| S12 | 대화 내용의 sha256 형식 CHECK. | `0139:38-53` | sha256 값은 많은 시험에 나오지만 위반을 시도하는 시험은 찾지 못했다. | P10(무결성) | 추정 |
| S13 | wakeup 약속의 반복 주기 300초 이상, `due_at > created_at`. | `0145:13`, `0145:28` | 원장 표에 직접 위반을 넣는 시험을 찾지 못했다. Python 쪽은 `src/domain/entities/wakeup_commitment.py:39`(366일 상한)에 대응 규칙이 있다. | P9 | 추정 |
| S14 | 해석 항목의 `due_at`은 준비 시각보다 뒤여야 한다. | `0140:679-681` | 같은 오류 문구 'bounded typed fields'는 `integration/test_manager_recurring_preview_pg.py:160`이 확인하지만, 그 시험은 반복 주기 299초 위반(`:146`)을 넣는 경우다. `due_at` 분기는 시험하지 않는다. | P12(시각 위조 금지) | 코드에서 확인 |
| S15 | 연락 영수증의 건너뜀 사유별 증거 규칙 일부. | `0166:163-189` | 분기별 시험을 모두 대응시키지 못했다. | P6 | 추정 |

### 5.3 SQL에만 있지만 행동 시험이 고정하는 불변식

아래 항목은 Python 코드에 대응 규칙이 없고 SQL 트리거나 grant만 강제하지만, 통합 시험이 결과 행동을 확인한다. 따라서 DB 계층을 다시 설계할 때 이 시험들이 회귀 센서가 된다. 반면 Python 쪽에 대응 규칙이 없으므로 DB를 거치지 않는 새 도구 경로에서는 같은 성질을 새로 구현해야 한다.

| 불변식 | SQL 위치 | 고정하는 시험 | 성격 |
|---|---|---|---|
| Case가 monitoring을 떠나면 활성 wakeup 약속을 `case_left_monitoring`으로 취소한다. | `0145:93-106`, `0153:47-58` | `integration/test_manager_next_check_owner_pg.py:139`(단언 `:159`), `integration/test_manager_reassessment_requests_pg.py:120` | P7 |
| 감시 Case의 다음 확인 시각은 원장의 활성 약속과 같아야 한다. | `0147:180-200` | `integration/test_manager_next_check_owner_pg.py:190` | P11 |
| 원천 수신 lease 규칙은 도메인 코드 없이도 트리거가 지킨다. | `0150:56-104` | `integration/test_margin_entry_manager_events_pg.py:179` | D1(수신 P14의 수단) |
| 가용 관측은 커밋된 발행과 현재 lease 뒤에만 기록된다. | `0166:53-109` | `integration/test_manager_contact_app_delivery_pg.py:517` | P11 |
| 기각된 intent는 저장소를 우회해도 snapshot이 되지 못한다. | `0144:50-60` | `integration/test_manager_intent_dismissal_pg.py:176` | P11, A12 |
| 재배정 보류 guard는 READ COMMITTED에서만 동작하고 다른 격리 수준은 거부한다. | `0155:306-360` | `integration/test_manager_instruction_event_race_pg.py:32-34`(격리 수준 parametrize) | P13 |
| writer 역할은 NOLOGIN, NOSUPERUSER, NOBYPASSRLS이고 키 갱신 권한이 없다. | `0139:1086-1121` | `integration/test_manager_decisions_pg.py:738` | D6 |
| 모든 결정 표에 raw INSERT가 불가하다(app 역할에는 SELECT만 준다). | `0139:925-926` | `integration/test_manager_decisions_pg.py:480`(표 parametrize) | P10, D6 |

### 5.4 5장에서 나온 위험

S4는 P10(감사 기록 불변)이 권한 설정 하나에만 의존하고 시험도 없는 경우다. 예를 들어 이후 migration이 `GRANT UPDATE`를 실수로 추가하면 어떤 시험도 실패하지 않는다(추정). 또한 S8과 S9는 P1과 P7이 DB 최후 방어선에만 있고 DB 분기 자체는 시험되지 않는 경우다. 따라서 재설계에서 회차 기록을 도구로 옮길 때 이 두 검사를 도구 사전 조건 시험으로 먼저 고정해야 한다. 반면 S2와 S3은 D 장치이므로 재설계에서 지워지며 시험을 새로 둘 필요가 없다.

## 6. 집계

### 6.1 분류 방법

먼저 1,508개 시험 이름을 모두 읽고 파일마다 P, D, A 시험 수를 수작업으로 나눴다(`scratchpad/split.py`, 파일별 합계가 `def test_` 수와 같은지 스크립트로 확인했다). 시험 하나가 D 장치를 통해 P 성질을 단언하면 P로 셌다. 예를 들어 'claim이 낡으면 권한 철회 뒤 저장하지 못한다'는 P1로 셌다. 반면 시험 이름만 보고 나눴으므로 본문까지 읽은 판정이 아니며 개별 시험 단위로는 '추정'이다. 또한 `parametrize` 확장 수는 세지 않았다. 읽은 182개 파일 가운데 `def test_`가 있는 파일은 181개다.

### 6.2 전체 합계

| 분류 | 시험 함수 수 | 해당 분류 시험이 1개 이상 있는 파일 | 그 분류만 있는 파일 | 그 분류가 가장 많은 파일 |
|---|---|---|---|---|
| P | 844개(56%) | 152개 | 40개 | 113개 |
| D | 578개(38%) | 136개 | 20개 | 66개 |
| A(애매) | 86개(6%) | 53개 | 0개 | 2개 |
| 합계 | 1,508개 | 181개 | 섞인 파일 121개 | 181개 |

이름 필터에 걸렸지만 mgr01이 아닌 파일 3개가 있다. `test/unit/domain/test_assistant_conversation.py`(23개, `src.domain.entities.assistant`를 시험), `test/security/test_campaign_consent_recheck.py`(1개), `test/unit/incident/test_incident_contact.py`(2개)다. 이 3개를 빼면 178개 파일에 P 824개, D 572개, A 86개(합계 1,482개)다. 이 경우 P만 있는 파일은 38개, D만 있는 파일은 20개, 섞인 파일은 120개다.

### 6.3 계층별 합계

| 계층(`test/` 아래) | 파일 | P | D | A |
|---|---|---|---|---|
| integration | 73개 | 374개 | 199개 | 53개 |
| security | 5개 | 22개 | 4개 | 0개 |
| unit/agents | 6개 | 33개 | 5개 | 3개 |
| unit/api | 8개 | 47개 | 21개 | 2개 |
| unit/application | 10개 | 46개 | 23개 | 5개 |
| unit/domain | 38개 | 228개 | 153개 | 18개 |
| unit/incident | 1개 | 2개 | 0개 | 0개 |
| unit/infrastructure | 27개 | 73개 | 121개 | 0개 |
| unit/outbox | 1개 | 5개 | 0개 | 0개 |
| unit/persistence | 1개 | 2개 | 2개 | 0개 |
| unit 바로 아래(demo guard, e2e harness) | 2개 | 0개 | 28개 | 0개 |
| unit/runtime | 9개 | 12개 | 22개 | 5개 |

D 비중이 P보다 큰 계층은 `unit/infrastructure`(D 121개 대 P 73개), `unit/runtime`(D 22개 대 P 12개), demo·harness(D 28개)다. 이 계층은 consumer 조립, DB 시계, runtime pin을 주로 시험하기 때문이다(3장 D1, D5, D10). 반면 security 계층은 26개 중 22개가 P이고, integration 계층도 P가 약 60%다(374/626). 따라서 재설계에서 가장 많이 버려질 시험은 `unit/infrastructure`와 `unit/runtime`이고, 가장 많이 옮겨 써야 할 시험은 integration과 `unit/domain`이다(추정).

### 6.4 축별 키워드 집계(행끼리 중복 포함)

아래 값은 `scratchpad/classify.py`의 시험 이름 정규식이 걸린 수다. 시험 하나가 여러 축에 걸리므로 더하면 안 되고, 축 사이 크기 비교에만 써야 한다.

| P 축 | 시험 | 파일 | D 축 | 시험 | 파일 |
|---|---|---|---|---|---|
| P1 현재 권한 | 133개 | 74개 | D1 claim·lease·시계 | 201개 | 84개 |
| P2 격리 | 73개 | 54개 | D2 단계별 결과 표 | 121개 | 57개 |
| P3 비공개 원문 | 125개 | 71개 | D3 인계 | 115개 | 62개 |
| P4 승인 결속 | 187개 | 52개 | D4 head·selection | 199개 | 68개 |
| P5 멱등 | 85개 | 47개 | D5 runtime pin | 48개 | 25개 |
| P6 중복 없음 | 57개 | 43개 | D6 HMAC proof | 72개 | 43개 |
| P7 중지·인수 | 121개 | 57개 | D7 label·hash 일치 | 171개 | 87개 |
| P8 TTL | 96개 | 52개 | D8 게시 원자성 | 100개 | 41개 |
| P9 예산·한도 | 117개 | 69개 | D10 조립·플래그·demo | 204개 | 86개 |
| P10 감사 | 46개 | 28개 | | | |
| P11 정직성 | 102개 | 55개 | | | |
| P12 모델 권한 한계 | 39개 | 18개 | | | |

P13(약 48개, 5개 파일)과 P14(약 37개)는 키워드 규칙이 없어서 2장 표에 수작업 합계로 적었다. 같은 이유로 D9와 D11은 집계하지 않았다.

### 6.5 집계의 민감도와 결론

4장 A14의 운영 환경 거부 시험 약 14개는 D로 셌지만 성질은 P다. 이 시험들을 P로 옮기면 P는 약 858개, D는 약 564개가 된다. 또한 A 86개 가운데 4장 판단대로 '결과는 P'인 항목(A1, A2, A6, A7, A9, A12)이 절반 이상이면 P 비중은 60%를 넘는다. 다만 A 시험을 항목별로 나눠 세지는 않았으므로 이 값은 추정이다. 따라서 '단계 파이프라인을 걷어내면 시험 대부분이 버려진다'는 판단은 숫자와 맞지 않는다. 버려질 수 있는 D 시험은 약 570개(38%)이고, 나머지 약 930개(P와 A)는 단언 대상을 새 도구·middleware·DB 경계로 옮겨 다시 써야 하는 시험이다.

### 6.6 이 보고서가 하지 않은 것

시험과 DB를 실행하지 않았으므로 표의 시험이 현재 통과하는지는 확인하지 않았다. 또한 시험 본문은 2장과 5장에서 인용한 일부만 읽었고, 나머지 분류는 시험 이름과 SQL 본문을 근거로 했다. 작업 트리의 미커밋 변경(`git status`의 `M` 파일 8개와 미추적 `0177` migration, `test/unit/runtime/test_manager_decision_runtime_round.py`)은 읽기만 했고 수정하지 않았다.
