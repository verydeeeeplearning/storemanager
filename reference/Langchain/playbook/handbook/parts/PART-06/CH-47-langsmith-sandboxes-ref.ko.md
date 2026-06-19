```json
{
  "id": "HB-47-langsmith-sandboxes-ref",
  "title": "LangSmith Sandboxes 기능 레퍼런스(microVM)",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-06",
  "chapter": "CH-47",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langsmith-sandboxes-secure-code-execution-for-agents/article.md",
      "url": "https://www.langchain.com/blog/introducing-langsmith-sandboxes-secure-code-execution-for-agents",
      "title": "introducing-langsmith-sandboxes-secure-code-execution-for-agents",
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
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# LangSmith Sandboxes 기능 레퍼런스(microVM)

에이전트가 "말하는 것"을 넘어 "일하는 것"으로 넘어가려면, 코드를 실제로 실행할 수 있는 환경이 필요하다. 그런데 LLM이 생성한 코드는 정의상 신뢰할 수 없는(untrusted) 코드다 — 모델이 만들었거나, 사용자 프롬프트에서 왔거나, 클론한 레포·설치한 패키지에서 흘러들어온다 [src: give-your-ai-agent-its-own-computer]. LangSmith Sandboxes는 이 신뢰 불가 코드를 인프라로부터 격리해 실행하기 위한 LangSmith 플랫폼의 기능 표면이다. 이 챕터는 그 기능 레퍼런스로서, microVM 격리 모델·생애주기 프리미티브·보안 경계를 패턴 수준에서 정리한다. (정확한 SDK 시그니처·CLI 플래그·API 파라미터는 공식 docs 캐싱이 필요한 discovery-only 항목으로 명시한다. docs.langchain.com 링크는 discovery 전용이다.)

## 핵심 개념 (Mental Model)

Sandbox의 멘탈 모델은 한 문장으로 압축된다: **에이전트마다 자기 컴퓨터를 준다**. 사람은 노트북 한 대를 쓰는 "n of one"이지만, 에이전트는 수백만 개의 태스크를 돌리고 각 태스크마다 자기 컴퓨터가 필요하다 [src: give-your-ai-agent-its-own-computer]. 여기서 "컴퓨터"란 filesystem·shell·package manager·network access·code execution·persistent state를 갖춘 환경을 뜻한다 [src: give-your-ai-agent-its-own-computer].

이 모델의 핵심 긴장은 두 상반된 요구를 동시에 만족해야 한다는 데 있다. (1) **serverless 함수의 즉각적 startup** — 에이전트를 VM 부팅에 2분씩 기다리게 할 수 없다. (2) **풀 머신의 statefulness** — 에이전트는 stateless 요청 처리기가 아니라 패키지를 설치하고 파일을 편집하며 이전 작업을 이어가는 세션 중간 작업자다 [src: give-your-ai-agent-its-own-computer]. 컨테이너는 알려진·검증된 애플리케이션 코드를 stateless하게 돌리도록 설계됐기에(웹 서버처럼) 이 두 요구의 교집합에 맞지 않는다 [src: langsmith-sandboxes-generally-available].

격리의 핵심은 **microVM**이다. 각 sandbox는 Linux namespace가 아니라 hardware-virtualized microVM으로, 자체 커널을 갖고 다른 sandbox 및 당신의 서비스로부터 kernel-level로 격리된다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. 이 구분이 왜 중요한가? 컨테이너는 호스트와 커널을 공유하므로 커널 익스플로잇이 컨테이너를 관통한다 — Copy Fail(CVE-2026-31431) 같은 732바이트 스크립트가 2017년 이후 모든 주요 Linux 배포판을 root로 만든다는 사례가 "보고된(reported)" 바 있다 [src: give-your-ai-agent-its-own-computer]. 컨테이너 경계는 격리 경계가 아니라는 것이 설계 전제다 [src: langsmith-sandboxes-generally-available].

언제 이 멘탈 모델을 적용하나? 에이전트가 무언가를 *말하는* 게 아니라 *하는* 레이어가 필요할 때다 [src: give-your-ai-agent-its-own-computer]. 코드 생성 후 실행 검증, real 파일 위에서 동작하는 CI/데이터 파이프라인, tool call 간 상태 지속, 0에서 수천 환경으로 burst하는 RL/eval 하네스가 전형 사례다 [src: give-your-ai-agent-its-own-computer].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Agent["Agent (LangChain OSS / Deep Agents / 무프레임워크)"]
    A[LangSmith SDK<br/>같은 API key]
  end
  A -->|create / run| CP[LangSmith Platform<br/>control plane]
  CP -->|provision| Pool[Warm Pool + Autoscaling]
  Pool --> SB1
  Pool --> SB2

  subgraph SB1["microVM Sandbox #1 (자체 커널)"]
    FS1[filesystem]
    SH1[shell]
    PM1[package manager]
    ST1[persistent state]
  end
  subgraph SB2["microVM Sandbox #2 (자체 커널)"]
    FS2[filesystem]
  end

  SB1 -->|outbound| AP[Auth Proxy<br/>credential 주입 / allow·deny domain]
  AP --> Ext[(External Services)]
  SB1 -->|expose port| SU[Service URL<br/>authenticated HTTP]
  SB1 -.->|snapshot / COW fork| SB2
  CP -.->|trace| Obs[(LangSmith Tracing)]

  classDef vm fill:#eef,stroke:#557;
  class SB1,SB2 vm;
```

ASCII로 본 sandbox 내부 구조(소스 그대로):

```
Agent
└── its own computer
    ├── filesystem
    ├── shell
    ├── package manager
    ├── network access
    ├── code execution
    └── persistent state
```

위 트리는 소스의 핵심 그림이다 [src: give-your-ai-agent-its-own-computer]. 격리 경계(microVM)는 각 sandbox를 감싸고, outbound 트래픽은 Auth Proxy를 통과해 credential이 runtime에 닿지 않게 하며 [src: langsmith-sandboxes-generally-available], inbound 미리보기는 Service URL로 인증된 HTTP를 노출한다 [src: give-your-ai-agent-its-own-computer]. snapshot은 copy-on-write fork로 분기 비용을 낮춘다 [src: langsmith-sandboxes-generally-available].

## 코드 워크스루 (annotated)

소스에 등장하는 최소 사용 패턴은 "한 줄로 sandbox를 띄운다"이다. 아래는 소스에 실린 예시를 그대로 옮긴 것으로, 패턴 증거이지 normative API 명세가 아니다.

```python
from langsmith import Client

client = Client()
sandbox = client.create_sandbox()

# Give the agent a shell
result = sandbox.run("pip install pandas && python analysis.py")
print(result.stdout)
```

위 흐름은 세 단계다. (1) 이미 tracing/deployment에 쓰던 것과 **같은 SDK·API key**로 `Client`를 만든다 — 새로 붙일 게 없다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. (2) sandbox를 생성하면 filesystem·shell·package manager를 갖춘 독립 microVM이 뜬다 [src: give-your-ai-agent-its-own-computer]. (3) shell 명령을 실행하면 패키지 설치와 스크립트 실행이 sandbox 안에서 격리되어 일어나고 출력이 에이전트로 돌아온다 [src: give-your-ai-agent-its-own-computer]. 단 한 번의 호출로 에이전트가 컴퓨터를 갖는다 [src: give-your-ai-agent-its-own-computer].

생애주기·확장 측면에서 위 단순 호출 뒤에 깔린 프리미티브는 다음과 같이 작동한다. **장기 실행 세션**은 분·시간 단위 태스크가 타임아웃되지 않게 하고, persistent command를 WebSocket으로 유지하며 실시간 출력 스트리밍을 제공한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. **persistent state**는 같은 sandbox를 여러 thread에 걸쳐 재사용해 파일·설치 패키지·환경 상태를 보존한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. **pooling/autoscaling**은 warm sandbox 풀을 미리 띄워 cold start를 없애고 수요 증가 시 자동 확장한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].

> 참고: `create_sandbox`/`run`/`result.stdout`의 정확한 시그니처, snapshot·fork·Service URL·Auth Proxy callback의 메서드명과 파라미터는 공식 docs 캐싱이 필요한 **discovery-only**다. 여기서는 개념·동작만 확정한다. durable execution/checkpoint 일반론은 CH-11, streaming 메커니즘 정본은 CH-12, deep agents 런타임 메커니즘은 Part 3을 cross-ref하라.

GA 릴리스가 추가한 운영 프리미티브를 패턴 수준에서 정리하면: **Snapshots & cheap forks**(실행 중 sandbox 캡처 또는 Docker 이미지에서 빌드 후 새 sandbox 부팅, fork는 copy-on-write로 상태 공유 → 10개 병렬 분기가 1개와 비슷한 비용, 잘못된 경로면 복원해 다른 분기 시도) [src: langsmith-sandboxes-generally-available]. **Pause when inactive**(유휴 sandbox 자동 일시정지로 비용 절감) [src: langsmith-sandboxes-generally-available]. **Service URLs**(인증된 HTTP 접근, 포트 포워딩 불필요) [src: langsmith-sandboxes-generally-available]. **Sandbox CLI**(Dockerfile에서 snapshot 빌드, 대화형 콘솔, raw TCP 터널, `ssh`/`scp`/`rsync`/`sftp` 사용) [src: langsmith-sandboxes-generally-available]. **Creator-private by default**(생성자와 workspace admin만 접근, 준비되면 공유) [src: langsmith-sandboxes-generally-available]. **Auth Proxy with custom callbacks**(네트워크 레이어에서 credential 주입, GA에서 per-tenant 토큰·vault lookup·audit hook용 callback과 domain allowlist/denylist 추가) [src: langsmith-sandboxes-generally-available].

## 결정 표 · Use-When / Avoid-When

| 상황 | 판단 | 근거 |
|------|------|------|
| 에이전트가 코드를 생성하고 응답 전에 그 코드가 도는지 검증해야 함 | **Use** | [src: give-your-ai-agent-its-own-computer] |
| 코딩 어시스턴트·CI 에이전트·real 파일 위 데이터 파이프라인 구축 | **Use** | [src: give-your-ai-agent-its-own-computer] |
| tool call 간 상태가 지속돼야 하는 멀티스텝 워크플로우 | **Use** | [src: give-your-ai-agent-its-own-computer] |
| RL training·eval로 수천 환경을 0에서 초 단위 burst 후 즉시 teardown | **Use** | [src: give-your-ai-agent-its-own-computer] |
| 사용자 입력을 받아 실행될 수 있는 모든 경우(untrusted input) | **Use** | [src: give-your-ai-agent-its-own-computer] |
| 모델 생성 코드·신뢰 불가 코드의 강한 격리(kernel-level)가 필요 | **Use (microVM)** | [src: langsmith-sandboxes-generally-available] |
| 고정 스키마 API만 호출하고 동적 코드를 절대 실행하지 않음 | **Avoid (overkill)** | [src: give-your-ai-agent-its-own-computer] |
| 문서 검색 후 인용만 반환하는 retrieval 에이전트 | **Avoid** | [src: give-your-ai-agent-its-own-computer] |
| 격리가 필요 없다고 판단한 로컬 프로토타입(초기 단계 한정) | 한시적 OK, 프로덕션 전 전환 | [src: langsmith-sandboxes-generally-available] |

핵심 결정 규칙: sandbox는 에이전트가 *do*해야 할 때의 레이어이고, *say*만 한다면 과하다 [src: give-your-ai-agent-its-own-computer]. 노트북·단순 Docker로 시작하는 건 프로토타입에선 동작하지만 프로덕션에서 깨진다는 것이 일관된 경고다 [src: langsmith-sandboxes-generally-available].

## Failure Modes & Troubleshooting

- **컨테이너를 격리 경계로 착각.** 컨테이너는 호스트와 커널을 공유하므로 커널 익스플로잇이 관통한다. Copy Fail(CVE-2026-31431) 사례가 보고된 바 있다 [src: give-your-ai-agent-its-own-computer]. 대응: 신뢰 불가 코드엔 microVM hardware 격리를 쓴다 [src: langsmith-sandboxes-generally-available].
- **"sandbox"라는 이름의 가짜 격리.** JS `eval` 경계는 격리가 아니다 — n8n에서 하루에 6개 RCE CVE가 공개됐고 JS 표현식 sandbox 우회·Python task executor 탈출이 "보고된(reported)" 바 있다 [src: langsmith-sandboxes-generally-available]. 대응: eval/namespace 수준이 아닌 kernel-isolated microVM인지 확인한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].
- **공급망 공격이 runtime까지 도달.** Shai-Hulud npm worm이 500+ 패키지를 백도어하고 `preinstall`에서 테스트 전에 실행됐으며, 2차 파동이 796개 패키지·25,000+ 레포를 강타한 사례가 보고됐다 [src: langsmith-sandboxes-generally-available]. 패키지를 설치하는 에이전트는 정확히 이 위험에 노출된다 [src: give-your-ai-agent-its-own-computer]. 대응: 설치·실행을 sandbox 안에 가두고 outbound를 Auth Proxy domain allowlist/denylist로 제한한다 [src: langsmith-sandboxes-generally-available].
- **secret이 runtime에 노출.** credential을 sandbox 환경에 직접 넣으면 신뢰 불가 코드가 읽을 수 있다. 대응: Auth Proxy가 네트워크 레이어에서 credential을 주입해 secret이 runtime에 닿지 않게 한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].
- **cold start로 에이전트가 멈춤(특히 GPU idle).** VM 부팅 대기는 사용자·GPU 효율을 깎는다. sandbox가 즉시 뜨면 GPU가 CPU provisioning을 기다리며 놀지 않는다(GPU efficiency multiplier) [src: give-your-ai-agent-its-own-computer]. 대응: pooling/autoscaling으로 warm sandbox를 미리 확보한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].
- **장기 태스크 타임아웃·출력 단절.** 분·시간 단위 작업이 잘린다. 대응: WebSocket 기반 persistent command와 실시간 스트리밍을 쓴다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].
- **잘못된 분기로 들어간 에이전트.** 한 번 망가진 상태를 처음부터 재구축하면 비용이 크다. 대응: snapshot에서 copy-on-write fork로 복원해 다른 분기를 싸게 시도한다 [src: langsmith-sandboxes-generally-available].
- **의도치 않은 binary 실행/credential 유출.** 에이전트가 예상 밖 패키지 설치·credential export·잘못된 compute 소비를 할 수 있다. 향후 binary authorization으로 실행 가능 프로그램·도달 도메인·네트워크 호출을 corporate laptop처럼 제한하는 방향이 "탐색 중(coming next)"으로 명시됐다 — 현재 정식 기능 여부는 docs 캐싱 필요 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].

## Worked Example

**시나리오: 데이터 분석 에이전트가 사용자 업로드 CSV에 대해 모델 생성 Python을 실행해 리포트를 반환한다.** 입력은 사용자가 준 데이터와 모델이 만든 코드 — 둘 다 untrusted다.

1. **격리 결정.** 에이전트가 동적 코드를 실행하고 사용자 입력이 실행 경로에 들어가므로 Use-When에 해당한다 [src: give-your-ai-agent-its-own-computer]. namespace/eval이 아닌 microVM이 필요하다 [src: langsmith-sandboxes-generally-available].
2. **환경 정의.** pandas·matplotlib가 미리 깔린 base 이미지를 blueprint(또는 Docker 이미지 기반 snapshot)로 정의해 cold start 없이 초 단위로 부팅한다 [src: give-your-ai-agent-its-own-computer]. 운영 측에선 Sandbox Template로 image·CPU·memory를 한 번 정의해 재사용한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].
3. **생성·실행.** 같은 LangSmith SDK로 sandbox를 띄우고 `pip install ... && python analysis.py`를 shell로 실행, stdout을 회수한다 [src: give-your-ai-agent-its-own-computer]. 외부 데이터 소스 호출이 필요하면 credential은 Auth Proxy가 주입하고 도메인을 allowlist로 제한한다 [src: langsmith-sandboxes-generally-available].
4. **미리보기.** 에이전트가 리포트용 로컬 웹서버를 띄우면 Service URL로 인증된 HTTP 미리보기를 열거나 팀원과 공유한다(포트 포워딩 불필요) [src: give-your-ai-agent-its-own-computer]. 기본은 creator-private이라 생성자·admin만 접근한다 [src: langsmith-sandboxes-generally-available].
5. **병렬 분기.** 여러 분석 가설을 시도하려면 mid-session snapshot에서 copy-on-write fork로 10개 분기를 1개 수준 비용으로 띄운다 [src: langsmith-sandboxes-generally-available].
6. **정리.** 작업이 끝나면 sandbox는 사라진다(ephemeral); 유휴 시엔 자동 pause로 비용을 줄인다 [src: give-your-ai-agent-its-own-computer].

**병렬 eval 변형:** RL/eval 하네스라면 같은 패턴으로 0에서 수천 sandbox로 burst하고 에피소드 실행 후 즉시 0으로 teardown한다 [src: give-your-ai-agent-its-own-computer]. 이때 fork의 copy-on-write가 비용 곱셈을 억제한다 [src: langsmith-sandboxes-generally-available]. monday.com의 Sidekick이 secure 환경에서 코드를 쓰고 실행해 데이터 분석·멀티미디어 생성 워크플로우를 만든 것이 "보고된 사례(reported)"다 [src: langsmith-sandboxes-generally-available].

플랫폼 통합 관점에서 sandbox는 Deep Agents·Open SWE·LangSmith Deployment·LangSmith Fleet·custom code와 함께 동작하며, agent thread에 sandbox를 attach할 수 있다 [src: langsmith-sandboxes-generally-available]. deep agents 런타임 내부 동작은 Part 3, 플랫폼 운영(managed/deploy/fleet)은 Part 10, eval 메커니즘은 Part 8을 정본으로 참조하라.

## 근거 (Sources)
- [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]
- [src: langsmith-sandboxes-generally-available]
- [src: give-your-ai-agent-its-own-computer]
