```json
{
  "id": "HB-45-lethal-trifecta-rule-of-two",
  "title": "Lethal Trifecta·Rule of Two: 공격 표면 좁히기",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-45",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-choose-the-right-sandbox-for-your-agent/article.md",
      "url": "https://www.langchain.com/blog/how-to-choose-the-right-sandbox-for-your-agent",
      "title": "how-to-choose-the-right-sandbox-for-your-agent",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Lethal Trifecta·Rule of Two: 공격 표면 좁히기

에이전트에게 코드를 쓰고 실행할 권한을 주는 것은 가장 가치가 큰 능력 중 하나지만, 동시에 데이터와 시스템에 대한 가장 직접적인 위협 통로다 [src: how-to-choose-the-right-sandbox-for-your-agent]. 이 챕터는 그 위협을 분석하는 두 개의 사고 도구 — **Lethal Trifecta**(치명적 3요소)와 **Rule of Two**(2의 규칙) — 를 다룬다. 둘은 "프롬프트 인젝션을 완벽히 막을 수 없다"는 전제 위에서, 공격이 성공하더라도 피해가 발생할 수 있는 *조건의 조합*을 줄여 공격 표면을 좁히는 설계 원칙이다. 우리 제품(내 가게 매니저) 맥락에서는 권한·격리·룰엔진을 프롬프트가 아니라 코드/테스트로 강제한다는 SPEC §5.1 원칙과 정확히 같은 방향을 가리킨다.

## 핵심 개념 (Mental Model)

**Lethal Trifecta**는 Simon Willison이 정리한 세 조건이다. 셋이 *동시에 참*일 때, 공격자가 프롬프트 인젝션을 통해 에이전트로부터 데이터를 탈취할 수 있다 [src: how-to-choose-the-right-sandbox-for-your-agent]:

1. **민감 데이터 접근** (Access to sensitive data)
2. **신뢰할 수 없는 콘텐츠 노출** (Exposure to untrusted content)
3. **외부로 통신할 능력** (Ability to communicate externally)

핵심 통찰은 *각 요소 자체는 위험이 아니라는 점*이다. 위험은 세 요소의 **교집합**에서만 폭발한다. 민감 데이터를 읽되 외부로 나가는 통로가 없으면 탈취가 불가능하다. 외부로 자유롭게 통신하되 민감 데이터에 닿지 못하면 새어나갈 것이 없다. 신뢰할 수 없는 콘텐츠(엔드유저 입력, 외부 MCP 서버 응답, 서드파티가 작성한 skill 등)에 노출되더라도 나머지 둘이 끊겨 있으면 인젝션은 무해해진다 [src: how-to-choose-the-right-sandbox-for-your-agent].

**Rule of Two**는 Meta가 이 분석에서 도출한 운영 규칙이다: *세 조건이 모두 성립하면 에이전트를 완전 자율(fully autonomous)로 실행해서는 안 된다* [src: how-to-choose-the-right-sandbox-for-your-agent]. 바꿔 말해, 자율 실행을 허용하려면 셋 중 최소 하나를 끊어야 한다. 이해는 쉽지만 적용은 어렵다. 쓸모 있는 에이전트를 만들려면 보통 민감 데이터 접근과 외부 통신 능력을 *둘 다* 줘야 하고, 파운데이션 모델과 하네스 엔지니어링이 발전해 더 많은 컨텍스트를 다룰수록 인젝션이 도달할 확률은 올라간다 [src: how-to-choose-the-right-sandbox-for-your-agent].

현실적 결론은 "대부분의 에이전트에 trifecta가 이미 성립한다"는 것이다. 그래서 전략은 *제거(eliminate)*가 아니라 *축소(narrow)*다. 세 요소를 동시에 끄지 못하더라도 각 요소의 **반경(radius)**을 좁히면, 인젝션이 성공하더라도 피해가 팀이 자신 있게 관리할 수 있는 작은 문제로 줄어든다. 샌드박스는 바로 이 "축소"를 강제하는 메커니즘이다 [src: how-to-choose-the-right-sandbox-for-your-agent]. (샌드박스 선택 기준의 정본은 CH-44 계열; 본 챕터는 그 위에 얹는 위협 모델 렌즈다.)

## 아키텍처 다이어그램 (mermaid/ascii)

trifecta를 벤 다이어그램으로 보면 "위험 구간"이 교집합임이 분명해진다.

```mermaid
flowchart TB
  subgraph Trifecta["Lethal Trifecta (셋이 모두 참일 때 탈취 가능)"]
    A["① 민감 데이터 접근<br/>sensitive data"]
    B["② 신뢰불가 콘텐츠 노출<br/>untrusted content"]
    C["③ 외부 통신 능력<br/>exfil channel"]
  end
  A --> X(("교집합<br/>= 데이터 탈취 가능"))
  B --> X
  C --> X
  X -.Rule of Two.-> R["셋 중 ≥1 을 끊으면<br/>완전 자율 허용 가능"]
```

샌드박스가 각 요소를 어떻게 좁히는지의 흐름:

```
                 [ 신뢰불가 입력 ]  ② 그대로 들어옴(완전 차단 불가)
                        │
                        ▼
   ┌──────────────── Agent ────────────────┐
   │  (프롬프트 인젝션이 컨텍스트에 도달 가능)   │
   └───────────────┬───────────────────────┘
                   │ 코드 생성·실행
                   ▼
   ┌──────────── SANDBOX 경계 ───────────────────────────┐
   │ Isolated FS      → ① 데이터 접근 반경 축소           │
   │ Limited network  → ③ exfil 목적지를 신뢰 대상만 허용 │
   │ Resource limits  → 자원 남용/DoS 차단                │
   │ Controlled reuse → 침해 지속성(persistence) 통제     │
   │ Kernel isolation → 위 통제들을 우회 불가하게 고정     │
   │   └ microVM = 자체 kernel                            │
   └──────────────┬──────────────────────────────────────┘
                  │ 아웃바운드
                  ▼
        [ Auth Proxy ] ← 시크릿을 샌드박스 밖에서 주입
                  │
                  ▼
          [ 신뢰하는 외부 엔드포인트만 ]
```

## 코드 워크스루 (annotated)

소스는 블로그(패턴 증거)이므로 정확한 클래스/메서드 시그니처는 제공하지 않는다. 아래는 trifecta를 *설계 체크로 환원*한 의사코드이며, 실제 API 시그니처는 공식 docs 캐싱이 필요하다(discovery-only, docs.langchain.com).

다음 블록은 "이 에이전트에 Rule of Two를 적용해야 하는가"를 판정하는 게이트다. 세 조건을 코드로 평가해 셋이 모두 참이면 자율 실행을 막고 샌드박스+HITL로 강등한다는 발상은 소스의 Rule of Two 정식화를 그대로 따른 것이다 [src: how-to-choose-the-right-sandbox-for-your-agent].

```python
def assess_trifecta(agent_ctx) -> Decision:
    has_sensitive   = agent_ctx.can_read_sensitive_data()   # ①
    has_untrusted   = agent_ctx.ingests_untrusted_content()  # ②
    has_exfil       = agent_ctx.can_egress_externally()      # ③

    if has_sensitive and has_untrusted and has_exfil:
        # trifecta 성립 → 완전 자율 금지
        return Decision.REQUIRE_SANDBOX_AND_GATING
    return Decision.AUTONOMOUS_OK
```

다음 블록은 샌드박스가 제공해야 하는 다섯 통제를 구성 객체로 표현한 것이다. 소스가 "샌드박스라 자칭하지만 이 기능을 기본 제공하지 않는 제품이 있으니 비판적으로 평가하라"고 경고한 점, 특히 Kubernetes Agent Sandbox는 컨테이너 간 kernel 수준 격리를 강제하는 클러스터에 배포되어야만 안전하다는 단서를 그대로 반영한다 [src: how-to-choose-the-right-sandbox-for-your-agent].

```python
sandbox = SandboxSpec(
    isolated_filesystem=True,        # 에이전트가 필요한 데이터만 담고 그 외 접근 차단 → ① 축소
    network_allowlist=["api.trusted.example"],  # 허용 목적지만 → ③ 축소
    resource_limits=ResourceCaps(cpu=..., mem=..., ttl=...),  # 자원 남용 차단
    reuse_policy="ephemeral",        # 재사용 시 침해 지속 위험을 명시적으로 결정
    kernel_isolation="microvm",      # 위 통제를 우회 불가하게 만드는 전제
)
```

다음 블록은 아웃바운드에 시크릿을 *샌드박스 밖에서* 주입하는 auth proxy 패턴이다. 소스는 LangSmith Sandboxes가 샌드박스를 떠난 트래픽에 보안 자격증명을 주입하는 authorization proxy를 포함해, 시크릿을 샌드박스 내부(신뢰불가 프로세스가 접근 가능한 곳)에 두지 않아도 되게 한다고 설명한다 [src: how-to-choose-the-right-sandbox-for-your-agent].

```python
# 샌드박스 내부 코드는 자격증명을 전혀 보지 못한다.
resp = sandbox.run("curl https://api.trusted.example/v1/x")
# 아웃바운드가 경계를 벗어난 뒤, auth proxy가 credential을 주입한다.
#   sandbox  ──(no secret)──▶  auth proxy  ──(+ secret)──▶  endpoint
```

이 패턴의 핵심은 시크릿을 ① 반경에서 빼버린다는 것이다 — 침해된 프로세스가 자격증명 자체를 훔칠 수 없으므로 ①과 ③의 결합 위험이 추가로 줄어든다 [src: how-to-choose-the-right-sandbox-for-your-agent].

## 결정 표 · Use-When / Avoid-When

| 상황 | 적용할 통제(끊을 trifecta 요소) | 근거 |
|---|---|---|
| 에이전트가 임의 코드/스크립트를 실행 | 샌드박스로 ①·③ 동시 축소 | 코드 실행은 최고가 능력이자 최대 위협 통로 |
| 외부 MCP·서드파티 skill·엔드유저 입력을 소비 | ② 는 끊기 어렵다고 전제, ①·③ 를 좁힘 | 인젝션은 완전 차단 불가 |
| 민감 데이터 + 외부 통신 둘 다 필요(전형) | Rule of Two: 자율 강등 + 샌드박스 + HITL | trifecta 성립 시 완전 자율 금지 |
| 상태 지속이 필요 | reuse를 *의식적으로* 선택, 위험 수용 명시 | controlled reusability |
| 시크릿이 외부 호출에 필요 | auth proxy로 샌드박스 밖 주입 | 시크릿을 ① 반경에서 제거 |

**Avoid-When / 함정**

- "샌드박스"라는 이름만 보고 채택하지 말 것 — 다섯 통제(격리 FS·제한 네트워크·자원 한도·재사용 통제·kernel 격리)를 기본 제공하는지 비판적으로 검증해야 한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
- kernel 수준 격리를 강제하지 않는 일반 Kubernetes 클러스터에 컨테이너 샌드박스를 올리는 것은 안전하지 않다 [src: how-to-choose-the-right-sandbox-for-your-agent].
- 샌드박스를 "trifecta를 완전히 제거"하는 도구로 오해하지 말 것 — 소스는 샌드박스가 어느 요소도 완전히 없애지 못하며, 관리 가능한 크기로 *줄일* 뿐이라고 명시한다 [src: how-to-choose-the-right-sandbox-for-your-agent]. (런타임 자율성 게이트·HITL 정본은 Part 3; eval 정본은 Part 8을 cross-ref.)

## Failure Modes & Troubleshooting

- **네트워크 allowlist를 비워두거나 와일드카드로 둠** → ③이 열려 있어 인젝션 성공 시 임의 목적지로 exfil 가능. 증상: 의도치 않은 아웃바운드 도메인. 대응: 허용 엔드포인트를 명시적 목록으로 좁힌다 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **샌드박스 안에 시크릿을 넣음** → 침해된 신뢰불가 프로세스가 자격증명을 읽어 오용. 대응: auth proxy로 경계 밖에서 주입한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **무비판적 샌드박스 재사용** → 한 번의 침해가 이후 실행으로 지속(persistence). 대응: ephemeral을 기본으로, 재사용은 위험 수용을 명시적으로 결정한 경우에만 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **kernel 격리 없는 컨테이너 사용** → 커널 버그를 악용해 호스트 장악, 위의 모든 통제 우회. 대응: 자체 kernel을 갖는 virtualization(microVM 등)으로 격리 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **자원 한도 미설정** → 침해된 에이전트가 compute/memory를 과소비(자원 남용·DoS). 대응: cpu·mem·실행 시간 상한 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **"인젝션을 프롬프트로 막았다"고 가정** → 소스는 인젝션을 확실히 막는 방법이 없다고 명시. 대응: 위협을 프롬프트가 아닌 격리·통제로 처리(SPEC §5.1과 동일 원칙) [src: how-to-choose-the-right-sandbox-for-your-agent].

## Worked Example

우리 제품의 "고객 데이터 분석" 자동화를 가정하자. 에이전트는 매장 운영 데이터를 읽고(①), 사장이 붙여넣은 외부 리뷰·메시지 텍스트를 소비하며(②, 신뢰불가), 결과를 외부 알림 채널로 보낸다(③). 세 요소가 모두 참 → trifecta 성립이다.

1. **판정**: `assess_trifecta`가 `REQUIRE_SANDBOX_AND_GATING`을 반환한다. 완전 자율 실행을 금지하고 샌드박스 경로로 강등하는 것은 Rule of Two의 직접 적용이다 [src: how-to-choose-the-right-sandbox-for-your-agent].
2. **① 축소**: 분석에 필요한 테이블 슬라이스만 샌드박스의 isolated filesystem에 담고 그 외 접근을 차단한다 — 노출되는 민감 데이터의 반경을 최소화한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
3. **③ 축소**: 알림 목적지를 사내 신뢰 엔드포인트 하나로 allowlist 한다. 인젝션이 성공해도 데이터는 우리가 신뢰하는 대상에게만 나갈 수 있다 [src: how-to-choose-the-right-sandbox-for-your-agent].
4. **시크릿 분리**: 알림 API 키는 샌드박스에 넣지 않고 auth proxy가 아웃바운드에 주입한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
5. **재사용/자원**: 세션을 ephemeral로, cpu·mem·ttl 상한을 건다. 침해가 발생해도 지속되지 않고 자원을 갉아먹지 못한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
6. **kernel 격리**: 샌드박스를 microVM로 운용해 위 통제들을 우회 불가하게 만든다 [src: how-to-choose-the-right-sandbox-for-your-agent].

결과: ②(신뢰불가 입력)는 여전히 열려 있지만 ①·③의 반경이 크게 좁아져, 인젝션 위험이 팀이 자신 있게 다룰 수 있는 작은 문제로 축소된다. 이것이 "제거가 아니라 축소"라는 본 챕터의 핵심이다 [src: how-to-choose-the-right-sandbox-for-your-agent]. (LangSmith Sandboxes 같은 제품 수치/사례는 보고된 결과로만 취급하며, 관리형 플랫폼 운영 세부는 Part 10을 cross-ref.)

## 근거 (Sources)
- [src: how-to-choose-the-right-sandbox-for-your-agent]
