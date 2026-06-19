```json
{
  "id": "HB-80-enterprise-routing-nvidia",
  "title": "(부록) Enterprise 라우팅: NVIDIA Nemotron 티어링·NIM",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-09",
  "chapter": "CH-80",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/nvidia-enterprise/article.md",
      "url": "https://www.langchain.com/blog/nvidia-enterprise",
      "title": "nvidia-enterprise",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) Enterprise 라우팅: NVIDIA Nemotron 티어링·NIM

이 부록은 "에이전트 한 그래프 안에서 어떤 노드는 작고 빠른 모델로, 어떤 노드는 크고 똑똑한 모델로 라우팅한다"는 enterprise 운영 패턴을 다룬다. 근거는 LangChain이 NVIDIA와 발표한 enterprise agentic 플랫폼 발표문 하나이며, 이 문서는 정규(normative) API 명세가 아니라 아키텍처·운영 패턴의 증거로만 쓴다 [src: nvidia-enterprise]. 즉 여기서 설명하는 모델 티어 구분, NIM 배포, 컴파일타임 가속, LangSmith로의 텔레메트리 통합은 "이런 모양으로 묶인다"는 패턴 수준의 사실이고, 정확한 클래스명·함수 시그니처·CLI 플래그는 공식 docs 캐싱이 필요한 discovery-only 항목으로 명시한다. 모델 게이트웨이의 일반론(라우터/폴백/예산)은 Part 9 본문 챕터들에서 다루므로 여기서는 NVIDIA 스택에 특화된 부분만 깊게 본다.

## 핵심 개념 (Mental Model)

핵심 직관은 단 하나다. **"모델은 task별로 right-size 한다."** 발표문은 Nemotron 모델 패밀리를 세 티어로 제시한다: Nano(30B/3B active), Super(약 100B/10B active), Ultra(약 500B/50B active). 같은 에이전트를 세 티어에 걸쳐 벤치마크해 정확도·지연·비용의 trade-off를 측정하고, task별로 알맞은 모델을 고른다는 것이 이 부록의 중심 개념이다 [src: nvidia-enterprise]. 여기서 "3B/10B/50B active"는 MoE(Mixture-of-Experts)에서 토큰당 실제로 활성화되는 파라미터 수를 가리키며, Super는 MoE 구조 덕분에 단일 GPU에서 비용 효율적으로 배포된다고 보고된다 [src: nvidia-enterprise].

티어링을 운영 가능하게 만드는 네 개의 기둥이 있다. 첫째, **빌드** 계층은 LangGraph(상태 기반 멀티 에이전트 오케스트레이션 런타임)와 Deep Agents(task planning·sub-agent·장기 메모리·컨텍스트 관리 harness)이며, 여기에 NeMo Agent Toolkit이 기존 LangGraph 에이전트를 최소 코드 변경으로 온보딩한다 [src: nvidia-enterprise]. Deep Agents의 런타임 메커니즘 정본은 Part 3, 메모리 정책 정본은 Part 5이므로 이 부록은 cross-ref만 한다. 둘째, **가속** 계층은 노드 로직이나 그래프 엣지를 바꾸지 않고 컴파일타임에 적용되는 NVIDIA 최적화다. 셋째, **배포** 계층은 NIM microservices와 GPU 클러스터 사이징이다. 넷째, **관측/평가** 계층은 LangSmith와 NeMo Agent Toolkit의 텔레메트리 통합이다.

가속 계층에서 두 기법을 알아두면 라우팅 mental model이 완성된다. **Parallel execution**은 서로 독립인 노드를 자동 식별해 동시에 실행해 순차 병목을 제거한다. **Speculative execution**은 conditional edge의 양쪽 분기를 동시에 실행해 두고, 라우팅 조건이 확정되면 틀린 분기를 폐기한다 [src: nvidia-enterprise]. 후자는 "라우팅 결정이 늦게 확정될 때 결정 대기 비용을 GPU 여유 용량으로 사서 지연을 줄인다"는 거래다 — 즉 비용을 써서 latency를 산다. 이 두 기법 모두 "그래프 구조는 그대로, 실행 전략만 컴파일타임에 교체"라는 점이 핵심이다 [src: nvidia-enterprise].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph BUILD["빌드 (Part 3/5 정본)"]
        LG["LangGraph 런타임\n(stateful orchestration)"]
        DA["Deep Agents harness\n(planning/sub-agent/memory)"]
        NAT["NeMo Agent Toolkit\n(온보딩·MCP/A2A)"]
        DA --> LG
        NAT --> LG
    end
    subgraph ROUTE["task별 모델 티어링"]
        R{"task 분류\n(난이도·예산)"}
        R -->|간단/대량| NANO["Nemotron 3 Nano\n30B / 3B active"]
        R -->|중간| SUPER["Nemotron 3 Super\n~100B / 10B active (MoE, 단일 GPU)"]
        R -->|복잡/장기추론| ULTRA["Nemotron 3 Ultra\n~500B / 50B active"]
    end
    subgraph ACCEL["컴파일타임 가속 (그래프 불변)"]
        PAR["parallel execution\n(독립 노드 동시 실행)"]
        SPEC["speculative execution\n(분기 동시 실행 후 폐기)"]
    end
    subgraph DEPLOY["배포"]
        NIM["NIM microservices\n(cloud/on-prem/hybrid)"]
        SIZE["GPU 클러스터 사이징\n(부하 프로파일→HW 예측)"]
    end
    subgraph OBSERVE["관측·평가·가드레일"]
        LS["LangSmith\n(트레이싱·비용/지연·eval)"]
        GR["NeMo Guardrails\n(content safety/policy)"]
    end
    LG --> R
    NANO --> ACCEL
    SUPER --> ACCEL
    ULTRA --> ACCEL
    ACCEL --> NIM
    NIM --> SIZE
    NIM --> LS
    NAT -.telemetry export.-> LS
    LG --> GR
```

위 그림에서 점선(`telemetry export`)이 이 통합의 차별점이다: NeMo Agent Toolkit의 observability가 토큰 단위 타이밍·throughput 같은 인프라 레벨 프로파일을 LangSmith로 native export 하여, 애플리케이션 레벨 트레이싱과 한 화면에 합쳐진다 [src: nvidia-enterprise].

## 코드 워크스루 (annotated)

아래는 "task별 티어 라우팅"을 LangGraph conditional edge로 표현한 **개념 예시**다. 실제 NVIDIA 통합의 정확한 import 경로·provider 클래스명·인자는 공식 docs 캐싱이 필요한 discovery-only이므로, 여기서는 일반 LangGraph 패턴으로 구조만 보여준다.

```python
# 개념 예시 — 정확한 NVIDIA provider 시그니처는 discovery-only(공식 docs 캐싱 필요)
from langgraph.graph import StateGraph, END

# 세 티어를 task별로 매핑. 모델 핸들 생성 방식은 공식 docs 확인 필요.
TIERS = {
    "nano":  make_model("nemotron-3-nano"),   # 30B / 3B active
    "super": make_model("nemotron-3-super"),  # ~100B / 10B active (MoE)
    "ultra": make_model("nemotron-3-ultra"),  # ~500B / 50B active
}

def classify(state) -> str:
    # 난이도·예산·SLA로 티어 선택. 룰엔진/분류기 결정은 결정론적으로.
    if state["budget_tier"] == "bulk":     return "nano"
    if state["needs_long_reasoning"]:      return "ultra"
    return "super"

def run_tier(tier):
    def node(state):
        out = TIERS[tier].invoke(state["messages"])
        return {"messages": state["messages"] + [out]}
    return node

g = StateGraph(dict)
for t in TIERS:
    g.add_node(t, run_tier(t))
# conditional edge: classify의 반환 라벨이 곧 실행 노드
g.add_conditional_edges("__start__", classify, {t: t for t in TIERS})
for t in TIERS:
    g.add_edge(t, END)
app = g.compile()  # 가속 전략은 컴파일타임에 적용된다(노드/엣지 불변)
```

여기서 두 가지를 산문으로 짚는다. 첫째, `classify`가 반환하는 라벨이 곧 라우팅 결정이며, speculative execution은 바로 이 conditional edge의 분기를 미리 동시에 돌려 두는 최적화로 이해하면 된다 [src: nvidia-enterprise]. 둘째, `compile()` 시점에 가속 전략이 적용된다는 점이 중요하다 — 발표문은 NVIDIA 최적화가 "노드 로직이나 그래프 엣지 변경 없이 컴파일타임에 적용"된다고 명시하므로, 위 그래프 정의는 그대로 두고 실행 엔진만 교체되는 모델이다 [src: nvidia-enterprise]. 가드레일은 별도로 NeMo Guardrails가 out-of-the-box로 LangChain과 통합되어 content safety/policy를 use case별로 강제한다 [src: nvidia-enterprise]. autonomy guardrails의 강제는 프롬프트가 아니라 코드/정책으로 한다는 원칙은 본 레포 SSOT를 따른다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use-When (이 패턴 채택) | Avoid-When (다른 길) |
|---|---|---|
| task별 티어링 | task별 정확도/지연/비용 trade-off가 실제로 다르고, 대량 task가 작은 모델로 충분할 때 [src: nvidia-enterprise] | 모든 호출이 동질이고 단일 모델로 SLA가 충족될 때 — 라우팅 복잡도만 늘어남 |
| Nemotron Super(MoE) | 단일 GPU에서 비용 효율 배포가 목표이고 중간 난이도 task가 다수일 때 [src: nvidia-enterprise] | 초저지연·초소형 엣지 추론이 필요할 때(Nano가 적합) |
| Nemotron Ultra | 장기추론·복잡 의사결정 품질이 비용보다 우선일 때 [src: nvidia-enterprise] | 비용/지연이 빡빡한 대량 경로 — Ultra 남용은 예산 폭발 |
| speculative execution | 라우팅 조건이 늦게 확정되고 GPU 여유 용량이 있어 latency를 사고 싶을 때 [src: nvidia-enterprise] | GPU가 포화 상태거나 분기 실행에 부작용(side effect)이 있을 때 |
| NIM microservices | cloud/on-prem/hybrid에 걸쳐 일관 배포와 높은 throughput이 필요할 때 [src: nvidia-enterprise] | NVIDIA GPU 생태계를 안 쓰거나 vendor 종속을 피해야 할 때 |
| NeMo↔LangSmith 통합 텔레메트리 | 인프라 레벨 프로파일과 앱 레벨 트레이싱을 한 화면에서 봐야 할 때 [src: nvidia-enterprise] | LangSmith를 안 쓰거나 별도 관측 스택이 이미 정착했을 때 |

벤더가 보고한 수치는 그대로 "보고된 결과"로만 읽는다: NIM은 표준 배포 대비 최대 2.6배 높은 throughput을 보고하며, AI-Q Blueprint는 deep research 벤치마크 1위로 보고된다 [src: nvidia-enterprise]. 이 수치들은 독립 검증 없이 normative하게 인용하지 않는다.

## Failure Modes & Troubleshooting

- **Ultra 남용으로 예산 폭발.** 분류기가 안전빵으로 상위 티어를 고르면 비용이 폭발한다. 증상은 LangSmith의 비용/지연 모니터링에서 Ultra 호출 비율 급등으로 잡힌다 [src: nvidia-enterprise]. 처방: `classify`의 기본값을 Super로 두고 Ultra는 명시적 조건에서만 진입.
- **speculative execution의 side effect.** 분기를 동시에 실행하므로, 폐기될 분기가 외부 쓰기(주문 생성·결제)를 수행하면 중복/유령 부작용이 생긴다. 처방: 투기 실행 경로의 노드는 순수(read-only)하게 유지하고, write-path는 라우팅 확정 후 단일 분기에서만 실행. 멱등성은 outbox로 강제(본 레포 PLAN_06 정렬).
- **parallel execution 가정 위반.** "독립"으로 자동 식별된 노드가 실은 공유 상태를 변경하면 경쟁 조건이 난다. 처방: 노드 간 상태 의존을 엣지로 명시해 자동 병렬화가 잘못 묶지 않게 한다.
- **티어 간 동작 불일치.** Nano에서 통과하던 프롬프트가 Ultra에서 다른 포맷을 내는 등 모델 교체 시 회귀가 난다. 처방: 같은 에이전트를 세 티어에 걸쳐 벤치마크하고 multi-turn eval로 trajectory를 점수화한다 [src: nvidia-enterprise]. eval 메커니즘 정본은 Part 8.
- **GPU 사이징 추정 오차.** 단일 사용자 기준으로 잡으면 수천 동시 세션에서 무너진다. 처방: NeMo Agent Toolkit의 GPU 클러스터 사이징 계산기로 부하 하에서 워크플로를 프로파일해 HW 요구량을 예측한다 [src: nvidia-enterprise]. 정확한 계산기 사용법은 discovery-only.
- **텔레메트리 단절.** NeMo의 인프라 프로파일이 LangSmith로 export되지 않으면 토큰 단위 타이밍과 앱 트레이스가 분리되어 원인 추적이 끊긴다. 처방: native export 설정을 확인(정확한 설정 키는 discovery-only) [src: nvidia-enterprise].

## Worked Example

매장 운영 OS의 "재고 이상 감지→대응 제안" 루프를 티어링한다고 하자. 단계별로 보면: (1) 매 분 들어오는 POS 라인 정규화·이상치 1차 필터는 대량·단순이므로 **Nano**로 보낸다 — 토큰당 active 3B로 충분하고 비용이 싸다 [src: nvidia-enterprise]. (2) "이 이상이 진짜 결품 위험인가"를 판단하는 중간 추론은 **Super**로 보낸다. MoE라 단일 GPU에서 돌고 정확도가 한 단계 높다 [src: nvidia-enterprise]. (3) "다음 주 발주량·대체 메뉴·가격 조정까지 묶은 장기 의사결정"은 드물지만 품질이 매출에 직결되므로 **Ultra**로 보낸다 [src: nvidia-enterprise].

라우팅은 `classify`가 `budget_tier`와 `needs_long_reasoning`으로 결정한다. 이상 필터 다수 노드는 서로 독립이라 parallel execution이 자동으로 동시 실행해 순차 병목을 없앤다 [src: nvidia-enterprise]. "결품 위험 여부"가 conditional edge라면, 위험/비위험 양쪽 후속 분기를 speculative execution으로 미리 돌려 두었다가 판정이 확정되면 틀린 분기를 버려 지연을 줄인다 — 단, 발주 같은 write-path는 폐기 분기에 절대 두지 않는다 [src: nvidia-enterprise]. 배포는 NIM으로 on-prem GPU에 올려 throughput을 확보하고(보고된 최대 2.6배), 출시 전 GPU 사이징 계산기로 동시 세션 수에 맞춰 HW를 예측한다 [src: nvidia-enterprise]. 운영 중에는 LangSmith가 비용/지연을 모니터링하고 multi-turn eval로 "발주 제안 trajectory"의 task completion·decision quality를 점수화하며, NeMo의 토큰 단위 프로파일이 같은 화면에 합쳐진다 [src: nvidia-enterprise]. content safety는 NeMo Guardrails가 use case별로 강제한다 [src: nvidia-enterprise]. 결과적으로 같은 그래프에서 99%의 호출은 Nano/Super로 저렴하게, 1%의 고가치 결정만 Ultra로 비싸게 처리하는 right-sizing이 성립한다.

## 근거 (Sources)
- [src: nvidia-enterprise]
