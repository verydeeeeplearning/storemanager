# Sionic STORM 플랫폼 역공학

2026-10-25 · 로그인한 웹 콘솔의 REA 관측과 배포 번들 정적 분석 · Store OS 참고 연구

**STORM은 Agent를 노드 기반 workflow(`order-sheet`)로 정의하고, 별도 LLM Agent인 Arbiter가 대화로 그 workflow를 만들고 고치도록 설계한 플랫폼입니다.** Arbiter가 만든 변경은 제안(proposal)으로 보여 주고, 사용자가 적용·취소·되돌리기를 선택합니다. 또한 workflow는 개발 버전과 체크포인트, 배포 버전으로 나누어 관리하고, 실행 과정은 노드 단위 이벤트와 실행 로그로 남깁니다. 이 보고서의 내용은 로그인한 웹 클라이언트가 내려받은 코드와 화면 이동 중 관측한 요청에서 읽은 것입니다. 따라서 서버 내부의 생성 알고리즘, 검색 품질, 모델 구성은 복원하지 않았습니다.

**확인한 범위**

| 구분 | 결과와 한계 |
|---|---|
| 도구·환경 | REA 6.7.0, Windows, Chrome 155.0.8059.86입니다. 평소 프로필과 분리한 임시 프로필로 Chrome을 실행했고, REA는 `127.0.0.1:9222` 디버깅 포트로 연결했습니다. |
| 로그인 | 사용자가 직접 로그인했습니다. 로그인하는 동안에는 아무것도 수집하지 않았습니다. |
| 수행한 동작 | 콘솔 메뉴 6개와 Agent 상세 메뉴 10개를 GET 이동과 사이드바 링크 클릭으로 열었습니다. Agent 목록에서 Agent 1개를 클릭해 상세 화면을 열었습니다. 이후 사용자 요청에 따라 STORM Act에 메시지 1개를 보냈고, Arbiter가 낸 질문에 '지금은 아무것도 하지 않음'으로 답했습니다. 생성·수정·삭제·배포·Test 대화 전송은 하지 않았습니다. |
| 수집 | 콘솔 화면 스크립트 52개, Agent 상세 메뉴별 스크립트 59~68개를 내보냈습니다. 화면 이동 중 API 요청 메타데이터(메서드, 주소, 상태 코드)를 기록했습니다. 응답 본문은 저장하지 않았습니다. |
| 정적 분석 | 번들의 경로 문자열을 추출해 API 경로 목록을 만들었습니다. 콘솔 화면에서 73개, Agent 상세 화면 전체에서 142개를 찾았습니다. 이 목록에는 화면 경로 문자열도 섞여 있습니다. |
| REA 의미 그래프 | 1.5MB 번들 1개에서 분석 시간이 초과되어 52개 파일 중 13개만 파싱했습니다. 따라서 REA 그래프는 부분 결과이며, 본문의 API 목록은 텍스트 추출 결과를 근거로 합니다. |
| 응답 구조 | 값 없이 응답 구조만 기록하는 수집을 4회 시도했고 모두 실패했습니다. 1회는 인자 형식 오류였고, 3회는 화면 이동이나 동시 연결 때문에 REA의 페이지 연결이 끊겼습니다. 대신 클라이언트 번들의 zod 스키마로 데이터 계약을 확인했습니다. |

수집 파일의 해시와 실패 기록은 [validation.json](validation.json)에 있습니다. 관측한 API 요청 표는 [network-api-console.json](network-api-console.json)과 [network-api-answer.json](network-api-answer.json), 정적 경로 목록은 [endpoint-inventory-agent-pages.json](endpoint-inventory-agent-pages.json)에 있습니다. 본문에서 팀 ID와 Agent ID는 `{teamId}`, `{agentId}`로 가렸습니다.

## 전체 구성

웹 화면은 Next.js(Turbopack 빌드)로 만들었고, 영어·한국어·일본어·태국어를 지원합니다. 화면 HTML에 들어 있는 공개 설정값(`data-public-env`)이 백엔드 주소 3개를 알려 줍니다.

```mermaid
flowchart LR
    W["웹 콘솔<br/>www.sionicstorm.ai"] --> S["Stargate API<br/>live-stargate.sionic.im"]
    W --> A["Arbiter API<br/>arbiter-arbiter.sionic.im"]
    W -. "SSO 허용 도메인" .-> K["Cybros 지식 웹<br/>knowledge.sionicstorm.ai"]
    S -- "SSE 실행 이벤트" --> W
    A -- "SSE workflow 이벤트" --> W
```

| 서버 | 설정 이름 | 관측한 역할 |
|---|---|---|
| `live-stargate.sionic.im` | `NEXT_PUBLIC_STARGATE_API_URL` | 주 API 서버입니다. 팀, Agent, workflow, 지식, 대화, 배포, 채널, 통계, 결제 API를 제공합니다. 실시간 이벤트는 `POST /sse`로 연결하고 `DELETE /sse`로 닫습니다. |
| `arbiter-arbiter.sionic.im` | `NEXT_PUBLIC_SWFAP_API_URL` | Agent 설계 보조 서버입니다. `/api/refinement/*`, `/api/memory/*`, `/api/workflow/events/*` 경로를 씁니다. 코드에서는 이 서버를 Arbiter라고 부릅니다. |
| `knowledge.sionicstorm.ai` | `NEXT_PUBLIC_CYBROS_WEB_URL` | 지식 검색·답변 제품(Cybros)의 웹 주소입니다. Stargate의 `cybros/accounts`, `cybros-connectors`, `cybros-feedbacks` API가 이 제품과 연결됩니다. |

클라이언트는 axios 요청 가로채기(interceptor)에서 `X-Storm-Token` 쿠키 값을 읽어 `Authorization: Bearer` 헤더로 붙입니다. 이 쿠키는 클라이언트 JavaScript가 직접 읽고 씁니다. 따라서 HttpOnly 쿠키가 아닌 것으로 보입니다. 다만 쿠키 속성을 서버 응답 헤더에서 직접 확인하지는 않았습니다.

대부분의 API 응답은 zod 스키마로 검증하고, 검증에 실패하면 logtape 로거로 한국어 경고를 남깁니다. 다만 Agent 목록 조회처럼 검증 없이 응답을 그대로 쓰는 함수도 있습니다. 예를 들어 `getConfigs: configs 응답 파싱 실패`와 같은 메시지입니다. 외부 서비스로는 Sentry, Microsoft Clarity, Google Analytics, Cloudflare Turnstile, 토스페이먼츠 결제 위젯을 씁니다. 공개 API 문서는 Apidog(`sionic-storm-openapi.apidog.io`)에 있습니다.

공개 설정의 허용값은 배포 형태를 보여 줍니다. `NEXT_PUBLIC_SERVING_TARGET`은 `SAAS`, `JP`, `IBK`, `SIAM` 중 하나이고, `NEXT_PUBLIC_DEPLOYMENT_MODE`는 `SAAS`, `ONPREM` 중 하나입니다. 따라서 같은 웹 코드를 지역별·고객별 대상과 설치형으로 나누어 빌드하는 구조로 보입니다. 다만 각 대상의 실제 배포를 확인하지는 않았습니다.

## 화면과 기능 지도

콘솔은 팀 단위 관리 화면이고, Agent 상세 화면은 Agent 1개를 만들고 운영하는 화면입니다. Agent 목록에서 행을 클릭하면 새 탭에서 `/answer/{agentId}`가 열립니다.

| 영역 | 메뉴 | 확인한 기능 |
|---|---|---|
| 콘솔 | Agent 관리 | Agent 목록(이름, 페이지 수, 월간 API 호출 수, 생성일), Agent 생성·삭제입니다. 목록 조회에 `isDeleted=false`를 붙이므로 삭제는 표시 상태로 관리하는 것으로 보입니다. |
| 콘솔 | 팀 지식 | 팀이 공유하는 지식 화면입니다. |
| 콘솔 | 대시보드 | 팀 단위 호출 수·토큰 수 통계(`statistics/calls`, `statistics/tokens`)입니다. |
| 콘솔 | 권한 설정 | manager 목록, 팀원 목록, 로그 열람 권한(`log-viewer-grants`)입니다. |
| 콘솔 | 팀 플랜 | 구독, 사용량, 결제 정보입니다. |
| 콘솔 | STORM APIs | 개발자용 API 키 발급·비활성화, 크레딧, 사용량, 문서 파싱 사용량, Playground입니다. |
| Agent | Knowledge | 문서와 피드백 탭이 있습니다. 문서 표는 폴더, 문서명, 데이터 출처, 학습 상태, 학습 데이터 품질, 수정일로 구성됩니다. |
| Agent | Workflow | Canvas 탭과 JSON 편집기 탭, 개발 버전 생성, 노드 추가, 자동 정렬, 실행 취소·다시 실행, 사용자 변수 관리, 체크리스트가 있습니다. |
| Agent | Test | Dev·Live 환경을 골라 대화를 시험합니다. 실행 로그, 근거 문서, 근거 청크 탭이 있고 파일을 첨부할 수 있습니다. |
| Agent | Log | 대화 기록 검색과 다운로드입니다. 대화마다 노드별 실행 시간(예: START, RAG, LLM, END), 근거 청크, 좋아요·싫어요 피드백, 답변 분석 기능이 있습니다. |
| Agent | Dashboard | 호출 수, 토큰 수(LLM 모델별 필터), Agent 품질, worker 처리 이력입니다. |
| Agent | Model Fine-tuning | 모델 버전, 적용 환경, 학습 데이터 수, 상태, 완료일, 작업자 표와 학습 시작 버튼입니다. |
| Agent | Channel Integration | 외부 채널 연결입니다. 아래 채널과 배포 절에서 설명합니다. |
| Agent | Manage deployments | 배포 이력입니다. Agent 버전, 배포 상태, workflow 버전, 메모, 배포자, 배포일로 구성됩니다. |
| Agent | Setting | 시간대와 시스템 오류 메시지 설정입니다. |
| Agent | Permission settings | 운영 담당자 초대 링크 발급과 담당자 목록입니다. |

모든 Agent 상세 화면 상단에 `STORM Act` 버튼이 있습니다. 같은 화면 번들에 Arbiter 대화 코드가 들어 있으므로, 이 버튼이 Arbiter 대화 창을 여는 것으로 보입니다. 다만 버튼을 눌러 확인하지는 않았습니다.

## Agent 정의: workflow(`order-sheet`)

STORM은 Agent의 동작을 `order-sheet`라는 그래프 데이터로 정의합니다. 이 데이터는 `schema_version`, `nodes`, `links`, `custom_variables`로 구성되고, 편집 화면은 React Flow(`@xyflow/react`) 캔버스로 그립니다. 클라이언트에는 스키마 버전 0과 1을 각각 검증하는 코드가 있으며, 읽은 데이터를 현재 형식으로 변환한 뒤 화면에 표시합니다.

**노드 유형**

| 노드 | 설정 필드(클라이언트 zod 스키마 기준) |
|---|---|
| `request`, `response` | 입력과 최종 응답입니다. 속성은 자유 형식 객체입니다. |
| `llm` | 모델 설정, `system_template`, `user_template`, `retrieval_chunks_template`, 메타 컨텍스트 사용 여부, 언어입니다. 이미지 입력 설정도 있습니다. |
| `rag` | `query_template`, 검색 대상 버킷(`target_bucket`), 재순위(`rerank.top_k`, `threshold`), 후보 확장 설정입니다. |
| `agentic-rag` | 질문, 최대 턴 수(`max_turn`), 최대 라운드 수(`max_round`), 근거 포함 여부, 웹 검색, 표 검색, 병렬 라우팅, 컨텍스트 힌트, 콜백 URL, 지식 범위입니다. |
| `ifelse` | `if`, `elseif`, `else` 조건과 출력 연결입니다. 조건은 AND·OR 논리와 비교 연산자로 구성합니다. |
| `apicall` | 외부 API 호출입니다. 메서드, URL, 인증, 헤더, 본문, 응답·읽기·쓰기 시간 제한을 설정합니다. |
| `function` | 코드, 함수 이름, 원격 실행 URL, 시간 제한, 입력, 원격 헤더입니다. 따라서 사용자 코드를 원격 실행기에서 돌리는 구조로 보입니다. |
| `variable` | 변수 연산 목록입니다. 연산, 변수명, 값, 키, 인덱스로 구성합니다. |
| `post` | 정규식·문자열 치환 후처리입니다. |
| `text`, `docgen` | 텍스트 출력과 문서 생성 노드입니다. `docgen`의 설정 스키마는 이번 추출에서 찾지 못했습니다. |
| `loop`, `subflow-start`, `subflow-end` | 반복과 하위 흐름입니다. 반복 노드는 캔버스 안에서 크기를 갖는 묶음으로 표시합니다. |

**버전과 동시 편집 관리**

workflow는 3단계로 나누어 관리합니다. 먼저 편집 중인 개발 버전은 `order-sheet/dev`이며 `revision` 값이 항상 0입니다. 다음으로 저장 시점인 체크포인트(`order-sheet/checkpoints`)는 `revision`, 메모, 현재 Live 여부(`isLive`), 삭제 가능 여부를 가집니다. 마지막으로 배포(`deployments`)는 Agent 버전과 workflow 버전을 함께 기록합니다.

편집 충돌은 `versionToken`과 `lastModifiedAt`으로 확인합니다. 화면이 다시 보일 때(`visibilitychange`) 서버의 개발 버전을 다시 읽고, 로컬 편집 내용이 없으면 서버 값으로 교체합니다. 서버 오류 코드에는 `DEV_CONFLICT`, `CHECKPOINT_NOT_FOUND`, `CHECKPOINT_IN_USE`, `CONFLICTING_ORDER_SHEET_OPTIONS`, `AGENT_ACCESS_DENIED`가 있습니다. 또한 개발 버전을 파일로 내려받는 기능이 있습니다.

## Arbiter: 대화로 workflow를 만드는 설계 보조 Agent

Arbiter는 사용자와 대화하면서 workflow와 지식, 메모리를 고치는 LLM Agent입니다. 클라이언트는 Arbiter에서 2종류의 데이터를 받습니다. 먼저 대화 세션과 제안을 REST로 조회하고, 다음으로 workflow 변경 이벤트를 SSE(`GET /api/workflow/events/{agentId}`, `Last-Event-ID`로 재연결)로 받습니다.

| 기능 | API와 계약 | 해석 |
|---|---|---|
| 대화 세션 | `GET /api/refinement/agents/{agentId}/conversation`, 세션 목록 조회·이름 변경·삭제, 현재 세션 교체(`PUT`) | Agent마다 여러 설계 대화 세션을 둡니다. 이전 턴은 `beforeTurnSeq`로 나누어 불러옵니다. |
| workflow 변경 제안 | `PUT .../conversations/{sessionId}/proposals/{proposalId}/result`. 결과값은 `applied`, `cancelled`, `undone`, `save-failed`이고 `appliedDevVersionToken`, `changeSummary`를 함께 보냅니다. | Arbiter가 제안한 변경을 사용자가 적용·취소하고, 적용 후 되돌릴 수 있습니다. 적용 결과는 개발 버전 토큰과 연결해 기록합니다. |
| 지식 변경 제안 | `GET /api/refinement/knowledge-proposals`, `confirm`, `cancel`. 이벤트 `knowledge.document.delete_proposed` | 지식 문서 삭제 같은 변경도 바로 실행하지 않고 제안한 뒤 확인을 받습니다. |
| 메모리 문서 | `GET/PUT /api/memory/agents/{agentId}/document`(`text/markdown`), `POST/DELETE .../document/lock` | Agent마다 Markdown 메모리 문서 1개를 둡니다. 저장할 때 `If-Match`(ETag)로 버전을 확인하고, 처음 만들 때는 `If-None-Match: *`를 씁니다. 변경 사유는 `X-Memory-Change-Reason` 헤더로 보냅니다. 편집 중에는 잠금을 겁니다. |
| 파일 업로드 | `/api/refinement/upload?sessionId=...` | 설계 대화에 파일을 첨부할 수 있습니다. |

Arbiter 이벤트 이름은 Agent 작업의 진행 단계를 보여 줍니다. 대화 진행은 `turn.started`, `text.delta`, `tool.started`, `tool.arguments.completed`, `tool.executing`, `tool.completed`, `turn.completed`로 전달합니다. workflow 작업은 `workflow.ordersheet.generation.started`, `updated`, `validation.warning`, `repair.completed`, `finalized`, `conflict`, `reverted`, `synchronized`로 전달합니다. 또한 `turn_rate_limited`, `turn_queue_full`, `session_create_limited`처럼 사용량 제한 이벤트가 있습니다.

생성한 workflow를 검사하는 결과 코드도 있습니다. 예를 들어 `VALIDATION_FAILED`, `NO_CHANGES_PRODUCED`, `REPAIR_COMPLETED`, `SMOKE_PASSED`, `SMOKE_TIMED_OUT`, `SMOKE_API_URL_MISSING`, `SMOKE_API_UNREACHABLE`, `SMOKE_UPSTREAM_UNAVAILABLE`, `DOCUMENT_READINESS_SKIPPED`가 있습니다. 따라서 Arbiter는 workflow를 만든 뒤 검증하고, 문제가 있으면 고치고, 간단한 실행 시험(smoke test)까지 시도하는 것으로 보입니다. 다만 시험 내용과 판정 기준은 서버 쪽에 있으므로 확인하지 못했습니다.

### 메시지 1건 실제 관측

사용자 요청에 따라 STORM Act에 메시지 1개를 보냈습니다. 내용은 'LLM 노드의 시스템 프롬프트 끝에 참고 문서 이름을 적으라는 지시 1줄을 추가하는 변경안을 만들어 달라'는 요청이었습니다. 화면 상태는 10초마다 접근성 트리로 기록했고, Arbiter 요청과 응답 본문도 함께 저장했습니다.

| 순서 | 요청 또는 화면 | 관측 내용 |
|---|---|---|
| 1 | `PUT /api/refinement/agents/{agentId}/conversation` | 새 대화 세션을 만들고 `sessionId`를 받았습니다. |
| 2 | `POST /api/refinement/prepare`, `GET /api/workflow/events/{sessionId}` | 세션을 준비하고, 그 세션의 SSE 이벤트 스트림을 열었습니다. |
| 3 | `POST /api/refinement/chat` → `202` | 요청 본문에는 메시지, 클라이언트가 만든 `turnId`, `async: true`, `ordersheetProposalMode: true`, 현재 workflow 전체(`context.ordersheet`), 그 해시(`proposalBase.contentHash`)가 들어 있습니다. 서버는 처리하지 않고 대기열 위치(`position`)와 `messageId`만 돌려주었습니다. |
| 4 | 화면 약 10초 | 상태가 `Answering`으로 바뀌었고, 진행 문구와 함께 도구 2개가 표시되었습니다. `edit_scope`(510ms), `read`(4ms)입니다. |
| 5 | 화면 약 20초 | 'Testing the workflow' 단계에서 `bash` 도구 1개가 실패했습니다. |
| 6 | 화면 약 30초 | 변경안을 만들지 않고 질문 카드를 표시했습니다. Arbiter는 요청한 지시를 초안에 넣었지만, 정적 검사가 초안을 거부했다고 설명했습니다. 거부 사유는 새 지시가 아니라 기존 RAG 노드의 검색어가 `{{query}}`뿐이라는 점입니다. 선택지는 '고정 검색어 추가'와 '지금은 아무것도 하지 않음' 2개였습니다. 검색 색인을 쓰지 않는다는 경고도 있었지만, 이 경고는 변경을 막지 않는다고 설명했습니다. |
| 7 | `POST /api/refinement/chat`(질문 답변) | '지금은 아무것도 하지 않음'을 고르자 같은 경로로 `questionAnswer: {toolCallId, answers: [{kind: "option", label}]}`를 보냈습니다. Arbiter는 workflow를 바꾸지 않았다고 답했습니다. |

메시지를 보내기 전과 취소한 뒤에 개발 버전(`order-sheet/dev`)을 각각 조회했습니다. 두 시점의 `versionToken`과 본문 해시가 같았습니다. 또한 전체 과정에서 `PUT order-sheet/dev` 요청은 없었습니다. 따라서 이번 메시지로 workflow는 바뀌지 않았습니다. 대화 기록 조회 결과에도 `pendingProposal: null`, `proposalResults: []`가 남았습니다.

저장된 대화 기록(`GET .../conversation`)은 메시지(`role`, `content`, `turnSeq`), 질문 카드(`questionPrompts`), 답변(`questionAnswers`), 제안 결과(`proposalResults`), 대기 중인 제안(`pendingProposal`), Arbiter가 본 workflow 사본과 리비전 해시(`ordersheetContext`), SSE 재연결 위치(`lastEventId`)로 구성됩니다. 서버 쪽 workflow 사본의 노드 유형은 `storm/request`, `storm/rag`처럼 접두어가 붙은 이름입니다.

질문 카드는 도구 호출로 만들어집니다. 답변이 `toolCallId`를 가리키고, 이 ID는 `toolu_`로 시작합니다. 이 형식은 Anthropic Messages API의 tool_use ID 형식과 같습니다. 따라서 Arbiter는 Anthropic Claude 계열 모델을 쓰는 것으로 보입니다. 다만 직접 호출인지 클라우드 경유인지, 어떤 모델인지는 확인하지 못했습니다. SSE 스트림은 계속 열려 있는 연결이라 이벤트 본문을 저장하지 못했습니다. 따라서 위 순서의 4~6은 화면 기록을 근거로 정리했습니다.

## 실행과 관측

Test 화면의 대화는 3단계 요청으로 진행합니다. 먼저 `POST /agents/{agentId}/threads`로 대화 묶음(thread)을 만들고, 다음으로 `POST /threads/{threadId}/chats`로 질문을 보냅니다. 질문 본문에는 질문, 환경(Dev 또는 Live), Live 버전 ID, 첨부 파일이 들어갑니다. 실행 중에는 `POST /chats/{chatId}/stop`으로 중지할 수 있습니다. 대화 묶음을 만드는 요청은 `SSE-CONNECTION-KEY` 헤더로 실시간 연결을 지정합니다. 따라서 실행 결과를 그 SSE 연결로 받는 것으로 보입니다.

Stargate SSE 이벤트는 노드 단위입니다. `chat.started`, `chat.node.started`, `chat.node.chunk`, `chat.node.ended`, `chat.subflow.started`, `chat.subflow.run.started`, `chat.finished`, `chat.stopped`가 있습니다. 또한 Agentic RAG 노드는 `round_start`, `round_result`, `task_result`, `progress`, `max_round_start`, `force_start`, `final_start`, `final_result` 이벤트로 검색 라운드를 따로 알립니다. 실행 상태는 `running`, `success`, `failed`, `canceled`이고, 노드 상태에는 `no_relevant_knowledge`(관련 지식 없음)가 따로 있습니다.

실행 기록은 `GET /storm-platform/v1/chats/{chatId}/run`, `run/executions/{executionId}`, `run/download`로 조회합니다. Agent 상세 메뉴를 이동하는 동안 `run` 요청을 20회 관측했습니다. 따라서 대화별 실행 상태를 여러 번 조회하는 것으로 보입니다. 다만 요청이 어느 메뉴에서 나왔는지는 기록에서 구분하지 못했습니다. 대화마다 근거 컨텍스트(`contexts`), 웹 출처(`web-sources`), 검색 결과 미리보기(`retrievals/{id}/preview`)가 있습니다. 대시보드는 Agent별 호출 수, 토큰 수, 신뢰도(`dashboard/reliability`), Cybros 사용자 피드백 통계를 제공합니다.

## 지식 처리

지식은 버킷(bucket) 단위로 묶습니다. Agent는 여러 버킷을 연결하고(`PUT /agents/{agentId}/buckets`), 버킷마다 Cybros 커넥터와 Cybros 문서를 추가·삭제할 수 있습니다. 문서는 `POST /storm-platform/v1/agents/{agentId}/documents/query`로 검색합니다.

파일 업로드는 3단계입니다. 먼저 `POST /storm-platform/v1/temp-files`에 `Idempotency-Key` 헤더를 붙여 임시 파일을 만들고, 다음으로 업로드를 마친 뒤 `POST .../temp-files/{id}/complete`에 `SSE-CONNECTION-KEY`를 붙여 완료를 알립니다. 마지막으로 처리 결과를 SSE로 받는 것으로 보입니다. 문서 처리 오류 코드는 처리 단계를 보여 줍니다. 예를 들어 `SCREENING_BLOCKED`(내용 검사 차단), `LAYOUT_FAILED`, `PARSE_FAILED`, `INDEXING_FAILED`, `INDEXING_PARTIAL_GENERATION_STALLED`, `PAGE_COUNT_EXCEEDED`, `PROTECTED_FILE`이 있습니다. 따라서 문서는 내용 검사, 레이아웃 분석, 파싱, 색인 순서로 처리하는 것으로 보입니다. 문서 파서 유형은 `default`와 `storm_parse` 2가지입니다.

## 채널과 배포

채널은 Agent를 외부 서비스에 연결합니다. 채널 화면 코드에는 `api`(API Gateway, 경로 `/api/v2/answer`), `kakao`(카카오톡, 경로 `/kakaotalk/event`), `msteams`, `line`, `slack`, `channelTalk` 유형 상수가 있습니다. 이 중 화면의 채널 추가 목록에 실제로 노출되는 유형은 확인하지 못했습니다. 채널마다 사용할 지식 버킷(`bucketIds`), 비밀 토큰(`secretToken`), 게시 여부(`isPublished`)를 가지며, 토큰은 `renew-token`으로 재발급합니다. Microsoft Teams 채널은 적용 범위를 조직 전체 또는 팀·채널로 고릅니다. 이번 Agent에는 연결된 채널이 없어서 실제 연결 화면은 확인하지 못했습니다.

배포는 `POST /agents/{agentId}/deployments`로 만들고 `DELETE /deployments/{id}`로 지웁니다. Test 화면은 Dev와 Live 환경을 나누므로, 배포는 체크포인트를 Live 환경에 올리는 동작으로 보입니다.

## 권한과 계정

사용자 역할은 `admin`, `manager`, `worker` 3가지입니다. 가입 요청, 초대, 참여 API가 역할별로 나뉘어 있습니다(`/auth/signup-request/{role}`, `/auth/invitations/{role}`, `/auth/join/{role}`). 팀에는 manager와 worker 목록이 따로 있고, Agent마다 담당 worker(`/agents/{agentId}/workers`)를 둡니다. 대화 로그 열람은 별도 권한으로 관리합니다(`log-viewer-grants`, `members/{id}/log-access`). 화면에 들어갈 때마다 `access-state` API로 팀과 Agent의 접근 상태를 확인합니다.

## 내 가게 매니저에 주는 시사점

이 절은 위 관측을 바탕으로 한 판단입니다. 따라서 STORM이 실제로 잘 동작한다는 근거가 아니라, Store OS 설계와 비교할 항목으로 읽어야 합니다.

| Store OS 원칙 | STORM에서 관측한 설계 | 검토할 점 |
|---|---|---|
| 업장별 동적 workflow | Agent마다 노드 그래프를 데이터로 저장하고, 스키마 버전을 두어 변환합니다. | Store OS의 업장별 workflow도 코드가 아니라 버전이 있는 데이터로 저장할지 검토할 수 있습니다. 노드 유형을 고정 목록(16종)으로 제한한 점도 참고할 수 있습니다. |
| 제안만 하는 기억 | Arbiter의 workflow·지식 변경은 제안으로 남기고, 사용자가 `applied`, `cancelled`, `undone`을 고릅니다. 메모리 문서는 ETag와 변경 사유를 함께 저장합니다. | Store OS의 propose-only 기억에도 제안 결과 상태, 적용 시점의 버전 토큰, 변경 사유를 함께 기록하는 방식을 검토할 수 있습니다. |
| 실제 결과 확인과 복구 | 생성 후 검증, 자동 수정(repair), 간단한 실행 시험(smoke) 결과를 이벤트로 보고합니다. 체크포인트로 되돌릴 수 있습니다. 실제 관측에서는 정적 검사가 초안을 거부하자 변경안을 만들지 않고, 질문 카드로 사용자 결정을 받았습니다. | Store OS도 Agent가 만든 변경을 적용하기 전에 검사 결과를 남기는 단계를 둘지 검토할 수 있습니다. 검사가 막으면 점주에게 선택지를 묻고, 점주가 고르지 않으면 아무것도 바꾸지 않는 방식도 참고할 수 있습니다. |
| 실제 trace 검증 | 실행을 노드 단위 이벤트와 실행 기록으로 남기고, 근거 청크와 사용자 피드백을 대화에 연결합니다. | Store OS의 trace도 노드 단위 시작·종료와 근거를 함께 보여 주는 화면을 기준으로 삼을 수 있습니다. |
| 개발·운영 분리 | Dev 버전, 체크포인트, Live 배포를 나누고 편집 충돌을 버전 토큰으로 막습니다. | 점주가 바꾼 설정을 바로 운영에 반영할지, 검토 후 배포할지 정책을 정해야 합니다. |

## 한계

- 서버 내부의 workflow 생성, 검증, smoke 시험, 검색, 모델 선택 로직은 관측하지 못했습니다.
- 정적 경로 문자열은 해당 API가 실제로 호출된다는 증거가 아닙니다. 실제 호출은 화면을 연 범위에서만 관측했습니다.
- 응답 구조 수집은 모두 실패했으므로, 데이터 계약은 클라이언트 zod 스키마 기준입니다. 서버가 더 많은 필드를 보낼 수 있습니다.
- REA 의미 그래프는 52개 파일 중 13개만 파싱한 부분 결과입니다.
- Arbiter의 모델 이름, 도구별 실제 동작, 정적 검사 규칙은 확인하지 못했습니다. Arbiter 관측은 메시지 1건이며, 그 메시지는 변경안 단계까지 가지 않았습니다. 따라서 변경안 표시, 적용, 되돌리기 화면은 직접 보지 못했습니다.
- Arbiter SSE 스트림(`/api/workflow/events`)의 이벤트 본문은 저장하지 못했습니다.
- 수집 기록에 남은 `DELETE /sse` 요청은 화면을 이동할 때 앱이 자기 실시간 연결을 닫은 요청이며, 데이터 삭제가 아닙니다.

## 근거 파일과 취급 주의

| 파일 | 내용 |
|---|---|
| [validation.json](validation.json) | 수집 파일 해시, 성공·실패 상태, 개수, 한계입니다. |
| [network-api-console.json](network-api-console.json), [network-api-answer.json](network-api-answer.json) | 화면 이동 중 관측한 API 요청 메타데이터입니다. ID는 가렸습니다. |
| [endpoint-inventory-console.json](endpoint-inventory-console.json), [endpoint-inventory-answer.json](endpoint-inventory-answer.json), [endpoint-inventory-agent-pages.json](endpoint-inventory-agent-pages.json) | 번들에서 추출한 경로 문자열과 주변 코드 발췌입니다. |
| `scripts-console/`, `scripts-answer/`, `scripts-pages/<메뉴>/` | REA가 내보낸 배포 스크립트와 해시 목록(`manifest.json`)입니다. |
| `raw/` | REA 원본 기록입니다. |
| `raw/arbiter/` | STORM Act 메시지 관측 기록입니다. 시점별 접근성 트리(`*.aria.txt`), 화면 캡처, 요청·응답 본문이 들어 있습니다. |

`raw/`에는 팀 ID, Agent ID, 화면 텍스트(Agent 이름, 문서명, 사용자 이름 등)가 들어 있습니다. 또한 `scripts-*/**/files/isolated/`의 인라인 스크립트에는 화면 데이터가 섞여 있을 수 있습니다. 따라서 두 위치는 커밋하거나 외부에 공유하지 않아야 합니다.
