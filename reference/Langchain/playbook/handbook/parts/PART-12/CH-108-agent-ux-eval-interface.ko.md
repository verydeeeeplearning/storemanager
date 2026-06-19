```json
{
  "id": "HB-108-agent-ux-eval-interface",
  "title": "(사례) 에이전트 UX·평가 인터페이스(Insights Agent·Polly)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-108",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
      "title": "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/how-moda-builds-production-grade-ai-design-agents-with-deep-agents",
      "title": "how-moda-builds-production-grade-ai-design-agents-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/credit-genie-insights-agent-financial-assistant/article.md",
      "url": "https://www.langchain.com/blog/credit-genie-insights-agent-financial-assistant",
      "title": "credit-genie-insights-agent-financial-assistant",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/polly-langsmith-ga/article.md",
      "url": "https://www.langchain.com/blog/polly-langsmith-ga",
      "title": "polly-langsmith-ga",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) 에이전트 UX·평가 인터페이스(Insights Agent·Polly)

이 챕터는 Part 12(사례) 규약에 따라 **EVIDENCE 전용**이다. 여기 등장하는 제품 기능(Insights Agent, Polly, LangSmith Engine, Deep Agents harness)은 normative API가 아니라 "보고된 사례(reported)"로만 다룬다. 우리가 보려는 것은 두 개의 맞물린 표면이다. (1) **에이전트 UX 인터페이스** — 사람 사용자가 에이전트와 협업하는 화면, (2) **평가/디버깅 인터페이스** — 개발자가 트레이스를 읽고 개선 루프를 도는 화면. 네 개의 사례는 이 두 표면이 같은 "단일 진실원(single source of truth)" 원리 위에서 설계될 때 제품 리텐션과 개발 속도가 동시에 오른다는 패턴을 보여준다. 정확한 시그니처·CLI·파라미터는 공식 docs 캐싱이 필요한 discovery-only 항목으로 명시한다.

## 핵심 개념 (Mental Model)

에이전트 UX의 중심 긴장은 한 문장으로 압축된다. "에이전트는 코드처럼 느껴지는 것을 좋아하고, 사용자는 코드처럼 느껴지는 것을 싫어한다" [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 프런티어 모델의 자연스러운 출력은 SVG/HTML/JSON 같은 구조적·기술적 산출물인데, 사용자는 깔끔한 채팅창과 직관적 요소를 기대한다. 이 간극을 메우는 설계 규칙이 본 챕터의 첫 번째 멘탈 모델이다.

**규칙 1 — 사용자가 보는 것은 모델도 발견할 수 있어야 한다.** Harmonic Scout 팀의 설계 원칙은 "anything the user sees, the model must be able to discover"였다. 그렇지 않으면 사용자가 후속 질문을 던지는 순간 에이전트가 맥락의 실타래를 놓친다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 사이드 패널에 검색 결과를 렌더하고 "왜 이 셋이 상위인가?"를 물으면, 모델이 그 결과 집합을 본 적이 없어 답하지 못하는 실패가 대표적이다.

**규칙 2 — 산출물(artifact)을 일급 프리미티브로.** Scout는 시각화를 메시지 안에 inline으로 저작하고 프런트엔드가 그 자리에서 렌더한다. 모델과 사용자가 같은 대화 안에서 같은 아티팩트를 본다. 그 결과 차트/타임라인/마켓맵 같은 기능을 개별 설계하지 않아도 동일 패턴이 반복 재사용된다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

**규칙 3 — 공유 상태(shared state)로 대규모 데이터를 다룬다.** 채팅 메시지로 스트리밍하기엔 너무 큰 결과(수천 개 회사)는 에이전트가 on-demand로 읽을 수 있는 공유 파일시스템에 쓰고, 모델이 사용자가 보는 데이터와 같은 페이지를 넘길 수 있는 도구를 제공한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 이로써 use case마다 고유 워크플로를 만들지 않아도 된다.

**규칙 4 — 생성-후-교체가 아니라 협업 가능한 캔버스.** Moda는 AI가 정적 산출물을 던지고 끝내는 대신, 완전 편집 가능한 2D 벡터 캔버스 위에서 직접 작업한다. 모든 요소는 즉시 선택·이동·리사이즈·스타일링 가능하다. 관계가 "accept or reject"에서 "genuine collaboration"으로 바뀐다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

두 번째 멘탈 모델은 **평가 인터페이스**다. 프로덕션 에이전트 트레이스는 수백 턴에 달해 사람이 일일이 읽기 어렵다. 그래서 "트레이스를 읽고 실패를 짚어주는" 보조 표면이 필요하다. Polly는 300-step 트레이스를 읽고 실패 지점을 짚는 AI 어시스턴트로 보고되며, 트레이스 외에 실험·데이터셋·평가자 페이지까지 따라다니며 맥락을 유지한다 [src: polly-langsmith-ga]. Insights Agent는 한 발 더 나가, 누적된 트레이스를 클러스터링해 사용자 행동 카테고리를 자동 생성함으로써 "무엇을 만들어야 하는가"를 데이터로 알려준다 [src: credit-genie-insights-agent-financial-assistant].

핵심은 두 표면이 **같은 트레이스를 공유**한다는 점이다. UX 표면이 만든 대화·아티팩트가 그대로 평가 표면의 입력이 되고, 평가 표면이 발견한 갭이 다시 UX 기능으로 닫힌다. 이것이 자기개선 루프의 골격이다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph UX["에이전트 UX 표면 (사용자)"]
    U[사용자]
    CH[채팅/사이드바]
    CV[공유 캔버스 / inline artifact]
  end
  subgraph RT["에이전트 런타임 (Deep Agents harness)"]
    TR[triage: 빠른/저렴 모델]
    ML[main loop: 프런티어 모델]
    FS[(공유 파일시스템 / shared state)]
    TL[도구: 데이터 조회 + 페이징]
  end
  subgraph OBS["평가 · 디버깅 표면 (개발자)"]
    TRACE[(트레이스 저장)]
    POLLY[Polly: 트레이스 독해 · 액션]
    INS[Insights Agent: 클러스터링]
    ENG[Engine: 실패모드 군집 · 개선제안]
  end

  U --> CH --> TR --> ML
  ML <--> FS
  ML <--> TL
  ML --> CV --> U
  FS --> CV
  ML -.모든 턴 기록.-> TRACE
  TRACE --> POLLY --> DEV[개발자]
  TRACE --> INS --> PROD[제품팀]
  TRACE --> ENG --> DEV
  DEV -.프롬프트/도구/스킬 수정.-> RT
  PROD -.신규 capability 요구.-> RT
```

ascii 요약(루프의 본질):

```
[사용자 행동] -> [트레이스] -> [클러스터/요약] -> [갭 발견] -> [도구/UX 추가] -> [사용자 행동]
        ^                                                                     |
        +---------------------- 단일 진실원(트레이스) ------------------------+
```

이 다이어그램에서 화살표 `ML -.모든 턴 기록.-> TRACE`가 단일 진실원이다. UX가 본 것과 평가 표면이 읽는 것이 분기되지 않아야 self-improving loop가 닫힌다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

## 코드 워크스루 (annotated)

아래는 **개념 예시**다. Deep Agents/LangSmith의 정확한 클래스·파라미터 시그니처는 공식 docs 캐싱이 필요한 discovery-only 항목이며, 여기서는 사례가 서술한 패턴을 의사코드로 재구성한다.

먼저 "사용자가 보는 것 = 모델이 발견 가능한 것" 규칙을, 큰 결과를 공유 파일시스템에 쓰고 모델이 페이징하는 형태로 표현한다. 이 패턴(shared filesystem + paging tools)은 Scout가 수천 개 회사 검색을 채팅 한계를 넘어 다루는 방식으로 보고되었다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

```python
# 개념 의사코드 (정확한 API는 discovery-only)
def search_companies(query, shared_fs):
    rows = data_layer.search(query)          # 수천 행 — 채팅으로 못 보냄
    handle = shared_fs.write("results/last_search", rows)
    frontend.render_rows_as_they_arrive(handle)   # 사용자 화면
    return {"handle": handle, "count": len(rows)}  # 모델에는 핸들만

def read_results_page(handle, offset, limit, shared_fs):
    # 모델이 "왜 상위 3개?" 후속질문 시, 사용자가 본 그 데이터를 다시 읽음
    return shared_fs.read(handle, offset, limit)
```

핵심은 검색 도구가 전체 행을 컨텍스트에 붓지 않고 **핸들**만 돌려주며, 사용자 화면과 모델이 같은 핸들을 가리킨다는 점이다. 덕분에 후속 질문에서도 모델이 동일 결과 집합을 재방문할 수 있다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

다음은 Moda의 **triage → skills → main loop**와 동적 도구 로딩이다. 빠르고 저렴한 모델로 출력 포맷을 분류하고 관련 스킬(마크다운 설계 가이드)을 human message로 주입하며, 프롬프트 캐싱 breakpoint를 시스템 프롬프트 뒤와 스킬 블록 뒤에 둔다고 보고되었다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

```python
# 개념 의사코드
def handle_request(req):
    fmt = triage_cheap_model.classify(req)        # slide/pdf/logo... (Haiku급)
    skills = load_skills_for(fmt)                  # 마크다운 best-practice 문서
    msgs = [system_prompt]                         # <- caching breakpoint
    msgs += [as_human_message(skills)]             # <- caching breakpoint
    # main loop: 12~15 core tools만 상주
    return main_agent.run(req, messages=msgs, tools=CORE_TOOLS)

def maybe_activate(tool_name, agent):
    # ~30개 추가 도구는 필요 시에만; 로딩하면 캐시가 깨짐(50~300 토큰/도구)
    if agent.recognizes_need(tool_name):
        agent.request_tool_activation(tool_name)
```

여기서 캐싱 breakpoint의 의도는 시스템 프롬프트를 고정·항상-캐시 상태로 두면서 요청별 동적 컨텍스트를 주입하는 것이다. 도구를 상시 12~15개로 제한하는 이유는 대부분의 요청이 추가 도구를 필요로 하지 않기 때문이라고 보고된다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 캐싱/스트리밍의 정본 설명은 각각 CH-11, CH-12를 참조하고, Skills 정본은 CH-82를 참조한다 — 여기서는 UX/eval 맥락의 사례 증거로만 다룬다.

마지막으로 **평가 루프**의 운영 형태다. Insights Agent를 V1(미리 정의한 4개 카테고리)과 V2(카테고리 미지정·자동생성) 두 구성으로 돌리고, thinking 모델과 summarization 모델을 분리해 트레이스를 클러스터링한다고 보고되었다 [src: credit-genie-insights-agent-financial-assistant].

```python
# 개념 의사코드 — 주간 스케줄로 실행되는 분석 잡
def weekly_insights(traces):
    v1 = insights_agent.run(traces, categories=PREDEFINED_4)   # 가설 검증
    v2 = insights_agent.run(traces, categories=None)           # 자동 발견
    return diff(v1, v2)   # 예상한 것 vs 떠오른 것
```

V1은 가설을 검증하고 V2는 미처 예상 못 한 행동을 드러낸다. Credit Genie는 이 차이에서 "고객지원성 질문"과 "상환일 변경 요청"이라는 갭을 발견했다고 보고했다 [src: credit-genie-insights-agent-financial-assistant]. eval 메커니즘 정본은 Part 8이며, 본 챕터의 수치는 모두 보고된 결과다.

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When |
| --- | --- | --- |
| inline artifact를 일급 프리미티브로 (Scout 시각화) | 모델이 만든 산출물을 사용자·모델이 같은 대화에서 공유해야 하고, 후속질문이 잦을 때 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] | 산출물이 일회성·읽기전용이고 후속 대화 맥락이 필요 없을 때 |
| 공유 파일시스템 + 페이징 도구 (대규모 결과) | 결과가 채팅 한계를 초과하고, "왜 이게 상위?" 류 질문에 모델이 답해야 할 때 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] | 결과가 작아 메시지에 그대로 담기고 재방문이 없을 때 |
| 편집 가능한 캔버스 협업 (Moda) | 사용자가 산출물을 직접 다듬고 통제권을 쥐어야 하는 창작/디자인 도메인 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] | 정답이 하나뿐인 트랜잭션(예: 단순 조회 응답) |
| triage → skills 사전로딩 (Moda) | 요청 유형이 분류 가능하고, 유형별 best-practice 문서가 다를 때 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] | 요청이 균질해 동적 스킬 주입이 캐시 이점만 깨뜨릴 때 |
| 동적 도구 활성화 (RequestToolActivation 류) | 대부분 요청은 코어 도구로 충분하고 특수 도구는 가끔만 필요할 때 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] | 거의 모든 요청이 특수 도구를 써서 상시 로딩이 더 싼 경우 |
| Insights Agent 주간 클러스터링 | 출시 후 "실제 사용 행동"을 모르고, 갭을 데이터로 찾아야 할 때 [src: credit-genie-insights-agent-financial-assistant] | 트래픽이 너무 적어 클러스터가 노이즈일 때 |
| Polly로 트레이스 독해·액션 | 트레이스가 수백 step이라 사람이 스캔하기 버겁고, 페이지를 넘나드는 디버깅일 때 [src: polly-langsmith-ga] | 트레이스가 짧고 단일 페이지에서 끝나는 단순 버그 |
| LangSmith Engine 실패모드 군집·제안 | 트레이스가 수십~수백 턴이라 패턴 식별이 지루하고, eval 제안까지 자동화하고 싶을 때 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] | 실패 패턴이 명백하고 수동 분류가 더 빠른 초기 단계 |

## Failure Modes & Troubleshooting

**FM1 — 사이드 패널 단절(모델이 사용자 화면을 못 봄).** Scout 초기 설계처럼 검색을 쏘고 결과를 사이드 패널에 렌더한 뒤 "넘어가면", 사용자가 "왜 저 셋이 위인가?"를 물을 때 모델이 결과 집합을 본 적이 없어 답하지 못한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 처방: 사용자가 보는 모든 것을 공유 상태에 두고 모델이 on-demand로 읽게 한다.

**FM2 — 렌더 불가 산출물(SVG dead-end).** 사용자가 마켓맵을 요청하자 Scout가 프런트엔드가 직접 렌더 못 하는 SVG를 반환한 사례가 있다. 팀은 이를 실패로 두지 않고 의도된 기능(inline 렌더)으로 전환했다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 처방: 모델의 자연스러운 구조적 출력을 거부하지 말고, 렌더 계약을 맞춰 일급 프리미티브로 승격.

**FM3 — 좌표 기반 표현으로 인한 품질 저하.** PowerPoint XML식 절대 XY 좌표는 LLM이 추론하기 나쁘다고 보고된다. Moda는 raw scene graph 대신 더 컴팩트한 컨텍스트 표현 레이어(custom DSL)로 토큰 비용을 줄이고 출력 품질을 올렸다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 처방: 모델이 추론 가능한 layout abstraction을 주라.

**FM4 — 캐시 깨짐(동적 도구/스킬 로딩).** 새 도구 로딩은 prefix에 50~300 토큰을 더하고 prompt caching을 깬다. 무분별한 도구 상주는 비용을 키운다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 처방: 코어 도구를 12~15개로 제한하고 특수 도구는 on-demand 활성화, breakpoint 위치를 트레이스의 cache hit 분석으로 검증.

**FM5 — 컨텍스트 폭발(대형 캔버스/긴 스레드).** 20-슬라이드 덱처럼 큰 프로젝트에 전체 상태를 매번 부으면 토큰이 폭발한다. Moda는 고수준 요약을 주고 세부는 도구로 끌어오게 했다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 메모리 정책 정본은 Part 5, deepagents 내부 압축은 CH-22 참조.

**FM6 — 트레이스 가독성 한계.** Deep Agents 트레이스는 수십~수백 턴이라 패턴 식별이 지루하다. 처방: Engine으로 실패모드를 군집화하고 eval/코드 변경을 제안받아 수동 디깅 시간을 줄인다(보고: 시간 단위 절감) [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 보조로 Polly에게 스레드 단위 질문("사용자가 답답해했나?", "문제가 해결됐나?")으로 감정·결과를 빠르게 파악 [src: polly-langsmith-ga].

**FM7 — 잘못된 표면으로 사용자가 새는 경우.** Credit Genie는 별도 지원 챗봇이 있었음에도 AskGenie로 고객지원 질문이 36% 들어오는 것을 Insights Agent로 발견하고, 재라우팅 대신 in-chat 팝업으로 흐름을 유지했다 [src: credit-genie-insights-agent-financial-assistant]. 처방: 사용처를 강제하지 말고 실제 행동을 관측해 표면을 그쪽으로 옮긴다.

**트러블슈팅 주의:** 본 챕터 수치(4x 리텐션, 10x 세션, 36% 등)는 모두 벤더가 보고한 결과이며 일반화 보장이 아니다. 자기 시스템에서는 자신의 트레이스로 재측정해야 한다.

## Worked Example

가상의 자영업 운영 보조 에이전트(채팅으로 매출/재고를 묻는 도구)를 출시했다고 하자. 사례 패턴을 따라 UX와 eval 표면을 함께 설계한다.

1. **단일 진실원 고정.** 모든 턴(도구 호출·아티팩트 포함)을 트레이스로 기록한다. UX가 렌더한 매출 차트를 inline artifact로 두어, 사용자가 "왜 화요일이 낮아?"라고 물으면 모델이 같은 데이터를 읽고 답하게 한다. 이는 "사용자가 보는 것 = 모델이 발견 가능"을 구현한 것이다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

2. **대규모 결과는 공유 상태로.** "지난 3개월 모든 거래"처럼 큰 결과는 채팅에 붓지 않고 공유 파일시스템에 쓰고 페이징 도구로 모델이 재방문하게 한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

3. **triage로 비용 통제.** 빠른 모델로 "조회/리포트/액션"을 분류하고 유형별 스킬(리포트 포맷 가이드)을 주입, 캐싱 breakpoint를 시스템 프롬프트·스킬 뒤에 둔다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

4. **출시 후 Insights로 갭 탐색.** 주간으로 V1(예상 카테고리)·V2(자동생성)를 돌려 차이를 본다. 만약 V2가 "환불/교환 문의"를 예상 밖 큰 클러스터로 띄우면, Credit Genie가 상환일 변경 도구를 추가했듯 해당 도구를 채팅에 in-chat으로 붙인다 [src: credit-genie-insights-agent-financial-assistant].

5. **디버깅은 Polly로.** 특정 사용자가 이탈한 긴 스레드를 Polly에게 "문제가 해결됐나?"로 물어 감정·결과를 요약받고, 실패 run을 데이터셋으로 만들어 평가자를 작성·개선한다 [src: polly-langsmith-ga].

6. **루프를 닫는다.** Engine이 군집한 실패모드와 제안을 받아 도구/프롬프트를 수정하고, 변경→실행→트레이스 회수→재변경의 loose self-improving loop를 돈다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 결과 지표는 자신의 트레이스로 재측정한다(벤더 수치는 참고용).

이 흐름의 교훈: 제품팀은 "사용자가 어떻게 쓸지 예상해 만드는" 모드에서 "사용자가 원하는 대로 쓰게 두고 관측하는" 모드로 옮겨가며, 매일 emergent use case를 발견한다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. 단, eval 도입은 점진적이어도 된다 — Moda는 아직 정식 eval은 로드맵이고 당분간 트레이스 자체를 1차 피드백 루프로 쓴다고 보고했다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

## 근거 (Sources)
- [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]
- [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]
- [src: credit-genie-insights-agent-financial-assistant]
- [src: polly-langsmith-ga]
