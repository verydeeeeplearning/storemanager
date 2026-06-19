```json
{
  "id": "HB-83-langsmith-cli",
  "title": "LangSmith CLI: agent-native terminal 루프",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-83",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langsmith-cli-skills/article.md",
      "url": "https://www.langchain.com/blog/langsmith-cli-skills",
      "title": "langsmith-cli-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/skills-in-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/skills-in-langsmith-fleet",
      "title": "skills-in-langsmith-fleet",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# LangSmith CLI: agent-native terminal 루프

에이전트 개발의 다음 병목은 "사람이 LangSmith 웹 UI를 클릭해서 trace를 보고, dataset을 만들고, experiment를 돌리는" 수작업 루프다. LangSmith CLI는 이 루프 전체를 terminal에서 실행 가능한 building block으로 노출하여, 코딩 에이전트(Claude Code, Cursor, Codex 등)가 사람을 거치지 않고도 LangSmith ecosystem을 다룰 수 있게 한다. 이 챕터는 CLI를 "agent-native control surface"로 보는 관점, skill을 통한 점진적 지식 주입(progressive disclosure), 그리고 Fleet에서 만든 skill을 코드 환경으로 끌어오는 portability 메커니즘을 다룬다. 이것은 Part 10(플랫폼 운영) 관점의 운영 도구 챕터다 — skill의 정본 메커니즘 정의는 CH-82를 보라.

## 핵심 개념 (Mental Model)

LangSmith CLI의 설계 의도는 한 문장으로 압축된다: **agent-native** — 즉 사람이 아니라 코딩 에이전트가 first-class user가 되도록 설계된 터미널 인터페이스다 [src: langsmith-cli-skills]. 전통적으로 LangSmith의 trace 조회·dataset 큐레이션·experiment 실행은 웹 콘솔에서 사람이 클릭하는 작업이었다. CLI는 이 동작들을 명령어 단위의 building block으로 쪼개어, terminal-first 에이전트가 LangSmith 안에서 "무엇이든" 할 수 있는 원자 연산을 제공한다 [src: langsmith-cli-skills].

핵심 통찰은 두 층으로 나뉜다.

**1층: CLI는 능력(capability)을 제공한다.** fetching traces, curating datasets, running experiments 같은 동작을 명령으로 노출한다 [src: langsmith-cli-skills]. CLI 자체는 "어떻게(how)"를 알지만 "언제·왜(when/why)"는 모른다.

**2층: Skill은 판단(guidance)을 제공한다.** skill은 curated instructions·scripts·resources로, 특정 도메인에서 에이전트 성능을 끌어올린다 [src: langsmith-cli-skills]. 결정적으로 skill은 **progressive disclosure**로 동적 로드된다 — 작업과 관련될 때만 해당 skill을 가져온다 [src: langsmith-cli-skills]. 이는 단순한 편의가 아니라 성능 방어 장치다: 에이전트에 너무 많은 도구를 한꺼번에 주면 성능이 저하되기 때문이다 [src: langsmith-cli-skills].

이 두 층이 합쳐질 때 비로소 에이전트는 LangSmith를 "터미널만으로 유창하게(fluently) 항해"할 수 있다 [src: langsmith-cli-skills]. 보고된 결과로는, skill을 붙이자 Claude Code(Sonnet 4.6 기준)의 기본 LangSmith 과제 pass rate가 17%에서 92%로 올랐다 (reported) [src: langsmith-cli-skills].

**왜 이것이 플랫폼적으로 중요한가.** LangChain 팀의 전망은 "agent improvement loop이 점점 더 terminal-first인 다른 에이전트들에 의해 구동될 것"이라는 것이다 [src: langsmith-cli-skills]. 즉 사람이 에이전트를 개선하는 게 아니라, 코딩 에이전트가 다른 에이전트를 추적·평가·개선하는 자기강화 루프(virtuous cycle)가 표준이 된다 [src: langsmith-cli-skills]. CLI는 그 루프의 실행 표면이다.

**Fleet와의 연결.** 같은 skill 추상화가 LangSmith Fleet(팀용 managed agent 운영 표면)에도 들어온다. Fleet에서 skill은 "에이전트에 붙이는 instructions + domain knowledge 묶음", 즉 특정 task/domain에 대해 에이전트 행동을 형성하는 persistent briefing doc이다 [src: skills-in-langsmith-fleet]. 그리고 Fleet에서 만든 skill은 portable해서, CLI 한 줄로 로컬 코드 개발 환경으로 끌어올 수 있다 [src: skills-in-langsmith-fleet]. 이 portability가 CLI를 단순 운영 도구가 아니라 "Fleet 지식 ↔ 코드 에이전트"를 잇는 다리로 만든다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph Terminal["Terminal (agent-native)"]
        CA["Coding Agent\n(Claude Code / Cursor / Codex)"]
        CLI["LangSmith CLI\n(building blocks)"]
        SK["Skills\n(progressive disclosure)"]
    end

    subgraph LS["LangSmith Platform"]
        TR["Traces"]
        DS["Datasets"]
        EX["Experiments / Evaluators"]
    end

    subgraph FL["LangSmith Fleet"]
        FSK["Shared Skill Library\n(workspace, auto-sync)"]
    end

    CA -->|loads when relevant| SK
    SK -.guides.-> CA
    CA -->|invokes commands| CLI
    CLI -->|fetch| TR
    CLI -->|curate| DS
    CLI -->|run| EX
    FSK -->|fleet skills pull| CLI
    CLI -->|link into agent| SK
```

자기강화 루프(virtuous cycle)를 시간 축으로 펼치면 다음과 같다 [src: langsmith-cli-skills].

```
(1) add tracing ──▶ (2) generate traces ──▶ (3) build dataset
        ▲                                            │
        │                                            ▼
(5) iterate architecture ◀── (4) create evaluators / run eval
        ▲
        └── human feedback (HITL)
```

이 다이어그램의 핵심은 두 가지다. 첫째, skill은 CA에게 "점선(guides)"으로만 작용하며 관련될 때만 로드된다 — 항상 켜져 있는 게 아니다 [src: langsmith-cli-skills]. 둘째, Fleet의 shared skill library가 `fleet skills pull`을 통해 동일한 도메인 지식을 로컬 코드 에이전트로 흘려보낸다 [src: skills-in-langsmith-fleet].

## 코드 워크스루 (annotated)

먼저 CLI 설치. 소스가 명시한 설치 스크립트는 다음과 같다 [src: langsmith-cli-skills].

```bash
curl -sSL https://raw.githubusercontent.com/langchain-ai/langsmith-cli/main/scripts/install.sh | sh
```

위 한 줄은 LangSmith CLI 바이너리를 설치한다. 이 CLI가 fetching traces·curating datasets·running experiments의 원자 연산을 제공하는 표면이다 [src: langsmith-cli-skills].

다음으로 skill 설치. 소스는 `npx skills`(vercel-labs/skills)를 통한 설치 명령을 제시한다 [src: langsmith-cli-skills].

```bash
# Local (현재 프로젝트에만)
npx skills add langchain-ai/langsmith-skills --skill '*' --yes

# Global (모든 프로젝트)
npx skills add langchain-ai/langsmith-skills --skill '*' --yes --global

# 특정 에이전트에 링크 (예: Claude Code)
npx skills add langchain-ai/langsmith-skills --agent claude-code --skill '*' --yes --global
```

`langsmith-skills` repo에는 세 개의 skill이 있다 — `trace`(기존 코드에 tracing 추가 및 trace 쿼리), `dataset`(예시 dataset 구축), `evaluator`(dataset 위에서 에이전트 평가) [src: langsmith-cli-skills]. 이 셋은 LangSmith AI engineering의 3대 영역에 대응한다 [src: langsmith-cli-skills].

마지막으로 Fleet에서 만든 skill을 코드 환경으로 끌어오는 명령. 소스가 제시하는 출력 예시는 다음과 같다 [src: skills-in-langsmith-fleet].

```text
$ langsmith fleet skills pull web-research --format pretty

Installed skill "web-research" to ~/.agents/skills/web-research
  Linked: ~/.claude/skills/web-research

web-research-test/
├── SKILL.md
└── references/
    └── search-tips.md
```

이 한 줄은 두 가지를 동시에 한다: skill을 설치(`~/.agents/skills/...`)하고, 선택한 코딩 에이전트(Claude Code, Cursor, Codex 또는 전부)로 링크한다 [src: skills-in-langsmith-fleet]. 즉 Fleet 에이전트가 쓰는 동일한 도메인 지식이, 누구도 다시 쓰거나 복붙하지 않고 코드 에이전트에서 그대로 가용해진다 [src: skills-in-langsmith-fleet]. skill의 디렉터리 구조가 `SKILL.md` + `references/`로 구성된다는 점도 위 출력에서 드러난다 [src: skills-in-langsmith-fleet].

> 정직성 플래그(discovery-only): 위 명령들의 정확한 플래그·서브커맨드 시그니처(예: `--format pretty`, `fleet skills pull`의 전체 옵션 표면)는 블로그가 보여준 예시 수준이다. 운영에 박아넣기 전 공식 docs 캐싱이 필요하다(docs.langchain.com은 discovery 전용). 블로그는 패턴/아키텍처 증거이지 normative API 명세가 아니다.

## 결정 표 · Use-When / Avoid-When

| 상황 | LangSmith CLI + Skills | Web UI 수작업 | 비고 |
|------|------------------------|----------------|------|
| 코딩 에이전트가 trace를 자동 조회·진단 | Use | Avoid | CLI는 agent-native [src: langsmith-cli-skills] |
| trace→dataset→eval 자기강화 루프 자동화 | Use | Avoid | virtuous cycle [src: langsmith-cli-skills] |
| 사람이 한 번 탐색적으로 trace 시각 분석 | 보조적 | Use | UI 시각화가 유리 |
| 팀 도메인 지식을 에이전트에 codify | Use (Fleet skill) | Avoid | 지식이 사람 머릿속에 남는 문제 해결 [src: skills-in-langsmith-fleet] |
| Fleet skill을 코드 개발 환경으로 이식 | Use (`fleet skills pull`) | N/A | portability [src: skills-in-langsmith-fleet] |
| 에이전트에 도구/지식을 한꺼번에 다 주입 | Avoid | — | 과다 주입은 성능 저하 [src: langsmith-cli-skills] |

**Use-When 요약:** (1) 루프 구동 주체가 사람이 아니라 에이전트일 때 [src: langsmith-cli-skills]. (2) 도메인 지식을 1회 작성 후 workspace 전체가 공유·자동 동기화해야 할 때 [src: skills-in-langsmith-fleet]. (3) Fleet 운영 지식과 코드 에이전트 지식의 single source가 필요할 때 [src: skills-in-langsmith-fleet].

**Avoid-When 요약:** (1) 무차별 도구 주입 — 항상 켜진 거대 toolset은 progressive disclosure의 이점을 무효화한다 [src: langsmith-cli-skills]. (2) 일회성 인간 탐색은 UI가 더 빠를 수 있다.

durable execution·checkpoint 의미론은 여기서 다루지 않는다(정본: CH-11). streaming/DeltaChannel은 CH-12. eval 메커니즘 자체의 정본은 Part 8 — 이 챕터는 CLI가 그 eval을 "터미널에서 구동"하는 운영 측면만 본다.

## Failure Modes & Troubleshooting

**FM1 — 도구 과다로 인한 성능 저하.** skill을 progressive disclosure 없이 항상 로드하거나, 관련 없는 skill까지 동시에 켜면 에이전트 성능이 떨어진다. 소스는 "너무 많은 도구를 주면 성능이 저하된다"는 점을 skill의 동적 로딩 설계 근거로 명시한다 [src: langsmith-cli-skills]. 대응: skill은 task 관련성에 따라 on-demand로만 retrieve되게 유지한다 [src: langsmith-cli-skills].

**FM2 — 도메인 지식 부재로 인한 무차별 처리.** reasoning은 되지만 domain knowledge가 없는 에이전트는 모든 입력을 똑같이 처리한다. 소스의 예: SLA tier를 모르는 support agent는 모든 티켓을 동일 취급한다 [src: skills-in-langsmith-fleet]. 대응: 해당 도메인 규칙을 skill로 codify하여 에이전트 행동을 형성한다 [src: skills-in-langsmith-fleet].

**FM3 — 지식의 인적 휘발(knowledge attrition).** 누군가 올바른 처리법을 알아내도 그 지식이 개인에게만 남고, 그 사람이 떠나면 함께 사라진다 [src: skills-in-langsmith-fleet]. 대응: workspace 공유 skill로 박제하면, 작성자가 떠나도 팀에 지식이 남는다 [src: skills-in-langsmith-fleet].

**FM4 — skill 버전 표류(drift).** skill이 개선되며 변하는데, 잘 동작하던 버전에 에이전트를 고정하지 못하면 회귀가 생길 수 있다. 소스는 version pinning·rollback을 "coming soon"으로 표기한다 — 즉 현재는 미가용 가능성이 있다 [src: skills-in-langsmith-fleet]. 대응: 안정 동작을 확인한 skill은 형상 관리하고, 정식 pinning 기능 GA 전까지는 변경을 보수적으로 적용한다.

**FM5 — 편집 권한 단일 소유자 병목.** 현재 skill은 생성자만 편집 가능하다 [src: skills-in-langsmith-fleet]. multi-owner permission은 coming soon이다 [src: skills-in-langsmith-fleet]. 대응: 협업 유지보수가 필요한 핵심 skill은 소유권 이양/대체 작성자 절차를 운영적으로 합의해 둔다.

**FM6 — CLI/skill 명령 시그니처 추정.** 블로그 예시의 플래그를 그대로 production 자동화에 박으면, 실제 CLI 표면과 어긋날 수 있다(블로그는 normative 명세가 아님). 대응: 자동화 스크립트화 전에 공식 docs로 정확한 서브커맨드/플래그를 확인한다(discovery-only).

## Worked Example

상황: 우리 팀의 코딩 에이전트로 환불 처리(refund) 워크플로 에이전트를 개선한다고 하자. 소스가 제시한 5단계 virtuous cycle을 그대로 적용한다 [src: langsmith-cli-skills].

1. **Tracing 추가.** 코딩 에이전트가 `trace` skill을 로드해, refund 에이전트 코드에 tracing 로직을 삽입한다 [src: langsmith-cli-skills]. skill은 작업과 관련될 때만 로드된다 [src: langsmith-cli-skills].

2. **Trace 생성·디버깅.** refund 에이전트를 돌려 trace를 만들고, CLI의 trace fetch로 그 실행을 가져와 행동을 디버깅한다 [src: langsmith-cli-skills].

3. **Dataset 구축.** 생성된 trace를 토대로 `dataset` skill을 써서 systematic testing dataset을 만든다 [src: langsmith-cli-skills].

4. **Evaluator 실행.** `evaluator` skill로 dataset 위에서 evaluator를 만들어 돌리고 정확성을 검증한다 [src: langsmith-cli-skills]. (pass rate 계산은 LangSmith evaluation으로 이뤄진다 [src: langsmith-cli-skills].)

5. **반복 + 사람 피드백.** eval 결과와 human feedback에 기반해 에이전트 아키텍처를 더 개선한다 [src: langsmith-cli-skills].

여기에 Fleet 측면을 겹친다. refund 처리 규칙(단계별 워크플로)을 Fleet에서 skill로 작성해 workspace에 공유하면 [src: skills-in-langsmith-fleet], 코드 측 개발 환경에서는 다음으로 끌어온다.

```bash
langsmith fleet skills pull refund-workflow --format pretty
```

이 명령으로 동일한 refund 도메인 지식이 코딩 에이전트(Claude Code/Cursor/Codex)에 링크되어, Fleet 운영 에이전트와 코드 개발 에이전트가 같은 playbook을 공유한다 [src: skills-in-langsmith-fleet]. 새 팀원도 그 에이전트를 쓰는 순간 playbook을 이미 아는 상태로 시작한다 [src: skills-in-langsmith-fleet].

내 가게 매니저 맥락 매핑(보고된 패턴의 응용, normative 아님): "환불/노쇼 응대 규칙" 같은 store-ops 도메인 지식을 skill로 codify하면, 룰엔진 결정성은 여전히 코드/테스트로 강제하되(SPEC §5.1) skill은 에이전트의 진단·평가 루프 가이던스로만 쓰는 식으로 책임을 분리할 수 있다. 단, 권한·격리·결정성 같은 load-bearing 불변식을 skill(=프롬프트성 지식)로 위임해서는 안 된다 — 그건 본 레포 계약·테스트의 영역이다.

## 근거 (Sources)
- [src: langsmith-cli-skills]
- [src: skills-in-langsmith-fleet]
