```json
{
  "id": "HB-08-harness-is-memory",
  "title": "Harness는 곧 Memory다: open harness와 lock-in 회피",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-01",
  "chapter": "CH-08",
  "topic_tags": [
    "loop_engineering",
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/your-harness-your-memory/article.md",
      "url": "https://www.langchain.com/blog/your-harness-your-memory",
      "title": "your-harness-your-memory",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/the-anatomy-of-an-agent-harness",
      "title": "the-anatomy-of-an-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Harness는 곧 Memory다: open harness와 lock-in 회피

이 챕터는 harness의 여러 컴포넌트 중 "메모리(memory)" 관점을 끝까지 밀어붙인다. 핵심 명제는 단순하다: **harness를 소유하지 못하면 메모리도 소유하지 못한다.** 그리고 메모리는 곧 차별화이자 lock-in의 진원지다. CH-01에서 harness의 해부학을 훑었다면(자세한 컴포넌트 분해는 CH-01 참조), 여기서는 그 컴포넌트들이 어떻게 "메모리"라는 하나의 책임으로 수렴하는지, 그리고 그 책임을 누구에게 맡기느냐가 왜 전략적 결정인지를 다룬다. 메모리 메커니즘 자체(저장/검색/압축의 내부 구현)는 후속 Part(Memory & Context)에서 깊게 다룬다.

## 핵심 개념 (Mental Model)

먼저 토대가 되는 정의부터: **Agent = Model + Harness**. "모델이 아니면, 그것은 harness다(If you're not the model, you're the harness)." harness는 모델 자신이 아닌 모든 코드·설정·실행 로직이다 [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md]. 모델은 지능(intelligence)을 담고, harness는 그 지능을 유용하게 만든다.

여기서 결정적 통찰이 하나 더 겹친다: **메모리는 plugin이 아니라 harness 그 자체다.** 출처는 Sarah Wooders의 비유를 인용한다 — "agent harness에 메모리를 꽂아 달라는 것은, 자동차에 운전을 꽂아 달라는 것과 같다. 컨텍스트(context)를 관리하는 것, 따라서 메모리를 관리하는 것은 agent harness의 핵심 역량이자 책임이다" [src: reference/Langchain/articles/your-harness-your-memory/article.md]. 즉 메모리는 컨텍스트의 한 형태이고, 컨텍스트 관리가 harness의 본질이므로, 메모리는 harness에서 떼어낼 수 없다.

이 멘탈 모델을 세 줄로 압축하면:

1. **메모리 = 컨텍스트의 한 형태.** 단기 메모리(대화 메시지, 큰 tool call 결과)는 harness가 다루고, 장기 메모리(세션 간 cross-session memory)는 harness가 갱신·로드한다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].
2. **메모리는 중요하고 lock-in을 만든다.** 메모리가 있어야 agent가 사용자 상호작용을 통해 좋아지고, data flywheel과 개인화가 가능하다. 메모리가 없으면 같은 tool에 접근 가능한 누구나 당신의 agent를 복제할 수 있다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].
3. **소유권은 harness를 따라간다.** harness가 닫혀 있으면(closed, 특히 API 뒤에 있으면) 메모리가 어떻게 다뤄지는지 알 수 없고, 이는 곧 다른 harness로의 이식 불가(non-transferrable)를 의미한다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

왜 지금 이 결정이 급한가? 출처는 "메모리는 아직 초기(infancy)"라고 명시한다. 잘 알려진 공통 추상(common abstraction)이 없고, 업계가 여전히 메모리 best practice를 찾는 중이다. 장기 메모리는 종종 MVP에 포함되지 않는다 — 먼저 agent를 작동시키고, 그다음 개인화를 걱정한다 [src: reference/Langchain/articles/your-harness-your-memory/article.md]. 바로 이 공백기에 모델 제공자(model provider)들이 메모리를 API 뒤로 밀어 넣어 lock-in을 선점하려 한다는 것이 이 챕터의 경고다.

또한 출처는 "모델이 harness를 점점 흡수할 것"이라는 통념을 반박한다. 2023년에 필요하던 scaffolding 일부는 사라졌지만, 다른 종류의 scaffolding으로 대체됐을 뿐이다. agent는 정의상 LLM이 tool·데이터와 상호작용하는 것이므로, 그 상호작용을 매개하는 시스템(=harness)은 항상 존재한다. 증거로, Claude Code 소스가 유출됐을 때 그 코드량이 **보고된 바 512k 라인**이었다 — 그 코드가 곧 harness다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

## 아키텍처 다이어그램 (mermaid/ascii)

소유권 스펙트럼을 "덜 나쁨 → 최악"으로 그린다. 출처의 mildly bad / bad / worst 3단계를 그대로 옮긴 것이다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

```mermaid
flowchart TB
    subgraph OPEN["Open Harness (소유: 당신)"]
      A1["당신의 코드 = harness"]
      A2["메모리 store: Mongo / Postgres / Redis (bring your own)"]
      A3["모델은 교체 가능 (model-agnostic)"]
      A1 --> A2
      A1 --> A3
    end

    subgraph M["Mildly bad: stateful API"]
      B1["state가 제공자 서버에 저장"]
      B2["모델 교체 + 이전 thread resume → 불가"]
      B1 --> B2
    end

    subgraph B["Bad: closed harness"]
      C1["harness가 메모리를 다루는 방식이 unknown"]
      C2["client-side artifact의 shape를 모름"]
      C3["→ harness 간 이식 불가 (non-transferrable)"]
      C1 --> C2 --> C3
    end

    subgraph W["Worst: 전체 harness가 API 뒤"]
      D1["메모리(장기 포함) 가시성 0"]
      D2["메모리 소유권 0"]
      D3["단일 플랫폼·단일 모델에 lock-in"]
      D1 --> D2 --> D3
    end

    OPEN -. "소유권 감소" .-> M -. .-> B -. .-> W
```

"메모리 = 컨텍스트" 관계를 harness 책임 표면으로 본 그림:

```
            ┌──────────────────────── HARNESS ────────────────────────┐
   user ──▶ │  system prompt  │  AGENTS.md/CLAUDE.md 로드  │  skills   │
            │                 │  (start 시 context 주입)   │ (메타데이터)│
            │   ┌─────────────────────────────────────────────────┐   │
            │   │  CONTEXT WINDOW  (모델이 직접 다루는 유일한 표면)   │   │
            │   └─────────────────────────────────────────────────┘   │
            │   short-term: 메시지·tool 결과  ◀── harness가 관리       │
            │   long-term : cross-session     ◀── harness가 read/write │
            │   compaction: 무엇이 살아남고 무엇이 버려지는가 ◀ harness │
            └──────────────────────────────────────────────────────────┘
                        │  메모리 store (Mongo/Postgres/Redis 등)
                        ▼  ── 당신이 소유하면 이식 가능, 아니면 lock-in
```

이 그림이 보여주는 핵심: 모델은 오직 context window만 직접 다룬다. 그 window에 무엇을 넣고/빼고/요약하느냐(AGENTS.md 로드 방식, skill 메타데이터 노출 방식, compaction에서 무엇이 살아남는가, 상호작용이 저장·쿼리 가능한가)는 전부 harness 결정이다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

## 코드 워크스루 (annotated)

출처 article에는 구체 코드/시그니처가 없다. 따라서 아래는 **개념을 드러내는 의사코드(pseudocode)**다. 정확한 API 시그니처(예: Deep Agents의 store 인터페이스, compaction 훅 시그니처)는 공식 docs 캐싱 필요(discovery-only) — 본 출처에서 근거를 댈 수 없다.

```python
# 의사코드: "메모리 소유 = harness 소유"를 코드 책임으로 표현
# 근거: 단기/장기 메모리는 harness가 관리한다 [src: your-harness-your-memory]
#       AGENTS.md는 agent start 시 context로 주입된다 [src: the-anatomy-of-an-agent-harness]

class OpenHarness:
    def __init__(self, model, memory_store):
        self.model = model            # ← model-agnostic: 교체 가능해야 한다
        self.store = memory_store     # ← bring-your-own DB (Mongo/Postgres/Redis 등)
                                      #   소유권의 핵심: store가 "당신 것"이면 이식 가능

    def on_start(self, session):
        ctx = []
        # 장기 메모리: harness가 직접 read 하여 context에 주입(continual learning)
        ctx += self.store.load("AGENTS.md")        # 표준 메모리 파일 standard
        ctx += self.store.load_session_memory(session.user_id)
        return ctx

    def step(self, ctx, user_msg):
        ctx.append(user_msg)
        out = self.model(ctx)                       # 모델은 context window만 본다
        if self._near_context_limit(ctx):
            ctx = self.compact(ctx)                 # ← compaction: 무엇이 살아남나?
                                                    #   이 결정 로직이 "당신 것"이어야 이식 가능
        # 상호작용을 저장하고 쿼리 가능하게 → data flywheel
        self.store.append_interaction(out)          # 메모리 = 독점 데이터셋 축적
        return out

    def compact(self, ctx):
        # 출처는 compaction을 "context를 지능적으로 offload/요약"으로 설명
        # 핵심: 요약 결과가 open format이어야 한다.
        # (대조) Codex는 open source지만 *암호화된 compaction summary*를 만들어
        #         OpenAI 생태계 밖에서는 사용 불가하다고 보고됨 [src: your-harness-your-memory]
        summary = self.model.summarize(ctx)
        return [summary] + ctx[-K:]                 # head/tail 일부 보존
```

주석의 load-bearing 포인트 셋:

- `memory_store`가 **bring-your-own**이라는 점이 소유권의 물리적 근거다. Deep Agents는 메모리 저장용으로 Mongo/Postgres/Redis 등 plugin을 갖고, 자체 DB를 메모리 store로 가져올 수 있다고 출처가 명시한다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].
- `compact()`의 출력 포맷이 open이어야 한다는 점. 출처는 OpenAI의 Codex가 open source임에도 "암호화된 compaction summary"를 생성하며 이는 OpenAI 생태계 밖에서 사용 불가하다고 보고한다 — open source라는 사실만으로 메모리 이식성이 보장되지 않는다는 반례다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].
- `on_start()`의 `AGENTS.md` 로드. harness는 AGENTS.md 같은 메모리 파일 standard를 지원해 start 시 context로 주입하고, agent가 이 파일을 수정하면 갱신본을 다시 로드한다 — 이것이 continual learning의 한 형태다 [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md].

## 결정 표 · Use-When / Avoid-When

| 소유권 등급 | 무엇인가 | 메모리 결과 | Use-When | Avoid-When |
|---|---|---|---|---|
| **Open harness** | 당신이 코드를 소유, model-agnostic, open standard(agents.md/skills) 사용, 자체 DB로 메모리 store [src: your-harness-your-memory] | 메모리를 당신이 소유·이식 가능, 독점 데이터셋 축적 | 메모리가 제품 차별화의 핵심일 때, 모델 optionality가 필요할 때 | (없음 — 출처가 권장하는 방향) |
| **Mildly bad — stateful API** | state가 제공자 서버에 저장(예: 서버측 compaction류) [src: your-harness-your-memory] | 모델 교체 + 이전 thread resume 불가 | 초기 프로토타입, 메모리가 일회성일 때 | 모델을 갈아끼우며 과거 thread를 이어가야 할 때 |
| **Bad — closed harness** | closed harness가 메모리를 unknown 방식으로 다룸; client-side artifact의 shape 불명 [src: your-harness-your-memory] | harness 간 이식 불가(non-transferrable) | 빠른 출시가 절대 우선이고 메모리 자산을 포기할 수 있을 때 | 나중에 harness/벤더를 바꿀 가능성이 있을 때 |
| **Worst — 전체 harness가 API 뒤** | 장기 메모리 포함 전부 API 뒤 (예: 관리형 agent 플랫폼류) [src: your-harness-your-memory] | 메모리 가시성·소유권 0, 단일 플랫폼·모델 lock-in | (거의 없음) 운영 부담을 전부 위임하고 lock-in을 수용할 때 | 메모리가 자산이거나 멀티모델 전략이 필요할 때 |

판단 기준 한 줄: **"메모리가 당신의 차별화 자산인가?"** 그렇다면 open harness. 메모리 없이도 agent가 같은 tool 가진 누구에게나 복제 가능하다는 점이 출처의 결정적 논거다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

## Failure Modes & Troubleshooting

출처가 직접 언급한 실패 양상 중심이다.

- **모델을 바꿨더니 과거 대화를 못 잇는다.** 원인: stateful API에 state가 제공자 서버에 저장됨. 모델 교체 시 이전 thread resume 불가 [src: your-harness-your-memory]. 처방: 메모리 state를 자체 store로 외부화해 모델과 분리한다.
- **harness를 바꾸려는데 메모리가 옮겨지지 않는다.** 원인: closed harness가 메모리를 unknown 방식으로 다루고, client-side artifact의 shape를 모름 → non-transferrable [src: your-harness-your-memory]. 처방: open harness + open standard(agents.md/skills)로 artifact shape를 가시화한다.
- **open source인데도 메모리가 벤더에 묶인다.** 원인: open source ≠ open memory. Codex는 open source지만 암호화된 compaction summary를 생성해 생태계 밖에서 못 쓴다고 보고됨 [src: your-harness-your-memory]. 처방: compaction/요약 산출물의 포맷이 open인지 별도 확인한다.
- **메모리가 사고로 삭제되자 재구축이 끔찍했다.** 출처의 일화: 내부 email assistant가 실수로 삭제됐고, 같은 template로 다시 만들었지만 톤·선호를 전부 재학습시켜야 했다 — 메모리가 얼마나 sticky한지를 역설적으로 보여준 사례 [src: your-harness-your-memory]. 처방: 메모리를 소유·백업 가능한 store에 둔다(소유하지 못한 메모리는 백업도 못 한다).
- **start 직후 성능이 떨어진다 (context rot).** 원인: 너무 많은 tool/MCP 메타데이터가 start 시 context를 채워 작업 전에 이미 reasoning이 나빠진다. 처방: skills의 progressive disclosure로 front-matter만 노출 [src: the-anatomy-of-an-agent-harness]. (메모리 주입량 자체가 context rot의 원인이 될 수 있으므로, "무엇을 메모리로 로드할지"도 설계 대상이다.)
- **compaction이 중요한 것을 버린다.** harness가 context window가 찰 때 무엇을 살리고 버리는지를 결정한다 [src: your-harness-your-memory]. 닫힌 harness에선 이 결정이 unknown이라 디버깅 불가다. 처방: compaction 로직이 가시적·소유 가능한 harness를 쓴다.

## Worked Example

상황: 우리가 "고객 응대 email assistant"를 만든다. 출처의 email assistant 일화와 같은 결의 제품이다 [src: your-harness-your-memory].

1. **요구를 메모리 책임으로 환원한다.** 우리가 원하는 동작: assistant가 사용자의 톤·선호를 시간에 따라 학습한다. 이는 cross-session 장기 메모리이고, 출처에 따라 harness가 read/write한다 [src: your-harness-your-memory]. → 따라서 "메모리를 누가 소유하나"가 곧 제품 설계 결정이 된다.

2. **소유권 등급을 고른다.** 후보 A(전체 API 뒤 관리형) vs 후보 B(open harness). 메모리는 우리의 독점 데이터셋이자 차별화이므로 — 메모리 없는 assistant는 같은 tool 가진 경쟁자가 그대로 복제 가능하므로 [src: your-harness-your-memory] — 후보 B를 택한다.

3. **open harness 요건을 체크한다.** 출처가 Deep Agents의 속성으로 든 항목들을 그대로 점검표로 쓴다: open source인가 / model-agnostic인가 / agents.md·skills 같은 open standard를 쓰는가 / Mongo·Postgres·Redis 등 메모리 store plugin이 있는가 / 자체 DB를 가져올 수 있는가 / 배포 가능한가(self-hostable, 어떤 클라우드에든) [src: your-harness-your-memory].

4. **메모리 store를 우리 것으로 건다.** 자체 Postgres를 메모리 store로 연결한다(bring your own database) [src: your-harness-your-memory]. 이로써 톤·선호 데이터는 우리 DB에 쌓인다 → 백업·이식·감사 가능. 일화 속 "삭제되자 재학습" 사고를 구조적으로 예방한다.

5. **모델 optionality를 확보한다.** harness가 model-agnostic이므로, 더 나은 모델이 나오면 메모리를 잃지 않고 모델만 교체한다 [src: your-harness-your-memory]. 동시에, 부가로 채택할 모델이 stateful API라면 thread resume가 불가해짐을 인지하고(상태를 제공자 서버에 두지 않는다) state를 우리 store에 둔다 [src: your-harness-your-memory].

6. **start 컨텍스트를 설계한다.** AGENTS.md를 start 시 주입하고, assistant가 학습한 선호를 이 파일/세션 메모리에 누적해 다음 세션에 다시 로드한다(continual learning) [src: the-anatomy-of-an-agent-harness]. 단, 메타데이터 과잉 주입은 context rot을 부르므로 skills의 progressive disclosure로 노출량을 관리한다 [src: the-anatomy-of-an-agent-harness].

결과: 모델이 바뀌어도, 운영 팀이 바뀌어도, assistant의 "기억"은 우리 소유 store에 남는다. 이것이 출처의 결론 — "메모리를 소유하려면 Open Harness를 써야 한다" — 의 실무 번역이다 [src: reference/Langchain/articles/your-harness-your-memory/article.md].

## 근거 (Sources)
- [src: reference/Langchain/articles/your-harness-your-memory/article.md] — 메모리=harness, 소유권 스펙트럼(mildly bad/bad/worst), stateful API의 thread resume 불가, closed harness의 non-transferrability, Codex 암호화 compaction summary(보고된 사례), 512k 라인(보고된 수치), email assistant 일화, Deep Agents 속성(open source·model-agnostic·agents.md/skills·Mongo/Postgres/Redis·bring-your-own DB·self-hostable), "메모리 없으면 복제 가능".
- [src: reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md] — Agent=Model+Harness, harness 정의/컴포넌트, AGENTS.md start 주입과 continual learning, context rot과 compaction/tool offloading/skills(progressive disclosure).

> 디스커버리 전용/캐싱 필요: 본 챕터의 의사코드에 대응하는 실제 API 시그니처(Deep Agents store 인터페이스, compaction 훅 시그니처, agents.md/skills 스키마)는 본 출처에 없으므로 공식 docs 캐싱이 필요하다. docs.langchain.com 링크는 discovery 전용이며 API/보안/구현 근거로 인용하지 않았다.
