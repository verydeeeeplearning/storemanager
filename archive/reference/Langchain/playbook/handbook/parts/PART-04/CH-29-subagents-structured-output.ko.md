```json
{
  "id": "HB-29-subagents-structured-output",
  "title": "Subagents 심화: 구조화 출력 계약·병렬 실행(GTM Agent)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-04",
  "chapter": "CH-29",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-langchains-gtm-agent/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-langchains-gtm-agent",
      "title": "how-we-built-langchains-gtm-agent",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/choosing-the-right-multi-agent-architecture/article.md",
      "url": "https://www.langchain.com/blog/choosing-the-right-multi-agent-architecture",
      "title": "choosing-the-right-multi-agent-architecture",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Subagents 심화: 구조화 출력 계약·병렬 실행(GTM Agent)

Subagents 패턴은 CH-28에서 다룬 기본 위임 메커니즘을 넘어, "출력 스키마를 계약(contract)으로 박제하고 N개를 병렬로 돌리는" 단계에서 진짜 가치를 낸다. 이 챕터는 LangChain이 자사 GTM(go-to-market) 에이전트를 프로덕션에 올리며 채택한 패턴 — 제약된 도구 집합 + 구조화 출력 스키마를 가진 compiled subagent를 account마다 하나씩 spawn해 병렬 실행하는 — 을 정본으로 삼아, 왜 이 조합이 context 격리·예측 가능성·수평 확장을 동시에 사는지 해부한다. 멀티에이전트 아키텍처 선택의 큰 그림(언제 subagents를 쓰고 언제 피하나)은 두 번째 소스로 보강한다.

## 핵심 개념 (Mental Model)

세 가지 축을 동시에 잡아야 이 패턴이 이해된다.

**1) 출력 스키마 = main agent와의 계약(contract).** 보통 subagent를 "도구를 더 잘 쓰는 하위 에이전트"로만 생각하지만, GTM 에이전트의 account intelligence는 각 subagent에 *structured output schema*를 부여해 그 스키마 자체를 parent와의 계약으로 사용한다. sales research subagent는 Apollo·Exa·BigQuery에 접근해 구조화된 prospect/market context를 반환하고, deployed engineer subagent는 Salesforce·Gong·support 도구로 usage trend·open ticket·expansion signal을 반환한다 [src: how-we-built-langchains-gtm-agent]. parent는 자유 텍스트를 파싱하는 대신 스키마 필드를 읽으므로, downstream 로직이 깨지지 않는다.

**2) 제약된 도구 집합 = 격리(isolation).** subagent마다 도구를 다르게 잠근다. parent는 account당 subagent를 하나씩 spawn하며 도구를 격리 상태로 유지하고 출력을 예측 가능하게 만든다 [src: how-we-built-langchains-gtm-agent]. 이는 아키텍처 일반론과 정합한다: subagents 패턴에서 supervisor가 specialized subagent를 도구처럼 호출하고, subagent는 stateless로 남아 강한 context 격리를 제공한다 [src: choosing-the-right-multi-agent-architecture].

**3) 독립 실행 = 병렬화(parallelization).** subagent가 독립적으로 돌기 때문에 병렬 실행할 수 있다 [src: how-we-built-langchains-gtm-agent]. 일반론에서도 subagents의 핵심 강점은 별도 context window로 작업을 분산해 단일 에이전트가 못 하는 병렬 추론을 가능케 한다는 점이다. 보고된 결과로는 Claude Opus 4 lead + Sonnet 4 subagent 구성이 단일 Opus 4 대비 내부 research eval에서 90.2% 더 나은 성능을 냈다 [src: choosing-the-right-multi-agent-architecture].

핵심 trade-off는 비용/지연이다. subagents는 결과가 main agent를 통해 다시 흘러야 하므로 상호작용당 모델 호출이 한 번 더 붙는다 [src: choosing-the-right-multi-agent-architecture]. 즉 이 패턴은 "single request 효율"을 포기하고 "격리 + 병렬 + 계약 안정성"을 사는 거래다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    T[Salesforce/BigQuery 주간 트리거] --> M[Main Agent supervisor]
    M -->|spawn per account, 병렬| S1[Sales Research Subagent<br/>tools: Apollo, Exa, BigQuery<br/>schema: prospect/market ctx]
    M -->|spawn per account, 병렬| S2[Sales Research Subagent<br/>account #2]
    M -->|spawn per account, 병렬| S3[Deployed-Eng Subagent<br/>tools: Salesforce, Gong, support<br/>schema: usage/tickets/expansion]
    S1 -->|structured output 계약| M
    S2 -->|structured output 계약| M
    S3 -->|structured output 계약| M
    M --> R[리포트 합성: sales / deployed-eng 청중별]
```

도구 격리와 계약 경계를 ASCII로 보면:

```
 main agent (context 보유, 라우팅)
   │  spawn(account_i)  ──────────────►  ┌───────────────────────────┐
   │                                     │ subagent  (stateless)      │
   │  ◄─── structured schema (계약) ───  │  • 제약된 tool set         │
   │                                     │  • 격리된 context window   │
   │  spawn(account_j)  ──────────────►  └───────────────────────────┘
   │                                     ┌───────────────────────────┐
   └  (병렬 fan-out, 독립 실행)          │ subagent  (account_j)      │
                                         └───────────────────────────┘
```

이 fan-out/fan-in 형태는 일반론의 subagants 그림과 일치한다: 모든 라우팅이 main agent를 통과하고, main이 여러 subagent를 병렬로 invoke할 수 있다 [src: choosing-the-right-multi-agent-architecture].

## 코드 워크스루 (annotated)

아래는 패턴을 드러내는 의사코드다. 정확한 클래스/함수 시그니처(예: deepagents의 subagent 정의 API, structured output 바인딩 방식)는 이 소스에 명시되지 않으므로 **공식 docs 캐싱 필요(discovery-only)** 로 표시한다 — `docs.langchain.com`의 subagents/deepagents 페이지가 정본 API다.

```python
# 1) subagent를 "제약된 도구 + 출력 스키마"로 컴파일한다.
#    schema 자체가 parent와의 계약이다.
class ProspectMarketContext(Schema):   # structured output 계약
    account_id: str
    expansion_signals: list[str]
    suggested_contact: str

sales_research = compile_subagent(
    tools=[apollo, exa, bigquery],        # 격리된 도구 집합
    output_schema=ProspectMarketContext,  # 계약
)

class UsageHealth(Schema):
    account_id: str
    usage_trend: str
    open_tickets: list[str]
    renewal_risk: bool

deployed_eng = compile_subagent(
    tools=[salesforce, gong, support],
    output_schema=UsageHealth,
)
```

위 두 subagent는 서로 다른 도구와 서로 다른 스키마를 가진다 — sales는 prospect/market context를, deployed-eng는 usage/ticket/expansion을 반환한다 [src: how-we-built-langchains-gtm-agent].

```python
# 2) main agent는 account마다 subagent를 하나씩 spawn하고
#    병렬로 결과(계약 객체)를 모은다.
def run_account_intelligence(accounts):
    results = parallel_map(           # 독립 실행 → 병렬화
        lambda acct: sales_research.invoke(acct),
        accounts,
    )
    # parent는 자유 텍스트가 아니라 스키마 필드를 읽는다 → 예측 가능
    return synthesize_report(results)  # 청중(sales / deployed-eng)별 합성
```

병렬 map은 "subagent가 독립적으로 돌기 때문에 병렬 실행 가능"이라는 속성에 직접 대응하며, 수평 확장과 durable execution은 플랫폼(LangSmith Deployment)이 맡는다 [src: how-we-built-langchains-gtm-agent]. 이 플랫폼 운영 측면(managed deploy/fleet/scaling)의 정본은 Part 10이며, 여기서는 런타임 메커니즘만 다룬다.

스키마를 계약으로 못 박는 이유는 multi-domain 시나리오의 효율 때문이다. 보고된 분석에서 multi-domain query 시 각 subagent가 격리된 context로만 작동해, Subagents가 Skills 대비 약 67% 적은 토큰을 처리했다 [src: choosing-the-right-multi-agent-architecture]. 계약이 좁을수록 격리가 단단하고 토큰 누수가 줄어든다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 판단 | 근거 |
| --- | --- | --- |
| 서로 다른 도메인(calendar/email/CRM 등)을 병렬로 돌려야 함 | **Use Subagents** | subagents는 distinct domain + 병렬 실행에 최적 [src: choosing-the-right-multi-agent-architecture] |
| account/엔티티마다 동일 작업을 fan-out, 출력이 예측 가능해야 함 | **Use Subagents + 스키마 계약** | account당 spawn, 도구 격리, 구조화 출력으로 예측성 확보 [src: how-we-built-langchains-gtm-agent] |
| 큰/들쭉날쭉한 context 도메인, 토큰 누수 방지가 중요 | **Use Subagents** | 격리로 multi-domain에서 ~67% 토큰 절감(reported) [src: choosing-the-right-multi-agent-architecture] |
| 단일 one-shot 요청(예: "buy coffee") | **Avoid (오버헤드)** | 결과가 main을 거쳐 호출 1회 추가 [src: choosing-the-right-multi-agent-architecture] |
| 같은 요청 반복, 대화 context 재사용으로 비용 절감하고 싶음 | **Avoid → Skills/Handoffs 고려** | stateful 패턴이 반복 요청서 40-50% 호출 절감(reported) [src: choosing-the-right-multi-agent-architecture] |
| subagent가 사용자와 직접 대화해야 함 | **Avoid** | subagents는 direct user interaction 약함(⭐ 1) [src: choosing-the-right-multi-agent-architecture] |
| 단일 에이전트 + 좋은 도구로 충분한 작업 | **Avoid (먼저 단일부터)** | 단일 에이전트가 더 단순·디버그 쉬움, 한계 도달 시 graduate [src: choosing-the-right-multi-agent-architecture] |

다른 세 패턴(Skills / Handoffs / Router)과의 분기 기준은 CH-30 계열에서 다룬다. Skills 정본은 CH-82, durable execution/checkpoint 정본은 CH-11, streaming은 CH-12를 참조.

## Failure Modes & Troubleshooting

- **계약 drift(스키마 불일치).** subagent가 스키마 밖 자유 텍스트를 끼워 넣으면 parent 합성이 깨진다. 방어: 출력 스키마를 좁고 명시적으로 두고, eval에서 rule-based assertion으로 "right tools, right order, no duplicate"를 검사한다. GTM 팀은 rule-based assertion + LLM judge를 CI eval suite로 돌리고, 설명되지 않는 행동 drift를 버그로 취급한다 [src: how-we-built-langchains-gtm-agent].
- **불필요한 subagent 남용으로 인한 지연/비용.** subagents는 결과가 main을 거쳐 호출이 1회 추가되므로, single/repeat 요청에 쓰면 손해다 [src: choosing-the-right-multi-agent-architecture]. 방어: 단일 에이전트로 시작하고, 도구를 먼저 추가하고, 명확한 한계에 도달했을 때만 multi-agent로 승격한다 [src: choosing-the-right-multi-agent-architecture].
- **도구 격리 누수.** 한 subagent에 과한 도구를 주면 격리 이점이 사라지고 토큰이 부푼다. 방어: subagent별 도구 집합을 최소화(sales=Apollo/Exa/BigQuery, deployed-eng=Salesforce/Gong/support)해 도구를 격리 상태로 유지한다 [src: how-we-built-langchains-gtm-agent].
- **input 크기 spike로 인한 컨텍스트 폭발.** meeting/CRM/web 데이터는 크기·구조가 크게 변동한다. GTM 팀은 큰 도구 결과가 가상 파일시스템으로 자동 offload되는 deep agents 하네스를 써서 자체 truncation/retrieval 레이어를 만들지 않았다 [src: how-we-built-langchains-gtm-agent]. deepagents 하네스 내부 압축 정책의 정본은 CH-22.
- **회귀를 늦게 발견.** prompt 수정·모델 교체 후 품질이 슬며시 떨어진다. 방어: 코드 전에 success 정의와 시나리오 라이브러리부터 만들고 eval을 처음부터 셋업한다 — GTM 팀은 이를 나중에 retrofit하지 않은 것이 회귀 포착에 결정적이었다고 보고한다 [src: how-we-built-langchains-gtm-agent]. eval 메커니즘 정본은 Part 8.
- **direct user interaction 기대.** subagents에 사용자와 직접 대화를 시키면 패턴이 어긋난다(⭐ 1) [src: choosing-the-right-multi-agent-architecture]. 그런 요구는 handoffs/skills로 푼다.

## Worked Example

**문제:** rep 한 명이 50~100개 account를 소유하면서 expansion 기회와 deal risk를 놓친다 [src: how-we-built-langchains-gtm-agent]. 주간으로 account별 인텔리전스를 만들고 싶다.

**설계(이 챕터 패턴 적용):**
1. 매주 월요일, main agent가 Salesforce와 BigQuery에서 데이터를 끌어온다 [src: how-we-built-langchains-gtm-agent].
2. account마다 subagent를 하나씩 spawn한다. 청중이 sales면 `sales_research`(Apollo/Exa/BigQuery), deployed-eng면 `deployed_eng`(Salesforce/Gong/support)를 고른다. 두 청중은 보는 데이터 포인트가 다르므로 리포트를 청중별로 맞춘다 [src: how-we-built-langchains-gtm-agent].
3. subagent들은 독립 실행 → 병렬로 fan-out. 각자 구조화 스키마(expansion signal, executive move, package install spike, usage trend, renewal risk 등)를 반환한다 [src: how-we-built-langchains-gtm-agent].
4. main agent가 계약 객체들을 모아 청중별 리포트로 합성한다. 수평 확장·durable execution은 LangSmith Deployment가 맡아 볼륨이 커져도 안정적이다 [src: how-we-built-langchains-gtm-agent].

**왜 subagents인가(다른 패턴 대비):** account는 distinct domain의 fan-out이고 병렬 실행이 필요하다 — 결정 표에서 바로 Subagents로 매핑되는 케이스다 [src: choosing-the-right-multi-agent-architecture]. Skills는 단일 대화에 context를 누적해 토큰이 부풀고, Handoffs는 순차 실행이라 동시 다중 account를 못 돌린다 [src: choosing-the-right-multi-agent-architecture].

**우리 가게 매니저(Store OS)로의 전이:** 동일 골격을 "매장(store)당 subagent fan-out"으로 옮길 수 있다. 매출/재고/리뷰 도메인별로 도구를 격리한 subagent를 매장마다 spawn해 주간 운영 리포트를 병렬 생성하고, 출력 스키마를 계약으로 고정해 대시보드가 안정적으로 렌더하게 한다. 단, 이는 보고된 GTM 사례에서 끌어온 아키텍처 패턴일 뿐 normative API가 아니며, 권한·테넌트 격리는 프롬프트가 아니라 코드/테스트(SPEC §5.1)로 강제해야 한다. 정확한 subagent 정의/스키마 바인딩 시그니처는 공식 docs 캐싱 필요(discovery-only).

## 근거 (Sources)
- [src: how-we-built-langchains-gtm-agent]
- [src: choosing-the-right-multi-agent-architecture]
