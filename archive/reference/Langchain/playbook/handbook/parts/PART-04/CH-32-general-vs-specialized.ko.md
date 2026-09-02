```json
{
  "id": "HB-32-general-vs-specialized",
  "title": "General-Purpose vs Specialized: Fleet 두 유형과 graduation",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-04",
  "chapter": "CH-32",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/why-fleet-has-both-general-purpose-chat-and-specialized-agents/article.md",
      "url": "https://www.langchain.com/blog/why-fleet-has-both-general-purpose-chat-and-specialized-agents",
      "title": "why-fleet-has-both-general-purpose-chat-and-specialized-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/choosing-the-right-multi-agent-architecture/article.md",
      "url": "https://www.langchain.com/blog/choosing-the-right-multi-agent-architecture",
      "title": "choosing-the-right-multi-agent-architecture",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# General-Purpose vs Specialized: Fleet 두 유형과 graduation

에이전트 플릿(fleet)을 운영하려고 마음먹는 순간 가장 먼저 마주치는 설계 질문은 "에이전트를 몇 개나, 어떤 모양으로 둘 것인가"가 아니다. 진짜 질문은 "이 일이 **일회성 작업(ad hoc)** 인가, 아니면 **반복되는 책임(recurring responsibility)** 인가"이다. 이 챕터는 이 한 축을 따라 에이전트를 두 유형으로 가르는 사고법 — General-Purpose Chat과 Specialized Agent — 과, 일회성 작업이 반복 패턴으로 굳어질 때 전자에서 후자로 **승급(graduation)** 시키는 운영 모델을 다룬다. 이는 플랫폼 운영(managed fleet) 관점의 분류이며, deep agents의 런타임 메커니즘 자체는 Part 3, 멀티에이전트 토폴로지의 정본 비교는 같은 Part 4의 인접 챕터로 미룬다.

## 핵심 개념 (Mental Model)

에이전트 작업은 대체로 두 가지 패턴 중 하나로 떨어진다. 첫째는 일회성이다. 도움을 요청하면 에이전트가 몇 개 도구에서 컨텍스트를 모으고, 무엇이 바뀌었는지 추론해 답을 주고, 그걸로 일이 끝난다. 둘째는 인식 가능한 패턴을 따르는 작업이다. 매번 같은 지침과 컨텍스트에 의존하고, 같은 도구를 쓰며, 실행할 때마다 일관된 판단을 요구한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

많은 AI 제품의 실패 모드는 이 두 패턴을 모두 "일회성 채팅"으로 취급하는 것이다. 빠른 질문에는 통하지만, 일이 반복되면 무너진다. 매번 프롬프트를 다시 쓰고, 컨텍스트를 다시 쌓고, 채팅 스레드를 운영 프로세스처럼 굴리게 된다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]. 핵심 통찰은 **작업의 난이도가 아니라 작업의 모양(task shape)이 유형을 결정한다**는 것이다. 일회성 작업도 복잡할 수 있고, 반복 작업도 단순할 수 있다. 판단 기준은 단 하나, "이 일이 재사용 가능한 패턴인가"이다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

두 유형의 본질적 차이는 **메모리가 작업 간에 어떻게 지속되는가**에 있다. General-Purpose Chat은 thread-level 컨텍스트만 갖는다. 스레드가 무슨 일이 있었는지 담고 있다가, 스레드가 끝나면 일도 끝난다. Specialized Agent은 작업(job)에 스코프된 지속 메모리를 갖는다. 사실을 기억하고, 시간이 지나며 갱신하고, 다음 실행에서 다시 일러줄 필요 없이 그 사실을 쓴다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]. 예컨대 Linear 티켓을 관리하는 PM 에이전트는 한 엔지니어가 백엔드 이슈를 선호하고, 다른 엔지니어는 티켓을 잘게 쪼개주길 원하며, 릴리스 차단 버그는 즉시 에스컬레이션해야 한다는 것을 학습한다. 이런 사실은 매주 월요일 누군가 다시 쓰는 프롬프트에 살아서는 안 되고, 에이전트의 working memory가 되어야 한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

여기서 한 가지 분류상의 주의: 멀티에이전트 아키텍처 선택(subagents/skills/handoffs/router)은 **"한 에이전트를 어떻게 만드는가"** 의 내부 토폴로지 질문이고, General vs Specialized는 **"이 작업을 어떤 운영 모드에 둘 것인가"** 의 플릿 질문이다. 단일 에이전트로 시작해 도구를 먼저 추가하고, 명확한 한계에 부딪힐 때만 멀티에이전트로 승급하라는 원칙은 양쪽에 공통으로 적용된다 [src: choosing-the-right-multi-agent-architecture].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[사용자 요청] --> Q{재사용 가능한 패턴인가?}
    Q -->|일회성 / 탐색적| GPC[General-Purpose Chat]
    Q -->|반복 / 스케줄 / 이벤트| SA[Specialized Agent]

    GPC --> GPCm[thread-level 컨텍스트<br/>워크스페이스 통합 도구<br/>per-thread Computer Access]
    GPCm --> END1[스레드 종료 = 작업 종료]

    SA --> SAcfg[durable instructions<br/>scoped tools / skills<br/>model 선택 / subagents<br/>triggers & schedules<br/>job-scoped memory]
    SAcfg --> RUN[트리거/스케줄로 반복 실행]
    RUN --> MEM[(working memory<br/>실행 간 누적·진화)]
    MEM --> RUN

    GPC -. "패턴이 반복되면<br/>graduation" .-> SA
```

승급 흐름은 단방향이 아니라 자연스러운 생애주기다. 유용한 일회성 작업은 General-Purpose Chat에서 시작하고, 그 작업이 팀의 일하는 방식의 일부가 되면 Fleet이 durable instructions, scoped tools, memory, 적절한 실행 방식을 갖춘 Specialized Agent으로 전환한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

```
[ 운영 스펙트럼 ]

  assistance(보조)  ─────────────────────────▶  delegation(위임)
  ┌────────────────┐                         ┌────────────────────┐
  │ General-Purpose│   "패턴이 굳는다"        │ Specialized Agent  │
  │  - 설정 없음     │ ─── graduation ───▶     │  - 설정 일관        │
  │  - 즉시 시작     │                         │  - owner 존재       │
  │  - thread 메모리 │                         │  - job 메모리 진화  │
  └────────────────┘                         └────────────────────┘
```

## 코드 워크스루 (annotated)

Fleet은 제품 UI 기반의 매니지드 플랫폼이라 이 챕터의 source는 정규(normative) API가 아니다. 아래는 **개념을 코드 형태로 모델링한 의사 코드**이며, 정확한 SDK 시그니처·클래스명·파라미터는 공식 docs 캐싱이 필요하다(discovery-only). 분류 판단과 승급 로직의 *형태*만 보이려는 의도다.

```python
# 1) 작업의 "모양"으로 유형을 라우팅하는 판단 함수 (개념 모델)
def classify_task(task):
    # 난이도가 아니라 '재사용 가능한 패턴인가'가 기준
    if task.is_recurring or task.has_trigger or task.is_scheduled:
        return "specialized"
    return "general_purpose"   # 일회성/탐색적/ad hoc
```

위 분류의 근거는 "task shape이 task difficulty보다 중요하며, 일회성 작업은 복잡할 수 있고 반복 작업은 단순할 수 있다"는 원칙이다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

```python
# 2) General-Purpose Chat: 사전 설정 없이 요청만으로 시작
session = general_purpose_chat()             # 도구/프롬프트/스킬 사전 결정 불필요
session.use_workspace_integrations()          # 워크스페이스 통합 접근
session.enable_computer_access(per_thread=True)  # 스레드별 컨텍스트 격리
result = session.run("지난주 Slack/PR/Linear/캘린더 따라잡아줘")
session.end()                                 # 스레드 종료 = 작업 종료
```

General-Purpose Chat은 어떤 도구·프롬프트·스킬을 미리 줄지 정하지 않고도 워크스페이스 전반의 광범위한 작업을 처리하도록 만들어졌고, Computer Access는 스레드 단위로 켜져 채팅마다 컨텍스트가 격리된다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

```python
# 3) Specialized Agent: 7개 구성 축을 명시적으로 고정
agent = specialized_agent(
    instructions=PLANNING_PROMPT,         # 역할·결정규칙·출력포맷·에스컬레이션·경계
    tools=[linear, github],               # 작업에 필요한 것만 scoped
    model="strong-model",                 # 메인은 강한 모델
    subagents=[summarizer(model="small")],# 컨텍스트 집약 작업 오프로드
    skills=[workspace_skill, private_skill],
    triggers=[schedule("매주 월요일 09:00")],
    computer_access=PerAgentComputer(),   # 실행 간 컨텍스트 유지 옵션
    memory=JobScopedMemory(),             # 사실을 기억·갱신·재사용
)
```

Specialized Agent은 instructions, tools, models, subagents, skills, triggers/schedules, Computer Access를 구성 가능하며, supervisor가 계획·검토에는 강한 모델을, 좁은 하위작업에는 작은 모델을 써 속도·비용·성능을 최적화할 수 있다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]. subagent로 컨텍스트 집약 작업을 분리하는 것은 별도 대화 히스토리로 메인 컨텍스트 오염을 막기 위함이며, 이 중앙집중식 오케스트레이션 패턴의 정본 비교는 인접 챕터에서 다룬다 [src: choosing-the-right-multi-agent-architecture].

```python
# 4) graduation: 일회성 → 반복 책임으로 승급
if pattern_keeps_recurring(session.history):
    promoted = fleet.promote_to_specialized(
        from_thread=session,              # 기존 스레드를 출발점으로
        # Fleet이 instructions/tools/skills/triggers/subagents/memory를 채움
    )
    # 팀은 더 이상 "프롬프트를 기억하는 사람"에 의존하지 않는다 → 일에 owner가 생긴다
```

승급의 가치는 명확하다. 패턴이 계속 돌아오면 Fleet이 durable form을 주고, 그러면 팀은 그 작업을 프롬프트할 줄 아는 사람에게 더는 의존하지 않게 되며, 일에는 다시 돌릴 수 있는 owner가 생긴다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## 결정 표 · Use-When / Avoid-When

| 구성 축 | General-Purpose Chat | Specialized Agent |
| --- | --- | --- |
| 최적 작업 | 일회성·탐색적·ad hoc | 반복·스케줄·이벤트 기반 |
| 설정 | 없음. 요청으로 시작 | instructions/tools/skills/model/triggers 구성(수동 또는 AI 보조) |
| 도구 | 사용 가능한 워크스페이스 통합 | 작업에 필요한 것만 scoped |
| subagents | 일반 subagent | 독립 모델·도구·프롬프트의 커스텀 subagent |
| skills | 워크스페이스 skill | 워크스페이스 + private agent skill |
| 메모리 | thread-level 컨텍스트 | job-scoped 지속 메모리 + thread-level |
| Computer Access | per-thread | per-thread 또는 per-agent 선택 |

위 표는 source의 분류표를 정리한 것이다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

**Use General-Purpose When**: 일이 광범위하거나 일시적일 때. 휴가 복귀 후 따라잡기, 계정 리서치, 문서 요약, CSV 분석, 응답 초안처럼 한 번 하고 끝나도 되는 작업. 이런 건 가볍게 유지해야 한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

**Use Specialized When**: 일이 반복 위임하고 싶은 책임이 되었을 때. 주간 플래닝 업데이트, 인박스 관리, 고객 리서치 브리프, 백로그 정비처럼 매번 같은 기대치를 누가 다시 설명하지 않아야 하는 작업 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

**Avoid Specialized When**: 패턴이 아직 굳지 않았을 때. 미숙한 일회성 작업을 성급히 Specialized로 만들면 빈 설정 화면 비용만 치르고 재사용 이득은 없다. 먼저 단일 에이전트와 좋은 프롬프트로 시작하고, 도구를 먼저 더하고, 명확한 한계에 부딪힐 때만 승급하라는 일반 원칙이 그대로 적용된다 [src: choosing-the-right-multi-agent-architecture].

**Avoid General-Purpose When**: 같은 일을 매번 다시 프롬프트하고 컨텍스트를 다시 쌓고 있다면 — 그건 채팅 스레드를 운영 프로세스로 오용하는 신호다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## Failure Modes & Troubleshooting

- **모든 것을 채팅으로 취급(monolithic chat)**: 반복 작업을 General-Purpose에 밀어넣으면 프롬프트 재작성·컨텍스트 재구축이 누적되고 스레드가 프로세스를 흉내 낸다. 증상은 "매주 같은 설명을 반복". 처방은 Specialized로 graduation [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

- **조기 승급(premature specialization)**: 한두 번 쓴 작업을 Specialized로 만들면 설정 오버헤드만 남는다. task shape이 안정적 패턴으로 확인될 때까지 General-Purpose에 두라 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

- **프롬프트에 사는 메모리(memory-in-prompt)**: 사람·정책별 선호를 instructions 프롬프트에 박아두면 매주 손으로 갱신해야 한다. 변하는 사실은 instructions가 아니라 job-scoped working memory로 옮긴다. instructions는 안정적이고 memory는 진화한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

- **컨텍스트 오염(context pollution)**: 컨텍스트 집약 하위작업을 메인 에이전트에서 돌리면 메인 컨텍스트가 오염된다. 별도 대화 히스토리를 가진 subagent로 오프로드한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]. 다만 subagent 패턴은 결과가 메인으로 되돌아오며 상호작용마다 모델 호출이 1회 추가되는 trade-off가 있으므로 latency·token 비용을 감안한다 [src: choosing-the-right-multi-agent-architecture].

- **Computer Access 스코프 오설정**: 실행 간 컨텍스트를 유지해야 하는데 per-thread로 두면 매 실행이 리셋된다. 반대로 격리가 필요한데 per-agent로 공유하면 누수가 생긴다. 유지가 필요하면 per-agent, 격리가 필요하면 per-thread로 명시 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

- **모델 단일화(one-model-fits-all)**: 메인과 subagent에 같은 모델을 쓰면 비용·속도가 비효율적이다. 계획·검토는 강한 모델, 좁은 하위작업은 작은 모델로 분리한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## Worked Example

상황: PM이 매주 월요일 릴리스 상태를 점검한다. 처음에는 단발 요청이다.

1. **General-Purpose에서 시작**. PM이 "지난주 Linear에서 뭐가 배포됐고 차단된 작업이 뭔지 정리해줘"라고 묻는다. Fleet이 Linear·GitHub에서 컨텍스트를 모아 요약을 주고 스레드는 끝난다. 한 번이면 충분한 작업이므로 가볍게 둔다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

2. **패턴 인식**. 같은 요청이 매주 반복된다. task shape이 "재사용 가능한 패턴"으로 확인된다. 난이도는 낮지만 모양이 반복적이라 승급 후보다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

3. **Specialized로 graduation**. Fleet이 기존 스레드를 출발점 삼아 에이전트를 구성한다. instructions에 출력 포맷·에스컬레이션 규칙(릴리스 차단 버그 즉시 알림), tools에 Linear·GitHub, trigger에 "매주 월요일 09:00" 스케줄을 건다. 계획/검토에는 강한 모델, 티켓 요약 같은 좁은 작업은 작은 모델의 subagent로 분리해 메인 컨텍스트 오염을 막는다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

4. **메모리 진화**. 실행을 거듭하며 에이전트는 "엔지니어 A는 백엔드 이슈 선호, B는 티켓 잘게 분할 선호"를 job-scoped memory에 쌓는다. 이 사실은 매주 프롬프트로 다시 주지 않아도 다음 실행에 반영된다. instructions는 안정적이되 memory가 작업 변화에 맞춰 진화한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

5. **owner 확립**. 이제 이 일은 특정 사람의 프롬프트 노하우가 아니라 다시 돌릴 수 있는 owner(에이전트)를 갖는다. 팀은 assistance에서 시작해 반복 작업을 delegation으로 승급시킨 것이다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

내부 토폴로지 선택(subagent를 쓸지, skill로 progressive disclosure를 할지 등)은 별개의 결정 축이다. 작업이 단일 에이전트로 충분하면 거기서 멈추고, 도구를 먼저 더하고, 명확한 한계에 부딪힐 때만 멀티에이전트로 승급하라는 원칙이 이 예제 4단계의 subagent 도입을 정당화한다 [src: choosing-the-right-multi-agent-architecture].

## 근거 (Sources)
- [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]
- [src: choosing-the-right-multi-agent-architecture]
