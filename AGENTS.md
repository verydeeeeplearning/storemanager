# AGENTS.md

## Harness Engineering Playbook
참조는 2계층이다: **playbook = agent 1차(라우팅·액션), handbook = 2차(심화 맥락).**

- **1차 — playbook**: LangGraph/deepagents harness 작업 시 `archive/reference/Langchain/playbook/lookup.yml`을 **먼저** 열어 task 키(예: `hitl_resume`, `approval_outbox`, `eval_promotion`, `sandbox_execution`, `model_gateway`, `capability_harness`)에 대응하는 card·checklist·pytest 명령을 찾는다.
- card를 연 뒤 **`local_contract_refs`에 열거된 모든 경로를 코드 수정 전에 반드시 연다.** refs 미개봉 상태로 구현을 시작하지 않는다.
- playbook card·checklist는 **advisory**다. Store OS local contracts/tests/plans가 항상 우선한다(충돌 시 Store OS wins).
- **2차 — handbook**: 패턴의 Why/How가 불확실하거나 새 harness 도메인(loop engineering, deepagents subagent 설계, context/memory, eval architecture, sandbox isolation 등)에 처음 진입할 때, `lookup.yml`의 `handbook_routes`에서 해당 topic의 챕터를 찾아 `archive/reference/Langchain/playbook/handbook/`(109장, 시작점 `handbook/handbook-map.md`, `core` tier 우선)를 심화 참조한다. agent-building 지식은 비교적 최신이라 모델 weight에 충분치 않을 수 있으므로 이 참조가 중요하다.
- 핸드북에서 `[contract: <path>]`/`[src: <article-slug>]` 인용 토큰이 붙은 주장만 구현 근거로 쓴다. 토큰 없는 문장은 패턴 영감으로만 취급한다.
- **공식 API 검증은 라이브로**: `docs_link_only` 항목(`docs/llm.txt`·`source-map/docs-map.jsonl`의 930개 외부 URL)은 **discovery 전용**이며 로컬에 캐싱돼 있지 않다(resolve 불가, `validate_playbook.py` warning 참고). LangChain/LangGraph API·설정·시그니처 확인이 필요하면 **context7 MCP**(`resolve-library-id` → `query-docs`)를 1차로, 없으면 WebFetch로 공식 docs를 직접 확인한다. `docs_link_only`를 API/security/구현 근거로 인용하지 않는다.

## LangChain Ecosystem 우선 (규약 — 코드로 강제)
> **우리는 LangChain 생태계 위에서 개발한다.** 이것은 선호가 아니라 이 레포의 전제다.
> `langchain` · `langgraph` · `langchain-core` · `deepagents` · `langchain-deepseek` ·
> `langchain-mcp-adapters` · `langchain-tavily`가 `pyproject.toml`에 하한과 함께 고정돼 있다.
> 강제 센서: **`test/harness/test_langchain_ecosystem.py`**(상시 GREEN, 마커 없음).

1. **생태계가 이미 푼 문제를 다시 풀지 않는다.** 구조화 출력·출력 파싱·에이전트 루프·
   도구 바인딩·체크포인팅·HITL interrupt는 전부 프레임워크 계약이 정본이다.
   - 구조화 출력 = `langchain.agents.structured_output`의 **`ToolStrategy`**.
     모델 응답에서 JSON을 손으로 긁는 파서를 새로 쓰지 않는다.
   - 🔒 **파싱은 LangChain 쪽으로 한다 — provider native(`ProviderStrategy`)를 쓰지 않는다**
     (결정 2026-08-15). 텍스트 모델은 **DeepSeek**(`ChatDeepSeek`)이고, provider별 구조화
     출력 방언에 기대면 provider를 바꿀 때 파싱 계약이 함께 깨진다. NVIDIA→DeepSeek 전환
     (PLAN_44)을 이미 겪은 레포에서 이건 가정이 아니라 경험이다.
     실측: `create_agent`가 실제로 보는 모델은 게이트웨이 wrapper(`GatewayBoundModel`)이고
     그 `.profile`은 `None`이라 `AutoStrategy`는 **지금도** `ToolStrategy`로 떨어진다 —
     결정과 현 동작이 일치한다(`ChatDeepSeek`은 게이트웨이 뒤라 프레임워크가 보지 않는다).
   - 우리 쪽 일은 **그 계약을 만족시키는 것**이다. 예: 게이트웨이 뒤의 `BaseChatModel`은
     `bind_tools`가 **스키마**를 받고 응답이 `tool_calls`를 실어야 `ToolStrategy`가 성립한다.
     이름만 실어 보내면 루프가 수렴하지 않는다(PLAN_46 F-11·F-12 실측).
2. **경계는 우리 것, 메커니즘은 생태계 것.** privacy·예산·인가·감사·RLS는 Store OS 포트가
   소유한다(`ModelGatewayPort`·`ToolPolicyGateway`·outbox). 프레임워크를 그 **안쪽**에 두되,
   프레임워크가 요구하는 계약을 **깨지 않는다**. 둘이 충돌하면 계약을 넓힌다 — 필드를
   지어내거나 프레임워크를 우회하지 않는다(`model_route`의 `review` 확장이 그 선례).
3. **API는 항상 라이브로 확인한다.** 모델 weight의 LangChain 지식은 낡는다.
   **context7 MCP**(`resolve-library-id` → `query-docs`)가 1차, 없으면 공식 docs WebFetch.
   설치본을 직접 만져보는 것(`uv run python -c ...`)이 가장 강한 증거다 — 문서보다 우선한다.
4. **버전은 실제 설치본과 맞춘다.** `pyproject.toml` 하한 ≠ 설치본이면 조사 결론이 통째로
   틀린다. 확인은 **반드시 `uv run`으로** 한다(맨 `python`은 다른 인터프리터일 수 있다 — 실측).
5. **평가도 관측도 = self-host Langfuse 하나.** (결정 2026-08-15, 2차 개정)
   평가는 기존 `src/domain/interfaces/ports/eval_automation.py` 포트 **뒤의 어댑터**로
   들어간다 — 평가·승격 개념을 복제하지 않는다(승격 게이트 소유자는 PLAN_11).
   - **트레이스 싱크도 Langfuse로 단일화했다.** 처음엔 "관측=LangSmith(hosted),
     평가=Langfuse"로 갈랐으나, 그러면 이 문서가 스스로 경고한 상태가 된다 —
     *싱크가 둘이면 국외이전 표면이 두 배다.* Langfuse를 self-host로 고른 이유가 정확히
     그것을 피하려는 것이었으므로 hosted LangSmith 목적지를 접었다.
   - **메커니즘은 안 바꿨다.** PLAN_29의 자산은 LangSmith가 아니라 **OTel 경로**
     (`OtelTraceExporter` + `prepare_trace_export`의 fail-closed redaction)다.
     목적지만 self-host Langfuse OTLP(`/api/public/otel/v1/traces`)로 돌렸다.
   - 🔒 **싱크를 바꾸는 것이 내보내는 정보를 넓히는 구실이 되면 안 된다.** 속성 이름만
     바꿨고(`langsmith.*` → `storeos.*` + 매핑 필드 `langfuse.session.id`) 필드 집합은
     동일하다. Langfuse가 `langfuse.user.id`를 읽지만 **우리는 주지 않는다** —
     `actor_id`는 이전에도 지금도 나가지 않는다. `test_trace_schema.py`가 이를 고정한다.
   - 🔒 **OTLP 인증은 `LANGFUSE_*`에서 파생한다.** `OTEL_EXPORTER_OTLP_HEADERS`에 손으로
     넣으면 같은 키가 두 출처가 되고, 갱신 때 한쪽만 바뀌면 트레이스가 **조용히 401**로
     죽는다(배치라 예외가 안 난다). 명시 env가 있으면 그것이 이긴다(다른 collector 경로).
   - **LangSmith는 제거했다**(2026-08-15, 사용자 지시). `LangSmithTracer`·`build_langsmith_tracer`·
     전용 테스트·`LANGSMITH_*` env·CI 시크릿·`pyproject` 직접 의존이 전부 사라졌다.
     `RuntimeTracePublisher`는 이제 fan-out이 아니라 **단일 싱크 export**다.
     - ⚠️ `langsmith` **패키지 자체는 남는다** — LangChain의 전이 의존이라(`langchain_core`가
       쓴다) 제거할 수 없다. 우리가 지운 것은 **우리 배선**이다. 직접 의존 목록
       (`test_langchain_ecosystem._ECOSYSTEM`)에서는 내려갔다.
     - 배포 시크릿은 `LANGSMITH_API_KEY` → `LANGFUSE_SECRET_KEY`로 교체됐고, 운영
       runtime env는 `OTEL_EXPORTER_OTLP_ENDPOINT`(+`LANGFUSE_PUBLIC_KEY`)를 받는다.
       실제 운영 Langfuse 인스턴스 배포는 **PLAN_34**가 소유한다 — 그전까지 prod
       readiness의 trace sink 조건은 fail-closed다.

> 이 레포의 코딩 에이전트(Claude Code / Codex) 공통 지침. Claude Code는 CLAUDE.md(→ 본 파일 import)로 읽는다.
> 단일 출처: 테스트 운영 규칙은 `e2e/SSOT.md`(웹 E2E) + 루트 `TESTING.md`(Agent Kernel).

## 프로젝트 개요
- 제품: **내 가게 매니저 (Store OS)** — LangGraph outer runtime 기반의 자영업 운영 OS. bounded LangChain inner agent, propose-only soft memory, MON-03 async Deep Agents, reviewed MCP와 approved-outbox remote sandbox가 active runtime에 연결돼 있다. 상세: `docs/specs/`, `docs/plans/`.
- M5 status: MON-03 async dossier Deep Agents lifecycle is active; general-purpose Deep Agents remains planned/contract-only.
- 표면(Phase 1): Next.js 웹 대시보드 + 모바일웹(매직링크). 백엔드: FastAPI + LangGraph active runtime + MON-03 Deep Agents lifecycle. 상태: Supabase.
- **PLAN_39 status: M0.1~M6 production code path implemented; 최종 local gates와 external rollout evidence는 `PLAN_39`/`TESTING.md`를 따른다.**
- 패키지매니저: pnpm(웹) / uv(백엔드 — `uv sync --frozen --group dev`, `uv.lock` 고정). 개발 서버: `pnpm dev` (http://localhost:3000)
- Next.js 웹·모바일웹과 Expo 직원앱의 **정적 제품 프로토타입**, store-scoped 비실행 proposal API/검토함, Playwright critical flow가 구현돼 있다. 실 capability read model·runtime 실행승인·push/native 배포는 아직 미완료다. 백엔드 커널(`src/`)은 mid-flight다 — 아래 "구현 실행" 참조.
- ⚠️ **프론트는 웹앱 하나다(2026-08-16 결정 · 2026-08-17 예외 조항 삭제).** 마이파이소 제품 표면은 **전부 `web/`** 다 — **직원(F그룹) 표면 포함**. `archive/mobile/`(Expo)은 **동결이지 삭제가 아니다**: 61 tests가 회귀 센서로 계속 돌지만 **더 만들지 않는다**. 포기한 것 = 푸시·오프라인 큐, 얻은 것 = **인앱결제 심사 리스크 소멸**. 이는 `docs/application/10_플랫폼_전략/11` §3("Expo가 기본")에서의 **명시적 이탈**이며 근거·대가는 `PLAN_49` §0.2 에 있다.
  - 🔴 **2026-08-17 정정 — 구 조항 *"직원 표면은 `archive/mobile/`이 소유한다"* 는 실물 없는 약속이었다.** 설계상 직원 화면은 8장(`A-INVITE`·`A-SHOME`·`A-SYNC`·`A-SCHK`·`A-SSCHED`·`A-SMORE`·`A-SATT`·`A-INCIDENT`)인데 `archive/mobile/`은 **라우트 2개**(`app/index.tsx` 1,592줄에 전 기능 압축 + `_layout`)뿐이다. 오프라인 큐·staff-actions 라이브러리는 실재하나 **화면은 소유하고 있지 않았다.** 그 조항의 근거로 적힌 *"웹 설계 정본에 직원 화면이 없다"* 는 플랫폼 논거가 아니라 **설계 공백**이므로 플랫폼을 가르는 사유가 되지 못한다.
  - ⚠️ **직원 웹 화면의 설계 정본은 여전히 없다.** `_설계브리프` §4.1이 *"직원(F그룹)은 모바일 전용이므로 웹버전에서 제외"* 로 못박아 웹 데모 26장이 전부 점주다. 구현 전에 앱 디자인(`A-SHOME` 등)을 웹 폼팩터로 옮기는 판단이 선행된다.
- ⚠️ **`/ops`·`/onboarding` 은 마이파이소 표면이다.** 구 `[surface]` 프로토타입의 AgentOps·연결요청은 각각 **`/agent-ops`·`/store-onboarding`** 으로 옮겼다(2026-08-16). Next 는 정적 라우트가 동적 `[surface]` 를 이기므로 같은 이름의 정적 라우트를 새로 만들면 구 표면이 **조용히 도달 불가**가 된다 — `web/lib/surfaces.test.ts` 의 섀도잉 센서가 이를 막는다.

## 팀 구성 / R&R (Role) — 단일 출처
> 회의록·TODO·기여 귀속에서 쓰는 **인명·역할의 정본**. 회의록 작성(`/meeting-notes`)·투두 추출(`/todo-extract`)은 이 표를 기준으로 화자/담당자를 보정한다(음성인식 인명 오류 교정 포함).

| 멤버 | 역할 | 책임 범위 |
|---|---|---|
| 김태환 | PM · AI/에이전트 설계 | 제품 철학·비전, 에이전트/RAG 아키텍처, **SSOT 문서 작성**, 협업 리듬·PM |
| 김민수 | Main SWE · 앱 아키텍처 | 소프트웨어/앱 아키텍처, 지식관리(Outline) |
| 황동건 | Biz/GTM · 기획/브랜딩/UIUX | 와이어프레임·프로토타입, 브랜드 네이밍/디자인 철학 |
| 홍진영 | 데이터 · 인프라 주도 (2026-06-28 합류) | 데이터 파이프라인/저장소, 레포·CI/CD·파이프라인, 데브옵스/인프라 구축 |

**회의록 / To-Do 운영**
- 회의 녹취 → 표준 회의록: `/meeting-notes` (포맷·규약 정본 = `.claude/skills/meeting-notes/SKILL.md`). 산출 = `docs/회의록/회의록_<YYYYMMDD>.md`.
- 회의록 → 액션아이템 누적: `/todo-extract` (포맷·규약 정본 = `.claude/skills/todo-extract/SKILL.md`). 산출 = `docs/회의록/TODO.md`(단일 누적 파일).
- 회의록·녹취·TODO 자산 위치: `docs/회의록/`.

## 코드베이스 Memory MCP
- `.mcp.json`에 `codebase-memory-mcp`가 등록되어 있다. Codex/Claude 세션 재시작 후 MCP 도구가 보이면, 코드 탐색·영향도 파악·아키텍처 질문에는 `search_graph`/`query_graph`/`trace_path`/`get_architecture`를 우선 사용해 repo graph memory를 조회한다.
- 현재 로컬 인덱스는 한글/공백 경로 이슈를 피하려고 `C:\Users\aquap\AppData\Local\codebase-memory-mcp\store-os-repo` junction 기준으로 생성했다. 코드 변경이 많으면 `index_repository`를 다시 실행한다.
- graph memory는 탐색 가속용이다. Store OS 정본은 여전히 `AGENTS.md`·`docs/HARNESS_PROTOCOL.md`·`PLAN_00/25`·해당 PLAN·테스트이며, 공식 API/보안/구현 근거가 필요하면 위 playbook 규칙대로 라이브 공식 docs를 확인한다.

## 개발 프로토콜 (정본)
> 백엔드 커널을 구현하는 모든 개발자(사람·Claude Code·Codex)의 **단일 작업 규약**. TDD 사이클·다음 작업 찾기 4단계·Phase 분할·품질 게이트·문서 충돌 위계·Clean Architecture/미러/contract 강제는 아래 정본을 따른다. (다른 개발자가 clone만으로 동일하게 일하도록 repo로 이식한 정본 — 개인 global 설정에 의존하지 않는다.)

@docs/HARNESS_PROTOCOL.md

## 구현 실행: 상태 & 다음 작업 (Execution — Status & Next Action)
> **백엔드 구현 착수 전 필독.** AGENT는 이 섹션 → `docs/plans/PLAN_00_index.md`(레지스터) → `docs/plans/PLAN_25_phase1_wbs.md`(WBS) 순으로 읽어 "지금 무엇을 할지"를 결정한다.

**현재 상태**: Phase 1 **mid-flight**, Phase 2 **In Progress**. 기반·드라이버·MVP capability·크로스커팅 readiness/security/observability와 PLAN_39 M0.1~M6의 production code path가 구현됐다. 실제 Cloud Run/Scheduler/Supabase/외부 endpoint rollout은 외부 자원·secret 설정과 배포 run evidence가 별도로 필요하다. **정확한 활성 상태의 정본은 `PLAN_00_index.md §1.1 Active Plan Registry`(`implementation_status` 열)** 다. `test/`의 `@pytest.mark.awaiting_impl` RED 스텁이 남으면 그것이 다음 실행 spec이다. ⚠️ **`pytest`가 전부 통과해도 hosted rollout 완료를 뜻하지 않는다.**

**다음 작업을 찾는 절차(결정론적)**:
1. `PLAN_00_index.md §1.1 Active Plan Registry` → `gate_status=Blocking` 행의 `blocking_gate`/`next_action`에서 **현재 차단 게이트**를 확인.
2. `PLAN_25` 상단 `▶ 다음 실행 작업`(현재 포인터) → `§3 주차별 To-Do`에서 현재 주차의 미완 작업(`W1.x …`)을 고른다. 순서는 `PLAN_00 §6` / `PLAN_25 §2` 종속 그래프를 따른다.
3. 해당 작업의 상세 PLAN(예: `PLAN_01_foundation.md` Phase N)에서 **RED 테스트 경로 → GREEN 구현 파일**을 따른다. TDD: RED→GREEN→REFACTOR + 품질게이트. 구현은 항상 `ports` 패키지(포트)에만 의존(Clean Arch).
4. 남은 RED는 `pytest -m awaiting_impl`로 확인. 구현 시 마커를 제거하며 GREEN 전환.

**현재 진입점(요약 — 정본 순서는 `PLAN_25` 상단 `▶ 다음 실행 작업`)**:
- **완료된 선결**: Sprint 0 포트 계약 동결, `PLAN_27` Tasks 0–7 계약/센서, `PLAN_01`·`PLAN_02` 기반, MVP 4개 capability seam + real PG 배선(EXE-01·MON-03·PEO-01·MON-02), `PLAN_28` readiness manifest baseline/self-check, `PLAN_29` observability/readiness entries, `PLAN_06` active security/privacy/eval/quality gates. **PEO-02(PLAN_35)** 도메인+분류기+persistence+notify+e2e GREEN(2026-06-25). **LAB-01(PLAN_36)** calc+persistence+real adapter loop GREEN, W0.5 노무사법 게이트 해제(2026-06-25). FastAPI api container(`src/infrastructure/api/main.py`) + composition root(`src/infrastructure/composition.py`) 신설. State Plane 실어댑터(PostgresStateRepository·OutboxService·GucTenantScope) 로컬 Postgres 배선(373 tests). ModelGateway text provider는 **DeepSeek ChatDeepSeek** 로 전환(PLAN_44 Phase 4, 2026-08-14; 당시 모델명 `deepseek-chat` → **2026-08-19 정식 ID `deepseek-v4-flash` 로 교체**. `deepseek-chat`·`deepseek-reasoner` 는 레거시 별칭이고 **둘 다 v4-flash 로 해소**돼, 이름만 다른 두 슬롯이 같은 모델이 되면서 근거대조가 자기검토가 돼 있었다 — 실측); OpenAI는 OKF 임베딩·비전에만 유지. MON-03 BizinfoDriver 실배선·live 검증 완료.
- **현재 차례**: PLAN_39 M0.1~M6 구현과 local technical gate는 complete다. **⚠️ 2026-08-14 PLAN_44로 에이전트 실행 층이 제거됐다.** `/tick` 엔드포인트와 인증·drain 가드는 존치하나 `tick_runner`가 없으면 503으로 fail-close 한다. 존치 골격(ToolPolicyGateway·approval/outbox 원자성·RLS·checkpointer·durable budget·run queue)은 무손상이며, 실행 층 재배선은 **PLAN_45(도너 이식)** 가 소유한다. PLAN_45 **Phase 1·2·4 완료**(2026-08-14): 권위 경계 접합부 4종(`src/infrastructure/agents/*_seam.py`)이 도너의 집행·알림·모델·검색을 승인·outbox·ModelGateway·ToolPolicyGateway 뒤로 돌리고, 도너 엔진 94파일 + 자체 스위트 614 tests가 `src/{domain,application,infrastructure}/agents/`·`test/{unit,integration,e2e}/agents/`에 착지했다. **Phase 3.0~3.3 완료**(2026-08-14): `/tick`의 `GraphDriver` 자리에 도너 그래프가 배선됐다 — `AgentGraphDriver`(삭제된 driver에서 INV-1 3분기만 복구)·`build_agent_tick_driver`(run별 identity·정책·예산을 `RunContextResolver`로 적재, 승인 resume 결속). ModelGateway 포트를 확장해 **도구 호출 채널**을 열었다(`ModelResult.tool_calls`, 기본 `()`라 BLOCK이 도구 호출을 흘리지 않는다) — ReAct는 모델이 도구 호출을 돌려주지 못하면 툴이 한 번도 발화하지 않는다. 그 경고는 실제로 실현돼 있었고(2026-08-15 재현, PLAN_46 F-11: 채널은 열렸지만 채우는 production 코드가 0건이었다), **PLAN_46 Phase 3B에서 해소됐다** — `ModelRequest.tool_schemas`(1급 계약)로 도구 스키마가 흐르고, 게이트웨이가 **redaction 뒤·admission 앞**에 payload로 합류시키며(예산이 스키마를 센다), `deepseek_provider`가 `bind_tools` 후 3-튜플을 돌려준다. 구조화 출력은 별도 수정 없이 함께 풀렸다 — `ToolStrategy`가 스키마를 합성 툴로 바꿔 같은 채널을 타기 때문이다. `/tick`은 `driver_kind: "agent"`를 보고한다. ⚠️ **지시 매핑은 `mon03`뿐이다**(`agents/instructions.py`) — capability 카탈로그에서 deep agent 계약을 선언한 것이 mon03뿐이고, 나머지(`exe01`·`lab01`·`peo01`·`peo02`)는 매핑 없이 fail-closed 한다. `lab01`은 노무사 Ed25519 검수 게이트라 임의 전환 금지. MCP는 Phase 5가 소유한다. 도너에는 `tenant_id`·RLS·outbox·멱등·승인 개념이 **없으므로**(전 트리 grep 0) 도너 저장소·체크포인터 경로(`persistence/postgres.py`)는 의도적으로 착지시키지 않았다. 검증 수치의 정본은 `PLAN_25` 상단 **측정 근거**(최신 clean full run)다 — 본 문서에는 라이브 수치를 중복 기록하지 않는다. 잔여는 `lab01_calc_accuracy`·`lab01_eligibility_exposure` exact review target에 대한 독립 노무 전문가 Ed25519 서명과 protected GitHub `production` environment/GCP WIF·Secret Manager·실 tenant baseline을 입력한 실제 hosted rollout이다.
- **남은 구현 묶음**: `PLAN_32` OKF Knowledge Plane 잔여(A7 임베딩 dim 동결·A10 인입 e2e·전14법령 대량적재·운영 GCE 배포 — **실어댑터와 P0 confirmation은 완료**), ~~F-D /tick 실배선~~(✅ PLAN_38 Phase 4~7), ~~운영 표면 하드닝~~(✅ Phase 8), ~~§6 보안 동적검증~~(✅ Phase 9 — vision sanitizer·KP RLS·Cypher lock-in·동시성 2026-06-27), ~~LangSmith/OTel real sink/exporter~~(✅ 2026-08-15 — 싱크를 self-host Langfuse로 단일화하고 프로덕션 조립으로 실 span 관통 검증. 잔여=운영 인스턴스 배포, PLAN_34), 카카오·POS 실배선(PLAN_37·PLAN_02), PLAN_34 Cloud Run/Scheduler/CI 실제 rollout, ~~PLAN_38 F-J~~(✅ evidence closeout 2026-07-17 — PLAN_38 잔여 0). PLAN_35 잔여=실 read model web 표면. PLAN_36 개발측 잔여 없음(2026-07-17 정정 — 잔여=독립 노무 검수 Ed25519 서명뿐). PLAN_37 amendments overlay(EXE-01 사진재설계·문의하기·카카오 부분개방·온보딩 동의). Phase 2 `PLAN_08`–`PLAN_23`은 In Progress이며, 특히 실제 실행승인은 approval-linked outbox+resume 원자 계약 전까지 제품 표면에서 fail-closed다. Phase 2는 현재 Phase 1 완료 게이트로 세지 않는다.
- **계획 문서 범위**: 계획 문서는 번호상 `PLAN_43`까지 존재한다(정본=`PLAN_00 §1.1.1`). "남은 plan"은 번호가 아니라 `PLAN_00 §1.1 Active Plan Registry`의 `implementation_status`/`gate_status`와 `PLAN_25` 현재 포인터로 판단한다.

🔴 **배포를 이어받는 경우 `docs/operations/HANDOFF_20260819_GCP배포.md` 를 먼저 읽는다.**
차단 3건이 그 문서에 정리돼 있다 — ① `.env.bak.20260815` 이 추적 파일로 `origin/main` 에
있고 현행 키 15개와 해시가 같다(회전 전 배포 금지) ② 인입·파기 워커에 Cloud Run Job 이
없어 업로드가 조용히 큐에 쌓인다(PLAN_34 A.12) ③ LAB-01 게이트 2건은 사람 서명이다.
①·②는 각각 `test/security/test_no_secret_files_tracked.py` ·
`test/unit/deploy/test_backend_deploy_workflow.py` 가 센서로 등재하고 있다.

**사람 개입 필요(작업 전 확인)**:
- `PLAN_00` C4 가격: ✅ **운영 중 결정**(2026-06-26) — 최종 가격 숫자는 출시·운영하며 확정, 현 시점 비차단. cost 게이트는 잠정값으로 진행.
- `PLAN_25` W0.4 개인정보보호법 입력: **직원 동의문서 = 사용자 전달 → 반영**(2026-06-26, 동의 문구·범위는 개발 결정사항 아님). 개발측 잔여 = 목적 제한·retention/redaction 메커니즘.
- `PLAN_25` W0.5 노무 검토: ✅ 노무사법 검토 완료(2026-06-25) — LAB-01(PLAN_36) 착수 게이트 해제. 세무(MON-01)는 Phase 2 착수 전 법무 확인 필요(현재 비차단).
- `PLAN_36` LAB-01 출시 검수: **사람 확인 필수** — 2026 실 요율·공휴일·5인 분기 계산 정확도(`lab01_calc_accuracy`)와 연차/퇴직금 자격 임계 및 점주 노출(`lab01_eligibility_exposure`)은 노무 전문가가 maker와 독립적으로 승인해야 한다. 코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 임의로 바꾸면 안 된다.
- `PLAN_25` W0.6 인프라/시크릿 결정: ✅ 결정됨(2026-06-25) Supabase=Seoul, ~~LangSmith=hosted~~ → **트레이스 싱크=self-host Langfuse로 개정(2026-08-15, 위 §5)**, RBAC=전원 Admin, env=`.env.example`. LangSmith project 콘솔 셋업·service key 발급은 **더 이상 차단 항목이 아니다**(어댑터는 비활성 존치). 잔여=Supabase 콘솔 실셋업.
- `PLAN_32` ✅ AGE GO 확정(2026-06-25): self-host PG16+AGE+pgvector 전용DB·인입 Cloud Run Job(PLAN_34 A.12).
  ✅ **AGE 실설치 confirmation 완료(2026-08-15 실측)** — `storeos-kp-db`에서 `age 1.5.0`·`vector 0.8.3` 확인. `AgeOKFAdapter` + 실 kp-db 통합테스트 GREEN이므로 이 P0는 이미 닫혀 있었다(레지스터 `gate_status=Open`).
  잔여: **A7 임베딩 dim 동결은 지금 닫을 수 없다** — 계획서가 정한 동결 조건이 "운영 목표(in-VPC KURE/Vertex 등) A/B 후"인데 그 대상이 아직 없다. OpenAI 변형끼리만 비교해 **비가역 동결**을 확정하면 운영 전환 때 되돌릴 수 없다. in-VPC 후보가 생긴 뒤 측정한다.
- `PLAN_34` 배포 사인오프: Cloud Run/Scheduler/Supabase Seoul/env/secrets, Discord notify-only, auto-deploy/prod-preview 정책.
- `PLAN_37` 카카오 알림톡: 비즈니스 채널·알림톡 템플릿 심사·비용. 파일럿=근무·출퇴근·업무지시 알림만 개방 방침.
- `PLAN_25` W8/W13 파일럿 현장 확인: 3개 매장/청춘로 커피 피드백과 출시 판단.

**빌드 순서**: PLAN_01 → PLAN_02 → (PLAN_03·04·05·05B 병렬) → PLAN_06(상시·출시게이트). Phase 1 신규(2026-06-25): PLAN_35(PEO-02 출퇴근)·PLAN_36(LAB-01 노무)는 PLAN_01·05 이후 병렬 착수 가능. PLAN_37(amendments overlay)은 기존 EXE-01·PEO-01·카카오 UX 개정. 전체 Phase 1 범위 정본=`PLAN_25`+`PLAN_00 §1.1`. dev-day·critical path·마일스톤(M1~M6)은 `PLAN_25`.

## E2E 컨트롤 (항상 참조)
> 이 섹션이 하네스의 컨트롤 표면이다. E2E 작업 시 이 트리거를 사용한다. 규칙 상세는 각 SSOT.

### A. 웹 E2E (Playwright) — 사용자 critical flow
**결정론적 트리거 (누구나/CI):**
- `pnpm run e2e:test` — 전체 웹 E2E(센서) · `pnpm run e2e:test:burn` — burn-in · `pnpm run e2e:selftest` — 앱 없이 킷 스모크 · `pnpm run e2e:install` — 브라우저 설치

**🔒 실행에 필요한 env — 외부 시크릿이 아니다(2026-08-16 정정).** `E2E_TEST_SECRET` 은
`/api/test/session` 이 **자기 env 와 대조하는 대칭 로컬 값**이고 `E2E_USER_EMAIL` 은 임의
문자열이다(`body.email ?? 'e2e-user'`). 발급받을 곳이 없으므로 그냥 정하면 된다 —
이걸 "시크릿이라 못 만든다"로 오해해 spec 을 작성해 두고 한 번도 돌리지 않은 적이 있다.
```bash
E2E_MOCK=1 E2E_TEST_SECRET=local-only E2E_USER_EMAIL=e2e@local.test npx playwright test --project=setup --project=chromium
```
게이트는 `NODE_ENV !== production` + `E2E_MOCK=1` 이라 prod 에서는 404 다.

🔴 **`web/.env.local` 이 이 스위트를 죽이던 것을 막아 뒀다**(2026-08-20 실측). §C·§D 를
따라 그 파일에 `STOREOS_API_URL` 을 넣으면 `shouldServeFixture` 규칙상 fixture 가 꺼져
**65건이 실패**했고, 그 실패는 제품 결함처럼 생겼다(파일을 치우면 90 passed — A/B 확인).
gitignore 대상이라 CI 에는 없으니 **같은 커밋이 기계에 따라 초록도 빨강도** 됐다.
`playwright.config.ts` 의 `webServer.env` 가 그 값을 빈 문자열로 덮어 의존을 끊는다 —
`test/unit/test_live_e2e_harness_contract.py` 가 그 한 줄을 고정한다. 실 백엔드를 타는
스위트는 §E 로 따로 있다.

⚠️ **그 방어는 Playwright 가 *직접 띄운* 서버에만 걸린다**(2026-08-23 실측). 로컬은
`reuseExistingServer: !CI` 라 :3000 에 떠 있는 것이 **무엇이든 채택**하고, 재사용 경로는
`webServer.env` 줄을 통째로 건너뛴다. §D 로 `pnpm dev` 를 띄워 확인한 뒤 그 서버를 남기면
그것이 `.env.local` 을 들고 있으므로 **89건 중 72건이 제품 결함처럼 실패**한다.
셸을 죽여도 Next 자식은 안 죽으니 포트로 확인해라 — 있으면 PID 로 종료한다.

```bash
netstat -ano | grep ":3000.*LISTENING"
```

🥇 **판별은 실패 비율로 한다.** 좁은 변경이 무관한 spec 을 80% 넘게 죽이면 그것은 코드가
아니라 환경이다. 개별 실패를 읽기 전에 이것부터 물어라.

🔴 **`next build` 와 `pnpm dev` 를 번갈아 돌리면 Turbopack 캐시가 깨진다** (2026-08-25 실측).
같은 `web/` 안에서 빌드와 dev 서버(그리고 데모용 :3200 dev 서버)를 섞어 돌리자
`.next/dev` 의 turbo-tasks 백엔드가 **패닉**했다:

```
thread 'tokio-runtime-worker' panicked at turbopack/.../operation/mod.rs:966:13:
Every task must have a task type TaskGuard { ... }
```

⚠️ **증상이 원인을 안 닮는다.** 테스트 쪽에는 `POST /api/test/seed` 의 `read ECONNRESET`
으로만 보이고, **매번 다른 테스트**에서 하나씩 터진다 — 딱 "플래키" 처럼 생겼다. 더 진행하면
dev 서버가 아예 못 뜨고 `Timed out waiting 120000ms from config.webServer` 로 끝난다.

🔒 **그 `ECONNRESET` 을 재시도로 삼키지 마라.** 한 번 그렇게 고치려다 되돌렸다 — 그것은
전송 잡음이 아니라 **dev 서버가 죽어 가고 있다는 신호**였고, 재시도는 그 신호를 정확히
지웠을 것이다([[red-gate-hides-defects]]).

⚠️ **증상 얼굴이 하나 더 있다: 테스트 표면이 404 를 준다** (2026-08-26 실측).
`pnpm --dir web build` 뒤에 dev 스위트를 돌리자 `POST /api/test/session` 이 **404**,
`POST /api/test/seed` 는 **매번 다른 테스트에서** `ECONNRESET` 였고 dev 서버 쪽에
`⨯ uncaughtException: Error: aborted` 가 찍혔다. 404 는 게이트(`E2E_MOCK`)가 닫힌 것처럼
읽혀서 **env 를 의심하게 만든다** — 실제로 `.env.local` 과 `webServer.env` 둘 다 `1` 이었다.
범인은 `web/.next` 안에 프로덕션 산출물(`BUILD_ID`·`export-marker.json`)과 `dev/` 가 섞인 것이다.
🥇 `web/.next` 를 지우면 낫는다(실측: 174/175 → **175/175**). **빌드는 항상 맨 마지막에** 돌린다.

🥇 **스위트는 하나씩, 사이에 빌드를 끼우지 말고 돌린다.** 그렇게 하면 깨끗하다(실측:
같은 커밋이 섞어 돌릴 때 2/6 실패, 단독으로 돌릴 때 131 전부 통과). 이미 깨졌으면
`web/.next` 를 지우고 다시 만든다.

**에이전트 트리거 (슬래시 커맨드/프롬프트):**
- `/e2e-plan <flow|설명>` — 계획서 생성 · `/e2e-gen <spec>` — spec 생성 · `/e2e-heal [test|PR|run-url]` — 실패 수정

### B. 백엔드 Agent Kernel 테스트 (pytest) — PLAN_01·06 + 각 capability Phase 5
**결정론적 트리거 (repo 루트에서):**
- `pytest` — 전체 커널 테스트(센서) · `pytest -m "not awaiting_impl"` — 지금 도는 것만(하네스 self-check) · `pytest -m security` — 침투/회귀 · `pytest -m readiness` — 출시 게이트(SPEC §18)

**무엇을 테스트하나(플랜 정렬):** 도메인 불변식·write-path 상태머신(PLAN_01 P1) · RLS 격리·복합FK(P2) · 권한상승 차단(P3) · kernel/HITL resume(P4) · RBAC 매트릭스·승인모델(P5) · outbox 멱등(P6) · OKF adapter(P7) · PII/trace redaction·prompt injection·autonomy guardrails·eval→promotion·cost·readiness(PLAN_06) · capability 루프(EXE-01·MON-03·PEO-01·MON-02 각 `test/e2e/test_*_loop.py`). 상세 매핑: `TESTING.md`.

**계층 분담(중요):**
- `e2e/` (Playwright) = **웹 UI 표면** 센서. PLAN_23 대시보드(Phase 2) 정렬.
- `test/` (pytest) = LangGraph active runtime **커널 불변식 + capability 루프**, bounded inner agent·soft memory·MON-03 Deep Agents·reviewed MCP·remote sandbox의 authority/RLS/lifecycle E2E. 플랜의 "E2E"는 여기 `test/e2e/`의 Python 전체-루프 테스트다(Playwright 아님).
- 권한 강제·cross-tenant 격리·자율성 게이트·룰엔진 결정성은 **프롬프트가 아니라 `test/`가 강제**한다(SPEC §5.1).
- Hermes Agent는 내부 팀 운영(production 분리)이라 두 하네스의 대상이 아니다.

**자가개선 루프:** 코드 변경 → `e2e:test`/`pytest` → 실패 시 `/e2e-heal`(웹) 또는 trace/로그 진단(백엔드) → 수정 → 재실행 → green. CI도 동일 트리거로 검증.

🔒 **`toBeVisible()` 은 대비를 보지 않는다** (2026-08-23 실측). 밝은 배경 위의 밝은 글자는
요소도 있고 텍스트도 있고 Playwright 가 클릭까지 하지만 **사람 눈에만 안 보인다** —
근태 화면의 면책 문구가 **1.34:1** 이었는데 타입체크·유닛 911·E2E 89 가 전부 초록이었다.
어두운 프로토타입 셸에서 밝은 제품 셸로 옮겨 오며 색이 따라온 것이 원인이다.
`e2e/tests/readable-surfaces.spec.ts` 가 표면 20장을 열어 **대비비로** 잰다(약 17초).
⚠️ **새 표면을 만들면 그 목록에 한 줄 더한다** — 없는 화면은 검사되지 않는다.

🔴 **`web/` 를 만졌으면 웹 스위트를 돌려라 — 백엔드 pytest 는 그것을 대신하지 않는다**(2026-08-18 실측).
BFF 를 강화한 커밋 하나가 웹 가드와 픽스처를 동시에 무효화했는데, 백엔드만 돌리며 **6번의 push**
동안 몰랐다. 게다가 CI 의 `e2e` 잡은 가드 스텝이 앞에서 죽으면 **Playwright 를 아예 실행하지
않아서**, 잡이 빨간 것이 *"E2E 가 깨졌다"* 인지 *"E2E 가 안 돌았다"* 인지 구별되지 않았다.
가드는 `web-quality` 로 옮겼고 `test/unit/deploy/test_e2e_workflow_shape.py` 가 그 자리를 고정한다.

```bash
pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs
```
⚠️ 마지막 것은 **`node --test` 전용 `.mjs`** 라 vitest 가 안 집는다 — 따로 부르지 않으면 안 돈다.

🔴 **공용 UI 를 바꾸면 스위트가 **셋** 다 낡는다 — 하나만 돌리면 나머지 둘이 조용하다**
(2026-08-25 실측). 카드 목록을 표로 바꾼 묶음에서 `pnpm run e2e:test` 를 초록으로 만들고
끝냈는데, 같은 DOM 을 이름으로 붙잡는 스위트가 둘 더 있었다:

| 스위트 | 무엇을 지키나 | 그때 상태 |
|---|---|---|
| `pnpm run e2e:test` | fixture 기반 제품 flow | 초록으로 만들었다 |
| `pnpm run e2e:demo` | **시연 대본** — 실 DB 읽기 전용 | **19건 빨강** (아무도 안 돌렸다) |
| `pnpm run e2e:rehearsal` | 시연 릴레이 쓰기 flow | 미실행 |
| `pnpm run e2e:live` | **실 백엔드 관통** — 등록·마진·초대·근무표·지원사업 | 미실행 |
| `pnpm run e2e:qa` | QA 라운드(api·frontend 46장·**a11y axe**) — 2026-08-30 에 스크립트를 붙였다 | 그때까지 **한 번도 안 돌았다** |

⚠️ `e2e:demo`·`e2e:live` 는 CI 에 없고 실 Postgres 를 전제하므로 **손으로 부르지 않으면
영원히 조용하다.**

🔴 **`e2e:demo` 의 선행 조건은 §D 두 명령이 아니다** (2026-08-30 실측). 네 개의 벽을
차례로 넘었고 **넷 다 증상이 원인을 안 닮았다** — 아래 순서를 그대로 따르면 넘어간다.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/migrate_storeos.py
```
```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/setup_storeos_checkpointer.py
```
```bash
uv run python scripts/seed/seed_local_dev.py
```
그다음 §D 의 dev API 를 **8080 에** 띄운 채로:
```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_APP_DSN=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev STOREOS_PHONE_HASH_PEPPER=local-dev-pepper-at-least-16-chars uv run --env-file .env python scripts/seed/seed_cheongsolro9_demo.py
```

| 벽 | 화면·로그가 말한 것 | 진짜 원인 |
|---|---|---|
| ① `storeos_dev` 미마이그레이션 | — | **아무도 안 한다**(pytest 의 `storeos` 만 자동이다) |
| ② 체크포인터 미설치 | `/tick 500` · 브리핑 *"자동 처리 중 0"* | `relation "checkpoints" does not exist` — §D 에 이 명령이 **없었다** |
| ③ `--env-file .env` 만 붙임 | `PermissionDenied: platform service identity is unavailable` | `.env` 의 **hosted DSN** 이 시드의 `os.environ.setdefault` 를 이긴다. 진짜 원인은 `except Exception` 이 지운다 |
| ④ 실패한 run 이 남음 | `살아 있는 run 이 이미 있다 — 새로 만들지 않는다` | 재시드가 막힌다 → `reset_demo_runs.py` (`STOREOS_SERVICE_DSN`·`DATABASE_URL` 필수) |

🔒 ③ 이 특히 위험하다 — **DSN 을 명시하면 `--env-file` 을 이긴다**(실측). 모델 키는
`.env` 에서 받아야 하므로 둘을 함께 준다. `.env` 만 주면 시드가 **hosted 를 향한다.**

🥇 **시드는 `EXIT=0` 을 요구하라.** 부분 성공이 `EXIT=1` 로 끝나는데 화면 대부분은 이미
채워져 있어서, 그대로 스위트를 돌리면 *"에이전트가 한 일이 없다"* 로 보인다.

🔴 **`e2e:qa` 는 자기 DB(`storeos_qa`)를 쓰고, 그 DB 는 아무도 만들어 주지 않는다**
(2026-08-30 실측 — 그래서 이 스위트가 한 번도 돌지 못했다). 한 번만 하면 된다:

```bash
docker exec "$(docker ps --filter publish=5433 --format '{{.Names}}' | head -1)" psql -U postgres -tAc "CREATE DATABASE storeos_qa"
```
⚠️ 컨테이너 **이름을 박지 마라** — 이 기계에서 5433 을 서비스하는 것은 `storeos-test-pg`
지만 다른 기계에서는 `storeos-db` 다. 이름을 박았다가 `e2e:rehearsal` 이
*"container … is not running"* 으로 죽고 **뒤 7건이 실행조차 되지 않은** 적이 있다.
```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa uv run python scripts/db/migrate_storeos.py && STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa uv run python scripts/db/setup_storeos_checkpointer.py
```
```bash
uv run python scripts/seed/seed_local_dev.py postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa && uv run python scripts/seed/seed_qa_foreign_tenant.py
```
그다음 **8300 에 dev API 를 띄운 채로** 동적 라우트 ID 를 심는다(이것만 API 를 탄다):
```bash
LOCAL_DEV_API_PORT=8300 DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_qa STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa STOREOS_PHONE_HASH_PEPPER=qa-only-pepper-at-least-16-chars uv run --env-file .env python scripts/dev/run_local_dev_api.py
```
```bash
uv run python scripts/seed/seed_qa_screens.py
```
⚠️ 심고 나면 그 API 를 **내려라** — 설정이 `reuseExistingServer: false` 로 자기 것을 띄운다.

🔒 `seed_local_dev.py` 는 `storeos_qa` 를 **허용한다**(`LOCAL_DEV_DATABASES` 는 셋이다).
한때 docstring 만 *"`storeos_dev` 로 끝나지 않으면 거부"* 라고 적어 두어 **불가능해
보였다** — 산문이 가드보다 좁아도 결과는 같다: 사람이 못 하는 일이라고 믿는다.

🔴 **그 표에 `e2e:live` 가 없어서 같은 일이 한 번 더 일어났다** (2026-08-29 실측).
디자인 리뷰 리메디에이션(`4836764`)이 접근성 개선으로 외부 링크의 접근 이름을
`{제목} — 공고 원문 보기 (새 창)` 로 바꿨는데(A-25), 그 이름이 제목을 **포함**하는 바람에
`e2e/live/tests/11-grants.spec.ts` 의 `getByRole('link', { name: 제목 })` 이 **두 개**를
잡아 strict mode 위반이 됐다. 제품은 옳고 spec 이 낡은 것인데, 그 커밋을 넣을 때
`e2e:live` 를 아무도 부르지 않아 **엿새 동안 몰랐다.**
⚠️ 증상이 원인을 안 닮는다 — 실패 메시지는 *"element not found"* 가 아니라
*"resolved to 2 elements"* 였고, 그 뒤 단계 전부는 **실행된 적이 없었다**
([[red-gate-hides-defects]]). 고친 뒤 그 사슬(동의→준비 시작→준비실→중단)이 처음
관통했다 — **40 passed**.
🔒 `test/harness/test_e2e_suite_registry.py` 가 이제 이 표를 지킨다: 루트의
`playwright*.config.ts` 는 **전부 이 표에 이름이 있어야 한다.** 새 스위트를 만들면
표가 함께 자라거나 빨개진다.
그리고 그 19건 중 10건이 60초 타임아웃이었다 — 뒤 단계는 *"실패"* 가 아니라 **실행된 적이
없었고**, 셀렉터를 고치자 그 뒤에서 새 실패 4건이 드러났다(`red-gate-hides-defects`).

🔒 **데모·리허설은 이제 스스로 출발 상태를 만든다** (2026-08-25). 두 설정 모두
`reset` 프로젝트가 `auth` **앞**에 서고, `scripts/e2e/reset_demo_runs.py` 가 ① 버려진 run 취소
② **실행 아티팩트 핀 갱신** ③ 스위트가 만든 케이스·마진 관찰·근무표 정리를 한다.
시드가 만든 3건은 `source_ref` 접두사로 갈라 **건드리지 않는다**.

🔴 **그전에는 리허설을 두 번 돌릴 수 없었고, 막힌 자리 넷이 전부 제품 결함처럼 생겼다:**

| 화면이 말한 것 | 진짜 원인 |
|---|---|
| `고를 수 있는 주가 없습니다` | 주기는 주 단위로 유일 — 지난 실행이 이미 만들었다 |
| `이미 8월 25일 14:28 에 기록한 근거입니다` | 오늘 근거는 하루 한 번 |
| `집행 연결이 열리지 않았습니다 — 실행 연결 없음` | **소스를 한 줄 고치면** `model_versions` 의 `executable_digest` 핀이 낡는다 |
| 브리핑에 `자동 처리 중 1` | 지난 실행이 남긴 `graph_runs` 한 줄 |

🔒 그 셋째가 특히 위험하다 — `storeos_dev` 에는 핀을 갱신하는 것이 **하나도 없었다**
(라이브 리셋에만 있었다). 백엔드를 만진 다음 리허설이 빨개지면 **먼저 핀을 의심하라.**
`test/unit/test_live_e2e_harness_contract.py` 가 두 리셋의 책임 목록을 고정한다.

⚠️ **`ECONNRESET` 는 "캐시가 찬 첫 실행" 에서 나온다** (2026-08-25 실측 2회).
워커 11개가 두드리는 동안 dev 서버가 `/api/test/seed` 를 **처음 컴파일**하느라 한 요청이
끊긴다 — 그래서 **매번 다른 테스트**에서 하나씩 터져 플레이크처럼 보인다.

조건은 두 가지다. 둘 다 실측했다:
1. `web/.next` 를 지운 직후
2. **직전 실행이 다른 설정이었을 때** — `e2e:demo`(env·포트가 다르다) 다음에 `e2e:test`

🔒 두 번 다 **곧바로 다시 돌리자 134/134** 였다. 그래도 재시도로 삼키지 마라 —
그것은 전송 잡음이 아니라 *"서버가 아직 준비되지 않았다"* 는 신호이고, 같은 신호가
[[red-gate-hides-defects]] 에서 dev 서버가 죽어 가는 것을 알려 준 적이 있다.

🥇 **표 선택자는 `e2e/fixtures/table.ts` 하나가 소유한다** (`rows()` · `nameCell()` · `actionCell()`).
같은 표현을 spec 마다 손으로 적으면 다음 재설계 때 **절반만 고쳐지고 둘 다 맞아 보인다.**
`e2e/specs/*.md` 계획서도 함께 고친다 — 거기서 spec 을 생성하면 낡은 선택자가 되살아난다.

🔒 **SVG 스프라이트의 `<title>` 은 사용자 표면이다.** 스크린리더가 읽고 툴팁으로 뜨는데
**눈으로는 안 보여서** 화면을 아무리 봐도 낡은 이름을 못 찾는다 — `ic-shield` 가 은퇴한 화면
이름 `정책 · 위임` 을 계속 말하고 있었다. 게다가 스프라이트는 셸에 먼저 주입되므로
`getByText(...).first()` 가 **항상 그 hidden `<title>` 을 집는다**(원인이 증상을 안 닮는다).
`web/lib/no-jargon.test.ts` 가 이제 그것을 센서로 잡고, 선택자 쪽은
`.filter({ visible: true })` 로 피한다. 🔴 `IconSprite.tsx` 는 **생성물**이다 —
원본 `archive/prototypes/데모웹앱/아이콘/*.svg` 를 고치고 `node scripts/build-icon-sprite.mjs` 로 다시 만든다.

### C. 프론트 ↔ 백엔드 관통 스모크 — **A·B 둘 다 그린이어도 미검증인 구간**

🔒 **A(E2E)도 B(pytest)도 BFF 의 업스트림 호출을 실행하지 않는다.** E2E 는 `E2E_MOCK=1` 이라
mock 분기로 단락하거나(핸들러 9개 + lib 4개) `STOREOS_API_URL` 미설정으로 503 에 걸려
**저하 경로**만 본다. 웹 유닛은 `fetch` 를 스텁한다. 즉 `proxyManagerGet`/`proxyUpstream` 은
**프로덕션 첫 요청이 곧 첫 실행**이 된다 — 2026-08-16 실측으로 확인했고, 그때 401 안내 문구
결함이 이 스모크에서만 드러났다.

⚠️ **Next 는 레포 루트 `.env` 를 읽지 않는다.** 루트에 `STOREOS_API_URL` 이 있어도 웹은 못
본다 — `web/.env.local`(gitignore 대상)이 필요하다. 이 사실이 오래 가려져 있었다.

```bash
uv run --env-file <smoke.env> uvicorn src.infrastructure.api.main:app --host 127.0.0.1 --port 8080
```
`smoke.env` = `SUPABASE_URL`·`SUPABASE_PUBLISHABLE_KEY`(publishable 만) + **DSN 은 로컬 테스트
DB 로 강제**(`postgresql://app:app@127.0.0.1:5433/storeos`). 🔒 루트 `.env` 의 DSN 은 hosted 를
가리키므로 그대로 쓰면 안 된다. 게이트를 넘겨 보려면 플래그명을 그대로 `=1` 로 준다
(`MANAGER_CASES_READ=1` 등).

`web/.env.local` = `STOREOS_API_URL=http://127.0.0.1:8080` + `E2E_MOCK=1` +
`E2E_TEST_SECRET=local-only`(세션 쿠키 발급용). 세션은 `POST /api/test/session` 으로 받는다.

**기대 결과** — 이 3단이 다 나와야 배선이 산 것이다:

| 단계 | 응답 |
|---|---|
| 플래그 off | 백엔드 `503 {"detail":"feature_disabled","featureFlag":…}` → BFF `manager_upstream_feature_disabled` · `retryable:false` |
| 플래그 on + 위조 토큰 | 백엔드 `401 unauthorized`(실 JWT 검증) → BFF `manager_upstream_401` · 재로그인 안내 |
| 연결 실패 | `502` — 위 둘과 **다른** 신호다. 502 가 보이면 도달 자체를 못 한 것이다 |

🔒 **DSN 은 `storeos_dev` 로 두고 돌려도 된다 — 오히려 그래야 한다**(2026-08-18).
위 예시의 `storeos` 는 pytest 공유 DB 라, 스위트가 도는 중이면 스모크와 서로를 깨뜨린다
(다른 세션의 `pg_migrated` 가 `DROP SCHEMA public CASCADE`). 스모크는 스키마만 있으면 되므로
`postgresql://app:app@127.0.0.1:5433/storeos_dev` 로 띄우면 **스위트와 병행**할 수 있다.

⚠️ **엔드포인트 목록은 `app.routes` 가 아니라 `GET /openapi.json` 으로 본다**(실측 176개).
그리고 **메서드·파라미터 위치까지** 확인하라 — `preview` 는 `GET ?token=`, `accept` 는
`POST ?token=` + JSON body 다. 손으로 짐작해 찌르면 405/422 가 나오고, 그것을 **배선 결함으로
오독하기 쉽다**(2026-08-18 실제로 한 번 그랬다 — 코드는 옳았고 probe 가 틀렸다).

⚠️ **`422`(필수 query 누락)가 `401` 보다 먼저 나오는 것은 이 앱 전체의 FastAPI 기본 동작**이다
(`/v1/attendance`·`/v1/staff-tasks` 등 기존 라우트도 동일). 새 라우트에서 그것을 보고 인가
결함으로 세지 마라 — 파라미터를 채워 넣고 다시 찔러 `401` 을 확인하는 것이 옳은 검사다.

### D. 로컬에서 **실 DB 데이터로** 제품 띄우기 (2026-08-17)

C 는 "배선이 도는가"만 본다. 화면에 **실제 데이터**를 띄우려면 두 가지를 더 넘어야 한다.

🔒 **`E2E_MOCK=1` 은 fixture 스위치가 아니다.** 그것은 테스트 표면(`/api/test/*`)을 여는
스위치이고, fixture 를 내보낼지는 **`storeos_e2e_branch` 갈래 쿠키**가 정한다. 갈래를 안
심으면 실 백엔드가 이긴다. (2026-08-17 이전에는 라우트 핸들러 9개가 `E2E_MOCK` 하나로
fixture 를 내보내, 실 백엔드를 붙여도 하드코딩 매장이 **조용히 이겼다.**)
⚠️ 갈래 쿠키는 `httpOnly` 라 콘솔에서 못 지운다 — 해제는 `POST /api/test/seed` 에
`{"branch": null}`.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/migrate_storeos.py && uv run python scripts/seed/seed_local_dev.py
```
```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev STOREOS_PHONE_HASH_PEPPER=local-dev-pepper-at-least-16-chars uv run python scripts/dev/run_local_dev_api.py
```

⚠️ **pytest 공유 DB(`storeos`)를 쓰지 않는다** — 다른 세션의 `pg_migrated` 가
`DROP SCHEMA public CASCADE` 를 실행할 수 있다. `storeos_dev` 를 따로 쓴다.
⚠️ `tenant_memberships` 가 없으면 브리핑은 **빈 화면이 아니라 403** 이다.

🔴 **`graph_runs` 생산자는 이 두 명령이 함께 켠다** (2026-08-22, PLAN_54 C3 Phase 5).
`run_local_dev_api.py` 가 artifact manifest 를 조립해 심고(`enable_local_run_producer`),
`seed_local_dev.py` 가 라우트(`model_versions`)와 예산(`tenant_policies`)을 넣는다.
**셋 중 하나만 빠져도 증상이 다르다** — manifest 가 없으면 `build_product_workflow_gateway()`
가 조용히 `None` 이고, 있는데 라우트가 없으면 **서고 나서 첫 사용에 죽는다.** 둘 다
브리핑에서는 *"자동 처리 중 0"* 한 문장으로 보인다(= "에이전트가 보고 없었다" 가 아니라
**"한 번도 돌지 않았다"**).
⚠️ MCP·샌드박스가 꺼진 로컬에는 없는 도구가 9개 있어 `allowed_tools` 에서 빠진다 —
시드가 그 목록을 출력한다. 카탈로그 이름을 그대로 넣으면 run 생성이 통째로 거부된다
(`tenant policy tool 'mcp_notify' is unknown`).

🔒 `scripts/dev/run_local_dev_api.py` 는 **인증을 우회한다.** 배포 이미지에 실리지 않고
(Dockerfile 이 `scripts/` 를 파일 단위로만 복사), `APP_ENV=prod` 면 **조립 시점에** 죽고,
지정 토큰 하나만 통과한다. `test/unit/test_local_dev_api_guard.py` 가 셋을 고정한다 —
이 파일을 손볼 때 그 테스트를 먼저 읽어라.

### E. **매장 등록 flow 실 백엔드 E2E** (Playwright, 2026-08-20)

A 는 fixture 를 검증하고 C·D 는 배선이 도는지를 본다. 이 스위트는 **제품 흐름 하나를
브라우저에서 실 Postgres 까지 완주**시킨다 — 등록 flow 가 자동 검증되는 유일한 자리다.

🔴 **그전까지 `/onboarding` 은 한 번도 자동 검증된 적이 없었다.** 시드 스크립트가
`INSERT INTO stores` 로 매장을 심고 모든 스위트가 *이미 등록된 상태*에서 시작했기 때문이다.

```bash
pnpm run e2e:live
```

**선행 조건** — **`storeos_live`** 가 마이그레이션·시드된 상태(§D 의 두 명령을 그 DB 로).
🔴 `storeos_dev` 가 아니다(2026-08-22 개정, PLAN_54 C4 Phase 2). 이 스위트의 리셋은
구독과 F05 근거를 **테넌트 단위로** 지우므로 같은 DB 에 데모 시드가 있으면 파괴한다 —
실제로 두 번 파괴했고, `reset_live_e2e.guard_foreign_stores` 가 이제 그것을 막는다.
정본은 `playwright.live.config.ts` 의 두 DSN 상수다. 그리고
🔴 **떠 있는 `pnpm dev` 를 먼저 멈춰야 한다** — Next 16 은 같은 디렉터리에 dev 서버 두
개를 거부한다(포트가 달라도). 하네스는 **자기 서버 2개를 직접 띄운다**(Next 3100 · API 8100).

| 검증 | 파일 |
|---|---|
| 하네스 자체(실 백엔드 확인 · 하이드레이션) | `e2e/live/tests/00-harness.spec.ts` |
| 거절 분기(유사 매장 · 미결제 · 결제 거절) | `01-registration-guards.spec.ts` |
| 완주(폼 → 지도 → 결제 → commit → `STORE_ACTIVE`) | `02-registration-completion.spec.ts` |
| 결제 후에야 도달하는 분기(`map_not_confirmed` · 과금 대상 증가) | `03-paid-tenant-guards.spec.ts` |
| 마진 직접입력 → 실 Postgres → 계산 결과 | `04-margin-completion.spec.ts` |
| 초대 발급 → **다른 사람**이 수락 → 세 행 + 점주 명부에 등장 | `05-invitation-completion.spec.ts` |
| 등록 여정이 이력으로 남는가 · 점주가 `/work` 를 열면 [M5 Exit ③] | `06-registration-history.spec.ts` |
| 점검 목록 → 상세 → 증빙 · 업무 지시 · **다점포 격리** | `07-operations-and-tasks.spec.ts` |
| 근무 주기 → 직원 입력 → 확정 승인 요청 → 급여 | `08-schedule-and-payroll.spec.ts` |
| 점검·재고 · 캠페인 · 지원사업 | `09-checklist-and-inventory` · `10-campaigns` · `11-grants` |
| **브리핑**(제품의 정문) — 저하 문구가 뜨지 않는가 | `12-briefing.spec.ts` |
| **B등급 화면 전수** 21장 — 제목 + 그 화면 **자신의** 저하 문구 0건 | `13-screen-sweep.spec.ts` |
| 문의 등록 → 목록 → 상세 · 직원 사고 접수 → 점주 목록 → 상세 | `14-cases-and-incidents.spec.ts` |

🔒 **파일명의 숫자가 상태 설계다.** `workers: 1` 직렬이고 결제는 **테넌트 단위 sticky** 라,
`01`(미결제 전제)이 `02`(결제를 켠다)보다 먼저 돌아야 한다. `03` 은 그 반대를 전제한다.

🔒 **판정은 화면이 아니라 컬럼으로 한다.** `scripts/e2e/live_e2e_probe.py` 가 `stores` ·
`billing_subscriptions` 를 되읽는다. 화면의 "등록 완료" 와 `onboarding_state` 가 어긋나는
것이 바로 잡으려는 결함이므로 둘을 각각 확인한다.

🔒 **출발 상태는 시작 시 리셋한다**(`scripts/e2e/reset_live_e2e.py`, teardown 아님). 크래시한
실행은 뒤처리를 하지 않으므로, 뒤에서 치우면 다음 실행의 초록이 **운에 대한 진술**이 된다.

🔴 **마이그레이션을 만들었으면 `storeos_live` 를 다시 migrate 한다** (2026-08-29 실측).
`storeos`(pytest)는 `pg_migrated` 가 알아서 하지만 **`storeos_live`·`storeos_dev` 는
아무도 안 한다.** 새 컬럼을 쓰는 코드로 이 스위트를 돌리자 서버가
`psycopg.errors.UndefinedColumn` 을 **296번** 냈는데 결과는 **40 passed** 였다.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_live uv run python scripts/db/migrate_storeos.py
```

🔴 **체크포인터는 마이그레이션이 아니다 — 따로 설치한다** (2026-08-30 실측).
`storeos_live` 는 96개 마이그레이션이 전부 적용된 상태였는데 `checkpoints` 테이블이
**없었다**(`storeos_dev` 도 같았다). 그러면 `/tick` 이 500 이고 브리핑은
*"자동 처리 중 0"* 한 문장만 말한다 — *"에이전트가 볼 것이 없었다"* 로 읽히지만 실제는
**한 번도 돌지 못한 것**이다([[zero-firings-looks-like-idle]]).

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_live uv run python scripts/db/setup_storeos_checkpointer.py
```

🥇 **왜 초록이었나 — 둘이 겹쳤다.** ① `/today`(브리핑)를 여는 spec 이 **0건**이었다:
제품의 정문에 실 백엔드 커버리지가 없었다. ② 화면이 **잘 저하됐다** — `BriefingBoard`
가 *"실시간 운영 브리핑 연결을 기다리고 있어요"* 를 그린다. 옳은 저하지만 그래서
*"기다리는 중"* 과 *"백엔드가 깨졌다"* 가 같은 화면이 된다
([[graceful-degradation-hides-a-500]]).
🔒 `e2e/live/tests/12-briefing.spec.ts` 가 이제 그 저하 문구를 `toHaveCount(0)` 으로
단언한다 — 브리핑 조립이 엮는 표 여섯의 배선을 그 spec 하나가 지킨다.
⚠️ **종료 코드만 보지 마라**: `grep -c "Traceback"` 로 `[WebServer]` 로그를 함께 센다.

⚠️ **이 스위트는 CI 에서 돌지 않는다**(결정 2026-08-20). 대신 상시 도는
`test/unit/test_live_e2e_harness_contract.py` 가 하네스가 의존하는 *사실*을 고정한다 —
웹이 발급하는 토큰과 백엔드가 받는 토큰의 일치, 스크립트 존재, 리셋 가드, `localhost` 접속,
`reuseExistingServer: false`. 그 5가지는 어긋나도 CI 가 조용하고 증상이 원인과 닮지 않는다.

🔴 **`baseURL` 은 `127.0.0.1` 이 아니라 `localhost` 다.** Next 16 dev 는 `/_next/*` 를
교차 출처로 보고 차단하는데, 그 결과는 오류가 아니라 **조용한 미하이드레이션**이다 —
`fill()` 은 성공하고 값도 DOM 에 남는데 `onChange` 가 React 에 닿지 않아 버튼이 영원히
`disabled` 다. 증상("입력이 안 먹는다")이 원인을 전혀 가리키지 않으므로 `00-harness` 가
이것을 **한 줄짜리 실패**로 먼저 터뜨린다.

## 테스트 자산 위치
- 웹: 테스트 `e2e/tests/*.spec.ts`, 계획서 `e2e/specs/*.md`, 픽스처 `e2e/fixtures/*`, 스모크 `e2e/selftest/*`.
- 백엔드: `test/{unit,integration,security,e2e,readiness}/`, 계약(contract-first) `src/domain/interfaces/ports/` 패키지(import 표면 `src.domain.interfaces.ports`), 페이크 `test/fakes.py`, 픽스처 `test/conftest.py`.
- ⚠️ 백엔드 활성 RED 스텁은 **2026-08-30 기준 1개**다 — `test/readiness/test_prod_assembly.py::test_prod_assembly_succeeds_with_reviewed_artifacts`(PLAN_60 P1.4, 결제 벤더 결정 대기).
  🔴 **그 1건이 이 제품의 종착점(T1)이라 특별히 중요하다.** *"`APP_ENV=prod` 로 앱이 조립된다"* 는 문장은 `awaiting_impl` 로 **자동 skip** 되므로 **아직 한 번도 초록이었던 적이 없다.** 지금 활성인 것은 그 반대를 고정하는 `test_payment_adapter_is_the_first_code_gap`(*"조립이 `PAYMENT_GATEWAY_VENDOR` 에서 막힌다"*)이고, 매니페스트가 그 둘을 `release_claim_allowed` 로 갈라 둔다 — 공백 등재는 **초록이 곧 미준비**라 게이트가 자기 반대를 증거로 쓰면 안 되기 때문이다.
  ⚠️ 2026-08-15~08-29 사이에는 0개였다(PLAN_46 Phase 1의 RED 2건은 Phase 2·3 배선으로 해소). 정본 인벤토리는 `TESTING.md`. 신규/미래 workstream이 `@pytest.mark.awaiting_impl`을 추가하면 `src/` 구현과 동시에 마커를 제거하며 GREEN으로 전환한다(플랜의 RED→GREEN 단계).
- 에이전트 역할: planner / generator / healer (`.claude/agents/`).
- 스킬: playwright-cli, trace-debug, e2e-debug, flaky-prevention (`.claude/skills/`).
- **에이전트 설정 동기화(불변식)**: `.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **동일한 계층 구조와 내용을 미러**해야 Claude Code·Codex 양쪽에서 동일하게 동작한다. 즉 `.codex/prompts/` 트리 = `.claude/` 트리 — 같은 하위 디렉터리(`agents/`·`commands/`·`skills/<name>/SKILL.md`)에 같은 상대경로·같은 내용으로 둔다(flat 금지). 한쪽을 추가/수정/삭제하면 다른 쪽도 **같은 경로로** 반영한다. 단일 출처 지침은 CLAUDE.md(→ `@AGENTS.md`)로 두 에이전트가 공유한다. **이 미러 불변식은 `test/harness/test_harness_selfcheck.py`의 미러 센서가 코드로 강제한다**(트리 parity + 바이트 동일; 발산 시 CI 머지 차단).

## 작업 원칙
- 코드 변경 후 관련 critical flow의 E2E + 관련 커널 테스트가 통과하는지 확인한다(센서).
- 테스트 실패는 trace/로그로 진단한다(추측 금지). **앱 버그를 테스트로 가리지 않는다.**
- 권한·격리·룰엔진은 프롬프트가 아니라 **코드/테스트로 강제**한다(SPEC §5.1).
- 시크릿은 env로만 다룬다. 테스트 표면 endpoint(/api/test/*)는 prod에서 반드시 비활성.

## CI
- PR마다 웹 E2E(`e2e.yml`) + 백엔드 테스트(`backend-tests.yml`) 실행. 실패 시 머지 차단. 웹 실패 trace는 아티팩트로 업로드.
- CI 실패는 웹: e2e-debug → healer, 백엔드: pytest 출력/로그 순으로 처리한다.

## 클린 아키텍처 (백엔드)
- domain(엔티티·계약)은 외부 의존 0. use case는 port 인터페이스에만 의존. 의존성 주입은 composition root에서만.
- 테스트는 port(계약)에 대해 작성하고, 지금은 in-memory fake로 검증한다. 실제 어댑터가 생기면 fixture만 교체한다.
- **종속규칙은 `test/harness/test_clean_arch_boundaries.py`(AST import-guard)가 강제한다** — domain의 외부의존·application의 infrastructure import는 pytest 실패. 작업 규약 정본은 `docs/HARNESS_PROTOCOL.md`.
