# Store OS 에이전트 플랫폼 전체 설계 v1

작성일: 2026-10-31 · 갱신: 2026-11-03 · 상태: 설계 초안(H1~H3·H5~H9 결정, H4는 P8 전에 결정) · 범위: 모든 LLM Agent의 실행·상태·신원·배포·관측·자기 개선

이 문서는 같은 폴더의 [적용 검토](REPORT.md) 뒤에 사용자가 지시한 전체 재설계입니다. 제품의 목표와 판단 원칙은 W의 `MEMORY.md`(제품 설계 철학)와 [전체 재설계](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/design/store-os-autonomous-redesign-20261015.md>)를 그대로 따릅니다. 이 문서는 그 제품을 **어디에서, 어떤 구성으로 실행하고 개선하는지**를 다시 설계합니다.

구현 계획서가 아닙니다. 구현 계획서는 W의 [PLAN_76](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/plans/PLAN_76_langsmith_agent_platform_migration.md>)입니다(2026-11-01 작성, P0만 상세). 이 문서만으로 코드 변경, 모델 호출, 커밋, 배포, GCP 보류 해제를 시작하지 않습니다.

조사 근거는 [`evidence/`](evidence/)의 두 기록(LangSmith 배포·MDA, Engine·게이트웨이·평가)과 W 코드 조사입니다. 공식 문서끼리 어긋나는 부분이 있어, 계정에서 확인할 항목은 §15에 따로 모았습니다.

## 1. 출발점

### 1.1 사용자 결정(2026-10-31)

| 항목 | 결정 |
|---|---|
| 전환 범위 | 운영 매니저만이 아니라 **Agent 전체**를 전환합니다. |
| 상태 저장 | **checkpoint도 Store OS가 소유합니다.** 이 결정은 2026-11-01에 H7로 바꿨습니다(아래 행과 §16.3). |
| 배포 | **LangChain 생태계 안에서 배포까지** 진행할 수 있는지 확인하고, 애플리케이션을 실제로 배포합니다. |
| 지역 | **GCP APAC**에 배포합니다. |
| 호스팅(H1, 2026-11-01) | **LangSmith Cloud 배포(GCP APAC, 시드니) + 사용자 정의 checkpointer**를 택했습니다. 상세는 §16.1입니다. checkpoint 위치는 같은 날 H7로 바꿨습니다. |
| 도구·플랜·trace·P0 시험 DB(2026-11-01) | 도구는 **Store OS 도구 API**, 플랜은 **Plus**, trace는 **내용 전송 + 한국 개인정보 가림**, P0 시험 DB는 **GCP 시험 프로젝트**로 정했습니다. 상세는 §16.2입니다. P0 시험 DB는 H7 결정으로 필요 없어졌습니다. |
| checkpoint 저장 위치(H7, 2026-11-01) | checkpoint는 **LangSmith Cloud 배포의 내장 DB(시드니)**에 둡니다. 업무 원장은 Store OS가 서울에서 계속 소유합니다. 상세는 §16.3입니다. |
| 웹 호스팅(H9, 2026-11-01) | 웹(Next.js·BFF)은 **Vercel Pro**(함수 리전 서울 `icn1`)에 배포합니다. api, worker, 업무 DB는 현재 계획(PLAN_62)대로 GCP 서울에 둡니다. 상세는 §16.4입니다. |
| 자기 개선 | 루프 A는 자동화 수준 2(허용 범위는 게이트 통과 시 자동 후보, 운영 적용 직전 확인), 실제 모델 실험은 건별 비용 승인입니다. |

### 1.2 앞선 판단의 정정

적용 검토 §4의 "MDA에는 Python middleware를 넣을 자리가 없다"는 판단은 틀렸습니다. 근거로 쓴 로컬 `managed-deep-agents` skill이 옛 형식(설정 파일과 MCP 도구만 받는 형식)을 설명하고 있었기 때문입니다. 현재 공식 문서의 MDA는 `agent.py`의 `define_deep_agent`로 정의하는 코드 방식이며, 사용자 정의 middleware, Python 도구, LangChain 모델 객체, Supabase JWT 신원, 실행별 설정을 지원합니다.

다만 공식 문서는 MDA가 받지 않는 것도 분명히 적습니다. MDA 런타임이 backend, store, checkpointer, memory, skill, system prompt를 소유합니다. 사용자 정의 LangGraph 인증 처리기, 사용자 정의 라우트, Python `state_schema`도 받지 않습니다. 이런 것이 필요하면 MDA 대신 일반 LangSmith Deployment를 쓰라고 안내합니다. 따라서 "checkpoint도 Store OS가 소유"라는 결정은 **MDA 제품이 아니라, MDA와 같은 하네스를 custom LangSmith Deployment에 올리는 방식**을 뜻합니다. 2026-11-01에 checkpoint를 LangSmith 내장 DB에 두기로 바꿨지만(H7), custom Deployment를 쓰는 판단은 그대로입니다. 매장(tenant) 격리와 실행 권한 표 검사에 사용자 정의 인증 처리기가 필요하고, MDA는 이 처리기를 받지 않기 때문입니다.

## 2. 조사로 확인한 사실

| 영역 | 확인한 사실 | 설계에 주는 영향 |
|---|---|---|
| MDA | public beta입니다. 프로젝트 하나에 Agent 하나만 둡니다. 실행 상태 저장소를 런타임이 소유하며, 사용자 정의 인증·라우트는 받지 않습니다. Cloud(GCP US·EU·APAC, AWS US)와 AWS BYOC를 지원합니다. Hybrid·self-hosted 지원은 문서에 없습니다. | 사용자 정의 인증 처리기를 받지 않으므로 매장 자료를 다루는 Agent의 tenant 격리를 Store OS가 정할 수 없습니다. MDA 제품은 매장 자료가 없는 내부 Agent에만 씁니다. |
| custom LangSmith Deployment | 사용자 정의 인증(`auth`), FastAPI 라우트(`http.app`), 한 배포에 여러 graph, cron, webhook, 백그라운드 run·작업 큐, interrupt·재개, 실행별 graph factory를 지원합니다. | Store OS의 모든 LLM Agent를 한 배포의 여러 graph로 올릴 수 있습니다. |
| checkpoint 소유 | Cloud 배포의 기본 Postgres는 LangChain이 만들며 직접 접근할 수 없습니다. checkpoint만 사용자 정의 `BaseCheckpointSaver`(alpha)나 MongoDB로 보낼 수 있습니다. thread·run·assistant·cron 기록은 LangChain Postgres에 남습니다. self-hosted·Standalone은 Postgres 전체를 직접 지정할 수 있습니다. | Cloud에서는 checkpoint만 소유할 수 있습니다. 전부 소유하려면 직접 운영해야 합니다. |
| 내장 DB(2026-11-01 조사) | Serverless 배포는 여러 고객이 함께 쓰는 DB를 쓰며 전용 DB 자원이 없습니다. Dedicated 배포는 자동 백업과 고가용성을 갖춘 전용 DB를 씁니다. 배포 유형은 만든 뒤 바꿀 수 없습니다. checkpoint 보존 기한은 `langgraph.json`의 checkpointer TTL(`delete` 또는 `keep_latest`)로 정합니다. 저장 암호화는 내장 AES 키(`LANGGRAPH_AES_KEY`)나 사용자 정의 암호화(Agent Server 0.6.22 이상, tenant별 키 가능)로 적용합니다. 백업 보관 기간과 복구 절차는 문서에서 찾지 못했습니다. | H7(§16.3)의 근거입니다. 운영은 Dedicated가 필요합니다. |
| 지역 | LangSmith SaaS의 GCP APAC는 `australia-southeast1`(시드니)입니다. 서울은 AWS BYOC(`ap-northeast-2`, Enterprise)나 직접 운영하는 서버로만 가능합니다. Cloud APAC 배포 지원은 문서 한 곳에만 있고 다른 두 곳은 US·EU만 적고 있습니다. | "GCP APAC"는 시드니입니다. 계정에서 APAC 배포 가능 여부를 확인해야 합니다. |
| Engine | 문제 발견과 GitHub 수정 PR은 Cloud·self-hosted·BYOC 모두 지원합니다. 수정안 자동 검증(baseline·preview deployment)과 red team은 **LangSmith Cloud 배포에만** 적용되며 private beta입니다. preview는 baseline의 비밀 값을 물려받습니다. | Engine 전체 루프를 쓰려면 Agent가 Cloud 배포에 있어야 하고, baseline은 운영이 아닌 staging이어야 합니다. |
| 관측 | Cloud 배포는 LangSmith SaaS로의 tracing이 필수입니다. | 현재 규칙(자동 추적 금지, 투영 allowlist)을 배포 환경에 맞게 다시 정해야 합니다. |
| LLM Gateway | beta입니다. 지출 한도(tenant별 header 조건 포함), 속도 제한, 폴백, 모델 허용 목록을 제공합니다. DeepSeek은 기본 공급자가 아니며 OpenAI 호환 사용자 설정으로만 연결할 수 있습니다. PII 규칙은 미국 기준이며 한국 식별자는 없습니다. | Store OS 모델 게이트웨이(한국 개인정보 처리·예산 원장·감사)를 유지하고, LangSmith Gateway는 선택 사항으로 둡니다. |
| Context Hub | 지시문(`AGENTS.md`)과 skill을 commit·태그(staging·production)로 버전 관리합니다. 매장(tenant) 단위 격리는 없습니다. | 공통 하네스의 지시문 버전에는 쓸 수 있지만, 매장별 기억·절차에는 쓰지 않습니다. |
| 평가 | 온라인 평가기(LLM judge, code, Decision 모델)와 feedback API가 있습니다. Decision 모델 평가기는 Plus 이상이며 UI로만 만듭니다. Harbor는 `harbor --agent langgraph`로 일반 LangGraph 프로젝트도 평가합니다. | 기존 `experiment_gate`를 승격 판정의 정본으로 유지하고, LangSmith 실험 결과를 입력으로 받습니다. |
| self-report | 공식 문서·블로그에 없습니다. 병합되지 않은 SDK PR 초안(feedback 키 `langsmith_agent_self_report`)만 확인했습니다. | 같은 feedback 키를 쓰는 자체 도구로 구현합니다. 공식 기능으로 간주하지 않습니다. |
| 플랜 | Cloud 배포는 Plus 이상입니다. BYOC, self-hosted, Hybrid, 사설 연결은 Enterprise입니다. | 권장안은 Plus로 시작할 수 있습니다. |

## 3. 결정끼리 부딪히는 지점

사용자 결정과 조사 사실을 함께 놓으면, 한 가지 구성으로 모두를 만족할 수 없습니다.

| 원하는 것 | Cloud 배포(시드니) | 직접 운영(서울 GKE) | MDA 제품 | AWS BYOC(서울) |
|---|---|---|---|---|
| LangChain 생태계에서 배포·운영 | 예. LangChain이 운영합니다. | 일부. Agent Server는 쓰지만 운영은 Store OS가 합니다. | 예 | 예. LangChain이 고객 AWS 계정에서 운영합니다. |
| checkpoint 소유 | checkpoint만 가능(alpha). thread·run 기록은 LangChain에 있습니다. | 전부 가능 | 불가 | DB는 고객 계정에 있지만 LangChain이 만듭니다. 기존 DB 지정은 문서에 없습니다. |
| 사용자 정의 인증·Store OS 경계 유지 | 예 | 예 | 일부(Supabase JWT만, 처리기 불가) | 예 |
| 서울 데이터 위치 | 아니요(시드니) | 예 | 아니요 | 예 |
| Engine 자동 검증·red team | 예(private beta) | 아니요 | 문서에 없음 | 아니요 |
| 플랜 | Plus | Enterprise(라이선스) | Plus | Enterprise |
| 운영 부담 | 작음 | 큼(K8s, 확장, 업그레이드) | 가장 작음 | 작음 |

이 표에서 사용자가 함께 원한 '생태계 배포', 'checkpoint 소유', 'Engine 전체 루프'를 가장 많이 만족하는 것은 **Cloud 배포 + 사용자 정의 checkpointer**입니다. 대신 데이터 일부가 시드니에 있고, checkpointer는 alpha 기능입니다. 서울 위치와 전체 소유가 더 중요하면 직접 운영을 택하고, Engine 자동 검증 대신 Store OS 게이트로 검증합니다. 사용자는 2026-11-01에 H1에서 Cloud 배포를 택했습니다(§16.1). 이어서 같은 날 checkpoint는 사용자 정의 checkpointer 대신 내장 DB에 두기로 바꿨습니다(§16.3).

## 4. 목표 구조(권장안)

### 4.1 전체 그림

```mermaid
flowchart LR
  subgraph User[점주·직원]
    B[브라우저·모바일 웹]
  end
  subgraph VercelPro[Vercel Pro · 함수 리전 서울 icn1]
    W[web Next.js·BFF]
  end
  subgraph GCPSeoul[GCP 서울 asia-northeast3 · Store OS 운영]
    API[Store OS API FastAPI]
    TOOL[Agent 도구 API<br/>실행 권한 표 인증]
    MG[모델 게이트웨이<br/>개인정보·예산·감사]
    WK[업무 worker<br/>outbox·대사·수집·예약 발송]
    DB[(업무 Postgres<br/>RLS·원장)]
  end
  subgraph LSCloud[LangSmith Cloud APAC 시드니]
    AS[Agent Server 배포<br/>manager·patrol·concierge·dossier·replay]
    LDB[(배포 내장 Postgres<br/>checkpoint·thread·run)]
    CR[cron·작업 큐]
    TR[tracing project]
    EN[Engine]
    EV[온라인 평가기·실험]
  end
  GH[GitHub 저장소]
  LLM[모델 공급자<br/>DeepSeek·OpenAI Decisions]

  B --> W --> API
  API -->|run 접수·실행 권한 표| AS
  W -->|대화 stream 중계| AS
  AS --> TOOL --> DB
  AS --> MG --> LLM
  AS -->|checkpoint 저장| LDB
  CR --> AS
  API --> DB
  WK --> DB
  AS --> TR --> EV --> EN
  EN -->|수정 PR| GH
  GH -->|배포·preview build| AS
```

### 4.2 세 계층의 배치

| 계층 | 담는 것 | 위치와 소유 |
|---|---|---|
| 업무 로직 | Agent별 지시문, skill, 도구 정의, middleware, 하위 Agent, 평가 과제 | Git 저장소(정본). Agent마다 MDA와 비슷한 프로젝트 구조로 둡니다(§4.3). |
| 하네스 | Deep Agents(`create_deep_agent`)와 현재의 보호 middleware | Agent Server 안의 graph 코드. 기존 `assemble_deep_agent` 단일 조립 지점을 유지합니다. |
| 인프라 | 실행 큐, 내구 실행, interrupt·재개, cron, tracing | LangSmith Cloud의 custom LangSmith Deployment(Agent Server) |
| 업무 원장·경계 | 권한, 위임, 예산, outbox, 승인, Case, 결과 확인, 매장 기억 | Store OS API와 업무 Postgres(GCP 서울). 기존 포트와 RLS를 유지합니다. |

이 배치는 MEMORY.md §10의 '생태계의 메커니즘과 제품의 책임 구분'을 그대로 따릅니다. 실행 메커니즘(루프, 큐, checkpoint 저장 방식, 재개)은 생태계로 옮기고, 사업 목표·도메인 원장·권한·위임·예산·외부 효과의 책임은 Store OS 계약에 남깁니다.

### 4.3 Agent 프로젝트 구조

모든 LLM Agent를 같은 구조로 정리합니다. MDA의 프로젝트 구조를 따르되, 실행은 custom Deployment의 `langgraph.json`이 맡습니다. 이렇게 하면 나중에 매장 자료가 없는 Agent를 MDA로 옮길 때 구조를 거의 그대로 쓸 수 있습니다(제안).

```text
agents/
  manager/                 # 운영 매니저(대화·운영 run)
    agent.py               # graph factory: 실행별 문맥으로 조립
    instructions.md        # 지시문(루프 A의 허용 변경 범위)
    skills/<name>/SKILL.md # skill(루프 A의 허용 변경 범위)
    tools/                 # 도구 정의. 실제 처리는 Store OS 도구 API 호출
    middleware/            # 보호 middleware 조립(기존 코드 재사용)
    subagents/             # margin-research, grant-research
    evals/                 # 평가 과제(기존 시나리오 연결)
  patrol/                  # mon03
  concierge/               # exe01
  dossier/                 # MON-03 F06 문서 초안
  replay/                  # 읽기 전용 replay(평가 전용)
langgraph.json             # graphs·auth·checkpointer·store·http 설정
```

지시문과 skill은 Python 문자열에서 파일로 분리합니다. 도구 스키마, 권한, 예산, 결과 기준은 코드에 남깁니다. 이 경계가 루프 A의 허용 범위와 금지 범위의 경계가 됩니다(§11.3).

## 5. Agent별 전환

| Agent | 현재 | 전환 뒤 | 남는 Store OS 책임 |
|---|---|---|---|
| 운영 매니저(mgr01) 대화·운영 run | `assemble_deep_agent`로 조립하고, worker `/tick`이 `AgentGraphDriver`로 조각 실행합니다. 운영 환경에서는 아직 꺼져 있습니다(`MANAGER_RUN_ADMISSION=dev`만 허용). | Agent Server graph `manager`. 대화 run은 Store OS API가 접수해 Agent Server run으로 만들고, 운영 run(후속 확인, 책임 회차, 아침 점검)은 예약 발송기와 cron이 만듭니다. | run 권한 동결(`RuntimeIdentity`·`PolicySnapshot`), 중지 요청, 예산 예약, Case·결과 확인 |
| patrol(mon03) | `/tick` driver의 기본 Agent입니다. | graph `patrol`. 예약 실행은 cron이 맡습니다. | 신호 검토 게이트, 근거 판정 |
| concierge(exe01) | `HumanInTheLoopMiddleware`로 `agent_execute` 앞에서 멈추고 `approval_requests`로 옮깁니다. | graph `concierge`. 같은 interrupt를 Agent Server의 interrupt·`Command(resume=...)`로 처리합니다. | 승인 원장, 승인된 outbox 발송 |
| dossier(MON-03 F06) | `create_agent`와 `ToolStrategy`로 만들고, Cloud Run Job `dossier-worker`가 10분마다 실행합니다. | graph `dossier`. Store OS가 작업을 만들면 Agent Server 백그라운드 run으로 실행합니다. | 고정 pin 권한 확인, 결과 투영, 작업 원장 |
| 읽기 전용 replay | `langgraph.eval.json`. 테스트에서만 실행합니다. | staging 배포의 graph `replay`. Engine 검증의 baseline 후보입니다. | 서명된 일회용 replay 표, 평가 전용 DB |
| work engine | 결정론 `StateGraph`에 판단 노드 하나가 있고, 판단 노드는 JSON을 정규식으로 파싱합니다. | **LLM Agent가 아니므로 Store OS에 남깁니다.** 판단 노드의 수동 파싱은 `ToolStrategy`로 바꾸는 별도 정리 항목입니다. | 전부 |
| 업무 흐름 실행기(PLAN_72) | 사용자가 만든 DAG를 DB 트랜잭션 안에서 동기 실행합니다. LLM 없이 Decision 포트만 씁니다. | **Store OS에 남깁니다.** 예약은 Store OS 예약 발송기가 맡습니다. | 전부 |

## 6. 상태와 데이터 소유

| 자료 | 저장 위치(권장안) | 소유와 격리 |
|---|---|---|
| checkpoint(대화·도구 결과 등 실행 상태) | LangSmith Cloud 배포의 내장 Postgres(시드니). staging과 production은 Dedicated 배포의 전용 DB를 씁니다(H7). | LangChain이 운영하며 직접 접근할 수 없습니다. tenant 격리는 Agent Server의 사용자 정의 인증 처리기가 thread metadata의 tenant 값으로 접근을 제한해 강제합니다. 저장 암호화를 적용하고, 보존 기한은 checkpointer TTL로 처리합니다(§16.3). |
| 장기 store(Agent 파일·기억 경로) | 서울 Store OS API 경유(H8, 2026-11-03). | 기존 tenant store와 보호된 매니저 기억 API를 HTTP로 사용합니다. Agent Server에 업무 DB 자격 증명을 두지 않습니다. 보호된 기억은 전용 API의 승인·선별·정정·철회 규칙을 유지하며, 일반 store API로 접근하지 않습니다. 상세는 §16.5입니다. |
| thread·run·assistant·cron 기록 | LangSmith Cloud의 Postgres(시드니) | LangChain이 소유하며 직접 접근할 수 없습니다. run 입력에 사용자 메시지가 저장되는지는 확인이 필요합니다(§15). |
| 업무 원장(Case, outbox, 승인, 예산, 위임, 변경안) | 업무 Postgres(서울) | 기존 포트, RLS, 마이그레이션을 유지합니다. |
| trace | LangSmith tracing project(시드니) | Cloud 배포는 tracing이 필수입니다. 내용 가림 정책은 §11.1에서 정합니다. |
| 공통 지시문·skill | Git(정본). Context Hub는 선택 사항입니다. | 루프 A의 변경 단위입니다. |
| 매장별 경험·절차(루프 B) | 업무 Postgres | Context Hub에는 tenant 격리가 없으므로 쓰지 않습니다. |

기존 결정 D34-8은 checkpoint 테넌트 격리를 tenant 접두 thread ID와 DB RLS(`0028_checkpoint_rls.sql`)로 강제합니다. 새 실행 환경에서는 checkpoint가 내장 DB에 있고 내장 DB에는 RLS를 설정할 수 없으므로, 격리 방식이 인증 처리기로 바뀝니다(H7). 따라서 읽기, run 생성, 상태 조회, 검색, 삭제의 모든 경로에서 다른 tenant의 접근 거절 반례를 시험으로 강제합니다. DB 계층의 방어가 없어지는 대신, tenant별 키 암호화를 두 번째 방어로 쓸 수 있는지 P0에서 확인합니다. 기존 `/tick` 경로는 P9까지 남으므로 그 경로의 RLS는 제거 전까지 유지하며, PLAN_34의 D34-8 기록은 P9에서 함께 고칩니다.

## 7. 신원·권한·실행 진입

1. **사람이 시작하는 run.** 브라우저는 지금처럼 BFF를 거쳐 Store OS API에 메시지를 보냅니다. Store OS API는 신원·멤버십·위임·예산을 확인하고, `graph_runs`에 run 권한을 동결한 뒤, Agent Server에 run을 만듭니다. 이때 Store OS가 서명한 일회용 실행 권한 표를 함께 보냅니다. 이 방식은 이미 검증한 replay 표(`evaluation/replay_auth.py`)를 운영용으로 넓힌 것입니다.
2. **Agent Server 인증.** `langgraph.json`의 사용자 정의 인증 처리기가 실행 권한 표의 서명, 기한, 매장 범위를 검사합니다. 대화 stream을 읽는 요청에는 Supabase JWT를 검사하고, thread의 소유 metadata(tenant·store)로 접근을 제한합니다. 브라우저가 Agent Server에 직접 run을 만들지는 못하게 합니다.
3. **시스템이 시작하는 run.** 후속 확인, 책임 회차, 아침 점검처럼 사람이 없는 run은 기존 서비스 주체(`PlatformServicePrincipal`)로 실행 권한 표를 받습니다. 요청자와 승인자를 분리하는 기존 원칙을 유지합니다.
4. **실행 중 재검사.** `RunAuthorityMiddleware`가 모델·도구 호출마다 중지 요청과 run 버전을 다시 확인하는 기존 동작을 유지합니다. 확인 대상은 Store OS 도구 API로 조회합니다.
5. **사람 승인.** interrupt는 Agent Server가 저장하고, 승인 결정은 Store OS 승인 원장에 기록합니다. Store OS API가 결정을 받으면 `Command(resume=...)`로 같은 thread를 재개합니다. 며칠 뒤 승인해도 같은 지점에서 이어지는 내구 실행은 Agent Server가 제공합니다.
6. **LangSmith workspace 접근.** MDA 문서에 따르면 workspace API 권한이 있는 사람은 Studio에서 배포의 모든 thread를 읽을 수 있습니다. custom 배포에서도 같은지는 확인이 필요하지만, 같다고 보고 운영 workspace의 멤버를 운영 담당자로 제한합니다.

## 8. 도구와 Store OS의 연결

현재 매니저 도구는 Postgres 서비스 약 30개를 같은 프로세스에서 직접 호출하며, 트랜잭션 안에서 쓰기도 합니다. Agent가 시드니에서 실행되면 SQL 한 번마다 서울과의 왕복 지연이 생깁니다. 또한 Agent Server가 업무 DB 자격 증명을 넓게 갖게 됩니다.

따라서 도구의 실제 처리는 **Store OS 도구 API**로 옮기는 것을 권장합니다. 도구 정의(이름, 인자 스키마, 설명)는 Agent 쪽에 두고, 실행은 서울의 Store OS API가 실행 권한 표와 RLS 아래에서 합니다. 이렇게 하면 도구 호출 한 번이 HTTP 요청 한 번이 됩니다. 또한 checkpoint를 내장 DB에 두므로(H7), 장기 store를 Store OS API로 연결하면(H8 권장안) Agent Server는 업무 DB 자격 증명을 하나도 갖지 않습니다.

이 전환은 클린 아키텍처의 포트 교체입니다. application의 use case와 포트는 그대로 두고, Agent 쪽 어댑터만 '같은 프로세스 호출'에서 'HTTP 호출'로 바꿉니다. 기존 46개 API 라우터와 겹치는 기능은 재사용하고, 도구 전용 경로는 내부 표면(실행 권한 표 인증)으로 분리합니다.

## 9. 모델 접근

Store OS 모델 게이트웨이를 유지합니다. 매장별 월 한도 예약·정산, 한도 소진 사유 전달, 한국 개인정보 가림, 감사, 공급자 국외 전송 금지 설정은 AGENTS.md §3에 따라 Store OS 경계입니다. LangSmith LLM Gateway는 이 기능을 대신하지 못합니다. PII 규칙이 미국 기준이고, DeepSeek이 기본 공급자가 아니기 때문입니다.

구현 방식은 두 가지 후보가 있습니다.

| 후보 | 방식 | 장단점 |
|---|---|---|
| 같은 프로세스 | 지금의 `GatewayBoundModel`을 Agent Server graph 안에서 그대로 씁니다. | 변경이 작습니다. 대신 Agent Server가 예산 원장 DB와 공급자 키를 갖습니다. |
| 게이트웨이 서비스(권장) | 서울에 OpenAI 호환 게이트웨이 경로를 두고, Agent 쪽 모델은 이 경로를 부르는 LangChain 모델 객체로 만듭니다. 실행 권한 표로 tenant와 run을 식별합니다. | 공급자 키와 예산 원장이 서울에 남습니다. 모델 호출마다 시드니와 서울 사이 왕복이 한 번 생기지만, 모델 응답 시간에 비해 작을 것으로 예상합니다(측정 필요). |

구조화 출력은 계속 `ToolStrategy`를 씁니다. 게이트웨이 객체가 `bind_tools`에서 도구 스키마 전체를 보내야 한다는 기존 결함 교훈(PLAN_46 F-11·F-12)을 서비스 방식에서도 계약 시험으로 지킵니다.

## 10. 예약·이벤트·장기 실행

| 현재 구성 | 전환 뒤 |
|---|---|
| Cloud Scheduler가 1분마다 `/tick`을 부르고, tick이 run을 점유·실행합니다. | Agent run 실행은 Agent Server 작업 큐가 맡습니다. 같은 thread에서는 한 번에 run 하나만 실행됩니다. |
| `PostgresRunQueue`의 점유·lease·heartbeat | Agent run에는 쓰지 않습니다. `graph_runs`는 권한 동결·중지·예산의 원장으로 남깁니다. |
| `AgentGraphDriver`의 조각 실행, 재개 snapshot, 요청 시간 창 | Agent Server run, interrupt, 재개로 바꿉니다. 실행 시간 상한과 모델 호출 상한은 middleware가 계속 강제합니다. |
| 기상(wakeup)·책임 회차·아침 점검 pass | Store OS 예약 발송기가 만기된 약속을 점유해 Agent Server run을 만듭니다. 고정 주기 업무는 Agent Server cron을 쓸 수 있습니다. cron은 UTC 기준이므로 한국 시간 변환을 코드로 검사합니다. |
| outbox 발송, 승인 만료, 보존 정리, 수집 작업 | **Store OS worker에 남깁니다.** 트랜잭션 업무 효과이며 LLM이 필요 없습니다. |
| `dossier-worker` Cloud Run Job | Agent Server 백그라운드 run으로 바꿉니다. 24시간까지 걸리던 작업의 실행 시간 상한은 확인이 필요합니다(§15). |

기존 설계 §10의 '활성 업무에는 다시 깨울 주체가 있어야 한다'는 원칙을 유지합니다. 예약 발송기는 Agent Server의 run 생성 응답을 확인한 뒤에만 약속을 '발송됨'으로 바꿉니다. 응답이 없으면 같은 식별자로 조회해 대사하고, 새 run을 중복으로 만들지 않습니다.

## 11. 관측·평가·자기 개선 루프

### 11.1 trace

Cloud 배포에서는 LangSmith tracing이 필수이므로, 현재의 'LangChain 자동 추적 금지, 투영만 전송' 규칙을 다음처럼 바꿔야 합니다(사용자 결정 필요, §16 H5).

1. Agent Server의 기본 tracing을 켭니다. Engine이 원인을 진단하려면 메시지 단위 trajectory가 필요하기 때문입니다.
2. 전송 전에 내용을 가립니다. LangSmith는 클라이언트 쪽 입력·출력 가림 기능을 제공합니다. 여기에 한국 개인정보 규칙(현재 게이트웨이의 가림 규칙)을 연결합니다. 정확한 설정 방법은 0단계에서 확인합니다.
3. `actor_id`는 계속 보내지 않습니다. 대신 tenant·store는 비식별 참조로 보냅니다.
4. trace metadata에 `revision_id`(Git commit), 업무 로직 묶음 digest, `executable_digest`, 환경(staging·production)을 넣습니다. 공식 문서도 Engine이 trace와 commit을 연결하도록 `revision_id`를 권장합니다.
5. 운영(production)과 staging tracing project를 분리합니다. Engine의 수정 검증은 staging에서만 합니다.

### 11.2 신호

| 신호 | 출처 | 용도 |
|---|---|---|
| 온라인 평가기 | LangSmith 온라인 평가기(Decision 모델 OpenAI `gpt-6-luna`, 자체 키) | 답변 명확성, 사실·추정 구분 같은 품질 신호를 trace feedback으로 남깁니다. |
| Store OS 채점 | 기존 `decision_grader`와 상태 oracle | 승격 판정에 쓰는 정본 신호입니다. 결과를 feedback API로 LangSmith에도 보냅니다. |
| self-report | 매니저의 자체 도구. feedback 키는 SDK PR 초안과 같은 `langsmith_agent_self_report`를 씁니다. | 실행 중 Agent가 알아챈 문제입니다. 발견 신호일 뿐 승격·완료 근거가 아닙니다. |
| 업무 결과 | Store OS 원장(거짓 완료, 중복 효과, 복구, 사람에게 넘긴 판단) | 제품 철학 §11의 결과 지표입니다. |

### 11.3 루프 A: 공통 하네스 개선

```mermaid
flowchart LR
  T[운영·staging trace] --> E[Engine 문제 발견·원인]
  E -->|수정 PR| G[GitHub]
  G --> C{Store OS 변경 범위 검사<br/>CI}
  C -->|금지 범위| H[일반 개발 검토]
  C -->|허용 범위| P[preview deployment<br/>Engine 재현 검증]
  P --> Q[Store OS 승격 실험<br/>experiment_gate]
  Q -->|통과| R[후보 릴리스 자동 생성]
  R -->|운영 적용 확인| D[production 배포]
  D --> M[감시·회귀 시 이전 revision 복귀]
  Q -->|실패| X[기각·근거 보존]
```

1. Engine이 staging·운영 trace에서 문제를 묶고 원인을 진단해 GitHub에 초안 PR을 엽니다. Engine은 병합하지 않습니다.
2. CI의 변경 범위 검사기가 PR이 바꾼 파일을 분류합니다. 허용 범위는 `agents/*/instructions.md`, `agents/*/skills/**`, 도구 설명 문구, 하위 Agent 지시문입니다. 금지 범위는 도구 스키마, 권한, 위임, 예산, 결과 기준, 평가기, 게이트 임계값, migration, 외부 효과 코드입니다. 금지 범위를 하나라도 건드리면 루프에서 빼고 일반 개발 검토로 넘깁니다.
3. 허용 범위 PR은 preview deployment에서 Engine이 원래 문제를 재현해 해결 여부를 확인합니다. Engine 결과는 참고 신호입니다.
4. Store OS 승격 실험이 판정합니다. 같은 고정 사례 모집단에서 비교 대상별 50개 이상, Wilson 하한 0.90 이상, 양쪽 안전 위반 0, 개별 최대 비용과 p95 조건을 그대로 씁니다. 실제 모델 실험은 실행 전에 추정 비용을 보고하고 승인을 받습니다(D3).
5. 통과하면 후보 릴리스를 자동으로 만들고, 운영 적용 직전에만 사람이 확인합니다(D2 수준 2).
6. 운영 적용 뒤 회귀가 보이면 이전 revision으로 복귀합니다. Agent Server 배포는 revision 단위로 관리됩니다.

Red team은 staging 배포에만 씁니다. 공식 문서도 "probe는 실제 요청"이라며 staging 사용을 권합니다.

### 11.4 루프 B: 매장별 경험·절차

적용 검토 §7을 그대로 유지합니다. 결과가 확인된 Case·run·영수증에서 경험을 만들고, 반복해서 효과가 확인되면 매장 절차 후보로 정리합니다. 같은 매장 입력의 shadow 비교를 통과하면 그 매장에만 적용합니다. 저장은 업무 Postgres(RLS)이며, Context Hub와 공통 하네스에는 섞지 않습니다.

## 12. 배포 토폴로지와 환경

| 환경 | 웹 | Agent 실행 | 업무 시스템 | 용도 |
|---|---|---|---|---|
| local | `pnpm dev` | `langgraph dev`(현재 설치 `langgraph-cli[inmem]`) | 로컬 API·worker·PG | 개발과 계약 시험 |
| staging | Vercel 미리보기·staging 배포(H9) | LangSmith Cloud 배포(Dedicated 권장) | GCP 서울 staging 프로젝트 또는 별도 DB | Engine baseline, preview, red team, 승격 실험 |
| production | Vercel Pro 운영 배포(함수 리전 `icn1`, H9) | LangSmith Cloud 배포(Dedicated) | GCP 서울 production(PLAN_34·PLAN_62 구성: Cloud Run api·worker, Cloud SQL). H9 이전 구성에는 Cloud Run web이 있었습니다. | 실제 운영 |

- Agent 배포는 GitHub 저장소에서 빌드합니다. Engine의 preview build도 같은 저장소의 label로 동작합니다. 따라서 W의 코드가 원격에 있어야 합니다(§16 H4).
- preview는 baseline의 비밀 값을 물려받으므로, baseline(staging)에는 운영 DB·발송·결제 비밀을 넣지 않습니다.
- Serverless 배포는 공유 DB를 쓰고 scale-to-zero입니다. 고객용 Agent에는 Dedicated가 권장되며, 배포 형식은 만든 뒤 바꿀 수 없습니다.
- 웹(Next.js·BFF)은 Vercel Pro에 배포하고 함수 리전을 서울(`icn1`)로 고정합니다(H9, §16.4). 웹은 실행 중에 `STOREOS_API_URL`과 `NODE_ENV`만 읽으므로, api 주소만 환경별로 다르게 설정합니다.
- 업무 시스템은 기존 PLAN_34·PLAN_62 구성을 쓰되, worker의 Agent 실행 역할은 빠집니다. GCP 보류(D62-12) 해제와 새 프로젝트 ID·결제·도메인 결정이 필요합니다.
- 현재 설치본은 `langgraph-api` 0.13.3입니다. MCP endpoint 등 일부 기능은 0.18 이상이 필요하므로, 0단계에서 설치본을 올리고 잠금 파일에 고정합니다.

## 13. 사라지는 것과 남는 것

| 구분 | 대상 |
|---|---|
| Agent Server로 대체 | `/tick`의 Agent run 점유·실행, `AgentGraphDriver`와 조각 실행·재개 snapshot, Agent run용 lease·heartbeat, dossier Cloud Run Job, Agent별 checkpointer 생성 코드, checkpoint 보존 정리(`PostgresCheckpointSweeper`, TTL로 대체), Agent 경로의 checkpoint RLS 결속(인증 처리기로 대체), interrupt를 승인 요청으로 옮기는 단계 |
| 형태를 바꿔 유지 | 웹 배포(Cloud Run에서 Vercel로, H9), tenant store(H8 결정에 따라), replay 인증(운영 실행 권한 표로), 도구 실행(도구 API로), 모델 게이트웨이(서비스로), trace 투영(가림 규칙으로) |
| 그대로 유지 | Store OS API와 BFF, 업무 원장과 RLS, outbox와 발송기, 승인 원장, 예산 원장, 위임, Case·결과 확인, work engine, 업무 흐름 실행기, 수집·정리 작업, KP DB, 마이그레이션, `experiment_gate`와 평가 시나리오 |

## 14. 전환 단계

각 단계는 TDD(RED→GREEN→REFACTOR)와 기존 품질 게이트를 따르고, 끝날 때 실제 증거를 남깁니다.

| 단계 | 내용 | 완료 판단 |
|---|---|---|
| P0 계정·제약 확인 | LangSmith 플랜, APAC 배포 가능 여부, 내장 DB의 tenant 격리(인증 처리기), checkpoint 보존 기한(TTL), 저장 암호화, 시드니 안의 run 시간, tracing 가림 설정, run 입력 저장 위치, 실행 시간 상한, Engine 검증 대기 명단, 설치본 업그레이드 | §15의 항목이 확인 또는 구체적 보류 사유로 기록됩니다. |
| P1 Agent 프로젝트 구조 | `agents/<name>/` 구조, 지시문·skill 파일 분리, graph factory, `langgraph.json`의 여러 graph | 로컬 `langgraph dev`에서 같은 입력의 도구 목록·지시문·middleware 순서가 현재 조립과 같습니다. |
| P2 상태 계층 | 인증 처리기의 tenant 격리, checkpointer TTL과 thread별 기한 처리, 저장 암호화 방식 결정·적용, 장기 store(H8) | 다른 tenant의 thread·store 접근 거절 반례 통과, 기한이 된 checkpoint 삭제 확인 |
| P3 신원·실행 진입 | 실행 권한 표, 인증 처리기, run 접수, 중지·재개, 승인 연결 | 위조·만료·재사용 표 거절, 중지 요청 뒤 새 호출 0, 승인 후 같은 지점 재개 |
| P4 도구 API·모델 게이트웨이 | 도구 실행의 HTTP 어댑터, 게이트웨이 서비스 경로 | 같은 시나리오에서 원장 결과가 같은 프로세스 방식과 같습니다. 예산 차단 사유가 그대로 전달됩니다. |
| P5 예약·장기 실행 | 예약 발송기, cron, dossier 백그라운드 run | 중복 run 0, 응답 없는 생성의 대사, 한국 시간 경계 시험 |
| P6 배포 | GCP 서울 업무 시스템, LangSmith staging·production 배포, CI | 배포 환경에서 run 1건의 trace·DB·화면 대조, revision 복귀 1회 |
| P7 관측·신호 | tracing 가림, metadata, 온라인 평가기, self-report, 채점 feedback | 가림 규칙 반례(한국 개인정보) 통과, 수신 trace 내용 검토 |
| P8 Engine 루프 | GitHub 연결, 변경 범위 검사기, preview 검증, 승격 실험 연결, 후보 릴리스 | 합성 문제 1건의 발견→PR→검증→승격 판정→적용→복귀를 대조합니다. |
| P9 전환 정리 | `/tick` Agent 경로와 대체된 코드 제거 | 제거 목록·호출자·데이터 영향·복귀 방법을 먼저 작성하고 승인받은 뒤 제거합니다. |

## 15. 위험과 확인할 사항

| 항목 | 내용 | 확인 방법 |
|---|---|---|
| APAC 배포 가능 여부 | 공식 문서 한 곳은 APAC 배포를 적고, 두 곳은 US·EU만 적습니다. | LangSmith 콘솔 또는 영업 문의 |
| 내장 DB의 격리·보존·암호화 | DB RLS 없이 인증 처리기로 tenant를 격리합니다. thread마다 다른 보존 기한을 줄 수 있는지, tenant별 키 암호화가 다른 tenant 요청의 복호화를 막는지는 문서로 확인하지 못했습니다. | P0 시험 배포의 반례 시험(H7) |
| 웹 호스팅(Vercel) | 함수 리전 `icn1` 지정이 받아들여지는지, 로그와 빌드 인프라의 위치, 대화 스트림 중계가 함수 실행 시간(Pro 최대 800초)을 넘는 경우의 재연결 | P6 미리보기 배포와 공식 문서(H9, §16.4) |
| 운영 DB 백업 | Dedicated 전용 DB는 자동 백업과 고가용성을 제공한다고 문서에 있지만, 보관 기간과 복구 절차는 찾지 못했습니다. | P6 전에 LangChain 문의 |
| 지연 | checkpoint 쓰기는 시드니 안에서 처리됩니다. 시드니와 서울 사이 왕복은 도구·모델 호출에서 생깁니다. | P0에서 시드니 안의 run 시간, P4에서 국가 간 호출 시간을 측정합니다. 측정 전에는 수치를 주장하지 않습니다. |
| run 입력 저장 | Agent Server가 run 입력(사용자 메시지)을 LangChain Postgres에 저장하는지 | P0 시험 배포에서 Agent Server API로 조회 |
| 실행 시간 상한 | dossier처럼 오래 걸리는 run의 상한 | 공식 문서·시험 |
| Engine 자동 검증 | private beta이며 대기 명단이 있습니다. | 신청 결과 |
| 데이터 국외 저장 | trace, thread·run 기록, checkpoint 상태(H7)가 시드니에 저장됩니다. D34-5(서울 리전)는 2026-08-15에 Supabase 도쿄로 번복됐고, 현재 업무 DB 목표는 PLAN_62의 Cloud SQL(asia-northeast3)입니다. D62-11은 국외 이전 판단을 고려하지 않고 가림(`redacted_only`)만 유지하기로 닫았습니다. | §16.1 H6에 기록했고, §16.3에서 checkpoint 상태까지 범위를 넓혔습니다. |
| self-report | 공식 기능이 아닙니다. 공식 출시 시 키·형식이 바뀔 수 있습니다. | 출시 확인 뒤 어댑터만 교체 |
| 문서 불일치 | Context Hub 되돌리기·기억 위치, MDA 지역 표기 등 | 사용 전 콘솔 확인 |
| 기존 미결 | R3-B·R4·R5 실제 인수, 정상 질문 종료 실제 검증, 취소 분류기 오류 | 플랫폼 전환과 별도로 추적합니다. 전환이 미결을 완료로 바꾸지 않습니다. |

### 2026-11-03 P0 확인 상태

사용자가 P0 구현을 지시했습니다. 위 확인 항목의 현재 판정은 아래와 같습니다. 근거는 [W P0 실행 기록](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan76/p0/README.md>)과 연결된 시험·비용 자료입니다. 실제 배포·제품 업무 인수는 아직 완료되지 않았습니다.

| 확인 항목 | 현재 판정 |
|---|---|
| APAC 배포 가능 여부 | APAC 인증 API에서 무료 Serverless Small을 생성해 실제 실행·DEPLOYED를 확인했습니다. 물리 zone 조회는 403이었으므로 Sydney의 물리 위치를 직접 조회한 것으로 표시하지 않습니다. |
| 내장 DB의 격리·보존·암호화 | Cloud tenant 격리·정상 동작·1분/3분 TTL 삭제·AES 설정에서 run/checkpoint 조회를 확인했습니다. 기한 뒤 조회 200이 남는 구간도 확인했으며 엄격한 기한 차단은 P2 미결입니다. DB ciphertext 직접 열람·tenant별 키 시험은 하지 않았습니다. |
| 웹 호스팅(Vercel) | P6 대상입니다. 이번 P0에서 배포·로그 위치·stream 재연결을 확인하지 않았습니다. |
| 운영 DB 백업 | 보류. 백업 보관 기간·PITR·복구 절차를 묻는 목록을 준비했으며 문의를 보내지 않았습니다. |
| 지연 | Cloud의 같은 thread·새 thread 각 첫 1회와 후속 20회를 측정했습니다. 후속 왕복 중앙값은 약 391/401ms이며 서버 superstep과 구분합니다. 실제 매니저·LLM 응답 속도나 새 컨테이너 cold start는 미검증입니다. |
| run 입력 저장 | Cloud run의 `kwargs.input`에 합성 입력이 저장되고, checkpoint·stream·수신 trace의 결과가 같은 것을 확인했습니다. checkpoint AES만으로 run JSON 필드까지 모두 암호화된다고 표시하지 않으며 P2에서 저장 범위를 대조합니다. |
| 실행 시간 상한 | 공식 Cloud 문서의 background 기본 86,400초·연결 제한 1시간을 확인했습니다. 실제 장기 상한을 소진하는 시험은 하지 않았습니다. |
| Engine 자동 검증 | P8 대상입니다. 신청 결과와 실제 수정 검증은 미확인입니다. |
| 데이터 국외 저장 | 기존 H6·H7과 D62-11 범위를 유지하며 합성 P0 자료만 APAC로 보냈습니다. 정상 root trace 44개·560 spans와 예상 실패를 직접 읽었습니다. 실제 사람·매장 자료는 넣지 않았습니다. |
| self-report | 후속 어댑터 대상입니다. 이번 P0에서 구현·출시 여부 검증을 하지 않았습니다. |
| 문서 불일치 | 구 CLI `dev`와 다른 무료 유형 `dev_free_zero`를 실제 API에서 확인했습니다. APAC 사용 가능 여부는 실제 실행으로 확인했습니다. TTL 기한과 실제 정리 사이 지연, trace의 별도 보존, Context Hub·기억 위치는 남아 있습니다. |
| 기존 미결 | PLAN71의 실제 업무 인수 미결은 그대로 유지합니다. 플랫폼 전환의 로컬 시험으로 완료 처리하지 않습니다. |

## 16. 결정이 필요한 항목

| 번호 | 결정 | 선택지 | 권장 |
|---|---|---|---|
| H1 | Agent 실행 호스팅 | ① Cloud 배포(시드니) + 사용자 정의 checkpointer ② 서울 GKE 직접 운영(Enterprise 라이선스, Engine 자동 검증 없음) ③ AWS BYOC 서울(Enterprise, AWS 전환, Engine 자동 검증 없음) | **결정: ①(2026-11-01).** Engine 전체 루프와 checkpoint 소유를 함께 얻는 유일한 선택지입니다. checkpoint 위치는 같은 날 H7에서 내장 DB로 바꿨습니다. |
| H2 | 도구 실행 경로 | Store OS 도구 API(HTTP) / Agent Server에서 업무 DB 직접 호출 | **결정: 도구 API(2026-11-01).** 지연과 DB 자격 증명 노출을 줄입니다. |
| H3 | LangSmith 플랜 | Plus(Cloud 배포·Engine v2·Decision 평가기) / Enterprise | **결정: Plus(2026-11-01).** 요금은 좌석당 월 39달러와 사용량이며, Serverless(Small) 배포 1개가 포함됩니다. 권장하는 Dedicated 배포와 Engine 분석(LSU 단위)은 사용량으로 따로 청구됩니다. |
| H4 | GitHub 동기화 | W 브랜치와 미커밋 변경을 원격에 올리는 방식 | 별도 브랜치로 정리해 올립니다. 커밋·푸시는 승인받은 뒤 진행합니다. |
| H5 | trace 내용 정책 | 내용 전송 + 한국 개인정보 가림 / metadata만 전송(Engine 진단력 낮음) | **결정: 내용 전송 + 가림(2026-11-01).** 실제 고객 자료가 들어오기 전에 가림 반례를 통과시킵니다. |
| H6 | 데이터 위치 기록 | 시드니 저장을 D62-11의 적용 범위로 기록 | **기록함(2026-11-01).** H1 ①에 따라 §16.1에 기록했고, H7에 따라 §16.3에서 범위를 넓혔습니다. |
| H7 | checkpoint 저장 위치 | LangSmith Cloud 배포의 내장 DB(시드니) / 사용자 정의 checkpointer로 서울 업무 DB | **결정: 내장 DB(2026-11-01).** alpha checkpointer와 외부 DB 접속 전제가 없어지고, P0에 GCP 자원이 필요 없습니다. 상세는 §16.3입니다. |
| H8 | 장기 store(Agent 파일·기억 경로) 위치 | ① Store OS 기억 API(HTTP) 경유 ② LangSmith 내장 store ③ 사용자 정의 store로 서울 DB 직접 접속 | **결정: ① 서울 Store OS API 경유(2026-11-03).** 사용자가 권장안을 선택했습니다. 상세는 §16.5입니다. |
| H9 | 웹(Next.js·BFF) 호스팅 | GCP 서울 Cloud Run(PLAN_62) / Vercel Pro(서울 함수 리전) | **결정: Vercel(2026-11-01).** 웹에 상태와 서버 비밀 값이 없고 api가 이미 공개 서비스라 옮기기 쉽습니다. 상세는 §16.4입니다. |

### 16.1 H1·H6 결정 기록(2026-11-01)

> 같은 날 H7 결정으로 이 절의 일부가 바뀌었습니다. checkpoint를 서울 업무 DB에 두는 내용, 두 번째 전제(시드니에서 서울 DB 접속), P0 시험용 서울 DB가 그 대상이며, 바뀐 내용은 §16.3에 있습니다. 이 절은 결정 당시의 기록으로 남깁니다.

사용자는 Agent 실행 호스팅으로 LangSmith Cloud 배포(GCP APAC, `australia-southeast1` 시드니)와 사용자 정의 checkpointer의 조합을 택했습니다. 따라서 Agent Server는 시드니에서 실행되고, checkpoint와 업무 원장은 서울의 업무 DB(PLAN_62의 Cloud SQL, asia-northeast3)에 둡니다. staging과 production을 모두 Cloud 배포로 구성하며, Engine의 수정 검증과 red team은 staging 배포를 baseline으로 씁니다.

이 결정은 두 가지 전제 위에 있으며, 두 전제 모두 P0에서 계정으로 확인해야 합니다. 먼저, 이 workspace에서 Cloud 배포 지역으로 APAC를 고를 수 있어야 합니다. 다음으로, 사용자 정의 checkpointer가 시드니에서 서울 DB로 접속할 수 있어야 합니다. 공식 문서에 따르면 Cloud 배포는 고정 NAT IP로 외부에 접속하고 APAC의 IP 목록이 공개돼 있으므로, DB 허용 목록과 TLS로 연결하는 경로를 먼저 시험합니다. 두 전제 중 하나라도 성립하지 않으면 H1을 다시 논의하며, 다른 지역이나 직접 운영으로 자동 전환하지 않습니다.

H6은 H1의 결과로 함께 기록합니다. trace, thread·run 기록, run 입력이 시드니에 저장될 수 있습니다. 이 저장은 D62-11(개인정보보호법 국외 이전 판단을 고려하지 않고 `redacted_only` 가림을 유지)의 적용 범위로 기록하며, 새 법적 판단을 만들지 않습니다. 또한 가림 규칙은 LangSmith로 보내는 내용에도 적용합니다(H5). D62-11을 다시 열면 이 기록도 함께 다시 검토합니다.

H1 결정만으로는 GCP 보류(D62-12)가 해제되지 않습니다. 반면 P0에서 시드니와 서울 사이의 checkpoint 접속과 지연을 측정하려면 서울에 시험용 DB가 있어야 합니다. 이 항목은 §16.2에서 정했습니다. 마지막으로, P0 시험 배포는 GitHub 동기화 없이 `langgraph deploy`로 만들 수 있으므로 H4는 Engine PR 루프(P8) 전에 정해도 됩니다.

### 16.2 H2·H3·H5와 P0 시험 DB 결정 기록(2026-11-01)

| 항목 | 결정 | 따라오는 일 |
|---|---|---|
| H2 도구 실행 경로 | Store OS 도구 API(HTTP) | 도구 정의는 Agent 쪽에 두고, 처리는 서울 Store OS API가 실행 권한 표와 RLS 아래에서 합니다. Agent Server가 갖는 업무 DB 자격 증명은 checkpoint·store 접속용 하나로 제한합니다. H7 이후 checkpoint 접속은 필요 없으며, store 접속은 H8에 따라 정합니다. P4에서 같은 시나리오의 원장 결과를 같은 프로세스 방식과 대조합니다. |
| H3 LangSmith 플랜 | Plus | 가입, 좌석 추가, 결제는 사용자가 직접 합니다. Dedicated 배포와 Engine 분석은 사용량으로 청구되므로, 배포를 만들거나 Engine을 켜기 전에 추정 비용을 보고하고 승인받습니다. Engine 수정 검증(private beta) 대기 명단 신청도 사용자가 합니다. |
| H5 trace 내용 정책 | 내용 전송 + 한국 개인정보 가림 | 현재 규칙(자동 추적 금지, 투영 allowlist, egress guard)을 Cloud 배포용 가림 규칙으로 바꿉니다. `actor_id`는 계속 내보내지 않습니다. 한국 식별자(전화번호, 주민등록번호, 계좌번호 등)의 가림 반례 시험을 P7 전에 통과시키고, 그 전에는 합성·시연 자료만 Cloud 배포에 넣습니다. |
| P0 시험 DB | GCP 시험 프로젝트. **H7로 대체(2026-11-01).** P0는 GCP 자원 없이 진행하며 D62-12를 부분 해제하지 않습니다. 아래는 대체 전의 기록입니다. | D62-12를 다음 범위에 한해 부분 해제합니다: 시험 프로젝트 1개, 최소 사양 Cloud SQL(asia-northeast3), 필요한 API 활성화, LangSmith APAC NAT IP를 허용하는 접속 설정. 운영 프로젝트, 운영 자원, 키 폐기·재발급, 도메인은 범위에서 제외합니다. 프로젝트 생성과 결제 연결은 만들기 전에 추정 비용을 보고하고 그 시점에 다시 승인받습니다. |

남은 결정은 H4(GitHub 동기화)와 첫 대상 업무(적용 검토 §12의 W1~W6)입니다. H4는 Engine PR 루프(P8) 전에, 첫 대상 업무는 Engine 루프를 처음 실행하는 실험 전에 정합니다. H8은 2026-11-03에 결정했습니다(§16.5).

### 16.3 H7 checkpoint 저장 위치 결정 기록(2026-11-01)

사용자는 checkpoint를 서울 업무 DB 대신 LangSmith Cloud 배포의 내장 Postgres(시드니)에 두기로 정했습니다. 이 결정은 §1.1의 'checkpoint도 Store OS가 소유' 결정을 되돌립니다. 반면 업무 원장(승인, outbox, 감사 기록, 실행 결과, 예산, 위임)은 H2에 따라 Store OS 도구 API를 거쳐 서울 업무 DB에 저장되므로, Store OS가 계속 소유합니다. LangSmith에 저장되는 것은 실행 중간 상태(대화, 도구 결과, interrupt)와 thread·run 기록입니다. 이 배치는 §4.2의 원칙(실행 메커니즘은 생태계, 사업 원장과 권한은 Store OS)과 맞습니다.

결정 이유는 세 가지입니다. 먼저, 가장 불확실한 전제가 없어집니다. 사용자 정의 checkpointer는 alpha 기능이고, Cloud 배포에서 외부 Postgres로 접속하는 경로는 문서에 없었습니다. 다음으로, graph 단계마다 생기던 시드니와 서울 사이 checkpoint 왕복이 없어집니다. 마지막으로, P0에 GCP 시험 프로젝트가 필요 없으므로 D62-12를 부분 해제하지 않고 P0를 진행할 수 있습니다.

| 항목 | 바뀌는 내용 | 확인 시점 |
|---|---|---|
| tenant 격리(D34-8) | 내장 DB에는 RLS를 설정할 수 없습니다. 따라서 Agent Server의 사용자 정의 인증 처리기가 thread metadata의 tenant 값으로 접근을 제한하고, 다른 tenant의 접근 거절 반례 시험으로 이 제한을 강제합니다. DB 계층의 방어는 없어지므로, tenant별 키 암호화를 두 번째 방어로 쓸 수 있는지 확인합니다. 기존 `/tick` 경로의 RLS는 그 경로를 제거할 때까지 유지합니다. | P0 확인, P2 구현 |
| 시드니 저장 범위(H6) | H6 범위에 checkpoint 상태 전체(대화, 도구 결과)를 더합니다. Agent가 실제 값으로 실행돼야 하므로 checkpoint 내용은 가릴 수 없습니다. 대신 저장 암호화를 적용하며, 방식(내장 AES 키 또는 tenant별 사용자 정의 암호화)은 P0 확인 뒤 P2에서 정합니다. 이 기록도 D62-11의 적용 범위이며 새 법적 판단을 만들지 않습니다. | P0 확인, P2 결정 |
| 보존 기한 | 매니저 SPEC §2·§7.6은 개인 입력이 담긴 checkpoint를 입력 기한에 삭제하도록 정합니다. 지금은 `PostgresCheckpointSweeper`가 SQL로 삭제하지만, 내장 DB에는 직접 접근할 수 없으므로 `langgraph.json`의 checkpointer TTL로 바꿉니다. thread마다 다른 기한을 줄 수 없으면, 기한이 된 thread를 Store OS가 Agent Server API로 삭제하는 방식을 검토합니다. | P0 확인, P2 구현 |
| 배포 유형 | Serverless는 여러 고객이 함께 쓰는 DB를 쓰며 전용 백업과 고가용성이 없습니다. 따라서 staging과 production은 Dedicated로 만들고, Serverless는 합성 자료만 쓰는 P0 시험에만 씁니다. 가장 작은 Dedicated S의 DB 비용은 공개 단가 기준 월 약 200달러로 추정합니다(DB vCPU 1개 × 0.177 LSU/시간, 메모리 4GiB × 0.025 LSU/GiB·시간, 730시간으로 계산). 실행 compute와 저장 비용은 따로 청구됩니다. 백업 보관 기간과 복구 절차는 문서에서 찾지 못했으므로 LangChain에 확인합니다. | P6 배포 전 문의와 비용 승인 |
| 이전 비용 | LangSmith를 떠날 때 진행 중인 thread는 Agent Server API로만 내보낼 수 있습니다. checkpoint는 진행 중인 run의 중간 상태이고, 기존 `data_migration.py`도 checkpoint 표를 옮기지 않으므로 영향은 작다고 판단합니다. | 없음 |

장기 store(Agent 파일·기억 경로)의 위치는 이 결정에 포함되지 않습니다. 지금의 설계처럼 사용자 정의 store로 서울 DB에 직접 연결하면, Agent Server가 여전히 업무 DB 접속 정보를 갖고 서울 DB를 외부에 공개해야 합니다. 따라서 store 위치를 H8로 따로 정합니다. 권장안은 Store OS 기억 API(HTTP)를 거치는 방식입니다. 이 방식이면 매장 기억은 서울에서 Store OS가 소유하고, Agent Server는 업무 DB 접속 정보가 필요 없습니다. Deep Agents의 backend 구성으로 이 연결이 가능한지는 P1~P2에서 확인합니다.

### 16.4 H9 웹 호스팅 결정 기록(2026-11-01)

사용자는 웹(Next.js와 BFF)을 GCP Cloud Run 대신 Vercel에 배포하기로 정했습니다. api, worker, ops와 업무 DB는 현재 계획(PLAN_62)대로 GCP 서울에 두고, Agent Server는 LangSmith Cloud 시드니에 둡니다(H1). 결정 이유는 세 가지입니다. 먼저, 웹은 상태가 없고 실행 중에 `STOREOS_API_URL`과 `NODE_ENV`만 읽으며 서버 비밀 값을 쓰지 않습니다. 다음으로, api는 이미 공개 서비스(접속 범위 전체, 공개 호출 권한)이고 인가는 앱이 처리하므로 네트워크 구조를 바꿀 필요가 없습니다. 마지막으로, 서울 함수 리전, PR 미리보기 배포, 즉시 되돌리기를 Vercel이 제공하므로 웹 배포 단계(이미지 빌드, Artifact Registry, Cloud Run 반영)가 필요 없어집니다.

| 항목 | 따라오는 일 | 시점 |
|---|---|---|
| 플랜 | Hobby는 비상업용 전용이므로 Pro를 씁니다(2026-11-01 공개 요금 기준 월 20달러, 사용량 크레딧 20달러 포함). 좌석당 요금인지는 가입 전에 공식 요금 페이지로 다시 확인합니다. 가입과 결제는 사용자가 합니다. | P6 전 |
| 함수 리전 | 함수 리전을 서울(`icn1`)로 고정합니다. `icn1`이 함수 리전으로 받아들여지는지는 미리보기 배포로 확인합니다. | P6 |
| 실행 시간 | Pro 함수 실행 시간은 기본 300초, 최대 800초입니다. BFF가 대화 스트림을 중계하므로, 이보다 긴 run은 연결이 끊긴 뒤 Agent Server의 run 스트림에 다시 연결하는 처리를 둡니다. | P3 구현, P6 확인 |
| 데이터 위치 | 함수는 서울에서 실행되지만 Vercel의 로그와 빌드 인프라 위치는 확인이 필요합니다. 이 처리는 H6과 같이 D62-11의 적용 범위로 기록하며, BFF가 개인정보를 로그에 남기지 않는지 확인합니다. | P6 |
| 미리보기 분리 | 미리보기 배포에는 시험용 환경 변수(`E2E_MOCK`, `E2E_TEST_SECRET`)를 운영과 분리해 설정하고, 미리보기가 운영 api를 부르지 않게 합니다. 접근은 Deployment Protection으로 제한하며, 운영에는 시험용 환경 변수를 설정하지 않습니다. | P6 |
| 계획·인프라 변경 | PLAN_62의 Cloud Run 서비스 구성에서 web을 빼고, Terraform의 web 서비스와 공개 호출 권한, `web-deploy.yml`, 배포 관련 센서(`test_infra_spec_freshness.py`, `test_deploy_paths_exist.py`), `.infra/spec.md`를 함께 고칩니다. 이 수정은 PLAN_62의 범위이며 P6의 선행 조건입니다. | P6 전 |
| 외부 설정 | Supabase 로그인 redirect 주소, 카카오 OAuth redirect 주소, 토스 결제 도메인, DNS를 Vercel 도메인 기준으로 다시 등록합니다. | P6 |
| 빌드 설정 | Vercel은 Next.js를 자체 방식으로 빌드하므로 Docker용 `output: 'standalone'`이 필요 없습니다. 그대로 둬도 되는지는 미리보기 배포로 확인하고, `deploy/web/Dockerfile`을 지울지는 PLAN_62 수정 때 정합니다. | P6 |

이 결정으로 관리할 배포 대상은 GCP, LangSmith, Vercel 세 곳이 되며, 결제·콘솔·비밀 값 관리 지점도 그만큼 늘어납니다. 반면 GCP가 필요 없어지지는 않습니다. 현재 계획에서 api, worker, 업무 DB는 GCP 서울에 있으므로, D62-12 해제는 P6에서 그대로 필요합니다.

### 16.5 H8 장기 store 결정 기록(2026-11-03)

사용자는 P2 구현을 지시했고, 장기 기억 위치 질문에 “권장안대로해”라고 답했습니다. 따라서 Agent 파일과 장기 기억은 서울 Store OS API를 경유합니다. checkpoint는 H7대로 LangSmith 내장 DB에 둡니다. §16.2~§16.3의 H8 미결 문구는 결정 전의 이력입니다.

일반 파일·tenant store는 기존 저장 계층의 get·put·검색을 제한된 HTTP API로 연결합니다. 매니저 기억은 기존 전용 API로 저장·검색·정정·철회하며, 일반 store에서 보호된 기억 namespace를 읽거나 쓰지 못하게 합니다. Deep Agents의 파일 backend와 기존 retrieval·ledger 조립은 같은 서울 store에 명시적으로 연결합니다. Cloud의 runtime store로 자동 전환하지 않습니다.

이 결정은 새 운영 권한이나 배포 승인이 아닙니다. 실제 신원·입력 기한 원천은 P3, 도구·모델의 서비스 경로는 P4에서 연결합니다. P2의 실제 로컬 서버 검증도 합성 자료·고정 응답 모델·업무 DB 대역입니다. Cloud Postgres의 실제 저장 암호화·삭제 인수, 실제 업무 DB와 운영 배포는 별도로 확인합니다. 구현 근거는 W의 `docs/release/plan76/p2/`에 기록합니다.

## 17. 근거

- 조사 기록: [`evidence/r1_langsmith_deployment_20261031.md`](evidence/r1_langsmith_deployment_20261031.md), [`evidence/r2_engine_gateway_evals_20261031.md`](evidence/r2_engine_gateway_evals_20261031.md)
- 주요 공식 문서: [Deployment 개요](https://docs.langchain.com/langsmith/deployment), [Cloud 지역](https://docs.langchain.com/langsmith/cloud), [사용자 정의 checkpointer](https://docs.langchain.com/langsmith/custom-checkpointer), [TTL 설정](https://docs.langchain.com/langsmith/configure-ttl), [저장 암호화](https://docs.langchain.com/langsmith/encryption), [사용자 정의 암호화](https://docs.langchain.com/langsmith/custom-encryption), [AES 암호화](https://docs.langchain.com/langsmith/aes-encryption), [Cloud 배포 유형](https://docs.langchain.com/langsmith/cloud-platform-features), [요금](https://www.langchain.com/pricing), [Vercel 함수 리전](https://vercel.com/docs/functions/configuring-functions/region), [Vercel 함수 제한](https://vercel.com/docs/functions/limitations), [Vercel 요금](https://vercel.com/pricing), [Vercel Hobby 조건](https://vercel.com/docs/plans/hobby), [사용자 정의 인증](https://docs.langchain.com/langsmith/custom-auth), [사용자 정의 라우트](https://docs.langchain.com/langsmith/custom-routes), [MDA 개요](https://docs.langchain.com/langsmith/managed-deep-agents-overview), [MDA 이전 안내](https://docs.langchain.com/langsmith/python/managed-deep-agents-migrate), [Engine](https://docs.langchain.com/langsmith/engine), [Engine 수정 검증](https://docs.langchain.com/langsmith/engine-fix-validation.md), [Engine self-hosted](https://docs.langchain.com/langsmith/engine-self-hosted.md), [LLM Gateway](https://docs.langchain.com/langsmith/llm-gateway.md)
- W 코드: `src/infrastructure/agents/deep_agent_assembly.py`, `agents/manager_agent.py`, `composition/manager_agent.py`, `agents/tick_driver.py`, `runtime/checkpointer.py`, `agents/store_seam.py`, `agents/model_seam.py`, `evaluation/agent_server.py`, `evaluation/replay_auth.py`, `composition/runtime.py`, `infra/terraform/modules/runtime/main.tf`, `langgraph.eval.json`
- W 문서: `MEMORY.md`, `docs/design/store-os-autonomous-redesign-20261015.md`, `docs/plans/PLAN_34_production_runtime_deployment.md`, `docs/plans/PLAN_62_production_platform_v2.md`, `docs/operations/GCP_ENVIRONMENT_STATUS.md`
