```json
{
  "id": "HB-91-security-enforcement-seam",
  "title": "보안의 단일 enforcement seam: middleware·Cisco AI Defense",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-10",
  "chapter": "CH-91",
  "topic_tags": [
    "tool_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/secure-agents-cisco-ai-defense/article.md",
      "url": "https://www.langchain.com/blog/secure-agents-cisco-ai-defense",
      "title": "secure-agents-cisco-ai-defense",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/two-different-types-of-agent-authorization/article.md",
      "url": "https://www.langchain.com/blog/two-different-types-of-agent-authorization",
      "title": "two-different-types-of-agent-authorization",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 보안의 단일 enforcement seam: middleware·Cisco AI Defense

에이전트는 텍스트만 생성하지 않는다. 도구를 호출하고, 데이터를 조회하고, 자율적으로 행동을 취한다. 그 결과 하나의 워크플로 안에서 민감 시스템과 실제 고객 데이터에 손을 댈 수 있고, 오케스트레이터가 여러 에이전트를 런타임에 엮는 멀티 에이전트 구성에서는 이 위험이 곱셈으로 커진다 [src: secure-agents-cisco-ai-defense]. 이 챕터는 보안 통제를 프롬프트·도구·오케스트레이션 코드 곳곳에 흩뿌리지 않고, **단 하나의 enforcement seam**(강제 지점)에 모으는 패턴을 다룬다. 그리고 그 seam에서 "무엇을 차단할 것인가"(런타임 위협)와 짝을 이루는 "누구의 권한으로 행동하는가"(에이전트 authorization)를 함께 본다. 두 축이 같은 seam에서 만나야 비로소 "secure by default"가 현실적인 기본값이 된다.

## 핵심 개념 (Mental Model)

핵심 통찰은 단순하다. 보안 통제는 **에이전트 실행 경로 위에 앉아 있어야** 하며, 개발자가 검사를 여기저기 박아 넣게 만들면 안 된다. middleware는 에이전트 루프의 실행 경로 한가운데에 위치하므로, 정책을 일관되게 적용할 단 하나의 신뢰 가능한 지점이 된다 [src: secure-agents-cisco-ai-defense]. 이 단일 지점이 주는 두 가지 효과: (1) 애플리케이션이 읽기 쉬워진다 — 개발자는 평범한 에이전트 코드를 그대로 쓰고 보안 로직을 열두 군데에 덧붙이지 않는다. (2) 에이전트 루프 전반에 정책을 적용할 신뢰 가능한 한 곳이 생긴다 [src: secure-agents-cisco-ai-defense].

이 seam은 일관된 **런타임 계약(runtime contract)**을 산출한다. 보고된 패턴상 그 계약은 네 가지 산출물을 포함한다: 결정(allow / block), 분류(무엇이 탐지됐는가 — 예: prompt injection, 민감 데이터, exfiltration 패턴), 상관 ID(`request_id` / `run_id` — 감사·디버깅용), 그리고 raw 로그(조사를 위한 전체 trace) [src: secure-agents-cisco-ai-defense]. 정확한 필드명·반환 스키마는 공식 docs 캐싱이 필요(discovery-only)하지만, 개념적으로 "결정 + 근거 + 상관키 + 증적"이 한 묶음으로 나온다는 점이 본질이다.

두 번째 정신 모델은 **Monitor vs. Enforce**의 분리다. Monitor 모드는 개발 흐름을 깨지 않고 가시성만 준다 — 에이전트는 돌고, 위험 신호·분류·결정 trace만 기록된다. Enforce 모드는 그 신호를 통제로 바꾼다 — 정책 위반은 감사 가능한 이유와 함께 차단되고, 에이전트는 예측 가능한 방식으로 멈춘다 [src: secure-agents-cisco-ai-defense]. 이 둘을 같은 입력에 나란히 돌려 비교할 수 있다는 점이 운영상의 "aha"다.

세 번째 축은 **authorization 유형**이다. 같은 seam에서 막아야 할 질문 하나가 더 있다: 에이전트가 Slack 도구를 호출할 때 *누구로 인증하는가?* [src: two-different-types-of-agent-authorization]. 여기엔 두 모델이 있다. **On-behalf-of**(대리): 에이전트가 최종 사용자의 자격으로 동작한다. Alice가 쓰면 Alice 권한, Bob이 쓰면 Bob 권한 — Alice가 이 에이전트로 Bob의 비공개 정보를 캐낼 수 없어야 한다 [src: two-different-types-of-agent-authorization]. **고정 자격(fixed credentials)**: 에이전트가 자기 소유의 고정된 자격을 가진다. 보고된 제품 사례에서 전자는 Assistants, 후자는 Claws로 구현됐다 [src: two-different-types-of-agent-authorization]. 이 구분이 중요한 이유는, 고정 자격 에이전트를 채널(Slack/Gmail 등)로 외부에 노출하면 다양한 방식으로 쓰일 여지가 열리므로, 위험·민감 행동은 **human-in-the-loop(HITL) 가드레일**로 게이팅해야 하기 때문이다 [src: two-different-types-of-agent-authorization]. enforcement seam과 HITL 게이트, authorization 모델은 따로 노는 통제가 아니라 같은 경계에서 함께 결정되어야 할 한 세트다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    U[End user / Channel<br/>Slack·Gmail·Email] --> A[Agent loop]
    A -->|every model call / tool call| MW{Enforcement Seam<br/>middleware}

    MW -->|LLM mode| L[LLM invocation<br/>prompt/response path]
    MW -->|MCP mode| T[MCP tool calls]
    MW -->|Middleware mode| F[LangChain exec flow]

    MW --> AUTHZ{Authorization model}
    AUTHZ -->|On-behalf-of| OBO[user credentials<br/>Assistant]
    AUTHZ -->|Fixed| FIX[agent credentials<br/>Claw]
    FIX -. sensitive action .-> HITL[Human-in-the-loop gate]

    MW --> DEC[/Runtime contract:<br/>decision allow/block<br/>classifications<br/>request_id / run_id<br/>raw logs/]
    DEC -->|Monitor| OBS[record only,<br/>no block]
    DEC -->|Enforce| BLK[block + auditable reason]
```

위 다이어그램의 두 분기 핵심: 가로축(LLM/MCP/Middleware mode)은 *어디에 control을 둘 것인가*이고, 세로축(Monitor/Enforce)은 *기록만 할 것인가 강제할 것인가*다. 이 둘은 독립적으로 조합된다 [src: secure-agents-cisco-ai-defense]. authorization 분기(On-behalf-of vs Fixed)는 "이 호출이 누구의 자격으로 나가는가"를 결정하며, 고정 자격 + 채널 노출 조합일 때 HITL 게이트가 같은 경계에 끼어든다 [src: two-different-types-of-agent-authorization].

## 코드 워크스루 (annotated)

아래는 enforcement seam을 middleware로 표현한 **개념적 의사코드**다. 실제 SDK의 정확한 클래스명·메서드 시그니처·import 경로는 공식 docs 캐싱이 필요(discovery-only)하며, 여기서는 패턴 구조만 보인다.

```python
# 개념적 의사코드 — 실제 API 시그니처 아님 (discovery-only)
class SecuritySeam:
    def __init__(self, mode, target):
        self.mode = mode        # "monitor" | "enforce"
        self.target = target    # "llm" | "mcp" | "middleware"

    def around_step(self, ctx, proceed):
        verdict = self.scan(ctx)        # -> decision, classifications, ids, logs
        self.audit_log(verdict)         # 항상 기록 (monitor/enforce 공통)
        if self.mode == "enforce" and verdict.decision == "block":
            return self.blocked(verdict)  # 예측 가능한 정지 + 이유
        return proceed(ctx)             # allow: 다음 단계로 진행
```

위 구조의 요점: `scan`은 결정·분류·상관 ID·raw 로그로 이루어진 런타임 계약을 돌려주고, `audit_log`는 모드와 무관하게 항상 호출되어 감사 추적을 남긴다. Monitor 모드는 `block`이라도 진행시키되 기록만, Enforce 모드는 `block`을 실제 정지로 바꾼다 — 이 단일 분기가 "기록"과 "통제"의 경계 전부다 [src: secure-agents-cisco-ai-defense]. 검사 자체를 prompt·tool·orchestration 코드에 흩지 않고 `around_step` 한 곳에 모았다는 점이 seam 패턴의 본질이다 [src: secure-agents-cisco-ai-defense].

다음은 authorization 모델을 같은 경계에서 결정하는 개념 스케치다.

```python
# 개념적 의사코드 — authorization 분기 (discovery-only)
def resolve_credentials(agent_type, end_user, ctx):
    if agent_type == "assistant":         # on-behalf-of
        return map_user_to_creds(end_user)   # 호출자 본인 자격
    else:                                  # claw: 고정 자격
        creds = agent.fixed_credentials
        if ctx.action_is_sensitive:
            require_human_approval(ctx)       # HITL 게이트
        return creds
```

여기서 Assistant 경로는 최종 사용자 ID를 자격으로 매핑해 *대리 실행*하므로, 채널 안의 사용자(예: Slack user ID)를 LangSmith ID로 매핑할 수 있는 채널에서만 동작한다 [src: two-different-types-of-agent-authorization]. Claw 경로는 고정 자격을 쓰되, 민감 행동에는 사람 승인을 끼워 넣는다 — 고정 자격 에이전트를 채널로 노출하는 순간 위험·민감 행동을 게이팅할 필요가 생기기 때문이다 [src: two-different-types-of-agent-authorization]. (durable execution/HITL resume의 정본 메커니즘은 CH-11, kernel resume 계약은 본 핸드북의 Part 3을 참조.)

## 결정 표 · Use-When / Avoid-When

| 선택지 | Use-When | Avoid-When |
|---|---|---|
| Middleware seam에 통제 집중 | 여러 프로젝트에 동일한 "secure by default"를 원할 때, 앱 코드 가독성을 지키고 싶을 때 [src: secure-agents-cisco-ai-defense] | 통제가 한 호출 경로에만 국한되고 재사용·일관성이 무의미한 일회성 스크립트 |
| LLM mode | prompt/response 경로(모델 호출) 자체가 위협면일 때 — prompt injection·민감 데이터 응답 [src: secure-agents-cisco-ai-defense] | 위험이 도구 실행 쪽에 몰려 있을 때 |
| MCP mode | 실제 위험의 상당수가 사는 도구 호출(MCP)을 보호해야 할 때 [src: secure-agents-cisco-ai-defense] | 도구 호출이 없거나 외부 부작용이 없는 순수 생성 작업 |
| Middleware mode | 현대적 에이전트 앱의 실행 흐름 전반을 가장 깔끔하게 감싸고 싶을 때 [src: secure-agents-cisco-ai-defense] | 특정 한 지점만 정밀하게 막으면 충분할 때(과한 범위) |
| Monitor 모드 | 출시 전 위험 신호·분류를 수집하고 개발 흐름을 깨고 싶지 않을 때 [src: secure-agents-cisco-ai-defense] | 이미 알려진 위반을 실시간으로 막아야 하는 프로덕션 enforce 단계 |
| Enforce 모드 | 정책 위반을 감사 가능한 이유와 함께 예측 가능하게 차단해야 할 때 [src: secure-agents-cisco-ai-defense] | 분류기 정확도를 아직 검증 중이라 오탐 차단이 더 해로운 단계 |
| On-behalf-of (Assistant) | 각 사용자가 자기 자격으로 자기 데이터만 보게 해야 할 때, 채널↔사용자 매핑이 가능할 때 [src: two-different-types-of-agent-authorization] | 채널에서 사용자 매핑이 불가능하거나, 모든 호출이 동일 자격으로 충분할 때 |
| Fixed credentials (Claw) | 에이전트에 자기 고정 자격을 주고 공개 채널로 노출할 때 [src: two-different-types-of-agent-authorization] | 사용자별 데이터 격리가 핵심 요구라 대리 실행이 맞을 때 |
| HITL 게이트 추가 | 고정 자격 에이전트가 위험·민감 행동(메일·캘린더 발송 등)을 할 수 있을 때 [src: two-different-types-of-agent-authorization] | 모든 행동이 읽기 전용·비민감이라 사람 개입이 마찰만 더할 때 |

## Failure Modes & Troubleshooting

- **흩뿌려진 검사(scattered checks)**: 보안 로직을 prompt·tool·orchestration에 분산하면 누락·불일치가 생기고 앱 가독성이 무너진다. 단일 seam으로 옮기는 것이 보고된 처방이다 [src: secure-agents-cisco-ai-defense]. 증상: 같은 정책이 도구마다 다르게 적용됨.
- **가시성만 있고 강제는 없음**: visibility 자체로는 부족하다. 정책을 일관되게 적용하고 위험 행동을 차단할 명확한 enforcement point가 없으면 감사 기록은 사후 변명에 그친다 [src: secure-agents-cisco-ai-defense]. 처방: Monitor에서 신뢰를 쌓은 뒤 Enforce로 전환.
- **상관 ID 누락으로 인한 감사 불능**: 차단·허용 결정이 `request_id`/`run_id`와 묶이지 않으면 "무엇이 왜 막혔는가"를 재구성할 수 없다. 런타임 계약이 상관키와 raw 로그를 함께 내도록 보장해야 한다 [src: secure-agents-cisco-ai-defense].
- **권한 혼동(authorization confusion)**: 고정 자격 에이전트에 만든이의 개인 자격을 그대로 부여하면, 다른 사람이 그 에이전트로 비공개 문서까지 캐낼 수 있다. 보고된 처방은 에이전트 전용 계정(dedicated account)을 따로 만들어 접근 범위를 통제하는 것이다 [src: two-different-types-of-agent-authorization].
- **대리 실행의 자격 누출(cross-user leakage)**: Assistant가 Alice에 관한 민감 정보를 기억해 Bob과의 대화에서 흘리면 안 된다. 보고된 현재 처방은 공유 시 메모리 편집 권한을 접근 권한으로 관리하는 것이며, 더 세분화된 사용자별 메모리는 future work로 언급된다 [src: two-different-types-of-agent-authorization]. (메모리 정책 정본=Part 5; deepagents 내부 압축=CH-22.)
- **HITL 부재로 인한 위험 행동 자동 실행**: 고정 자격 + 채널 노출 조합에서 발송·결제 같은 행동을 게이팅하지 않으면 통제 불능이 된다. 민감 행동 앞에 HITL 게이트를 둔다 [src: two-different-types-of-agent-authorization].

## Worked Example

자영업 운영 OS의 "예약 응대 에이전트"를 단일 seam으로 보호한다고 하자. 이 에이전트는 들어오는 문의에 답하고, 캘린더로 예약 슬롯을 잡고, 확정 메시지를 보낸다.

1. **Authorization 결정**: 누가 문의하든 같은 가게 캘린더를 보고 사장 명의로 응답해야 하므로, 사용자 대리(on-behalf-of)가 아니라 **고정 자격(Claw 유형)**이 맞다. 이 선택은 보고된 Email Agent 사례 — "누가 메일을 보내든 내 캘린더를 보고 내 대신 응답" — 와 정확히 같은 형태다 [src: two-different-types-of-agent-authorization].
2. **HITL 게이트**: 슬롯 조회는 읽기라 자유롭게 두되, **예약 확정·취소·발송**은 민감 행동이므로 사람 승인 뒤에만 실행되게 게이팅한다. 보고된 사례에서도 메일·캘린더 발송이 HITL 뒤에 놓였다 [src: two-different-types-of-agent-authorization].
3. **Seam 배치(Monitor)**: middleware seam을 LLM mode + MCP mode로 켜고 먼저 **Monitor**로 돌린다. 같은 입력(정상 문의, prompt injection 시도, 민감 데이터 요청)을 나란히 흘려 결정 trace·분류를 수집한다 [src: secure-agents-cisco-ai-defense].
4. **Enforce 전환**: 분류 신뢰가 쌓이면 **Enforce**로 올린다. 이제 prompt injection·exfiltration 패턴은 감사 가능한 이유와 함께 차단되고, 에이전트는 예측 가능하게 멈춘다 [src: secure-agents-cisco-ai-defense].
5. **감사**: 차단·허용 결정마다 `request_id`/`run_id`와 raw 로그가 남으므로, "왜 이 문의가 막혔나"를 trace로 재구성한다 [src: secure-agents-cisco-ai-defense].

결과적으로 보안 로직은 도구·프롬프트에 흩어지지 않고 seam 한 곳에 모이며, authorization과 HITL은 같은 경계에서 함께 결정된다. (RBAC 매트릭스·승인 모델의 강제는 프롬프트가 아니라 본 레포의 `test/`가 책임진다는 점은 SPEC §5.1 원칙과 정렬된다.)

## 근거 (Sources)
- [src: secure-agents-cisco-ai-defense]
- [src: two-different-types-of-agent-authorization]
