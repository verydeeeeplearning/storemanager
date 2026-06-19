```json
{
  "id": "HB-24-code-interpreter-repl",
  "title": "Code Interpreter(REPLMiddleware): 모델 무관 PTC",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-03",
  "chapter": "CH-24",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-0-6/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-0-6",
      "title": "deep-agents-0-6",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Code Interpreter(REPLMiddleware): 모델 무관 PTC

표준 tool-calling 루프는 모델을 모든 단계의 교통경찰(traffic controller)로 만든다. 모델이 도구를 요청하면 전체 결과가 컨텍스트로 돌아오고, 모델이 그 위에서 추론한 뒤 다음 도구를 다시 요청한다. 중간 결과가 그저 "다음 입력을 계산하는 재료"일 뿐일 때조차도 매 단계가 모델 round-trip을 거친다 [src: deep-agents-0-6]. 이 챕터는 그 병목을 깨는 메커니즘 — Deep Agents의 code interpreter(`REPLMiddleware`)와 그것이 가능하게 하는 **모델 무관 Programmatic Tool Calling(PTC)** — 을 다룬다. 핵심 주장은 단순하다. 도구 조합(composition)을 모델의 추론 루프 밖, 즉 in-memory 실행 런타임 안으로 옮기면 토큰·round-trip·추론 부담이 동시에 줄어든다.

## 핵심 개념 (Mental Model)

interpreter는 **sandbox가 아니다.** sandbox는 환경에 대해 행동하는 code-first 방식(명령 실행, 의존성 설치, 파일 편집)이고, interpreter는 **에이전트 루프 안에서** 행동하는 code-first 방식 — 도구를 조합하고, 상태를 보존하고, 무엇을 모델에 돌려줄지 결정하는 — 이다 [src: deep-agents-0-6]. 이 구분이 멘탈 모델의 출발점이다. sandbox 정본은 Part 3의 sandbox 챕터를 보라(CH-23 계열); 이 챕터는 interpreter만 다룬다.

작동 방식의 골자: 에이전트가 **의도를 코드로 표현**하면, in-memory 런타임이 그 코드를 실행하고 관련 결과만 모델에 반환한다 [src: deep-agents-0-6]. 코드 안에서 도구(`tools.*`)와 subagent(`tools.task(...)`)를 호출할 수 있으므로, 여러 도구 호출을 하나의 코드 블록으로 엮어 단 한 번의 모델 턴으로 처리한다.

PTC의 본질은 **중간 결과를 런타임 상태에 머물게 하는 것**이다. interpreter는 시끄러운 출력을 필터링하고, 데이터를 가공하고, 실패를 재시도하고, **관련 컨텍스트만** 모델에 돌려줄 수 있다 [src: deep-agents-0-6]. 즉 모델 컨텍스트는 "최종적으로 추론에 필요한 것"만 본다. 이것이 "model-agnostic PTC"라 불리는 이유는, Anthropic이 자사 모델 API 동작으로 이 패턴을 대중화했지만, interpreter를 쓰면 **어떤 모델로든**(오픈소스 모델 포함) 같은 효과를 얻을 수 있기 때문이다 [src: deep-agents-0-6].

세 가지로 기억하라. (1) **조합(composition)**: 여러 도구 호출을 코드로 엮는다. (2) **상태 보존(state)**: 중간 산출물을 모델 밖 working state에 둔다. (3) **컨텍스트 통제(context gating)**: 무엇이 모델로 들어갈지 코드가 정한다.

## 아키텍처 다이어그램 (mermaid/ascii)

표준 루프와 PTC 루프의 대비:

```
[표준 tool-calling]                    [interpreter / PTC]

  model ──ask tool A──> harness          model ──writes code──> REPL runtime
  model <─full result── harness                                  │ calls tool A
  model ──ask tool B──> harness                                  │ calls tool B (loop)
  model <─full result── harness                                  │ filter / retry / slice
  model ──ask tool C──> harness                                  │ keep state out of ctx
  model <─full result── harness          model <─relevant only── REPL runtime
        ▲ N round-trips                        ▲ 1 round-trip
```

```mermaid
flowchart TD
    U[User task] --> M{Main model}
    M -->|writes code| R[REPLMiddleware<br/>in-memory runtime]
    R -->|tools.fetchUrl / tools.task| T[Tools & Subagents]
    T --> R
    R -->|filter, retry,<br/>working state| R
    R -->|relevant context only| M
    M -->|final answer| U
    subgraph "out of model context"
      R
      T
    end
```

다이어그램의 핵심: 점선 박스(런타임+도구) 안의 모든 중간 트래픽은 **모델 컨텍스트 밖**에 머문다. 모델은 코드를 쓰고 정제된 결과만 받는다. 이로써 round-trip이 N에서 1로 줄고, 추론 단계 자체가 작아진다 [src: deep-agents-0-6].

## 코드 워크스루 (annotated)

> 아래 코드의 정확한 시그니처/API 표면(`REPLMiddleware()` 생성자 인자, `tools.*` 네임스페이스 형태, QuickJS 런타임 한계)은 **공식 docs 캐싱 필요(discovery-only)** — `docs.langchain.com/oss/python/deepagents/interpreters`는 발견 전용 링크다. 아래는 블로그가 보인 **패턴 예시**이며 normative API가 아니다.

먼저 설치와 활성화. interpreter는 미들웨어로 끼워 넣는다.

```python
from deepagents import create_deep_agent
from langchain_quickjs import REPLMiddleware

agent = create_deep_agent(
    model="baseten:zai-org/GLM-5",
    middleware=[REPLMiddleware()],
)
```

블로그에 따르면 이 기능은 pypi의 `deepagents[quickjs]` 또는 npm의 `@langchain/quickjs`를 설치하고 미들웨어로 추가하면 켜진다 [src: deep-agents-0-6]. 모델 슬롯에 오픈소스 모델(GLM-5 등)이 들어간 점에 주목하라 — interpreter가 PTC를 모델 무관으로 만드는 핵심이다 [src: deep-agents-0-6].

다음은 PTC의 정수: 모델이 쓴 코드가 런타임 안에서 도구를 호출하고, 중간 결과를 **거른 뒤** 일부만 반환한다.

```javascript
const pages = await Promise.all(
  urls.map((url) => tools.fetchUrl({ url })),
);

const relevant = pages
  .filter((page) => page.includes("interpreter"))
  .slice(0, 3);

relevant.map((page) => page.slice(0, 500));
```

이 코드 블록은 여러 URL을 병렬로 가져오고, "interpreter"를 포함한 페이지만 골라 상위 3개, 각 500자만 남긴다. 모델은 원본 전체 페이지를 보지 않는다 — 정제된 발췌만 받는다. 블로그는 이 방식이 토큰 소비를 줄이고, 회피 가능한 모델 round-trip을 잘라내며, 추론 단계를 작게 만든다고 말한다 [src: deep-agents-0-6]. filter/slice가 **모델 밖 런타임에서** 일어난다는 점이 PTC의 본질이다 [src: deep-agents-0-6].

interpreter는 subagent도 코드에서 호출하게 한다. 여러 주제를 병렬 리서치:

```javascript
const topics = ["retrieval", "memory", "evaluation"];

const reports = await Promise.all(
  topics.map((topic) =>
    tools.task({
      description:
        `Research ${topic} in Deep Agents and return three concise findings.`,
      subagent_type: "general-purpose",
    }),
  ),
);

reports.join("\n\n");
```

`tools.task(...)`는 subagent를 코드에서 호출하는 표면이다. 메인 모델은 세 subagent를 띄우고 합쳐진 결과만 받는다 — 각 subagent의 원시 출력이 메인 컨텍스트를 거치지 않는다 [src: deep-agents-0-6]. subagent 메커니즘 자체의 정본은 Part 3의 subagent 챕터를 보라; 여기서는 "코드에서 호출 가능"이라는 측면만 다룬다.

마지막으로 **재귀 워크플로**: 작업 큐를 모델 밖에서 유지하며 후속 질문을 생성한다.

```javascript
const frontier = ["What changed in interpreter middleware?"];
const findings = [];

while (frontier.length && findings.length < 6) {
  const question = frontier.shift();

  const report = await tools.task({
    description:
      `Answer this question. If there is a useful next question, ` +
      `include it as "Follow-up: ..."\n\n${question}`,
    subagent_type: "general-purpose",
  });

  findings.push(report);

  const next = report.match(/Follow-up: (.*)/)?.[1];
  if (next) frontier.push(next);
}

findings.join("\n\n");
```

`frontier` 큐와 `findings` 배열이 **모델 컨텍스트 밖 working state**에 살아있다. 에이전트는 다음 질문에 subagent를 호출하고, 결과를 저장하고, 거기서 후속 작업을 만들고, 충분한 증거가 쌓일 때까지 반복한다 [src: deep-agents-0-6]. 블로그는 이것이 "전체 입력 컨텍스트로 또 다른 LLM을 호출하는 것" 이상이라고 강조한다 — 핵심은 모델 밖에서 working state를 유지하고 각 다음 호출에 무엇이 들어갈지 통제하는 것이다 [src: deep-agents-0-6]. 이 패턴은 Recursive Language Models(RLM)의 아이디어와 인접하며, interpreter가 그 패턴의 working runtime이 된다(단, 모델 계층에서 정의된 원래 의미의 "RLM을 한다"고 주장하지는 않는다) [src: deep-agents-0-6].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use interpreter(PTC)? | 근거 |
|------|----------------------|------|
| 다수 도구 호출을 fan-out/fan-in으로 엮어야 함 | ✅ Use | 한 코드 블록으로 N round-trip을 1로 줄임 [src: deep-agents-0-6] |
| 중간 결과가 시끄럽고 일부만 필요 | ✅ Use | 런타임에서 filter/slice 후 관련 컨텍스트만 반환 [src: deep-agents-0-6] |
| 결과를 보고 후속 작업을 동적으로 생성(재귀) | ✅ Use | working state를 모델 밖에 유지하는 재귀 워크플로 [src: deep-agents-0-6] |
| 오픈소스/저비용 모델에서도 PTC 효과를 원함 | ✅ Use | interpreter가 PTC를 모델 무관으로 만듦 [src: deep-agents-0-6] |
| 환경 자체를 변경(명령 실행·의존성 설치·파일 편집) | ⚠️ Avoid → sandbox | interpreter는 루프 내 조합용, 환경 행동은 sandbox 영역 [src: deep-agents-0-6] |
| 단일 도구 1회 호출이면 충분 | ⚠️ Avoid | 코드 작성 오버헤드가 이득보다 큼; 표준 tool call이 단순 |
| 모델이 신뢰할 코드를 쓰지 못하는 경우 | ⚠️ Caution | 생성 코드가 곧 실행됨 — 검증/제약 필요(아래 Failure Modes) |

추가 단일-출처 안내: durable execution/checkpoint는 CH-11, streaming/`DeltaChannel`은 CH-12가 정본이다. interpreter가 길어진 실행에 미치는 저장 영향은 그 챕터들에서 다룬다.

## Failure Modes & Troubleshooting

interpreter는 강력하지만 새로운 실패 표면을 만든다. 블로그는 패턴/아키텍처 증거를 주며, 아래의 구체적 가드레일·예외 동작·런타임 한계의 정확한 표면은 **공식 docs 캐싱 필요(discovery-only)**임을 명시한다.

1. **컨텍스트로 안 돌아오는 산출물(silent loss).** interpreter의 장점은 중간 결과를 모델 밖에 두는 것이지만, 마지막에 `relevant.map(...)` 같은 반환 표현식이 빠지면 모델이 아무 정제 결과도 못 본다. 워크슈루 코드들이 모두 **명시적 반환 표현식**(`reports.join`, `findings.join`)으로 끝나는 이유다 [src: deep-agents-0-6]. 증상: 모델이 "결과가 비었다"고 추론. 대응: 코드 말미 반환값을 항상 점검.

2. **무한/폭주 재귀.** 재귀 워크플로는 `frontier`가 계속 차오르면 멈추지 않는다. 예시 코드가 `findings.length < 6` 같은 명시적 종료 조건을 둔 이유다 [src: deep-agents-0-6]. 증상: 비용·지연 폭증. 대응: 큐 길이/반복 횟수 상한과 예산을 코드에 박는다.

3. **신뢰 경계(생성 코드 실행).** 모델이 쓴 코드가 그대로 실행된다. 이는 sandbox와는 다른 신뢰 모델이며, 환경 변경이 필요하면 interpreter가 아니라 sandbox로 가야 한다 [src: deep-agents-0-6]. 본 레포 원칙상 권한·격리는 프롬프트가 아니라 코드/테스트로 강제한다 — interpreter 도구 노출 범위와 실행 한계를 정책으로 고정하라.

4. **subagent 출력 파싱 취약성.** 재귀 예시는 `report.match(/Follow-up: (.*)/)`로 후속 질문을 추출한다 [src: deep-agents-0-6]. subagent가 형식을 어기면 regex가 비고 루프가 조기 종료된다. 증상: 탐색이 한 단계 만에 멈춤. 대응: 형식 계약을 프롬프트로 강제하고, 매칭 실패를 로깅.

5. **런타임 한계(QuickJS).** 활성화는 `deepagents[quickjs]`/`@langchain/quickjs` 미들웨어로 이뤄진다 [src: deep-agents-0-6]. 사용 가능한 JS 기능·실행 시간·메모리 한계의 정확한 표면은 docs 캐싱 필요(discovery-only). 증상: 특정 라이브러리/문법 미지원. 대응: 코드 표면을 단순 유지, 공식 interpreter docs로 한계 확인.

## Worked Example

내 가게 매니저 맥락의 사례로 풀어본다. "지난주 3개 채널(배달앱·POS·예약)의 정산 누락 건을 찾아 요약"하는 작업을 생각하자. 표준 루프라면: 모델이 채널1 조회 도구 호출 → 전체 원장 컨텍스트 수신 → 추론 → 채널2 호출 → … 채널마다 round-trip이고, 원장 전체가 매번 컨텍스트를 차지한다 [src: deep-agents-0-6].

interpreter/PTC로 바꾸면, 모델은 한 번의 코드 블록을 쓴다(패턴 예시, 정확 API는 discovery-only):

```javascript
const channels = ["delivery", "pos", "reservation"];

const ledgers = await Promise.all(
  channels.map((ch) => tools.fetchLedger({ channel: ch, week: "last" })),
);

const gaps = ledgers
  .flatMap((l) => l.entries)
  .filter((e) => e.status === "unsettled")
  .map((e) => ({ ch: e.channel, amount: e.amount, id: e.id }));

gaps.slice(0, 50);
```

세 채널 원장을 병렬로 가져오고(fan-out), 미정산 건만 필터링하고, 모델에는 압축된 `{ch, amount, id}` 목록 상위 50건만 반환한다. 원시 원장 전체는 런타임 상태에 머물러 모델 컨텍스트를 오염시키지 않는다 — 이것이 토큰 절감과 round-trip 감소의 출처다 [src: deep-agents-0-6].

여기에 재귀를 얹으면: 미정산 금액이 임계치를 넘는 채널에 한해 후속 subagent(`tools.task`)로 원인 조사를 돌리고, 그 결과에서 또 다른 후속 질문을 뽑아 `frontier`에 넣는다. 작업 큐와 누적 findings는 모델 밖 working state에 유지되고, 메인 모델은 마지막에 합성된 결론만 본다 [src: deep-agents-0-6]. 본 레포 원칙대로 종료 조건(상한·예산)과 도구 노출 범위는 코드/테스트로 강제하고, 권한·격리는 프롬프트에 의존하지 않는다.

결과적으로 모델의 추론 턴은 "어떤 코드를 쓸까"와 "정제 결과로 무엇을 결론지을까" 둘로 압축된다. 블로그가 약속하는 토큰 소비 감소·round-trip 절감·작은 추론 단계가 이 사례에 그대로 들어맞는다 [src: deep-agents-0-6].

## 근거 (Sources)
- [src: deep-agents-0-6] — "New in Deep Agents v0.6"(LangChain blog, 2026-05-13). Code interpreter / model-agnostic PTC / recursive workflows / `REPLMiddleware` 설치·활성화 패턴의 유일 근거. 정확한 API 시그니처와 런타임 한계는 `docs.langchain.com/oss/python/deepagents/interpreters`(discovery-only) 캐싱 필요.
