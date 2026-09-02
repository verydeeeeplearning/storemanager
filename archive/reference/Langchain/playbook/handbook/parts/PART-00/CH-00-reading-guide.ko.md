```json
{
  "id": "HB-00-reading-guide",
  "title": "핸드북 읽는 법과 출처 권위 등급 (Reading Guide & Authority Order)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-00",
  "chapter": "CH-00",
  "topic_tags": [
    "loop_engineering"
  ],
  "local_contract_refs": [
    {
      "path": "AGENTS.md",
      "contract": "authority order and evidence discipline",
      "section": ""
    },
    {
      "path": "reference/Langchain/playbook/README.md",
      "contract": "authority order",
      "section": ""
    },
    {
      "path": "reference/Langchain/playbook/conflicts.md",
      "contract": "conflict and evidence policy",
      "section": ""
    }
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "AGENTS.md",
      "url": "",
      "title": "AGENTS.md",
      "evidence_role": "binding_contract",
      "line_or_section": "authority order and evidence discipline"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "reference/Langchain/playbook/README.md",
      "url": "",
      "title": "reference/Langchain/playbook/README.md",
      "evidence_role": "binding_contract",
      "line_or_section": "authority order"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "reference/Langchain/playbook/conflicts.md",
      "url": "",
      "title": "reference/Langchain/playbook/conflicts.md",
      "evidence_role": "binding_contract",
      "line_or_section": "conflict and evidence policy"
    }
  ],
  "generated_at": "2026-06-18T23:51:51.516351+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 핸드북 읽는 법과 출처 권위 등급 (Reading Guide & Authority Order)

이 챕터는 핸드북의 다른 모든 챕터를 읽기 전에 먼저 읽어야 하는 **META 챕터**다. 여기서 다루는 것은 LangChain API가 아니라 "이 핸드북을 어떻게 신뢰하고, 어떤 문장을 근거로 코드를 작성할 것인가"라는 규율이다. 이 핸드북은 제품 스펙이 아니며 테스트의 대체물도 아니다. 그 목적은 Codex·Claude Code 같은 코딩 에이전트가 Store OS 하네스를 효율적으로 구현하도록 돕되, **로컬 권위(local authority)를 보존**하는 것이다 [contract: reference/Langchain/playbook/README.md]. 따라서 이 챕터를 건너뛰면 나머지 챕터의 인용 토큰이 "왜 거기 붙어 있는지"를 알 수 없게 된다.

## 핵심 개념 (Mental Model)

핵심 멘탈 모델은 단 하나의 부등식으로 압축된다.

> **Store OS 로컬 contract/test/plan > full-content 공식 LangChain docs > 2026 LangChain 블로그 full content > `docs/llm.txt` 링크(discovery 전용)** [contract: reference/Langchain/playbook/README.md] [contract: reference/Langchain/playbook/conflicts.md]

이 부등식이 "권위 등급(authority order)"이며, 핸드북의 모든 문장은 이 등급 위 어딘가에서 근거를 끌어온다. 등급이 높은 출처가 낮은 출처와 충돌하면 **항상 높은 쪽이 이긴다**. 특히 어떤 추천이 Store OS 테스트나 port와 충돌하면 Store OS가 이긴다 [contract: reference/Langchain/playbook/README.md].

세 가지 보조 개념이 이 부등식을 실제로 강제 가능하게 만든다.

1. **근거 역할(evidence role)의 구분.** 같은 문서라도 "구속력 있는 계약(binding_contract)"으로 인용될 수도, "발견 전용(discovery)"으로만 인용될 수도 있다. `docs/llm.txt`의 링크 항목처럼 `source_status=docs_link_only`인 출처는 오직 `evidence_role=discovery`로만 사용된다 [contract: reference/Langchain/playbook/conflicts.md]. 즉 무엇을 *찾으러 갈지*는 알려주지만, API 의미·보안 요건·구현 근거가 될 수는 없다.

2. **인라인 인용 토큰(inline citation token).** 모든 load-bearing 주장에는 문장 끝에 출처 토큰이 붙는다. 로컬 contract는 `[contract: <path>]`, 2026 블로그는 `[src: reference/Langchain/articles/<slug>/article.md]` 형태다. 이 토큰은 장식이 아니라 **citation lint가 빌드에서 강제**하는 검증 대상이다 — 근거 없는 주장은 build red로 이어진다.

3. **정직성 규칙(honesty rules).** 블로그는 패턴/아키텍처 증거이지 normative API가 아니다. 소스에 없는 API 시그니처는 지어내지 않고 "공식 docs 캐싱 필요(discovery-only)"로 명시 플래그한다. 벤더 수치는 "보고된 결과(reported)"로만 인용한다.

이 세 가지가 합쳐지면, 핸드북을 읽는 개발자는 어떤 문장이 "구현 시 그대로 믿어도 되는 계약"이고 어떤 문장이 "출발점일 뿐 검증이 필요한 발견"인지 한눈에 구별할 수 있다.

## 아키텍처 다이어그램 (mermaid/ascii)

권위 등급과 근거 흐름을 함께 그리면 다음과 같다.

```mermaid
flowchart TD
    subgraph AUTH["권위 등급 (Authority Order) — 위가 강함"]
        A1["1. Store OS local contracts / tests / plans<br/>evidence_role = binding_contract"]
        A2["2. Official LangChain docs (full local content)"]
        A3["3. 2026 LangChain blog (full content) — article.md"]
        A4["4. docs/llm.txt links — discovery only"]
        A1 --> A2 --> A3 --> A4
    end

    A1 -. "충돌 시 항상 우선" .-> WIN["Store OS wins"]
    A3 -. "패턴/아키텍처 증거 O<br/>normative API X" .-> NOTE1
    A4 -. "evidence_role = discovery 만 허용" .-> NOTE2["API 의미 추론 금지"]

    subgraph CITE["인용 토큰 → citation lint (build gate)"]
        C1["[contract: path]"]
        C2["[src: .../article.md]"]
        C1 --> LINT
        C2 --> LINT
        LINT{"근거 토큰 존재?"}
        LINT -- "yes" --> GREEN["build green"]
        LINT -- "no (hallucinated API)" --> RED["build red"]
    end
```

읽는 순서(에이전트 사용 흐름)는 별도의 사이클을 이룬다 [contract: reference/Langchain/playbook/README.md].

```text
   ┌─────────────────────────────────────────────────────────────┐
   │ 1. lookup.yml 에서 시작                                       │
   │ 2. 관련 card 열기                                             │
   │ 3. 모든 local_contract_refs 경로를 코드 수정 전에 연다        │
   │ 4. source_refs 는 "지원 증거"로만, authority 로 보지 않는다   │
   │ 5. card/chapter 가 지정한 checklist 테스트를 돌린다           │
   │ 6. 추천이 Store OS test/port 와 충돌하면 → Store OS wins      │
   └─────────────────────────────────────────────────────────────┘
```

핸드북(서사형 챕터)과 cards/lookup(2차 머신 인덱스)은 같은 권위 등급을 공유하면서 역할만 나눈다: lookup/cards는 "어디로 갈지"를 빠르게 라우팅하고, 핸드북 챕터는 "왜·어떻게"를 깊이 있게 서술한다. 둘 다 결국 동일한 `local_contract_refs`로 수렴한다.

## 코드 워크스루 (annotated)

아래는 citation lint가 강제하는 규율을 드러내는 **의사코드(pseudocode)** 다. (실제 lint 구현 시그니처는 배정 소스에 없으므로, 정확한 시그니처는 공식 docs/구현 캐싱 필요 — discovery-only.)

```python
# pseudocode: 핸드북 챕터를 빌드 게이트에 통과시키는 규율
# 근거: README "Agent Usage" + conflicts "Required Evidence" [src: ...README.md][src: ...conflicts.md]

AUTHORITY_ORDER = [
    "store_os_contract_test_plan",   # 1 — 최상위, 충돌 시 항상 승리
    "official_docs_full_content",    # 2
    "blog_2026_article_md",          # 3 — 패턴 증거이지 normative API 아님
    "docs_link_only",                # 4 — discovery 전용
]

def validate_claim(claim):
    # (a) load-bearing 주장은 반드시 인용 토큰을 가진다.
    if claim.is_load_bearing and not claim.citation:
        fail("build red: uncited load-bearing claim")   # citation lint 강제

    # (b) docs_link_only 출처는 discovery 역할로만 인용 가능하다.
    if claim.source_status == "docs_link_only":
        assert claim.evidence_role == "discovery", \
            "docs/llm.txt 제목으로 API 의미를 추론하지 말 것"   # [src: conflicts.md]

    # (c) 블로그를 구속력 있는 보안 요건으로 쓰지 않는다.
    if claim.source_type == "blog_2026" and claim.role == "security_requirement":
        fail("블로그는 binding Store OS security requirement 아님")  # [src: conflicts.md]

    # (d) 소스에 없는 API는 사실로 단정하지 않고 플래그한다.
    if claim.asserts_api and not claim.api_in_source:
        flag("공식 docs 캐싱 필요 (discovery-only)")   # NO hallucinated API

def implementation_ready(card):
    # 구현 착수 전 게이트: contract_refs 없는 card 로는 코드 작성 금지.
    assert card.local_contract_refs, \
        "implementation-ready card must include local_contract_refs"   # [src: conflicts.md]
    for ref in card.local_contract_refs:
        open_file(ref.path)   # "모든 local_contract_refs 경로를 열기 전 구현 금지" [src: README.md]
```

이 의사코드의 각 분기는 그대로 `conflicts.md`의 "Forbidden Uses"/"Required Evidence" 조항과 `README.md`의 "Agent Usage" 단계에 1:1로 대응한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use (이렇게 인용/사용) | Avoid (이렇게 하지 말 것) | 근거 |
|------|------------------------|---------------------------|------|
| Store OS port/RLS/HITL/approval/outbox 동작 정의 | 로컬 contract/test를 `[contract: path]`로 인용 | 블로그 문구로 대체 | [contract: reference/Langchain/playbook/conflicts.md] |
| LangChain API 정확한 의미가 필요 | full-content 공식 docs(등급 2) 인용 | `docs/llm.txt` 제목으로 의미 추론 | [contract: reference/Langchain/playbook/conflicts.md] |
| 아키텍처/패턴 아이디어 | 2026 article.md를 `[src: .../article.md]`로(패턴 증거) | 블로그를 normative API/보안 요건으로 | [contract: reference/Langchain/playbook/README.md] [contract: reference/Langchain/playbook/conflicts.md] |
| 무엇을 찾을지 탐색 | `docs/llm.txt` 링크를 discovery 역할로 | discovery 출처를 구현 근거로 | [contract: reference/Langchain/playbook/conflicts.md] |
| card에서 구현 착수 | 모든 `local_contract_refs` 열기 → checklist 테스트 실행 | refs 미개봉 상태로 코드 수정 | [contract: reference/Langchain/playbook/README.md] |
| 추천 vs Store OS 테스트 충돌 | Store OS를 따른다(Store OS wins) | 핸드북 추천을 우선 | [contract: reference/Langchain/playbook/README.md] |
| 벤더 벤치마크 수치 | "보고된 결과(reported)"로만 인용 | 수치를 일반화/단정 | (정직성 규칙) |

**Use-When 요약:** 등급이 높은 출처가 그 주장을 *직접* 뒷받침할 때만 그 주장을 load-bearing으로 쓴다.
**Avoid-When 요약:** 권한 강제(`ToolPolicyGateway`, `ModelGatewayPort`), RLS, HITL, approval, outbox 검사를 프롬프트 지시로 대체하려는 순간 멈춘다 [contract: reference/Langchain/playbook/conflicts.md].

## Failure Modes & Troubleshooting

| 실패 모드 | 증상 | 원인 | 처방 |
|-----------|------|------|------|
| Uncited load-bearing claim | citation lint 실패 → build red | 문장 끝 인용 토큰 누락 | `[contract:]`/`[src:]` 부착, 등급 1~3 출처로 뒷받침 |
| Hallucinated API | 소스에 없는 시그니처/클래스/파라미터를 사실처럼 서술 | 기억/추측으로 작성 | "공식 docs 캐싱 필요(discovery-only)" 플래그로 전환 |
| Discovery 오용 | `docs/llm.txt` 제목에서 API 의미 추론 | 등급 4를 등급 2처럼 사용 | discovery 역할로 강등, 실제 의미는 full-content docs로 검증 [contract: reference/Langchain/playbook/conflicts.md] |
| 블로그를 보안 요건으로 | 블로그 문구가 binding security로 인용됨 | 등급 3을 등급 1로 격상 | 로컬 contract/test로 재근거화 [contract: reference/Langchain/playbook/conflicts.md] |
| 게이트 우회 | 프롬프트로 `ToolPolicyGateway`/RLS/HITL/approval/outbox 대체 | 정책을 프롬프트 레벨에서 흉내 | 코드/테스트로 강제 — 프롬프트 대체 금지 [contract: reference/Langchain/playbook/conflicts.md] |
| 무계약 구현 | `local_contract_refs` 없는 card로 코드 작성 | 게이트 미충족 | refs 추가·개봉 후 착수 [contract: reference/Langchain/playbook/README.md] |
| 권위 역전 | 추천이 Store OS 테스트를 무시 | authority order 미적용 | Store OS wins로 되돌림 [contract: reference/Langchain/playbook/README.md] |

troubleshooting의 공통 원칙: **충돌은 추측이 아니라 권위 등급으로 해소**한다. 등급이 모호하면 더 낮은 등급으로 강등(보수적)하고, 필요한 근거를 등급 1~2에서 다시 확보한다.

## Worked Example

상황: 어떤 article.md가 "도구 호출은 정책 게이트웨이를 거치도록 프롬프트에 명시하면 충분하다"고 주장한다고 하자. 이를 그대로 Store OS 하네스에 반영해도 될까?

1. **권위 등급 적용.** 이 주장은 등급 3(블로그)이다. 도구 권한 강제는 Store OS의 `ToolPolicyGateway`/RLS/HITL/approval/outbox 영역이며, 이는 등급 1 contract/test의 관할이다 [contract: reference/Langchain/playbook/conflicts.md].
2. **Forbidden Use 점검.** `conflicts.md`는 "프롬프트 지시로 `ToolPolicyGateway`, `ModelGatewayPort`, RLS, HITL, approval, outbox 검사를 대체하지 말 것"을 명시한다 [contract: reference/Langchain/playbook/conflicts.md]. 따라서 블로그 주장은 *패턴 영감*으로만 받아들이고, 강제는 코드/테스트로 한다.
3. **인용 규율.** 챕터에 이 패턴을 적되, 문장은 `[src: <article-slug>]`(예: `[src: reference/Langchain/articles/<slug>/article.md]`) 형식으로 인용하고 "이는 normative API/보안 요건이 아니라 패턴 증거"임을 명시한다.
4. **구현 게이트.** 실제 코드로 옮기려면 해당 card의 모든 `local_contract_refs`(예: 정책 게이트웨이 contract, 관련 test)를 먼저 연다 [contract: reference/Langchain/playbook/README.md]. refs가 없으면 그 card는 implementation-ready가 아니다 [contract: reference/Langchain/playbook/conflicts.md].
5. **충돌 해소.** 만약 article 추천이 `src/domain/interfaces/ports.py`의 port 계약이나 `test/`의 보안 테스트와 어긋나면 → **Store OS wins** [contract: reference/Langchain/playbook/README.md].
6. **API 정직성.** article에 구체 클래스/시그니처가 없으면 지어내지 않고 "정확한 시그니처는 공식 docs 캐싱 필요(discovery-only)"로 남긴다.

결과: 블로그의 패턴 아이디어는 살리되, 강제·계약·테스트는 Store OS 등급 1에서 끌어온 형태로 챕터가 완성된다. 이 절차가 핸드북 전체에서 반복되는 표준 워크플로다. (서사 챕터와 cards/lookup의 분담, 더 깊은 도구 정책 패턴은 후속 Part의 capability 챕터를 참조 — 예: CH-03~CH-08 범위.)

## 근거 (Sources)
- [contract: AGENTS.md] — playbook은 advisory, Store OS local contracts/tests/plans가 authoritative. `local_contract_refs` 전부 열기 전 구현 금지. `docs_link_only`는 discovery 전용(API/보안/구현 근거 불가).
- [contract: reference/Langchain/playbook/README.md] — Authority Order(1 로컬 contract/test/plan > 2 full-content docs > 3 2026 블로그 > 4 `docs/llm.txt` discovery), Agent Usage 6단계, Store OS wins.
- [contract: reference/Langchain/playbook/conflicts.md] — Precedence, Forbidden Uses(프롬프트로 게이트 대체 금지, 블로그를 보안 요건으로 금지, `docs/llm.txt` 제목으로 API 추론 금지), Required Evidence(`local_contract_refs` 필수, `docs_link_only`는 `evidence_role=discovery`만).
