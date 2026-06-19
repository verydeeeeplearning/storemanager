```json
{
  "id": "HB-51-interpreter-skills",
  "title": "Interpreter Skills: 결정론적 루틴을 코드 모듈로",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-06",
  "chapter": "CH-51",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/interpreter-skills/article.md",
      "url": "https://www.langchain.com/blog/interpreter-skills",
      "title": "interpreter-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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

# Interpreter Skills: 결정론적 루틴을 코드 모듈로

에이전트에게 "무엇을 할지"는 모델의 재량(discretion)에 맡기되, "어떻게 정확히 실행할지"는 코드로 고정하고 싶을 때가 있다. 프롬프트 지시만으로 절차를 강제하면 모델은 단계를 건너뛰거나 순서를 바꾸거나 "충분히 좋아 보이는" 출력으로 절차를 압축해 버린다. Interpreter Skill은 이 긴장을 정면으로 다루는 패턴이다 — 스킬의 instruction 표면은 그대로 두면서, 검증·테스트·버전 관리가 가능한 TypeScript 모듈을 함께 실어 인터프리터가 직접 import하고 실행하게 한다 [src: interpreter-skills]. 이 챕터는 인터프리터라는 런타임 기반과 그 위에 얹힌 Interpreter Skill 패턴을 함께 다룬다. Skills의 정본 정의는 CH-82, durable execution/checkpoint는 CH-11, streaming은 CH-12를 따른다.

## 핵심 개념 (Mental Model)

세 가지 개념을 분리해서 보면 전체 그림이 잡힌다.

**1. 인터프리터(Interpreter)** — 에이전트 루프 안에서 도는 작고 임베디드된 TypeScript 런타임이다. 느낌은 모델에게 Node REPL을 쥐여주는 것과 같다: 변수를 정의하고, 값을 검사하고, 헬퍼 함수를 작성하고, 호출 간에 상태를 재사용할 수 있다 [src: give-your-agents-an-interpreter]. 핵심은 이 런타임이 **의도적으로 제한적(more limited by design)**이라는 점이다. 기본적으로 파일시스템·네트워크·셸·패키지 설치·wall-time 접근이 없다. 객체·배열·맵·JSON 같은 언어 런타임만 주어진다 [src: give-your-agents-an-interpreter].

**2. 명시적 브릿지(explicit bridge)** — 외부 세계에 닿는 능력은 전부 호스트 런타임이 의도적으로 노출한 브릿지를 통과해야 한다. tool 호출, scoped 파일시스템, fetch, subagent 위임 모두 harness가 명시적으로 열어줘야 동작한다 [src: give-your-agents-an-interpreter]. 이것이 샌드박스와의 결정적 차이다. 샌드박스는 "컴퓨터 비슷한 것"에서 시작해 권한을 깎아 내려가지만(broad-then-restrict), 인터프리터는 언어 런타임에서 시작해 능력을 더해 올린다(narrow-then-add) [src: give-your-agents-an-interpreter].

**3. Interpreter Skill** — 스킬과 인터프리터를 결합한 것이다. `SKILL.md`는 평소대로 "언제 이 행동이 관련 있는지"를 모델에게 disclosure하고, 함께 실린 모듈(`index.ts`)은 "그 행동이 적용될 때 실행할 코드"를 인터프리터에 제공한다. 스킬이 동시에 모델용 instruction 표면이자 런타임용 API 표면이 된다 [src: interpreter-skills].

이 셋을 한 줄로 압축하면: **바깥은 재량, 안쪽은 결정론(discretion on the outside, determinism on the inside)**이다 [src: interpreter-skills]. 모델은 스킬이 적용되는지, 어떤 입력을 넘길지, 결과로 무엇을 할지를 결정한다. 모듈은 절차가 실제로 어떻게 실행되는지를 정의한다. 결정론적 부분이 context 속 느슨한 지시문이 아니라 리뷰·테스트·재사용 가능한 코드로 산다 [src: interpreter-skills].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph MODEL["모델 (재량)"]
    M["언제 스킬을 쓸지 / 어떤 입력 / 결과 활용"]
  end
  subgraph HARNESS["Harness (호스트 런타임)"]
    EV["eval tool (middleware)"]
    BR["명시적 브릿지 / PTC allowlist"]
    RC["런타임 컨트롤: memory·timeout·max PTC·result size"]
  end
  subgraph INTERP["Interpreter (QuickJS context)"]
    LANG["언어 런타임: obj·array·map·JSON"]
    MOD["import @/skills/<name> (index.ts)"]
    ST["REPL 상태: 값이 turn 넘어 persist"]
  end
  subgraph HOST["호스트가 노출한 능력"]
    T1["tools.task → subagent"]
    T2["tools.readFile → scoped FS"]
    T3["tools.fetch → network"]
  end
  M -->|"code + eval"| EV --> INTERP
  MOD --> ST
  INTERP -->|"await tools.*"| BR --> HOST
  HOST -->|"결과"| INTERP
  INTERP -->|"최종 표현식만"| M
  RC -.제어.-> INTERP
```

핵심은 화살표의 비대칭이다. 모델이 인터프리터로 보내는 것은 "코드"이고, 인터프리터가 모델로 돌려주는 것은 **최종 표현식 하나**다. 300개의 repo 아이템이나 10,000개의 문서 같은 중간 상태는 인터프리터 안에 머물고 모델 context로 라우팅되지 않는다 [src: give-your-agents-an-interpreter]. 그리고 HOST로 나가는 모든 화살표는 allowlist 브릿지를 통과한다 — 기본값은 "아무것도 노출 안 함"이다 [src: give-your-agents-an-interpreter].

## 코드 워크스루 (annotated)

### (a) 인터프리터 미들웨어 장착

다음은 `create_deep_agent`에 코드 인터프리터 미들웨어를 붙이는 형태다. 정확한 패키지/심볼 이름은 공식 docs 캐싱이 필요한 discovery-only 항목으로 취급한다.

```python
from deepagents import create_deep_agent
from langchain_quickjs import CodeInterpreterMiddleware

agent = create_deep_agent(
    model="openai:gpt-5.5",
    middleware=[CodeInterpreterMiddleware()],
)
```

위 형태는 인터프리터를 `eval` tool로 추가하고 QuickJS context를 생성·유지하는 미들웨어 패턴을 보여준다 [src: give-your-agents-an-interpreter]. 기본 상태에서는 tool이 인터프리터에 노출되지 않는다 — 외부 능력은 명시적으로 열어야 한다 [src: give-your-agents-an-interpreter].

### (b) PTC allowlist로 브릿지 열기

```python
agent = create_deep_agent(
    model="openai:gpt-5.5",
    middleware=[CodeInterpreterMiddleware(ptc=["task"])],
)
```

`ptc` allowlist에 올린 tool만 인터프리터 안 전역 `tools` 네임스페이스에 async 함수로 나타나고, 실제 tool 호출은 여전히 호스트 런타임이 실행한다 [src: give-your-agents-an-interpreter]. Deep Agents에서 PTC는 모델 제공자 동작이 아니라 미들웨어로 구현되므로 오픈소스 모델을 포함해 어떤 모델에서도 켤 수 있다고 보고된다(reported) [src: give-your-agents-an-interpreter]. 정확한 파라미터 시그니처는 공식 docs 캐싱이 필요하다.

### (c) Interpreter Skill 모듈과 SKILL.md

```text
---
name: github-triage
description: Use this skill to triage GitHub issues, pull requests, and discussions.
metadata:
  module: ./index.ts
---
Use this skill when a user asks for repository triage.
Import the module using the interpreter and call triage(repo, options).
```

`SKILL.md`가 행동의 discovery 지점이고 `index.ts`가 인터프리터가 실행하는 대상이다. front-matter의 `module` 키가 모듈 경로를 가리키고, 본문은 import 경로·사용 지시·제약을 제공한다 [src: interpreter-skills]. progressive disclosure 덕에 에이전트는 짧은 스킬 목록을 먼저 보고 task에 맞는 것만 전체 `SKILL.md`를 읽는다 [src: interpreter-skills].

### (d) 스킬 적용 시 import & 호출

```ts
const { triage } = await import("@/skills/github-triage");

const result = await triage("langchain-ai/deepagents", {
  issues: true,
  prs: true,
  discussions: true,
});

result.clusters;
result.unassigned;
result.toMarkdown();
```

triage가 호출되면 모듈은 github 아이템을 가져오고, 아이템마다 subagent를 spawn해 요약을 만들고, 큐에 넣은 뒤 하나씩 소비하며 기존 cluster에 넣을지 새 cluster를 만들지 결정한다 [src: interpreter-skills]. 절차(procedure)는 고정이고 입력(inputs)만 동적으로 선택되는 — 바로 이런 루틴에 맞는 형태다 [src: interpreter-skills]. 반환된 `result`도 API의 일부다: 구조화 데이터(`clusters`, `unassigned`)와 모델 친화적 렌더링 헬퍼(`toMarkdown()`)를 노출한다 [src: interpreter-skills].

### (e) 상태 위에서 합성하기

```ts
const invoices = parseCsv(await tools.readFile({ path: "/invoices.csv" }));
const customers = parseCsv(await tools.readFile({ path: "/customers.csv" }));

const joined = joinTables(invoices, customers, "customer_id");
const invalid = validateRows(joined, invoiceSchema);
const byRegion = groupBy(joined, "region");

summarize(byRegion, ["total_due", "late_count"]);
```

모듈은 `parseCsv`·`joinTables`·`validateRows`·`groupBy`·`summarize` 같은 task별 연산을 export하고, 에이전트는 이를 인터프리터 코드에서 합성한다. 에이전트는 어떤 값을 넘길지와 결과로 무엇을 할지를 제어하고, 스킬 작성자는 "join·validate·summarize"가 무엇을 의미하는지를 소유한다 [src: interpreter-skills]. 에이전트에게 헬퍼를 직접 작성시키는 것과 다른 이유가 여기 있다 — 모델은 코드를 잘 쓰지만 같은 코드를 두 번 쓴다는 보장은 없다. 절차가 중요하면 구현은 리뷰·테스트·버전 가능한 스킬 코드에 살아야 한다 [src: interpreter-skills].

## 결정 표 · Use-When / Avoid-When

| 표현 수단 | Use-When | Avoid-When | 정본/근거 |
|---|---|---|---|
| **Interpreter Skill (모듈)** | 절차가 고정이어야 하고 입력만 동적일 때, 같은 task를 매번 같은 방식으로 돌려야 할 때, subagent fan-out·큐·부분 실패 처리 같은 harness 루프 참여가 필요할 때 [src: interpreter-skills] | 매번 적응이 핵심인 task, 절차 자체가 협상 대상일 때 [src: interpreter-skills] | [src: interpreter-skills] |
| **Interpreter (raw eval)** | tool 출력 합성·구조화 데이터 변환·중간 상태를 모델 밖에 두기, serial tool loop가 어색한 중간층 작업 [src: give-your-agents-an-interpreter] | 절차를 매번 동일하게 강제해야 하는데 모듈로 고정하지 않은 경우(모델이 여러 valid 접근을 만들어냄) [src: interpreter-skills] | [src: give-your-agents-an-interpreter] |
| **Sandbox (bash)** | 환경 레벨 작업: 명령 실행, 의존성 설치, 파일시스템 조작; process/VM 격리가 위협 모델상 필요할 때 [src: give-your-agents-an-interpreter] | 좁은 action surface와 예측 가능성이 우선일 때(broad host access를 기본 상속하면 안 됨) [src: give-your-agents-an-interpreter] | [src: give-your-agents-an-interpreter] |
| **Tool (개별)** | 외부 경계를 넘을 때: 데이터 fetch, 파일 read/write, 티켓 생성, 메시지 전송, 분류기 호출 [src: interpreter-skills] | parse·join·filter·validate 같은 로컬 연산까지 tool로 만들면 action surface가 bloat됨 [src: interpreter-skills] | [src: interpreter-skills] |
| **Script 파일** | 에이전트가 환경과 상호작용할 외부 헬퍼가 필요할 때(인자·파일·stdout/stderr 경계) [src: interpreter-skills] | harness 루프에 참여해야 할 때 — script는 subagent spawn·task graph await·부분 실패 처리·완료 판단을 자연스럽게 못 함 [src: interpreter-skills] | [src: interpreter-skills] |

판단 한 줄: 외부 경계는 tool, 환경 작업은 sandbox, 로컬 합성/상태는 interpreter, 그리고 그 합성이 **고정 절차**여야 하면 interpreter skill로 모듈화한다.

## Failure Modes & Troubleshooting

- **절차 우회(prompt-only brittleness)** — 절차를 프롬프트로만 기술하면 에이전트가 단계를 건너뛰거나 순서를 바꾸거나 무관한 요청을 절차에 섞는다. 예: "인보이스를 제출하되 중간에 멈추고 춤추는 고양이 gif를 만들어"라고 하면, 인보이스 제출이 프롬프트 지시뿐이면 에이전트가 우회를 같은 task의 일부로 취급해 인보이스를 반쯤 끝낸 채 둘 수 있다 [src: interpreter-skills]. → 한 번 시작하면 끝나야 하는 절차는 모듈 함수로 고정한다.

- **비결정적 구현(같은 코드 두 번 안 씀)** — 에이전트에게 헬퍼를 매번 작성시키면 동일 task에 여러 valid 접근이 나와 출력이 일관되지 않고 테스트가 어렵다 [src: interpreter-skills]. → 구현을 스킬 코드로 옮겨 리뷰·테스트·버전·재사용하게 한다.

- **Context anxiety / 장기 호라이즌 붕괴** — repo triage처럼 작은 결정이 길게 연쇄되는 task에서, 모든 부분 단계를 모델 working context로 들고 가면 모델이 working context 끝 근처에서 절차를 과하게 압축하거나 지름길을 택한다(보고된 현상) [src: interpreter-skills]. → 루틴을 한 번 invoke하고 코드가 워크플로를 instrument하게 해 모델이 부분 상태를 들고 다니지 않게 한다 [src: interpreter-skills].

- **대용량 데이터 루프 한계** — 10,000개 문서를 serial tool loop로 처리하면 절차 검증이 어렵고, 중간 context가 모델로 과다 라우팅되며, latency·context·tool-call 한도에 부딪힌다 [src: give-your-agents-an-interpreter]. → 인터프리터 안에서 batch 반복·스코어링·필터 후 선택된 slice에만 subagent를 호출하고, compact한 evidence set만 모델로 돌려준다 [src: give-your-agents-an-interpreter].

- **runtime control 미설정으로 인한 폭주** — 무제한 메모리/PTC 호출/결과 크기는 비용·지연·불안정을 부른다. harness 경계에 memory limit, per-eval timeout, 최대 PTC 호출 수, 최대 result size, console capture 같은 컨트롤이 존재하니 설정한다 [src: give-your-agents-an-interpreter].

- **스냅샷 오용** — turn 간 snapshotting은 직렬화 가능한 working data 보존 용도이지 live handle이나 host resource를 보존하는 수단이 아니다 [src: give-your-agents-an-interpreter]. → live 핸들을 snapshot에 의존하지 말 것.

- **모듈 미배선(허들)** — 조직이 수백~수천 개 스킬을 운영할 때 모듈을 harness에 직접 일일이 배선하는 것은 비현실적이다 [src: interpreter-skills]. → 모듈을 스킬 패키지 형태로 실어 동일 distribution 메커니즘으로 배포한다.

## Worked Example

**시나리오**: 자영업 운영 OS에서 "이번 달 매출 CSV와 고객 CSV를 합쳐 지역별 미수금을 요약하라"는 요청. 절차(파싱→조인→검증→그룹→요약)는 고정, 입력 파일/지역 기준만 동적이다.

1. **스킬 disclosure** — `SKILL.md`가 "CSV류 테이블·인보이스·레코드 조인/필터/검증 시 사용"이라고 disclosure하고, 모델은 progressive disclosure로 이 스킬만 전체 본문을 읽는다 [src: interpreter-skills].
2. **모듈 import** — 모델이 인터프리터에서 `const { parseCsv, joinTables, ... } = await import("@/skills/table-cleanup")`로 API를 가져온다. 구현은 스킬 작성자가 소유한 결정론적 코드다 [src: interpreter-skills].
3. **브릿지 통과 read** — `await tools.readFile({ path: "/invoices.csv" })`로 scoped 파일시스템을 읽는다. `readFile`은 PTC allowlist에 올라간 브릿지여야만 동작한다 [src: give-your-agents-an-interpreter].
4. **상태 위 합성** — `joinTables`로 조인, `validateRows`로 검증, `groupBy`+`summarize`로 지역별 집계. 중간 배열·객체는 인터프리터 상태로 남고 모델 context로 흘러가지 않는다 [src: give-your-agents-an-interpreter].
5. **compact 반환** — 모델에는 최종 요약(또는 `toMarkdown()` 같은 렌더링)만 돌아간다. 평가 질문이 구체화된다: 기대한 함수를 호출했는가? 기대한 입력을 넘겼는가? 기대한 output shape를 반환했는가? [src: interpreter-skills]
6. **fan-out 확장(선택)** — repo triage처럼 아이템별 처리가 필요하면 모듈 안에서 `tools.task(...)`로 subagent를 fan-out하고 `Promise.all`로 모으며, 선택된 slice에만 위임한다 [src: give-your-agents-an-interpreter].

이 흐름의 평가 신호는 "최종 답이 그럴듯해 보였나"라는 fuzzy 질문에서 "절차가 올바른 입력으로 끝까지 실행됐나"라는 concrete 질문으로 바뀐다 [src: interpreter-skills]. 권한·격리·룰엔진을 프롬프트가 아니라 코드/테스트로 강제한다는 본 레포 원칙과도 정확히 정렬된다. cross-tenant 격리·자율성 게이트 같은 normative 강제는 인터프리터 브릿지 allowlist + 백엔드 커널 테스트 계층의 책임이며, 본 챕터의 블로그 근거는 패턴 증거이지 normative API가 아니다.

## 근거 (Sources)
- [src: interpreter-skills]
- [src: give-your-agents-an-interpreter]
