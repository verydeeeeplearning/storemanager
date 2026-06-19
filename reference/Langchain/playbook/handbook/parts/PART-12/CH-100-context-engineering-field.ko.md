```json
{
  "id": "HB-100-context-engineering-field",
  "title": "(사례) Context Engineering 현장 증거(dynamic skills·tool loading·cache·pruning)",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-12",
  "chapter": "CH-100",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md",
      "url": "https://www.langchain.com/blog/how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
      "title": "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith",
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
      "local_path": "reference/Langchain/articles/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "title": "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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
      "local_path": "reference/Langchain/articles/benchling-max-agency-podcast/article.md",
      "url": "https://www.langchain.com/blog/benchling-max-agency-podcast",
      "title": "benchling-max-agency-podcast",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (사례) Context Engineering 현장 증거(dynamic skills·tool loading·cache·pruning)

이 챕터는 Part 12(사례·EVIDENCE)에 속한다. 여기 적힌 모든 것은 normative API가 아니라 **현장에서 보고된 패턴(reported)**이며, production 시스템들이 한정된 context window 안에서 "지금 이 turn에 꼭 필요한 토큰만" 남기려고 실제로 어떤 선택을 했는지를 증거로 모은다. 다섯 사례(Rippling, Moda, Box, Harmonic, Benchling)는 도메인은 다르지만 같은 압박을 공유한다. 데이터·도구·정책이 모델이 한 번에 삼킬 수 있는 양을 압도하므로, 무엇을 **언제** 넣고 빼느냐가 품질·비용·지연을 결정한다. 정본 메커니즘 정의는 다른 파트에 있다. durable execution/checkpoint는 CH-11, streaming은 CH-12, Skills 메커니즘은 CH-82, deepagents 내부 압축은 CH-22, eval 메커니즘은 Part 8을 본다. 여기서는 그 메커니즘들이 "실전에서 어떻게 조합되었는가"만 다룬다.

## 핵심 개념 (Mental Model)

Context engineering의 핵심 명제는 단순하다. **모델은 똑똑하지만, context window는 유한하고 토큰은 돈이며, 무관한 토큰은 품질을 떨어뜨린다.** Rippling은 수천 개 테이블과 도메인 간 이름이 겹치는 엔티티 때문에 스키마 일부만 넣어도 "충돌하는 엔티티가 너무 많아서 고객이 기대하는 시간 안에 context window에 들어가지 않는다"고 보고했다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. 따라서 정답은 "더 많이 넣기"가 아니라 "지금 관련된 것만, 그것도 가능한 한 압축된 표현으로 넣기"다.

이를 네 가지 레버로 정리할 수 있다.

- **동적 주입(dynamic injection)**: 전부를 미리 싣지 않고, 요청을 분류한 뒤 그 요청에 맞는 도메인 skill·tool만 그때그때 불러온다. Rippling은 semantic layer로 관련 도메인을 먼저 찾아 그 도메인용 skill을 주입하고 re-ranker로 공격적으로 pruning해 context 크기를 100~500배 줄였다고 보고한다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. Moda는 triage 노드가 출력 포맷을 분류해 고신뢰 skill을 front-load하고, main loop가 부족하면 추가로 끌어온다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
- **표현 압축(compact representation)**: 같은 정보라도 토큰이 적고 모델이 추론하기 쉬운 형태로 바꾼다. Moda는 좌표 중심의 raw canvas state 대신 컴팩트한 custom DSL을 만들어 토큰 비용을 낮추고 출력 품질을 올렸다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
- **캐시 정렬(cache alignment)**: 고정 prefix(system prompt)를 항상 캐시되게 두고, 동적 주입은 캐시 경계 뒤에 배치한다. Moda는 system prompt 뒤와 skills 블록 뒤에 prompt caching breakpoint를 두어 system prompt는 항상 캐시되게 했다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
- **외부화·pruning(offload & prune)**: 모델이 항상 볼 필요 없는 큰 데이터는 파일/REPL/middleware로 밀어내고, 필요할 때만 tool로 page-in한다. Box는 대화 이력이 170,000 토큰을 넘으면 middleware가 자동 요약하고, Harmonic은 수천 행의 검색 결과를 shared filesystem에 써두고 모델이 on-demand로 읽게 한다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

중요한 정직성 경계: 이 네 레버의 **정확한 API 시그니처·클래스명·파라미터는 공식 docs 캐싱이 필요(discovery-only)**하다. 블로그는 패턴 증거일 뿐 normative spec이 아니다. 예컨대 Moda가 언급한 `RequestToolActivation`라는 tool 이름은 사례 보고이며, 실제 호출 규약은 본 핸드북이 검증한 contract나 공식 docs로 확인해야 한다.

## 아키텍처 다이어그램 (mermaid/ascii)

다섯 사례에 공통으로 나타나는 "triage → 동적 로딩 → main loop → 외부화" 흐름을 한 장으로 그린다.

```mermaid
flowchart TD
    U[User request] --> T{Triage / classify intent\n(fast cheap model)}
    T -->|domain identified| SL[Semantic / skill index]
    SL -->|inject scoped skill| CTX[Working context window]
    T -->|format identified| SK[Pre-load high-confidence skills\nas messages]
    SK --> CTX

    subgraph CACHE[Prompt cache layout]
      SP[System prompt - always cached] --- BP1[(breakpoint)]
      BP1 --- SKB[Skills block - per-request] --- BP2[(breakpoint)]
    end
    SP --> CTX
    SKB --> CTX

    CTX --> LOOP[Main agent loop]
    LOOP -->|needs specialized tool| RTA[Activate extra tool on demand]
    RTA --> LOOP
    LOOP -->|big result set / long history| OFF[Offload: filesystem / REPL vars / summarize]
    OFF -.page-in on demand.-> LOOP
    LOOP --> OUT[Answer + artifacts]
```

외부화 경로의 두 변형(파일 기반 vs 변수 고정)을 ascii로 분리해 둔다.

```
[Harmonic 패턴: shared filesystem]        [Rippling 패턴: REPL variable pinning]
 search -> write rows -> file              tool A -> result -> bind to named var
 frontend renders rows                     agent refers to var, not raw ID string
 model pages back in on follow-up          next tool call reuses var (no re-recite)
 => model & user share one source          => long alphanumeric ID 환각 차단
```

## 코드 워크스루 (annotated)

아래는 사례에서 보고된 패턴을 **개념적 의사코드**로 옮긴 것이다. 실제 deepagents/middleware의 정확한 시그니처는 공식 docs 캐싱이 필요(discovery-only)하므로, 여기서는 구조만 보여 준다. 주석에는 인용을 달지 않고, 블록 아래 산문에서 근거를 댄다.

```python
# 1) Triage: 싸고 빠른 모델로 의도/포맷 분류 후 skill을 front-load
def triage(request):
    fmt = cheap_model.classify(request)          # slide deck? pdf? logo? ...
    skills = skill_index.lookup(fmt)             # markdown best-practice docs
    return skills

# 2) Context 조립: 캐시 경계를 기준으로 고정부/동적부 분리
def build_context(system_prompt, skills, history):
    msgs = [system_prompt]                        # 항상 캐시
    cache_breakpoint(msgs)                         # <- breakpoint after system prompt
    msgs += as_human_messages(skills)             # 요청별 동적 주입
    cache_breakpoint(msgs)                         # <- breakpoint after skills block
    msgs += history
    return msgs

# 3) Main loop: 코어 도구만 상주, 특수 도구는 on-demand 활성화
CORE_TOOLS = load_core_tools()                    # 12~15개 상주
def step(state):
    if state.needs_specialized():
        activate_extra_tool(state.requested)      # prefix 50~300 토큰, 캐시 깨짐
    return model.run(state, tools=current_tools())
```

triage 노드가 출력 포맷을 분류해 markdown skill을 미리 싣고, main agent가 부족하면 중간에 추가 skill을 당겨오는 구조는 Moda가 보고한 그대로다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 캐시 경계를 system prompt 뒤·skills 블록 뒤에 두어 고정부를 항상 캐시하는 배치도 동일 출처의 패턴이다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]. 코어 도구 12~15개만 상주시키고 약 30개의 특수 도구를 `RequestToolActivation`으로 필요할 때만 켜되 각 도구가 prefix에 50~300 토큰을 더하고 캐시를 깬다는 트레이드오프도 Moda의 보고다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].

대조적으로 Box는 정반대 선택을 했다. parent·child가 같은 full tool registry에 접근하게 두고, 요청별로 도구 부분집합을 동적 선택하지 않는다. 사용 사례가 늘수록 "어떤 도구를 쓸지는 정적 routing보다 모델이 더 잘 고른다"는 것을 발견했기 때문이다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. 즉 동적 tool loading은 절대 규칙이 아니라 **도구 수·요청 분포에 따른 트레이드오프**다.

외부화 경로의 의사코드는 다음과 같다.

```python
# Box 패턴: middleware가 길이 초과 시 자동 요약, parent<->child 통신 채널
def middleware(history):
    if token_count(history) > 170_000:
        history = summarize(history)              # context overflow 방지
    return history

# Harmonic 패턴: 큰 결과는 파일로, 모델은 page-in
def search_companies(query):
    rows = data_layer.query(query)                # 수천 행
    path = fs.write(rows)                          # shared filesystem
    return handle(path)                           # 모델은 필요할 때 read/page
```

Box가 170,000 토큰 초과 시 middleware에서 자동 요약해 agent logic 변경 없이 overflow를 막고, middleware를 parent/child 간 중간 산출물 통신 채널로도 쓴다는 점은 해당 사례의 보고다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]. Harmonic이 채팅으로 다 흘려보낼 수 없는 대량 결과를 shared filesystem에 써두고 모델이 같은 데이터를 page해 follow-up("왜 저 셋이 위에 있지?")에 답할 수 있게 한 것도 보고된 설계다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]. Rippling의 REPL 변수 고정은 또 다른 외부화로, 긴 영숫자 ID를 모델이 다시 받아쓰며 환각하는 것을 막으려고 runtime 변수 저장소에 이름으로 묶어 두는 방식이다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]. 요약 자동화·파일 외부화의 정확한 호출 규약은 공식 docs 캐싱이 필요(discovery-only)하다.

## 결정 표 · Use-When / Avoid-When

| 레버 | Use-When | Avoid-When | 사례 증거 |
|---|---|---|---|
| 동적 skill 주입 + re-rank pruning | 도메인이 많고 엔티티가 충돌, 전체를 넣으면 window 초과 | 도메인이 좁고 skill 1~2개면 충분 | Rippling: 100~500x 축소 보고 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |
| triage front-load + mid-loop pull | 요청 포맷이 분류 가능, 대부분 고신뢰로 예측됨 | 의도가 모호해 분류가 자주 틀림 | Moda: Haiku triage 보고 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] |
| 동적 tool loading(코어 상주+on-demand) | 도구가 많고 대부분 요청이 특수 도구 불필요 | 도구가 적거나 모델 선택이 더 정확할 때 | Moda는 동적, Box는 full registry 정적 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| prompt cache breakpoint 배치 | 고정 prefix가 크고 재사용 잦음(멀티턴) | prefix가 매 턴 바뀌어 캐시 이득 없음 | Moda·Box [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| 자동 요약(길이 임계) | 멀티턴 누적으로 overflow 위험 | 단발성·짧은 대화 | Box: 170k 임계 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents] |
| 파일/변수 외부화 | 결과가 채팅 한도 초과, follow-up에서 재참조 필요 | 결과가 작고 즉시 소비되면 불필요 | Harmonic 파일, Rippling REPL [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith] |
| 컴팩트 DSL 표현 | raw 상태가 좌표·토큰 과다, 모델 추론 난해 | 표준 추상화(HTML/CSS 등)가 이미 존재 | Moda custom DSL [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] |

설계 원칙 한 줄: Harmonic의 "사용자가 보는 것은 모델도 발견할 수 있어야 한다"는 규칙은 외부화의 안전장치다. 외부화하되 모델이 다시 읽을 경로가 없으면 follow-up에서 맥락을 잃는다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].

## Failure Modes & Troubleshooting

- **긴 ID 환각**: 모델이 긴 영숫자 ID를 받아쓰다 틀린다. Rippling의 처방은 REPL 변수 저장소에 named variable로 고정하고 raw 문자열을 도구 호출 사이로 넘기지 않는 것이다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
- **캐시 깨짐으로 비용·지연 폭증**: 동적 skill/tool 로딩은 prefix를 바꿔 캐시를 깬다. Moda는 추가 도구마다 50~300 토큰이 붙고 캐시가 깨지지만 "대부분 요청은 추가 도구가 불필요"하므로 lean하게 두는 편이 총합에서 이긴다고 보고한다. 진단은 LangSmith의 per-node cost·cache hit 분석으로 한다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
- **context overflow**: 멀티턴 누적으로 window를 넘긴다. Box는 170k 임계에서 middleware 자동 요약으로 agent logic을 건드리지 않고 막는다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].
- **외부화 후 맥락 단절**: 결과를 side panel로 보냈는데 모델이 그것을 못 본다. Harmonic은 "사용자가 보는 것은 모델도 discover 가능"하도록 shared filesystem + paging tool로 해결했다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].
- **좌표 기반 표현의 추론 실패**: LLM이 수학·절대 좌표에 약해 디자인 품질이 떨어진다. Moda는 raw scene graph 대신 컴팩트 DSL로 우회했다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
- **단일 모델 오류를 못 잡음**: verifiable하지 않은 과제는 정답 채점이 어렵다. Benchling은 같은 과제를 여러 provider에 돌려 합의/불일치를 품질 신호로 쓰고("동의=좋은 데이터, 불일치=대개 오류"), 주간 fire chief가 production trace를 리뷰한다 [src: benchling-max-agency-podcast].

진단 도구의 공통점: 추측이 아니라 trace로 본다. Moda는 변경→쿼리→trace 확인 루프를, Harmonic은 trace를 코드로 끌어와 보는 self-improving loop를, Benchling은 thumbs 피드백+주간 trace 리뷰를 쓴다. trace/eval 메커니즘의 정본은 Part 8을 본다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents] [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] [src: benchling-max-agency-podcast].

## Worked Example

가상의 "매장 운영 어시스턴트"가 "지난 분기 매출 상위 5개 메뉴를 뽑아 원가율과 함께 표로 보여줘"를 받았다고 하자. 다섯 사례의 레버를 순서대로 적용한다.

1. **Triage**: 싸고 빠른 모델이 의도를 "구조화 데이터 조회 + 표 렌더"로 분류하고, 'sales-analytics' skill(markdown best-practice)을 front-load한다. 이는 Moda의 triage→skills 패턴을 따른다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
2. **동적 주입 + pruning**: semantic layer가 'payroll·devices'가 아닌 'sales' 도메인만 골라 스키마 조각을 주입하고 re-ranker가 무관 테이블을 잘라낸다. 전체를 넣으면 충돌 엔티티로 window가 터지므로 도메인 scoping이 필수다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
3. **캐시 배치**: system prompt는 캐시 고정, skills 블록 뒤에 breakpoint를 두어 이번 요청용 sales skill만 동적부로 들어간다 [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents].
4. **외부화**: 쿼리 결과가 수백 행이면 채팅으로 다 흘리지 않고 filesystem에 써서 모델이 상위 5개만 page-in한다. follow-up "왜 이 5개야?"에 답하려면 모델이 같은 데이터를 다시 읽어야 하므로 외부화 경로에 read tool을 반드시 둔다 [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith].
5. **ID 안전**: 메뉴/주문의 긴 ID는 REPL 변수로 고정해 환각을 막고, 표 셀에는 변수 참조로 채운다 [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith].
6. **장기 세션 보호**: 사용자가 계속 질문해 누적 토큰이 임계를 넘으면 middleware가 자동 요약해 overflow를 막는다 [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].
7. **품질 점검**: 원가율 계산처럼 검증 애매한 부분은 두 provider에 교차 질의해 불일치를 오류 신호로 잡고, trace를 주간 리뷰한다 [src: benchling-max-agency-podcast].

결과적으로 같은 "표 하나"라도 도메인 scoping·캐시 정렬·외부화·교차검증이 결합되어 비용과 지연은 묶이고 품질은 유지된다. 보고된 효과의 스케일감으로, Harmonic은 Deep Agents 전환 후 week-1→week-4 retention이 V1 대비 4배, 평균 세션 길이 10배로 보고했고(reported), Box는 새 agent를 수 주 만에 출시하며 재귀 parent/child 구조가 이전 대비 4배 빠르게 ship됐다고 보고했다(reported) [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith] [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents].

## 근거 (Sources)
- [src: how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith]
- [src: how-moda-builds-production-grade-ai-design-agents-with-deep-agents]
- [src: building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents]
- [src: how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith]
- [src: benchling-max-agency-podcast]
