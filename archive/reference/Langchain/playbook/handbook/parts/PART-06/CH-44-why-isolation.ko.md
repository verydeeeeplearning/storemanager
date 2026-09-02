```json
{
  "id": "HB-44-why-isolation",
  "title": "왜 격리가 필요한가: 신뢰 불가 코드 실행 위협 모델",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-44",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langsmith-sandboxes-secure-code-execution-for-agents/article.md",
      "url": "https://www.langchain.com/blog/introducing-langsmith-sandboxes-secure-code-execution-for-agents",
      "title": "introducing-langsmith-sandboxes-secure-code-execution-for-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 왜 격리가 필요한가: 신뢰 불가 코드 실행 위협 모델

에이전트가 추론(reasoning)만 하는 단계에서는 격리가 큰 문제가 아니다. 하지만 추론만으로는 일이 끝나지 않는다 — 코딩 어시스턴트, 데이터 분석, CI 에이전트처럼 *실제로 무언가를 실행하는* 순간 에이전트는 파일시스템·셸·패키지 매니저·지속 상태를 갖춘 "컴퓨터"가 필요해지고, 바로 그 컴퓨터가 당신의 인프라와 같은 신뢰 경계 안에 있으면 위협이 시작된다 [src: give-your-ai-agent-its-own-computer]. 이 챕터는 "왜 격리가 필요한가"라는 질문에 위협 모델(threat model) 관점에서 답한다. 격리 메커니즘의 *구현 디테일*(microVM API/SDK 시그니처)은 본 챕터의 범위가 아니며 sandbox 실행의 정본 메커니즘은 Part 6의 후속 챕터에서 다룬다 — 여기서는 "왜 컨테이너로는 부족한가"와 "신뢰 불가 코드란 정확히 무엇인가"에 집중한다.

## 핵심 개념 (Mental Model)

핵심 명제는 단 하나다: **에이전트가 실행하는 코드는 정의상 신뢰 불가(untrusted by definition)이다** [src: langsmith-sandboxes-generally-available]. 당신이 작성하지 않았고, 완전히 검증할 수도 없는 코드가 실행된다. 그 출처는 네 갈래다 — 모델이 생성한 코드, 사용자 프롬프트가 주입한 코드, clone한 외부 repo, 그리고 설치된 패키지(dependency) [src: give-your-ai-agent-its-own-computer]. 이 네 갈래 중 하나라도 실행 권한을 가지면, "에이전트가 임의 코드를 실행한다"는 명제가 성립한다.

여기서 흔한 오해가 끼어든다: "그냥 Docker에 넣으면 되지 않나?" 위협 모델 관점에서 컨테이너의 결함은 **공유 커널(shared kernel)**이다. 컨테이너는 *알려진·검증된* 애플리케이션 코드(웹 서버, 백그라운드 잡)를 stateless하게 격리하도록 설계됐지, 임의 의존성을 설치하고 모델이 생성한 스크립트를 돌리며 장기 세션에 상태를 유지하는 에이전트를 위한 것이 아니다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. 컨테이너는 호스트와 커널을 공유하므로, 커널 익스플로잇은 그 경계를 *관통한다* [src: give-your-ai-agent-its-own-computer]. 즉 컨테이너 경계는 신뢰 불가 코드에 대해서는 격리 경계가 아니다.

전통적 보안의 "신뢰 경계(trust boundary)" 개념을 에이전트에 그대로 옮기면 이렇다: 신뢰 불가 입력이 *실행*에 도달하기 전에 강한(hardware-level) 경계를 둬야 한다. 웹 서버는 고정된 연산 집합만 처리하지만, 에이전트는 *무엇이든* 시도할 수 있다 — 악의적 명령 포함 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. 위협 모델의 결론: 신뢰 불가 코드에는 namespace 격리가 아니라 커널 수준 격리, 즉 hardware-virtualized microVM 같은 하드웨어 분리가 필요하다 [src: langsmith-sandboxes-generally-available].

또 하나의 멘탈 모델: sandbox는 동시에 두 가지여야 한다 — serverless function의 *즉시 기동*(에이전트를 VM 부팅 2분 동안 기다리게 할 수 없다)과 full machine의 *상태성*(에이전트는 stateless 요청 핸들러가 아니라 의존성을 설치하고 파일을 편집하며 중단점에서 재개하는 세션 중간 작업자다) [src: give-your-ai-agent-its-own-computer]. 이 "즉시 기동 + 상태 유지"의 긴장이 왜 단순 컨테이너로 안 되는지를 운영 관점에서 다시 설명한다.

## 아키텍처 다이어그램 (mermaid/ascii)

신뢰 불가 입력이 어디서 들어와 어디서 막혀야 하는지를 그린다.

```mermaid
flowchart TD
    M[모델 생성 코드] --> X{실행 경계}
    U[사용자 프롬프트 주입] --> X
    R[clone한 외부 repo] --> X
    P[설치된 패키지 preinstall] --> X

    X -->|약한 경계: 공유 커널| C[컨테이너/eval 샌드박스]
    X -->|강한 경계: 커널 분리| V[hardware-virtualized microVM]

    C -. 커널 익스플로잇 관통 .-> H[(호스트/프로덕션 인프라)]
    C -. eval breakout .-> H
    V --> H2[(격리됨: 호스트·타 sandbox 무영향)]

    V --> AP[Auth Proxy: 자격증명 네트워크 계층 주입]
    AP --> EXT[외부 서비스]
```

ASCII로 본 신뢰 경계 배치:

```
신뢰 불가 입력 (4 출처)                실행 경계               신뢰 자산
───────────────────────            ──────────────         ─────────────
model code ─┐
user input ─┤   →   [ 강한 경계 ]   →   sandbox(microVM)
repo clone ─┤        커널 분리           ├─ filesystem
package    ─┘                            ├─ shell
                                         ├─ package manager
   (약한 경계로 두면)                     └─ persistent state
   container/eval ── 공유 커널 ──╳──→  HOST / 프로덕션 / 타 sandbox
```

## 코드 워크스루 (annotated)

격리의 *목표 상태*를 코드로 보면 "한 줄로 신뢰 불가 코드에 전용 컴퓨터를 준다"는 형태다. 아래 스니펫은 소스가 제시한 개념적 사용 형태이며, 정확한 시그니처·클래스명은 공식 docs 캐싱이 필요하다(discovery-only).

```python
from langsmith import Client

client = Client()
sandbox = client.create_sandbox()

# 신뢰 불가 코드를 호스트가 아니라 격리된 microVM 안에서 실행
result = sandbox.run("pip install pandas && python analysis.py")
print(result.stdout)
```

위 코드의 핵심은 `pip install`이 호스트가 아니라 격리된 경계 *안에서* 일어난다는 점이다 — 이것이 위협 모델의 실질적 방어선이다. 패키지 설치가 신뢰 불가 입력의 한 출처이고, supply-chain 공격(예: preinstall 단계 실행)이 검증 전에 코드를 돌릴 수 있기 때문에, 설치 자체가 격리 안에서 일어나야 한다 [src: give-your-ai-agent-its-own-computer]. 단일 호출로 sandbox를 띄울 수 있다는 점은 "직접 구현하면 컨테이너 기동·네트워크 봉쇄·출력 파이핑·teardown·resource limit을 다 떠안아야 한다"는 부담을 없앤다는 운영적 의미를 갖는다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].

자격증명 처리도 위협 모델의 일부다. 아래는 Auth Proxy의 개념적 흐름이다(정확한 설정 API는 docs 캐싱 필요, discovery-only).

```text
sandbox 내부 코드 ──outbound──> [Auth Proxy] ──credential 주입──> 외부 서비스
                                   ▲
                          secret는 runtime에 닿지 않음
```

이 패턴의 요점은 비밀(secret)이 에이전트 runtime에 절대 닿지 않고, proxy가 네트워크 계층에서 자격증명을 주입한다는 것이다 [src: langsmith-sandboxes-generally-available]. 즉 신뢰 불가 코드가 sandbox 안에서 돌더라도 자격증명 자체를 탈취할 표면이 없다. GA에서는 도메인 allowlist/denylist로 접근 경계를 제어하고, callback으로 per-tenant 토큰·vault 조회·audit hook 같은 커스텀 비밀 해소를 끼울 수 있다고 보고된다 [src: langsmith-sandboxes-generally-available].

## 결정 표 · Use-When / Avoid-When

| 상황 | 격리(sandbox) 필요? | 근거 |
|------|----------|------|
| 에이전트가 코드를 생성하고 응답 전에 그 코드가 도는지 검증 | Use | 실행이 워크플로의 일부 [src: langsmith-sandboxes-generally-available] |
| 실제 파일을 다루는 coding assistant/CI agent/data pipeline | Use | 파일시스템·상태 필요, 코드 untrusted [src: give-your-ai-agent-its-own-computer] |
| 여러 tool call에 걸쳐 상태가 지속돼야 하는 다단계 워크플로 | Use | 세션 중간 작업자 모델 [src: give-your-ai-agent-its-own-computer] |
| RL/eval처럼 0→수천 환경을 초 단위로 burst | Use | 0에서 즉시 스케일하는 격리 환경 [src: give-your-ai-agent-its-own-computer] |
| 사용자 공급 입력이 실행으로 이어질 가능성 | Use | 신뢰 불가 입력 표면 [src: give-your-ai-agent-its-own-computer] |
| 고정 스키마 API만 호출, 동적 코드 실행 없음 | Avoid (overkill) | 검색 후 citation 반환형 retrieval agent는 불필요 [src: give-your-ai-agent-its-own-computer] |
| 알려진·검증된 stateless 애플리케이션 코드 실행 | Avoid (컨테이너로 충분) | 컨테이너의 본래 용도 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |

판단 규칙 한 줄: 에이전트가 "말하기(say)"만 하면 격리는 과하고, "행동하기(do)" — 임의 코드를 실행 — 가 끼면 격리는 필수다 [src: give-your-ai-agent-its-own-computer].

## Failure Modes & Troubleshooting

위협 모델을 사고(incident) 패턴으로 뒤집어 본다. 아래 수치·사례는 모두 소스가 인용한 **보고된 결과(reported)**다.

- **Supply-chain worm이 runtime까지 침투.** 2025년 9월 self-replicating npm worm Shai-Hulud가 500+ 패키지를 backdoor했고, `preinstall` 단계에서 — 어떤 테스트도 돌기 전에 — 실행됐다고 보고된다. 11월 2차 파상은 796개 패키지(주간 20M+ 다운로드)와 25,000+ GitHub repo를 수 시간 안에 강타했다고 보고된다 [src: langsmith-sandboxes-generally-available]. 증상: 에이전트가 npm/pip 설치를 워크플로에 포함하면 이 표면에 그대로 노출된다. 대응: 설치를 호스트가 아닌 격리 경계 안에서만 수행 [src: give-your-ai-agent-its-own-computer].

- **"sandbox" 기능이 실은 sandbox가 아님.** n8n에서 하루에 6개 RCE CVE가 공개됐고, 그중 JS expression sandbox를 우회한 CVE(CVSS 9.9로 보고)와 Python task executor를 breakout한 CVE가 포함된다고 보고된다. 교훈: JS `eval` 경계는 격리가 아니다 [src: langsmith-sandboxes-generally-available]. 증상: 언어 수준 eval 봉쇄를 격리로 착각. 대응: 격리는 프로세스/언어 수준이 아니라 커널/하드웨어 수준이어야 한다.

- **컨테이너 breakout via 커널.** Copy Fail(CVE-2026-31431)은 732바이트 Python 스크립트로 2017년 이후 모든 주요 Linux 배포판을 kernel crypto API로 root 탈취한다고 보고되며, AI 툴링이 약 한 시간 만에 표면화했다고 한다 [src: give-your-ai-agent-its-own-computer]. 컨테이너는 커널을 공유하므로 잘못된 스크립트 하나로 탈출한다 [src: langsmith-sandboxes-generally-available]. 대응: untrusted·model-generated 코드에는 hardware-level 분리.

- **자격증명 유출.** 비밀을 runtime 환경변수로 sandbox에 직접 주입하면 신뢰 불가 코드가 이를 export할 수 있다. 대응: Auth Proxy로 네트워크 계층에서 주입해 secret이 runtime에 닿지 않게 한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].

- **자원 고갈(DoS).** 코드를 도는 에이전트는 제약이 없으면 CPU·메모리·디스크를 빠르게 소진할 수 있다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. 대응: resource limit과 lifecycle 제어를 격리 경계에 결합. (정확한 limit 파라미터는 docs 캐싱 필요, discovery-only.)

- **권한 과다 공유.** 기본이 공유면 다른 사용자/에이전트가 의도치 않게 접근. 대응: creator-private 기본값 — 띄운 사용자(와 workspace admin)만 접근, 준비되면 공유 [src: langsmith-sandboxes-generally-available].

## Worked Example

상황: 데이터 분석 에이전트가 사용자가 업로드한 CSV에 대해 모델이 생성한 Python을 돌려 리포트를 만든다. 위협 모델을 단계별로 적용한다.

1. **신뢰 불가 입력 식별.** 입력은 (a) 사용자 업로드 CSV, (b) 모델 생성 분석 스크립트, (c) `pip install pandas`로 끌려오는 패키지 — 셋 다 신뢰 불가다 [src: give-your-ai-agent-its-own-computer].

2. **약한 경계 거부.** "Docker로 충분"을 거부한다: 공유 커널이라 Copy Fail류 커널 익스플로잇이 호스트로 관통하고, 패키지가 preinstall에서 실행되면 검증 전에 코드가 돈다 [src: langsmith-sandboxes-generally-available].

3. **강한 경계 배치.** 각 작업을 hardware-virtualized microVM에서 실행해 호스트·타 sandbox와 커널 분리. 분석 스크립트와 설치가 모두 이 경계 *안에서* 일어난다 [src: give-your-ai-agent-its-own-computer].

```python
sandbox = client.create_sandbox()              # 즉시 기동(serverless 감각)
sandbox.run("pip install pandas")              # 설치도 격리 안에서
sandbox.run("python analysis.py < user.csv")   # untrusted 입력 실행
# 작업 종료 후 sandbox는 사라짐 → 표면 소멸
```

위 흐름에서 "작업이 끝나면 sandbox가 사라진다"는 ephemeral 성질이 표면을 줄이는 방어다 [src: give-your-ai-agent-its-own-computer].

4. **자격증명 격리.** 리포트를 외부 스토리지에 올려야 하면 토큰을 sandbox env에 넣지 않고 Auth Proxy로 outbound 시 주입한다 — secret은 runtime 미접촉 [src: langsmith-sandboxes-generally-available].

5. **결과 공유.** 에이전트가 미리보기 서버를 띄우면 authenticated Service URL로 브라우저에서 열거나 팀원과 공유한다(port forwarding 불필요), 기본은 creator-private [src: langsmith-sandboxes-generally-available].

6. **검증 루프 가치 회수.** 이제 에이전트는 코드를 *생성*만 하는 게 아니라 실행→에러 확인→수정→재실행의 피드백 루프를 안전하게 돈다 — 이것이 demo 에이전트와 production 에이전트를 가르는 차이다 [src: give-your-ai-agent-its-own-computer]. (실사례: monday.com의 Sidekick이 secure 환경에서 코드를 작성·실행해 data analysis·multimedia 워크플로를 돌린다고 보고된다 [src: langsmith-sandboxes-generally-available].)

격리 메커니즘의 런타임 디테일(snapshot/fork copy-on-write, blueprint, lifecycle)은 CH-45 이후에서 정본으로 다룬다 — 본 챕터는 "왜"에서 멈춘다.

## 근거 (Sources)
- [src: give-your-ai-agent-its-own-computer]
- [src: langsmith-sandboxes-generally-available]
- [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]
