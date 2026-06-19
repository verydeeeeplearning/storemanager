```json
{
  "id": "HB-102-grounded-citations-research",
  "title": "(사례) Grounded Citations·Confidence 리서치 에이전트",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-102",
  "topic_tags": [
    "eval_promotion"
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
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) Grounded Citations·Confidence 리서치 에이전트

이 챕터는 Part 12의 사례(EVIDENCE) 챕터로, 두 개의 금융 리서치 에이전트 — 회사 실사(due diligence) 에이전트와 EU 거시경제 분석 에이전트 — 가 어떻게 "모든 주장이 1차 출처로 추적 가능하고, 각 주장에 신뢰도(confidence)가 붙는다"는 속성을 시스템 레벨에서 강제하는지를 분해한다. 핵심은 LLM의 텍스트 출력이 아니라 **도구 반환 구조(per-field citation + confidence) + 워크페이퍼 파일 + 트레이스**라는 세 겹의 grounding 장치다. 여기서 인용되는 제품 API/수치는 모두 "보고된 사례(reported)"이며 normative 계약이 아니다. 메커니즘(durable execution/checkpoint, streaming, eval, 메모리)의 정본은 각각 CH-11·CH-12·Part 8·Part 5이고, 이 챕터는 그것들이 grounding이라는 목적에 어떻게 조립되는지만 본다.

## 핵심 개념 (Mental Model)

"Grounded citation"은 프롬프트에 "출처를 달아라"라고 적는 것이 아니다. 두 사례 모두 grounding을 **데이터 구조와 파일 시스템으로 강제**한다. 실사 에이전트에서 리서치 도구는 단순 텍스트가 아니라 `findings` + `citations_by_field`(필드별 출처) + `interaction_id`(연속 스레드 앵커)를 담은 dict를 반환하고, 저신뢰 필드 이름을 `low_confidence_warning`으로 명시적으로 노출한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 즉 신뢰도는 LLM이 자가 판단해 추정하는 값이 아니라 외부 리서치 API(Basis)가 필드 단위로 부여한 라벨(high/medium/low)이고, 그것이 도구 경계를 넘어 호출 subagent의 추론 루프로 전달된다.

두 번째 정신 모델은 **신뢰도가 행동을 유발한다**는 점이다. 저신뢰 경고를 받은 subagent는 같은 리서치 스레드에 `previous_interaction_id`로 앵커를 걸어 후속 질의를 chain하도록 프롬프트로 지시받는다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. confidence는 보고용 메타데이터가 아니라 "더 검증할지 말지"를 결정하는 제어 신호다. EU 거시 에이전트에서는 같은 역할을 `[[n]]` 시퀀스 인용 태그와 워크페이퍼가 맡는다. Finance Research API가 `content`(인라인 `[[n]]` 태그 포함) + `sources` 배열을 반환하고, 각 subagent가 인용을 보존한 채 워크페이퍼에 기록하면, 최종 리포트의 모든 `[[n]]`이 1차 출처 URL까지 역추적된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

세 번째는 **트레이스가 곧 감사 산출물(audit artifact)**이라는 관점이다. 두 글 모두 FSI(금융) 맥락에서 "에이전트가 답을 줬다"는 것만으로는 방어 가능한 통제 자세가 아니라고 명시한다. 트레이스는 "machine-side workpaper" — 어떤 출처가 각 결론을 뒷받침했는지, 어떤 confidence가 붙었는지, 어디서 사람이 검토/오버라이드했는지를 사후에 재구성 가능하게 만드는 기록 — 으로 기능한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 정확한 트레이스 SDK 시그니처/스토리지 계약은 Part 8(eval/observability 메커니즘 정본)과 공식 docs 캐싱 대상(discovery-only)이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[User query] --> ORC[Orchestrator<br/>create_deep_agent + write_todos]
    ORC -->|Phase/Layer 1: fan-out| SA1[subagent A]
    ORC --> SA2[subagent B]
    ORC --> SA3[subagent C ...]
    SA1 -->|research_task / you_finance_research| API[(External Research API<br/>Basis confidence / [[n]] sources)]
    API -->|findings + citations_by_field<br/>+ confidence + interaction_id| SA1
    SA1 -->|low_confidence? chain follow-up<br/>via previous_interaction_id| API
    SA1 --> WP[(Workpapers on FilesystemBackend<br/>*.md with citations preserved)]
    SA2 --> WP
    SA3 --> WP
    ORC -->|read every workpaper| XREF[Cross-reference:<br/>contradictions + low-confidence + gaps]
    XREF -->|ad-hoc| QS[quick_search / general subagent]
    XREF --> SYN[Synthesis: final report<br/>unified citations + risk flags]
    SA1 -.captured.-> TRACE[[LangSmith trace = audit trail]]
    ORC -.captured.-> TRACE
    SYN -.captured.-> TRACE
```

ascii 보강 (신뢰도 → 행동 루프):

```
[API returns field X = "low"] -> [tool surfaces low_confidence_warning]
        -> [subagent decides] -> [chain follow-up w/ previous_interaction_id]
        -> [verify or flag-for-human] -> [write to workpaper w/ citation]
```

위 fan-out/필터 구조는 deep agents의 표준 형태다. 실사 에이전트는 Phase 1에서 5개 트랙을 동시 dispatch하고, `competitive-landscape`가 반환한 경쟁사 목록에 대해 경쟁사 1개당 `competitor-analysis` subagent를 병렬로 1회씩 띄우는 "canonical fan-out shape"를 쓴다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. EU 거시 에이전트도 동일하게 anomaly로 식별된 국가 1개당 `country-investigator`를 1회씩 fan-out한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. deep agents 런타임 메커니즘 정본은 Part 3, 플랫폼 운영(managed/deploy/fleet)은 Part 10을 보라.

## 코드 워크스루 (annotated)

리서치 도구의 핵심은 "반환값을 grounding 신호로 구조화"하는 데 있다. 아래는 실사 에이전트의 도구가 confidence를 어떻게 호출자에게 노출하는지 보여준다.

```python
@tool
def research_task(query, output_description, previous_interaction_id=None) -> dict:
    runner = ParallelTaskRunTool(processor="pro-fast",
                                 task_output_schema=output_description)
    invoke_args = {"input": query}
    if previous_interaction_id:
        invoke_args["previous_interaction_id"] = previous_interaction_id   # same thread anchor
    result = runner.invoke(invoke_args)
    parsed = parse_basis(result)                                           # extract per-field citations + low-conf names
    response = {
        "findings": parsed and result["output"],
        "citations_by_field": parsed["citations_by_field"],
        "interaction_id": parsed["interaction_id"],
    }
    if parsed["low_confidence_fields"]:
        response["low_confidence_warning"] = "... verify, chain via previous_interaction_id: " + ", ".join(...)
    return response
```

이 도구가 raw API 호출을 넘어 하는 일은 세 가지다: `parse_basis(result)`로 필드별 인용과 저신뢰 필드명을 추출하고, 그 이름들을 `low_confidence_warning`이라는 명시 신호로 반환값에 실어 subagent 추론 루프가 후속 질의 여부를 스스로 결정하게 하며, `interaction_id`를 돌려줘 chained 호출이 같은 리서치 스레드에 앵커되도록 한다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. (위 코드의 `findings` 추출은 원문의 분기 로직을 압축한 것이며, 정확한 `parse_basis`/`ParallelTaskRunTool` 시그니처는 공식 docs 캐싱 필요 — discovery-only.)

EU 거시 에이전트의 도구는 인용을 텍스트에 직접 엮는다.

```python
@tool(parse_docstring=True)
async def you_finance_research(input, research_effort="deep") -> str:
    ...
    output = data.get("output", {})
    content = output.get("content", "")          # already carries inline [[n]] tags
    sources = output.get("sources", [])
    result = content
    if sources:
        result += "\n\n### Sources\n"
        for i, src in enumerate(sources, 1):
            result += f"[[{i}]] {src.get('title','Untitled')}: {src.get('url','')}\n"
    return result
```

도구는 `content`의 인라인 `[[n]]` 태그와 `sources` 배열을 합쳐, subagent가 워크페이퍼까지 그대로 운반할 수 있는 형태로 반환한다. read 타임아웃을 비우는 것은 복잡 질의가 수 분 걸릴 수 있기 때문이며, 참조 구현은 일시적 연결 실패에 지수 백오프로 재시도한다고 보고된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. 워크페이퍼 영속화는 deep agents의 Backends로 처리되는데, EU 사례는 agent-internal state는 `StateBackend`(메모리)로, 파일 쓰기는 `FilesystemBackend`(디스크)로 라우팅하는 `CompositeBackend`를 써서 워크페이퍼 내용을 메시지 히스토리 밖으로 빼낸다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]. (Backends/StateBackend의 정확한 API는 Part 3 + 공식 docs 캐싱 대상.)

오케스트레이터는 write_todos로 계획을 명시 아티팩트로 만든 뒤, 레이어별로 결과를 다음 레이어 입력으로 흘린다. 실사 에이전트는 Phase 1(5트랙 병렬) → Phase 2(경쟁사별 fan-out) → 검토/교차참조 → 합성의 4단계, EU 에이전트는 landscape → anomaly → 분해(병렬) → 국가별 fan-out → 교차참조 → 합성의 다층 구조를 쓴다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 교차참조 단계에서 오케스트레이터는 모든 워크페이퍼를 읽고 모순·저신뢰·공백을 찾아 ad-hoc 검증 질의를 발사한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use this pattern | Avoid / 대안 |
|---|---|---|
| 모든 결론을 1차 출처로 역추적해야 하는 규제·감사 맥락 | 도구 반환을 `citations_by_field`/`[[n]]`로 구조화 + 워크페이퍼 영속화 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] | LLM이 산문 안에 출처를 "달도록" 프롬프트만 의존 |
| 출력별 신뢰도가 의사결정을 바꿔야 할 때(검증 트리거) | 외부 API confidence(Basis)를 도구 경계로 노출, low → follow-up chain [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel] | LLM 자가 추정 confidence를 신뢰 |
| 동종 작업을 N개 엔티티에 반복(경쟁사·국가) | 엔티티 1개당 subagent fan-out, 격리 컨텍스트 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 단일 거대 질의에 N개를 batch (예산 분산, 추적성 저하) |
| 데이터 검색형 질의(예: 27개국 GDP) | Shape A 배치 — 엔티티당 저렴 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 데이터+해석을 한 호출에 섞기 |
| 워크페이퍼가 메시지 히스토리를 비대하게 만들 때 | CompositeBackend로 파일을 디스크로 라우팅 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 모든 중간 산출을 state/메시지에 적재 |
| 분석형(통계) 단계에 외부 호출 불필요 | `tools=[]` subagent(파일시스템만 사용) [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain] | 모든 subagent에 리서치 도구 강제 부여 |

복잡한 비결정 비용형 리서치(LLM + 오픈웹 + 실비용)일수록 trace+confidence 장치가 필수에 가깝고, 단순 단발 질의에는 과한 구조다.

## Failure Modes & Troubleshooting

- **저신뢰 출력이 검증 없이 최종 리포트에 박힘**: confidence 라벨이 단지 출력으로만 남고 행동을 유발하지 못한 경우. 도구가 `low_confidence_warning`을 반환하고 subagent 프롬프트가 "low면 `previous_interaction_id`로 follow-up하라"를 강제하는지 확인 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].
- **얇은(thin) 응답**: 한 질의에 너무 많은 엔티티/분석 차원을 실으면 유한 예산이 분산돼 정성적·빈약한 답만 나온다. 해법은 scope 축소·rephrase이며, deep 실패 시 exhaustive로 escalate하지 말 것 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].
- **출처 혼합 등급이 안 보임**: 워크페이퍼에 URL만 평면 나열하면 1차/2차/3차 구분이 사라진다. Rivian 사례에서 medium-confidence 출력이 SEC 1차 2건 + 2차 재현 + Wikipedia로 구성됐다는 식의 grounding 패턴은 트레이스의 basis payload에서만 inspectable하며, 그래야 runs 간 교정 가능하다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel].
- **모순 미검출**: 같은 지표(예: Ireland GDP)가 landscape·decomposition·country 워크페이퍼에서 불일치할 수 있다. 오케스트레이터의 cross-reference 단계가 모든 워크페이퍼를 읽고 검증 질의를 발사하는지 점검 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].
- **프로세스 증발(audit gap)**: 런이 끝나면 컨텍스트 윈도우·벤더 호출 속에 추론 과정이 사라진다. 트레이스를 자동 캡처해 machine-side workpaper로 보존해야 사후 재구성이 된다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 트레이스 메커니즘 정본은 Part 8.
- **비용 폭주 진단**: 두 런의 비용 차이가 어디서 났는지(서브에이전트 추론 vs 추가 리서치 호출 vs 합성)는 per-node cost 분해로만 짚인다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 임계 초과 시 알림은 Part 8/플랫폼 운영(Part 10) 영역.

## Worked Example

**시나리오(보고된 사례):** EU-27 GDP 거시 분석. 프롬프트는 "2025 GDP로 각국을 분석해 비정상 증감 국가를 골라 산업별 기여를 분해하라"이다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

1. **Layer 1 — landscape:** `landscape-scanner`가 Shape A 질의 2~4회로 27개국 GDP 표를 만들어 `/workpapers/landscape_scan.md`에 인용 보존 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].
2. **Layer 2 — anomaly:** `anomaly-analyst`(외부 호출 없음, `tools=[]`)가 워크페이퍼를 읽어 비가중 평균 계산, 2.0pp 이상 이탈 국가를 flag, 끝에 `investigation_targets` JSON 블록 작성. 오케스트레이터가 이 JSON을 파싱해 후속 대상을 정한다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].
3. **Layer 3b — fan-out:** 비정상 국가 1개당 `country-investigator`를 병렬 dispatch. 각자 Shape B 질의로 인과를 캐고 `/workpapers/country_<name>.md`에 기록.
4. **결과(보고됨):** Ireland 12.3% 성장이 다국적 제약 수출·IP 효과(국내 활동 아님, Modified GNI는 훨씬 낮음)로, Germany는 자동차·건설발 구조적 위축으로 출처와 함께 구분됐고, 전체 런은 약 45분·~20 API 호출·약 $2.20로 보고된다 [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain].

**grounding이 보이는 지점(보고된 사례, 실사 에이전트):** Rivian corporate-profile 호출의 medium-confidence 출력이 4개 출처(SEC.gov의 10-K·2026 연차보고서 2건 + 2026 proxy의 제3자 재현 + Wikipedia)에 grounded되며, 1차/2차/3차 혼합 패턴이 트레이스 basis payload에서 필드별로 inspectable하다 [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]. 9개 호출·약 23분으로 Rivian(RIVN)에 대해 end-to-end 검증됐다고 보고된다. 위 수치·벤치마크·비용은 전부 reported 결과이며 normative 보장이 아니다.

## 근거 (Sources)
- [src: building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel]
- [src: financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain]
