```json
{
  "id": "HB-101-reasoning-model-execution-code",
  "title": "(사례) 추론은 모델·실행은 코드: Sandboxed Code Execution",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-101",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-remote/article.md",
      "url": "https://www.langchain.com/blog/customers-remote",
      "title": "customers-remote",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
      "title": "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 추론은 모델·실행은 코드: Sandboxed Code Execution

이 챕터는 Part 12(사례)에 속하며, 두 건의 보고된 프로덕션 사례를 EVIDENCE로 삼아 하나의 아키텍처 원칙을 풀어낸다. 원칙은 단순하다 — **추론(reasoning)은 모델에게, 실행(execution)은 코드에게.** LLM은 "무엇을 할지"를 계획하는 planner로 쓰고, 대용량 데이터의 실제 변환과 조작은 sandbox 안에서 도는 결정론적 Python 코드가 맡는다. 이 분리가 왜 context window 압박과 hallucination을 동시에 해소하는지, 그리고 그 대가로 무엇을 감수해야 하는지를 Remote와 Rippling의 사례로 살펴본다. (주의: 여기 등장하는 제품 동작·수치는 모두 "보고된 결과"이며, 정확한 API/클래스/시그니처는 본 챕터의 근거가 아니라 공식 docs 캐싱이 필요한 discovery-only 항목이다.)

## 핵심 개념 (Mental Model)

핵심 통찰은 토큰 경제학에서 출발한다. 모든 모델에는 context window가 있고, 대형 payroll 스프레드시트의 수백만 문자는 그 한계를 넘어선다. 게다가 agent가 tool을 직접 호출하면 모든 중간 결과가 모델을 통과하면서 호출마다 수만 토큰이 쌓이고 context 한계를 초과할 수 있다 [src: customers-remote]. 50MB Excel을 모델에 그대로 밀어넣는 것은 비싼 동시에 hallucination을 부른다.

해법은 "thinking"과 "doing"을 분리하는 것이다. 모델은 tool-calling 인터페이스로 어떤 단계를 밟을지 결정하고, 실제 변환은 모델이 생성한 Python 코드를 sandbox에서 실행해 수행한다 [src: customers-remote]. 이 hybrid 설계가 작동하는 이유는, tool 정의와 중간 결과가 context window **밖**에 머물고 오직 instruction과 summary만 모델을 통과하기 때문이다 — 토큰 사용량이 급감하고 hallucination 위험이 사실상 사라진다 [src: customers-remote].

같은 원칙이 Rippling에서는 write operation에 적용된다. action agent는 LLM에게 데이터를 직접 조작시키지 않고, sandboxed code execution으로 클라이언트 CSV 같은 입력을 내부 도구가 기대하는 포맷으로 정규화한다. 이는 "무엇을 할지"(LLM reasoning)와 "어떻게 포맷할지"(deterministic code)를 분리해 정규화를 신뢰 가능하고 auditable하게 유지한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

여기에 두 가지 보조 패턴이 따라붙는다. 첫째, **console 출력 제한** — 데이터사이언스 노트북의 "show the first N rows" 관용구를 빌려와 모델이 전체 데이터셋을 읽으려 들지 않게 한다 [src: customers-remote]. 둘째, **variable pinning via REPL** — 모델이 길고 무의미한 alphanumeric ID를 외워 옮기다 hallucinate하는 것을 막기 위해, REPL이 agent step 사이에 runtime 변수 저장소를 유지하고 agent는 raw 문자열 대신 named variable을 참조한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

요약하면 mental model의 네 기둥은 이렇다 — LLM은 processor가 아니라 planner다; workflow는 즉흥이 아니라 구조(graph)다; context 토큰은 희소 자원이므로 큰 중간 결과는 실행 환경에 둔다; Python은 여전히 분석의 일꾼이다 [src: customers-remote].

## 아키텍처 다이어그램 (mermaid/ascii)

Remote의 Code Execution Agent를 graph로 표현하면, ingestion → mapping → execution → validation의 각 단계가 노드가 되고 success/failure/retry의 명시적 전이를 가진다 [src: customers-remote].

```mermaid
flowchart TD
    U[Customer raw data<br/>CSV / Excel / SQL export] --> S[Secure storage]
    S --> I[Ingestion node]
    I --> M[Mapping node<br/>LLM tool-calling:<br/>input cols -> schema]
    M --> X{Sandboxed execution<br/>WASM Python + Pandas}
    X -->|console: first N rows only| R[Review output]
    R -->|needs more code| M
    R -->|meets schema| V[Validation node]
    V -->|fail / retry| M
    V -->|pass| O[Structured JSON stored]

    X -. large intermediate results<br/>stay OUTSIDE context .-> X
```

Rippling은 더 큰 multi-agent 위상이다. supervisor 1개가 5~7개의 specialized subagent를 조율하며, sandboxed code execution은 그중 action agent의 write 경로에 자리한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

```
                    +------------------------+
   user query  -->  |   Supervisor agent     |  (primary reasoning loop)
                    |   route + disambiguate |
                    +-----------+------------+
                                |
        +-----------------------+------------------------+
        |                       |                        |
   +----v-----+           +-----v-----+            +------v------+
   | Read     |           | RAG       |            | Action      |
   | agents   |           | agents    |            | agents      |
   | (struct) |           | (docs)    |            | (writes)    |
   +----------+           +-----------+            +------+------+
                                                          |
                                          +---------------v---------------+
                                          | Sandboxed code execution      |
                                          | normalize CSV -> internal fmt |
                                          | REPL var store (pinning)      |
                                          +-------------------------------+
```

두 다이어그램의 공통 골격은 동일하다 — 모델은 라우팅/계획만 하고, 무거운 데이터는 sandbox 경계 안에 갇혀 토큰 예산을 보호한다.

## 코드 워크스루 (annotated)

아래는 사례에서 보고된 **패턴**을 의사코드로 옮긴 것이다. 실제 클래스명·시그니처가 아니라 흐름의 골격이며, 정확한 LangChain/Deep Agents API는 공식 docs 캐싱이 필요한 discovery-only 항목이다.

다음 의사코드는 "console 출력을 N행으로 제한"하고 "큰 중간 결과는 변수에 핀하여 모델에 되돌리지 않는" 패턴을 보여준다. 이 두 가지가 토큰 폭발과 ID hallucination을 막는 핵심이라는 근거는 사례에 있다 [src: customers-remote].

```python
# planner(LLM)는 "무엇을" 할지만 결정한다 — 데이터 본문은 보지 않는다.
def agent_step(task, repl):
    plan = llm.decide(task)          # tool-calling: 어떤 변환을 할지 계획
    code = llm.write_code(plan)      # 실제 변환 코드를 생성
    result_ref = repl.run(code)      # sandbox(WASM)에서 실행, 결과는 변수에 보관
    # 전체 결과가 아니라 요약/머리 N행만 모델로 회수한다.
    preview = repl.head(result_ref, n=10)
    return preview, result_ref
```

위 코드에서 `result_ref`는 sandbox 안 runtime 변수 저장소를 가리키는 named handle이다. 모델은 다음 step에서 raw alphanumeric ID를 받아 옮기는 대신 이 변수를 참조한다 — 이것이 variable pinning이며 ID hallucination 방지책이라는 점은 Rippling 사례가 보고한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

다음 의사코드는 ingestion→mapping→execution→validation을 graph 노드로 묶고 실패 시 mapping으로 되돌리는 retry 루프를 보여준다. 이 graph 표현이 상태를 transparent하고 recoverable하게 만든다는 근거는 Remote 사례다 [src: customers-remote].

```python
def migration_graph(file):
    state = ingest(file)                 # node: 파일 적재(sandbox 내부)
    while True:
        mapping = map_columns(state)     # node: LLM이 컬럼->스키마 매핑 계획
        preview, ref = execute(mapping)  # node: Pandas 변환, 큰 결과는 sandbox 잔류
        if validate(preview):            # node: 스키마 충족 검사
            return store_json(ref)       # 최종 검증된 JSON만 저장
        # 실패/미충족 -> 명시적 전이로 mapping 재시도
```

핵심은 `execute()`가 돌려주는 것이 전체 데이터프레임이 아니라 `preview`(머리 몇 행)와 `ref`(핸들)뿐이라는 점이다. 큰 중간 결과는 실행 환경에 남아야 한다는 것이 사례의 명시적 교훈이다 [src: customers-remote]. write 경로에서는 LLM이 직접 데이터를 만지지 않고 코드가 정규화를 수행하므로 auditable하다는 점도 동일한 설계 철학의 연장이다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use sandboxed code execution | Avoid / 대안 |
|---|---|---|
| 입력이 context window를 초과 (대형 스프레드시트/SQL export) | 적합 — 데이터를 sandbox에 두고 코드로 처리 [src: customers-remote] | 모델에 직접 투입(토큰 폭발·hallucination) [src: customers-remote] |
| 정확성/규정준수가 non-negotiable (payroll, compliance) | 적합 — 코드 실행이 repeatable·auditable [src: customers-remote] | LLM이 직접 데이터 조작 |
| write/normalize 작업 (CSV→내부 포맷) | 적합 — "무엇을"과 "어떻게 포맷"을 분리 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] | 모델에 raw 변환 위임 |
| 긴 alphanumeric ID를 step 간 전달 | REPL variable pinning 사용 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] | ID를 프롬프트로 받아 모델이 복창(hallucinate) [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |
| 다단계·장기 stateful workflow | graph(node/edge)로 success/failure/retry 명시 [src: customers-remote] | 단일 거대 프롬프트로 즉흥 처리 [src: customers-remote] |
| 짧고 단순한 질의(데이터 처리 거의 없음) | 과설계 — code execution 불필요 | 직접 tool-calling/생성으로 충분 |
| 도메인이 거대·중첩된 ontology | 도메인 스코프 skill 주입으로 context 축소 후 실행 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] | 스키마 청크를 그대로 투입 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |

durable execution/checkpoint의 정본 메커니즘은 CH-11, streaming은 CH-12, Skills 정본은 CH-82, eval 메커니즘은 Part 8을 참조한다(여기서는 cross-ref만). dynamic skill injection의 "재랭킹으로 context 100~500x 축소"는 보고된 결과다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

## Failure Modes & Troubleshooting

- **Context 폭발 / 한계 초과.** 증상: 호출마다 토큰이 수만 단위로 누적되고 응답이 느려지거나 잘린다. 원인: 중간 결과가 모델을 통과 [src: customers-remote]. 처방: 결과를 sandbox 변수에 핀하고 console을 first-N-rows로 제한한다 [src: customers-remote].
- **대형 데이터 직투입에 의한 hallucination.** 증상: 모델이 존재하지 않는 행/값을 지어낸다. 처방: 데이터 조작을 Pandas 같은 신뢰 라이브러리에 위임하고 모델은 계획만 시킨다 [src: customers-remote].
- **ID/긴 문자열 복창 오류.** 증상: alphanumeric ID가 step을 거치며 변형된다. 처방: REPL의 runtime 변수 저장소로 named variable을 참조시킨다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
- **거대 ontology에서 잘못된 disambiguation.** 증상: 같은 이름의 엔티티가 도메인을 가로질러 혼동된다("balance"가 HSA인지 카드인지). 처방: semantic layer로 도메인을 먼저 식별하고 해당 도메인 skill만 주입, 재랭커로 공격적으로 prune한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
- **불투명한 실패로 디버깅 난항.** 증상: 어느 단계에서 깨졌는지 추적 불가. 처방: workflow를 graph로 구성해 노드별 success/failure/retry 전이를 명시하면 상태가 transparent·recoverable해진다 [src: customers-remote]. 운영 단계에서는 trace를 저장하고 실패 trace를 끌어와 분석·재실행하는 self-healing 루프를 둔다(메커니즘 정본은 Part 8) [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
- **회귀(regression)가 프로덕션에서 새어나감.** 처방: offline→post-merge→deploy-blocking→continuous의 층위별 eval로 게이트한다(보고된 운영 패턴) [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

## Worked Example

Remote가 보고한 proof-of-concept를 따라가 보자. 5,000행 Excel 파일을 agent에 투입한다. agent는 파일을 sandbox에 적재하고 Pandas로 각 항목을 스키마에 매핑한 뒤, "What is the age of employee X?" 같은 질의에 텍스트를 생성하는 대신 **코드를 실행**해 답한다 [src: customers-remote].

흐름은 이렇다. (1) 고객이 raw 데이터(CSV/Excel/SQL)를 secure storage에 업로드한다. (2) "이 파일을 Remote 직원 onboarding 스키마로 변환하라"는 task가 주어지면 agent가 tool-calling으로 입력 컬럼→스키마 변환을 설계한다. (3) WASM에서 도는 Python sandbox가 LLM 생성 코드를 실행하되 console은 첫 N행만 노출한다. (4) agent가 출력을 검토하고 필요하면 코드를 더 써 반복한다. (5) 검증된 최종 JSON만 저장되고, 큰 중간 결과는 결코 모델로 되돌아오지 않아 context가 작게 유지된다 [src: customers-remote].

결과로 보고된 효과: onboarding 팀이 더 이상 고객마다 custom 스크립트를 짜지 않고, 다양한 포맷이 일관된 JSON 스키마로 며칠이 아니라 몇 시간 만에 변환되며, 변환 로직이 코드로 실행되므로 repeatable·auditable하다 [src: customers-remote].

이제 write 변형. Rippling의 action agent가 클라이언트 CSV로 bonus를 업로드한다고 하자. LLM은 "bonus 업로드"라는 의도와 매핑만 정하고, 실제 정규화(컬럼 정렬·타입 변환)는 sandbox 코드가 수행한다. 이때 직원 ID 같은 긴 식별자는 프롬프트로 복창되지 않고 REPL 변수로 핀되어 step 간 전달된다 — 이 두 분리(의도 vs 포맷, 변수 vs 복창)가 신뢰성과 auditability를 만든다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].

교훈은 한 줄로 압축된다: "LLM은 planner, code는 processor." LLM이 과정을 인도하되 실제 데이터 조작은 신뢰 가능한 Python 라이브러리가 맡아 hallucination을 완전히 우회한다 [src: customers-remote].

## 근거 (Sources)
- [src: customers-remote]
- [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]
