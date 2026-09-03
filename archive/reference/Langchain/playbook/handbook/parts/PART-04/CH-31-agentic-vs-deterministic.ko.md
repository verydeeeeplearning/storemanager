```json
{
  "id": "HB-31-agentic-vs-deterministic",
  "title": "에이전틱 vs 결정론적 오케스트레이션: middleware로 신뢰성",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-04",
  "chapter": "CH-31",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/open-swe-an-open-source-framework-for-internal-coding-agents/article.md",
      "url": "https://www.langchain.com/blog/open-swe-an-open-source-framework-for-internal-coding-agents",
      "title": "open-swe-an-open-source-framework-for-internal-coding-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-langchains-gtm-agent/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-langchains-gtm-agent",
      "title": "how-we-built-langchains-gtm-agent",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 에이전틱 vs 결정론적 오케스트레이션: middleware로 신뢰성

프로덕션 에이전트를 만들 때 가장 먼저 부딪히는 긴장(tension)은 "얼마나 모델에게 맡기고, 얼마나 코드로 강제할 것인가"이다. 전부 모델에게 맡기면(순수 agentic) 유연하지만 비결정적이고, 결정적 단계가 빠지거나 순서가 흔들린다. 전부 코드로 짜면(순수 deterministic) 안정적이지만 LLM을 쓸 이유가 없는 경직된 워크플로가 된다. 이 챕터는 그 사이의 실전적 분할선(division line)을 다룬다. 핵심 도구는 **middleware** — 에이전트 루프의 특정 지점에 결정론적 로직을 끼워 넣는 훅(hook)이다. Open SWE와 LangChain GTM 에이전트라는 두 프로덕션 사례가 동일한 결론에 수렴했다: 창의적 추론은 모델에 맡기고, "반드시 일어나야 하는 일"은 middleware로 못 박는다.

## 핵심 개념 (Mental Model)

오케스트레이션을 두 축으로 본다.

- **Agentic(모델 주도)**: 다음에 무엇을 할지 모델이 결정한다. 도구 선택, 리서치 깊이, 작성 각도(angle) 등 "판단"이 필요한 부분. 입력이 들쭉날쭉(spiky)하고 구조가 미리 정해지지 않은 작업에 강하다.
- **Deterministic(코드 주도)**: 코드가 강제한다. "PR은 반드시 열려야 한다", "보내기 전 do-not-send 체크를 반드시 통과해야 한다", "사람 승인 없이는 발송 금지" 같은 불변식.

이 둘을 잇는 봉합선이 middleware다. Open SWE는 이를 명시적으로 "agentic(model-driven)과 deterministic(middleware-driven) 오케스트레이션의 분리가 신뢰성과 유연성의 균형을 돕는다"고 설명한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. middleware는 에이전트 루프 주변(around)에서 돌면서, 모델 호출 전/후에 결정론적 코드를 주입한다.

세 가지 멘탈 모델을 기억하라.

1. **Safety net 패턴**: 모델이 "해야 할 일"을 깜빡할 수 있다. middleware는 backstop이다. Open SWE의 `open_pr_if_needed`는 에이전트가 PR을 안 열고 끝내면 대신 commit하고 PR을 연다 — 즉 critical step의 신뢰성을 모델 행동이 아니라 코드로 보장한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
2. **Mid-run injection 패턴**: 장기 실행 중 외부 입력을 끼워 넣는다. `check_message_queue_before_model`는 실행 도중 도착한 Linear/Slack 메시지를 다음 모델 호출 직전에 주입한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
3. **Forced checklist 패턴**: 모델의 자유도를 의도적으로 제한해 순서를 강제한다. GTM 에이전트는 planning tooling으로 "do-not-send → research → draft → rationale → follow-ups" 체크리스트를 강제했고, 이것이 "agent wandering"을 줄이고 디버깅을 쉽게 했다고 보고한다 [src: how-we-built-langchains-gtm-agent].

여기서 가장 중요한 원칙: **권한·격리·순서 같은 불변식은 프롬프트가 아니라 코드로 강제한다.** GTM 에이전트의 1번 non-negotiable인 human-in-the-loop("rep 승인 없이는 아무것도 발송하지 않음")은 프롬프트 설득이 아니라 구조로 보장된다 [src: how-we-built-langchains-gtm-agent]. (이 레포의 SPEC §5.1과 정확히 같은 철학이다.)

durable execution/checkpoint의 정본 메커니즘은 CH-11, streaming은 CH-12, deepagents 내부 압축은 CH-22, eval 메커니즘은 Part 8에서 다룬다. 이 챕터는 "어디까지 모델, 어디부터 코드"라는 경계 설계에 집중한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph Det1["Deterministic 경계"]
      T[Trigger: Salesforce 리드 / Slack mention / Linear comment]
      Q[check_message_queue_before_model<br/>외부 메시지 주입]
    end

    subgraph Loop["Agentic 루프 (모델 주도)"]
      M[Model 호출: 다음 액션 결정]
      Tools[Tool 실행: research / draft / shell]
      M -->|tool_call| Tools
      Tools -->|관찰| M
    end

    subgraph Det2["Deterministic backstop"]
      E[ToolErrorMiddleware<br/>도구 에러 처리]
      PR[open_pr_if_needed<br/>누락된 critical step 보강]
      H[HITL gate: rep 승인 없으면 발송 금지]
    end

    T --> Q --> M
    M -->|루프 종료| PR
    Tools -.에러.-> E -.-> M
    PR --> H
    H -->|approve| Out[발송 / PR 공개]
    H -->|edit/cancel| Mem[(edit diff → 메모리 학습)]
```

ASCII로 본 middleware의 위치(루프를 감싸는 결정론적 껍질):

```
   외부 트리거
       │
   [before_model] ──► 메시지 큐 주입, 컨텍스트 하이드레이션
       │
   ┌───▼─────────────────────────┐
   │   agentic loop (LLM)        │  ◄── 판단·창의·도구선택은 여기
   │   model ↔ tools 반복         │
   └───┬─────────────────────────┘
       │
   [after_loop] ──► open_pr_if_needed, validation, HITL gate
       │
   결과(승인 후 발송)
```

## 코드 워크스루 (annotated)

아래는 Open SWE 블로그가 보여준 composition 스케치다. 정확한 파라미터·시그니처는 블로그의 예시이며, 프로덕션 적용 시 공식 docs 캐싱이 필요하다(discovery-only).

```python
create_deep_agent(
    model="anthropic:claude-opus-4-6",
    system_prompt=construct_system_prompt(repo_dir, ...),
    tools=[
        http_request,
        fetch_url,
        commit_and_open_pr,
        linear_comment,
        slack_thread_reply,
    ],
    backend=sandbox_backend,
    middleware=[
        ToolErrorMiddleware(),
        check_message_queue_before_model,
        # ... open_pr_if_needed 등
    ],
)
```

읽는 법: `tools`는 agentic 표면이다 — 모델이 자유롭게 고른다. `middleware`는 deterministic 표면이다 — 루프 주변에서 코드로 강제된다. 이 한 줄의 분리가 이 챕터의 전부다. Open SWE는 deep agents 위에 **composition**으로 얹어, 코어를 포크하지 않고 org-specific 도구·프롬프트·미들웨어를 config처럼 유지하며, deep agents가 개선되면 그 이득을 그대로 흡수하는 upgrade path를 얻는다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

세 개 미들웨어의 의미를 산문으로 짚는다. `check_message_queue_before_model`은 모델 호출 직전 훅으로, 실행 중 들어온 후속 메시지를 주입해 사용자가 작업 중에도 입력을 줄 수 있게 한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. `open_pr_if_needed`는 루프가 끝났는데 PR이 없으면 자동으로 commit·PR을 생성하는 backstop이다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. `ToolErrorMiddleware`는 도구 에러를 우아하게 잡아 루프가 깨지지 않게 한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

GTM 쪽의 결정론적 강제는 planning checklist로 표현된다. 아래는 그 의미를 의사코드로 표현한 것이다(블로그 서술의 재구성이며 정확한 API 아님 — discovery-only).

```python
# 강제 순서: 이 순서를 코드/planning tool이 보장한다
plan = [
    "do_not_send_checks",   # 지원 티켓? 팀원이 이미 연락? → 중단
    "research",             # Salesforce + Gong + LinkedIn (+ Exa fallback)
    "draft",                # 관계 상태별 skill 로드 후 작성
    "rationale",            # 왜 이 각도인지 근거 기록
    "follow_ups",           # 승인 시 후속 enroll 큐잉
]
# HITL gate: plan이 끝나도 발송은 rep 승인 이후에만
```

GTM 에이전트는 deep agents의 native planning으로 이 checklist를 일관되게 enforce했고, 그 결과 runs가 디버깅하기 쉬워지고 "agent wandering"이 줄었다고 보고한다 [src: how-we-built-langchains-gtm-agent]. 또한 입력이 spiky하기 때문에(meeting 데이터·CRM·웹 리서치가 크기·구조가 제각각) 큰 tool 결과를 virtual filesystem으로 자동 offload하는 deep agents를 택해 truncation/retrieval 레이어를 직접 만들 필요가 없었다 [src: how-we-built-langchains-gtm-agent].

## 결정 표 · Use-When / Avoid-When

| 상황 | Agentic(모델)에 맡겨라 | Deterministic(middleware/코드)으로 강제하라 |
|------|------------------------|----------------------------------------------|
| 도구 선택·리서치 깊이 | ✅ 입력이 들쭉날쭉하고 판단이 필요 | ❌ 매번 같은 도구·순서면 코드로 |
| critical step(PR 열기, 로그 남기기) | ❌ 모델이 깜빡할 수 있음 | ✅ `open_pr_if_needed` 류 backstop [src: open-swe-an-open-source-framework-for-internal-coding-agents] |
| 안전 불변식(HITL, 발송 차단) | ❌ 프롬프트로는 보장 불가 | ✅ 승인 gate를 구조로 [src: how-we-built-langchains-gtm-agent] |
| 실행 중 외부 입력 반영 | ⚠️ 모델이 polling 못함 | ✅ `check_message_queue_before_model` [src: open-swe-an-open-source-framework-for-internal-coding-agents] |
| 단계 순서 보장 | ❌ 자유 루프는 wandering | ✅ forced checklist/plan [src: how-we-built-langchains-gtm-agent] |
| 도구 에러 복구 | ⚠️ 모델 즉흥 대응은 불안정 | ✅ `ToolErrorMiddleware` [src: open-swe-an-open-source-framework-for-internal-coding-agents] |
| 작성 각도·개인화 | ✅ 관계 상태별 skill 로드 후 모델 판단 | ❌ 과도한 룰은 경직 |

**Use-When (middleware로 결정화)**: ① 빠지면 안 되는 단계, ② 위반 시 비가역적 피해(잘못된 이메일 한 통이 수개월 관계를 망침 [src: how-we-built-langchains-gtm-agent]), ③ 격리·권한·감사(audit) 요구, ④ 장기 실행 중 외부 신호 주입.

**Avoid-When (middleware로 결정화 금지)**: ① 매 입력마다 판단이 달라지는 창의적 작업, ② 룰을 추가할수록 정확도가 떨어지는 영역, ③ deep agents가 이미 native로 제공하는 것(planning, subagent isolation, filesystem offload)을 손으로 재구현하려 할 때 — 이건 upgrade path를 잃는다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

## Failure Modes & Troubleshooting

- **Prompt-only로 불변식을 강제하려는 함정**: "절대 승인 없이 보내지 마"를 system prompt에만 넣으면 결국 새어 나간다. 발송 경로 자체를 HITL gate 뒤에 두라. GTM은 이를 non-negotiable 구조로 못 박았다 [src: how-we-built-langchains-gtm-agent].
- **Agent wandering**: 자유 루프가 단계를 건너뛰거나 같은 일을 반복한다. 증상은 디버깅 난이도 급증. 처방은 forced checklist plan — 일관된 순서를 강제하면 wandering이 줄고 run이 추적 가능해진다 [src: how-we-built-langchains-gtm-agent].
- **Critical step 누락**: 에이전트가 작업은 했는데 PR을 안 열고 끝낸다. backstop middleware가 루프 종료 후 보강하게 하라 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
- **장기 실행 중 stale 입력**: 사용자가 중간에 정정했는데 에이전트가 옛 지시로 계속 간다. before-model 큐 주입으로 다음 호출에 반영하라 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
- **Context overflow**: 큰 도구 출력(파일·transcript·검색 결과)이 컨텍스트를 넘친다. deep agents의 file-based memory로 offload — 직접 truncation 레이어를 짜지 말라 [src: open-swe-an-open-source-framework-for-internal-coding-agents][src: how-we-built-langchains-gtm-agent]. (압축 메커니즘 상세는 CH-22.)
- **도구 폭증(tool sprawl)**: 도구를 누적하면 테스트·추론이 어려워진다. curated toolset이 quantity보다 중요하다 — Stripe도 약 500개를 "쌓은" 게 아니라 "선별·유지"했다고 보고된다(reported) [src: open-swe-an-open-source-framework-for-internal-coding-agents].
- **Silent regression**: 프롬프트 수정·모델 교체 후 행동이 슬쩍 바뀐다. eval을 처음부터 깔고, 설명 안 되는 drift는 버그로 취급하라 [src: how-we-built-langchains-gtm-agent]. (eval 메커니즘 정본은 Part 8.)

## Worked Example

내 가게 매니저(Store OS)의 "정산 알림 초안" 루프에 이 분할을 적용한다고 하자. 시나리오: 매출 마감 후 사장에게 정산 요약을 만들어 카톡 초안으로 보내되, **사장 승인 없이는 절대 발송 금지**.

설계를 두 표면으로 가른다.

1. **Agentic 표면(모델 판단)**: 어떤 데이터를 끌어올지(POS 매출, 환불, 인건비), 어떤 톤으로 요약할지, 이상치(예: 환불 급증)를 짚을지 여부. 입력이 가게·날짜마다 spiky하므로 모델에 맡긴다. 이는 GTM이 리서치·작성을 agentic하게 둔 것과 같은 결정이다 [src: how-we-built-langchains-gtm-agent].

2. **Deterministic 표면(middleware 강제)**:
   - `before_model`: 마감 직후 들어온 사장 메모(예: "오늘은 행사라 매출 높음")를 큐에서 주입 — Open SWE의 message queue 패턴 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
   - forced checklist: "do-not-send 체크(미마감 항목 있나?) → 데이터 수집 → 요약 작성 → 근거(왜 이 수치를 강조) → 발송 큐" 순서를 plan으로 강제 — GTM의 checklist 패턴 [src: how-we-built-langchains-gtm-agent].
   - `after_loop` backstop: 루프가 끝났는데 trace 로그가 안 남았으면 강제로 기록(감사용). Open SWE의 `open_pr_if_needed`와 같은 backstop 사고 [src: open-swe-an-open-source-framework-for-internal-coding-agents].
   - HITL gate: 발송 경로를 사장 승인 버튼(보내기/수정/취소) 뒤에 둔다. 승인 없으면 코드가 발송을 막는다. GTM이 발송을 rep 승인 뒤에 둔 것과 동일 [src: how-we-built-langchains-gtm-agent].

학습 루프까지 닫는다: 사장이 초안을 수정하면 원본↔수정본 diff를 분석해 스타일 선호(말투·길이)를 추출·저장하고, 다음 run이 이를 먼저 읽게 한다. GTM은 정확히 이 방식으로 rep edit을 구조화된 style observation으로 PostgreSQL에 per-rep 저장하고, 주간 cron으로 메모리를 compact한다고 보고한다 [src: how-we-built-langchains-gtm-agent]. (메모리 정책 정본은 Part 5.) 그리고 HITL은 안전장치일 뿐 아니라 **데이터 수집 메커니즘**이라는 점이 핵심이다 — 모든 send/edit/cancel이 학습 신호가 된다 [src: how-we-built-langchains-gtm-agent].

결과적으로 "무엇을 쓸지"는 모델이, "반드시 일어나야 하는 일(승인·순서·감사)"은 middleware가 책임진다. 이 경계가 명확할수록 run은 디버깅 가능하고, 안전 불변식은 프롬프트 운에 기대지 않는다.

## 근거 (Sources)
- [src: open-swe-an-open-source-framework-for-internal-coding-agents]
- [src: how-we-built-langchains-gtm-agent]
