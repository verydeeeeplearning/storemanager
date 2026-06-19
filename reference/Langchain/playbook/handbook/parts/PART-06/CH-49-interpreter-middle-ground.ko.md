```json
{
  "id": "HB-49-interpreter-middle-ground",
  "title": "Interpreter: 도구호출과 풀 샌드박스 사이 중간지대",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-49",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/give-your-agents-an-interpreter/article.md",
      "url": "https://www.langchain.com/blog/give-your-agents-an-interpreter",
      "title": "give-your-agents-an-interpreter",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/interpreter-skills/article.md",
      "url": "https://www.langchain.com/blog/interpreter-skills",
      "title": "interpreter-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Interpreter: 도구호출과 풀 샌드박스 사이 중간지대

에이전트에게 능력을 주는 방식은 보통 두 극단으로 갈린다. 한쪽은 도구를 하나씩 붙여 모델이 한 번에 하나씩 호출하게 하는 serial tool loop, 다른 한쪽은 bash가 도는 sandbox를 통째로 내주는 환경형 실행이다. Interpreter는 그 사이의 빈자리를 메우는 세 번째 표면이다. 작고 임베디드된 런타임을 에이전트 루프 안에서 돌려, 모델이 코드로 다단계 작업을 표현하되 그 코드가 무엇을 만질 수 있는지는 harness가 통제한다 [src: give-your-agents-an-interpreter]. 이 챕터는 interpreter의 멘탈 모델, host bridge 경계, programmatic tool calling, 그리고 그것을 재사용 가능한 단위로 굳히는 interpreter skill까지를 다룬다.

## 핵심 개념 (Mental Model)

Interpreter는 "작은 코드 실행기"가 아니라 "의도적으로 빈약한 코드 실행기"다. 기능적으로는 에이전트에게 Python/Node REPL을 쥐어준 느낌이라, 변수 정의·값 검사·헬퍼 함수 작성·호출 간 상태 재사용이 된다 [src: give-your-agents-an-interpreter]. 하지만 기본값으로는 정상적인 프로그래밍 환경이 으레 갖는 API가 전부 빠져 있다 — filesystem 없음, network 없음, shell 없음, 패키지 설치 없음, wall-time 접근 없음. 시작점은 objects·arrays·maps·JSON 같은 언어 런타임 기본기뿐이다 [src: give-your-agents-an-interpreter].

여기서 핵심 대비가 나온다. sandbox는 "컴퓨터처럼 생긴 것"을 주고 거기서 무엇을 못 하게 깎아 내려가는 방식(broad → restrict)이고, interpreter는 "언어 런타임"을 주고 필요한 capability를 명시적으로 다시 더해 올라가는 방식(narrow → add back)이다 [src: give-your-agents-an-interpreter]. 외부 세계를 건드리는 모든 것은 host가 의도적으로 노출한 explicit bridge를 건너야만 한다. 이 narrow-by-default 설계가 주는 이득은 두 가지로 정리된다: action surface가 작아지고(권한 상속이 없음), 동작이 예측 가능해진다(같은 목표를 푸는 전략 수가 줄어 평가·테스트가 쉬워짐) [src: give-your-agents-an-interpreter].

세 번째 핵심은 **interpreter state가 또 하나의 context surface**라는 점이다. harness는 이미 message history(모델이 지금 추론할 즉시 컨텍스트, 비싸고 attention-constrained)와 filesystem(durable artifact, 직렬화·재구성 필요)을 다룬다. interpreter state는 그 사이다 — 값이 런타임 안에 array·object·map·counter·queue·helper로 살아 있고, 모델이 모든 중간값을 프롬프트 텍스트로 볼 필요 없이 나중에 다시 검사·재사용할 수 있다 [src: give-your-agents-an-interpreter]. REPL에서 정의한 변수가 다음 명령에도 남아 있는 것과 같은 원리다.

이 패턴은 LangChain 고유 발명이 아니라 여러 시스템이 수렴한 형태다. Cloudflare의 Code Mode, Anthropic의 Programmatic Tool Calling, RLM-style 워크플로가 같은 아이디어를 다른 각도에서 가리킨다 [src: give-your-agents-an-interpreter]. Deep Agents의 interpreter는 그 패턴을 model-agnostic하게 얻는 길이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    M[Model / Agent Loop] -->|writes code, calls eval| MW[Interpreter Middleware]
    MW -->|create / maintain| QJS[QuickJS Context<br/>live REPL state]
    QJS -->|language features only| LANG[objects, arrays, maps, JSON]
    QJS -.->|explicit bridge| BR{{Host Runtime Boundary}}
    BR -->|allowlisted only| TOOLS[tools.* namespace<br/>fetch / readFile / task]
    BR --> CTRL[Runtime controls:<br/>memory, timeout,<br/>max tool calls, max result size]
    QJS -->|final expression| M
    style QJS fill:#eef,stroke:#449
    style BR fill:#fee,stroke:#a44
```

경계를 한 줄로: model은 코드를 쓰고 `eval`을 부른다 → QuickJS가 interpreter context 안에서 평가한다 → interpreter 코드가 선택적으로 allowlisted tool을 부른다 → **host runtime이 진짜 tool call을 실행**한다 → 결과가 interpreter로 되돌아온다 → final expression이 model context로 되돌아온다 [src: give-your-agents-an-interpreter]. `eval`은 "host에서 임의 코드 실행"이 아니라 "interpreter context 안에서 실행"이라는 점이 핵심이다.

## 코드 워크스루 (annotated)

먼저 가장 단순한 형태 — bridge 없이 순수 데이터 변환. 모델이 중간 상태를 런타임에 두고 결론만 반환한다.

```js
const rows = [
  { team: "support", tickets: 18 },
  { team: "infra", tickets: 7 },
  { team: "sales", tickets: 11 },
];
const total = rows.reduce((sum, row) => sum + row.tickets, 0);
const busiest = rows.sort((a, b) => b.tickets - a.tickets)[0];
`${busiest.team} has the most tickets. ${total} tickets total.`;
```

위 스크립트는 외부를 전혀 건드리지 않는다. 작업 공간(working space)은 모델이 갖되, 그 공간이 무엇을 만질 수 있는지는 여전히 harness가 통제하고, interpreter는 임시 상태를 보관한 뒤 중요한 부분만 돌려준다 [src: give-your-agents-an-interpreter].

다음은 bridge를 건너는 호출. `fetch`/`readFile`/`task`를 host가 명시적으로 노출했을 때에만 동작한다.

```js
const response = tools.fetch("https://docs.langchain.com");
const file = tools.readFile("SPEC.md");
const subagentOutput = tools.task({ description: "Do you know the muffin man?" });
```

이 코드가 도는 전제는 host가 그 세 tool을 interpreter에 deliberately bridge했다는 것이다. host runtime은 에이전트가 취할 수 있는 모든 action을 담고 있고, 그중 어느 것을 interpreter 코드가 부를 수 있는지를 명시적으로 결정한다 — interpreter는 그 경계의 "프로그래밍 가능한 쪽"이다 [src: give-your-agents-an-interpreter].

Programmatic Tool Calling(PTC)은 그 bridge의 대표 사례다. allowlist를 넘기면 allowlisted tool이 global `tools` 네임스페이스 아래 async 함수로 나타나고, interpreter는 `await`로 부른다. 모델은 매 round trip 없이 최종 결과만 받는다 [src: give-your-agents-an-interpreter].

```js
const topics = ["retrieval", "memory", "evaluation"];
const reports = await Promise.all(
  topics.map((topic) =>
    tools.task({
      description: `Research ${topic} in Deep Agents and return three concise findings.`,
      subagent_type: "general-purpose",
    }),
  ),
);
reports.join("\n\n");
```

핵심은 fan-out 병렬 위임을 코드로 표현하면서 중간 산출물을 런타임에 묶어 두고 합쳐진 결과만 모델로 보낸다는 것이다. 보고된 초기 테스트에서 이 스타일은 일부 태스크에서 최대 35% 적은 토큰을 썼다(reported, OOLONG `trec-coarse` 셋 기준) [src: give-your-agents-an-interpreter]. 이는 벤더 측 보고 수치이며 정확한 조건은 환경에 따라 달라진다.

설치·구성 표면은 다음과 같다. 정확한 시그니처/패키지명/파라미터는 변동 가능하므로 공식 docs 캐싱이 필요하다(discovery-only).

```python
from deepagents import create_deep_agent
from langchain_quickjs import CodeInterpreterMiddleware

agent = create_deep_agent(
    model="openai:gpt-5.5",
    middleware=[CodeInterpreterMiddleware(ptc=["task"])],
)
```

middleware는 에이전트에 `eval` tool을 더하고, QuickJS context를 생성·유지하며, 코드를 실행하고, 설정 시 `console.log`를 캡처하고, final expression을 모델 컨텍스트로 돌려준다 [src: give-your-agents-an-interpreter]. `ptc` allowlist에 들어간 tool만 interpreter에서 보인다 — 자동 노출은 없다. 위 식별자들(`CodeInterpreterMiddleware`, `ptc`, `langchain_quickjs`)의 정확한 이름·인자는 normative가 아니며, 공식 docs로 확인해야 한다.

## 결정 표 · Use-When / Avoid-When

| 표면 | Use-When | Avoid-When |
| --- | --- | --- |
| **Serial tool loop** (CH-46 계열) | 한 관찰을 보고 다음을 정해야 하는 즉시 추론형; 디버그·평가가 쉬워야 할 때 [src: give-your-agents-an-interpreter] | 중간 단계가 대부분 다음 단계 입력으로만 쓰여 모델 왕복이 낭비일 때 [src: give-your-agents-an-interpreter] |
| **Interpreter** | 기존 capability 위에 code-level composition(control flow, 병렬 fan-out, 데이터 변환)이 필요하나 환경 전체는 불필요할 때; 중간 상태를 모델 밖에 두고 싶을 때 [src: give-your-agents-an-interpreter] | process/VM isolation이 threat model상 필수일 때 — interpreter는 sandbox를 대체하지 않는다 [src: give-your-agents-an-interpreter] |
| **Sandbox / bash** | 환경 수준 작업: 명령 실행, 의존성 설치, filesystem 조작 [src: give-your-agents-an-interpreter] | 빠른 provisioning·scaling이 중요하고 작업이 로컬 절차에 그칠 때(sandbox는 무겁다) [src: give-your-agents-an-interpreter] |
| **Interpreter skill** | 알려진 절차를 deterministic하게 고정하되 입력은 동적으로; 검토·테스트·버전·재사용 가능한 코드로 굳히고 싶을 때 [src: interpreter-skills] | 적응성 자체가 목적이라 매번 새 접근을 짜는 게 바람직할 때 [src: interpreter-skills] |
| **Tool로 만들기** | 외부 경계를 넘는 작업: fetch, read/write file, 티켓 생성, 메시지 전송, classifier 호출 [src: interpreter-skills] | parse/join/filter/validate 같은 로컬 연산 — tool로 만들면 action surface가 비대해진다 [src: interpreter-skills] |
| **Script 파일** | 환경과 상호작용하는 외부 헬퍼(인자·파일·stdout/stderr로 소통) [src: interpreter-skills] | 에이전트 작업 orchestration: subagent spawn, task graph await, partial failure 처리, 완료 판정 — script는 harness loop에 자연스럽게 참여하지 못함 [src: interpreter-skills] |

## Failure Modes & Troubleshooting

**1. `eval`을 "host 임의 실행"으로 오해.** 코드는 interpreter context 안에서만 돌고, 외부 통신은 bridge로만 일어난다. tool이 안 보인다면 host가 그것을 bridge/allowlist하지 않은 것이다 — `ptc` allowlist에 추가해야 `tools` 네임스페이스에 async 함수로 등장한다 [src: give-your-agents-an-interpreter].

**2. interpreter를 sandbox로 착각해 격리에 의존.** interpreter의 narrow surface는 권한 상속을 줄이지만 process/VM isolation을 제공하지 않는다. threat model이 격리를 요구하면 sandbox를 별도로 써야 한다 [src: give-your-agents-an-interpreter]. (격리·실행 경계 정본은 Part 6의 sandbox 챕터 군과 CH-50 계열을 cross-ref.)

**3. runtime 한도 초과.** memory limit, per-eval timeout, maximum programmatic tool calls, maximum result size 같은 control이 경계에 산다 [src: give-your-agents-an-interpreter]. 대량 fan-out(예: 수백 subagent)이 조용히 잘리거나 timeout 나면 이 한도부터 점검하라.

**4. live state vs snapshot 혼동.** 같은 run 내 반복 `eval`은 같은 live context를 공유해 REPL state처럼 동작하지만, turn 간 snapshot은 live handle/host resource가 아니라 직렬화 가능한 working data 보존 수단으로만 다뤄야 한다 [src: give-your-agents-an-interpreter]. 핸들을 snapshot에 기대면 깨진다.

**5. 비결정적 절차 표류.** 같은 태스크에 매번 다른 코드가 생성돼 평가 신호가 흐려진다. 절차가 중요하면 모델에게 헬퍼를 매번 쓰게 하지 말고 interpreter skill 모듈로 고정하라 — 모델은 같은 코드를 두 번 보장하지 않는다 [src: interpreter-skills].

**6. 절차 미완료 / detour 오염.** 프롬프트로만 절차를 기술하면 에이전트가 단계를 건너뛰거나 무관한 요청을 절차에 섞을 수 있다. "송장 제출 도중 멈추고 춤추는 고양이 gif를 만들어라"식 detour에서 송장이 반쯤 끝난 채 방치될 수 있다 [src: interpreter-skills]. deterministic 파트를 코드로 옮기면 "예상 함수를 호출했는가, 예상 입력을 넘겼는가, 예상 출력 shape이 나왔는가"라는 구체적 평가 질문으로 바뀐다 [src: interpreter-skills].

## Worked Example

10,000개 문서를 분류·추출·종합해야 하는 document-heavy 태스크를 보자. 표준 tool-calling 에이전트는 search → 결과 회수 → 검사 → 다음 호출의 긴 모델 매개 시퀀스가 된다. 규모가 커지면 절차 준수 검증이 어렵고, 중간 컨텍스트가 과하게 모델로 라우팅되며, latency·context·tool-call 한도에 부딪히고, 응답 품질이 떨어진다 [src: give-your-agents-an-interpreter].

interpreter-shaped 버전은 모델이 코드를 써서 문서·검색 상태를 런타임에 두고, 배치를 프로그램적으로 순회하며, 후보를 점수화·필터링하고, 선별된 슬라이스에만 subagent를 부른다. 모든 중간 결과 대신 compact evidence set(매칭 문서, 추출 필드, 미해결 케이스, 추론할 가치가 있는 몇 개 요약)만 돌려준다 [src: give-your-agents-an-interpreter].

```js
const candidates = documents
  .map((doc) => ({ doc, score: scoreDocument(doc, query) }))
  .filter(({ score }) => score > 0.75)
  .sort((a, b) => b.score - a.score)
  .slice(0, 10);

const reports = await Promise.all(
  candidates.map(({ doc }) =>
    tools.task({
      description: `Extract evidence from ${doc.id} for: ${query}`,
      subagent_type: "general-purpose",
    }),
  ),
);
reports.join("\n\n");
```

interpreter가 1만 문서를 마법처럼 추론하는 게 아니라, search space를 통제하고 무엇이 모델 컨텍스트로 들어갈지를 결정하는 더 나은 길을 줄 뿐이다 [src: give-your-agents-an-interpreter].

이 절차를 **재사용 가능한 단위로 굳히면** interpreter skill이 된다. `SKILL.md`는 언제 쓰는지를 알리고(progressive disclosure로 필요할 때만 본문이 열림), `index.ts` 모듈은 무엇을 실행할지를 코드로 담는다 [src: interpreter-skills]. repo triage 예시에서 에이전트는 절차를 프롬프트로 재구성하지 않고 모듈을 import해 함수를 부른다.

```js
const { triage } = await import("@/skills/github-triage");
const result = await triage("langchain-ai/deepagents", {
  issues: true, prs: true, discussions: true,
});
result.toMarkdown();
```

이 호출이 일어나면 워크플로가 github 항목을 가져오고, 항목마다 subagent를 spawn해 압축 설명을 만들고, queue에 넣고, 하나씩 소비하며 기존 클러스터에 넣을지 새 클러스터를 만들지 판정한다 [src: interpreter-skills]. 300개 항목이라면 typical harness에서는 모델이 300개의 부분 상태를 직접 떠안아야 하지만, interpreter skill에서는 루틴을 한 번 호출하고 코드가 300개 subagent task 생성·수집·분류·클러스터링을 instrument한 뒤 compact object만 돌려준다 [src: interpreter-skills]. 모델은 "언제 적용할지"만 정하고(discretion on the outside), 절차는 코드로 고정된다(determinism on the inside) [src: interpreter-skills]. `result.clusters` / `result.unassigned` / `result.toMarkdown()`처럼 결과 객체 자체가 API 표면이 되어, 에이전트는 구조화 데이터를 더 파고들거나 follow-up subagent를 부르거나 모델 친화 보고서로 렌더링한다 [src: interpreter-skills]. (skill 패키징·discovery·progressive disclosure의 정본 메커니즘은 CH-82를 참조; 여기서는 interpreter와의 접점만 다룬다.)

## 근거 (Sources)
- [src: give-your-agents-an-interpreter]
- [src: interpreter-skills]
