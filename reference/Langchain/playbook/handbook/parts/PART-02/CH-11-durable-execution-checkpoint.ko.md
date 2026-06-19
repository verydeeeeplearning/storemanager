```json
{
  "id": "HB-11-durable-execution-checkpoint",
  "title": "Durable Execution과 체크포인트 모델(super-step·thread_id·재개)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-02",
  "chapter": "CH-11",
  "topic_tags": [
    "hitl_resume"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/runtime-behind-production-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/runtime-behind-production-deep-agents",
      "title": "runtime-behind-production-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/delta-channels-evolving-agent-runtime/article.md",
      "url": "https://www.langchain.com/blog/delta-channels-evolving-agent-runtime",
      "title": "delta-channels-evolving-agent-runtime",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Durable Execution과 체크포인트 모델(super-step·thread_id·재개)

에이전트는 밀리초 단위로 끝나는 웹 요청과 다르다. 하나의 run이 수십 번의 모델 호출, 서브에이전트 spawn, 그리고 사람이 초안을 승인할 때까지의 무한정 대기를 포함하며 수 분에서 수 시간까지 이어진다 [src: runtime-behind-production-deep-agents]. 이 장은 그 긴 루프를 프로세스 경계를 넘어 안전하게 멈추고 되살리는 **durable execution**의 메커니즘 — super-step마다 쓰이는 체크포인트, run의 영속 커서인 `thread_id`, 그리고 정확히 멈춘 지점에서의 재개(resume) — 을 다룬다. durable execution은 HITL·observability·time-travel·background run이 모두 딛고 서는 토대이므로, 이후 장들의 mental model이 여기서 정해진다.

## 핵심 개념 (Mental Model)

durable execution이 해결하는 본질적 문제는 두 가지로 압축된다 [src: runtime-behind-production-deep-agents].

1. **긴 run은 인프라 장애를 견뎌야 한다.** 20분 동안 소스를 모으고 종합하던 research 에이전트가 worker 프로세스 사망으로 처음부터 다시 시작하면, 이미 지불한 토큰과 실행한 tool call이 전부 날아간다. 원하는 것은 "마지막으로 완료된 step부터, 이전 상태를 온전히 보존한 채" 재개하는 것이다.
2. **에이전트는 진짜로 멈추고 기다릴 수 있어야 한다.** 사람의 승인을 기다리는 에이전트는 응답이 30초 뒤일지 3일 뒤일지 모른다. 그 창 전체 동안 worker나 클라이언트 연결을 붙잡는 것은 불가능하다. 자원을 풀어 주고 worker를 반납한 뒤, 나중에 정확히 그 자리에서 이어가야 한다.

이 둘은 같은 메커니즘 하나로 풀린다. 핵심 불변식은 다음과 같다 [src: runtime-behind-production-deep-agents].

- 에이전트는 자동 checkpointing이 붙은 managed task queue 위에서 돈다. 따라서 어떤 run이든 retry·replay·정확한 중단 지점에서의 resume이 가능하다.
- 그래프 실행의 **각 super-step**이 persistence layer(기본 PostgreSQL)에 체크포인트를 쓴다. 이 체크포인트는 run 안으로의 영속 커서 역할을 하는 `thread_id`로 키잉된다.
- worker가 죽으면 run의 lease가 해제되고, 다른 worker가 최신 체크포인트에서 집어 든다.
- 에이전트가 사람 입력을 기다리면, 프로세스는 자기 slot을 넘기고 run은 resume될 때까지 무한정 잠든다.

여기서 super-step은 "그래프 한 틱의 원자적 진행 단위"로, 그 경계마다 상태 스냅샷이 영속화된다는 점이 mental model의 중심이다. **단기 기억(short-term memory)** — 한 대화 안에서 누적된 메시지·tool call·중간 상태 — 은 이 체크포인트 안에 살고 `thread_id`로 스코프된다 [src: runtime-behind-production-deep-agents]. 대화를 넘어 유지되어야 하는 장기 기억은 체크포인트가 담당하지 못하며, 별도 store가 맡는다(메모리 정책 정본은 Part 5).

여기에 storage 차원이 하나 더 붙는다. 매 step 전체 스냅샷을 쓰는 기본 모델에서, `messages`와 `files`처럼 append-only로만 자라는 누적 필드는 체크포인트 N이 step 1..N 전부를 담아 저장이 **O(N²)** 로 폭증한다 [src: delta-channels-evolving-agent-runtime]. `DeltaChannel`은 이 표현을 바꿔, 보통 step에는 그 step의 diff만 쓰고 전체 스냅샷은 주기적으로만 쓴다 [src: delta-channels-evolving-agent-runtime]. 즉 "정확한 재개"라는 의미론은 그대로 두고 "재개를 위해 저장하는 바이트"만 줄이는 최적화다. 정확한 시그니처/파라미터는 공식 docs 캐싱 필요(discovery-only)이며, 스트리밍/DeltaChannel의 런타임 전달 측면 정본은 CH-12다.

## 아키텍처 다이어그램 (mermaid/ascii)

super-step마다 체크포인트가 쌓이고, crash 시 lease 재할당으로 최신 체크포인트에서 부활하며, interrupt 시 무한정 잠들었다가 resume으로 깨어나는 흐름:

```mermaid
sequenceDiagram
    participant C as Client
    participant Q as Task Queue (lease)
    participant W as Worker
    participant CP as Checkpointer (Postgres)
    C->>Q: run 시작 (thread_id)
    Q->>W: lease 부여
    W->>CP: super-step 1 체크포인트 write
    W->>CP: super-step 2 체크포인트 write
    Note over W: 💥 worker crash
    Q->>W: lease 해제 → 다른 worker 재할당
    W->>CP: 최신 체크포인트 load
    W->>CP: super-step 3 ... (이어서 진행)
    W-->>C: interrupt() payload surface
    Note over W,Q: 프로세스가 slot 반납, run 무한정 sleep
    C->>W: Command(resume=...) (minutes~days 후)
    W->>CP: 체크포인트에서 정확히 재개
```

DeltaChannel이 저장 표현을 어떻게 바꾸는지를 ASCII로 대비하면(스냅샷 주기 K) [src: delta-channels-evolving-agent-runtime]:

```text
full-snapshot:   [S1][S1..2][S1..3][S1..4] ... 매 step 전체 → O(N^2)
delta-channel:   [SNAP]<d2><d3>...<dK>[SNAP]<dK+2>... → O(N) 항이 지배
                  └ 재구성: 가장 가까운 SNAP까지만 되감기 (최대 K step)
```

## 코드 워크스루 (annotated)

### 1) interrupt → 잠듦 → resume

아래 의사 코드의 의도는 "consequential action 직전에 멈춰 payload를 올리고, `thread_id` 커서를 둔 채 프로세스를 비운 뒤, 응답이 도착하면 그 값을 `interrupt()`의 반환값으로 받아 정확히 이어가는 것"이다. 이 메커니즘의 근거와 동작은 소스에 서술되어 있으나 [src: runtime-behind-production-deep-agents], 아래 식별자의 정확한 시그니처는 공식 docs 캐싱 필요(discovery-only).

```python
# 개념 예시 — 정확한 import/시그니처는 공식 docs 확인 필요
def send_email_tool(draft):
    # consequential action 직전에 멈춘다 (정적 breakpoint가 아니라
    # tool 함수 안에 박은 dynamic interrupt → 승인 로직이 tool과 함께 이동)
    decision = interrupt({"action": "send_email", "draft": draft})
    # resume 값이 그대로 반환값이 된다: approve/edit/reject 어떤 JSON이든 가능
    if decision["type"] == "reject":
        return revise(draft, decision["feedback"])
    return actually_send(draft)
```

소스에 따르면 `interrupt()`는 runtime의 checkpointer를 트리거해 전체 그래프 상태를 durable storage에 `thread_id`로 키잉해 쓰고, 프로세스는 자원을 풀고 무한정 기다린다. `Command(resume=...)`가 분·시간·일 단위 뒤에 도착하면 그 resume 값이 `interrupt()` 호출의 반환값이 되어 멈춘 자리에서 실행이 이어진다 [src: runtime-behind-production-deep-agents]. 병렬 브랜치가 각자 `interrupt()`를 부르면 모든 pending interrupt가 함께 surface되어 한 번에, 또는 응답이 오는 대로 하나씩 resume할 수 있다 [src: runtime-behind-production-deep-agents]. HITL의 RBAC·승인 모델 강제는 프롬프트가 아니라 코드/테스트의 몫이다(본 레포 SPEC §5.1).

### 2) DeltaChannel로 누적 필드의 체크포인트 표현 바꾸기

누적 상태 필드를 delta-backed로 선언하는 패턴의 개념은 다음과 같다. `reducer`(누적 함수)와 전체 스냅샷 주기를 주면, 매 step에는 diff만 직렬화된다 [src: delta-channels-evolving-agent-runtime].

```python
# 개념 예시 — langgraph 1.2 기준, 정확한 API는 docs 확인(discovery-only)
def append(state, writes):
    return state + [item for batch in writes for item in batch]

# items 필드를 delta-backed로: reducer + snapshot 주기
# (deepagents는 messages/files에 대해 기본 적용, 주기값 50 보고됨)
```

소스가 강조하는 단 하나의 함정은 **batching-invariance**다. delta 재구성이 full snapshot과 동일하려면 reducer가 배치 분할에 무관해야 한다: `reducer(reducer(s, [w1,w2]), [w3,w4]) == reducer(s, [w1,w2,w3,w4])` [src: delta-channels-evolving-agent-runtime]. 이를 어기면 snapshot 경계를 넘는 세션에서만, 조용히 상태가 어긋난다 [src: delta-channels-evolving-agent-runtime]. 또한 pre-delta thread는 데이터 마이그레이션이 필요 없고, 업그레이드 후 첫 체크포인트가 기존 평문 상태 위에 delta를 얹기 시작한다고 보고된다 [src: delta-channels-evolving-agent-runtime]. durable execution/checkpoint의 정본 정의는 이 장(CH-11)이며, streaming 전달면은 CH-12를 cross-ref.

## 결정 표 · Use-When / Avoid-When

| 메커니즘 | Use-When | Avoid-When |
| --- | --- | --- |
| durable execution(체크포인트 재개) | 분~시간 단위 run, 배포 중 mid-run 생존, background run, 무한정 대기가 필요할 때 [src: runtime-behind-production-deep-agents] | 밀리초 단위 stateless 응답이면 과한 인프라 — 단순 요청/응답으로 충분 |
| `interrupt()` / `Command(resume=...)` | consequential action 승인 게이트, 초안 리뷰 루프, 모델이 판단 못 하는 clarifying question [src: runtime-behind-production-deep-agents] | 멈출 필요 없는 루프를 굳이 쪼개면 지연·복잡도만 증가(대부분은 끊김 없이 도는 게 가치) |
| stateful interrupt 자리 | tool 함수 안 dynamic interrupt로 승인 로직을 tool과 함께 이동시키고 싶을 때 [src: runtime-behind-production-deep-agents] | 노드 전후 고정 지점만 필요하면 정적 breakpoint가 더 단순 |
| `DeltaChannel` | `messages`/`files`처럼 append-only로 길게 자라는 누적 필드(200턴 코딩 세션 등) [src: delta-channels-evolving-agent-runtime] | reducer가 batching-invariant임을 보장 못 하면 도입 보류 — 조용한 상태 발산 위험 [src: delta-channels-evolving-agent-runtime] |
| snapshot 주기 K 상향 | 저장량을 더 줄이고 싶고 약간의 resume 지연을 감수할 때(저장↔재개지연 trade) [src: delta-channels-evolving-agent-runtime] | resume latency를 평탄하게 유지하는 게 최우선이면 K를 무작정 키우지 말 것 |

## Failure Modes & Troubleshooting

- **worker crash 후 작업 유실.** 증상: 긴 run이 중간에 죽고 처음부터 재시작. 진단: durable execution이면 lease 해제 후 다른 worker가 최신 체크포인트에서 집어들어야 하므로 [src: runtime-behind-production-deep-agents], "처음부터"라면 체크포인트가 super-step마다 실제로 쓰이는지(persistence 연결·`thread_id` 키잉)부터 확인.
- **resume이 안 됨 / 영원히 잠듦.** `interrupt()`는 상태를 `thread_id`로 키잉해 저장하고 무한정 기다린다 [src: runtime-behind-production-deep-agents]. 동일 `thread_id`로 `Command(resume=...)`가 도달하지 않으면 깨어나지 못한다 — 커서 불일치(잘못된 thread)를 먼저 의심.
- **interrupt 모드 double-text 후 상태 깨짐.** 현재 run을 멈추고 새 입력을 그 상태에서 처리하는 전략은, 시작됐지만 완료되지 않은 partial tool call의 cleanup을 그래프가 다뤄야 한다고 보고된다 [src: runtime-behind-production-deep-agents]. resume 시 정리 로직이 없으면 오염 가능. 동시성 전략 상세는 CH-12.
- **delta 상태가 full snapshot과 조용히 달라짐.** 거의 항상 reducer의 batching-invariance 위반이며, snapshot 경계를 넘는 세션에서만 드러나 재현이 까다롭다 [src: delta-channels-evolving-agent-runtime]. 동등식으로 reducer를 단위 검증할 것.
- **resume이 점점 느려짐.** 재구성은 가장 가까운 snapshot까지만 되감으면 되므로 최대 K step으로 bound된다 [src: delta-channels-evolving-agent-runtime]. 느리면 K가 과도하게 큰지 점검 — 저장 절감과 resume 지연의 trade다.
- **체크포인트 저장량 폭증.** 기본 full-snapshot에서 긴 `messages`/`files`는 O(N²)로 자란다 [src: delta-channels-evolving-agent-runtime]. 누적 필드를 delta-backed로 전환.

## Worked Example

자영업 운영 OS에서 "정산 송금 승인" 에이전트를 생각하자. 에이전트는 매출/비용 데이터를 모으고(여러 tool call), 송금 초안을 만든 뒤, 사장의 최종 승인을 기다려야 한다.

1. **누적·생존.** 데이터 수집 단계의 각 super-step마다 체크포인트가 `thread_id`로 쓰인다. 수집 도중 배포로 worker가 교체돼도 lease가 재할당돼 최신 체크포인트에서 이어진다 — 이미 부른 조회 tool과 토큰을 다시 태우지 않는다 [src: runtime-behind-production-deep-agents].
2. **멈춤.** 송금 tool 함수 안에 dynamic `interrupt()`를 두어 `{action: "transfer", amount, payee}`를 올린다. 프로세스는 slot을 반납하고 run은 잠든다. 사장이 3일 뒤 모바일웹 매직링크로 들어와 응답해도 worker를 붙잡지 않았다 [src: runtime-behind-production-deep-agents].
3. **재개.** 사장이 "금액을 12만→10만으로 수정 후 승인"을 보내면, 그 JSON이 `Command(resume=...)`로 도착해 `interrupt()`의 반환값이 되고, 에이전트는 정확히 그 자리에서 수정된 금액으로 송금을 실행한다 — approve/reject 이분법이 아니라 edited draft를 그대로 받는다 [src: runtime-behind-production-deep-agents].
4. **저장 비용.** 이 thread가 장기간 누적되며 `messages`/`files`가 길어지면 full-snapshot에서 저장이 O(N²)로 자란다. 누적 필드를 `DeltaChannel`로 두면 매 step diff만 쓰고 주기적 snapshot으로 재개 비용을 bound하여, 보고된 바로는 동일 의미론을 유지한 채 수십 배 저장 절감을 얻는다 [src: delta-channels-evolving-agent-runtime]. 단, reducer는 batching-invariant여야 한다.

승인 권한·cross-tenant 격리·자율성 게이트는 이 흐름에서 프롬프트가 아니라 코드/테스트로 강제되어야 한다(본 레포 SPEC §5.1, capability HITL resume 테스트는 `test/e2e/`).

## 근거 (Sources)
- [src: runtime-behind-production-deep-agents]
- [src: delta-channels-evolving-agent-runtime]
