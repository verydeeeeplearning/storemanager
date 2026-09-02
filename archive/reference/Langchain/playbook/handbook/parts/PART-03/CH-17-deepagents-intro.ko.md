```json
{
  "id": "HB-17-deepagents-intro",
  "title": "deepagents 입문: 4대 primitive와 멘탈 모델",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-03",
  "chapter": "CH-17",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-multi-agent-applications-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-multi-agent-applications-with-deep-agents",
      "title": "building-multi-agent-applications-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/context-management-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/context-management-for-deepagents",
      "title": "context-management-for-deepagents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-deploy-an-open-alternative-to-claude-managed-agents/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-deploy-an-open-alternative-to-claude-managed-agents",
      "title": "deep-agents-deploy-an-open-alternative-to-claude-managed-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# deepagents 입문: 4대 primitive와 멘탈 모델

deepagents는 LLM을 "오래 도는(long-running) 복잡한 작업을 끝까지 수행하는 agent"로 바꾸기 위한 오픈소스 harness다. 이 챕터는 deepagents를 처음 만나는 개발자가 머릿속에 그려야 할 멘탈 모델 — 즉 **subagents(위임)**, **skills(점진적 공개)**, **filesystem(컨텍스트 오프로딩)**, **planning(계획)** 이라는 네 가지 축 — 을 정리하고, 이들이 왜 "context 관리"라는 단일 문제를 서로 다른 각도에서 푸는 도구인지 보여준다. 정확한 함수 시그니처나 파라미터 디폴트의 정본은 본 챕터가 아니라 공식 docs(discovery-only)와 정본 챕터(CH-11/12/22/82, Part 8/10)에 있으니, 여기서는 "왜 이 모양인가"에 집중한다.

## 핵심 개념 (Mental Model)

deepagents의 출발점은 단 하나의 적: **context bloat(컨텍스트 과적재)** 다. agent가 작업을 진행할수록 컨텍스트 윈도우가 가득 차고, 모델은 채워진 컨텍스트에서 작업을 완수하는 능력이 떨어진다 — 이 현상은 외부 연구에서 "context rot"으로, 실무에서는 "dumb zone(멍청해지는 구간)"으로 불린다 [src: building-multi-agent-applications-with-deep-agents]. deepagents의 모든 primitive는 본질적으로 "유한한 working memory를 어떻게 아껴 쓰느냐"에 대한 서로 다른 답이다 [src: context-management-for-deepagents].

네 가지 축을 한 문장씩으로 요약하면 이렇다.

- **Subagents — 위임으로 컨텍스트를 격리한다.** subagent는 자기만의 컨텍스트 윈도우에서 돌고, 메인 agent에게는 20번의 tool call이 아니라 최종 결과만 돌려준다. 탐색적 작업(코드베이스 탐사, 수십 번의 웹 검색)을 격리해 메인 컨텍스트가 dumb zone에 빠르게 진입하는 것을 막는다 [src: building-multi-agent-applications-with-deep-agents].
- **Skills — 능력을 점진적으로 공개한다(progressive disclosure).** 수십 개의 tool을 처음부터 컨텍스트에 다 넣는 대신, `SKILL.md` 파일에 능력을 정의하고 agent에게는 이름과 설명만 미리 노출한다. agent가 필요하다고 판단할 때만 본문 전체를 읽어들인다 [src: building-multi-agent-applications-with-deep-agents].
- **Filesystem — 큰 데이터를 컨텍스트 밖으로 오프로딩한다.** filesystem 추상화는 list/read/write/search를 제공하고, 큰 tool 결과나 오래된 tool 입력을 디스크로 내보낸 뒤 컨텍스트에는 파일 경로 참조만 남긴다 [src: context-management-for-deepagents].
- **Planning — 길고 복잡한 작업을 계획으로 끌고 간다.** deepagents SDK는 "plan을 세우고, subagent를 띄우고, filesystem과 함께 일하는" 능력을 기본 제공해 모델 컨텍스트 윈도우를 넘어서는 작업을 수행하게 한다 [src: context-management-for-deepagents].

이 네 축은 독립적이지 않고 서로 합성된다. skills는 절차(procedure)를 정의하고, subagents는 복잡한 다단계 작업을 실행하며, subagent 역시 skills를 써서 자기 컨텍스트 윈도우를 관리할 수 있다 [src: building-multi-agent-applications-with-deep-agents]. 그리고 그 모든 것의 아래에는 filesystem이 "넘치는 것을 받아주는 백스톱"으로 깔려 있다.

중요한 관점 하나: harness는 memory와 떼어놓을 수 없다. harness의 핵심 역할이 context 관리이고, memory란 결국 context이기 때문이다. 따라서 어떤 harness를 고르느냐는 "내 agent의 memory를 누가 소유하느냐"를 고르는 것이기도 하다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. deepagents는 MIT 라이선스 오픈소스이고 model-agnostic이라, memory를 표준 포맷(`AGENTS.md`, skills, 기타 파일)으로 보관해 사용자가 소유하도록 설계됐다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[User task] --> MA[Main Agent<br/>own context window]
    MA -->|task name=...| SA1[Subagent: research<br/>isolated context]
    MA -->|task name=general-purpose| SA2[General-purpose Subagent]
    MA -.reads name+desc only.-> SK[(Skills registry<br/>SKILL.md headers)]
    SK -.full body on demand.-> MA
    SA1 -->|final summary only| MA
    SA2 -->|final summary only| MA
    MA <-->|read/write/search| FS[(Filesystem backend<br/>StateBackend / StoreBackend / FilesystemBackend)]
    SA1 <--> FS
    subgraph CC[Context compression triggers]
      T1[Offload large tool RESULTS<br/>on occurrence]
      T2[Offload large tool INPUTS<br/>~85% window]
      T3[Summarization<br/>threshold + nothing left to offload]
    end
    MA --- CC
    CC --> FS
```

위 그림에서 핵심은 두 가지 화살표다. (1) subagent에서 메인 agent로 가는 화살표는 항상 "최종 요약만" — 중간 tool call은 격리된 컨텍스트에 남는다 [src: building-multi-agent-applications-with-deep-agents]. (2) compression 트리거들은 모두 filesystem으로 데이터를 흘려보내고 컨텍스트에는 포인터만 남긴다 [src: context-management-for-deepagents].

```
ASCII: 컨텍스트 압축 3단 폭포 (cascade)

  context 사용량 증가 →
  ├─ 큰 tool 결과 발생       → [즉시] 파일로 offload + 경로 + 앞 10줄 preview
  ├─ window ~85% 도달        → 오래된 write/edit 인자(tool input) 잘라 파일 포인터로 치환
  └─ 더 offload할 게 없음     → summarization (in-context 요약 + 원본은 filesystem에 보존)
```

이 폭포 구조는 "싼 것부터 먼저" 원칙을 따른다. 손실 없는 오프로딩을 먼저 소진하고, 그래도 공간이 부족할 때만 손실적인 요약으로 떨어진다 [src: context-management-for-deepagents].

## 코드 워크스루 (annotated)

아래 스니펫은 subagent를 dict로 정의해 `create_deep_agent()`에 넘기는 기본 패턴이다. 함수/인자 이름은 블로그 예시 기준이며, 정확한 시그니처와 디폴트는 공식 docs 캐싱이 필요하다(discovery-only).

```python
from deepagents import create_deep_agent

research_subagent = {
    "name": "research-agent",
    "description": "Conducts in-depth research using web search and synthesizes findings",
    "system_prompt": "You are a thorough researcher ...",  # 상세하게
    "tools": [internet_search],          # 최소 tool set만
    "model": "openai:gpt-4o",            # Optional: 메인과 다른 모델 가능
}

agent = create_deep_agent(
    model="claude-sonnet-4-5-20250929",
    subagents=[research_subagent],
)
```

이 dict의 각 필드는 의미가 분명하다. 메인 agent는 `description`을 읽고 "어떤 subagent를 부를지"를 결정하므로 설명은 구체적이어야 한다 — "Analyzes financial data and generates investment insights with confidence scores"는 좋고 "Does finance stuff"는 나쁘다 [src: building-multi-agent-applications-with-deep-agents]. `system_prompt`에는 tool 사용 가이드와 출력 포맷(예: 500단어 이하)을 넣어 컨텍스트를 깨끗하게 유지하고, `tools`는 그 subagent에 꼭 필요한 것만 준다(이메일 agent에 web_search·database_query를 다 주지 말 것) [src: building-multi-agent-applications-with-deep-agents]. `model`을 지정하면 latency를 낮추려 더 작은 모델을 쓰는 식의 multi-model 구성이 가능하다 [src: building-multi-agent-applications-with-deep-agents].

특수 케이스로, deepagents는 메인 agent의 능력(system prompt·tools·model)을 그대로 복제한 **general-purpose** subagent를 내장한다. 특화 동작 없이 "컨텍스트 격리만" 원할 때 쓴다. 예컨대 메인이 직접 웹 검색 10번을 해 컨텍스트를 채우는 대신 `task(name="general-purpose", task="Research quantum computing trends")`로 위임하면, subagent가 내부에서 모든 검색을 수행하고 요약만 돌려준다 [src: building-multi-agent-applications-with-deep-agents].

skills 쪽은 파일시스템 규약이 전부다. `.deepagents/skills/<name>/SKILL.md` 구조에, YAML frontmatter(name·description·optional version/tags)와 본문(절차)을 둔다.

```text
.deepagents/skills/
├── deploy/SKILL.md
└── review-pr/SKILL.md
```

```python
agent = create_deep_agent(
    model="claude-sonnet-4-5-20250929",
    backend=FilesystemBackend(root_dir="/"),
    skills=[".deepagents/skills"],   # 경로로 로드
)
```

agent는 이제 skill의 이름·설명만 미리 본다. 상세 지침이 필요해지면 그때 `SKILL.md` 본문 전체를 읽는다 — 이것이 progressive disclosure의 핵심이고, 큰 tool set의 토큰 과적재를 피하는 방법이다 [src: building-multi-agent-applications-with-deep-agents]. backend는 `FilesystemBackend` 외에도 휘발성 `StateBackend`나 LangGraph store 기반 `StoreBackend`를 쓸 수 있고, 그 경우 `files` 사양으로 가상 파일을 넘겨 invoke한다 [src: building-multi-agent-applications-with-deep-agents]. (skills의 정본 설명은 CH-82, durable execution/checkpoint는 CH-11, streaming은 CH-12를 보라.)

## 결정 표 · Use-When / Avoid-When

| 상황 | 선택 | Use-When | Avoid-When |
| --- | --- | --- | --- |
| 복잡한 다단계 작업 위임 | Subagents | 중간 결과가 메인 컨텍스트를 어지럽힐 때(코드베이스 탐사 등), 병렬화로 latency를 줄이고 싶을 때 [src: building-multi-agent-applications-with-deep-agents] | 한두 번의 tool call로 끝나는 단순 작업 — 위임 오버헤드가 이득보다 큼 |
| 절차·지침 재사용 | Skills | 같은 절차를 여러 agent가 공유, tool set이 커서 토큰 bloat가 걱정 [src: building-multi-agent-applications-with-deep-agents] | 절차가 매번 달라 정적 markdown으로 못 박기 어려운 경우 |
| 특정 작업용 특화 tool 제공 | Subagents(좁은 tool set) | 팀별로 vertical을 나눠 특화하거나 모델을 달리 쓸 때 [src: building-multi-agent-applications-with-deep-agents] | tool 한두 개면 메인 agent에 직접 붙이는 게 단순 |
| 큰 tool 결과/입력 처리 | Filesystem offload | 큰 파일 읽기·대용량 API 응답이 컨텍스트를 초과할 때 [src: context-management-for-deepagents] | 결과가 작아 오프로딩의 재조회 비용만 늘 때 |
| working memory가 한계 근접 | Summarization | 더 offload할 게 없을 때의 최후 수단 [src: context-management-for-deepagents] | goal drift 위험이 큰 짧은 작업 — 요약이 의도를 날릴 수 있음 |
| memory 소유권·model 선택권이 중요 | open harness(deepagents) | 벤더 lock-in을 피하고 자체 호스팅으로 memory를 소유하려 할 때 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents] | (해당 없음 — 운영/배포 정본은 Part 10) |

핵심 지침: 이것은 either-or가 아니다. skills가 절차를 정의하고 subagents가 복잡한 실행을 맡으며, subagent가 다시 skills로 자기 컨텍스트를 관리하는 합성이 정석이다 [src: building-multi-agent-applications-with-deep-agents].

## Failure Modes & Troubleshooting

- **Goal drift (가장 음험한 실패).** summarization 후 agent가 사용자 의도를 잃는 것. 증상은 요약 직후 턴에서 갑자기 명확화를 요청하거나, 잘못 "작업 완료"를 선언하는 식으로 드러난다. 더 미묘한 이탈은 원인 추적이 어렵다 [src: context-management-for-deepagents]. **대응:** summarization prompt에 session intent·next steps 전용 필드를 두면 개선된다(reported) [src: context-management-for-deepagents].
- **Recoverability 실패.** 요약으로 사라진 정보를 다시 못 꺼내는 것. 압축은 핵심 정보가 여전히 접근 가능해야만 유용하다. **대응:** "needle-in-the-haystack" 테스트 — 초반에 사실 하나를 심고, summarization을 강제로 일으킨 뒤, 그 사실이 active context에 없는 상태에서 filesystem search로 복구해 작업을 마치게 한다 [src: context-management-for-deepagents].
- **압축 신호가 너무 드물어 디버깅이 안 됨.** 실제 벤치마크(예: `terminal-bench`)에서는 compression이 산발적으로만 일어나 영향 분리가 어렵다 [src: context-management-for-deepagents]. **대응:** 디폴트(85%) 대신 10–25%에서 공격적으로 트리거해 이벤트 수를 늘려 구성 간 비교를 쉽게 한다(평가는 Part 8 정본) [src: context-management-for-deepagents].
- **subagent 라우팅 오류.** 메인 agent가 엉뚱한 subagent를 부르는 것. 원인은 대개 모호한 `description`이다. **대응:** 입력/출력·신뢰도까지 명시한 구체적 설명을 쓴다 [src: building-multi-agent-applications-with-deep-agents].
- **subagent tool 과적재.** subagent에 불필요한 tool을 다 줘서 토큰과 오작동이 늘어남. **대응:** tool set을 최소화한다 [src: building-multi-agent-applications-with-deep-agents].
- **memory lock-in.** harness가 닫혀 있으면 memory도 닫힌 API 뒤로 잠긴다. agent가 학습으로 쌓은 memory가 자산이 되는데, 폐쇄형에서는 모델/harness를 옮기는 순간 memory를 리셋해야 한다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. **대응:** memory를 표준 포맷으로 저장하고 자체 호스팅으로 소유한다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

## Worked Example

내 가게 매니저 맥락에 빗댄 시나리오: "지난주 매출 이상 징후를 조사하고 대응안을 초안으로 만들어라"라는 작업이 들어왔다고 하자.

1. **메인 agent가 plan을 세운다.** 길고 다단계인 작업이므로 planning 능력으로 (a) 데이터 조사, (b) 원인 가설, (c) 대응 초안의 순서를 잡는다 [src: context-management-for-deepagents].
2. **조사는 subagent로 격리한다.** `research-agent`에게 "매출/주문/환불 로그를 뒤져 이상 구간을 찾으라"고 위임한다. subagent는 자기 컨텍스트에서 수십 번의 조회를 수행하고, 메인에는 "토요일 14–16시 환불 급증, 추정 원인 3개" 같은 요약만 돌려준다 — 중간 20번의 조회는 메인 컨텍스트에 들어오지 않는다 [src: building-multi-agent-applications-with-deep-agents].
3. **큰 로그 덤프는 filesystem이 받아낸다.** 조회 결과가 20k 토큰을 넘기면 자동으로 파일로 오프로딩되고 컨텍스트에는 경로 + 앞 10줄 preview만 남는다. 이후 필요할 때 `read_file`로 재조회한다 [src: context-management-for-deepagents].
4. **대응 절차는 skill로 재사용한다.** "환불 급증 대응" 같은 반복 절차를 `SKILL.md`로 두면, agent는 이름·설명만 보고 있다가 이 단계에서 본문을 읽어 절차를 따른다 [src: building-multi-agent-applications-with-deep-agents].
5. **세션이 길어지면 압축이 작동한다.** window가 85%에 닿으면 오래된 write 인자가 포인터로 치환되고, 그래도 부족하면 summarization이 일어나되 원본 대화는 filesystem에 보존된다. needle 테스트로 "초반에 본 환불 급증 시각"을 요약 후에도 복구할 수 있는지 검증해 둔다 [src: context-management-for-deepagents].
6. **운영으로 가면 open harness의 가치가 드러난다.** 이 agent가 쌓는 매장별 memory는 표준 포맷으로 내 DB에 남아, 모델을 바꿔도 리셋되지 않는다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. (배포/플릿 운영의 normative 절차는 Part 10 정본을 따른다.)

이 흐름에서 네 primitive가 한 작업 안에서 어떻게 합쳐지는지가 보인다: planning이 뼈대를, subagents가 격리된 실행을, skills가 재사용 절차를, filesystem이 컨텍스트 백스톱을 맡는다.

## 근거 (Sources)
- [src: building-multi-agent-applications-with-deep-agents]
- [src: context-management-for-deepagents]
- [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]
