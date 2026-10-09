# Phase 5 초안·목표·접수 저장소 실행 기록

작성 시점: 2026-10-09. PLAN_70 전체 완료를 뜻하지 않습니다.

## 구현 범위

새 `AutonomousManagerIntents` 서비스는 기존 API의 `get`, `review_drafts`, `accepted_reviews`,
`confirm`, `dismiss` 메서드를 유지합니다. 대화 접근 권한은 호출할 때마다 다시 조회합니다.
`manager_propose_intents`의 입력은 업무 선언과 선택적인 목표 제목입니다. 실행·원천 메시지·매장·
테넌트·권한·근거 해시는 모델 입력으로 받지 않습니다. 실제 ToolRuntime의 호출 ID와 주입된
RunContext로 저장합니다.

새 저장소는 기존 `agent_intent_drafts`, `agent_intent_revisions`, `agent_intent_commands`,
`agent_accepted_intent_snapshots`, `agent_accepted_intent_links`, `manager_cases`를 재사용합니다.
Migration 0183은 private 호출 영수증과 사람 접수 후의 `manager_goals`를 추가합니다.
결정 원장이나 선택한 계획을 새로 만들지 않습니다.

제안 시 현재 private 원천·점주·서비스 principal·입력 보존 기한·실행 lease/version을 검사합니다.
같은 실행과 호출 ID로 같은 선언을 다시 보내면 같은 초안을 반환합니다. 내용이 달라지면 충돌입니다.
초안의 근거는 canonical `PostgresManagerWorkSources`를 실제로 읽은 결과와 해시입니다.
조회 날짜는 선택적인 `business_date`로 검토 payload/hash에 남습니다. 읽기용 identity 사본에만
반영하며, 원본 권한이나 업무 기한으로 복사하지 않습니다. 날짜가 없으면 unknown을 유지합니다.
응답을 먼저 저장해도 실행 lease가 살아 있으면 초안 제안은 계속 가능합니다.

사람 접수는 정확한 preview hash·version·대상 검토와 현재 정책·원천 해시를 다시 검사합니다.
목표에 묶인 선언은 전부 함께 검토해야 합니다. 실제 Case·운영 snapshot·목표·접수 영수증·링크를
  한 트랜잭션에서 저장합니다. DB의 지연 제약은 이 묶음과 source run, 원천, 점주, 실제 Case의
결속을 다시 검사합니다. 기존 결정 기반 경로의 검사 함수는 남기고 새 producer 경로만 분기합니다.

업무의 완료 조건, 반복 책임의 유한 일정, 다음 확인의 명시 시각은 accepted snapshot에 보존합니다.
Phase 5에서는 recurring/check 선언을 접수하지만 실제 responsibility/commitment 리소스를
생성했다고 반환하지 않습니다. Phase 6/7에서 그 선언을 자동 인수해 canonical 원장을 생성해야
합니다. 다시 사람 접수를 요구하지 않는 계약이며, 전체 목표 완료 검증은 그 실리소스 참조까지
확인해야 합니다.

접수할 때 운영 보존 기한이 반복 일정의 끝이나 확인 시각을 덮지 못하면 거부합니다.
기한을 임의로 늘리거나 일정을 잘라 저장하지 않습니다. 같은 조건을 accepted snapshot의
DB CHECK에도 넣었습니다. 이 검사 때문에 PG 시험의 정상 운영 보존 기한은 14일로 명시했습니다.

## 실행한 검증

- 신규 도메인/서비스: 모듈 부재의 RED 실행 후 8건 통과했습니다.
- 신규 도구: 모듈 부재의 RED 실행 후 실제 graph 호출·ToolRuntime 주입·typed 일정·숨은 권한
  입력 거부 등 8건 통과했습니다.
- 합산 명령: `uv run --frozen --no-sync pytest test/unit/domain/test_autonomous_manager_intents.py test/unit/application/test_autonomous_manager_intents.py test/unit/agents/test_manager_propose_intents_tool.py`
  초기 결과는 **16 passed in 7.05s**였습니다. 보존 기한 검사도 RED→GREEN으로 추가한 뒤
  최종 결과는 **17 passed in 5.09s**입니다.
- 신규 소스 5개를 mypy로 검사했고 문제가 없었습니다.
- 신규 소스와 unit/PG 시험 파일 9개를 ruff로 검사했고 통과했습니다.

## PostgreSQL 검증 범위

`test/integration/test_autonomous_manager_intents_pg.py`는 작성했으며 이 작업자는 실행하지
않았습니다. coordinator가 Migration 0183을 포함하여 실제 PostgreSQL에서 실행합니다.
실제 원천 조회, 호출 재시도, 응답 후 제안, 목표 전체 접수, nullable decision의 source run
결속, subtype JSON 복원, 부분/오래된 검토 거부, 취소, 다른 점주 격리, 권한·lease·원천 보존
회수, 정책/원천 변경, Case 실패 원자 rollback, 동시 접수, private 만료 후 접수 영수증 재조회가
검증 대상입니다. PG 결과가 오기 전에는 DB 경계를 통과했다고 주장하지 않습니다.

Migration 0183의 새 private producer 영수증은 private 초안보다 먼저 정리해야 합니다.
운영 goal은 private 대화 원문을 참조하지 않습니다. 실제 만료 청소 및 Phase 6/7 인수는 후속
소유자의 구현과 통합 검증이 필요합니다.

### coordinator 첫 PostgreSQL 실행

coordinator가 공유 PG 묶음을 실행한 결과는 23 passed, 4 failed, 20 errors였습니다.
이 문서의 신규 intent 20건은 모두 fixture의 정책 예산 7개가 빠져 setup 단계에서 거부됐습니다.
실행 정책을 완화하지 않고 fixture에 기존 wakeup 시험과 같은 명시 예산을 넣었습니다.
아직 제안·접수 본문이 PostgreSQL에서 검증된 결과는 아닙니다. 재실행을 기다립니다.

### coordinator 두 번째 PostgreSQL 실행과 forward repair

재실행은 22 passed, 2 failed였으며 신규 intent 18건과 checkpoint 4건이 통과했습니다.
신규 intent 중 반복 책임 2건은 0169의 기존 분류 결과와 schedule 일치를 요구하는 trigger에서
막혔습니다. 원래의 분류 검사 함수는 유지하고 Migration 0184에서 run 기반 revision 전용
trigger를 추가했습니다. 이미 적용한 0183은 바꾸지 않았습니다.

새 trigger는 private 원천·현재 owner·producer lease/version·서비스 credential·frozen policy와
선언의 유한 schedule을 확인합니다. 원천 결과의 canonical JSON bytes도 저장하여 PostgreSQL이
JSON 동등성과 SHA256을 검사합니다. 그 해시는 검토 basis에 결속합니다. 기존 분류 기반 revision은
원래 검사 함수로 계속 검사합니다. 새 hash/JSON/schedule/producer를 변조한 경우의 PG 시험 4건을
추가했습니다. 새 migration과 이 변조 시험은 coordinator의 다음 PG 실행을 기다립니다.

### coordinator 세 번째 PostgreSQL 실행과 변수 이름 수정

신규 intent 24건과 run 상태 조회 9건을 묶은 실행은 17 passed, 16 failed였습니다.
run 상태 조회 9건은 모두 통과했습니다. 나머지 실패의 공통 원인은 0184의 PL/pgSQL 지역 변수
`body`가 조회한 `agent_conversation_contents.body` 열과 충돌한 것입니다.
검사 조건을 제거하지 않고, 이미 적용한 0184 다음의 Migration 0185에서 지역 변수 네 개에
`review_` 접두사를 붙였습니다. 기존 trigger 연결과 legacy 분류 검사는 그대로 유지합니다.
hash/JSON/schedule/producer 변조 시험 4건도 유지하여 다음 실제 PG 실행에서 재검증합니다.

### coordinator 네 번째 PostgreSQL 실행과 모델 반환 축소

0185 적용 후 신규 intent **24건이 모두 통과**했습니다. 이 결과는 실제 제안·접수·목표/Case
원자 저장·current 권한/원천·취소·기한·변조 거부를 확인한 결과입니다.

생산 graph 조립 시험에서는 제안 도구의 전체 `intent_payload` 반환이 실제
StaticModelGateway의 개인정보 검사에 막혔습니다. 이 실패를 RED로 삼고 모델 반환을 얕은
초안 projection으로 줄였습니다. 모델에는 상태·목표 ID/제목과 초안 ID·version·preview hash·종류·
feature·업무 설명·due_at·schedule·expires_at만 전달합니다. owner/tenant/producer 권한,
원천 JSON, 정책, 완료 witness는 모델 반환에서 제외합니다. 저장·human/API 읽기와 검토 hash는
그대로 유지합니다.

새 graph unit은 축소 전 private/authority 필드가 남아 실패했고, 수정 후 9건이 통과했습니다.
정확한 검토 hash 보존과 해당 필드의 부재를 확인했습니다. top-level 권한 입력 거부를 실제 graph로
확인하는 시험도 추가했습니다. 소유 agent/profile/read/propose/domain/service 전체 국소 회귀는
**76 passed in 9.02s**이며 변경 소스 2개 mypy, 소스/시험 5개 ruff가 통과했습니다.
모델 반환 축소 후의 생산 PG 조립 재실행은 조정 담당에게 맡깁니다.

### 공개 업무 제목과 private 검토 metadata 보강

native 접수 Case의 저장 제목은 `맡긴 업무`로 고정했습니다. private `work_summary`를 공개
Case 제목으로 복사하지 않습니다. 조정 담당은 이미 저장된 private 제목도 Case 목록·상세·브리핑의
공개 투영에서 같은 고정 제목으로 보여 주도록 고쳤습니다.

private 검토 DTO의 새 필드는 `goal_title: string|null`과
`declared_completion_conditions: list[str]|null`입니다. 별도 read metadata 객체와 포트로
제공하며 draft/snapshot dataclass나 기존 저장 JSON에 필드를 추가하지 않았습니다.
repository는 현재 접수자·매장·private 원천 TTL·정확한 현재 review hash를 재검사하고,
미접수 건은 immutable 원래 proposal, 접수 건은 exact snapshot/link/goal에서 제목과 조건을
읽습니다. legacy는 null을 허용합니다. 기존 preview hash와 accepted snapshot 바이트는 유지합니다.

grouped Case의 original acceptor private `reviewed_goal`도 source/snapshot/link/goal 결속과
현재 store membership·operational TTL을 확인한 뒤 읽도록 확장했습니다. 다른 관리자에게는
이 private 원문을 반환하지 않습니다. 이 private 원문 조회는 원문 대화의 TTL로 끊지 않습니다.

새 API metadata 시험은 필드 부재로 **2 failed**를 확인한 뒤 수정했습니다. 관련 API/family/
서비스/legacy v2/v3 golden 회귀는 **123 passed in 3.46s**입니다. 실제 adapter의 구조적 타입
conformance를 TYPE_CHECKING 함수로 선언하고 mypy 소스 6개가 통과했습니다. adapter 누락
센서 2건도 통과했습니다(9.65초). 변경 소스/시험 9개 ruff와 format 검사도 통과했습니다.

`test/integration/test_native_manager_intent_private_review_pg.py`에 실제 같은 매장 다른 관리자의
공개 조회, 기존 private 제목 행의 공개 투영, 원 접수자의 private 원문, 목표 제목/조건의 원래
검토 hash 보존, 다른 owner/철회/TTL 만료 거부 시험 6건을 작성하고 collect-only로 확인했습니다.
이 시험의 PostgreSQL 실행은 조정 담당에게 맡깁니다.

### private 검토 원천 TTL의 실제 PG 실패와 수리

조정 담당의 최신 PG 묶음은 52 passed, 1 failed였습니다. memory 18건, 생산 조립 5건,
native intent 24건은 통과했고 private 검토 6건 중 원천 본문 만료 1건이 실패했습니다.
fixture는 실제 `agent_conversation_contents.expires_at`을 지난 시각으로 줄였지만, 검토 reader는
현재 conversation과 저장된 draft expiry만 확인했습니다. `_processing._load`는 conversation
보존 기한을 검사하는 helper이며 본문의 현재 보존 기한은 검사하지 않습니다.

reader에 원래 user message와 현재 owner의 content row를 같은 cursor에서 FOR SHARE로 읽고
그 잠금 뒤 DB 시각으로 현재 source expiry를 검사하는 경계를 추가했습니다. private 본문을
읽거나 모델에 전달하지 않습니다. 저장 hash/bytes와 운영 accepted-goal reader는 바꾸지 않았습니다.
PG 시험에는 실제 expiry가 DB 현재 시각 이하인 대조도 추가했습니다. 시험을 완화하지 않았습니다.

새 현재 원천 helper의 RED 수집 실패를 확인한 뒤 구현했고, 만료/정확히 경계/누락/유효 원천
unit과 API/service/legacy golden 국소 회귀가 **36 passed in 0.88s**였습니다.
변경 repository mypy가 통과했습니다. 이 수리의 실제 PG 재실행은 조정 담당이 수행합니다.

### immutable 표 잠금 권한과 canonical conversation 경계

다음 private/profile/composition PG는 13 passed, 2 failed였습니다. profile 4건과 조립 5건은
통과했지만 private 검토가 message/content의 FOR SHARE에서 InsufficientPrivilege로 막혔습니다.
0139의 정본은 불변 message/content에 SELECT·INSERT만 허용합니다. 이 표에 UPDATE 권한을
추가해 잠금을 허용하는 것은 올바른 수리가 아닙니다.

기존 `_processing._load(lock=True)`가 사용하는 conversation FOR UPDATE 경계로 옮겼습니다.
conversation은 정본이 허용한 제한된 UPDATE grant와 RLS로 잠글 수 있으며 기존 접수/retirement도
이 경계를 사용합니다. 잠금 뒤 conversation expiry를 DB 시각으로 재검사하고 원래 user message와
current owner content는 metadata SELECT만 읽어 현재 source expiry를 다시 검사합니다.
body 값은 읽지 않습니다. 새 SECURITY DEFINER, migration, UPDATE grant, RLS 변경은 없습니다.

수리 전 원천 잠금/현재 conversation 만료 대조 6개 RED를 실제 실행했고, 수리 뒤 TTL/API/service/
legacy golden 국소 회귀는 **38 passed in 1.22s**였습니다. 변경 repository mypy와
소스/시험 ruff가 통과했습니다. 실제 PG 재실행은 조정 담당에게 맡깁니다.
