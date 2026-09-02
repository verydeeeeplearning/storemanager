```json
{
  "id": "HB-85-agent-builder",
  "title": "LangSmith Agent Builder: 프롬프트→배포된 no-code agent",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-10",
  "chapter": "CH-85",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langsmith-agent-builder-generally-available/article.md",
      "url": "https://www.langchain.com/blog/langsmith-agent-builder-generally-available",
      "title": "langsmith-agent-builder-generally-available",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry/article.md",
      "url": "https://www.langchain.com/blog/new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry",
      "title": "new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# LangSmith Agent Builder: 프롬프트→배포된 no-code agent

LangSmith Agent Builder는 "코드를 쓰지 않는 사람"이 자연어 목표 하나로 배포 가능한 agent를 만들도록 설계된 제품이다. 핵심 발상은 agent를 "참모(chief of staff)"처럼 다루는 것 — 무엇이 필요한지 말하면 agent가 방법을 알아서 찾고, 피드백으로 개선된다 [src: langsmith-agent-builder-generally-available]. 이 챕터는 Part 10(플랫폼 운영) 관점에서 Agent Builder를 "프롬프트→도구 선택→승인 게이트→배포→fleet 운영"이라는 제품 파이프라인으로 읽는다. 이것은 패턴/아키텍처 증거이지 normative API 정의가 아니며, 정확한 화면·버튼·SDK 시그니처는 공식 docs 캐싱이 필요하다.

## 핵심 개념 (Mental Model)

Agent Builder의 멘탈 모델은 전통적 workflow 자동화의 반대편에 있다. if-this-then-that 분기를 일일이 그리거나 의존성을 손으로 관리하지 않고, 목표를 말로 기술하면 시스템이 접근 방식을 스스로 결정한다 [src: langsmith-agent-builder-generally-available]. 즉 "그래프를 사람이 설계"하는 모델이 아니라 "목표를 주면 agent가 계획·반복하여 완수하거나, 민감 작업 전 권한을 요청"하는 plan-and-iterate 모델이다 [src: langsmith-agent-builder-generally-available].

이 멘탈 모델의 네 기둥은 다음과 같다.

1. **Goal-first authoring.** 사용자는 단계를 매핑하지 않고 목표("Send me a daily meeting brief.")만 자연어로 준다. Agent Builder가 상세 instruction을 생성하고, 필요한 tool을 선택하며, 필요 시 subagent까지 동원한다 [src: langsmith-agent-builder-generally-available].

2. **Conversation-as-setup.** 한 번의 대화 자체가 agent 설정이다. 채팅으로 작업을 진행하며 출력을 피드백으로 다듬은 뒤, 그 대화를 한 번의 클릭으로 재사용 가능한 agent로 전환한다. 별도의 prompt engineering이나 if/then 로직이 없다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

3. **Central Chat + tool registry.** 워크스페이스에 연결된 모든 tool에 접근하는 단일 "Chat" agent가 있어, 전용 agent를 만들지 않고도 질문·실행이 가능하다. tool은 한 곳(registry)에서 보기·인증·추가하며 admin 거버넌스가 붙는다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

4. **HITL by default.** 민감 작업(메시지 전송, 티켓 생성 등)은 실행 전에 사용자를 루프에 넣어 승인을 받는다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 이 승인 게이트의 런타임 메커니즘(interrupt/resume의 정본)은 CH-11(durable execution)을 참조한다.

확장 축은 운영(fleet) 관점이다: agent를 워크스페이스에서 공유·복제, remote MCP server로 tool 추가, 모델 BYO(cost/latency/capability 최적화), 그리고 product 내장 또는 더 큰 graph의 subagent로 API 호출 [src: langsmith-agent-builder-generally-available]. deep agents의 '런타임 메커니즘'은 Part 3, 여기서는 '플랫폼 운영' 측면만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[사용자: 자연어 목표] --> CHAT[Central Chat agent]
    CHAT --> PLAN[Plan: 접근 방식 결정]
    PLAN --> SEL[Tool 선택 + subagent 동원]
    SEL --> REG[(Tool Registry\nSlack/Gmail/Linear/MCP)]
    SEL --> EXEC[단계별 실행]
    EXEC --> GATE{민감 작업?}
    GATE -- 예 --> HITL[승인 요청 → 사용자]
    HITL -->|승인| EXEC
    GATE -- 아니오 --> EXEC
    EXEC --> OUT[출력 + 피드백 루프]
    OUT -->|"Turn into agent"| AGENT[재사용 agent]
    AGENT --> TRIG[트리거: manual / schedule / event]
    AGENT --> SHARE[공유·복제 / API subagent / product embed]
    FILES[파일 업로드 CSV·이미지·텍스트] --> CHAT
    REG -.admin 거버넌스.-> ADMIN[Workspace admin]
```

위 흐름은 두 소스가 묘사한 동작 순서 — "plan → 적합 tool 결합 → 단계별 실행 → 승인 필요 시 loop-in"를 그대로 옮긴 것이다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 파일 업로드는 connected tool 데이터와 채팅 입력에 더해진 제3의 입력 소스다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

## 코드 워크스루 (annotated)

Agent Builder는 no-code 제품이므로 "코드"는 주로 외부에서 호출하거나 트리거하는 경계에서 나타난다. 두 소스는 (a) API/subagent 호출, (b) remote MCP server tool 연결, (c) 트리거(스케줄/이벤트)를 명시한다 [src: langsmith-agent-builder-generally-available] [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 아래는 그 경계를 개념적으로 보여주는 의사 스니펫이다. 정확한 엔드포인트·인증 헤더·SDK 클래스명은 공식 docs 캐싱이 필요(discovery-only)하며, 아래 식별자는 형태 예시일 뿐 실제 시그니처가 아니다.

```python
# 개념 예시 — 실제 API 시그니처 아님(공식 docs 캐싱 필요)
# (1) 더 큰 graph 안에서 Agent Builder agent를 subagent로 호출
def call_store_briefing_subagent(workspace, agent_id, payload):
    # 배포된 agent를 API로 호출하여 결과를 받아 상위 graph로 전달
    result = workspace.invoke_agent(agent_id, input=payload)
    return result["output"]

# (2) tool registry: remote MCP server로 추가 tool 노출 (admin만 추가 가능)
registry = {
    "slack": {"auth": "oauth", "added_by": "workspace_admin"},
    "gmail": {"auth": "oauth", "added_by": "workspace_admin"},
    "mcp_internal": {"type": "remote_mcp", "url": "https://mcp.example/store"},
}

# (3) 트리거 바인딩: 수동 / 스케줄 / 외부 이벤트
triggers = ["manual", {"schedule": "daily 08:00"}, {"event": "slack_message"}]
```

설계 의도를 산문으로 짚는다. (1)에서 배포된 agent를 product에 내장하거나 더 큰 graph의 subagent로 호출할 수 있다는 점은 소스가 명시한 확장 경로다 [src: langsmith-agent-builder-generally-available]. (2)의 tool registry는 "한 곳에서 보기·인증·추가"이며 새 tool 추가는 workspace administrator만 가능해 거버넌스를 보장한다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 새 tool을 연결하면 즉시 모든 agent에서 사용 가능해진다는 점도 운영상 중요한 성질이다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. (3)의 트리거 세 가지(manual, schedule, external event 예: Slack 메시지·이메일)는 생성된 agent를 실제로 가동하는 방법으로 소스에 직접 열거된다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 | 근거 |
|---|---|---|
| 비개발 동료가 routine work(리서치·팔로업·스케줄·status check)를 자동화 | **Use** Agent Builder | 코드 없이 목표만으로 agent 생성, 이미 수천 개 production 배포 보고 [src: langsmith-agent-builder-generally-available] |
| 여러 앱·문서·tool을 넘나드는 "tab-hopping" 작업 | **Use** | 다중 tool을 needs 기반으로 엮음 [src: langsmith-agent-builder-generally-available] |
| 일회성 ad hoc 질문/실행 | **Use** Central Chat | 전용 agent 없이 모든 tool 접근 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry] |
| CSV·이미지·스타일 가이드 기반 분석/처리 | **Use** 파일 업로드 | 데이터 분석·이미지 처리·레퍼런스 제공 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry] |
| 결정론적 룰엔진·규제 워크플로(분기를 코드로 강제해야 함) | **Avoid** (또는 코드 graph 병행) | Agent Builder는 plan-and-iterate형, if/then 로직을 의도적으로 제거 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry] |
| 엄격한 권한 격리·cross-tenant 불변식이 핵심 | **Caution** | admin tool 거버넌스는 있으나, 강한 격리는 코드/테스트로 강제(본 레포 SPEC §5.1 원칙). registry 거버넌스는 admin-only 추가 수준 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry] |
| 모델 cost/latency 최적화 필요 | **Use** BYO model | 작업별 모델 선택 가능 [src: langsmith-agent-builder-generally-available] |

## Failure Modes & Troubleshooting

- **승인 게이트 누락으로 부작용 발생.** 민감 작업이 사용자 승인 없이 실행되면 위험하다. Agent Builder는 메시지 전송·티켓 생성 같은 작업 전에 loop-in 하도록 설계되어 있으므로, 작업이 "sensitive"로 분류되는지 확인한다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 승인 게이트의 정확한 일시정지/재개 메커니즘은 CH-11을 참조한다.
- **tool 인증 만료.** 연결된 tool이 재인증을 요구하면 호출이 실패한다. tool registry가 재인증 필요 상태를 즉시 표시하므로, 워크스페이스 설정에서 상태를 확인·재인증한다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].
- **agent가 tool에 접근 못 함(권한/거버넌스).** 새 tool은 admin만 추가할 수 있다. 비-admin이 tool 부재로 막히면 admin에게 registry 추가를 요청해야 한다 — 추가 즉시 모든 agent에 노출된다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].
- **여러 chat 진행 시 진행 상황 혼선.** 다중 chat은 독립 실행되므로, 각 thread로 돌아가 진행·승인·후속 질문을 따로 처리해야 한다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].
- **"좋은 출력"의 기준 부재.** 대화 없이 생성된 agent는 기대 출력을 모를 수 있다. 소스는 실제 대화에서 시작한 agent가 이미 "좋은 출력이 무엇인지" 알게 된다고 본다 — 따라서 충분히 피드백을 준 대화를 agent로 전환하는 것이 권장 패턴이다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].
- **잘못된 작업을 deterministic하게 기대.** Agent Builder는 plan-and-iterate형이라 동일 입력에 단계가 달라질 수 있다. 결정성이 필수면 코드 graph로 강제한다(본 레포 원칙). 벤더가 제시한 효율/속도 수치는 본 소스에 명시 수치가 없으므로 인용하지 않는다.

## Worked Example

"내 가게 매니저"의 운영자 페르소나로 풀어 본다. 매장 점주(비개발자)가 매일 아침 운영 브리핑을 자동화하고 싶다고 하자. 소스의 "daily meeting brief" 패턴을 매장 맥락으로 옮긴다 [src: langsmith-agent-builder-generally-available].

1. **목표 기술.** Central Chat에 "어제 매출 CSV를 분석해서 이상 항목을 찾고, 오늘 발주가 필요한 품목을 Slack으로 보내줘"라고 말한다. 전용 agent를 미리 만들 필요 없이 Chat이 plan을 세우고 적합 tool을 끌어온다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

2. **파일 업로드.** 어제 매출 CSV를 채팅에 직접 올린다. 업로드된 CSV로 트렌드를 찾고 팀에 리포트를 보내는 흐름은 소스가 명시한 "Analyze data on the fly" 사례와 동일하다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

3. **승인 게이트.** agent가 Slack 메시지를 보내려는 순간, 민감 작업이므로 실행 전 승인을 요청한다. 점주가 내용을 확인하고 승인하면 발송된다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

4. **agent로 전환.** 출력이 마음에 들 때까지 피드백으로 다듬은 뒤 "이 대화를 재사용 agent로" 전환한다. 이제 별도 prompt engineering 없이 매일 도는 agent가 생긴다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

5. **트리거·운영.** 이 agent를 매일 08:00 스케줄로 돌리거나, 특정 Slack 메시지 이벤트에 반응하도록 묶는다 [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]. 팀이 커지면 워크스페이스에서 다른 점포 매니저가 이 agent를 복제·적응시키고, 내부 시스템 tool은 remote MCP server로 registry에 추가한다(admin 승인) [src: langsmith-agent-builder-generally-available] [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry].

이 예시에서 보듯, 제품 가치는 "대화 한 번이 곧 설정"이라는 점과 "민감 작업 전 사람 승인"이라는 두 성질에서 나온다. 다만 권한 격리·룰 결정성처럼 본 레포가 코드/테스트로 강제하는 불변식은 Agent Builder의 거버넌스(admin-only tool 추가)만으로 대체되지 않으며, 그 강제는 여전히 백엔드 커널의 책임이다.

## 근거 (Sources)
- [src: langsmith-agent-builder-generally-available]
- [src: new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry]
