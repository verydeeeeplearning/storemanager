```json
{
  "id": "HB-97-carveout-patterns",
  "title": "Headless Tools(client-side tool execution)와 Self-Testing Docs(SKILL.md+CI)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-11",
  "chapter": "CH-97",
  "topic_tags": [
    "tool_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agents-and-applications/article.md",
      "url": "https://www.langchain.com/blog/agents-and-applications",
      "title": "agents-and-applications",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/our-docs-test-themselves/article.md",
      "url": "https://www.langchain.com/blog/our-docs-test-themselves",
      "title": "our-docs-test-themselves",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Headless Tools(client-side tool execution)와 Self-Testing Docs(SKILL.md+CI)

이 챕터는 언뜻 무관해 보이는 두 패턴을 하나의 묶음으로 다룬다. 첫째는 **headless tools** — 도구의 정의(definition)는 서버에, 실행(execution)은 클라이언트 런타임에 두어 에이전트가 브라우저·앱·디바이스의 native 능력을 reasoning loop 안에서 직접 호출하게 하는 패턴이다 [src: agents-and-applications]. 둘째는 **self-testing docs** — 문서의 코드 샘플을 standalone 파일로 추출하고 CI로 실행·검증해 stale 샘플을 빌드 실패로 잡아내는 패턴이며, 이 마이그레이션 자체를 SKILL.md로 기술해 deep agent에게 위임한다 [src: our-docs-test-themselves]. 두 패턴을 묶는 공통 축은 **carve-out**, 즉 "정의와 실행의 경계를 어디에 그을 것인가"라는 같은 질문이다. headless tools는 도구의 실행 위치를 server에서 client로 떼어내고(carve out), self-testing docs는 절차적 지식(how-to)을 사람의 머릿속에서 떼어내 SKILL.md라는 실행 가능한 계약으로 외부화한다.

## 핵심 개념 (Mental Model)

오늘날 대부분의 에이전트 도구는 **server에서 실행**된다. 모델이 도구 호출을 결정하면 에이전트는 in-process로 실행하거나 MCP server 같은 외부 서비스에 위임하고, 결과를 reasoning loop에 다시 넣는다. 이 방식은 API·DB·백엔드 시스템에는 잘 맞지만 명확한 한계가 있다: browser-only/device-only API에 직접 접근할 수 없고, 서버로 동기화된 적 없는 frontend state에 작용할 수 없으며, privacy-sensitive 데이터를 기기 밖으로 내보내야 하고, 본질적으로 로컬인 동작에 불필요한 round trip을 강제한다 [src: agents-and-applications].

**headless tool의 핵심 아이디어**는 모델 입장에서 도구는 여전히 name·description·input schema를 가진 평범한 도구로 보이지만, 서버가 직접 실행하지 않고 **도구 호출을 client로 보내** 사용자의 브라우저나 데스크톱 앱에서 로컬로 실행하고 결과를 돌려받는다는 것이다. 모델은 도구가 어디서 도는지 알 필요가 없다 — 서버는 *무엇을* 하고 싶은지 알고, 클라이언트는 *어떻게* 하는지 안다. 이 분리(separation)가 핵심이다 [src: agents-and-applications].

이것이 단순한 "browser access" 이상인 이유는, 일부 동작은 백엔드에서 정확히 emulate하는 것이 불가능하기 때문이다. geolocation은 대표적 예로 브라우저가 permission prompt와 device signal을 소유한다. clipboard, canvas rendering, file picker, live UI navigation도 active client 환경에 의존한다. 표준 도구는 백엔드 서비스로 근사할 수 있을 뿐이지만 headless tool은 **진짜를 호출**한다 [src: agents-and-applications]. 또한 privacy tradeoff도 바뀐다 — agent memory가 항상 중앙 백엔드에 있을 필요는 없으며, IndexedDB 같은 브라우저 스토리지로 뒷받침하면 memory가 기본적으로 로컬에 머무를 수 있다(durable·low-latency·user/browser 단위로 자연스럽게 scoped) [src: agents-and-applications].

**self-testing docs의 mental model**은 "코드 샘플도 테스트를 통과해야 하는 코드로 취급한다"는 것이다. inline 코드 샘플은 쓰기는 편하지만 static이라서 API가 바뀌면 업데이트를 잊기 쉽다. 애플리케이션 코드에 적용하는 원칙(자동 검사, 변경·회귀 포착, 깨지면 빌드 실패)을 docs에도 똑같이 적용하자는 것이다 [src: our-docs-test-themselves]. 그리고 그 마이그레이션 절차를 **SKILL.md**라는 재사용 가능한 instruction으로 외부화해, 동료에게 단계별로 지시하듯 적어두면 deep agent가 task description과 매칭될 때 그 skill을 로드해 수행한다 [src: our-docs-test-themselves]. (Skills 메커니즘의 정본 설명은 CH-82 참조 — 여기서는 carve-out 관점으로만 다룬다.)

## 아키텍처 다이어그램 (mermaid/ascii)

headless tool의 실행 흐름 — 정의는 공유, 실행만 client로 carve out:

```mermaid
sequenceDiagram
    participant M as Model (server reasoning loop)
    participant S as Server (tool definition)
    participant C as Client (browser/app runtime)
    M->>S: tool_call: geolocation_get
    S-->>C: forward tool call (name + args)
    C->>C: run impl locally (navigator.geolocation)
    C-->>S: tool result (lat/lng/accuracy)
    S->>M: feed result back into loop
    M->>M: continue reasoning
```

self-testing docs의 carve-out — 절차적 지식(SKILL.md)과 실행(CI)을 분리:

```
   [ inline code in .mdx ]
            |
            v
   SKILL.md (절차 계약: when-to-use + steps + commands)
            |
   deep agent loads skill on matching task
            |
            v
  1. standalone 파일로 추출 (src/code-samples/{product})
  2. setup/teardown 추가 -> runnable 예제
  3. lint
  4. snippet markup 태그 부착
  5. 코드 샘플 실행(test)
  6. snippet 생성 후 docs에 include
            |
            v
   [ GitHub Action: 정기 + 변경 시 실행 ]
            |
       pass / fail -> 실패 시 ticket 생성
```

## 코드 워크스루 (annotated)

headless tool은 TypeScript에서 정의와 구현의 분리가 특히 깔끔하다. 도구를 한 번 정의하고, `.implement(...)`로 구현을 붙인 뒤, frontend streaming hook에 구현을 넘긴다. 서버와 클라이언트가 같은 schema를 공유하되 client만 browser-specific 실행 로직을 로드한다 [src: agents-and-applications]. 아래는 공유되는 도구 정의다.

```typescript
// tools.ts — server/client가 공유하는 정의 (실행 로직 없음)
import { tool } from "langchain";

export const geolocationGet = tool({
  name: "geolocation_get",
  description: "Get the user's current location from the browser.",
  schema: z.object({}),
});
```

위 정의에는 실행이 없다 — name·description·schema만 있어 모델이 "언제 부를지"만 판단할 수 있는 표면이다. 실제 실행은 client에서 `.implement(...)`로 주입되며, frontend streaming hook에 도구 구현 배열로 전달된다 [src: agents-and-applications].

```typescript
// App.tsx — client에서만 로드되는 실행 로직
import { useStream } from '@langchain/react';
import { geolocationGet as geolocationGetDefinition } from './tools';

export function App() {
  const stream = useStream({
    // ...
    tools: [
      geolocationGetDefinition.implement(async () => {
        const position = await new Promise<GeolocationPosition>((resolve, reject) =>
          navigator.geolocation.getCurrentPosition(resolve, reject),
        );
        return {
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy: position.coords.accuracy,
        };
      }),
    ],
  });
  return <div> ... </div>;
}
```

여기서 `navigator.geolocation.getCurrentPosition`은 브라우저만 소유한 permission prompt와 device signal에 도달한다 — 백엔드로는 정확히 흉내 낼 수 없는 동작이다 [src: agents-and-applications]. 정확한 함수 시그니처(`tool(...)`, `.implement(...)`, `useStream` 옵션 형태)와 Python 등가물은 **공식 docs 캐싱이 필요한 discovery-only** 항목이다 — 위 코드는 블로그가 제시한 패턴 예시이며 normative API 계약이 아니다.

self-testing docs 쪽의 핵심 산출물은 SKILL.md의 frontmatter다. `description`이 에이전트에게 "언제 이 skill을 쓸지"를 알려주는 트리거 역할을 한다 [src: our-docs-test-themselves].

```yaml
---
name: docs-code-samples
description: Use this skill when migrating inline code samples from LangChain docs
  (MDX files) into external, testable code files that are extracted with Bluehawk
  and used as Mintlify snippets. Applies when extracting code blocks from
  documentation, creating runnable code samples, using snippet delineators, or
  wiring Bluehawk output into MDX includes.
---
```

frontmatter 아래 본문에는 에이전트를 위한 전체 컨텍스트가 담긴다: when-to-use, 디렉터리 구조와 파일 레이아웃, 단계별 마이그레이션 지시, 실행할 command와 순서, 그리고 naming·tagging·import 같은 convention이다 [src: our-docs-test-themselves]. 실제 마이그레이션 절차는 코드를 `src/code-samples/{product}`로 옮기고, setup/teardown을 더해 runnable 예제로 만들고, lint하고, `:snippet-start:`/`:snippet-end:`(필요 시 `:remove-start:`/`:remove-end:`로 제외) 마크업을 붙이고, 코드 샘플을 실행해 테스트하고, snippet을 생성해 docs에 include하는 흐름이다 [src: our-docs-test-themselves]. Bluehawk·Mintlify 같은 도구의 정확한 CLI 플래그는 docs 캐싱이 필요한 discovery-only다.

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When |
|------|----------|------------|
| Headless tool | 동작이 본질적으로 client-local일 때(geolocation, clipboard, canvas, file picker, live UI navigation) [src: agents-and-applications] | 도구가 순수 백엔드 작업(API·DB)이고 client 상태가 필요 없을 때 — 서버 실행이 단순·견고 |
| Headless tool | frontend state가 서버로 동기화된 적 없고, 그 위에서 작용해야 할 때(slide deck, rich-text editor 같은 sidecar agent) [src: agents-and-applications] | client가 신뢰 경계 밖이라 결과를 검증 없이 받으면 안 되는 보안 임계 동작 — 추가 검증/승인 필요 |
| Headless tool | privacy상 데이터가 기기를 떠나면 안 될 때(IndexedDB 기반 로컬 memory) [src: agents-and-applications] | 메모리를 여러 디바이스/세션에 걸쳐 중앙 공유해야 할 때 — 로컬 scope가 오히려 제약 |
| Self-testing docs | 샘플이 빠르게 바뀌는 SDK/API를 다뤄 stale 위험이 크고 CI 검증 가치가 클 때 [src: our-docs-test-themselves] | 샘플이 극소수이고 거의 불변이라 추출·setup의 upfront 투자가 회수되지 않을 때 [src: our-docs-test-themselves] |
| SKILL.md 위임 | 절차가 반복적·다단계여서 동료 지시서처럼 적어둘 수 있을 때 [src: our-docs-test-themselves] | 한 번뿐이고 맥락 의존적이라 절차화 비용이 직접 수행보다 클 때 |

## Failure Modes & Troubleshooting

- **Ad-hoc UI bridge로 회귀.** headless tool 없이 client state를 서버로 serialize → 응답 → client를 명령형으로 patch하는 방식은 동작하지만 fragile하고 compose하기 어렵고 모델의 reasoning loop에 invisible하다 [src: agents-and-applications]. 증상: 모델이 client 능력을 discover/decide하지 못하고, 능력이 loop *옆*의 side channel로 존재. 처방: 그 능력을 실제 도구로 정의해 loop *안*에 넣는다 [src: agents-and-applications].
- **client 미도달로 인한 권한·디바이스 동작 누락.** 서버 도구로 geolocation 등을 근사하면 permission prompt와 device signal을 소유하지 못해 부정확하다 [src: agents-and-applications]. 처방: 해당 동작은 headless tool로 실제 client API를 호출.
- **결과 신뢰 경계.** client는 server보다 신뢰가 낮은 환경이다. 본 챕터 소스는 typed schema·explicit capability·structured output·reviewability를 보존한다고 명시하지만 [src: agents-and-applications], 구체적 검증/승인 강제는 코드/테스트로 해야 한다(권한·격리는 프롬프트가 아니라 코드로 강제 — 본 레포 원칙). human approval 결합은 데모로 제시되나 정확한 메커니즘은 docs 캐싱 필요.
- **Stale 샘플의 silent 통과.** inline 코드는 static이라 API 변경 시 업데이트 누락이 조용히 쌓인다 [src: our-docs-test-themselves]. 처방: standalone 추출 + CI 실행으로 깨지면 빌드 실패. GitHub Action을 정기 + 변경 시 실행하고 실패 시 ticket을 생성 [src: our-docs-test-themselves].
- **Setup cost가 프로젝트를 죽인다.** 추출·setup/teardown·markup·tooling 배선의 upfront 비용이 daunting해 프로젝트가 시작조차 안 된다 [src: our-docs-test-themselves]. 처방: 절차를 SKILL.md로 적어 deep agent에게 위임 — coding 없이 마이그레이션 수행 [src: our-docs-test-themselves].
- **skill 트리거 미스.** `description`이 부정확하면 deep agent가 매칭된 task에서 skill을 로드하지 못한다. 처방: when-to-use를 frontmatter `description`에 구체적으로 명시 [src: our-docs-test-themselves].

## Worked Example

**시나리오:** Slidev 기반 프레젠테이션 sidecar agent. 사용자가 "다음 분기 매출 슬라이드로 가서 요약을 읽어줘"라고 요청한다. document model·selection state·editing command는 모두 client에 산다 — 서버 도구는 cursor에 텍스트를 삽입하거나 active slide로 점프할 수 없다 [src: agents-and-applications].

1. `tools.ts`에 `goto_slide` 도구를 정의(name·description·schema)한다. 서버 reasoning loop는 "어느 슬라이드로 갈지"만 결정한다.
2. client(`App.tsx`)에서 `.implement(...)`로 Slidev navigation API를 호출하는 실행을 주입한다. 실제로 `slidev-agent`(Slidev plugin)는 headless tool로 사용자의 active presentation에서 특정 슬라이드로 navigate한다 — 이는 data retrieval도 server automation도 아니다 [src: agents-and-applications].
3. 모델이 `goto_slide` 호출을 결정 → 서버가 client로 forward → client가 로컬 실행 후 결과 반환 → loop 재개. 모델은 실행 위치를 몰라도 된다 [src: agents-and-applications].
4. 같은 sidecar에 IndexedDB 기반 memory를 headless tool로 더하면, 사용자 발표 컨텍스트가 백엔드로 나가지 않고 로컬에 durable·low-latency로 유지된다 [src: agents-and-applications].

**docs 측 병행 예:** 이 sidecar의 사용법 문서에 inline 코드를 넣는 대신, `docs-code-samples` skill로 마이그레이션한다. deep agent CLI에서 "migrate the inline code in `streaming.mdx` to testable code samples"라고 요청하면, skill이 로드되어 올바른 파일을 만들고 태그를 붙이고 command를 실행하고 snippet을 docs에 include한다 [src: our-docs-test-themselves]. 이후 GitHub Action이 정기적으로 샘플을 돌려 API가 바뀌면 빌드를 깨고 ticket을 만든다 — 문서가 스스로를 테스트한다 [src: our-docs-test-themselves]. 본 레포 관점에서 capability 루프 회귀를 막는 방식(pytest/E2E 센서)과 동형이며, normative 강제는 프롬프트가 아니라 CI/테스트가 담당한다.

## 근거 (Sources)
- [src: agents-and-applications]
- [src: our-docs-test-themselves]
