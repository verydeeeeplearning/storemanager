```json
{
  "id": "HB-12-delta-channels",
  "title": "Delta Channels: 체크포인트 폭증 방지",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-02",
  "chapter": "CH-12",
  "topic_tags": [
    "hitl_resume"
  ],
  "local_contract_refs": [],
  "source_refs": [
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

# Delta Channels: 체크포인트 폭증 방지

장기 실행 에이전트(long-running agent)는 한 가지 운영상의 불편한 진실을 안고 산다. 진행 상황을 매 스텝 체크포인트(checkpoint)로 남겨야 관측성(observability), HITL(human-in-the-loop), 실패 복구가 가능한데, 바로 그 "매 스텝 스냅샷"이 누적 상태(accumulating state)와 만나면 저장량을 O(N²)로 폭증시킨다 [src: delta-channels-evolving-agent-runtime]. 이 챕터는 그 폭증의 메커니즘과, `langgraph 1.2`가 도입한 `DeltaChannel`이 어떻게 "전체 스냅샷 대신 diff만 저장"하는 전략으로 이를 ~K분의 1 계수로 눌러주는지를 다룬다. durable execution과 checkpoint의 정본 개념은 CH-11에서, streaming 자체는 본 CH-12의 다른 절이 아니라 같은 채널(channel) 추상 위에 얹히므로 cross-ref만 둔다.

## 핵심 개념 (Mental Model)

LangGraph에서 **channel**은 그래프 상태(state)의 "한 필드"를 표현하는 원시(primitive)이며, channel 타입이 그 데이터가 체크포인트를 통해 어떻게 전달되는지를 결정한다 [src: delta-channels-evolving-agent-runtime]. 핵심 통찰은 단순하다: `messages`와 `files` 같은 필드는 **append-only accumulator** — 오직 커지기만 한다. 그런데 기본 체크포인트 모델은 매 스텝마다 상태 전체의 스냅샷을 쓰므로, 체크포인트 N은 스텝 1~N의 모든 것을 담는다. 그 결과 직렬화 시간, 쓰기 증폭(write amplification), 중복 저장이 누적되어 저장량이 제곱으로 늘어난다 [src: delta-channels-evolving-agent-runtime].

`DeltaChannel`의 멘탈 모델은 "버전 관리 시스템의 커밋"에 가깝다. 일반 스텝에서는 그 스텝에 추가된 **diff(delta)만** 기록한다. 그리고 `snapshot_frequency=K` 스텝마다 한 번씩 전체 스냅샷을 써서 "복구 기준점"을 남긴다 [src: delta-channels-evolving-agent-runtime]. resume 시 런타임은 세션 처음부터 모든 delta를 재생할 필요 없이, 가장 가까운 스냅샷까지만(최대 K 스텝) 거슬러 올라가 거기서부터 delta를 접으면(fold) 된다. 이것이 resume 지연(latency)을 평탄하게 유지하는 비결이다 [src: delta-channels-evolving-agent-runtime].

근본 성장은 여전히 제곱이다(스냅샷이 K 스텝마다 발생하므로). 하지만 계수가 베이스라인의 ~1/K로 줄고, 실전 세션 길이에서는 O(N) delta 항이 지배하며, 재구성 비용이 K로 상한(bound)되므로 저장 절감은 사실상 공짜다 [src: delta-channels-evolving-agent-runtime]. 정확한 클래스 경로/시그니처는 베타(1.2 기준) API이므로 정본 확정은 공식 docs 캐싱 필요(discovery-only).

## 아키텍처 다이어그램 (mermaid/ascii)

전체 스냅샷 방식과 delta 방식의 체크포인트 레이아웃 대조:

```
[ Full-snapshot checkpointing ]   ── 매 스텝 전체 상태 직렬화
  ckpt1: [s1]
  ckpt2: [s1 s2]
  ckpt3: [s1 s2 s3]
  ckptN: [s1 s2 ... sN]           ── 누적 바이트 ∝ N²

[ Delta channels (snapshot_frequency=K) ]
  ckpt1: SNAPSHOT[s1]             ◄─ 복구 기준점
  ckpt2: Δ(s2)
  ckpt3: Δ(s3)
   ...   Δ(...)
  ckptK: SNAPSHOT[s1..sK]        ◄─ 다음 기준점 (최대 K 스텝마다)
  ckpt(K+1): Δ(s_{K+1})
                                  ── delta 항 O(N) 지배, 계수 ~1/K
```

resume 시 상태 재구성 경로:

```mermaid
flowchart LR
  R[resume 요청] --> F[가장 가까운 SNAPSHOT 탐색]
  F --> B["base = snapshot 값<br/>(또는 pre-delta plain 값)"]
  B --> W["그 이후 누적 writes 수집<br/>[w1, w2, ... wm]"]
  W --> RD["reducer(base, writes) 단일 호출<br/>batch fold"]
  RD --> S[재구성된 state]
  S --> C{현재 스텝이<br/>K 경계?}
  C -->|예| WS[새 SNAPSHOT 기록]
  C -->|아니오| WD[새 Δ 기록]
```

이 그림의 핵심은 "재구성 경로의 길이가 항상 ≤ K"라는 점이다. 그래서 세션이 아무리 길어져도 resume 지연이 평탄하게 유지된다 [src: delta-channels-evolving-agent-runtime].

## 코드 워크스루 (annotated)

먼저 임의의 상태 필드를 delta-backed로 선언하는 LangGraph 레벨 사용법이다. 아래 코드 바로 다음 산문에서 근거를 댄다.

```py
from typing_extensions import Annotated
from langgraph.channels.delta import DeltaChannel

def append(state: list[str], writes: list[list[str]]) -> list[str]:
    # batch fold: 마지막 load 이후 누적된 모든 writes를 한 번에 접는다
    return state + [item for batch in writes for item in batch]

class MyAgentState(TypedDict):
    items: Annotated[list[str], DeltaChannel(reducer=append, snapshot_frequency=50)]
```

이 패턴 — `Annotated[필드타입, DeltaChannel(reducer=..., snapshot_frequency=...)]` — 과 두 파라미터(`reducer`, `snapshot_frequency`)가 API 표면 변화의 전부이며, 기존 도구·interrupt 처리·time-travel은 그대로 동작한다 [src: delta-channels-evolving-agent-runtime]. `snapshot_frequency`의 기본값은 1000이고 `deepagents`는 50을 쓴다고 보고된다 [src: delta-channels-evolving-agent-runtime]. 정확한 import 경로/기본값은 베타 API이므로 공식 docs 캐싱 필요(discovery-only).

reducer 계약(contract)의 변화가 이 챕터에서 "딱 하나 제대로 해야 하는 것"이다. 구(舊) channel(`BinaryOperatorAggregate`)은 `reducer(existing, update)` 형태로 한 번에 하나의 update를 접었다. `DeltaChannel`은 마지막 load 이후 누적된 **모든 writes를 리스트로 한 번에** 넘긴다.

```py
# 구 계약: 한 번에 하나
def reducer(existing: T, update: T) -> T: ...

# 신 계약: 누적 writes 전체를 한 번에 (batch fold)
def reducer(state: T, writes: list[T]) -> T: ...

# 반드시 성립해야 하는 성질 (batching-invariance)
# reducer(reducer(state, [w1, w2]), [w3, w4]) == reducer(state, [w1, w2, w3, w4])
```

위 등식이 **batching-invariance**다. reducer는 순수 함수(pure function)여야 하고, writes를 어떻게 묶어 접든 재구성 결과가 동일해야 한다 [src: delta-channels-evolving-agent-runtime]. 이를 위반하면 delta channel 상태가 전체 스냅샷과 조용히(silently) 갈라지되, 오직 스냅샷 경계를 가로지르는 세션에서만 드러나기 때문에 디버깅이 악랄하다 [src: delta-channels-evolving-agent-runtime].

마이그레이션은 무손실이다. `DeltaChannel.from_checkpoint`가 `_DeltaSnapshot`이 아닌 평범한 상태 값을 만나면 그것을 base state로 그대로 쓰고, 업그레이드 후 첫 체크포인트부터 그 plain 값 위에 delta를 쌓기 시작한다 — 데이터 마이그레이션이 필요 없다 [src: delta-channels-evolving-agent-runtime].

## 결정 표 · Use-When / Avoid-When

| 상황 | 권고 | 근거 |
| --- | --- | --- |
| `messages`/`files`처럼 append-only로 길게 누적되는 필드 | **Use** DeltaChannel | 누적 필드가 O(N²) 폭증의 원천 [src: delta-channels-evolving-agent-runtime] |
| 수십~수백 스텝 도는 코딩/리서치 에이전트 | **Use** (deepagents v0.6은 기본 on) | 긴 메시지 히스토리 + filesystem offload가 정확히 이 문제의 상태 형태 [src: delta-channels-evolving-agent-runtime] |
| 짧고 단명(short-lived)한 에이전트 | Avoid / 불필요 | 전체 스냅샷도 "fine"하다 [src: delta-channels-evolving-agent-runtime] |
| reducer가 비결합적(non-associative)/비순수 | **Avoid until fixed** | batching-invariance 위반 시 조용한 상태 발산 [src: delta-channels-evolving-agent-runtime] |
| resume 지연을 더 낮추고 싶다 | `snapshot_frequency` ↓ | K↓ = delta 재생 ↓, 단 저장 절감 ↓ [src: delta-channels-evolving-agent-runtime] |
| 저장 절감을 극대화하고 싶다 | `snapshot_frequency` ↑ | K↑ = full write ↓ = 절감 ↑, 단 resume 시 delta 재생 ↑ [src: delta-channels-evolving-agent-runtime] |
| 기존 pre-delta 스레드 보유 | 그대로 업그레이드 | 마이그레이션 불필요, plain 값을 base로 사용 [src: delta-channels-evolving-agent-runtime] |

핵심 트레이드오프 축은 단 하나, `snapshot_frequency=K`다. K는 "resume 지연 ↔ 저장 절감"의 다이얼이며, 절감비의 이론적 천장은 ~K×다 [src: delta-channels-evolving-agent-runtime].

## Failure Modes & Troubleshooting

- **조용한 상태 발산(silent divergence)**: 가장 위험한 실패. reducer가 batching-invariant하지 않으면 delta 재구성 결과가 전체 스냅샷과 달라진다. 증상은 "스냅샷 경계를 넘는 긴 세션에서만" 나타나 재현이 어렵다 [src: delta-channels-evolving-agent-runtime]. 진단: reducer에 대해 `reducer(reducer(s,[a,b]),[c,d]) == reducer(s,[a,b,c,d])` 속성 테스트(property test)를 작성. 부수효과/외부 I/O/비결정성을 reducer에서 제거.
- **resume가 느리다**: `snapshot_frequency`가 너무 커서 가장 가까운 스냅샷까지 거리가 길고 delta 재생량이 큰 경우. K를 낮춰 기준점 밀도를 높인다 [src: delta-channels-evolving-agent-runtime].
- **저장 절감이 기대보다 작다**: 절감비는 turn 수에 따라 점근적으로 ~K×에 수렴하며 짧은 세션에서는 낮다(보고: 10턴 6×, 500턴 41×) [src: delta-channels-evolving-agent-runtime]. 짧은 세션이라면 정상이며, K를 올리면 천장이 올라간다.
- **마이그레이션 우려**: pre-delta 스레드가 깨질까 걱정될 때 — 깨지지 않는다. plain 값이 base로 사용되고 이후부터 delta가 쌓인다 [src: delta-channels-evolving-agent-runtime].
- **벤치 수치 해석**: 본문의 5.3GB→129MB(41×), 4GB→<110MB 등은 모두 mocked 워크로드·`InMemorySaver`·결정적 mock model 기반의 **보고된 결과(reported)**다 [src: delta-channels-evolving-agent-runtime]. 실 LLM·실 saver에서의 절댓값은 환경에 따라 다르다.

## Worked Example

내 가게 매니저(Store OS) 맥락에서, 매장 운영 분석 에이전트가 한 오후 동안 200턴을 돌며 매출 CSV·재고 파일을 읽고 쓰는 멀티파일 세션을 가정하자. 이는 본문 Workload B(turn당 2×8KB 파일 쓰기 + 1×5KB 검색 결과, 5턴마다 100KB 대형 검색 결과)와 같은 상태 형태다 [src: delta-channels-evolving-agent-runtime].

1. **문제 발생**: 전체 스냅샷 방식에서 이 세션은 200턴 만에 5.3GB를 saver에 직렬화한다 — "현실적인 한 오후의 작업" 분량이다 [src: delta-channels-evolving-agent-runtime].
2. **offload 동작**: 주기적 대형 검색 결과가 `FilesystemMiddleware`의 20k-token eviction 임계를 넘어 `messages`에서 `files`로 offload된다(토큰 근사는 `total_message_chars / 4`) [src: delta-channels-evolving-agent-runtime]. 메모리 정책 정본은 Part 5, deepagents 내부 압축은 CH-22 참조.
3. **delta 적용**: `deepagents v0.6`에서 `messages`/`files` 모두 delta-channel-backed(기본 on, 설정 불필요)이므로 같은 200턴이 129MB로 떨어진다 — 41× 절감 [src: delta-channels-evolving-agent-runtime].
4. **resume 검증**: 매니저가 HITL 승인 대기 중 세션을 중단했다 재개하면, 런타임은 가장 가까운 스냅샷(≤ K=50 스텝)까지만 거슬러 delta를 접어 상태를 복원한다. interrupt 처리와 time-travel은 그대로 작동한다 [src: delta-channels-evolving-agent-runtime].
5. **튜닝**: 이 워크로드가 자주 중단·재개된다면 `snapshot_frequency`를 50보다 낮춰 resume를 더 빠르게, 저장 우선이면 높여 절감을 키운다 [src: delta-channels-evolving-agent-runtime].

결과적으로, 권한·격리 같은 불변식은 그대로 두고(체크포인트 표현만 바뀜) 장기 세션의 저장 비용만 ~1/K로 누른다. 이 chapter의 수치는 모두 보고된 벤치이며, 정확한 API 시그니처는 공식 docs 캐싱 필요(discovery-only).

## 근거 (Sources)
- [src: delta-channels-evolving-agent-runtime]
