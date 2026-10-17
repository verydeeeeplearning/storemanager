# LangChain 생태계 규약 (계층 2 · 근거와 이력)

**2026-10-15 기술 점검:** [설계·설치본·최신 공식 기능 대조](../design/langchain-ecosystem-audit-20261015.md)를 함께 읽습니다. W 설치본은 최신 안정 배포와 다르며 최신 Skills 도구 로딩·per-call HITL 예제를 그대로 사용할 수 없습니다. Deep Agents 0.7의 Todo는 선택 기능입니다. 공식 기능과 설치 API의 차이, context profile·요약·하위 Agent·checkpoint 전환은 점검 문서의 ECO-01~06을 따릅니다. 해당 항목은 후속 제안이며 이번에 패키지·제품 실행을 변경한 것은 아닙니다. 제품 방향의 정본은 루트 [MEMORY.md](../../MEMORY.md)입니다.

> **이 파일은 자동으로 적재되지 않는다.** 규약의 요약 5개 항목은 `AGENTS.md` 에 남아 있고,
> 각 항목이 왜 그렇게 정해졌는지의 근거와 이력이 여기 있다.
>
> 🔴 **LangChain·LangGraph·Deep Agents 코드를 만지기 전에 읽는다.** 특히 구조화 출력,
> 트레이스 싱크, 모델 게이트웨이를 바꾸려면 여기 적힌 결정 근거를 먼저 확인한다.
>
> 🔒 규약을 강제하는 센서는 `test/harness/test_langchain_ecosystem.py` 이며 상시 실행된다.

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
5. **평가도 관측도 = 선택된 sink 하나.** (결정 2026-10-10 D2-1이 2026-08-15 결정을 개정한다)
   - **개정 내용.** 지금은 LangSmith(SaaS)를 운영 관측·평가 목적지로 쓰고, 나중에 self-host로
     이전한다. 아직 고객 데이터를 쓰지 않으므로 국외 전송은 진행을 막는 사유가 아니다. 규칙은
     "self-host Langfuse 하나"에서 **"선택된 sink 하나, 이중 전송 0, actor_id 0"** 으로 바뀐다.
   - **sink 선택.** `STOREOS_TRACE_SINK`가 `langfuse`(기본) 또는 `langsmith` 또는 `none`을 고른다.
     바꿀 때는 `STOREOS_TRACE_SINK_PREVIOUS`와 `STOREOS_TRACE_SINK_SWITCH_AT`을 함께 둔다. 시작
     시각이 `SWITCH_AT`보다 이른 run은 기존 sink에서 끝나고, 이후 접수된 run만 새 sink로 간다.
     복귀도 같은 방식으로 새 접수에만 적용한다. 영속 trajectory의 root 시각으로 판정하므로 재시작과
     다른 인스턴스에서도 같은 답이 나온다.
   - **LangSmith 경로.** 설정(`LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT`,
     선택 `LANGSMITH_WORKSPACE_ID`, 운영은 `STOREOS_LANGSMITH_HOSTS` 필수)이 닫혀 있으면 다른
     sink로 돌아가지 않고 외부 전송 없이 기동하며, 이유 코드만 로그에 남긴다. LangChain 자동 추적
     (`LANGSMITH_TRACING` 등)이 켜져 있으면 투영과 전선 방어를 지나지 않으므로 이 sink를 열지 않는다.
     전송은 C03의 명시 Client, 불투명 ref 투영, 전선 방어를 그대로 쓴다.
   - **유지하는 보호 장치.** `actor_id` 미전송, 본문 가림, 테넌트 opt-out, 불투명 ref만 보내는 운영
     투영은 바꾸지 않는다. Langfuse 쪽 목적지 규칙(SaaS 도메인 거부, prod allowlist)도 그대로다.
   - **self-host 이전.** self-host Langfuse 경로는 이전 대상으로 남긴다. 이전 절차(보존 기간, 개별
     삭제, 자료 이동)는 PLAN71 C08 후속에서 정한다.
   - 아래 항목은 2026-08-15 결정의 이력이다. 위 개정과 충돌하는 문장(단일화, fan-out 접음)은 개정이 이긴다.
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

