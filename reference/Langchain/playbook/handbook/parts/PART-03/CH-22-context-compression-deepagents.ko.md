```json
{
  "id": "HB-22-context-compression-deepagents",
  "title": "Context Compression: offloading 2종 + summarization + 회복가능성 eval",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-03",
  "chapter": "CH-22",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/context-management-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/context-management-for-deepagents",
      "title": "context-management-for-deepagents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Context Compression: offloading 2종 + summarization + 회복가능성 eval

장기 실행(long-running) 에이전트는 한 task를 수행하는 동안 도구 결과, 파일 내용, 중간 추론을 누적하며 working memory가 모델의 context window를 넘어선다. 이 챕터는 deepagents 하네스가 채택한 **context compression** 패턴 — 즉 working memory의 정보량을 줄이되 task 완수에 필요한 디테일은 보존하는 기법 — 을 다룬다. 핵심은 세 가지 메커니즘(도구 결과 offloading, 도구 입력 offloading, summarization)이 서로 다른 빈도(frequency)로 작동하며, 그 안전성을 **회복가능성(recoverability) eval**로 검증한다는 구조다 [src: context-management-for-deepagents]. 본 챕터는 deepagents harness 내부의 압축 메커니즘에 한정한다. 메모리 정책 일반론은 Part 5, durable execution/checkpoint는 CH-11, eval 메커니즘 정본은 Part 8을 참조하라.

## 핵심 개념 (Mental Model)

Context compression의 출발점은 두 가지 제약이다. 첫째, LLM의 context window는 유한하다. 둘째, window 안에 넣을 수 있더라도 정보를 과도하게 채우면 **context rot** — 관련 신호가 노이즈에 묻혀 성능이 떨어지는 현상 — 이 발생한다. 따라서 압축의 목표는 "넣을 수 있느냐"가 아니라 "task에 유의미한 디테일만 남기느냐"다 [src: context-management-for-deepagents].

deepagents의 설계 철학은 **filesystem을 1차 저장소로, context window를 작업대(working set)로** 분리하는 것이다. filesystem abstraction은 list/read/write에 더해 search·pattern matching·file execution을 제공하므로, 에이전트는 context에서 밀려난 내용을 필요할 때 다시 끌어올 수 있다 [src: context-management-for-deepagents]. 이 "offload now, retrieve later" 구조가 압축을 안전하게 만드는 전제다. (filesystem/VFS의 일반 메커니즘은 Part 3 내 별도 챕터 참조.)

세 메커니즘은 **트리거 빈도가 다르다**는 점이 멘탈 모델의 핵심이다 [src: context-management-for-deepagents]:

1. **도구 결과 offloading** — 큰 tool response가 *발생할 때마다* 즉시. 가장 잦다.
2. **도구 입력 offloading** — context가 임계값을 넘을 때. 중간 빈도.
3. **Summarization** — 임계값을 넘었고 *더 이상 offload할 것이 없을 때*의 최후 수단. 가장 드물다.

빈도 순서는 곧 **비용·위험 순서**다. offloading은 이미 디스크에 있거나 곧 디스크로 가는 내용을 포인터로 대체하는 비손실(lossless)에 가까운 연산이지만, summarization은 LLM이 대화를 다시 쓰는 손실(lossy) 연산이라 goal drift 같은 미묘한 실패를 부른다. 그래서 summarization은 offloading이 더 짜낼 공간이 없을 때만 발동한다 [src: context-management-for-deepagents].

임계값 자체는 모델의 context window 크기에 대한 **fraction**으로 표현된다. deepagents는 LangChain model profiles를 통해 주어진 모델의 token threshold를 얻는다고 보고한다 [src: context-management-for-deepagents]. (정확한 profile API 시그니처/필드는 공식 docs 캐싱 필요 — discovery-only.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    A[Agent turn] --> B{tool result > 20k tokens?}
    B -- yes --> C[offload result to filesystem<br/>replace with path + first 10 lines preview]
    B -- no --> D[keep result in context]
    C --> E{context > threshold fraction?}
    D --> E
    E -- no --> A
    E -- yes --> F{offloadable tool inputs exist?<br/>old write/edit args}
    F -- yes --> G[truncate old tool-call args<br/>replace with pointer to file on disk]
    G --> E
    F -- no --> H[Summarization step]
    H --> H1[in-context summary:<br/>intent + artifacts + next steps]
    H --> H2[filesystem preservation:<br/>full original messages as canonical record]
    H1 --> A
    H2 -.recover via read_file/search.-> A
```

위 흐름에서 핵심은 두 개의 게이트다. 첫 게이트(`> 20k tokens`)는 결과 단위로, 매 도구 호출마다 평가된다. 둘째 게이트(`threshold fraction`)는 세션 전역 context 크기로, offloading→offloading→summarization의 **폭포(cascade)** 순서를 강제한다 [src: context-management-for-deepagents].

```
[context window]            [filesystem (canonical store)]
 ┌──────────────────┐        ┌────────────────────────────┐
 │ system / intent  │        │ /offloads/tool_result_017  │  ← 큰 결과 원본
 │ recent messages  │◀──────▶│ /offloads/file_x.md        │  ← write/edit 원본
 │ tool result PREVIEW│ read  │ /offloads/messages_pre_sum │  ← summarize 전 전체 대화
 │ [SUMMARY block]  │        └────────────────────────────┘
 └──────────────────┘         search / read_file 로 회복
```

## 코드 워크스루 (annotated)

아래는 패턴을 설명하기 위한 **개념적 의사코드**다. deepagents의 실제 클래스/함수 시그니처가 아니며, 정확한 API는 공식 docs 캐싱이 필요하다(discovery-only). 임계값 숫자(20,000 tokens, 85%)와 summary 필드(session intent, artifacts, next steps)만이 소스에서 끌어온 load-bearing 값이다.

```python
TOOL_RESULT_TOKEN_LIMIT = 20_000     # 결과 offload 트리거
CONTEXT_THRESHOLD_FRACTION = 0.85    # 입력 offload / summarize 트리거 (default)

def after_tool_result(result, fs):
    # 게이트 1: 결과가 너무 크면 발생 즉시 offload
    if token_count(result) > TOOL_RESULT_TOKEN_LIMIT:
        path = fs.write(result)
        preview = first_lines(result, n=10)
        return file_pointer(path, preview)   # context에는 경로 + 미리보기만
    return result

def maybe_compress(state, model, fs):
    limit = model_profile(model).context_window
    # 게이트 2: 세션 전역 크기가 임계 fraction을 넘었는가
    if context_size(state) <= CONTEXT_THRESHOLD_FRACTION * limit:
        return state
    # 우선순위 1: write/edit 입력 인자 offload (이미 디스크에 있으니 중복)
    if has_offloadable_tool_inputs(state):
        return truncate_old_tool_calls(state, fs)   # 인자를 디스크 포인터로 대체
    # 우선순위 2: 더 짜낼 게 없으면 summarization
    return summarize(state, fs)

def summarize(state, fs):
    fs.write(serialize(state.messages))          # (b) 원본 전체를 canonical record로 보존
    summary = llm_summary(state.messages,        # (a) 구조화 요약 생성
                          fields=["session_intent", "artifacts", "next_steps"])
    return replace_history_with(state, summary)  # working memory를 요약으로 교체
```

`after_tool_result`는 결과가 발생하는 즉시 평가된다 — 20k 토큰을 넘으면 결과를 filesystem에 쓰고 context에는 파일 경로 참조 + 첫 10줄 미리보기만 남긴다. 에이전트는 이후 필요하면 그 내용을 re-read/search한다 [src: context-management-for-deepagents].

`maybe_compress`는 매 턴 세션 context를 점검한다. 임계값(default 85%)을 넘으면 먼저 write/edit 도구 호출의 **오래된 입력 인자**를 잘라낸다. 파일 본문은 이미 filesystem에 persist되어 있어 대화 기록 속 사본이 중복이기 때문이다 — 그래서 포인터로 대체해도 손실이 거의 없다 [src: context-management-for-deepagents].

`summarize`의 dual approach가 회복가능성의 핵심이다. (a) in-context summary는 session intent·artifacts·next steps를 담은 구조화 요약으로 working memory의 full history를 대체하고, (b) filesystem preservation은 원본 메시지 전체를 canonical record로 디스크에 남긴다. 그래야 요약으로 사라진 디테일을 나중에 `read_file`/search로 회복할 수 있다 [src: context-management-for-deepagents]. 참고로 summarization prompt에 session intent와 next steps 전용 필드를 추가하는 단순한 변경이 성능을 개선했다고 보고된다(reported) [src: context-management-for-deepagents].

## 결정 표 · Use-When / Avoid-When

| 메커니즘 | Use-When | Avoid-When | 위험도 |
|---|---|---|---|
| 도구 결과 offloading | 큰 파일 읽기·API 응답 등 단일 tool result가 클 때(>20k tok) | 결과가 작아 포인터 오버헤드가 더 클 때 | 낮음 (lossless에 가까움) |
| 도구 입력 offloading | write/edit 인자가 대화에 중복 누적, context가 임계 근접 | 파일이 디스크에 persist되지 않아 인자가 유일 사본일 때 | 낮음~중 (중복 제거) |
| Summarization | offloading으로 더 못 짜내고 임계 초과 | 아직 offload 여지가 있을 때 (먼저 offload) | 높음 (lossy, goal drift) |
| 공격적 임계(10~25%) | **eval/디버깅**: 압축 이벤트를 인위적으로 늘려 신호 증폭 | **프로덕션**: 잦은 압축은 전반 성능을 떨어뜨릴 수 있음 | 상황 의존 |

소스는 두 정책을 명확히 구분한다. 프로덕션 default는 85% 임계지만, 개별 feature의 신호를 키워 비교·디버깅하려면 10~25%로 **인위적으로 더 자주** 압축을 발동시키라고 권한다 [src: context-management-for-deepagents]. 이 둘을 섞으면 안 된다 — 공격적 임계는 측정용이지 서비스용이 아니다.

## Failure Modes & Troubleshooting

소스가 명시하는 가장 음험한 실패는 **goal drift**다. summarization이 에이전트 state는 보존하되 trajectory(원래 의도로의 진행 방향)를 잃는 경우다. 증상: 요약 직후 턴에서 에이전트가 (1) 갑자기 clarification을 묻거나, (2) task를 잘못 "완료"로 선언한다. 더 미묘한 이탈은 단일 트레이스로 귀인하기 어려우므로, 샘플 데이터셋에서 **summarization을 자주 강제**해 표면화시키는 것이 진단법이다 [src: context-management-for-deepagents].

두 번째 실패는 **회복 불가(unrecoverable compression)**다. 압축은 "중요한 정보가 여전히 접근 가능"할 때만 유용하다. 요약으로 빠진 핵심 fact를 나중에 filesystem search로 못 찾으면 task가 막힌다. 진단법: needle-in-the-haystack eval — 대화 초반에 fact를 심고, summarization을 강제하고, 그 fact가 active context에 없는 상태에서 회복을 요구한다 [src: context-management-for-deepagents].

세 번째는 **신호 희석**이다. terminal-bench 같은 실세계 벤치마크는 압축을 산발적으로만 발동시켜 개별 메커니즘의 영향을 분리하기 어렵다. 해법은 임계를 낮춰 이벤트를 늘리고, 구성(configuration) 간 비교가 가능하게 만드는 것이다 [src: context-management-for-deepagents].

운영 체크리스트: (1) summarization 직후 턴을 우선 의심하라 — 대부분의 회귀가 여기서 발생한다. (2) "더 offload할 게 없다"는 판정이 맞는지 확인하라 — write/edit 인자가 디스크에 persist 안 됐다면 잘못 잘릴 수 있다. (3) 포인터로 대체된 내용을 에이전트가 실제로 `read_file`로 회수하는지 트레이스로 검증하라 [src: context-management-for-deepagents].

## Worked Example

시나리오: 자영업 운영 에이전트가 "지난 분기 매출 로그를 분석해 환불 이상치를 찾고 보고서를 써라"는 task를 받는다.

1. **결과 offloading.** 에이전트가 `read_file("sales_q1.csv")`를 호출하니 결과가 60k 토큰. 20k를 넘으므로 즉시 filesystem에 쓰고, context에는 `/offloads/sales_q1_result` 경로 + 첫 10줄 미리보기만 남는다. 에이전트는 미리보기로 스키마를 파악하고 필요한 행만 search로 회수한다 [src: context-management-for-deepagents].

2. **입력 offloading.** 에이전트가 중간 분석 노트를 `analysis.md`에 여러 번 write/edit한다. 세션 context가 85%에 근접하자, 오래된 write 인자(파일 전체 본문 사본)들이 디스크 포인터로 truncate된다. 본문은 이미 `analysis.md`에 있으니 손실 없다 [src: context-management-for-deepagents].

3. **Summarization.** 분석이 길어져 offload 여지가 고갈된 채 임계를 또 넘는다. summarize가 발동: in-context에는 "intent=환불 이상치 보고서, artifacts=analysis.md, next_steps=상위 5건 작성"이라는 구조화 요약이 history를 대체하고, 원본 전체 대화는 canonical record로 디스크에 보존된다 [src: context-management-for-deepagents].

4. **회복.** 보고서 작성 단계에서 에이전트는 요약에 없는 초반 디테일("3월 12일 환불 정책 변경")이 필요하다. 이 fact는 active context에 없으므로 filesystem search/`read_file`로 canonical record에서 회수해 보고서를 완성한다 — 정확히 needle-in-the-haystack eval이 보장하려는 동작이다 [src: context-management-for-deepagents].

5. **검증.** 이 task를 회귀 테스트로 만들 때는 임계를 25%로 낮춰 summarization을 mid-task에 강제하고, (a) 에이전트가 보고서 목표를 유지하는지(goal 유지), (b) 환불 정책 변경 fact를 회복하는지(needle 회복)를 둘 다 단언한다. 이런 targeted eval은 full benchmark를 대체하지 않지만 iteration 시간을 줄이고 실패를 특정 압축 메커니즘에 귀인시킨다 [src: context-management-for-deepagents]. (eval 메커니즘 정본은 Part 8 참조.)

## 근거 (Sources)
- [src: context-management-for-deepagents]
