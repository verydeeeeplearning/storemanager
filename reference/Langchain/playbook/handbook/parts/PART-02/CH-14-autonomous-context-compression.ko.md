```json
{
  "id": "HB-14-autonomous-context-compression",
  "title": "Autonomous Context Compression(self-compaction 도구)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-02",
  "chapter": "CH-14",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/autonomous-context-compression/article.md",
      "url": "https://www.langchain.com/blog/autonomous-context-compression",
      "title": "autonomous-context-compression",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Autonomous Context Compression(self-compaction 도구)

장기 실행(long-running) 에이전트는 유한한 context window라는 물리적 제약과 끊임없이 싸운다. 전통적 하네스는 이 문제를 "토큰이 일정 임계치에 도달하면 자동으로 압축한다"는 고정 규칙으로 풀어 왔다. 이 챕터는 그 규칙을 모델 자신에게 넘기는 방향 전환 — 즉 에이전트가 **스스로 적절한 시점에** context compaction을 호출하도록 도구(tool)를 노출하는 self-compaction 패턴을 다룬다. 핵심 통찰은 "압축할 좋은 때와 나쁜 때가 따로 있고, 그 판단은 토큰 카운터보다 추론 모델이 더 잘한다"는 것이다 [src: autonomous-context-compression].

## 핵심 개념 (Mental Model)

Context compression은 에이전트의 working memory에서 정보량을 줄이는 동작이다. 오래된 메시지를 작업 진행 상황의 요약(summary)이나 압축된 표현으로 대체하되, 현재 과제에 유의미한 부분은 보존한다. 이 동작의 목적은 두 가지다. (1) 유한한 context window를 수용하기 위해, (2) 긴 컨텍스트가 누적되며 모델의 주의가 흐려지는 context rot를 줄이기 위해 [src: autonomous-context-compression].

기존 하네스는 이 압축을 **고정 토큰 임계치**로 통제한다. deepagents의 경우 model profile을 사용해 해당 모델 context limit의 85% 지점에서 압축을 트리거한다(이 85%라는 값은 보고된 기본값이며, 정확한 프로파일 설정은 공식 docs 캐싱 필요 — discovery-only) [src: autonomous-context-compression]. 문제는 이 임계치 기반 접근이 시점을 고려하지 못한다는 데 있다. 복잡한 refactor 한가운데서 압축이 터지면 진행 중인 사고의 흐름이 끊기고, 반대로 새 과제를 시작하는 깨끗한 경계에서는 이전 컨텍스트가 무관해지므로 압축이 오히려 이득이다 [src: autonomous-context-compression].

많은 인터랙티브 코딩 도구가 `/compact` 같은 수동 명령으로 사용자가 적절한 때에 압축을 트리거하게 한다. self-compaction은 여기서 한 발 더 나아가, **그 트리거 권한 자체를 에이전트에게 도구로 노출**한다. 사용자가 유한한 context window의 존재를 의식하거나 특정 명령을 외우지 않아도, 에이전트가 기회주의적(opportunistic)으로 압축한다 [src: autonomous-context-compression].

이 설계의 철학적 근거는 the bitter lesson이다. 하네스는 가능한 한 "비켜서서(get out of the way)" 기반 추론 모델의 개선을 활용해야 한다는 입장이다. 손으로 튜닝한 경직된 규칙보다, 모델에게 자신의 working memory에 대한 통제권을 더 주는 방향이 옳다는 베팅이다 [src: autonomous-context-compression].

durable execution과 checkpoint의 정본 메커니즘은 CH-11, streaming/DeltaChannel은 CH-12를 참조하라. 메모리 정책 전반은 Part 5, 그리고 deepagents 하네스 내부의 요약 메커니즘은 CH-22가 정본이다. 이 챕터는 그중 "모델이 압축 시점을 스스로 결정하는 도구"라는 좁은 측면만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

self-compaction은 별도 middleware로 구현되어 압축 도구를 에이전트 도구 목록에 추가한다. 도구가 호출되면 기존 summarization middleware와 동일하게 최근 메시지를 보존하고 그 앞을 요약한다 [src: autonomous-context-compression].

```mermaid
flowchart TD
    U[User turn] --> A[Agent reasoning loop]
    A -->|판단: 지금이 압축할 때인가?| D{compaction tool 호출?}
    D -->|No| A
    D -->|Yes| M[summarization tool middleware]
    M --> S[최근 ~10% 메시지 보존<br/>그 이전은 summary로 대체]
    S --> V[(Virtual Filesystem<br/>전체 conversation history 보존)]
    M --> A2[압축된 context로 루프 재개]
    A2 --> A
    V -.->|post-summarization recovery| A2
```

위 흐름에서 핵심은 두 가지 보존 장치다. (1) 압축 도구 호출과 그에 대한 응답을 포함한 최근 메시지(가용 context의 약 10%)는 recent context에 그대로 남는다. (2) Deep Agents는 모든 conversation history를 virtual filesystem에 보존하므로, 요약 이후에도 컨텍스트 복구가 가능하다 [src: autonomous-context-compression].

```ascii
 BEFORE compaction                AFTER compaction
 ┌────────────────────┐           ┌────────────────────┐
 │ msg 1 (old)        │           │ [SUMMARY of 1..N-k] │  ← 요약 1건
 │ msg 2 (old)        │   ===>    ├────────────────────┤
 │ ...                │           │ msg N-k+1 (recent) │
 │ msg N-k            │           │ ...                │  ← 약 10% 보존
 │ msg N-k+1 (recent) │           │ tool call: compact │
 │ ... msg N          │           │ tool response      │
 └────────────────────┘           └────────────────────┘
   전체 history는 VFS에 그대로 남아 복구 가능
```

## 코드 워크스루 (annotated)

self-compaction 도구는 별도 middleware로 구현되어 있어, `create_deep_agent`의 middleware 목록에 추가하기만 하면 활성화된다 [src: autonomous-context-compression]. 아래는 블로그가 제시한 활성화 예시다. 정확한 import 경로·클래스·시그니처는 공식 docs 캐싱이 필요(discovery-only)하며, 여기서는 패턴을 보여주는 용도다.

```python
from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from deepagents.middleware.summarization import (
    create_summarization_tool_middleware,
)

backend = StateBackend  # 기본 backend를 쓰는 경우
model = "openai:gpt-5.4"

agent = create_deep_agent(
    model=model,
    middleware=[
        create_summarization_tool_middleware(model, backend),
    ],
)
```

이 코드의 의미를 짚으면 다음과 같다. middleware 한 줄을 추가하는 것이 곧 "에이전트에게 압축 도구 하나를 더 쥐여주는" 일이다. 도구가 노출되면 모델은 자신의 system prompt에 담긴 가이던스를 근거로 매 추론 스텝에서 "지금 압축할 때인가"를 판단할 수 있게 된다. 도구가 실제 호출하는 압축 로직은 기존 summarization middleware와 동일하게 파라미터화되어, 최근 메시지(가용 context의 약 10%)를 보존하고 그 앞을 요약으로 대체한다 [src: autonomous-context-compression].

SDK에서는 이 도구가 **opt-in**이다. 반면 Deep Agents CLI에서는 기본 활성화되어 있어, 사용자가 컨텍스트를 정리하거나 새 과제로 넘어갈 준비가 되면 단순히 `/compact`를 호출하면 된다 [src: autonomous-context-compression]. 모델에게 압축 시점 판단을 안내하는 문구는 도구의 system prompt에 들어 있으며, 그 구체적 가이던스 텍스트는 deepagents 저장소의 summarization 모듈에 담겨 있다고 보고된다 — 정확한 프롬프트 내용은 공식 소스 확인이 필요하다(discovery-only) [src: autonomous-context-compression].

middleware 합성·VFS backend의 런타임 메커니즘 자체는 Part 3(deep agents 런타임)와 CH-22(하네스 내부 압축)를 정본으로 참조하라.

## 결정 표 · Use-When / Avoid-When

블로그가 제시한 "압축이 정당화되는 상황"을 결정 표로 정리한다. 모든 판단 행은 [src: autonomous-context-compression]에서 도출했다.

| 상황 분류 | 구체 트리거 | 압축? |
|-----------|-------------|-------|
| 깨끗한 과제 경계 | 사용자가 새 과제로 이동을 신호 / deliverable 완료를 사용자가 확인 | Use |
| 큰 컨텍스트에서 결과 추출 후 | 리서치처럼 많은 컨텍스트를 소비해 사실·결론·요약을 얻은 직후 | Use |
| 큰 새 컨텍스트 소비 직전 | 긴 draft 생성 직전 / 대량의 새 컨텍스트 읽기 직전 | Use |
| 복잡한 다단계 프로세스 진입 직전 | 긴 refactor·migration·multi-file edit·incident response 시작 전 / 계획 수립 후 실행 단계 시작 전 | Use |
| 이전 컨텍스트를 무효화하는 결정 | 기존 컨텍스트를 무효화하는 새 요구사항 등장 / tangent·dead-end가 많아 요약으로 축약 가능 | Use |
| 복잡한 refactor 한가운데 | 진행 중인 사고 흐름이 끊길 위험 | Avoid |
| 압축할 명확한 이유가 없을 때 | 보존 성향(conservative)이 안전 | Avoid |

**Use-When (self-compaction 도구 자체를 도입)**: 장기 실행 또는 인터랙티브 에이전트로서 사용자가 context window를 의식하지 않기를 바랄 때, 그리고 임계치 기반 자동 압축이 나쁜 시점에 터지는 문제를 겪을 때. 모델이 과제 경계와 컨텍스트 무효화를 인식할 수 있다는 관찰을 신뢰할 때 [src: autonomous-context-compression].

**Avoid-When (도구 도입을 보류)**: 압축의 부작용(잘못된 요약으로 인한 작업 방해)이 치명적이고 복구 경로가 없는 환경. 단, Deep Agents는 VFS에 전체 history를 보존해 복구를 제공하므로 이 위험을 완화한다 [src: autonomous-context-compression].

## Failure Modes & Troubleshooting

**1) 잘못된 시점의 압축(erroneous compaction).** 모델이 복잡한 refactor 한가운데서 압축을 호출하면 작업이 방해(disruptive)된다. 블로그는 이 위험 때문에 기능을 **보수적으로(conservative)** 튜닝했다고 밝힌다. 진단 시에는 압축 도구 호출 직전의 추론 스텝을 trace에서 확인하라 — 모델이 과제 경계를 잘못 인식했는지가 단서다 [src: autonomous-context-compression].

**2) 압축으로 인한 컨텍스트 유실.** 요약이 과제에 필요한 정보를 떨어뜨릴 수 있다. 완화책은 virtual filesystem에 보존된 전체 conversation history에서 post-summarization 복구를 수행하는 것이다 [src: autonomous-context-compression]. 즉 요약은 working memory의 비용 절감일 뿐, 원본의 영구 삭제가 아니다.

**3) 과소 압축(under-compaction).** 모델이 지나치게 보수적이어서 거의 압축하지 않을 수 있다. LangChain의 테스트에서 Terminal-bench-2 실행 시 자율 압축이 **한 건도 관측되지 않았다**고 보고된다(reported). 이는 안전 측면에서는 좋지만, 임계치 도달 전 선제 압축의 이득을 못 누릴 수 있음을 뜻한다 [src: autonomous-context-compression].

**4) 검증 방법.** LangSmith trace를 활용해, 압축이 정당한 thread와 그렇지 않은 thread에 follow-up 프롬프트를 주입하는 커스텀 evaluation suite로 도구의 판단을 검증할 수 있다(reported) [src: autonomous-context-compression]. eval 메커니즘의 정본은 Part 8을 참조하라. 예시 trace로는 블로그가 LangSmith 공개 trace 링크를 제공한다 — 구체적 trace 내용은 discovery-only다.

## Worked Example

자영업 운영 OS의 리서치형 에이전트가 "지난 분기 매출 데이터를 분석해 다음 분기 발주 계획을 세워라"는 과제를 받았다고 하자. 흐름을 self-compaction 관점에서 따라가 본다.

1. **대량 컨텍스트 소비 → 결과 추출.** 에이전트가 3개월치 매출 로그·재고 기록을 읽어 들여 context를 크게 채운다. 분석 끝에 "품목 A·C는 발주 30% 증량, B는 동결"이라는 결론을 도출한다. 이 시점은 "큰 컨텍스트에서 결과를 추출한 직후"에 해당하므로 압축의 좋은 기회다 [src: autonomous-context-compression].

2. **모델의 자율 판단.** 임계치 기반 하네스라면 아직 85%에 못 미쳐 압축하지 않았을 수도 있다. 하지만 self-compaction 도구를 가진 에이전트는 "원본 로그는 더 이상 필요 없고 결론만 들고 다음 단계로 가면 된다"고 판단해 압축 도구를 호출한다 [src: autonomous-context-compression].

3. **압축 실행.** middleware가 최근 약 10% 메시지(압축 도구 호출·응답 포함)를 보존하고, 그 앞의 방대한 로그 분석 메시지를 "Q3 매출 분석 결론: A·C 증량, B 동결" 형태의 요약 한 건으로 대체한다. 원본 전체는 VFS에 남는다 [src: autonomous-context-compression].

4. **다단계 프로세스 진입 직전.** 이제 에이전트는 "발주서 작성 → 승인 요청 → outbox 발행"이라는 multi-step 실행으로 들어간다. 이는 "복잡한 다단계 프로세스 진입 직전"이자 깨끗한 단계 전환이라 압축이 또 한 번 정당화될 수 있는 지점이다 [src: autonomous-context-compression].

5. **복구가 필요할 때.** 만약 승인자가 "8월 매출 원본 수치를 다시 보자"고 요청하면, 에이전트는 요약이 떨어뜨린 세부를 VFS에 보존된 전체 history에서 복구한다 [src: autonomous-context-compression].

이 예시에서 핵심은, 압축 시점이 토큰 카운터가 아니라 **과제의 의미 구조**(결과 추출 완료, 새 단계 진입)에 의해 결정된다는 점이다. 그 결과 나중에 context window가 한계에 가까워졌을 때 급하게 압축하는 비용을 미리 줄인다 [src: autonomous-context-compression].

## 근거 (Sources)
- [src: autonomous-context-compression]
