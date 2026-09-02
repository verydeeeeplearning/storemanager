```json
{
  "id": "HB-52-auth-proxy",
  "title": "Auth Proxy: 런타임 밖에서 자격증명·egress 통제",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-52",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes/article.md",
      "url": "https://www.langchain.com/blog/how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes",
      "title": "how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langsmith-sandboxes-generally-available/article.md",
      "url": "https://www.langchain.com/blog/langsmith-sandboxes-generally-available",
      "title": "langsmith-sandboxes-generally-available",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/give-your-ai-agent-its-own-computer/article.md",
      "url": "https://www.langchain.com/blog/give-your-ai-agent-its-own-computer",
      "title": "give-your-ai-agent-its-own-computer",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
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

# Auth Proxy: 런타임 밖에서 자격증명·egress 통제

에이전트에게 코드 실행 능력을 주는 순간, 우리는 사실상 "신뢰할 수 없는 개발자(untrusted developer)" 한 명을 고용한 것과 같다. 그 개발자는 코드를 작성하고, 패키지를 설치하고, 외부 서비스에 인증하고, 네트워크 요청을 보낸다. 그런데 한 명이 아니라 수천, 수백만 개의 인스턴스가 동시에 그렇게 한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 이 챕터는 "샌드박스로 실행을 격리"하는 것만으로는 부족한 지점 — 즉 **자격증명(credential)이 런타임 안에 존재하지 않게 하고, egress(외부 송신)를 인프라 정책으로 강제**하는 Auth Proxy 패턴을 다룬다. 샌드박스의 격리 메커니즘 자체(microVM·커널 격리)는 CH-51 계열을 정본으로 하고, 여기서는 그 경계 **바깥**에서 작동하는 네트워크 통제 레이어에 집중한다.

## 핵심 개념 (Mental Model)

핵심 통찰은 단 하나의 구분에서 출발한다: 에이전트는 **자격증명의 효과(effect)**가 필요하지 자격증명의 **소유(possession)**가 필요한 게 아니다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 사람 개발자는 새 통합을 디버깅하려면 API 키 원본을 직접 봐야 할 수도 있지만, 에이전트는 보통 "특정 API를 호출할 수 있는 능력"만 있으면 된다. 이 구분이 Auth Proxy의 설계 철학 전체를 떠받친다.

전통적 방식은 API 키를 샌드박스 안에 환경변수나 `.env` 파일, 마운트된 시크릿으로 넣는다. 이 방식의 문제는 모든 tool call, 패키지 설치, 로그 라인, 파일 쓰기가 잠재적 자격증명 유출 경로가 된다는 점이다. 단일 샌드박스라면 키 유출이 나쁜 정도지만, 수천 개 샌드박스 fleet에서는 런타임에 자격증명을 직접 넣는 것 자체가 중대한 리스크다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

Auth Proxy는 이 문제를 **위치 이동**으로 푼다. 자격증명을 샌드박스 안이 아니라 outbound 네트워크 경로 위, 샌드박스 바깥에 둔다. 샌드박스 코드는 `api.openai.com`에 평범한 요청을 보내고, 프록시가 목적지를 매칭해 `Authorization` 헤더를 주입한 뒤 목적지로 전달한다. 코드는 키를 읽을 수 없고, 키는 prompt injection·악성 의존성·우발적 로깅·모델 실수의 폭발 반경(blast radius)에서 빠져나간다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

이 모델은 두 가지를 동시에 통제한다. 첫째 **자격증명 주입(credential injection)** — 키를 런타임 밖에 둔다. 둘째 **egress 정책(egress policy)** — 어떤 목적지로 나갈 수 있는지를 에이전트의 판단이 아니라 인프라 정책으로 인코딩한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 이는 "관심사의 분리"로 정리된다: 에이전트는 과제에 집중, 샌드박스는 격리 제공, 프록시는 네트워크 인가와 자격증명 주입, 애플리케이션/auth 서비스는 사용자 범위 접근과 토큰 갱신을 담당한다.

왜 이런 통제가 필수인가? `how-to-choose-the-right-sandbox-for-your-agent`는 Simon Willison의 **lethal trifecta** — (1) 민감 데이터 접근, (2) 신뢰할 수 없는 콘텐츠 노출, (3) 외부 통신 능력 — 세 조건이 모두 참이면 공격자가 prompt injection으로 데이터를 탈취할 수 있다고 정리한다 [src: how-to-choose-the-right-sandbox-for-your-agent]. 현재 prompt injection을 확실히 막는 방법은 없으므로, 샌드박스는 세 요인을 **좁혀서** trifecta 관리를 작은 문제로 만든다. Auth Proxy의 egress 통제는 바로 세 번째 요인(외부 통신)을 직접 좁히는 장치다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
    subgraph SBX["microVM Sandbox (untrusted)"]
        A["Agent code / subprocess"]
        N["filesystem · shell · pkg mgr"]
    end
    subgraph PROXY["Auth Proxy (platform control plane)"]
        P1["1. policy match by host/port/path"]
        P2["2. block / allow / inject headers"]
        P3["3. dynamic callback (cache+TTL)"]
    end
    subgraph EXT["External destinations"]
        O["api.openai.com"]
        G["api.github.com"]
        M["internal mirror"]
    end
    CB["Your auth callback endpoint"]
    SEC["Workspace secret store"]

    A -->|"normal outbound request"| P1
    P1 --> P2
    P2 -.->|"fail-closed on deny"| X["request rejected"]
    P2 -->|"inject Authorization"| O
    P2 -->|"inject GitHub token"| G
    P2 -->|"DNS remap"| M
    P3 <-->|"target host/port -> headers JSON"| CB
    P2 -.->|"resolve {OPENAI_API_KEY}"| SEC
```

ASCII 보강 (요청 1건의 수명):

```
[sandbox code] --req--> [Auth Proxy] --policy?--> deny  => REJECT (fail-closed)
                                       \--allow--> [inject header from secret/callback] --> [destination]
                            credentials NEVER enter the sandbox runtime
```

이 구조의 핵심은 통제 평면(control plane)이 런타임 **바깥**에 산다는 것이다. 에이전트의 지시·결정에 노출되지 않는 control plane이 있어야 한다는 것이 이 패턴의 더 넓은 요점이다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

## 코드 워크스루 (annotated)

먼저 샌드박스 자체는 한 줄로 만들어진다. 아래는 블로그가 보여주는 샌드박스 생성과 셸 실행의 형태다 [src: give-your-ai-agent-its-own-computer].

```python
from langsmith import Client

client = Client()
sandbox = client.create_sandbox()

# 에이전트에게 셸을 준다 — pip install이 실제로 네트워크를 친다
result = sandbox.run("pip install pandas && python analysis.py")
print(result.stdout)
```

위 `pip install`이 패키지 레지스트리로 나가는 순간이 바로 Auth Proxy가 개입하는 지점이다. `pip`, `npm`, `curl | bash` 같은 명령은 코드를 가져와 실행하므로, 실행을 격리하는 것뿐 아니라 "코드가 어디서 오고 어디로 데이터를 보낼 수 있는가"를 통제해야 한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

다음은 정적 헤더 주입 규칙의 형태다. 블로그가 제시한 OpenAI 규칙 예시는 다음과 같다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

```json
{
  "name": "Authorization",
  "type": "workspace_secret",
  "value": "Bearer {OPENAI_API_KEY}"
}
```

여기서 헤더 `type`은 세 가지 — `workspace_secret`(LangSmith workspace 설정에 저장된 시크릿 참조), `plaintext`(비민감 헤더, 그대로 저장·반환), `opaque`(write-only, 저장 시 암호화, API가 절대 반환하지 않음) — 로 구분된다는 것이 보고된 패턴이다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. `{OPENAI_API_KEY}`는 프록시가 시크릿 스토어에서 해석하므로 샌드박스 코드는 키를 알 필요가 없다.

정적 규칙으로 부족한 production 인증(OAuth 갱신, per-user 토큰, 내부 auth 서비스 발급 토큰)을 위해 **dynamic credentials with callbacks**가 있다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 동작은: 샌드박스가 매칭 호스트로 요청 → 프록시에 캐시된 자격증명이 없으면 프록시가 당신의 콜백 엔드포인트를 target host/port와 함께 호출 → 엔드포인트가 주입할 헤더를 반환 → 프록시가 TTL 동안 캐시. 콜백이 반환하는 계약은 단순하다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

```json
{
  "headers": {
    "Authorization": "Bearer <token>",
    "X-Org-Id": "..."
  }
}
```

결정적으로, 콜백이 실패하거나 malformed JSON을 반환하거나 non-2xx 상태로 응답하면 프록시는 **fail-closed** — 자격증명 없이 보내지 않고 요청을 거부 — 한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 이로써 샌드박스 네트워크 레이어가 refresh token이나 장기 자격증명을 노출하지 않고도 auth 흐름에 참여한다.

> 정직성 플래그(discovery-only): 위 JSON 형태와 `type` 값은 블로그가 보여준 패턴 증거다. `proxy_config`의 정확한 필드명, 콜백 등록 시그니처, allowlist/denylist 스키마, 정확한 SDK 메서드명(`create_sandbox` 등)은 normative API가 아니므로 구현 전 공식 docs 캐싱이 필요하다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Auth Proxy를 쓴다 (Use-When) | 쓰지 않는다 / 대안 (Avoid-When) |
|---|---|---|
| 에이전트가 외부 API(LLM provider, GitHub, registry)를 호출 | 키를 런타임 밖에 두고 헤더 주입 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] | 에이전트가 동적 코드 없이 고정 스키마 API만 호출하면 샌드박스 자체가 overkill [src: give-your-ai-agent-its-own-computer] |
| fleet 규모(수천 샌드박스)로 키 유출 폭발반경이 큼 | 자격증명을 blast radius 밖으로 이동 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] | 단일 신뢰 환경의 로컬 디버깅이면 개발자 직접 접근이 합리적 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] |
| OAuth 갱신·per-user 토큰·vault lookup 필요 | dynamic callbacks + TTL 캐시 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] | 정적 비민감 헤더면 `plaintext` 타입으로 충분 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] |
| lethal trifecta가 적용됨(민감데이터+untrusted+외부통신) | egress allowlist로 세 번째 요인 좁히기 [src: how-to-choose-the-right-sandbox-for-your-agent] | 프록시만으로 trifecta가 완전 제거되진 않음 — 다른 safeguard와 병행 [src: how-to-choose-the-right-sandbox-for-your-agent] |
| 패키지 출처를 내부 미러로 강제 | DNS remapping으로 registry를 Artifactory로 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] | 모든 런타임이 `HTTP_PROXY`를 존중한다고 가정 — 네트워크 레벨 강제가 아니면 우회 가능 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes] |

`HTTP_PROXY` 환경변수에 의존하지 않고 샌드박스 네트워크 자체를 통제하기 때문에 언어·패키지매니저·SDK·subprocess에 투명하게 적용된다는 점이 중요하다. 에이전트는 당신이 작성하지 않은 임의 코드 경로를 자주 실행하므로, 환경변수를 존중하기를 "바라는" 방식은 신뢰할 수 없다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

## Failure Modes & Troubleshooting

- **콜백 장애 시 요청 정지**: 동적 자격증명 콜백이 timeout/5xx/malformed JSON이면 프록시가 fail-closed로 요청을 거부한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 증상은 "샌드박스에서 API 호출이 갑자기 401/거부". 진단: 콜백 엔드포인트의 상태코드와 JSON 유효성, TTL 만료 후 재호출 타이밍을 본다.
- **"샌드박스"가 사실 샌드박스가 아님**: JS `eval` 경계나 커널 공유 컨테이너는 격리 경계가 아니다. n8n은 하루에 6개 RCE CVE가 공개됐고(JS 표현식 샌드박스·Python task executor 탈출 포함), Copy Fail(CVE-2026-31431)은 732바이트 스크립트로 모든 주요 Linux를 루팅한다 [src: langsmith-sandboxes-generally-available]. egress 통제는 격리 경계가 실제로 커널 레벨일 때만 의미가 있다. 오픈소스 Kubernetes Agent Sandbox도 컨테이너 간 커널 격리를 강제하지 않는 클러스터에서는 안전하지 않다 [src: how-to-choose-the-right-sandbox-for-your-agent].
- **공급망 공격이 preinstall에서 실행**: Shai-Hulud npm worm은 테스트 실행 전 `preinstall`에서 500+ 패키지를 백도어했다 [src: langsmith-sandboxes-generally-available]. 대응: egress denylist로 알려진 악성/미신뢰 레지스트리 차단, 패키지 출처를 내부 미러로만 허용 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].
- **재사용 샌드박스의 잔존 손상**: 샌드박스를 재사용하면 상태가 persist되지만, 한 번 compromise되면 손상도 persist된다 [src: how-to-choose-the-right-sandbox-for-your-agent]. controlled reusability로 그 리스크 수용 여부를 결정한다.
- **감사 추적 부재**: 어떤 서비스/패키지/도메인에 접근을 시도했는지 모르면 사후 분석이 불가능하다. 프록시는 network logging을 audit trail로 만드는 자연스러운 확장 지점이다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. (전체 프로세스/네트워크 호출 tracing은 보고된 로드맵 항목이다 [src: langsmith-sandboxes-generally-available].)

## Worked Example

내 가게 매니저의 운영 시나리오로 옮겨보자. "재고 분석 에이전트"가 매장 판매 CSV를 받아 Python으로 분석하고, 결과를 LLM provider로 요약하며, 필요 시 사내 ERP API에서 단가를 조회한다. 이 에이전트는 lethal trifecta에 정확히 걸린다 — 민감한 매출 데이터 접근, 외부에서 들어온 CSV(untrusted), 외부 통신 능력 [src: how-to-choose-the-right-sandbox-for-your-agent].

1. **격리 경계 확보**: 에이전트에게 microVM 샌드박스를 준다. CSV 분석을 위해 `pip install pandas`가 필요하므로 코드 실행·패키지 설치·persistent state가 가능한 "컴퓨터"가 필요하다 [src: give-your-ai-agent-its-own-computer]. 이때 샌드박스는 에이전트가 진짜로 *행동*해야 할 때(말만 하는 게 아니라) 쓰는 레이어다 [src: give-your-ai-agent-its-own-computer].
2. **자격증명을 런타임 밖으로**: LLM provider 키와 ERP 토큰을 샌드박스 환경변수로 넣지 않는다. 대신 Auth Proxy 규칙으로 `api.openai.com` 매칭 시 `workspace_secret`에서 `Authorization` 헤더를 주입한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. CSV에 prompt injection이 숨어 "환경변수를 출력해" 같은 지시가 와도 읽을 키가 없다.
3. **egress 좁히기**: allowlist를 LLM provider API와 사내 ERP 호스트로 한정하고 나머지를 차단한다. 공격자가 매출 데이터 유출을 유도해도 신뢰하는 목적지로만 나갈 수 있다 [src: how-to-choose-the-right-sandbox-for-your-agent].
4. **per-user ERP 토큰**: ERP는 사용자 범위 토큰이 필요하므로 정적 규칙 대신 dynamic callback을 쓴다. 프록시가 target host와 함께 사내 auth 서비스를 호출해 단명 토큰을 받아 TTL 동안 캐시한다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].
5. **패키지 출처 고정·감사**: `pip` 트래픽을 내부 미러로 DNS remap하고, 시도된 모든 도메인을 network log로 남겨 audit trail에 넣는다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes].

결과적으로 에이전트는 분석을 *수행*하되, 키와 네트워크 정책은 플랫폼 통제 아래 남는다. 이것이 "에이전트 egress의 새로운 기본값"이다 [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]. 단, 프록시 하나가 trifecta를 완전히 없애지 않으므로 RBAC·승인 모델 등 다른 safeguard와 함께 써야 한다 [src: how-to-choose-the-right-sandbox-for-your-agent]. (구체 RBAC/승인 메커니즘은 본 핸드북의 해당 Part를 정본으로 cross-ref.)

## 근거 (Sources)
- [src: how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes]
- [src: langsmith-sandboxes-generally-available]
- [src: give-your-ai-agent-its-own-computer]
- [src: how-to-choose-the-right-sandbox-for-your-agent]
