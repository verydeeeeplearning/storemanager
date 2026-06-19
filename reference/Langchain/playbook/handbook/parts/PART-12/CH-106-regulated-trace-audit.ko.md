```json
{
  "id": "HB-106-regulated-trace-audit",
  "title": "(사례) 규제 산업의 Trace=감사 산출물(FSI·Pharma)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-106",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md",
      "url": "https://www.langchain.com/blog/building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel",
      "title": "building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md",
      "url": "https://www.langchain.com/blog/financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain",
      "title": "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-madrigal/article.md",
      "url": "https://www.langchain.com/blog/customers-madrigal",
      "title": "customers-madrigal",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-kensho/article.md",
      "url": "https://www.langchain.com/blog/customers-kensho",
      "title": "customers-kensho",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 규제 산업의 Trace=감사 산출물(FSI·Pharma)

규제 산업 — 금융(FSI)과 제약(Pharma) — 에서 에이전트를 굴릴 때 가장 먼저 깨지는 통념은 "최종 산출물이 곧 책임의 단위"라는 가정이다. 사람 애널리스트 시대에는 메모 한 장과 그 뒤에 붙은 workpaper·인용 목록이 책임의 단위였고, 감사관이 물으면 애널리스트가 추론 과정을 되짚어 설명했다. 에이전트가 그 자리를 대체하는 순간 "애널리스트"는 더 이상 사람이 아니라 LLM 호출·툴 invocation·검색된 소스·중간 산출물·상태 전이의 그래프가 된다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 이 챕터는 그 그래프를 런타임에 포착한 **trace 자체를 감사 산출물(machine-side workpaper)로 취급**하는 패턴을, 네 개의 2026년 사례(due diligence 에이전트, EU 거시분석 에이전트, Madrigal Pharma, Kensho)에서 EVIDENCE로 읽어낸다. 이는 Part 12의 다른 사례 챕터와 같이 **보고된 사례(reported)** 이지 normative API 명세가 아니다.

## 핵심 개념 (Mental Model)

핵심 명제는 한 문장이다: **trace는 실행이 끝난 뒤에도 살아남는 유일한 산출물(the trace is the artifact that survives the run)** [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 에이전트는 비결정성을 중첩시키고(LLM 출력, 프롬프트 민감도, 열린 웹), 실제 비용을 쓰고, 규제 대상이 될 수 있는 메모로 끝난다. 명시적 계측이 없으면 실행 도중 에이전트가 내린 결정들은 run이 끝나는 순간 로그·컨텍스트 윈도우·벤더 호출 속으로 사라진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. trace는 그 사라짐을 막는 "attach point"를 복원한다 — 어떤 소스가 각 결론에 들어갔는지, 어떤 confidence가 붙었는지, 어떤 툴이 호출됐는지, 어디서 사람이 검토·override 했는지를 검사 가능한 기록으로 남긴다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

이 멘탈 모델은 세 개의 하위 명제로 분해된다.

1. **Per-claim grounding(주장 단위 근거).** 규제된 의사결정(소비자 신용, 투자 권고, 신탁 의무 대상 프로세스)에 AI 입력이 들어가면, 기관은 그 입력이 "어떻게 형성됐는지"를 설명해야 한다. due diligence 사례에서 basis payload(소스 URL + 출력별 confidence label + 한 줄 reasoning trace)가 그 설명을 run 종료 수개월 뒤에도 재현 가능하게 만든다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 거시분석 사례에서는 최종 보고서의 모든 [[n]] 인용이 특정 API 호출로, 다시 primary source URL로 역추적된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

2. **Third-party AI 감독.** 스택이 외부 모델 제공자 + 외부 research API를 쓰면, trace는 각 벤더에게 무엇을 보냈고 무엇을 받았으며 그것이 최종 메모에 어떻게 영향을 줬는지를 기록해 vendor oversight와 incident 조사를 뒷받침한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

3. **Pattern discovery(운영 규율).** 단일 메모에 대해 trace는 audit trail이지만, 분기 단위 포트폴리오에서는 어느 subagent가 low-confidence를 가장 많이 내는지, 어느 타깃이 follow-up을 가장 많이 강제하는지 같은 cross-run 패턴이 필요하다 — audit trail이 operating discipline으로 전환되는 지점이다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. Kensho는 이를 protocol에 metadata 요구사항을 박아 넣어 분산 멀티에이전트 전반의 end-to-end traceability로 달성했다 [src: customers-kensho]. Madrigal은 production 실패가 자동으로 dataset의 test case가 되어 "합성 시나리오가 아니라 실제 실패에서 eval suite가 자란다"고 보고한다 [src: customers-madrigal].

여기서 중요한 honesty 플래그: 본 챕터의 trace 캡처/redaction 메커니즘의 **정확한 SDK 시그니처·환경변수·CLI는 discovery-only**다. 관측성의 정본 메커니즘(어떤 노드가 어떻게 캡처되는지)은 Part 8(eval 메커니즘)과 교차되며, durable execution/checkpoint는 CH-11, streaming은 CH-12가 정본이다. PII/trace redaction 정책의 normative 규칙은 본 레포 store-local 계약을 따른다.

## 아키텍처 다이어그램 (mermaid/ascii)

규제 trace 패턴의 공통 형태는 "orchestrator가 plan을 먼저 쓰고, subagent로 fan-out하고, 모든 노드가 자동으로 trace tree에 쌓이는" 구조다. 거시분석 사례는 이 trace tree를 명시적으로 묘사한다: orchestrator → task dispatch → subagent → research API call → response, 각 노드에 input/output·token·latency·cost가 기록된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

```mermaid
flowchart TD
    U[사용자 질의] --> ORCH[Orchestrator<br/>write_todos: 4-phase plan]
    ORCH -->|task fan-out| SA1[subagent: corporate-profile]
    ORCH -->|task fan-out| SA2[subagent: financial-health]
    ORCH -->|task fan-out| SA3[subagent: litigation-regulatory]
    SA1 --> RT1[research_task 호출]
    SA2 --> RT2[research_task 호출]
    SA3 --> RT3[research_task 호출]
    RT1 -->|basis payload| WP[(workpapers<br/>FilesystemBackend)]
    RT2 -->|basis payload| WP
    RT3 -->|basis payload| WP
    ORCH -->|cross-reference| WP
    ORCH --> MEMO[최종 메모 + risk flags]
    SA1 -.자동 캡처.-> TR[[Trace Tree<br/>= 감사 산출물]]
    RT1 -.자동 캡처.-> TR
    ORCH -.자동 캡처.-> TR
    MEMO -.역추적.-> TR
    TR --> AUD{감사관/컴플라이언스<br/>per-claim grounding 조회}
```

ASCII로 본 trace 노드 한 줄의 책임(거시분석 사례 기준):

```
[orchestrator] --task--> [subagent] --research call--> [response]
   ^plan(todo)              ^query/effort               ^content+sources(URL)
   |__ 모든 노드: input/output, token(in/out/cache), latency, cost 기록
```

Kensho의 분산 변형은 router가 질의를 DRA(Data Retrieval Agent)별 sub-query로 쪼개고 custom protocol이 각 응답에 metadata를 패키징해, 분산 시스템 전반의 traceability를 protocol 레벨에서 강제한다 [src: customers-kensho].

## 코드 워크스루 (annotated)

규제 trace 패턴에서 가장 load-bearing한 코드는 "툴이 raw API 호출을 넘어 근거를 명시적으로 surface 하는" 부분이다. due diligence 사례의 `research_task` 툴이 그 전형이다. 아래 코드는 출처 기사에서 가져온 형태이며, 주석에는 인용을 달지 않는다(인용은 코드 밖 산문에 둔다).

```python
@tool
def research_task(query, output_description, previous_interaction_id=None):
    runner = ParallelTaskRunTool(processor="pro-fast", task_output_schema=output_description)
    invoke_args = {"input": query}
    if previous_interaction_id:
        invoke_args["previous_interaction_id"] = previous_interaction_id
    result = runner.invoke(invoke_args)
    parsed = parse_basis(result)            # per-field 인용 + low-confidence 필드 추출
    response = {
        "findings": result["output"],
        "citations_by_field": parsed["citations_by_field"],
        "interaction_id": parsed["interaction_id"],
    }
    if parsed["low_confidence_fields"]:
        response["low_confidence_warning"] = "verify: " + ", ".join(parsed["low_confidence_fields"])
    return response
```

이 툴은 raw API 호출을 넘어 세 가지를 한다: `parse_basis(result)`로 per-field 인용과 low-confidence 필드 이름을 뽑고, 그 이름들을 명시적 `low_confidence_warning`으로 반환값에 surface 해서 호출 subagent의 추론 루프가 follow-up을 chain 할지 결정하게 하고, `interaction_id`를 돌려줘 chained 호출이 같은 research thread에 anchor 하도록 한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 감사 관점에서 중요한 건 이 세 값이 모두 trace 노드에 자동 캡처된다는 점이다 — LangSmith가 각 `ParallelTaskRunTool` invocation의 프롬프트·반환 URL·basis payload·structured findings를 에이전트 코드 변경 없이 기록한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

거시분석 사례의 툴은 응답에서 `content`(inline [[n]] 태그 포함)와 `sources` 배열을 뽑아 최종 보고서까지 그대로 carry 한다. 핵심 설계 결정은 **focused query**다: API는 호출당 유한한 compute/retrieval budget을 가지므로, 많은 엔티티·차원을 한 호출에 욱여넣으면 thin·qualitative 응답이 나온다. 그래서 에이전트는 각 호출이 하나의 분석 작업만 처리해 **discrete, attributable한 결과**를 내게 한다 — 결과 품질만큼이나 traceability(따라서 compliance)에 중요하기 때문이다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

workpaper 영속화는 backend가 담당한다. 거시분석 사례는 `CompositeBackend`로 agent-internal state는 in-memory `StateBackend`로, 파일 쓰기는 디스크의 `FilesystemBackend`로 라우팅해, workpaper 내용을 message history 밖에 둬 컨텍스트 비대화를 막는다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. Madrigal은 같은 deep agents 내장 filesystem을 **collaborative memory**로 써서, 100s of sources를 분석·합성해도 응답에 들어간 모든 data point를 정확히 어디서 찾을지 시스템이 안다고 보고한다 [src: customers-madrigal]. (deepagents 런타임 메커니즘의 정본은 Part 3, 플랫폼 운영은 Part 10; 정확한 backend 시그니처는 공식 docs 캐싱 필요 — discovery-only.)

## 결정 표 · Use-When / Avoid-When

| 결정 | Use-When | Avoid-When |
|---|---|---|
| trace=감사 산출물로 채택 | 출력이 규제된 material 결정에 들어가고, 수개월 뒤 per-claim 재구성을 요구받을 수 있을 때 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] | 내부 brainstorming·비규제 탐색이라 audit 의무가 없을 때 (계측 비용이 가치 초과) |
| basis/confidence label을 툴 반환에 surface | grounding 패턴(primary vs secondary 소스 혼합)이 reviewer가 flag 해야 할 신호일 때 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] | 소스가 단일 verified 데이터셋이라 confidence 변별이 무의미할 때 |
| focused query / discrete attributable 결과 | 각 결과가 개별 인용 chain을 가져야 하는 traceability 우선 워크로드 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 단순 대량 data table 회수(batching이 cheap·attributable 충돌 없음) [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] |
| custom protocol에 metadata 강제 | 여러 팀이 소유한 분산 DRA를 single access layer로 통합할 때 [src: customers-kensho] | 단일 팀·단일 에이전트라 protocol 오버헤드가 순손실일 때 |
| production 실패 → eval dataset 자동 환류 | 운영 중 실패가 가장 가치 있는 test case인 고빈도 production 시스템 [src: customers-madrigal] | 아직 production 트래픽이 없는 prototype 단계 |
| annotation queue로 human-in-the-loop | risk committee 제출·borderline 분류처럼 human override가 감사 증거여야 할 때 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 완전 자동 비규제 경로에서 사람 리뷰가 latency만 추가할 때 |

## Failure Modes & Troubleshooting

**1. 메모는 살아남고 과정은 증발한다.** 가장 흔한 실패. 최종 메모는 남지만 그것을 만든 그래프(LLM 호출·툴·소스)가 로그·컨텍스트·벤더 호출로 흩어진다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 진단: 임의 run을 열어 "각 material 결론 → primary source URL" 역추적이 끊기는 노드를 찾는다. 처방: trace를 사후 옵션이 아니라 런타임 기본 캡처로 둔다 — "agent gave me an answer"는 FSI에서 방어 가능한 control posture가 아니다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].

**2. flat citation 함정.** workpaper가 같은 URL들을 평평하게 나열하면 어느 게 primary(SEC 10-K)이고 어느 게 tertiary(Wikipedia)인지 신호가 사라진다. due diligence 사례의 Rivian corporate-profile 호출은 medium-confidence 출력이 두 개의 primary SEC filing + 하나의 secondary 재생산 + 하나의 tertiary로 grounding 됐음을 trace에서 per-claim으로 보여주며, 바로 그 mix가 reviewer가 flag 해야 할 패턴이다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 처방: confidence label과 source tier를 trace에 보존하고 cross-run으로 교정한다.

**3. overloaded query로 인한 thin·non-attributable 결과.** 한 호출에 다엔티티·다차원을 넣으면 budget이 쪼개져 qualitative-only 응답이 나오고 인용 chain이 약해진다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 처방: data 회수와 interpretation을 한 호출에 섞지 말고, deep이 실패해도 exhaustive로 escalate 하지 말고 scope를 좁히거나 rephrase 한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

**4. retrieval이 도는지 모르는 채로 틀린 응답.** Madrigal의 통찰: 가장 어려운 건 retrieval 자체가 아니라 retrieval이 작동하는지 아는 것이다 — 인덱스에 없어서인지, query가 surface 못 해서인지, 에이전트가 믿지 말아야 할 소스를 믿어서인지 trace 없이는 구분 불가다 [src: customers-madrigal]. 처방: session ID 태깅 + tool call·retrieved chunk 단위 가시성으로 "어느 region이 어떤 순서로 활성화됐는지" 본다 [src: customers-madrigal].

**5. cross-run 패턴 맹점.** 단일 trace로는 어느 subagent가 low-confidence를 양산하는지, 어느 소스가 점점 thin 해지는지 안 보인다. 처방: tool name별 필터·집계로 운영 규율로 끌어올린다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. Kensho는 routing 결정·data quality·answer completeness를 단계별로 평가하는 multi-faceted matrix를 쓴다 [src: customers-kensho].

## Worked Example

규제 trace 패턴을 한 흐름으로 따라가 보자(거시분석 + due diligence 사례 합성, 모두 reported). 매크로 데스크가 "2025 EU-27 GDP에서 비정상 성장/위축 국가와 그 driver"를 묻는다. orchestrator는 먼저 `write_todos`로 6단계 plan을 명시 artifact로 남긴다 — 이게 trace를 열었을 때 가장 먼저 보이는 것이다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. Layer 1에서 landscape-scanner가 Shape A query로 27개국 GDP table을 회수해 workpaper에 쓴다(소스 URL 포함). Layer 2에서 anomaly-analyst가 그 workpaper를 읽어 unweighted mean을 계산하고 2.0pp 이상 벗어난 국가를 flag 한다(API 호출 없는 순수 분석). Layer 3b에서 country-investigator가 anomalous 국가당 하나씩 fan-out 된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

결과: Ireland가 12.3% 성장으로 최대 outlier로 잡히지만, per-country 조사가 이를 "US 관세 앞둔 pharma 수출 front-loading + IP 효과"로 식별하고 Modified GNI는 훨씬 modest 함을 보고한다 — domestic activity가 아니라 MNC 왜곡이라는 distinction을, 소스와 인용을 붙여 약 45분·$2.20에 산출했다(reported) [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 이제 감사관이 6개월 뒤 "Ireland 결론의 근거는?"이라 물으면: 최종 보고서의 [[n]] → 특정 research call → primary source URL(Eurostat/IMF)로 역추적되고, 그 chain은 MiFID II records 의무·EU AI Act Article 12 event log·DORA 벤더 감독이 contemplate 하는 바로 그 artifact다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. due diligence 버전에서는 동일한 질문이 basis payload의 confidence label과 per-field 인용으로 답해지며, borderline 분류는 annotation queue로 라우팅돼 human override가 다시 eval dataset으로 환류한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. Pharma 측 등가물은 Madrigal의 role-based 권한·data governance guardrail 아래에서 모든 응답이 인용되고, production 실패가 자동으로 test case가 되는 self-sustaining 루프다 [src: customers-madrigal].

## 근거 (Sources)
- [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]
- [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]
- [src: customers-madrigal]
- [src: customers-kensho]
