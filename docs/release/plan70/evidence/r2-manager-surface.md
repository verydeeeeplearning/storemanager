# PLAN68 매니저(mgr01) 외부 표면 조사

> 작성 완료(2026-10-07). 질문: PLAN68 매니저가 현재 외부에 노출하는 표면은 무엇이고, 어떤 사용자 흐름이 끝까지 구현되어 있는가.
>
> 조사 기준: 브랜치 `codex/plan68-u05`, HEAD `4aceec78`. 작업 트리에 다른 세션의 미커밋 변경(회차 head 관련 8개 파일과 0177 마이그레이션)이 있다. 이 보고서는 파일을 읽기만 했고, 시험·서버·DB 를 실행하지 않았다. 표의 '코드 확인'은 해당 `파일:줄`을 직접 읽었다는 뜻이고, '추정'은 읽은 코드에서 끌어낸 판단이다.

## 0. 먼저 알아야 할 사실 3가지

1. **mgr01 은 운영에서 켤 수 없다.** 카탈로그가 mgr01 을 staged 로 두고(`src/domain/services/capability_catalog.py:397`), 실행 허가는 개발·검증 전용 집합으로만 열린다(`src/infrastructure/composition/parts.py:901-947`). 운영에 이 허가가 설정되면 기동이 먼저 실패한다(`src/infrastructure/composition/runtime.py:2764`). 따라서 아래 PLAN68 전용 표면은 '개발·검증 환경에서만 실제로 도는 표면'이다. 현재 코드로는 운영에서 매니저 메시지 처리를 열 수 없다(코드 확인). 과거 배포 이력은 이번 조사 범위가 아니다.
2. **대화·intent 표면은 플래그 하나로 함께 잠긴다.** `/v1/manager/conversations*` 와 `/v1/manager/intents*` 는 `AGENT_MANAGER_CONVERSATION` 하나에 묶인다(`src/infrastructure/api/feature_flags.py:84-85`). 플래그 정의 주석은 'G68-PILOT 전까지 배포 자세에 넣지 않는다'고 적는다(`feature_flags.py:19`). 플래그가 꺼지면 미들웨어가 503 `feature_disabled` 를 돌려준다(`src/infrastructure/api/main.py:421-433`).
3. **업무(Case)·브리핑·승인 표면은 PLAN68 이전부터 있던 공통 표면이다.** PLAN68 은 접수한 업무를 기존 `ManagerCase` 로 만들고, 업무 상세·중지·인계는 기존 `/v1/manager/cases/*` 와 `/cases/[caseId]` 화면을 그대로 쓴다(`web/lib/manager-work-view.ts:4-5`, `web/app/manager/work/page.tsx:15`). 직원 연락 승인은 기존 승인함(`/v1/approvals`)을 쓴다. 따라서 '보존할 외부 계약'에는 PLAN68 전용 표면과, PLAN68 이 의존하는 공통 표면이 함께 들어간다.

## 1. 엔드포인트 표

라우터 등록 위치: `create_manager_router` 는 `src/infrastructure/api/main.py:748-753`, `create_manager_intents_router` 는 `main.py:786-792`, `create_manager_conversations_router` 는 `main.py:793-800` 에서 앱에 붙는다. 플래그 판정은 `src/infrastructure/api/feature_flags.py:76-95` 의 `required_plan40_flag` 하나가 정한다.

### 1.1 PLAN68 전용: 대화 (`src/infrastructure/api/manager_conversations.py`)

공통 조건: 접두사 `/v1/manager`, 모든 응답에 `Cache-Control: private, no-store` 와 `Vary: Authorization` 을 붙인다(`:193-198`, `:208`). 역할은 `owner`·`hq_admin`·`store_manager` 만 허용하고, 다른 역할은 403 이다(`:32`, `:216-217`). 권한 거부는 404 `conversation_not_found` 로 바꿔 존재 여부를 숨긴다(`:250-251`). 쓰기 요청은 `Idempotency-Key` 헤더가 필수다. 플래그는 모두 `AGENT_MANAGER_CONVERSATION` 이다.

| 메서드·경로 | 핸들러 | 목적 | 요청 DTO | 응답 DTO | 근거 수준 |
|---|---|---|---|---|---|
| POST `/v1/manager/conversations` (201) | `manager_conversations.py:260` | 매장 범위를 고정한 대화 생성 | `ManagerConversationCreateBody` (`store_ids` 1~100개, 중복 금지, `:69-79`) | `ManagerConversationCreatedDTO` (`conversation_id`, `version`, `last_sequence`, `:98-101`) | 코드 확인 |
| GET `/v1/manager/conversations` | `:281` | 대화 목록(커서, limit 1~100) | 쿼리 `cursor`, `limit` | `ManagerConversationPageDTO` (`:112-114`) | 코드 확인 |
| GET `/v1/manager/conversations/{conversation_id}` | `:296` | 대화 1건 | 경로 UUID | `ManagerConversationDetailDTO` (`store_ids`, `status` active/archived, `created_at`, `updated_at`, `expires_at`, `:104-109`) | 코드 확인 |
| POST `/v1/manager/conversations/{conversation_id}/messages` (201) | `:304` | 사용자 메시지 접수. 처리 작업자 준비가 확인되지 않으면 503 `manager_message_processing_not_configured` 로 거절한다(`:225-232`, `:321`) | `ManagerConversationMessageBody` (`client_message_id`, `message`, `expected_version`, `:82-95`) | `ManagerMessageAcceptedDTO` (`message_id`, `sequence`, `conversation_version`, `accepted_at`, `processing{status,result_message_id,error_code}`, `:117-130`) | 코드 확인 |
| GET `/v1/manager/conversations/{conversation_id}/messages` | `:335` | 메시지 이력(사용자·매니저 답변) | 쿼리 `cursor`, `limit` | `ManagerConversationMessagePageDTO` (`items`, `next_cursor`, `processing_delayed`, `:133-147`). `processing_delayed` 는 대기 메시지가 있고 작업자 최근 성공을 확인하지 못했을 때만 true 다(`:349-353`) | 코드 확인 |

### 1.2 PLAN68 전용: 해석 결과 검토와 접수 (`src/infrastructure/api/manager_intents.py`)

공통 조건: 접두사 `/v1/manager/intents`, `Cache-Control: no-store`(`:364-367`). 역할은 대화와 같고, 다른 역할은 403 `manager_intent_role_forbidden` 이다(`:375-376`). 플래그는 `AGENT_MANAGER_CONVERSATION` 이다.

| 메서드·경로 | 핸들러 | 목적 | 요청 DTO | 응답 DTO | 웹 BFF 연결 | 근거 수준 |
|---|---|---|---|---|---|---|
| GET `/v1/manager/intents?message_id=` | `manager_intents.py:426` | 한 사용자 메시지에서 나온 초안 목록과, 이미 접수된 결과의 복원 | 쿼리 `message_id` | `IntentDraftListDTO` (`items: IntentReviewItemDTO[]`, `accepted_outcomes: IntentOutcomeDTO[]`, `:177-179`) | 있음 | 코드 확인 |
| POST `/v1/manager/intents/dismiss` | `:443` | 초안 1건을 '접수하지 않음'으로 표시 | `IntentDismissBody` (`intent_id`, `draft_version`, `expected_version`, `preview_hash`, `:118-133`) | `IntentDismissalDTO` (`:136-141`) | 있음 | 코드 확인 |
| GET `/v1/manager/intents/{intent_id}` | `:463` | 초안 1건 | 경로 UUID | `IntentDraftDTO` (`:152-168`) | 없음 | 코드 확인 |
| GET `/v1/manager/intents/{intent_id}/family` | `:471` | 정정 계열(원본·head 초안) 상태 | 경로 UUID | `IntentFamilyReviewDTO` (`:247-252`) | 없음 | 코드 확인 |
| POST `/v1/manager/intents/{intent_id}/corrections` (202) | `:487` | 미접수 초안 1건의 정정 입력 접수(후보 생성은 별도 단계) | `IntentCorrectionBody` (`:203-219`) | `IntentCorrectionReceiptDTO` (`execution_approved=False`, `operationally_accepted=False`, `:255-264`) | 없음 | 코드 확인 |
| POST `/v1/manager/intents/{intent_id}/family/adoptions` | `:536` | 정정 후보 초안 선택(접수는 별도) | `IntentFamilyAdoptionBody` (`:222-232`) | `IntentFamilyAdoptionReceiptDTO` (`:267-279`) | 없음 | 코드 확인 |
| POST `/v1/manager/intents/confirm` | `:578` | 초안 1~20건 일괄 접수. 일회 업무는 Case, 반복 책임은 responsibility 를 만든다 | `IntentBatchBody` (`items: IntentBatchItem[]`, `:102-115`) | `IntentCommandDTO` (`command_receipt_id`, `created_at`, `outcomes`, `:197-200`) | 있음 | 코드 확인 |
| POST `/v1/manager/intents/{intent_id}/confirm` | `:595` | 초안 1건 접수 | `IntentReviewBody` (`:85-99`) | `IntentCommandDTO` | 없음 | 코드 확인 |

웹 BFF 에는 `intents` 아래 `route.ts`(GET 목록), `confirm/route.ts`, `dismiss/route.ts` 3개만 있다(`web/app/api/manager/intents/route.ts:4-7`, `confirm/route.ts:8-11`, `dismiss/route.ts:8-11`). 따라서 단건 조회·정정·후보 선택·단건 접수 4개는 '백엔드 API 만 있는 표면'이다(코드 확인).

### 1.3 공통 표면 중 PLAN68 이 쓰는 업무(Case)·브리핑 (`src/infrastructure/api/manager.py`)

공통 조건: 핸들러 오류 변환은 `manager.py:2073-2084` 하나다(403 `forbidden`, 404 `manager_case_not_found`, 409 `manager_case_conflict`, 422 `invalid_manager_case_command`). 이 라우터는 역할 필터를 핸들러 앞에 두지 않고 서비스에 맡긴다(추정: 라우터 코드에 역할 비교가 없다).

| 메서드·경로 | 핸들러 | 목적 | 요청 DTO | 응답 DTO | 플래그 | PLAN68 사용처 | 근거 수준 |
|---|---|---|---|---|---|---|---|
| GET `/v1/manager/briefings/today` | `manager.py:2086` | 오늘 브리핑(결정 필요·진행 중·정상 요약) | 쿼리 `storeId` | `BriefingDTO` (`manager_contracts.py:260-269`) | `MANAGER_BRIEFING_READ` | 매니저 셸의 긴급 배너(`web/components/AgentOwnerShell.tsx:130-141`) | 코드 확인 |
| GET `/v1/manager/cases` | `:2098` | 업무 목록 | 쿼리 `storeId`, `featureId`, `state`, `limit` 1~200 | `ManagerCaseListDTO` (`manager_contracts.py:316-317`) | `MANAGER_CASES_READ` | '맡긴 일' 목록(`web/lib/manager-server.ts:95-97`) | 코드 확인 |
| GET `/v1/manager/cases/{case_id}` | `:2211` | 업무 상세 | 경로 UUID | `CaseDetailDTO` (`manager_contracts.py:365-398`) | `MANAGER_CASES_READ` | 업무 상세 화면(`web/lib/manager-server.ts:66-69`) | 코드 확인 |
| GET `/v1/manager/cases/{case_id}/events` | `:2218` | 업무 감사 이력 | 쿼리 `cursor`, `limit` 1~100 | `ManagerCaseEventsDTO` (`manager_contracts.py:342-344`) | `MANAGER_CASES_READ` | 업무 상세 '변경 이력' | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/acknowledge` | `:2235` | 사람이 확인함 | `CaseMutationDTO` (`manager_contracts.py:406-410`) | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 상세 '다음 작업' | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/assign` | `:2247` | 담당자 지정 | `CaseAssignMutationDTO` | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 같음 | 코드 확인 |
| POST·GET `/v1/manager/cases/{case_id}/reassign-requests` | `:2259`, `:2268` | 재배정 요청 기록·조회 | `CaseReassignRequestDTO` (`manager.py:145`) | `response_model` 없음(`dict`) | POST 는 `MANAGER_CASE_CONTROLS`, GET 은 `MANAGER_CASES_READ` | 웹 BFF 명령 목록에 없다(`web/app/api/manager/cases/[caseId]/[command]/route.ts:16-19`). API 만 있음 | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/reopen` | `:2275` | 다시 열기 | `CaseReopenMutationDTO` | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 상세 '다음 작업' | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/manual-result` | `:2287` | 사람이 처리 결과 기록 | `CaseManualResultMutationDTO` | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 같음 | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/revise-plan` | `:2299` | 계획 참조 교체 | `CasePlanRevisionMutationDTO` | `ManagerCaseSummaryDTO` | **`MANAGER_CASES_READ`** (주 1) | 같음 | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/resume-monitoring` | `:2311` | 인계 뒤 모니터링만 재개 | `CaseResumeMonitoringMutationDTO` | `ManagerCaseSummaryDTO` | **`MANAGER_CASES_READ`** (주 1) | 같음 | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/stop` | `:2323` | 업무 자동 처리 중지 | `CaseMutationDTO` | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 같음 | 코드 확인 |
| POST `/v1/manager/cases/{case_id}/takeover` | `:2332` | 사람이 이어받기(인계) | `CaseMutationDTO` | `ManagerCaseSummaryDTO` | `MANAGER_CASE_CONTROLS` | 같음 | 코드 확인 |

주 1: 쓰기 명령을 `MANAGER_CASE_CONTROLS` 로 보내는 정규식은 `acknowledge|assign|manual-result|reassign-requests|reopen|stop|takeover` 7개만 나열한다(`feature_flags.py:50-53`). 따라서 POST `revise-plan` 과 `resume-monitoring` 은 다음 줄의 접두사 규칙에 걸려 읽기 플래그 `MANAGER_CASES_READ` 로 열린다(`feature_flags.py:90-93`). 이 동작은 코드 확인이고, 의도인지는 확인하지 못했다. 재설계 때 쓰기 명령의 플래그를 정리할 근거로 남긴다.

PLAN68 과 직접 관련이 없는 같은 라우터의 표면: `/v1/manager/policies*`(`manager.py:2117-2182`, 플래그 `DELEGATION_POLICY_EDIT`, 화면 `web/components/DelegationPolicySurface.tsx:135-210`), `/v1/manager/connections`(`:2184`), `/v1/manager/action-receipts/{receipt_id}`(`:2196`). 정책 표면은 '우리 가게' 화면의 '자동 처리 권한' 링크가 가리키는 기존 설정 화면이 쓴다(`web/app/manager/context/page.tsx:43-50`). 반면 connections 와 action-receipts 는 BFF 라우트만 있고 이를 부르는 웹 화면이 없다(`web/app/api/manager/connections/route.ts:13`, `web/app/api/manager/action-receipts/[receiptId]/route.ts:15`, 다른 호출 0건).

### 1.4 공통 표면 중 PLAN68 흐름이 지나가는 승인·근무 API

| 메서드·경로 | 핸들러 | PLAN68 에서의 역할 | 플래그 | 근거 수준 |
|---|---|---|---|---|
| GET `/v1/approvals` | `src/infrastructure/api/main.py:573` | 승인함 목록. 매니저 직원 연락 승인 건은 `manager_contact_preview` 와 `manager_contact_semantic_hash` 를 실어 보낸다(`src/infrastructure/api/product_approvals.py:309-358`) | 매핑 없음(`feature_flags.py:76-180` 에 `/v1/approvals` 규칙이 없다) | 코드 확인 |
| POST `/v1/approvals/{approval_id}/decision` | `main.py:594` | 승인·반려. 직원 연락 건은 현재 준비본을 다시 검증한다(`product_approvals.py:424-436`) | 매핑 없음 | 코드 확인 |
| POST `/v1/vacancies/{vacancy_id}/contact-preparations` (201) | `src/infrastructure/api/schedules.py:4924` | 공백 근무 직원 연락 준비본 생성 → 승인함에 올라갈 원본 | `F03_VACANCY_COORDINATION`(`feature_flags.py:132-133`) | 코드 확인 |
| POST `/v1/vacancies/{vacancy_id}/responses/me` 외 `withdrawals/me`, `objections/me` | `schedules.py:4817`, `:4833`, `:4849` | 직원 본인 응답. 응답이 저장되는 같은 트랜잭션에서 매니저 원천 수신 기록을 남긴다(`schedules.py:2775-2793`, 호출 `:2905`, `:3024`, `:3110`) | `F03_VACANCY_COORDINATION` | 코드 확인 |
| GET `/v1/schedules/confirmations/me`, POST `/v1/schedules/confirmations/{confirmation_id}/acknowledgements/me` | `schedules.py:4668`, `:4690` | 확정 근무표의 직원 확인(ACK) | `F03_SCHEDULE_CYCLES`(`feature_flags.py:134-135`) | 코드 확인 |

### 1.5 OpenAPI 산출물

FastAPI 문서에서 생성해 커밋하는 산출물은 `web/lib/api/generated.ts` 하나다(생성기 `scripts/tools/generate_openapi_types.py:1-29`, 출력 경로 `:17`). 파일 머리에 `OPENAPI_SHA256`, 경로 262개, 스키마 446개가 고정되어 있다(`generated.ts:2-5`). 위 1.1·1.2 의 13개 연산은 모두 `API_OPERATIONS` 에 들어 있다(`generated.ts:166-176`). 산출물이 최신인지는 `test/unit/api/test_openapi_types_generation.py:16-20` 이 바이트 단위로 확인한다. 웹 화면은 이 파일의 `components['schemas']` 타입을 직접 가져다 쓴다(`web/components/ManagerConversationSurface.tsx:6`, `:33`, `web/lib/manager-conversation-view.ts:13-16`). 따라서 DTO 이름과 필드 이름을 바꾸면 웹 타입 검사가 함께 깨진다(추정: 타입 import 구조에서 끌어낸 판단).

## 2. 웹 페이지·컴포넌트 표

웹은 브라우저에서 백엔드를 직접 부르지 않는다. 브라우저는 Next BFF(`/api/manager/*`, `/api/approvals`, `/api/vacancies/*`, `/api/schedules/*`)를 부르고, BFF 가 세션 토큰을 붙여 FastAPI 로 넘긴다. 대화 BFF 는 본문 필드 `idempotency_key` 를 받아 상류 `Idempotency-Key` 헤더로 옮긴다(`web/lib/manager-conversation-bff.ts:4`, `:74-83`). 첫 렌더는 서버 컴포넌트가 `proxyManagerGet` 로 백엔드를 직접 읽는다(`web/lib/manager-server.ts:99-118`).

### 2.1 매니저 셸 진입 판정

`/manager`, `/manager/work`, `/manager/context` 세 화면은 모두 `managerShellGate` 를 먼저 지난다(`web/app/manager/shell-gate.tsx:21-49`). 판정 규칙은 `web/lib/agent-entry-routing.ts:41-53` 에 있다. 먼저 미로그인과 세션 만료는 `/login` 으로, 직원은 직원 화면 `/work` 로 보낸다. 다음으로 대화 목록 조회가 `disabled`·`not_configured`·`forbidden` 이면 셸 대신 '매니저를 아직 쓸 수 없어요' 안내를 기존 `AppShell` 안에 그린다(`shell-gate.tsx:30-46`, 문구 `agent-entry-routing.ts:100-104`). 마지막으로 그 밖의 상류 오류는 셸을 열되 '매니저 정보를 지금 불러오지 못했어요' 안내를 붙인다(`web/components/AgentOwnerShell.tsx:113-118`). 즉 셸의 열림 여부는 `GET /v1/manager/conversations` 의 응답 하나로 정해진다(코드 확인).

### 2.2 화면별 표

| 화면 경로 | 파일 | 호출하는 엔드포인트(BFF → 백엔드) | 보여 주는 상태와 동작 | 근거 수준 |
|---|---|---|---|---|
| `/today` 의 진입 버튼 | `web/app/today/page.tsx:35-38` | 서버에서 GET `/v1/manager/conversations?limit=1` (`web/lib/manager-server.ts:89-92`) | 셸이 장애 없이 열리는 점주 역할에게만 '매니저에게 일 맡기기' 링크를 보인다(`web/lib/agent-entry-routing.ts:56-63`) | 코드 확인 |
| `/manager` (매니저 대화) | `web/app/manager/page.tsx:22-47` | 서버: GET `/v1/manager/conversations?limit=100` (`manager-server.ts:81-83`). 클라이언트: GET·POST `/api/manager/conversations`, GET `/api/manager/conversations/{id}`, GET·POST `/api/manager/conversations/{id}/messages`, GET `/api/manager/intents?message_id=`, POST `/api/manager/intents/confirm`, POST `/api/manager/intents/dismiss` (`web/components/ManagerConversationSurface.tsx:86`, `:103`, `:215`, `:240`, `:321`, `:340`, `:383`) | 아래 2.3 에 정리한다 | 코드 확인 |
| 셸 공통(세 목적지) | `web/components/AgentOwnerShell.tsx:45-143` | 서버: GET `/v1/manager/briefings/today` (`AgentOwnerShell.tsx:130-133`, `manager-server.ts:29-52`) | 목적지 3개 '매니저'·'맡긴 일'·'우리 가게'(`agent-entry-routing.ts:90-94`), 역할·매장 범위 문구, 매장 전환기, 브리핑 긴급 항목 배너(`AgentOwnerShell.tsx:109`), 장애 안내 | 코드 확인 |
| `/manager/work` (맡긴 일) | `web/app/manager/work/page.tsx:22-67` | 서버: GET `/v1/manager/cases?storeId=&limit=50` (`manager-server.ts:95-97`) | 업무 제목, lifecycle 한국어 라벨, 마지막 변경 시각, 상세 링크 `/cases/{id}?from=work` (`web/lib/manager-work-view.ts:144-153`). 목록 플래그가 닫혀 있으면 장애가 아니라 안내 문구를 보인다(`manager-work-view.ts:156-177`). '계속 살피기' 칸은 고정 문구 '계속 살피는 업무는 아직 맡길 수 없어요.'만 보인다(`work/page.tsx:61-64`) | 코드 확인 |
| `/manager/context` (우리 가게) | `web/app/manager/context/page.tsx:21-54` | 셸 판정용 조회만 한다 | 선택 매장 문구와 '매장 화면'·'자동 처리 권한' 링크. 정정 기능은 '준비 중'이라고만 적는다(`context/page.tsx:39-50`) | 코드 확인 |
| `/cases/[caseId]` (업무 상세) | `web/app/cases/[caseId]/page.tsx:33-79`, `web/components/ManagerCaseDetailSurface.tsx:230-658` | 서버: GET `/v1/manager/cases/{id}` 와 `/events` (`manager-server.ts:54-78`). 클라이언트: POST `/api/manager/cases/{id}/{command}` (`ManagerCaseDetailSurface.tsx:361-368`), POST `/api/stores/select` (`:290-294`) | 상태·실행·완료 근거·다음 확인(`:444-449`), 목표와 상태 이유·기한·판단 대기(`:454-497`), 계획·확정 사실·근거·사람 확인·외부 수신 확인(`:498-516`), 변경 이력(`:517-533`), `available_actions` 로 거른 8개 명령 폼(`:241-246`, `:536-646`), 제한(`:648-653`). F03 업무에 공백 근무 참조가 하나 있으면 '직원 근무 요청 검토' 버튼을 보인다(`:233-235`, `:431-435`) | 코드 확인 |
| `/notifications/approvals` (승인함) | `web/app/notifications/approvals/page.tsx`, `web/components/ApprovalQueue.tsx` | GET·POST `/api/approvals` (`ApprovalQueue.tsx:160`, `:198`) → `/v1/approvals` | 매니저 직원 연락 건은 '직원 연락 요청 검토' 행으로 보이고(`web/lib/approval-queue.ts:109`), 개별 검토 카드 `DecisionReviewCard` 로 연다(`ApprovalQueue.tsx:605`). 검토 기한이 지나거나 원본을 해석하지 못하면 승인을 막는다(`approval-queue.ts:153-154`) | 코드 확인 |
| `/work/vacancies/[vacancyId]` (직원 응답) | `web/app/work/vacancies/[vacancyId]/page.tsx:13-25`, `web/components/StaffAvailabilityReply.tsx` | GET `/api/vacancies/{id}/me`, POST `/api/vacancies/{id}/{responses\|withdrawals\|objections}/me` (`StaffAvailabilityReply.tsx:25`, `:70`) | 승인된 매니저 문의 본문과 게시 시각(`StaffAvailabilityReply.tsx:142-145`, 백엔드 `contact_messages` `src/infrastructure/api/schedules.py:517`, `:4433-4443`), 응답·철회·이의 버튼 | 코드 확인 |
| `/ops/schedule/vacancies/[vacancyId]` (점주 근무 요청 검토) | `web/app/ops/schedule/vacancies/[vacancyId]/page.tsx:18-38` | GET `/api/vacancies/{id}/coordination` (`web/components/VacancyCoordination.tsx:9`), 공정성 검토 | 직원 응답 현황과 공정성 검토. 직원 연락 준비(`contact-preparations`)를 부르는 버튼은 없다(아래 4절) | 코드 확인 |
| `/work/schedule` (직원 근무표 확인) | `web/app/work/schedule/page.tsx`, `web/components/ScheduleParticipantAcknowledgement.tsx` | GET `/api/schedules/confirmations/me`, POST `/api/schedules/confirmations/{id}/acknowledgements/me` (`ScheduleParticipantAcknowledgement.tsx:34`, `:58`) | 확정 근무표와 직원 확인 버튼 | 코드 확인 |
| `/ops/schedule` (점주 근무표) | `web/app/ops/schedule/page.tsx`, `web/components/ScheduleApprovalRequest.tsx` | POST `/api/schedules/drafts/{id}/approval-request` (`ScheduleApprovalRequest.tsx:35`) | 근무표 초안의 확정 승인 요청 | 코드 확인 |

### 2.3 매니저 대화 화면(`ManagerConversationSurface`)이 보여 주는 상태

| 구분 | 사용자에게 보이는 상태·문구 | 근거 |
|---|---|---|
| 시작 전 | 매장 미선택이면 '매장을 먼저 선택해 주세요'. 대화가 없으면 '대화 시작하기' 버튼. 선택 매장을 포함하는 첫 대화를 자동으로 고른다 | `ManagerConversationSurface.tsx:141-144`, `:425-473` |
| 서버 접수 전 메시지(화면 상태) | '보내는 중이에요.' / '접수 여부를 아직 확인하지 못했어요.' / '아직 접수되지 않았어요.' 와 재확인·다시 보내기 버튼 | `web/lib/manager-conversation-view.ts:226-230`, `ManagerConversationSurface.tsx:504-508` |
| 서버 접수 후 메시지 | `pending`·`processing`·`completed`·`failed` 를 각각 '메시지가 접수됐어요.'·'메시지를 확인하고 있어요.'·'메시지 처리가 끝났어요.'·'메시지를 처리하지 못했어요.'로 표시 | `web/lib/manager-conversation-contract.ts:99-104` |
| 처리 지연 | 대기 메시지가 있고 서버가 `processing_delayed=true` 를 주면 안내 1개를 더한다 | `manager-conversation-view.ts:58-65`, `ManagerConversationSurface.tsx:482-486` |
| 자동 확인 | 3초 간격으로 최대 60회 다시 읽고, 넘으면 '자동 확인을 멈췄어요'와 수동 재확인 버튼 | `ManagerConversationSurface.tsx:47-48`, `:195-209`, `:530-537` |
| 검토 카드 진입 | 매니저 답변 행에 '맡길 내용 확인하기' 버튼. 답변과 원 사용자 메시지는 `result_message_id` 로 연결한다 | `manager-conversation-view.ts:259-278`, `ManagerConversationSurface.tsx:509-517` |
| 검토 카드 내용 | 종류(질문·이번 업무·계속 살피기·변경·중단), 요약, 매장, 영업일, 완료 기준 문장, 기한 또는 반복 조건(살피기 시작·종료·확인 주기·놓친 회차 처리), 확인 대상 수, 확인 기한 | `manager-conversation-view.ts:132-138`, `:163-181`, `ManagerConversationSurface.tsx:653-737` |
| 검토 카드 동작 | 종류별 접수 버튼('이 업무 맡기기'·'계속 살피도록 맡기기'·'이 변경 맡기기'·'중단 맡기기'), '접수하지 않기', '이 항목 빼고 고쳐서 다시 말하기'. 질문은 접수 버튼이 없고, 모호성 코드가 있으면 접수 버튼 대신 '내용을 고쳐 다시 보내 주세요' | `manager-conversation-view.ts:306-311`, `ManagerConversationSurface.tsx:570-644` |
| 접수 결과 | '업무가 접수됐어요.' + Case 가 있으면 '업무 보기' 링크(`/cases/{id}`). '내용이 바뀌어 다시 확인이 필요해요.', '이 요청은 아직 맡길 수 없어요.', '접수하지 않기로 했어요.' | `manager-conversation-view.ts:295-303`, `manager-conversation-contract.ts:144-167`, `ManagerConversationSurface.tsx:585-605` |
| 새로고침 뒤 복원 | 서버 `accepted_outcomes` 중 현재 초안 버전과 같고 Case 가 정확히 1개인 접수만 복원한다 | `manager-conversation-view.ts:30-52` |
| 오류 문구 | 상태 번호와 오류 코드를 11개 종류로 접어 고정 문구로 보인다. 서버의 `detail`·내부 ID 는 문구에 넣지 않는다 | `manager-conversation-view.ts:1-5`, `:67-129` |
| 이탈 경고 | 미전송 초안이나 접수 미확인 메시지가 있으면 화면 이동·매장 전환 전에 묻는다 | `ManagerConversationSurface.tsx:117-132`, `:277-297` |

## 3. 시험 범위

시험 개수는 각 파일에서 줄 머리의 `it(`·`test(` 를 센 값이다. `it.each` 처럼 한 줄이 여러 경우로 펼쳐지는 시험은 1개로 셌으므로, 실제 실행 수와 다를 수 있다. 이번 조사는 시험을 실행하지 않았다.

### 3.1 Playwright

| spec | 구성 | 다루는 흐름 | 비고 |
|---|---|---|---|
| `e2e/tests/agent-manager-shell.spec.ts` (테스트 5개, 셋은 경로 반복) | 기본 `playwright.config.ts`, mock 서버 | 셸이 닫힌 상태에서 `/manager*` 가 오늘 화면으로 안내되는지, 오늘 화면이 닫힌 매니저 링크를 숨기는지, 직원이 직원 화면으로 가는지 | 열린 셸은 다루지 않는다고 파일이 직접 적는다(`agent-manager-shell.spec.ts:3-9`) |
| `e2e/manager/tests/agent-conversation.spec.ts` (3개) | `playwright.manager.config.ts`, 실 API·실 DB, 모델 고정 응답 | 목적지 이동 뒤 같은 대화 복원, Enter 줄바꿈과 버튼 전송, 320px 가로 넘침 | `:8`, `:29`, `:44` |
| `e2e/manager/tests/agent-intake.spec.ts` (2개) | 같음 | '접수하지 않기'와 새로고침 뒤 서버 복원, '이 업무 맡기기' 뒤 '업무가 접수됐어요.'와 `/cases/` 링크 | `:13-46`. 반복 책임 접수는 다루지 않는다 |
| `e2e/manager/tests/agent-work-controls.spec.ts` (3개) | 같음, 업무는 Python 고정 데이터로 직접 만든다(`e2e/manager/fixtures/work_controls.py:56`) | '맡긴 일' → 상세 → 중지 요청과 완료 확인, `resume-monitoring` 뒤 다음 확인 예정·지연 표시, 다른 탭 충돌 뒤 `takeover` | `:17-68`. 대화로 접수한 업무가 아니라 시드 업무다 |
| `e2e/manager/tests/agent-margin-reobserve.spec.ts` (2개) | 같음 | 마진 화면에서 원가를 저장하면 닫힌 업무를 같은 Case 로 다시 관찰, 판매량 충돌 시 부분 성공 표시 | `:63`, `:125` |

`playwright.manager.config.ts` 는 CI 에서 돌지 않고 모델이 고정 응답이라고 적는다(`playwright.manager.config.ts:37`). 실행에는 전용 DB `storeos_dev_plan68_e2e` 와 환경 변수 3개가 필요하다(`:29`, `:31`). 따라서 열린 매니저 셸의 브라우저 시험은 모두 수동 실행 대상이다(코드 확인). 직원 연락 승인, 직원 응답, 반복 책임 검토·접수를 매니저 흐름으로 묶은 Playwright spec 은 찾지 못했다(`e2e/manager` 와 `e2e/tests` 를 `staff-contact-message|contact-preparations|계속 살피도록|DecisionReviewCard|recurring` 로 검색해 일치 0건, 별도 문구 일치 1건은 `e2e/tests/capability-flows.spec.ts:13` 의 안내 문구 확인이다).

### 3.2 vitest (웹)

| 영역 | 파일과 대략의 시험 수 | 고정하는 내용 |
|---|---|---|
| 셸·진입 | `web/components/AgentOwnerShell.test.tsx`(7), `web/lib/agent-entry-routing.test.ts`(10) | 셸 열림 판정, 목적지 3개, 역할별 이동 |
| 대화 화면 | `ManagerConversationSurface.test.tsx`(16), `.dismiss`(6), `.recurring`(2), `.restore`(3), `.review`(3) | 전송·재확인·폴링, 접수하지 않음, 반복 조건 표시, 새로고침 뒤 접수 복원, 검토 카드 사실 표시 |
| 대화 계약·BFF | `web/lib/manager-conversation-contract.test.ts`(12), `manager-conversation-view.test.ts`(11), `manager-conversation-bff.test.ts`(10), `web/app/api/manager/conversations/conversation-routes.test.ts`(10) | 서버 응답 → 화면 상태 투영, BFF 요청 모양·멱등 키 이동·오류 코드 허용목록 |
| 업무 목록·상세 | `manager-work-view.test.ts`(6), `manager-work-state.test.ts`(3), `ManagerCaseDetailSurface.test.ts`(4), `.goal.test.tsx`(3), `ManagerCaseVacancyReview.test.tsx`(2), `manager-types.test.ts`(3) | 목록 행, 중지 진행 라벨, 목표 문구, 공백 근무 검토 이동 |
| 업무 명령 BFF | `web/lib/manager-bff.test.ts`(31), `web/app/api/manager/cases/[caseId]/[command]/route.test.ts`(3), `manager-catchall-routes.test.ts`(15) | 명령 본문 검증, 경로 주입 방어 |
| 브리핑 | `web/app/api/manager/briefing/route.test.ts`(2), `web/test-support/manager-briefing.pg.integration.test.ts`(1), `manager-degraded.pg.integration.test.ts`(4) | 브리핑 프록시와 실제 PG 연동 |
| 직원 연락 승인 | `ApprovalQueue.contact.test.tsx`(11), `DecisionReviewCard.test.tsx`(6), `.time.test.tsx`(2), `web/lib/approval-queue-contact.test.ts`(2), `manager-contact-review.test.ts`(1), `.time.test.ts`(3) | 개별 결정 강제, 409 뒤 재검토, 기한 만료 차단 |
| 직원 응답·근무 | `StaffAvailabilityReply.test.tsx`(12, `:300` 에 승인된 APP 본문 표시 시험), `web/app/api/vacancies/[[...operation]]/route.test.ts`(19, `contact-preparations` 프록시 `:223-237` 포함), `ScheduleParticipantAcknowledgement.context.test.tsx`(2) | 응답·철회·이의, 문의 본문 표시, 근무표 확인 |

### 3.3 백엔드 API 시험(참고)

질문 범위는 Playwright·vitest 이지만, 외부 계약을 고정하는 백엔드 시험도 함께 적는다. 단위: `test/unit/api/test_manager_conversations_api.py`, `test_manager_conversation_routes.py`, `test_manager_intents_api.py`, `test_manager_intent_families_api.py`, `test_manager_api.py`, `test_manager_contracts.py`, `test_manager_work_detail_contract.py`, `test_plan40_feature_flags.py`, `test_openapi_types_generation.py`. PG 통합: `test/integration/test_manager_conversations_api_pg.py`, `test_manager_intents_api_pg.py`, `test_manager_intents_api_replay_pg.py`, `test_manager_case_api_pg.py`, `test_manager_contact_preparation_api_pg.py`. 화면 라벨과 백엔드 enum 의 일치는 `test/harness/test_contract_enum_label_parity.py` 와 `test/unit/domain/test_manager_conversation_label_parity.py` 가 확인한다(`web/lib/manager-conversation-view.ts:131`, `:141-142` 의 주석이 이 두 파일을 가리킨다). 플래그 시험 `test_plan40_feature_flags.py:37-38` 은 `reassign-requests` 만 확인하고 `revise-plan`·`resume-monitoring` 의 플래그는 확인하지 않는다(코드 확인).

## 4. 사용자 흐름별 구현 수준

판정 기준은 다음과 같다. 'UI+API 구현'은 사용자가 웹 화면에서 시작해 백엔드 API 를 거쳐 결과를 화면에서 확인할 수 있다는 뜻이다. 'API 만'은 백엔드 경로는 있지만 그 경로를 부르는 웹 화면이 없다는 뜻이다. '백엔드 내부만'은 HTTP 경로 없이 작업자(tick)·저장소·마이그레이션 안에서만 동작한다는 뜻이다. 모든 판정은 개발·검증 환경 기준이다. 운영에서는 0절 1번 때문에 매니저 메시지 처리가 열리지 않는다.

### 4.1 흐름별 판정 표

| 흐름 | 판정 | 근거(코드 확인) | 한계와 주의 |
|---|---|---|---|
| 대화 메시지 전송 | **UI+API 구현** | API `manager_conversations.py:304-333`, 화면 `ManagerConversationSurface.tsx:236-306`, Playwright `e2e/manager/tests/agent-conversation.spec.ts:8-43` | 메시지 접수는 처리 작업자 구성이 확인될 때만 열린다(`manager_conversations.py:225-232`). 그 확인은 mgr01 개발 허가와 `MANAGER_MESSAGE_PROCESSING_ENABLED`·`MANAGER_INTENTS_ENABLED`·`MANAGER_DECISIONS_ENABLED` 와 설정 8개를 요구한다(`src/infrastructure/composition/parts.py:917-946`). 운영에서는 개발 허가가 비어 있거나 기동이 실패하므로 이 경로는 항상 503 이다(`parts.py:907-913`, 추정이 아니라 두 함수의 조합으로 확인). 매니저 답변은 API 가 아니라 tick 작업자가 만들고, 브라우저 시험의 모델은 고정 응답이다(`playwright.manager.config.ts:37`) |
| 해석 결과 검토(목록·표시·접수하지 않음) | **UI+API 구현** | API `manager_intents.py:426-461`, 화면 `ManagerConversationSurface.tsx:308-333`, `:378-423`, `:679-740`, Playwright `agent-intake.spec.ts:13-32`, vitest `.review`·`.dismiss` | '이 항목 빼고 고쳐서 다시 말하기'는 정정 API 가 아니라 '접수하지 않음' 뒤 입력창에 요약을 옮기는 동작이다(`ManagerConversationSurface.tsx:374-377`, `:419-422`) |
| 해석 결과 정정(정정 입력·후보 선택) | **API 만** | API `manager_intents.py:471-576`. 웹 BFF 는 `intents`·`confirm`·`dismiss` 3개뿐이다(`web/app/api/manager/intents/**`) | 응답 DTO 가 스스로 '실행 승인·업무 접수가 아니다'를 상수로 적는다(`manager_intents.py:257-259`, `:270-271`) |
| 일회 업무 접수 | **UI+API 구현** | API `manager_intents.py:578-593`, 접수 규칙 `src/infrastructure/persistence/manager_intent_acceptance_repository.py:768-830`, 화면 `ManagerConversationSurface.tsx:335-372`, `:585-605`, Playwright `agent-intake.spec.ts:34-46`, vitest `.restore` | 업무로 접수되는 종류는 `task` 하나다(`manager_intent_acceptance_repository.py:794-795`). 접수 전에 파이프라인이 초기 계획 결정을 이미 발행해 두어야 하고, 없으면 409 다(`:799-808`). 완료 기준 문장은 마진·근무 배치·지원사업 판단 결과 3종만 설명한다(`web/lib/manager-conversation-view.ts:144-148`) |
| 반복 책임 검토 | **UI+API 구현** | DTO `schedule` 필드 `manager_intents.py:144-149`, `:163`, `:311-313`, 화면 `ManagerConversationSurface.tsx:653-677`, vitest `ManagerConversationSurface.recurring.test.tsx:110`, `:132` | Playwright 시험은 없다(3.1 절) |
| 반복 책임 접수 | **UI+API 구현(접수 직후 표시까지)** | 접수는 `MANAGER_RESPONSIBILITIES_ENABLED` 가 켜진 경우에만 된다(`manager_intent_acceptance_repository.py:791-795`, `:498-511`, `parts.py:1192`). 결과는 Case 없이 `responsibility_ids` 만 담는다(`manager_intents.py:341-344`, `src/domain/entities/manager_recurring_acceptance.py:29-40`) | 화면은 접수 직후 '업무가 접수됐어요.'를 보이지만 링크가 없다(`manager-conversation-contract.ts:152-164`, `ManagerConversationSurface.tsx:593`). 새로고침 뒤 복원은 Case 가 정확히 1개인 결과만 받으므로 반복 책임 접수는 복원되지 않고 접수 버튼이 다시 보인다(`manager-conversation-view.ts:46-47`, 추정: 시험 없음). '맡긴 일' 화면은 같은 기능을 '아직 맡길 수 없어요'라고 적는다(`web/app/manager/work/page.tsx:61-64`). Playwright 시험은 없다 |
| 업무 목록·상세 | **UI+API 구현** | 목록 `manager.py:2098`, `web/app/manager/work/page.tsx:22-67`. 상세 `manager.py:2211`, `:2218`, `web/app/cases/[caseId]/page.tsx:33-79`. Playwright `agent-work-controls.spec.ts:17-32` | 목록 API 는 capability 를 거르지 않는다(`manager.py:1171-1179`, 호출 `manager-server.ts:95-97`). 따라서 '맡긴 일'에는 매니저 대화로 맡기지 않은 기존 F01~F10 업무도 섞여 보일 수 있다(코드 확인, 실제 섞임은 데이터에 달려 있다). 반복 책임은 목록에 나오지 않는다 |
| 업무 중지·인계 | **UI+API 구현(Case 단위)** | `stop` `manager.py:2323`, `takeover` `:2332`, `resume-monitoring` `:2311`, 화면 폼 `ManagerCaseDetailSurface.tsx:536-646`, 중지 진행 라벨 `web/lib/manager-work-state.ts:181-204`, Playwright `agent-work-controls.spec.ts:17-68` | 기존 PLAN_40 업무 폼을 그대로 쓴다. 따라서 일부 명령은 `attestation:`·`plan:`·`monitoring:` 형식의 참조 문자열을 사람이 직접 입력해야 한다(`ManagerCaseDetailSurface.tsx:598-633`). 반복 책임 단위의 중지는 없다 |
| 직원 연락 준비 | **API 만** | POST `/v1/vacancies/{id}/contact-preparations` (`schedules.py:4924-4937`), 본문은 `case_id`·수신자·문구·기간을 사람이 정한다(`schedules.py:825-833`). BFF 는 있다(`web/app/api/vacancies/[[...operation]]/route.ts:51-58`) | 이 BFF 를 부르는 웹 컴포넌트가 없다(`contact-preparation` 검색 결과가 라우트·라우트 시험·BFF 형식 정의뿐이다). 준비본을 만드는 다른 호출자도 없다(`contact_preparations.prepare` 호출은 `schedules.py:3361` 하나). 매니저 런타임이 준비본을 스스로 만드는 경로도 찾지 못했다. 인계 문서도 '시험이 문의 준비본을 직접 API 로 만든다'고 적는다(`docs/release/plan68/HANDOFF_next_agent_20261007.md:39`) |
| 직원 연락 승인 | **UI+API 구현** | API `main.py:573`, `:594`, 준비본 재검증 `product_approvals.py:309-358`, `:424-436`. 화면 `ApprovalQueue.tsx:605`, `DecisionReviewCard.tsx:30-70`, 파서 `web/lib/manager-contact-review.ts:40-78`. vitest 3.2 절 | 승인 뒤 직원 앱 게시는 outbox 작업자가 한다(`src/infrastructure/outbox/manager_contact_app.py:31-140`, 백엔드 내부). 준비 단계가 'API 만'이므로 화면만으로 이 흐름을 시작할 수 없다. 이 흐름의 Playwright spec 은 레포에 없다 |
| 직원 응답 | **UI+API 구현(직원 쪽)** | 화면 `StaffAvailabilityReply.tsx:25`, `:70`, `:142-145`, API `schedules.py:4817-4863`, 매니저 원천 기록 `schedules.py:2775-2793` | 응답을 받은 매니저가 업무를 다시 판단하는 부분은 **백엔드 내부만**이다. 원천 이벤트 소비자는 `MANAGER_SOURCE_EVENTS_ENABLED` 와 재확인 단계가 있어야 조립되고(`src/infrastructure/composition/runtime.py:1103`, `:1496`), 대상 판정은 `0168_manager_staff_reply_targets.sql:1-25` 의 SQL 함수다. 점주 화면에는 업무 상세의 '새 자료로 다시 판단할 준비를 하고 있습니다' 한 줄만 나온다(`ManagerCaseDetailSurface.tsx:495`) |
| 근무표 확정·확인 | **UI+API 구현(매니저 흐름과 연결 없음)** | 확정 요청 `schedules.py:4747-4760`, 화면 `ScheduleApprovalRequest.tsx:35`. 직원 확인 `schedules.py:4668`, `:4690`, 화면 `ScheduleParticipantAcknowledgement.tsx:34`, `:58` | 기존 F03 근무표 기능이다. 매니저 도구는 근무표 문맥을 읽기만 한다(`src/infrastructure/kernel/policy_hook.py:302`). 매니저 대화에서 근무표 확정을 시작하는 경로는 찾지 못했다 |
| 반복 책임 조회·중지 | **없음** | `src/infrastructure/api` 에 책임(responsibility)을 조회하거나 중지하는 라우트가 없다(검색 결과가 import 줄뿐이다). 화면은 고정 문구뿐이다(`web/app/manager/work/page.tsx:61-64`) | 회차 실행은 **백엔드 내부만** 있다. `MANAGER_RESPONSIBILITIES_ENABLED` 와 재확인 단계가 있어야 회차 소비자가 조립된다(`runtime.py:1100-1102`, `:1229-1260`, `:1438-1471`). 작업 트리의 미커밋 변경이 회차 head 를 수정하는 중이다 |

### 4.2 끝까지 이어지는 흐름

화면에서 시작해 화면에서 결과를 확인할 수 있는 흐름은 다음 하나다. 먼저 점주가 `/manager` 에서 메시지를 보내고, 다음으로 tick 작업자가 답변과 초안을 만들면 '맡길 내용 확인하기'로 검토 카드를 연다. 그다음 '이 업무 맡기기'로 Case 를 만들고 '업무 보기'로 `/cases/{id}` 에 들어가며, 마지막으로 그 화면에서 중지·인계·모니터링 재개를 한다. 이 흐름은 Playwright 3개 파일이 나누어 확인한다. 다만 접수 시험과 제어 시험은 서로 다른 Case 를 쓴다. 접수 시험은 대화로 만든 Case 를 쓰고, 제어 시험은 Python 고정 데이터로 만든 Case 를 쓴다(`e2e/manager/fixtures/work_controls.py:56`). 따라서 '대화로 접수한 같은 업무를 중지까지 이어서' 확인하는 시험은 없다(코드 확인).

반면 직원 연락 흐름(준비 → 승인 → 직원 앱 게시 → 직원 응답 → 매니저 재판단)은 첫 단계가 화면에 없고, 마지막 단계가 백엔드 내부에만 있다. 반복 책임 흐름(검토 → 접수 → 회차 실행 → 조회·중지)은 접수까지만 화면에 있고 이후는 없다.

### 4.3 추가로 확인한 불일치

- 검토 카드는 `change`·`stop` 종류에 '이 변경 맡기기'·'중단 맡기기' 버튼을 보인다(`manager-conversation-view.ts:306-311`). 반면 백엔드는 이 두 종류를 항상 `unsupported` 로 돌려준다(`manager_intent_acceptance_repository.py:794-795`, `:498-511`). 따라서 사용자는 누를 수 있지만 언제나 '이 요청은 아직 맡길 수 없어요.'를 받는다(코드 확인).
- `revise-plan`·`resume-monitoring` 쓰기 명령이 읽기 플래그로 열린다(1.3 절 주 1).
- '맡긴 일'의 '계속 살피기' 문구와 대화 화면의 '계속 살피도록 맡기기' 버튼이 서로 다른 사실을 말한다(4.1 표의 반복 책임 접수 행).

## 5. DTO 에 새어 나온 내부 세부와 사용자 의미의 구분

### 5.1 판단 기준

'사용자 의미'는 화면 문구·버튼·링크로 사용자에게 보이거나, 사용자가 본 내용과 실제 처리를 묶는 약속이다. 재설계 뒤에도 같은 뜻을 유지해야 한다. '내부 세부'는 단계 파이프라인의 실행 단위·저장 구조·해시 계산 방식을 그대로 드러낸 값이다. 이름과 계산은 바꿔도 된다. 다만 웹이 실행 시점 형태 검사(guard)로 그 값을 **필수**로 요구하는 경우가 있다. 이런 값은 화면에 보이지 않더라도, 웹 검사를 함께 고치지 않으면 화면 전체가 '불러오지 못했습니다'로 바뀐다. 아래 표의 '웹 결합' 열이 그 경우를 표시한다.

### 5.2 보존해야 할 사용자 의미

| 의미 | 현재 담는 필드 | 화면 표현 | 근거 |
|---|---|---|---|
| 메시지 '접수'와 '처리'와 '업무 접수'는 서로 다른 사건이다 | `ManagerMessageAcceptedDTO.processing.status`(4단계), `IntentCommandDTO.outcomes` | 메시지 상태 4문구와 '업무가 접수됐어요.'를 따로 보인다 | `manager-conversation-contract.ts:99-104`, `:124`, `web/app/manager/page.tsx:13-14`, `manager_intents.py:1` |
| 처리가 늦어지는 것은 메시지 실패가 아니라 작업자 상태다 | `ManagerConversationMessagePageDTO.processing_delayed` | 메시지 행은 그대로 두고 안내 1개만 더한다 | `manager_conversations.py:145-147`, `manager-conversation-view.ts:54-59` |
| 사람이 본 그 내용만 접수된다(검토 결속) | `preview_hash`, `draft_version`·`expected_version`, `resolved_target_refs` | 다른 변경이 먼저 반영되면 409 → '최신 내용을 확인한 뒤 다시 시도' | `manager_intents.py:85-99`, `manager_intent_acceptance_repository.py:778-787`, `manager-conversation-view.ts:90` |
| 같은 요청의 재시도는 같은 결과로 수렴한다 | `Idempotency-Key`, `client_message_id`, 대화 `version` | 응답 유실 시 같은 ID·키·최초 버전으로 '접수 여부 다시 확인하기' | `manager-conversation-view.ts:183-207`, `ManagerConversationSurface.tsx:261-274` |
| 초안의 업무 사실 | `kind`, `work_summary`, `store_id`, `business_date`, `due_at`, `expires_at`, `schedule`, `completion_contract`, `ambiguity_codes` 유무 | 검토 카드의 종류·요약·매장·영업일·기한·확인 기한·반복 조건·완료 기준·접수 가능 여부 | `ManagerConversationSurface.tsx:705-737`, `:606-614` |
| 검토 결과의 3가지 상태 | `review_state`(open·dismissed), `status`(accepted·needs_review·unsupported), `reason_code=intent_dismissed` | '접수하지 않기로 했어요.', '다시 확인이 필요해요', '아직 맡길 수 없어요' | `manager-conversation-view.ts:295-303` |
| 접수가 만든 업무로 가는 길 | `case_ids`, `responsibility_ids` | '업무 보기' 링크 | `ManagerConversationSurface.tsx:593-603` |
| 업무 상태 | `lifecycle`(10종), `execution_status`(15종), `completion_status`, `status_basis` | '진행 중'·'관찰 중'·'사람이 처리해야 함' 등 한국어 라벨 | `web/lib/case-labels.ts:25-77`, `:195-199` |
| 다음 확인은 원장에 등록된 약속일 때만 '예정'이다 | `next_check_display`(8종), `execution_next_check_at` | '다시 확인 예정', '처리 지연', '등록되지 않았어요' 등 | `src/domain/services/manager_next_check_display.py:14-22`, `case-labels.ts:159-168`, `ManagerCaseDetailSurface.tsx:211-228` |
| 중지는 요청과 확인이 다르고, 이미 보낸 것은 되돌릴 수 없다 | `stop_progress.state`(4종), `stop_progress.delivery`(5종) | '중단 요청됨 · 현재 단계 후 중단', '자동 처리 중단 확인', '이미 발송된 작업은 되돌릴 수 없습니다' | `manager-work-state.ts:181-204` |
| 사람의 판단을 기다린다 | `waiting_for`(종류·문구·역할·기한·만료) | '판단 대기' 줄 | `ManagerCaseDetailSurface.tsx:478-488` |
| 새 자료로 다시 판단하는 중이다 | `reassessment_pending` | 안내 한 줄 | `ManagerCaseDetailSurface.tsx:495` |
| 지금 허용된 사람의 행동 | `available_actions` | 명령 폼의 선택지 | `ManagerCaseDetailSurface.tsx:241-246` |
| 직원 연락 검토 사실 | `contact.purpose`, 수신자 수, `channel`, `window_start`·`window_end`, `initial_count`·`followup_count`·`followup_at`, `sender.kind`, `message`, `review_expires_at` | 승인 카드의 목적·수신자·기간·횟수 한도·후속 시각·발신 주체·본문·검토 기한 | `DecisionReviewCard.tsx:39-62` |
| 직원이 받는 문의 | `contact_messages`(게시된 본문·시각·발신 표시) | 직원 응답 화면의 문의 카드 | `StaffAvailabilityReply.tsx:142-145` |

### 5.3 바꿔도 되는 내부 세부

| 필드 | 성격 | 화면 사용 | 웹 결합 | 근거 |
|---|---|---|---|---|
| `IntentOutcomeDTO.snapshot_id`, `acceptance_decision_id`, `command_receipt_id` | 접수 시점의 snapshot·결정·명령 영수증 ID. DTO 주석이 '현재 선택된 결정 head 가 아니다'라고 적는다 | 표시하지 않는다 | **필수.** 새로고침 복원은 세 값이 모두 비어 있지 않아야 접수 결과를 이어받는다. 하나라도 빠지면 복원되지 않는다 | `manager_intents.py:182-194`, `manager-conversation-view.ts:40-47` |
| `IntentDraftDTO.preview_hash` | 초안 payload 전체의 SHA-256 | 표시하지 않고 그대로 되돌려 보낸다 | 형식 고정(`^[0-9a-f]{64}$`). 의미(검토 결속)는 5.2 에서 보존하고 계산 방식은 바꿔도 된다 | `manager_intent.py:168-171`, `manager_intents.py:89` |
| `draft_version` 과 `expected_version` 의 이중 값 | 같은 초안 버전을 두 번 보낸다 | 웹이 같은 값을 두 칸에 넣는다 | BFF 가 두 칸을 요구한다 | `ManagerConversationSurface.tsx:344-345`, `:385-386` |
| `conversation_id`, `source_message_id` (초안) | 저장 위치 | 쓰지 않는다(`source_message_id` 웹 사용 0건) | 없음 | 웹 검색 결과 |
| `processing.result_message_id` | 사용자 메시지와 답변 메시지의 연결 | 답변 행에 검토 버튼을 붙이는 데 쓴다 | 연결 의미는 필요하다. 형식은 바꿔도 된다 | `manager-conversation-view.ts:259-278` |
| `processing.error_code` | 파이프라인 오류 코드 | 문구에 넣지 않는다 | 없음 | `manager-conversation-view.ts:4` |
| `completion_contract` 원본(`required_facts: ["result:margin_assessment"]`, `human_attestation_required`) | 업무 근거 계약의 내부 표기 | 아는 키 3종만 문장으로 바꾸고, 모르는 키가 있으면 '확인하지 못했어요' | 키 이름이 바뀌면 문장이 사라진다. 라벨 일치 시험이 백엔드와 묶는다 | `manager-conversation-view.ts:144-181`, `test/unit/domain/test_manager_conversation_label_parity.py` |
| `target_refs`, `ambiguity_codes`, `feature_id` (초안) | 파이프라인이 해석한 대상 참조와 모호성 코드 | 대상은 개수만, 모호성은 유무만 쓴다 | `target_refs` 는 접수 때 `resolved_target_refs` 로 되돌려 보낸다 | `ManagerConversationSurface.tsx:347`, `:607`, `:723` |
| 정정·계열 DTO 전체(`family_id`, `logical_version`, `head_intent_id`, `head_preview_hash`, `family_preview_hash`, `reservation_id`, `adoption_id`) | 정정 파이프라인 단계 | 웹에서 쓰지 않는다 | 없음(BFF 없음) | `manager_intents.py:235-279` |
| `ManagerCaseSummaryDTO.primary_capability_id`(`mgr01`) | 런타임 식별자 | 숨긴다 | **필수**(문자열이어야 한다) | `ManagerCaseDetailSurface.tsx:389`, `web/lib/manager-types.ts:200` |
| `CaseDetailDTO.goal` 의 `accepted-intent:` 접두사 | 저장 표기 | 접두사면 제목으로 대신 보인다 | 접두사 문자열에 의존한다 | `ManagerCaseDetailSurface.tsx:468-469` |
| `CaseDetailDTO.state_reason` 의 `durable ManagerCase snapshot version N` | 내부 문장 | 걸러서 숨긴다 | 필터 규칙에 의존한다 | `ManagerCaseDetailSurface.tsx:471-474` |
| `CaseDetailDTO.policy_snapshot_summary`, `approvals`, `timeline_cursor`, `forbidden_claims` | 정책 snapshot·승인 원본·커서·금지 주장 | 업무 상세는 네 값을 표시하지 않는다. 같은 이름의 `forbidden_claims` 를 다른 기능 화면이 별도 응답에서 쓴다 | **필수.** 형태 검사가 네 값을 모두 요구한다 | `web/lib/manager-types.ts:212-233` |
| `CaseDetailDTO.plan_steps`, `canonical_facts`, `evidence` 의 `ref` 문자열(`plan:…`, `schedule-vacancy:…`, `attestation:…`) | 저장 참조 | 종류만 한국어로 앞세우고 토큰을 그대로 보인다. `schedule-vacancy:` 는 이동 대상, `attestation:` 은 사람 확인으로 분류한다 | 접두사 규칙에 의존한다 | `ManagerCaseDetailSurface.tsx:147-199`, `:233-240`, `web/lib/vacancy-review.ts:14-18` |
| `CaseDetailDTO.next_check_commitment_id` | 약속 원장 ID | 쓰지 않는다 | 선택 필드 | `web/lib/manager-types.ts:117` |
| `ManagerCaseEventDTO.payload_ref`, `payload_hash`, `actor_ref`, `source_type`, `source_ref`, `runtime_identity_ref`, `policy_snapshot_ref`, `redaction_profile` | 감사 원장 내부 값 | 종류 라벨·시각·행위자 종류·근거 개수만 보인다 | **필수.** 형태 검사가 `payload_hash` 64자 hex 와 나머지 문자열을 요구한다. 새 `event_type` 은 라벨 표에 없으면 원문으로 보인다 | `ManagerCaseDetailSurface.tsx:86-102`, `:517-533`, `web/lib/manager-types.ts:236-250` |
| `manager_contact_preview.manager_binding`(`decision_id`, `decision_version`, `head_version`, `subject_version`, `stop_epoch`, `policy_version`, `policy_hash`, `basis_hash`, `canonical_decision_hash`)와 `private_snapshot_hash` | 결정·head·정책·근거 해시의 결속 | 승인 카드가 '판단 v · 선택 v · 업무 v'를 그대로 보이고, 수신자 UUID 와 발신자 principal ID 도 보인다 | **필수, 정확한 키 집합.** 웹 파서가 키 13개를 정확히 요구하고 `stop_epoch === 0` 이어야 한다. 키가 하나 늘거나 줄면 '검토할 수 없음'으로 바뀌어 승인이 막힌다 | `src/domain/services/manager_contact_preview.py:314-412`, `web/lib/manager-contact-review.ts:41-64`, `DecisionReviewCard.tsx:56`, `:65-66` |
| 승인 목록의 `preview_ref`(`manager-contact:v{1,2}:sha256:<hash>`)와 `manager_contact_semantic_hash` | 준비본 의미 해시 | 표시하지 않는다 | **필수.** 웹이 두 값의 일치를 다시 확인한다 | `product_approvals.py:97-109`, `web/lib/approval-queue.ts:95-119` |
| `VacancyContactPreparationDTO.run_id`, `runtime_linkage_status` | 런타임 연결 상태 | 쓰는 화면이 없다 | 없음 | `schedules.py:856-866` |
| `BriefingItemDTO.primary_capability_id`, `case_version`, `approval_id`, `confidence_basis` | 실행 식별자·버전 | 일부를 라벨로 바꿔 쓴다 | 브리핑 화면 범위라 이번 조사에서 세부를 확인하지 않았다 | `manager_contracts.py:143-175` |

### 5.4 재설계 때 쓸 정리

1. **보존 대상의 중심은 화면 의미와 동시성 약속이다.** 메시지 접수·처리·업무 접수의 분리, 검토 결속(사람이 본 내용만 접수), 멱등 재시도, 업무 상태 라벨, 다음 확인과 중지 진행의 정직한 표시가 여기에 해당한다(5.2). 이 의미들은 PLAN_40 Case 계약과 승인함 계약에서 오며, 자율형 에이전트로 바꿔도 그대로 필요하다(추정: 내부 실행 방식과 무관한 사용자 약속이다).
2. **웹이 내부 세부를 필수로 검사하는 곳 5군데를 함께 고쳐야 한다.** 접수 복원의 ID 3개(`manager-conversation-view.ts:40-47`), Case 상세 형태 검사(`manager-types.ts:212-233`), 이벤트 형태 검사(`manager-types.ts:236-250`), 직원 연락 결속 키 13개(`manager-contact-review.ts:41-64`), 승인 목록 해시 일치(`approval-queue.ts:95-119`)다. 백엔드가 결정 head·snapshot·stop epoch 구조를 바꾸면 이 다섯 곳이 먼저 깨진다(코드 확인).
3. **API 만 있는 표면은 바꿔도 화면 영향이 없다.** 정정·계열 4개 경로, 단건 접수, 재배정 요청 경로가 여기에 해당한다(1.2 절, 1.3 절). 다만 OpenAPI 산출물과 `test_openapi_types_generation.py` 는 함께 갱신해야 한다(1.5 절).
4. **사용자 흐름이 비어 있는 자리는 재설계가 새 계약을 정할 자리다.** 직원 연락 준비의 화면·생산자, 반복 책임 조회·중지, 응답 뒤 매니저 재판단의 점주 표시, `change`·`stop` 종류의 처리가 여기에 해당한다(4절). 이 자리는 현재 외부 계약이 없으므로 보존 의무도 없다.
