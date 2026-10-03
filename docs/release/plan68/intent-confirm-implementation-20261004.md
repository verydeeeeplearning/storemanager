# PLAN68 검토 확정·접수 API — 2026-10-04

K04의 검토 확정 경로를 개인 초안에서 실제 Case와 판단 기록까지 연결했다. 전체 48개 작업과 SMB/PLUS·Seamless 목표는 계속 진행 중이며 실제 mgr01 메시지 소비자, 새 UI, 운영 출시 인수는 남아 있다.

## 구현 범위

- 검토 payload v2에 정제 업무 요약, 기존 `CompletionContract`, 매장/기능에 결속한 관측 범위와 검토한 도구 인자를 넣었다. 개인 목적 원문 ref·버전·정책·근거·대상·전체 payload는 같은 preview hash에 묶인다. v1 검토 자료를 임의 보완해 접수하지 않는다.
- `ManagerIntentAcceptancePort`와 immutable accepted snapshot·command receipt·item별 outcome 계약을 추가했다. migration0145는 개인 대화 TTL과 독립한 운영 보존 정책을 요구하고, 원본 message/conversation/content ID는 개인 원문을 다시 읽지 않아도 provenance를 복원할 수 있는 식별자로 보관한다. 개인 본문 FK에 accepted 복구 수명을 종속시키지 않는다. 물리 파기와 최종 tombstone lifecycle은 K15가 별도 소유한다.
- `confirm`은 현재 인간 actor의 membership·대화 범위·owner를 확인한 뒤 검토 version/hash, canonical target의 현재 매장·메뉴·직원/소속·Case, 최신 source facts와 private message generation, 현재 policy/runtime를 다시 검사한다. 이미 만료한 draft나 바뀐 근거를 과거 성공으로 되살리지 않는다.
- 짧은 tenant별 transaction fence 아래 command receipt·accepted snapshot·기존 `create_in_transaction`으로 만든 Case·Case-subject 새 Decision·selected head·audit·item link를 같은 transaction에 저장한다. 이 lock 안에서 모델/외부 호출은 하지 않는다. DB 실패는 전체 rollback이며 item별 검토 충돌은 다른 정상 item을 잃지 않도록 결과로 보존한다.
- 같은 command key는 원 receipt를 반환하고 같은 key의 payload 변경은 거절한다. 다른 key로 이미 확정한 item을 다시 확인해도 원 snapshot/Case/acceptance Decision을 재사용한다. 답변의 `acceptance_decision_id`는 최초 접수 provenance다. 이후 진행한 현재 selected head를 과거 접수 판단으로 되돌리지 않는다.
- 질문·모호한 대상·오래된 자료·변경된 정책은 실제 업무를 만들지 않는다. 이번 canonical owner는 일회 업무 Case를 접수한다. 책임 등록/변경/중지의 실제 owner 연결은 미지원 outcome이며 ACTIVE/재확인/외부 효과 성공을 반환하지 않는다.
- private snapshot/handoff metadata는 accepting owner와 현재 감사된 service에게만 보인다. 다른 tenant-wide owner의 조직 권한만으로 개인 업무 내용을 열지 않는다. 검증된 handoff는 original intent/version/review/run/초기 Decision과 새 Case를 정확히 결속하며 ordinary producer subject guard는 유지한다.
- 실제 GET `/v1/manager/intents/{id}`, batch POST `/v1/manager/intents/confirm`, single POST `/{id}/confirm`을 application service와 FastAPI router에 연결했다. 인증 identity·role은 서버가 결정하며 body가 actor/tenant를 제공할 수 없다. DTO는 private objective ref와 tool arguments를 노출하지 않고, accepted outcome에만 실 ID를 반환한다. 응답은 no-store이며 DB 진단은 예외 종류만 로그에 남긴다.
- composition은 실제 draft/decision/processing/Case owners를 주입받고 explicit retention을 요구한다. 기본 create_app의 새 service는 미조립 503이다. 실제 모델 소비자가 준비되지 않은 상태를 성공으로 위장하거나 intake를 열지 않았다. 실제 mounted OpenAPI에서 웹 TypeScript 계약을 재생성했다.

## 실제 반례와 수정

- 서로 다른 key의 두 confirm이 동시에 들어오면 snapshot unique violation이 났다. tenant별 짧은 transaction fence와 기존 conversation/subject/source lock 순서로 접수를 직렬화하고 두 응답이 원 ID를 재사용하는지 검증했다.
- raw app SQL로 command 결과에 없는 index19 link를 심을 수 있었다. deferred command↔link exact bijection과 원본 receipt provenance 검사로 차단했다. raw `manager_intent` Case도 exact accepted snapshot/source/goal/feature 결속 없이 commit할 수 없다.
- 실제 head 진전에서 이전 `INSERT ... ON CONFLICT`가 initial head version1 trigger와 충돌했다. migration0143의 아직 배포하지 않은 selector를 locked head의 INSERT 또는 UPDATE CAS로 나누어 기존 version+1/audit 규칙을 유지했다. 보통 Case의 head 진전과 진전 후 confirm replay 모두 회귀로 고정했다.
- 새 관련 fact가 들어온 뒤 accepted Case의 현재 판단 선택이 이전 초안 basis를 재사용하는 경로를 수정했다. actual canonical source facts와 original intent correlation을 같은 fence로 읽고 검증한다.
- 통합 harness가 환경변수 미등재·빈 숫자 설정 처리·snapshot schema literal 복제를 찾아 수정했다. flags는 기본 비활성, retention/keys/freshness는 명시 입력이며 schema version은 기존 공통 상수를 사용한다.

## 검증과 제한

최신 후보 source hash와 실제 결과는 [candidate](evidence/intent-confirm-candidate.json)을 따른다. 테스트 묶음끼리 겹치는 숫자를 합산하지 않는다.

- 관련 최종 session42825: **400 passed, failures/errors/skipped0**, [XML](evidence/intent-confirm-related-final.xml). 전용 PG의 기존 conversation/API/RLS/processing/events/responsibility/decision/publication와 새 acceptance/API·domain/DI 회귀를 포함한다. 새 acceptance PG15건과 actual API PG6건이 포함된다.
- 관련 suite 종료 뒤 env layer의 기존 1년 상한 조기 검사와 기능별 권한 회귀를 보강했다. 최종 session45206: **52 passed, failures/errors/skipped0**, [XML](evidence/intent-confirm-config-feature-final.xml). 이 결과는 보강한 최종 delta를 검증한다.
- `ruff check src test`, `ruff format --check src test`(1682파일), `mypy src`(610파일) 통과.
- `verify:web` terminal0: vitest2698 passed/6 skipped, 기존 archive/mobile 회귀61, 타입·웹 lint·mock guard·OpenAPI drift 확인. [로그](evidence/intent-confirm-web-gate-20261004.log).
- 기존 assistant panel E2E session51637: **17 passed**(setup1+panel16), unexpected0. [JSON](evidence/intent-confirm-assistant-e2e.json). 최초 실행은 PowerShell reporter 인수 quoting 문제로 테스트 시작 전 실패했으며 올바른 단일 문자열 인수로 다시 실행했다.
- 독립 architecture CLEAR / security APPROVE, 잔여 issue0. [리뷰 기록](evidence/intent-confirm-independent-review.md).

현재 running test handle은 없다. 전용 로컬 PG container는 후속 구현을 위해 유지한다. source 변경 시 candidate snapshot과 테스트 인수 범위를 새로 기록한다.

새 API/accepted storage의 검증은 실제 PostgreSQL과 mounted ASGI app을 사용한다. 기존 대화 패널 E2E는 fixture의 화면 기하 회귀이며 새 manager UI의 인수 증거가 아니다. 웹 gate도 계약 drift와 기존 화면 회귀의 증거다.

전체 verify는 기존 문서/tmp 생성기의 lint182건에서 중단했다. 넓은 backend+harness 실행의 10개 실패 중 새 env/schema 3개는 수정·재검증했고, 나머지 7개는 먼저 삭제된 기존 고객 문서의 citation/index를 참조한다. 삭제 의도를 보존했으며 그 검사를 건너뛰거나 전체 초록으로 기록하지 않는다. 2개의 skip은 기존 GCP 교체 파일이 남아 있는 이행 센서다.

## 다음 구현

실제 bounded ToolStrategy 분류·초기 계획 adapter와 mgr01 catalog/instruction/read tools/artifact/sensor/selector를 기존 LangGraph·ModelGateway·policy·budget 경계에 연결한다. 그 다음 실제 lease 기반 message consumer·재시작/중단 복구·composition caller를 인수해 intake 준비를 판정한다. K05/K06 wakeup과 책임 lifecycle, K07 원천 consumer, dispatch/완료/보고/개선·새 manager UI·Muse visual/3D MyPAISO·음성, LOCAL/PILOT/EXPAND는 계속 남아 있다.

외부 GCP·Kakao·LAB·시크릿 보류와 다른 사용자 변경은 유지한다. 이번 증분을 K04 또는 PLAN68 전체 완료로 올리지 않는다.
