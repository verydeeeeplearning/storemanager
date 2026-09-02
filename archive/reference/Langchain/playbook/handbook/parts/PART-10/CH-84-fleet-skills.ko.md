```json
{
  "id": "HB-84-fleet-skills",
  "title": "Fleet Skills: 회사 지식 코드화·공유",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-84",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/skills-in-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/skills-in-langsmith-fleet",
      "title": "skills-in-langsmith-fleet",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/langchain-skills/article.md",
      "url": "https://www.langchain.com/blog/langchain-skills",
      "title": "langchain-skills",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Fleet Skills: 회사 지식 코드화·공유

에이전트는 추론(reasoning)을 잘한다 — 계획을 세우고, 도구를 쓰고, 에러에서 복구한다. 그러나 도메인 지식이 없는 추론은 멀리 가지 못한다. SLA 등급을 모르는 고객지원 에이전트는 모든 티켓을 똑같이 다룬다 [src: skills-in-langsmith-fleet]. 이 챕터는 그 격차를 메우는 **플랫폼 운영 관점의 Skills** — 즉 LangSmith Fleet에서 회사 지식을 코드화하고 워크스페이스 전체에 공유·동기화하는 방식 — 을 다룬다. Skills의 런타임 메커니즘(progressive disclosure가 어떻게 컨텍스트를 절약하는지, SKILL.md 구조)의 정본은 CH-82이며, 본 챕터는 그것을 **fleet(다수 에이전트·다수 사용자) 차원에서 자산으로 운영**하는 측면에 집중한다.

## 핵심 개념 (Mental Model)

**Skill = 에이전트에 부착하는 지속적 브리핑 문서(persistent briefing doc).** 한 skill은 특정 task나 도메인에 대해 에이전트의 행동을 형성하는 명령어와 도메인 지식의 묶음이다 [src: skills-in-langsmith-fleet]. 예시로는 SLA 등급 기반 티켓 분류 절차, 브랜드 보이스 가이드라인, 환불 처리 단계별 워크플로 등이 있다 [src: skills-in-langsmith-fleet].

이 챕터의 멘탈 모델은 세 가지 긴장(tension)을 동시에 푸는 것이다.

1. **지식의 휘발성(knowledge volatility).** 에이전트를 유용하게 만드는 지식의 상당 부분은 사람 머릿속에 있다 — 엣지 케이스 처리법, 반품 처리 순서, 고객 커뮤니케이션 톤. 나머지는 위키·Notion·Slack 스레드에 흩어져 있다 [src: skills-in-langsmith-fleet]. 누군가 올바른 처리법을 알아내도 그 지식은 그 사람에게 머물고, 그가 떠나면 지식도 떠난다 [src: skills-in-langsmith-fleet]. Skill은 이 지식을 **한 번 작성해 팀 자산으로 고정**함으로써 이 휘발성을 막는다.

2. **컨텍스트 예산(context budget).** 에이전트는 관련 있을 때만 skill을 로드한다. 이것이 에이전트를 집중·반응성 있게 유지한다 [src: skills-in-langsmith-fleet]. 이는 dynamic loading + progressive disclosure 원리로, 도구를 너무 많이 주면 에이전트 성능이 저하된다는 관찰에 대한 대응이다 [src: langchain-skills]. (정본 메커니즘은 CH-82.)

3. **공유와 동기화(share & sync).** 작업에 가장 가까운 사람이 skill을 만들고, 나머지 팀은 추가 조율 없이 자기 에이전트에서 그것을 쓴다. Skill은 개선되면 자동으로 동기화 상태를 유지한다 [src: skills-in-langsmith-fleet]. 신규 입사자는 에이전트가 이미 playbook을 알고 있으므로 더 빨리 적응한다 [src: skills-in-langsmith-fleet].

핵심 통찰: **고위험(high-stakes) 작업으로 갈수록 명령어의 품질이 "일반적으로 유능한 에이전트"와 "특정 업무에 안정적으로 잘하는 에이전트"를 가르는 차별점이 된다. Skill은 그 격차를 닫는 수단**이다 [src: skills-in-langsmith-fleet]. 정량적으로, 오픈소스 LangChain 생태계용 skill을 적용했을 때 Claude Code의 해당 task 성능이 29%에서 95%로 올랐다는 보고된 결과(reported)가 있다 [src: langchain-skills]; 블로그 표에서는 Sonnet 4.6 기준 25% → 95%로도 제시된다(보고된 수치) [src: langchain-skills].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph authoring["Skill 저작 (작업에 가장 가까운 사람)"]
    A1["Create with AI<br/>(Chat에서 기술)"]
    A2["Generate during<br/>agent creation"]
    A3["Template<br/>(account briefing, SEO Audit, deep research)"]
    A4["Write manually"]
    A5["과거 대화 → skill"]
  end

  subgraph fleet["LangSmith Fleet 워크스페이스"]
    LIB["Skill Library<br/>(공유 + 자동 sync)"]
    AG1["Agent A"]
    AG2["Agent B"]
    AG3["Agent C"]
  end

  subgraph code["코드 개발 표면 (portable)"]
    CLI["langsmith fleet skills pull"]
    CC["Claude Code"]
    CUR["Cursor"]
    CDX["Codex"]
  end

  A1 & A2 & A3 & A4 & A5 --> LIB
  LIB -->|relevant일 때만 load| AG1 & AG2 & AG3
  LIB --> CLI
  CLI -->|~/.agents/skills 설치 + link| CC & CUR & CDX
```

ASCII 보강 — skill 한 개의 디스크 레이아웃(블로그의 pull 출력 기준):

```
~/.agents/skills/web-research
  └─ web-research-test/
       ├─ SKILL.md          # 명령어 + 도메인 지식 본문
       └─ references/
            └─ search-tips.md   # 보조 리소스(progressive disclosure 대상)
  (link) ~/.claude/skills/web-research
```

이 레이아웃과 링크 동작은 블로그 pull 예시에 근거한다 [src: skills-in-langsmith-fleet]. 정확한 디렉터리 규약·파일 스키마는 공식 docs 캐싱이 필요하다(discovery-only).

## 코드 워크스루 (annotated)

먼저, Fleet에서 만든 skill을 로컬 코드 개발 환경으로 끌어오는 흐름이다. 아래 명령은 블로그가 제시한 그대로의 CLI 호출이며, skill을 설치하고 코딩 에이전트에 링크한다.

```bash
$ langsmith fleet skills pull web-research --format pretty

Installed skill "web-research" to ~/.agents/skills/web-research
  Linked: ~/.claude/skills/web-research

web-research-test/
├── SKILL.md
└── references/
    └── search-tips.md
```

위 한 줄 명령이 skill을 설치하고 선택한 코딩 에이전트(Claude Code, Cursor, Codex, 또는 한꺼번에 전부)에 링크한다. Fleet 에이전트가 쓰는 동일한 도메인 지식이, 누구도 다시 쓰거나 복붙하지 않고 코드로 만든 에이전트에서도 사용 가능해진다 [src: skills-in-langsmith-fleet]. 정확한 플래그·하위명령 시그니처는 공식 docs 캐싱 필요(discovery-only).

다음은 오픈소스 LangChain skills를 코딩 에이전트에 설치하는 또 다른 경로다. 블로그가 제시한 `npx skills` 호출을 그대로 옮긴다.

```bash
# 현재 프로젝트(local)
npx skills add langchain-ai/langchain-skills --skill '*' --yes

# 모든 프로젝트(global)
npx skills add langchain-ai/langchain-skills --skill '*' --yes --global

# 특정 에이전트에 링크 (예: Claude Code)
npx skills add langchain-ai/langchain-skills --agent claude-code --skill '*' --yes --global
```

위 명령들은 `langchain-ai/langchain-skills` 레포의 skill을 코딩 에이전트로 가져온다. 이 레포는 LangChain / LangGraph / Deep Agents 3개 범주에 걸친 11개 skill 세트를 유지한다 [src: langchain-skills]. 즉 Fleet의 GUI 저작 경로와, 오픈소스 레포 + `npx skills` 설치 경로는 같은 "markdown + script를 on-demand로 가져오는" 모델의 두 표면이다 [src: langchain-skills]. CLI 플래그의 정확한 의미·동작은 공식 docs/레포 캐싱 필요(discovery-only).

저작(authoring) 측에서 Fleet이 제공하는 생성 경로는 네 가지다 [src: skills-in-langsmith-fleet]:

- **Create with AI:** Chat을 열고 원하는 바를 기술하면 Fleet이 명확화 질문을 던지고 생성한다. 과거 대화를 언제든 재사용 가능한 skill로 전환할 수 있다.
- **Generate during agent creation:** 새 에이전트를 만들 때, 도움이 될 만하면 Fleet이 관련 skill을 자동 생성한다. 이 skill은 기본적으로 해당 에이전트에 비공개(private)이며, 거기서 워크스페이스로 공유할 수 있다.
- **Start from a template:** account briefing, SEO Audit, deep research 같은 흔한 용도의 사전 제작 skill이 함께 제공된다.
- **Write manually:** 완전한 통제를 원하는 팀은 직접 손으로 작성한다.

코드 관점의 요점: skill은 결국 **markdown 파일 + script**의 묶음이며 on-demand로 회수된다 [src: langchain-skills]. 따라서 버전관리·리뷰·배포 파이프라인에 자연스럽게 얹힌다 — 이것이 fleet 운영의 핵심 자산화 포인트다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use Fleet Skill? | 근거/주석 |
|------|------------------|-----------|
| 팀이 반복하는 도메인 절차(환불, 티켓 triage)를 표준화하고 싶다 | **Use** | "한 번 쓰고 워크스페이스에 공유, 모든 에이전트가 사용" 패턴 [src: skills-in-langsmith-fleet] |
| 핵심 지식이 개인 머릿속/흩어진 위키에 있어 이탈 시 손실 위험 | **Use** | skill이 지식을 팀에 고정해 휘발성 차단 [src: skills-in-langsmith-fleet] |
| 코딩 에이전트(Claude Code/Cursor/Codex)에 동일 지식을 주고 싶다 | **Use** | pull 한 번으로 설치+링크, 복붙 불필요 [src: skills-in-langsmith-fleet] |
| 오픈소스 LangChain/LangGraph/Deep Agents 작업 정확도를 높이고 싶다 | **Use** | 보고된 29%→95% 향상 [src: langchain-skills] |
| 항상 모든 task에 필요한 핵심 시스템 명령 | **Avoid (대안)** | skill은 "relevant일 때만 load"가 전제 — 상시 컨텍스트는 base prompt가 적합 [src: skills-in-langsmith-fleet] |
| 도구·지시를 무차별로 다 욱여넣고 싶다 | **Avoid** | 과다 주입은 성능 저하; progressive disclosure 설계 의도에 반함 [src: langchain-skills] |
| 여러 사람이 동시에 한 skill을 편집·소유해야 하는 거버넌스 | **현재 제약** | 오늘은 생성자만 편집 가능; multi-owner는 예정(아래 Failure Modes) [src: skills-in-langsmith-fleet] |
| 특정 skill 버전에 에이전트를 고정/롤백해야 하는 안정성 요구 | **현재 제약** | version pinning·rollback은 예정 기능 [src: skills-in-langsmith-fleet] |

## Failure Modes & Troubleshooting

- **자동 sync가 양날의 검이 된다.** Skill은 개선되면 자동 동기화된다 [src: skills-in-langsmith-fleet]. 잘 돌던 에이전트가 누군가의 skill 수정 직후 행동이 바뀔 수 있다. 블로그는 이를 위해 **version pinning과 rollback**을 곧 추가한다고 밝힌다 — 잘 작동하는 버전에 에이전트를 고정하고, 업데이트가 잘못되면 같은 skill을 쓰는 다른 에이전트를 방해하지 않고 롤백하는 기능이다(예정) [src: skills-in-langsmith-fleet]. 그때까지의 운용 팁: 고위험 에이전트에는 검증된 skill 내용을 별도 사본으로 분리해 두는 것이 보수적이다(권고이며, 정식 핀 기능은 docs 캐싱 필요).
- **편집 권한 병목.** 현재는 skill 생성자만 편집할 수 있다. 팀 공동 유지보수를 위한 **multi-owner permissions**가 예정되어 있다 [src: skills-in-langsmith-fleet]. 그 전까지 원작성자 부재 시 수정이 막히는 단일 실패점이 생긴다 — 핵심 skill은 소유자 부재 대비 인수인계 메모를 두라.
- **잘못된 로딩 기대.** Skill은 항상 로드되는 것이 아니라 "관련 있을 때만" 로드된다 [src: skills-in-langsmith-fleet]. 에이전트가 skill을 안 쓰는 것처럼 보이면, 그 skill이 현재 task와 관련 있게 트리거되는지(naming·범위)부터 의심하라. 모든 task에 항상 필요한 내용은 skill이 아니라 base prompt에 두어야 한다.
- **과다 주입 회귀.** 여러 skill을 동시에 강제 로드하거나 한 skill에 모든 것을 담으면, 도구 과다 시 성능 저하 현상과 동일한 회귀가 날 수 있다 [src: langchain-skills]. skill은 좁고 task-특화되게 쪼개라.
- **포팅 후 환경 불일치.** pull/`npx skills`로 코딩 에이전트에 링크했는데 에이전트가 skill 기능을 지원하지 않으면 적용되지 않는다 — 블로그는 "skill 기능을 지원하는 코딩 에이전트"로 포팅 가능하다고 전제한다 [src: langchain-skills]. 대상 에이전트의 skill 지원 여부와 링크 경로(`~/.claude/skills/...` 등)를 먼저 확인하라. 정확한 호환성 매트릭스는 docs 캐싱 필요(discovery-only).

## Worked Example

시나리오: "내 가게 매니저" 운영팀이 **환불 처리 절차**를 에이전트 자산으로 코드화한다.

1. **저작.** 환불을 가장 많이 다뤄 본 CS 담당이 Fleet Chat을 열고 "우리 환불 처리 단계와 SLA별 응대 톤을 skill로 만들어줘"라고 기술한다. Fleet이 명확화 질문을 던지고 `refund-handling` skill을 생성한다 — Create with AI 경로 [src: skills-in-langsmith-fleet]. 이미 환불을 잘 처리한 과거 대화가 있다면 그 대화를 skill로 전환할 수도 있다 [src: skills-in-langsmith-fleet].
2. **공유.** 생성된 skill은 처음엔 해당 에이전트에 비공개일 수 있다. 워크스페이스로 공유하면 팀의 모든 에이전트가 쓸 수 있고, 이후 개선은 자동 동기화된다 [src: skills-in-langsmith-fleet]. 신규 CS 입사자의 에이전트도 이미 이 playbook을 안다 [src: skills-in-langsmith-fleet].
3. **선택적 로드.** 점주가 "어제 결제 환불 가능?"이라 물을 때만 에이전트가 `refund-handling`을 로드한다. 단순 매출 조회에는 로드하지 않아 응답이 가볍게 유지된다 — relevant일 때만 load [src: skills-in-langsmith-fleet].
4. **코드로 포팅.** 백엔드 개발자가 동일 절차를 코드 에이전트 검증에 쓰려면 워크스페이스에서 직접 pull한다. 한 명령으로 설치되고 코딩 에이전트(예: Claude Code)에 링크된다 — 누구도 다시 쓰거나 복붙하지 않는다 [src: skills-in-langsmith-fleet].

```bash
$ langsmith fleet skills pull refund-handling --format pretty
Installed skill "refund-handling" to ~/.agents/skills/refund-handling
  Linked: ~/.claude/skills/refund-handling
```

위 단계는 블로그가 보고한 portable skill 흐름을 그대로 따른다 [src: skills-in-langsmith-fleet].

5. **거버넌스 주의.** 현재는 원작성자만 `refund-handling`을 편집할 수 있고, version pinning·rollback·multi-owner는 예정 기능이다 [src: skills-in-langsmith-fleet]. 따라서 환불처럼 고위험인 절차는 변경 리뷰 절차를 사람이 감싸야 한다 — 권한·격리·룰엔진은 프롬프트가 아니라 코드/테스트로 강제한다는 본 레포 원칙(SPEC §5.1)과도 정합적이다. 단, 본 레포의 권한 강제 메커니즘은 Fleet의 product 기능과 별개의 정본이며, 이 챕터의 Fleet 기능은 "보고된 제품 동작"으로만 취급한다.

이 Worked Example은 "지식 코드화 → 공유/동기화 → 선택적 로드 → 코드 포팅 → 거버넌스"라는 fleet skills 수명주기를 한 바퀴 보여준다. 메커니즘 깊이(SKILL.md 내부 구조·progressive disclosure 로딩 결정)는 CH-82, 평가로 효과를 측정하는 방법은 Part 8을 참조한다.

## 근거 (Sources)
- [src: skills-in-langsmith-fleet]
- [src: langchain-skills]
