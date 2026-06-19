```json
{
  "id": "HB-48-two-connection-patterns",
  "title": "두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-06",
  "chapter": "CH-48",
  "topic_tags": [
    "sandbox_execution"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-two-patterns-by-which-agents-connect-sandboxes/article.md",
      "url": "https://www.langchain.com/blog/the-two-patterns-by-which-agents-connect-sandboxes",
      "title": "the-two-patterns-by-which-agents-connect-sandboxes",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool

코드를 실행하고, 패키지를 설치하고, 파일을 다루는 에이전트가 늘어나면서 "에이전트에게 컴퓨터 한 대를 주는" 일이 점점 흔해진다. 그 컴퓨터는 격리(isolation)되어야 한다. 그래야 에이전트가 호스트의 자격증명·파일·네트워크에 손대지 못한다. 이 격리를 제공하는 것이 sandbox다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 그런데 팀이 마주하는 질문은 "sandbox를 쓸 것인가"가 아니라 "에이전트 아키텍처에 sandbox를 *어떻게 연결할 것인가*"이다. 이 챕터는 그 연결 방식에 존재하는 두 가지 구조 패턴 — 에이전트가 sandbox **안에서** 도는 패턴(Agent IN Sandbox)과, 에이전트는 밖에서 돌고 sandbox를 **도구처럼** 호출하는 패턴(Sandbox as Tool) — 을 그 경계가 어디 그어지는지를 중심으로 다룬다. 이 챕터가 다루는 sandbox는 Docker 컨테이너나 VM처럼 "완전한 컴퓨터"를 주는 full execution environment에 한정된다. bubblewrap 같은 process-level이나 Pyodide 같은 language-level 격리는 범위 밖이다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## 핵심 개념 (Mental Model)

두 패턴을 가르는 단 하나의 변수는 **"에이전트 프로세스가 sandbox 경계의 어느 쪽에 있는가"**이다. 이 한 가지 결정이 자격증명의 위치, 권한 경계의 위치, 배포·반복 속도, 상태(state)의 소유권을 연쇄적으로 결정한다.

- **Pattern 1 — Agent IN Sandbox**: 에이전트가 sandbox 내부에서 돌고, 당신은 네트워크 너머로 그것과 통신한다. 에이전트 프레임워크가 미리 설치된 Docker/VM 이미지를 만들어 sandbox 안에서 실행하고, 바깥에서 메시지를 보낸다. 에이전트는 보통 HTTP나 WebSocket 엔드포인트를 노출하고, 애플리케이션은 sandbox 경계를 가로질러 통신한다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
- **Pattern 2 — Sandbox as Tool**: 에이전트는 당신의 머신/서버에서 돌고, 코드를 실행해야 할 때만 원격 sandbox API를 호출한다. 에이전트 입장에서 sandbox는 그저 또 하나의 tool이다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

가장 중요한 멘탈 모델은 **보안 경계가 무엇을 감싸는가**이다. Pattern 1에서는 보안 경계가 *에이전트 전체*를 감싼다. Pattern 2에서는 보안 경계가 *bash tool(실행 단위)*만 감싼다. Witan Labs의 Nuno Campos가 지적하듯, Pattern 1에서는 에이전트의 어떤 부분도 bash tool보다 높은 권한을 가질 수 없다. bash 도구와 web search/web fetch 도구를 함께 둔 에이전트를 상상해 보면, LLM이 생성한 코드가 무제한 web fetch를 할 수 있게 되는데 이는 큰 보안 위험이다. 반대로 Sandbox-as-Tool이면 보안 경계가 에이전트 전체가 아니라 bash tool 주위에만 있으므로, LLM 생성 코드보다 더 높은 권한을 가진 tool을 간단히 둘 수 있다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 이 "차등 권한(differential privilege)" 가능성이 두 패턴의 가장 근본적인 차이다.

두 번째 축은 **상태의 소유권**이다. Pattern 2에서는 에이전트 상태(대화 이력, reasoning chain, memory)가 에이전트가 도는 곳에 살고, 실행만 격리된 sandbox에서 일어난다. 따라서 sandbox가 죽어도 에이전트 상태가 사라지지 않고, sandbox 백엔드를 갈아끼워도 에이전트 코어 로직은 영향받지 않는다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. (durable execution과 checkpoint의 정본 논의는 CH-11을 보라. 이 챕터는 "상태가 어느 쪽에 사느냐"라는 배치 결정만 다룬다.)

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart LR
  subgraph P1["Pattern 1: Agent IN Sandbox"]
    appA["Your App / Client"]
    subgraph sbA["Sandbox boundary (감싸는 대상 = 에이전트 전체)"]
      agentA["Agent process<br/>+ API keys<br/>+ bash + web tools"]
    end
    appA -- "HTTP / WebSocket" --> agentA
  end

  subgraph P2["Pattern 2: Sandbox as Tool"]
    agentB["Agent process<br/>(your server)<br/>state + API keys"]
    subgraph sbB["Sandbox boundary (감싸는 대상 = bash/exec 만)"]
      execB["Code execution only"]
    end
    agentB -- "provider SDK / API call" --> execB
    execB -- "result" --> agentB
  end
```

핵심은 두 박스에서 점선(sandbox 경계)이 **무엇을 감싸느냐**다. 왼쪽은 에이전트와 키 전부가 경계 안에 있고, 오른쪽은 실행만 경계 안에 있고 상태·키·고권한 tool은 경계 밖에 남는다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

```text
[Pattern 2 실행 흐름 — 라운드트립]
1. Agent가 로컬에서 계획(plan)
2. 문제를 풀 Python 코드를 생성
3. 원격 sandbox API를 호출 → 코드 실행
4. sandbox가 결과를 반환
5. Agent가 출력을 보고 로컬에서 추론을 이어감
```

이 5단계는 source가 명시한 Pattern 2 실행 시퀀스를 그대로 옮긴 것이다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## 코드 워크스루 (annotated)

먼저 Pattern 1. source는 에이전트가 미리 설치된 이미지를 빌드하는 단계까지만 보여준다. 그 다음 "sandbox 안의 에이전트와 애플리케이션 사이 통신을 처리할 추가 인프라(WebSocket/HTTP 서버, 세션 관리, 에러 처리)"가 필요하며 이는 글 범위를 벗어난다고 명시한다.

```dockerfile
FROM python:3.11
RUN pip install deepagents-cli
```

이미지를 빌드해 sandbox 안에서 띄운 뒤, 완전한 구현에는 애플리케이션↔내부 에이전트 통신 계층(WebSocket 또는 HTTP 서버, 세션 관리, 에러 처리)이 추가로 필요하다는 점이 핵심이다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 즉 위 Dockerfile은 빙산의 일각이고, 통신 인프라는 직접 짜거나 provider SDK에 의존해야 한다.

다음은 Pattern 2. 에이전트는 로컬에서 돌고 sandbox는 backend로 주입된다.

```python
from daytona import Daytona
from langchain_anthropic import ChatAnthropic
from deepagents import create_deep_agent
from langchain_daytona import DaytonaSandbox

# E2B, Runloop, Modal로도 동일하게 가능
sandbox = Daytona().create()
backend = DaytonaSandbox(sandbox=sandbox)

agent = create_deep_agent(
    model=ChatAnthropic(model="claude-sonnet-4-20250514"),
    system_prompt="You are a Python coding assistant with sandbox access.",
    backend=backend,
)

result = agent.invoke(
    {"messages": [{"role": "user", "content": "Run a small python script"}]}
)

sandbox.stop()
```

이 코드의 골자는 sandbox를 `backend`로 만들어 `create_deep_agent`에 주입하면, 에이전트 입장에서 sandbox가 "또 하나의 tool"로 추상화된다는 점이다. provider SDK가 통신 디테일을 전부 처리하므로 에이전트 코드는 sandbox 백엔드 종류(Daytona/E2B/Runloop/Modal)를 몰라도 된다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 그래서 백엔드 교체가 코어 로직에 영향을 주지 않는다. (deepagents의 런타임 메커니즘 정본은 Part 3이며, 위 `create_deep_agent`/`backend` 인자의 **정확한 시그니처와 파라미터**는 공식 docs 캐싱이 필요하다 — discovery-only. docs.langchain.com 링크는 discovery 전용으로만 취급한다.)

## 결정 표 · Use-When / Avoid-When

| 차원 | Pattern 1 (Agent IN Sandbox) | Pattern 2 (Sandbox as Tool) |
|---|---|---|
| 에이전트 위치 | sandbox 내부 | 로컬/서버 |
| 보안 경계가 감싸는 것 | 에이전트 전체 | bash/exec tool만 |
| 차등 권한 tool | 불가(모든 tool이 bash 권한 이하) | 가능(LLM 코드보다 높은 권한 tool 부여) |
| API key 위치 | sandbox 내부(유출 위험↑) | sandbox 외부 |
| 코드 업데이트 | 이미지 재빌드+재배포 | 즉시 반영 |
| 상태 소유권 | sandbox와 결합 | 에이전트 쪽에 분리 |
| 주된 비용 | 통신 인프라·IP 유출·resume 로직 | 네트워크 latency |
| 로컬 개발 미러링 | 매우 가까움 | 상대적으로 멂 |

**Pattern 1을 선택할 때** [src: the-two-patterns-by-which-agents-connect-sandboxes]:
- 에이전트와 실행 환경이 강하게 결합돼야 할 때(특정 라이브러리에 지속 접근하거나 복잡한 환경 상태를 유지해야 함).
- production을 로컬 개발과 최대한 똑같이 맞추고 싶을 때.
- provider의 SDK가 통신 계층을 대신 처리해 줄 때.

**Pattern 2를 선택할 때** [src: the-two-patterns-by-which-agents-connect-sandboxes]:
- 개발 중 에이전트 로직을 빠르게 반복해야 할 때.
- API key를 sandbox 밖에 두고 싶을 때.
- 에이전트 상태와 실행 환경을 깔끔히 분리하고 싶을 때.

추가로 E2B의 Tomas Beran은 Pattern 2의 두 이점을 든다: (1) 여러 원격 sandbox에서 작업을 병렬 실행할 수 있고, (2) 프로세스 런타임 전체가 아니라 코드 실행 시점에만 sandbox 비용을 낸다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. Zo Computer의 Ben Guo는, persistent sandbox와 inference harness의 환경 요구가 갈라질 미래(예: harness를 GPU 머신에서 돌리는 경우)를 대비해 Pattern 2를 골랐다고 덧붙인다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## Failure Modes & Troubleshooting

- **자격증명 유출(Pattern 1)**: 추론 호출을 위해 API key가 sandbox 안에 있어야 한다. 격리 기술 취약점이나 prompt injection으로 sandbox가 뚫리면 키가 유출될 수 있다. 완화: E2B·Runloop 등이 secret vault 기능을 개발 중이며 이것이 이 위험을 다룬다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. (prompt injection 일반 방어는 PLAN_06/보안 챕터 계열을 cross-ref.)
- **무제한 고권한 액션(Pattern 1)**: 보안 경계가 에이전트 전체를 감싸므로 LLM 생성 코드가 web fetch 같은 동작을 무제한 수행할 수 있다. 완화: 차등 권한이 필요하면 Pattern 2로 전환해 고권한 tool을 bash 경계 밖에 둔다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
- **IP 유출(Pattern 1)**: 에이전트가 sandbox 안에서 돌면 코드와 프롬프트 전체를 통째로 빼내기가 훨씬 쉬워진다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 완화: 민감 IP는 Pattern 2의 서버 쪽에 보관.
- **느린 반복(Pattern 1)**: 업데이트마다 컨테이너 이미지 재빌드·재배포가 필요해 개발 사이클이 느려진다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 완화: 개발 단계에선 Pattern 2.
- **resume 누락(Pattern 1)**: 에이전트가 활성화되기 전에 sandbox를 resume해야 하며 종종 별도 로직이 필요하다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 완화: 활성화 경로에 resume-then-connect 단계를 명시.
- **통신 계층 부재(Pattern 1)**: provider가 통신을 제공하지 않으면 WebSocket/HTTP 계층, 세션 관리, 에러 처리를 직접 구현해야 한다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 완화: SDK가 server-in-sandbox(예: OpenCode가 sandbox 안에 server를 돌리고 E2B가 깔끔한 API로 노출)를 제공하는 provider 선택 [src: the-two-patterns-by-which-agents-connect-sandboxes].
- **네트워크 latency(Pattern 2)**: 실행 호출마다 네트워크 경계를 넘으므로 작은 실행이 많은 워크로드에서 누적된다. 완화: 변수·파일·설치 패키지가 세션 내에서 유지되는 stateful session으로 라운드트립 수를 줄인다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## Worked Example

내 가게 매니저 맥락에 빗대어 보자. 점주가 "지난달 매출 CSV를 받아 파이썬으로 집계·차트를 만들어 달라"고 요청하는 데이터 분석 에이전트를 둔다고 하자.

1. **요구 도출**: 이 에이전트는 코드 실행이 필요하고, 동시에 매출 CSV는 민감 데이터다. 또 에이전트가 web fetch tool로 외부에 데이터를 보낼 수 있으면 안 된다 — 즉 "코드 실행은 격리하되, 외부 네트워크 권한은 LLM 생성 코드에 주지 않는다"는 차등 권한이 필요하다.
2. **패턴 선택**: 차등 권한이 핵심 요건이므로 Pattern 2가 맞다. 보안 경계가 bash/exec tool만 감싸므로, web fetch 같은 고권한 동작은 경계 밖 서버 코드에 두고 정책으로 통제할 수 있다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 추가로 추론에 쓰는 API key를 sandbox 밖에 둘 수 있어, 점주 데이터가 처리되는 격리 환경이 뚫려도 키 유출 위험이 낮다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
3. **구현 골격**: 위 Pattern 2 코드처럼 sandbox를 `backend`로 주입한다. 에이전트는 로컬/서버에서 계획→코드 생성→sandbox 호출→결과 수신→추론 지속의 5단계를 돈다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
4. **운영 이점**: 집계 로직을 자주 손보게 되는데, Pattern 2는 이미지 재빌드 없이 즉시 반영되어 반복이 빠르다. 또 여러 점포의 월말 정산을 여러 sandbox에서 병렬로 돌릴 수 있고, 실행 시점에만 sandbox 비용을 낸다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
5. **대비**: 만약 요건이 "재현 가능한 복잡한 분석 환경을 통째로 동결해 production이 로컬과 똑같아야 한다"였다면 Pattern 1이 더 맞았을 것이다 — 단, 이미지 재배포 비용과 키가 sandbox 안에 들어가는 위험을 받아들여야 한다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

이 예시의 결론: **차등 권한·키 분리·빠른 반복이 필요하면 Pattern 2, 환경 결합·로컬 미러링이 우선이면 Pattern 1**. deepagents는 두 패턴 모두를 간단한 설정으로 지원한다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## 근거 (Sources)
- [src: the-two-patterns-by-which-agents-connect-sandboxes]
