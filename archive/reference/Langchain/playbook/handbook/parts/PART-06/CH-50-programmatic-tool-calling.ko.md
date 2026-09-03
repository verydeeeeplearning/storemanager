```json
{
  "id": "HB-50-programmatic-tool-calling",
  "title": "Programmatic Tool Calling(PTC)과 런타임 제어",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-06",
  "chapter": "CH-50",
  "topic_tags": [
    "tool_gateway"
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
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Programmatic Tool Calling(PTC)과 런타임 제어

에이전트에게 도구(tool)를 붙이면 보통 "한 번에 하나씩(one-at-a-time)" 호출하는 루프를 떠올린다. 모델이 도구를 부르고, 관찰값(observation)을 보고, 다음을 결정한다. 이 장은 그 루프와 풀 샌드박스(full sandbox) 사이에 끼는 제3의 표면 — **interpreter(인터프리터)**, 그리고 그 위에서 도구 호출을 코드로 표현하는 **Programmatic Tool Calling(PTC)** — 을 다룬다. 핵심은 "모델이 코드를 작성해 도구를 조율(orchestrate)하되, 하네스(harness)가 그 코드가 무엇을 만질 수 있는지를 통제한다"는 경계 설계다 [src: give-your-agents-an-interpreter].

## 핵심 개념 (Mental Model)

interpreter는 에이전트 루프 **안쪽**에서 도는 작은 임베디드 런타임이다. 기능적으로는 에이전트에게 Python/Node REPL을 쥐여주는 느낌에 가깝다 — 변수를 정의하고, 값을 점검하고, 헬퍼 함수를 작성하고, 호출 사이에 상태를 재사용한다 [src: give-your-agents-an-interpreter]. 중요한 구분이 하나 있다. 많은 에이전트가 이미 호스트나 샌드박스에 명령을 쏘아 코드를 "실행"하지만, 그건 환경 수준(environment-level) 작업 — 명령 실행, 의존성 설치, 파일시스템 조작 — 을 위한 것이다. interpreter는 다른 층을 겨냥한다: 위임(delegation)을 조정하고, 도구 호출을 합성하고, 구조화 데이터를 변환하고, 무엇을 모델로 되돌려보낼지 결정하는 코드를 에이전트 루프 내부에서 작성한다 [src: give-your-agents-an-interpreter].

설계상 의도적으로 **제한적(limited by design)** 이라는 점이 이 패턴의 정체성이다. 기본값으로 interpreter는 일반 프로그래밍 환경이 주는 API를 갖지 않는다 — 파일시스템 없음, 네트워크 없음, 셸 없음, 패키지 설치 없음, wall-time 접근 없음. 에이전트는 객체·배열·맵·JSON 같은 기본 제어 흐름과 객체 조작만으로 시작한다 [src: give-your-agents-an-interpreter]. 외부 세계를 만지는 모든 것은 **명시적 브리지(explicit bridge)** 를 건너야 한다. 도구를 부르거나, 스코프된 파일시스템 API를 읽거나, URL을 가져오거나, 서브에이전트에 위임하려면 하네스가 그 능력을 의도적으로 노출해야 한다 [src: give-your-agents-an-interpreter].

이 "좁게 시작하기" 철학이 샌드박스와의 결정적 대비점이다. 샌드박스/bash는 넓은 곳에서 출발해(에이전트가 컴퓨터 비슷한 것을 갖고) 거기서 제한을 깎아 나간다. interpreter는 좁은 곳에서 출발해(언어 런타임만) 능력을 의도적으로 다시 더한다. 결과는 두 가지다. (1) **더 작은 action surface** — 에이전트가 기본적으로 넓은 호스트 접근을 상속받지 않는다. (2) **예측 가능성(predictability)** — 작고 고정된 런타임은 동일 목표를 향한 전략 수를 줄여 출력이 일관되고 테스트하기 쉬워진다 [src: give-your-agents-an-interpreter]. 단, 이건 프로세스/VM 격리를 요구하는 위협 모델에서 샌드박스를 **대체하지 않는다** — 저자도 명시적으로 그렇게 못박는다 [src: give-your-agents-an-interpreter].

PTC는 이 interpreter 위에 얹힌 한 적용례다. 도구 호출이 모델이 중재하는 일련의 행동이 아니라, 에이전트가 작성한 코드 **안에서** 일어난다 [src: give-your-agents-an-interpreter]. 모델이 도구를 부르고 전체 결과를 받아 추론하고 다음 도구를 부르는 식이면 매 스텝이 모델 왕복(round trip)이 된다. 코드가 직접 도구를 부르면 중간 출력은 런타임에 머물고 최종 결과 또는 선별된 증거만 모델로 돌아온다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Model["모델 컨텍스트 (message history)"]
    M[LLM]
  end
  subgraph Harness["하네스 / 호스트 런타임 (host runtime)"]
    MW["CodeInterpreterMiddleware<br/>(eval tool 추가)"]
    QJS["QuickJS context<br/>(live REPL state)"]
    RC["런타임 제어<br/>memory / timeout / max PTC calls<br/>max result size / console / snapshot"]
    BR{{"명시적 브리지<br/>(ptc allowlist)"}}
    T1["task"]:::tool
    T2["fetch"]:::tool
    T3["readFile"]:::tool
  end
  M -->|"1. eval(code) 호출"| MW
  MW -->|"2. 코드 평가"| QJS
  QJS -->|"3. tools.* (await)"| BR
  BR -.->|"allowlist 통과 시만"| T1 & T2 & T3
  T1 & T2 & T3 -->|"4. 실제 도구 실행"| RC
  RC -->|"5. 결과 → interpreter"| QJS
  QJS -->|"6. 최종 표현식만 반환"| M
  classDef tool fill:#eef,stroke:#447;
```

ASCII로 본 경계의 핵심 — 좁게 시작하고 능력을 다시 더하는 모양:

```
[ 모델 ]  --writes code-->  [ interpreter (QuickJS) ]
                              |  기본: 언어 기능만
                              |  (object/array/map/JSON)
                              |
                              +--(explicit bridge: ptc allowlist)-->  [ host runtime ]
                                                                        |  tools.task(...)
                                                                        |  tools.fetch(...)
                                                                        |  tools.readFile(...)
                              <--(compact evidence only)----------------+
```

## 코드 워크스루 (annotated)

먼저 interpreter가 외부 능력 없이도 의미 있는 일을 하는 모습. 아래는 모델이 작성하는 순수 데이터 변환으로, 중간값을 모델 프롬프트로 끌어올리지 않고 런타임 안에서 처리한 뒤 한 줄만 돌려준다. 다음 코드 블록의 패턴은 "interpreter state를 context surface로 쓴다"는 아이디어의 최소 예시다 [src: give-your-agents-an-interpreter].

```javascript
const rows = [
  { team: "support", tickets: 18 },
  { team: "infra", tickets: 7 },
  { team: "sales", tickets: 11 },
];
const total = rows.reduce((sum, row) => sum + row.tickets, 0);
const busiest = rows.sort((a, b) => b.tickets - a.tickets)[0];
`${busiest.team} has the most tickets. ${total} tickets total.`;
```

다음은 PTC의 본질이다. allowlist된 도구가 전역 `tools` 네임스페이스 아래 async 함수로 노출되고, interpreter 코드가 `await`로 호출한다. 아래처럼 여러 서브에이전트를 코드로 팬아웃(fan-out)하면, 각 중간 보고서는 런타임에 머물고 모델은 합쳐진 최종 결과만 받는다. 이 "코드 안에서 도구를 부른다"는 형태가 모델 왕복을 줄이는 메커니즘이다 [src: give-your-agents-an-interpreter].

```javascript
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

대규모 데이터셋 위에서의 형태도 같다. 점수화·필터·정렬은 런타임 안에서 끝내고, 선별된 슬라이스에만 서브에이전트를 붙인 뒤 compact evidence만 반환한다. 아래 코드처럼 1만 건을 모두 모델에 흘리지 않고 상위 후보만 위임하는 모양이 "검색 공간을 코드로 통제한다"는 핵심이다 [src: give-your-agents-an-interpreter].

```javascript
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

설정 측면. Deep Agents에서 interpreter는 `create_deep_agent`에 미들웨어로 추가하고, PTC는 allowlist로 켠다. 도구는 자동 노출되지 않으며 어떤 도구가 브리지를 건널지 개발자가 골라야 한다 — 이 "기본 비노출(deny-by-default)"이 보안의 1차 방어선이다 [src: give-your-agents-an-interpreter].

```python
from deepagents import create_deep_agent
from langchain_quickjs import CodeInterpreterMiddleware

agent = create_deep_agent(
    model="openai:gpt-5.5",
    middleware=[CodeInterpreterMiddleware(ptc=["task"])],
)
```

정직성 플래그: 위 식별자(`CodeInterpreterMiddleware`, `langchain_quickjs`, `ptc=[...]`, `deepagents[quickjs]`, TS의 `createCodeInterpreterMiddleware`)는 블로그가 보여준 **패턴 예시**다. 정확한 시그니처·인자명·기본값·버전 호환은 normative하지 않으므로 구현 전 공식 docs 캐싱이 필요하다(discovery-only) [src: give-your-agents-an-interpreter]. docs.langchain.com 링크는 discovery 전용으로만 취급한다.

## 결정 표 · Use-When / Avoid-When

| 표면 | Use-When | Avoid-When |
|------|----------|-----------|
| 직렬 tool loop (한 번에 하나) | 즉각 관찰값 위에서 추론이 필요한 워크플로; 디버그·평가가 단순해야 할 때 [src: give-your-agents-an-interpreter] | 중간 스텝이 대부분 다음 스텝의 입력일 뿐일 때(왕복 낭비) |
| interpreter / PTC | 스코프된 능력 위에 코드 수준 제어 흐름(합성·팬아웃·필터)이 필요할 때; 중간 상태를 모델 밖에 두고 싶을 때; 대규모 데이터셋에서 검색 공간을 코드로 통제할 때 [src: give-your-agents-an-interpreter] | 프로세스/VM 격리가 위협 모델상 필수일 때 — interpreter는 샌드박스를 대체하지 않음 [src: give-your-agents-an-interpreter] |
| 샌드박스 / bash | 환경 수준 작업: 명령 실행, 의존성 설치, 파일시스템 조작 [src: give-your-agents-an-interpreter] | 좁은 action surface와 예측 가능성이 우선일 때(넓은 호스트 접근을 기본 상속하는 게 부담) [src: give-your-agents-an-interpreter] |

추가 판단 축: **모델 무관성(model-agnostic)**. PTC가 모델 제공자 동작이 아니라 미들웨어로 구현되므로 오픈소스 모델을 포함한 어떤 모델에서도 PTC를 켤 수 있다 — 특정 벤더 PTC에 묶이고 싶지 않다면 이쪽이 유리하다 [src: give-your-agents-an-interpreter]. 메모리/상태 정본 정책은 Part 5, durable execution/checkpoint 정본은 CH-11, streaming 정본은 CH-12를 따른다(여기서는 cross-ref만).

## Failure Modes & Troubleshooting

- **암묵적 능력 가정**: 모델이 `fs`, `fetch`, `import` 등이 당연히 있다고 가정해 코드가 실패한다. 기본 interpreter는 언어 기능만 갖는다 — 필요한 능력을 `ptc` allowlist로 명시 브리지해야 한다 [src: give-your-agents-an-interpreter]. 처방: 시스템 프롬프트에 "노출된 `tools` 네임스페이스 외 외부 API 없음"을 못박는다.
- **과다 위임/런어웨이 호출**: 코드가 `Promise.all`로 수천 개 서브에이전트를 팬아웃해 비용·지연이 폭주한다. 처방: 런타임 제어의 **maximum programmatic tool calls** 와 per-eval **timeout** 으로 상한을 건다 [src: give-your-agents-an-interpreter].
- **반환값 비대(oversized result)**: 코드가 중간 데이터를 통째로 마지막 표현식으로 돌려 모델 컨텍스트를 오염시킨다. 처방: **maximum result size** 를 걸고, 코드가 compact evidence만 join/요약해 반환하도록 유도 [src: give-your-agents-an-interpreter].
- **상태 수명 오해(snapshot 오용)**: 같은 run 내 반복 `eval`은 live context를 공유하지만, 턴 간 snapshotting은 직렬화 가능한 working data 보존용이지 live handle/host resource 보존용이 아니다 [src: give-your-agents-an-interpreter]. live 핸들을 스냅샷 너머로 들고 가려다 깨진다. 처방: 턴 경계를 넘는 값은 직렬화 가능한 형태로만 설계.
- **메모리 초과**: 큰 배열/맵을 런타임에 쌓다 한도를 넘긴다. 처방: **memory limit** 설정 + 배치 처리로 working set 축소 [src: give-your-agents-an-interpreter].
- **무엇이 실행됐는지 안 보임**: 모델이 최종 표현식만 받으므로 중간 로직이 블랙박스가 된다. 처방: **console capture** 를 켜 `console.log` 출력을 진단에 활용 [src: give-your-agents-an-interpreter].
- **샌드박스 대용 오인**: interpreter를 격리 경계로 착각해 신뢰 못 할 코드를 돌린다. interpreter는 action surface를 좁힐 뿐 프로세스/VM 격리를 제공하지 않는다 — 위협 모델이 격리를 요구하면 샌드박스를 병행한다 [src: give-your-agents-an-interpreter].

## Worked Example

문서 1만 건에서 특정 질의에 대한 증거를 뽑는 작업을 생각하자. 표준 tool-calling 에이전트는 검색→결과 수신→다음 점검 결정→재호출의 긴 모델 중재 시퀀스가 된다. 소규모면 충분하지만 스케일에서는 절차 준수 검증이 어렵고, 너무 많은 중간 컨텍스트가 모델로 되돌아오며, 지연·컨텍스트·tool-call 한도에 부딪히고, 모델이 작업 상태를 history로 떠안다 응답 품질이 떨어진다 [src: give-your-agents-an-interpreter].

interpreter 형태는 다르다. 흐름은 이렇게 흐른다 [src: give-your-agents-an-interpreter]:

1. 모델이 코드를 작성해 `eval`을 호출한다.
2. QuickJS가 interpreter context 안에서 코드를 평가한다.
3. interpreter 코드가 `documents`를 런타임에 두고 배치로 순회하며 `scoreDocument`로 점수화·필터·정렬해 상위 후보만 남긴다(앞 코드 워크스루의 `candidates` 패턴).
4. 선별된 슬라이스에만 `await tools.task(...)`로 서브에이전트를 팬아웃한다 — 호스트 런타임이 실제 도구를 실행한다.
5. 결과가 interpreter로 되돌아와 기존 런타임 상태와 결합된다.
6. 모든 중간 결과가 아니라 합성된 compact evidence(매칭 문서, 추출 필드, 미해결 케이스, 추려진 요약)만 모델 컨텍스트로 넘어간다.

interpreter가 마법처럼 1만 건을 추론하는 게 아니다 — 검색 공간을 통제하고 무엇이 모델 컨텍스트에 들어올지 결정하는 더 나은 방법을 줄 뿐이다 [src: give-your-agents-an-interpreter]. 이 worked example에서 런타임 제어를 거는 자리는 명확하다: `max PTC calls`로 팬아웃 폭주를 막고, `max result size`로 반환 비대를 막고, `console capture`로 어떤 후보가 왜 선택됐는지 추적한다.

벤더 수치(정직성): 저자의 초기 테스트에서 이 스타일의 도구 호출이 일부 과제에서 최대 35% 적은 토큰을 썼다고 **보고(reported)** 했다(OOLONG `trec-coarse`에서 수집한 과제 집합 기준) [src: give-your-agents-an-interpreter]. 이는 보고된 결과이며 보장된 일반 수치가 아니다.

## 근거 (Sources)
- [src: give-your-agents-an-interpreter]
