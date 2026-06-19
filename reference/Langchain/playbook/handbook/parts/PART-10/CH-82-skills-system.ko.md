```json
{
  "id": "HB-82-skills-system",
  "title": "Skills 시스템: progressive disclosure로 전문성 주입(정본)",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-10",
  "chapter": "CH-82",
  "topic_tags": [
    "context_memory_vfs"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langchain-skills/article.md",
      "url": "https://www.langchain.com/blog/langchain-skills",
      "title": "langchain-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langsmith-cli-skills/article.md",
      "url": "https://www.langchain.com/blog/langsmith-cli-skills",
      "title": "langsmith-cli-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Skills 시스템: progressive disclosure로 전문성 주입(정본)

코딩 에이전트(coding agent)에게 특정 도메인의 전문성을 주입하는 가장 단순한 방법은 "프롬프트에 다 때려넣기"다. 그러나 이 방법은 context window가 커질수록 성능이 떨어진다는 잘 알려진 한계에 부딪힌다. Skills 시스템은 이 문제를 progressive disclosure(점진적 공개)라는 메커니즘으로 우회한다. 즉, 도메인 지식을 markdown 파일과 script 묶음으로 외부화해 두고, 에이전트가 **해당 작업에 관련이 있을 때에만** 그 묶음을 동적으로 불러오게 한다 [src: langchain-skills]. 이 챕터는 Skills의 mental model, 아키텍처, 도입 워크스루, 그리고 운영상의 실패 모드를 다룬다. Skills는 이 핸드북 전체에서 본 챕터(CH-82)가 정본이며, 다른 챕터는 cross-ref만 둔다.

## 핵심 개념 (Mental Model)

Skill은 "특화된 도메인에서 코딩 에이전트의 성능을 끌어올리는 curated instructions·scripts·resources의 묶음"이다 [src: langchain-skills]. 핵심은 **정적 주입이 아니라 동적 검색**이라는 점이다. 모든 지식을 system prompt에 상주시키는 대신, skill은 작업과의 관련성이 확인된 순간에만 retrieval된다 [src: langchain-skills].

이 설계의 근거는 경험칙이다: 역사적으로 에이전트에게 너무 많은 도구를 주면 오히려 성능이 저하된다 [src: langchain-skills]. progressive disclosure는 이 "선택의 역설"을 회피한다. 에이전트가 항상 보는 것은 skill의 얇은 진입점(이름·설명 수준)뿐이고, 실제 본문(상세 instructions, script)은 필요할 때 펼쳐진다. 그 결과 context는 작게 유지되면서도, 깊이가 필요한 순간에는 전문성이 손에 들어온다.

세 가지 속성을 기억하면 된다. 첫째, **portable·shareable** — skill은 markdown 파일과 script로만 구성되어 on-demand로 가져올 수 있고, skill 기능을 지원하는 어떤 코딩 에이전트로도 이식 가능하다 [src: langchain-skills]. 둘째, **도메인 단위 모듈화** — LangChain 생태계용으로 공개된 묶음은 11개 skill을 LangChain / LangGraph / Deep Agents 3개 범주로 나눈다 [src: langchain-skills]. 셋째, **에이전트-네이티브 도구와의 결합** — skill의 guidance가 CLI 같은 실행 도구와 합쳐질 때, 에이전트는 터미널만으로 한 생태계를 유창하게 항해할 수 있게 된다 [src: langsmith-cli-skills].

여기서 중요한 정직성 플래그: 본 챕터의 모든 수치(pass rate 등)는 벤더가 자체 eval set에서 **보고한 결과(reported)** 다. 예컨대 skill 적용으로 Claude Code의 LangChain·LangGraph·Deep Agent 작업 통과율이 25%→95%로, LangSmith 작업은 17%→92%로 올랐다고 보고된다 [src: langchain-skills][src: langsmith-cli-skills]. 이는 패턴/효과의 방향성 증거이지 보장된 벤치마크가 아니다.

## 아키텍처 다이어그램 (mermaid/ascii)

progressive disclosure의 흐름을 ASCII로 그리면 다음과 같다. 에이전트는 항상 "얇은 인덱스"만 들고 있다가, task 관련성이 확인되면 본문을 펼친다.

```
            ┌──────────────────────────────────────────┐
            │            Coding Agent (Claude)          │
            │   context window: 얇게 유지                │
            └───────────────┬──────────────────────────┘
                            │ 1) task 도착
                            ▼
            ┌──────────────────────────────────────────┐
            │   Skill Index (이름 + 짧은 설명만 상주)    │
            │   [langchain] [langgraph] [deepagents]    │
            │   [trace] [dataset] [evaluator] ...       │
            └───────────────┬──────────────────────────┘
                            │ 2) 관련성 매칭 (progressive disclosure)
                            ▼
            ┌──────────────────────────────────────────┐
            │   선택된 Skill 본문 펼침 (on demand)       │
            │   ├─ instructions.md  (도메인 guidance)    │
            │   └─ scripts/         (실행 가능 도구)      │
            └───────────────┬──────────────────────────┘
                            │ 3) script가 외부 도구 호출
                            ▼
            ┌──────────────────────────────────────────┐
            │   Agent-native CLI (예: LangSmith CLI)    │
            │   fetch traces / curate datasets / run    │
            │   experiments  ── 터미널-퍼스트            │
            └──────────────────────────────────────────┘
```

LangSmith 스킬이 만들어 내는 "선순환(virtuous cycle)"은 데이터 흐름이라기보다 개선 루프다. mermaid로 그리면:

```mermaid
flowchart LR
    A[agent에 tracing 추가] --> B[trace 생성으로 동작 디버깅]
    B --> C[trace로 testing dataset 구성]
    C --> D[evaluator로 correctness 검증]
    D --> E[eval+human feedback로 아키텍처 반복]
    E --> A
```

이 루프 자체는 LangSmith 스킬이 보고한 5단계 워크플로(tracing 추가 → trace 디버깅 → dataset 구성 → evaluator 작성 → 반복)를 옮긴 것이다 [src: langsmith-cli-skills]. 단, 이 루프의 eval 메커니즘 정본은 Part 8이며, 여기서는 skill이 그 루프의 진입점을 제공한다는 관계만 다룬다.

## 코드 워크스루 (annotated)

Skill은 코드라기보다 "설치되는 자산"에 가깝다. 공개된 설치 경로는 `npx skills`를 쓴다. 아래는 LangChain 생태계 skill을 현재 프로젝트에 설치하는 명령이다.

```bash
# 현재 프로젝트(local)에 모든 langchain skill 설치
npx skills add langchain-ai/langchain-skills --skill '*' --yes
```

위 명령은 현재 프로젝트 범위에 skill을 추가한다. `--skill '*'`는 묶음 내 모든 skill을 의미하고 `--yes`는 확인 프롬프트를 건너뛴다. 이 형태는 보고된 설치 절차를 그대로 옮긴 것이다 [src: langchain-skills].

```bash
# 전역(global) 설치 — 모든 프로젝트에서 사용
npx skills add langchain-ai/langchain-skills --skill '*' --yes --global

# 특정 에이전트(claude-code)에 연결
npx skills add langchain-ai/langchain-skills --agent claude-code --skill '*' --yes --global
```

`--global`은 프로젝트 경계를 넘어 모든 프로젝트에서 skill을 쓰게 하고, `--agent claude-code`는 특정 코딩 에이전트에 skill을 연결한다 [src: langchain-skills]. LangSmith skill도 동일한 `npx skills add` 인터페이스를 쓰되 대상 repo만 `langchain-ai/langsmith-skills`로 바뀐다 [src: langsmith-cli-skills].

LangSmith의 경우 skill 단독으로는 부족하고, 실행을 담당하는 CLI가 핵심에 놓인다. CLI는 별도 설치 스크립트로 들어온다.

```bash
# LangSmith CLI 설치 (agent-native 실행 도구)
curl -sSL https://raw.githubusercontent.com/langchain-ai/langsmith-cli/main/scripts/install.sh | sh
```

이 CLI는 "agent-native"로 설계되어 trace fetch, dataset 큐레이션, experiment 실행 같은 building block을 터미널에서 제공한다 [src: langsmith-cli-skills]. skill의 guidance(언제·어떻게 호출할지)와 CLI의 실행력(무엇을 할 수 있는지)이 결합되어야 에이전트가 LangSmith를 유창하게 다룬다 [src: langsmith-cli-skills].

> 정직성 플래그: 위 명령의 정확한 플래그 집합·하위 명령(subcommand) 시그니처·반환 스키마는 블로그가 패턴으로 제시한 수준이며, 정확한 CLI 인터페이스는 공식 docs 캐싱이 필요하다(discovery-only). `npx skills`의 전체 옵션 표면도 마찬가지로 vendor docs 확인이 필요하다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use Skills | 이유 / 비고 |
|---|---|---|
| 특정 생태계(LangChain/LangGraph/Deep Agents) API를 에이전트가 자주 틀림 | ✅ Use | curated guidance가 통과율을 크게 끌어올린다고 보고됨 [src: langchain-skills] |
| 에이전트가 LangSmith로 trace/dataset/eval을 다뤄야 함 | ✅ Use (+CLI) | skill+CLI 결합이 터미널-퍼스트 개선 루프를 만든다 [src: langsmith-cli-skills] |
| 도메인 지식이 크고, 항상 필요하진 않음 | ✅ Use | progressive disclosure로 필요할 때만 펼쳐 context를 아낌 [src: langchain-skills] |
| 여러 코딩 에이전트/프로젝트로 같은 전문성을 이식하고 싶음 | ✅ Use | markdown+script라 portable·shareable [src: langchain-skills] |
| 작업이 단발성이고 지식이 한 문장이면 충분 | ⚠️ Avoid | skill 인프라 오버헤드가 이득을 넘어섬 |
| 모든 지식을 무조건 항상 로드하려는 의도 | ⚠️ Avoid | "도구 과다 → 성능 저하" 함정을 그대로 재현 [src: langchain-skills] |
| skill 본문이 검증되지 않은 위험 명령을 담고 있음 | ⚠️ Avoid | 공급망/권한 위험 — 본 레포 권한·격리는 코드/테스트가 강제 |

## Failure Modes & Troubleshooting

**1) 과다 로딩(over-disclosure).** progressive disclosure의 목적은 관련 skill만 펼치는 것인데, 매칭 기준이 느슨하면 다수 skill이 한꺼번에 펼쳐져 context가 부푼다. 이는 skill이 우회하려던 바로 그 "도구 과다 → 성능 저하" 문제로 회귀한다 [src: langchain-skills]. 증상은 응답 품질 저하·일관성 붕괴. 처방은 skill 설명(진입점)을 명확·배타적으로 작성해 매칭 정밀도를 높이는 것.

**2) skill만 있고 실행 도구가 없음.** LangSmith 작업처럼 guidance가 외부 시스템 조작을 전제하면, skill 텍스트만으로는 동작이 완결되지 않는다. CLI 같은 agent-native 실행 도구가 빠지면 에이전트는 "방법은 알지만 실행은 못 하는" 상태가 된다 [src: langsmith-cli-skills]. 처방: skill과 CLI를 한 세트로 설치·검증.

**3) 설치 범위 혼동(local vs global).** `--global` 없이 설치하면 현재 프로젝트에만 적용되고, 다른 프로젝트에서 "왜 skill이 안 보이지?" 증상이 난다. 반대로 무분별한 `--global`은 의도치 않은 전역 영향을 만든다. 두 범위의 명령이 명시적으로 구분되어 있으므로 의도에 맞게 선택한다 [src: langchain-skills].

**4) 효과 기대치 오설정.** 보고된 25%→95%, 17%→92% 향상은 벤더 eval set 기준의 reported 수치다 [src: langchain-skills][src: langsmith-cli-skills]. 자기 도메인에서 동일 폭의 향상을 가정하면 안 된다. 처방: 자체 eval(Part 8 메커니즘)로 측정한다.

**5) 공급망/신뢰 경계.** skill은 외부 repo에서 받아오는 markdown+script다. script가 실행 권한을 갖는 만큼, 출처 미검증 skill은 권한·격리 위험이 된다. 본 레포 원칙상 권한·격리는 프롬프트가 아니라 코드/테스트로 강제하므로, skill 도입 시에도 동일 게이트를 통과시켜야 한다.

## Worked Example

상황: "내 가게 매니저" 백엔드의 LangGraph 커널에 HITL resume 동작을 추가했는데, 에이전트가 LangGraph primitive 사용을 자꾸 틀린다고 하자. 목표는 두 가지 — (a) 에이전트가 LangGraph 패턴을 정확히 쓰게 만들고, (b) 변경 후 동작을 trace로 검증하는 루프를 세우는 것.

1단계 — 전문성 주입. LangChain 생태계 skill을 프로젝트에 설치한다.

```bash
npx skills add langchain-ai/langchain-skills --agent claude-code --skill '*' --yes
```

이제 에이전트는 평소엔 skill 인덱스만 들고 있다가, "LangGraph HITL/durable execution" 류 작업에 닿는 순간 해당 skill 본문을 펼쳐 primitive 사용법을 끌어온다 [src: langchain-skills]. LangGraph skill이 정확히 이 native 지원(Human In the Loop, durable execution 등) guidance를 담고 있다 [src: langchain-skills].

2단계 — 검증 루프. LangSmith skill과 CLI를 설치한다.

```bash
curl -sSL https://raw.githubusercontent.com/langchain-ai/langsmith-cli/main/scripts/install.sh | sh
npx skills add langchain-ai/langsmith-skills --agent claude-code --skill '*' --yes
```

3단계 — 선순환 가동. 에이전트는 이제 다음 루프를 돈다: 코드에 tracing을 붙이고 → trace를 생성해 동작을 디버깅하고 → 그 trace로 testing dataset을 만들고 → evaluator로 correctness를 검증하고 → eval과 human feedback으로 아키텍처를 반복한다 [src: langsmith-cli-skills]. 핵심은 이 모든 building block(trace fetch, dataset 큐레이션, experiment 실행)을 터미널에서 수행한다는 점이다 [src: langsmith-cli-skills].

결과 해석: 보고된 향상폭(LangGraph류 25%→95%, LangSmith류 17%→92%)은 방향성 근거일 뿐이므로 [src: langchain-skills][src: langsmith-cli-skills], 실제 채택 판단은 본 레포의 커널 테스트(`pytest`)와 자체 eval로 확인한다. durable execution/checkpoint의 정본 메커니즘은 CH-11, streaming은 CH-12를 참조하고, 여기서는 skill이 그 영역 guidance의 진입점을 제공한다는 관계만 성립한다.

## 근거 (Sources)
- [src: langchain-skills] — Skills 정의, progressive disclosure 근거, portable/shareable 속성, 11개 skill 3범주, 설치(`npx skills`, local/global/agent), 보고된 25%→95%.
- [src: langsmith-cli-skills] — LangSmith CLI(agent-native, 터미널-퍼스트), 3개 skill(trace/dataset/evaluator), 5단계 선순환 루프, CLI 설치 스크립트, 보고된 17%→92%.
