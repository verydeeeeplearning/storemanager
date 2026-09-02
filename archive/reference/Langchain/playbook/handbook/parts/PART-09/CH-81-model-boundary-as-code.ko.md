```json
{
  "id": "HB-81-model-boundary-as-code",
  "title": "모델 경계를 코드로 강제(applied): ModelGatewayPort·TokenBudget",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-09",
  "chapter": "CH-81",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "ModelGatewayPort/TokenBudget",
      "section": ""
    }
  ],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-llm-gateway/article.md",
      "url": "https://www.langchain.com/blog/introducing-llm-gateway",
      "title": "introducing-llm-gateway",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-made-coding-agent-spend-predictable/article.md",
      "url": "https://www.langchain.com/blog/how-we-made-coding-agent-spend-predictable",
      "title": "how-we-made-coding-agent-spend-predictable",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/model-neutrality/article.md",
      "url": "https://www.langchain.com/blog/model-neutrality",
      "title": "model-neutrality",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "ModelGatewayPort/TokenBudget"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 모델 경계를 코드로 강제(applied): ModelGatewayPort·TokenBudget

에이전트가 LLM/Vision 공급자를 호출하는 지점은 비용·프라이버시·벤더 종속이 한꺼번에 새어 나가는 곳이다. 야간 리트라이 루프 하나가 아침에 네 자리 청구서로 돌아오고, 환불 처리 중 흘러든 주민번호가 공급자 로그에 영구히 박힌다 [src: introducing-llm-gateway]. 이런 사고는 예외가 아니라 프로덕션 에이전트의 일상이다. 이 챕터는 그 경계를 "프롬프트로 부탁하는" 것이 아니라 **코드로 강제**하는 방법을 다룬다. Store OS는 모든 모델 호출을 `ModelGatewayPort`라는 단일 도메인 포트 뒤로 밀어 넣고, `TokenBudget`을 호출 인자로 만들어 예산을 1급(first-class) 제약으로 격상시킨다 [contract: src/domain/interfaces/ports.py].

## 핵심 개념 (Mental Model)

핵심 명제는 단순하다. **모든 LLM/Vision 호출은 단 하나의 경계를 통과해야 하며, 그 경계는 관측이 아니라 강제(enforcement)를 한다.** 관측(observability)은 "무슨 일이 일어났는지" 알려주지만, 사고를 *사전에* 막으려면 요청 계층에서 정책을 집행해야 한다 [src: introducing-llm-gateway]. 즉 trace는 사후 진단이고, gateway는 사전 차단이다. 둘을 같은 표면에 두면 "차단된 요청 → 그것을 유발한 trace → 수정"까지 한 흐름으로 이어진다 [src: introducing-llm-gateway].

이 경계가 책임지는 것은 네 가지다. (1) **프라이버시**: 민감 데이터를 모델·trace에 도달하기 전에 리댁션하거나 차단. (2) **라우팅**: 작업에 맞는 모델을 선택하되 특정 벤더에 고착되지 않음. (3) **예산**: 조직·워크스페이스·사용자·키 단위로 상한을 두고, 초과 시 명시적 거부. (4) **trace/eval**: 모든 호출이 같은 워크스페이스의 trace로 흐르게 함 [src: introducing-llm-gateway].

세 번째 명제는 **모델 중립성(model neutrality)** 이다. 토큰은 점점 commodity가 되고 있으며, 공급자들은 raw 모델이 아니라 "harness"(business logic이 사는 곳)에서 고객을 잡으려 한다 [src: model-neutrality]. 중립적 harness는 세 가지 성질을 갖는다: open source, multi-model out of the box, 그리고 profile-aware(모든 모델을 동일하게 취급하도록 강요하지 않고 각 모델의 강점을 노출) [src: model-neutrality]. 클라우드 중립성은 계약 갱신·장애 때 한 번 행사하는 권리였지만, 모델 중립성은 *단일 실행 중에* 행사된다 — 코딩 스텝엔 Claude, 이미지 스텝엔 GPT, 공급자가 rate-limit 걸면 실행 중간에 failover [src: model-neutrality]. 그래서 도메인 포트는 모델 이름을 박지 않고, 호출 시점에 정책 스냅샷으로 라우팅한다.

Store OS의 적용에서 이 멘탈 모델은 `ModelGatewayPort.complete()`/`classify()`라는 두 메서드로 응축된다. 둘 다 `ModelRequest`(무엇을·왜·어떤 데이터 등급으로), `PolicySnapshot`(허용 모델·공급자 allowlist·리댁션 정책), `TokenBudget`(이번 호출의 입력/출력/원화 비용 상한)을 받아 `ModelResult`(`EXECUTE`/`REDACT_AND_EXECUTE`/`BLOCK`)를 돌려준다 [contract: src/domain/interfaces/ports.py]. 결정 자체가 타입으로 표현되므로, 호출자는 "차단됐는지"를 추측할 수 없고 반드시 분기해야 한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
    A[Agent / Use Case] -->|ModelRequest + PolicySnapshot + TokenBudget| G[ModelGatewayPort]
    subgraph Boundary[모델 경계 - 코드로 강제]
      G --> P{Privacy / PII}
      P -->|민감| R[Redact]
      P -->|허용| B{Budget check}
      R --> B
      B -->|초과| X[BLOCK / 402-유사 거부]
      B -->|여유| RT[Route by policy]
      RT --> M1[Claude]
      RT --> M2[GPT]
      RT --> M3[self-hosted / open-weight]
    end
    M1 --> T[(Trace / Eval 동일 워크스페이스)]
    M2 --> T
    M3 --> T
    X --> T
    G -->|ModelResult: EXECUTE / REDACT_AND_EXECUTE / BLOCK| A
```

ASCII 보강(결정 흐름):

```
ModelRequest ──▶ [Privacy] ──redact──▶ [Budget] ──over?──▶ BLOCK
                     │                      │
                  allow                  within
                     └────────────▶ [Route by allowlist] ──▶ provider ──▶ ModelResult
                                            (Claude | GPT | open-weight)
```

리댁션과 trace 기록은 모델에 도달하기 *전에* 일어난다 — 그래야 민감 데이터가 공급자 로그·trace로 전파되지 않는다 [src: introducing-llm-gateway]. 그리고 gateway를 거친 모든 호출은 나머지 trace와 같은 워크스페이스에 나타나 관측이 파편화되지 않는다 [src: introducing-llm-gateway].

## 코드 워크스루 (annotated)

먼저 예산 값 객체. 입력/출력 토큰과 원화 비용 상한을 한 묶음으로 동결한다.

```python
@dataclass(frozen=True)
class TokenBudget:
    max_input_tokens: int
    max_output_tokens: int
    max_cost_krw: int
```

`frozen=True`로 불변이며 외부 의존이 없다(순수 도메인 값). 비용을 `max_cost_krw`로 둔 것은 토큰 수가 아니라 *돈*이 진짜 상한이기 때문이다. 모델 가격은 정적 테이블이 아니라 캐싱·token-tier·잦은 가격 변경을 흡수하는 "시스템"으로 다뤄야 하므로, 비용 상한을 토큰과 분리해 명시한 것은 합리적이다 [src: how-we-made-coding-agent-spend-predictable].

다음은 요청 봉투. "무엇을·왜·어떤 데이터 등급으로"를 전부 타입에 싣는다.

```python
@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: RuntimeIdentity
    purpose: Literal["manual_check", "grant_match", "grant_draft",
                     "schedule_explain", "support_reply", "eval"]
    data_class: Literal["public", "internal", "confidential", "restricted"]
    pii_categories: tuple[str, ...]
    redaction_profile: str
    trace_policy: Literal["metrics_only", "redacted_trace", "debug_trace", "eval_trace"]
    provider_allowlist: tuple[str, ...]
    model_policy_version: str
    prompt_ref: str
    privacy_decision: PrivacyDecision | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)
```

`purpose`와 `data_class`가 enum으로 강제되므로 gateway는 "이 목적·이 데이터 등급이 이 공급자로 나가도 되는가"를 코드로 판정할 수 있다. `provider_allowlist`가 요청에 들어 있다는 점이 중립성의 구현 핵심이다 — 모델 이름을 하드코딩하지 않고 허용 목록으로 라우팅하니, 같은 워크플로 안에서 작업별로 다른 공급자를 고르고 한 공급자가 막히면 다른 곳으로 넘길 여지가 생긴다 [src: model-neutrality]. `trace_policy`가 요청 단위로 분리돼 있어, 민감 호출은 `metrics_only`/`redacted_trace`로 떨어뜨려 trace에 원문이 남지 않게 한다 [src: introducing-llm-gateway].

이제 결정 타입과 포트.

```python
class ModelDecision(StrEnum):
    EXECUTE = "EXECUTE"
    REDACT_AND_EXECUTE = "REDACT_AND_EXECUTE"
    BLOCK = "BLOCK"

@runtime_checkable
class ModelGatewayPort(Protocol):
    def complete(self, request: ModelRequest, policy: PolicySnapshot,
                 budget: TokenBudget) -> ModelResult: ...
    def classify(self, request: ModelRequest, policy: PolicySnapshot,
                 budget: TokenBudget) -> ModelResult: ...
```

포트가 `Protocol`이라 도메인은 어떤 구체 구현(LangSmith Gateway든, 자체 프록시든)도 알지 못한다. 의존성 역전이 지켜지므로 어댑터 교체가 도메인/use case를 건드리지 않는다. `ModelResult.decision`이 세 갈래라, 호출자는 `BLOCK`을 무시하고 진행할 수 없다 — 차단이 타입으로 강제된다. 이는 "정책이 발동하면 에이전트가 명확한 에러를 받는다"는 gateway 패턴을 도메인 레벨에서 재현한 것이다 [src: introducing-llm-gateway].

라우팅·예산의 근거는 `PolicySnapshot`에 동결돼 있다.

```python
@dataclass(frozen=True)
class PolicySnapshot:
    allowed_models: tuple[str, ...] = ()
    budget_caps: Mapping[str, int] = field(default_factory=dict)
    provider_allowlist: tuple[str, ...] = ()
    model_policy_version: str
    ...
```

스냅샷이 버전(`model_policy_version`)을 갖는다는 점이 중요하다. 한 실행은 한 스냅샷에 고정되므로, 가격·정책이 바뀌어도 진행 중인 run은 결정론적으로 같은 규칙을 본다. 가격을 상수가 아니라 갱신 경로를 가진 시스템으로 다뤄야 한다는 교훈이 여기서 버전 필드로 구현된다 [src: how-we-made-coding-agent-spend-predictable].

## 결정 표 · Use-When / Avoid-When

| 상황 | 권장 | 이유 / 근거 |
|------|------|-------------|
| 모든 LLM/Vision 호출에 단일 강제 경계가 필요 | `ModelGatewayPort` 뒤로 전부 통과 | 관측만으론 사고를 못 막음; 요청 계층 강제가 필요 [src: introducing-llm-gateway] |
| 작업별로 다른 모델을 같은 run에서 쓰고 싶다 | `provider_allowlist`로 라우팅 | 중립성은 단일 실행 중에 행사됨 [src: model-neutrality] |
| 비용 폭주(리트라이 루프, 헤비 유저) 방지 | `TokenBudget.max_cost_krw` + 다층 cap | 조직/워크스페이스/유저/키 단위 상한 [src: introducing-llm-gateway] |
| 민감 데이터(PII/secret) 처리 호출 | `data_class`+`redaction_profile`+`metrics_only` trace | 모델 도달 전 리댁션 [src: introducing-llm-gateway] |
| 비용을 trace·failure mode와 연결해 개선 | gateway 비용 데이터를 trace에 귀속 | 비용을 특정 agent·call·trace에 연결 [src: how-we-made-coding-agent-spend-predictable] |
| **Avoid:** 모델 이름을 use case에 하드코딩 | 하지 말 것 | harness lock-in이 model lock-in보다 풀기 어렵다 [src: model-neutrality] |
| **Avoid:** 가격을 정적 lookup 테이블로 고정 | 하지 말 것 | 테이블은 빠르게 stale; 가격은 시스템으로 [src: how-we-made-coding-agent-spend-predictable] |
| **Avoid:** 모든 모델을 동일 취급(최소공통분모) | 하지 말 것 | profile-aware가 옳음; 강점을 살려야 [src: model-neutrality] |
| **Avoid:** hard cap만 두고 워크플로 없음 | 하지 말 것 | 캡만 있으면 그냥 작업이 막힘; 경보·증액 경로 필요 [src: how-we-made-coding-agent-spend-predictable] |

내부적으로 정책을 어디에 둘지는 세 가지 형태 중 선택이다: network-layer gateway(트래픽 제어엔 강하나 trace 맥락 부재), standalone guardrails(정교하나 관측 표면이 둘로 갈림), data-platform 거버넌스(이미 그 플랫폼에 있을 때만 유리) [src: introducing-llm-gateway]. Store OS는 도메인 포트로 추상화해 어댑터로 무엇을 끼울지 열어 둔다.

## Failure Modes & Troubleshooting

- **야간 리트라이 루프 → 네 자리 청구서.** 한 코딩 에이전트가 밤새 10,000 호출을 하는 패턴 [src: introducing-llm-gateway]. 대응: `TokenBudget` + 시간 창(hourly/daily) cap. 한 개발자가 주당 수천 달러를 아무도 모르게 태울 수 있으므로 실시간 가시성과 유저 단위 상한이 필요하다 [src: how-we-made-coding-agent-spend-predictable].
- **PII가 공급자 로그·trace·하류 시스템으로 전파.** 환불 요청 속 주민번호가 모델 로그에 박힘 [src: introducing-llm-gateway]. 대응: `data_class`/`redaction_profile`로 모델 도달 전에 리댁션, `REDACT_AND_EXECUTE`로 에이전트는 계속 돌되 민감 데이터는 전파 안 됨 [src: introducing-llm-gateway].
- **비용 정확도가 어긋남.** 캐싱·token-tier·잦은 가격 변경 때문에 정적 테이블이 빠르게 stale [src: how-we-made-coding-agent-spend-predictable]. 대응: 계산 로직을 감사하고 갱신 경로를 둔다(가격=시스템). `PolicySnapshot.model_policy_version`으로 버전 고정.
- **클라이언트가 gateway로 깔끔히 라우팅되지 않음.** 앱·관리 방식별로 base-url swap 지원이 제각각이라(예: 일부 앱은 per-user 설정만, 일부는 managed config로만) 일부 트래픽이 우회 [src: how-we-made-coding-agent-spend-predictable]. 대응: gateway가 잡는 것과 다른 enterprise 설정이 잡는 것의 delta를 측정해 우회 트래픽도 회계에 포함 [src: how-we-made-coding-agent-spend-predictable].
- **hard cap이 그냥 작업을 막음.** runway 없는 cap은 생산성을 차단 [src: how-we-made-coding-agent-spend-predictable]. 대응: 임계 이전 tiered alerting + 감사 가능한 증액 요청 흐름 [src: how-we-made-coding-agent-spend-predictable].
- **벤더 harness 고착.** business logic이 한 공급자 harness에 갇히면 더 좋은/싼 모델이 나와도 못 옮김 [src: model-neutrality]. 대응: open·multi-model·profile-aware 포트로 라우팅을 정책화 [src: model-neutrality].

정확한 에러 코드(예: 402)·정책 설정 UI·구체 메서드 시그니처는 벤더 제품 표면이며 normative API가 아니다 — 정확한 시그니처/파라미터는 공식 docs 캐싱이 필요한 discovery-only 항목이다. 본 챕터의 binding 계약은 `ModelGatewayPort`/`TokenBudget`뿐이다 [contract: src/domain/interfaces/ports.py]. (durable execution·checkpoint 메커니즘 정본은 CH-11, streaming은 CH-12, eval 메커니즘은 Part 8을 참조.)

## Worked Example

매장 점주가 "환불 문의에 답해 줘"라고 요청해 `support_reply` 목적의 모델 호출이 발생하는 시나리오. 입력에 카드번호 일부가 섞여 있다.

1. use case가 `ModelRequest(purpose="support_reply", data_class="confidential", pii_categories=("card_pan",), redaction_profile="pii_strict", trace_policy="redacted_trace", provider_allowlist=("anthropic","self_hosted"))`를 구성한다. 모델 이름은 박지 않는다 — allowlist만 싣는다 [src: model-neutrality].
2. composition root가 주입한 `ModelGatewayPort` 어댑터에 `(request, policy_snapshot, TokenBudget(max_input_tokens=4000, max_output_tokens=800, max_cost_krw=200))`로 호출.
3. 경계 안에서: PII 탐지가 `card_pan`을 잡아 모델 도달 전 리댁션 → 예산 검사(원화 200 이내) 통과 → `policy.provider_allowlist`로 라우팅(코딩이 아닌 일반 응답이므로 비용 우선 라우팅 가능) [src: introducing-llm-gateway][src: model-neutrality].
4. 결과: `ModelResult(decision=REDACT_AND_EXECUTE, ...)`. 에이전트는 계속 돌고, trace에는 `redacted_trace` 정책에 따라 원문 카드번호가 남지 않는다 [src: introducing-llm-gateway].
5. 만약 같은 사용자가 그날 hourly cap을 이미 소진했다면? `decision=BLOCK`이 반환되고, 호출자는 타입상 이를 무시할 수 없다. 운영 측면에선 cap 도달 *이전에* tiered alert가 발송돼 점주가 미리 인지하고, 필요 시 감사 가능한 증액 요청을 낸다 [src: how-we-made-coding-agent-spend-predictable].

이 흐름에서 비용 데이터는 월말 청구서가 아니라 특정 agent·call·trace에 귀속되므로, 예상보다 많이 쓴 호출을 trace로 들어가 진단하고 eval로 행동을 개선할 수 있다 [src: how-we-made-coding-agent-spend-predictable].

## 근거 (Sources)
- [src: introducing-llm-gateway]
- [src: how-we-made-coding-agent-spend-predictable]
- [src: model-neutrality]
- [contract: src/domain/interfaces/ports.py]
