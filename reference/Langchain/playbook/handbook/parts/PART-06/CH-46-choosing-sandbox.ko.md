```json
{
  "id": "HB-46-choosing-sandbox",
  "title": "올바른 샌드박스 선택: 진짜 격리를 가르는 5기준",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-46",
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
      "local_path": "reference/Langchain/articles/langsmith-sandboxes-generally-available/article.md",
      "url": "https://www.langchain.com/blog/langsmith-sandboxes-generally-available",
      "title": "langsmith-sandboxes-generally-available",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 올바른 샌드박스 선택: 진짜 격리를 가르는 5기준

에이전트가 "말하는 것"을 넘어 "행동하는 것"으로 넘어가는 순간, 코드 실행(code execution)이 핵심 역량이 된다. 코딩 어시스턴트, CI 에이전트, 데이터 분석 에이전트는 모델이 생성한 코드를 실제로 돌려보고 에러를 보고 고치는 피드백 루프 위에서 동작한다 [src: give-your-ai-agent-its-own-computer]. 그런데 그 자율성은 곧바로 보안 위험으로 직결된다. 에이전트가 실행하는 코드는 모델, 사용자 프롬프트, 클론한 리포, 설치한 패키지에서 올 수 있고 — 당신이 직접 짜지도, 완전히 검증하지도 못한 코드다 [src: give-your-ai-agent-its-own-computer]. 이 챕터는 "샌드박스"라는 이름표를 단 제품들 사이에서 진짜 격리를 제공하는 것을 가려내는 5가지 기준을 다룬다. 시장에는 기본값으로 이 기능을 제공하지 않으면서 "sandbox"를 자처하는 제품이 존재하므로, 선택 전에 비판적으로 평가해야 한다 [src: how-to-choose-the-right-sandbox-for-your-agent].

## 핵심 개념 (Mental Model)

샌드박스를 평가하는 출발점은 위협 모델이다. Simon Willison이 정리한 "lethal trifecta(치명적 삼중 조건)"는 세 조건이 모두 참일 때 에이전트가 공격자에게 데이터를 탈취당할 수 있음을 말한다: (1) 민감 데이터 접근, (2) 신뢰 불가 콘텐츠 노출, (3) 외부 통신 능력 [src: how-to-choose-the-right-sandbox-for-your-agent]. 프롬프트 인젝션을 확실히 막는 방법은 현재 없으며, 신뢰 불가 콘텐츠는 사용자 입력·외부 MCP 응답·서드파티 skill 등 여러 경로로 컨텍스트에 도달한다 [src: how-to-choose-the-right-sandbox-for-your-agent]. Meta는 여기서 영감을 받아 "Rule of Two"를 제안했다 — 세 조건이 모두 적용되면 에이전트를 완전 자율로 돌리지 말라는 것이다 [src: how-to-choose-the-right-sandbox-for-your-agent].

문제는 이 규칙을 지키기가 어렵다는 것이다. 에이전트에 필요한 도구를 주면 보통 민감 데이터 접근과 외부 통신을 동시에 부여하게 된다 [src: how-to-choose-the-right-sandbox-for-your-agent]. 샌드박스의 역할은 삼중 조건을 완전히 제거하는 것이 아니라, 세 위험 요인을 **좁혀서(narrow)** 프롬프트 인젝션 리스크 관리가 팀이 자신 있게 풀 수 있는 작은 문제가 되도록 만드는 것이다 [src: how-to-choose-the-right-sandbox-for-your-agent].

진짜 격리를 가르는 5기준은 다음과 같다 [src: how-to-choose-the-right-sandbox-for-your-agent]:

1. **Isolated filesystem** — 샌드박스는 에이전트가 작업에 필요한 데이터만 담고, 그 외 데이터 접근은 차단한다.
2. **Limited network access** — 어떤 외부 엔드포인트로 데이터를 보낼 수 있는지 지정 가능. 데이터가 새더라도 신뢰하는 대상으로만.
3. **Resource limits** — 컴퓨트·메모리·시간을 제한. 침해된 에이전트가 자원을 과소비하지 못하게.
4. **Controlled reusability** — 샌드박스 재사용은 상태 영속에 편리하지만, 한 번 침해되면 피해가 지속된다. 그 리스크를 감수할지 결정할 수 있어야 한다.
5. **Kernel-level isolation** — 위 통제들은 에이전트가 그 통제를 우회할 수 없어야만 유효하다.

다섯 번째 기준이 가장 결정적이다. 컨테이너는 호스트와 커널을 공유하므로 커널 익스플로잇이 컨테이너를 관통한다 — **컨테이너 경계는 격리 경계가 아니다** [src: give-your-ai-agent-its-own-computer]. 해법은 가상화(virtualization)다. 샌드박스가 호스트와 분리된 자기 커널로 동작해야 하며, microVM 기반 솔루션은 샌드박스마다 전체 VM을 띄우는 비용 없이 커널 격리를 효율적으로 만들 수 있다 [src: how-to-choose-the-right-sandbox-for-your-agent].

또 하나의 멘탈 모델: 좋은 샌드박스는 두 가지를 동시에 만족해야 한다. 서버리스 함수의 즉시 기동(에이전트를 VM 부팅 2분 동안 기다리게 할 수 없다)과 풀 머신의 statefulness(에이전트는 무상태 요청 핸들러가 아니라 의존성 설치·파일 편집·중단 지점 재개를 하는 세션 워커다)다 [src: give-your-ai-agent-its-own-computer].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    subgraph Trifecta["Lethal Trifecta (모두 참이면 위험)"]
        D1["1. 민감 데이터 접근"]
        D2["2. 신뢰 불가 콘텐츠 노출"]
        D3["3. 외부 통신 능력"]
    end

    subgraph Sandbox["Sandbox = 5기준으로 trifecta를 좁힌다"]
        FS["Isolated filesystem<br/>(데이터 접근 축소)"]
        NET["Limited network<br/>(외부 통신 제한)"]
        RES["Resource limits"]
        REUSE["Controlled reusability"]
        KERNEL["Kernel-level isolation<br/>(microVM = 통제 우회 차단)"]
    end

    D1 -.축소.-> FS
    D3 -.제한.-> NET
    D2 -.봉쇄.-> KERNEL
    KERNEL --> Verdict{"통제를<br/>우회 불가?"}
    Verdict -->|No: 컨테이너| Escape["커널 공유 → 탈출"]
    Verdict -->|Yes: microVM| Safe["호스트/타 샌드박스와<br/>분리"]
```

격리 경계의 차이를 ASCII로 대조하면:

```
컨테이너 (격리 경계 아님)              microVM (격리 경계)
┌─────────────────────────┐          ┌───────────┐ ┌───────────┐
│ ctn A │ ctn B │ ctn C   │          │ VM A      │ │ VM B      │
│  └────┴────┬──┴─────┘   │          │ own kernel│ │ own kernel│
│      공유 커널 (host)    │          └─────┬─────┘ └─────┬─────┘
└───────────┬─────────────┘                │ hypervisor   │
       커널 익스플로잇이                     └──────┬───────┘
       모든 컨테이너 관통                       host kernel
```

## 코드 워크스루 (annotated)

다음은 매니지드 샌드박스를 에이전트 워크플로에 붙이는 개념적 흐름이다. LangSmith Sandboxes의 경우 기존에 쓰던 동일한 SDK와 API 키로 샌드박스를 만들고 셸을 준다고 보고된다 [src: give-your-ai-agent-its-own-computer].

```python
from langsmith import Client

client = Client()
sandbox = client.create_sandbox()

# 에이전트에게 셸을 준다: 패키지 설치 후 스크립트 실행
result = sandbox.run("pip install pandas && python analysis.py")
print(result.stdout)
```

위 코드는 보고된 패턴(reported pattern)이며 — 단 한 번의 호출로 에이전트가 컴퓨터를 갖는다는 점이 핵심이다 [src: give-your-ai-agent-its-own-computer]. 정확한 메서드 시그니처·반환 타입·예외 모델은 공식 docs 캐싱이 필요하다(discovery-only). docs.langchain.com 링크는 발견 전용으로만 취급한다.

GA 릴리스가 함께 제공한다고 보고된 프로덕션 프리미티브들은 5기준을 운영 수준으로 끌어올린다 [src: langsmith-sandboxes-generally-available]:

- **Snapshots & cheap forks** — 실행 중 샌드박스를 캡처하거나 Docker 이미지로부터 빌드하고, 거기서 새 샌드박스를 부팅한다. fork는 copy-on-write로 상태를 공유하므로 10개 병렬 브랜치 띄우는 비용이 1개와 비슷하다고 보고된다. 에이전트가 잘못된 경로로 가면 restore해서 다른 브랜치를 시도한다 [src: langsmith-sandboxes-generally-available].
- **Blueprints / pre-warmed environments** — 리포 클론·deps 설치·config 배치된 베이스 이미지를 정의하고 분 단위가 아닌 초 단위로 부팅한다 [src: give-your-ai-agent-its-own-computer].
- **Service URLs** — 샌드박스 내부에서 로컬 웹서버를 띄우면 포트 포워딩 없이 인증된 HTTP URL로 접근한다 [src: langsmith-sandboxes-generally-available].
- **Auth proxy** — 샌드박스 outbound 요청이 프록시를 거치며 네트워크 계층에서 크리덴셜을 주입한다. **시크릿이 런타임(에이전트가 접근 가능한 곳)에 닿지 않는다** [src: how-to-choose-the-right-sandbox-for-your-agent]. GA에서는 콜백으로 per-tenant 토큰·vault lookup·audit hook 등 커스텀 시크릿 해석을 끼울 수 있고, 도메인 allowlist/denylist로 접근 경계를 제어한다고 보고된다 [src: langsmith-sandboxes-generally-available].
- **Creator-private by default** — 샌드박스를 띄운 사용자(와 workspace admin)만 접근. 준비되면 공유 [src: give-your-ai-agent-its-own-computer].

위 프리미티브들의 정확한 CLI 명령·플래그·SDK 인자(예: 스냅샷 빌드, allowlist 설정 구문)는 보고된 능력일 뿐 정본 시그니처가 아니므로 공식 docs 캐싱이 필요하다(discovery-only).

## 결정 표 · Use-When / Avoid-When

| 상황 | 판단 | 근거 |
| --- | --- | --- |
| 에이전트가 코드를 생성하고 응답 전 실제로 돌아가는지 검증해야 함 | **Use sandbox** | 실행-검증 루프가 프로덕션 에이전트의 핵심 [src: give-your-ai-agent-its-own-computer] |
| 코딩 어시스턴트/CI 에이전트/데이터 파이프라인이 실제 파일을 다룸 | **Use** | [src: give-your-ai-agent-its-own-computer] |
| 멀티스텝 워크플로에서 tool call 간 상태 영속 필요 | **Use** | stateful 머신 모델 [src: give-your-ai-agent-its-own-computer] |
| RL 학습/eval용으로 수천 환경을 0→burst→0으로 띄워야 함 | **Use** | 초 단위 zero-scale burst [src: give-your-ai-agent-its-own-computer] |
| 사용자 공급 입력이 실행될 수 있음 | **Use** | 신뢰 불가 콘텐츠 = trifecta 조건 2 [src: how-to-choose-the-right-sandbox-for-your-agent] |
| 고정 스키마 API만 호출, 동적 코드 실행 없음 | **Avoid (overkill)** | 검색·인용 반환 에이전트는 불필요 [src: give-your-ai-agent-its-own-computer] |

샌드박스 솔루션 자체를 고를 때의 게이트 (5기준이 충족되지 않으면 "sandbox"라는 이름표를 신뢰하지 말 것):

| 기준 미충족 시 신호 | 회피해야 하는 이유 |
| --- | --- |
| 커널 격리 없음(컨테이너만) | 커널 익스플로잇이 관통, 격리 경계 아님 [src: give-your-ai-agent-its-own-computer] |
| `eval`/JS 표현식 경계를 격리라 주장 | "sandbox" 기능이 항상 샌드박스는 아님 [src: langsmith-sandboxes-generally-available] |
| 네트워크 egress 통제 불가 | trifecta 조건 3을 좁힐 수 없음 [src: how-to-choose-the-right-sandbox-for-your-agent] |
| 시크릿을 샌드박스 안에 넣어야 함 | 신뢰 불가 프로세스가 시크릿 탈취 가능 → auth proxy 필요 [src: how-to-choose-the-right-sandbox-for-your-agent] |

참고: 단순 컨테이너 기반이라도 "kernel-level isolation을 강제하는 클러스터"에 배포하면 안전할 수 있다 — 예로 open-source Kubernetes Agent Sandbox는 컨테이너 간 커널 격리가 강제된 클러스터에 배포될 때만 안전하며, 대부분의 K8s 클러스터는 이를 강제하지 않는다 [src: how-to-choose-the-right-sandbox-for-your-agent].

## Failure Modes & Troubleshooting

- **"Docker면 충분하다"는 착각.** 컨테이너는 알려진·검증된 애플리케이션 코드(웹서버, 백그라운드 잡)를 격리하는 데 좋지만, 임의 의존성 설치·모델 생성 스크립트·장기 세션 상태 영속을 하는 에이전트용으로 설계되지 않았다 [src: give-your-ai-agent-its-own-computer]. 증상: 초기 프로토타입은 동작하지만 프로덕션에서 무너진다. 처방: hardware-level separation(microVM) [src: give-your-ai-agent-its-own-computer].
- **공급망 공격이 런타임으로 침투.** 2025년 9월 자가복제 npm 웜 Shai-Hulud가 500개 이상 패키지를 백도어했고, 검증 전 `preinstall` 단계에서 실행됐다. 11월 2차 웨이브는 796개 패키지와 25,000개 이상 GitHub 리포를 수 시간 내 강타했다고 보고된다 [src: give-your-ai-agent-its-own-computer]. npm 패키지를 설치하는 에이전트는 정확히 이 노출에 직면한다. 처방: 설치 자체를 격리 경계 안에서.
- **이름뿐인 "sandbox" 탈출.** n8n은 하루에 6개 RCE CVE가 공개됐고, JS expression sandbox 우회와 Python task executor 탈출이 포함됐다고 보고된다 — **JS `eval` 경계는 격리가 아니다** [src: langsmith-sandboxes-generally-available]. 처방: 격리 주장을 펜테스트 결과로 검증.
- **커널 공유로 인한 탈출.** Copy Fail(CVE-2026-31431)은 732바이트 Python 스크립트로 2017년 이후 모든 주요 Linux 배포판을 커널 crypto API로 루팅한다고 보고되며, AI 툴링이 약 1시간 만에 발견했다 [src: give-your-ai-agent-its-own-computer]. 컨테이너는 커널을 공유하므로 잘못된 스크립트를 돌린 에이전트가 탈출한다 [src: langsmith-sandboxes-generally-available].
- **재사용 샌드박스의 잔류 피해.** 샌드박스 재사용은 상태 영속에 편리하지만 한 번 침해되면 피해가 지속된다 [src: how-to-choose-the-right-sandbox-for-your-agent]. 처방: controlled reusability — 작업 끝나면 샌드박스를 폐기(disappear)하도록 라이프사이클 통제 [src: give-your-ai-agent-its-own-computer].
- **샌드박스를 만능으로 오인.** 5기준을 모두 갖춘 솔루션이라도 침해된 에이전트의 위험을 진지하게 고민하지 않아도 된다는 뜻이 아니다. 샌드박스만으로는 trifecta의 어떤 측면도 완전히 제거하지 못한다 [src: how-to-choose-the-right-sandbox-for-your-agent]. 자율성 게이트·승인 모델은 별도 계층이다(자율성 가드레일·HITL 메커니즘은 본 핸드북 다른 Part 참조).

## Worked Example

데이터 분석 에이전트를 가정한다. 사용자가 CSV를 올리고, 에이전트가 Python을 돌려 포맷된 리포트를 돌려준다 [src: give-your-ai-agent-its-own-computer].

1. **위협 모델링.** 이 에이전트는 trifecta 세 조건을 모두 만족하는가? (1) 업로드된 데이터 접근 = Yes. (2) 사용자 공급 입력 실행 = 신뢰 불가 콘텐츠 Yes. (3) 리포트 전달/외부 API = Yes. 세 조건 모두 참 → 샌드박스 없이 완전 자율 금지(Rule of Two) [src: how-to-choose-the-right-sandbox-for-your-agent].
2. **격리 경계 선택.** 사용자 입력이 실행되므로 컨테이너 `eval` 경계로는 부족하다. microVM 기반 hardware-virtualized 샌드박스를 선택한다 [src: langsmith-sandboxes-generally-available].
3. **filesystem 좁히기.** 샌드박스에 이번 분석에 필요한 CSV만 담고 나머지 데이터 접근은 차단한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
4. **network 좁히기 + 시크릿 분리.** outbound는 신뢰 엔드포인트로 한정하고, 리포트 전송에 필요한 크리덴셜은 샌드박스 안에 넣지 않고 auth proxy가 네트워크 계층에서 주입하게 한다 [src: how-to-choose-the-right-sandbox-for-your-agent].
5. **실행.** 한 번의 호출로 샌드박스를 만들고 `pip install pandas && python analysis.py`를 돌린다(위 코드 워크스루 참조). 패키지 설치·스크립트 실행이 프로덕션 인프라나 타 에이전트 샌드박스를 건드리지 않는다 [src: give-your-ai-agent-its-own-computer].
6. **상태 영속 vs 폐기.** 세션이 길어지면 stateful하게 이어가되, controlled reusability 원칙에 따라 작업 완료 시 샌드박스를 폐기한다 [src: give-your-ai-agent-its-own-computer].
7. **확장.** eval 하네스로 이 분석을 수천 입력에 대해 병렬 검증해야 하면, snapshot/fork(copy-on-write)로 0→burst→0 스케일을 쓴다 [src: langsmith-sandboxes-generally-available].

보고된 사례로, monday.com은 LangSmith Sandboxes로 Sidekick AI 어시스턴트에 코드 작성·실행 환경을 주어 데이터 분석·멀티미디어 생성 등 워크플로를 구현한다고 보고된다 [src: langsmith-sandboxes-generally-available]. 이는 제품 능력의 EVIDENCE이며 normative API가 아니다.

## 근거 (Sources)
- [src: how-to-choose-the-right-sandbox-for-your-agent]
- [src: give-your-ai-agent-its-own-computer]
- [src: langsmith-sandboxes-generally-available]
