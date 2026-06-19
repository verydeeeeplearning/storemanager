```json
{
  "id": "HB-53-execution-surface-mapping",
  "title": "언제 무엇을: 실행 표면 선택과 워크로드 매핑",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-06",
  "chapter": "CH-53",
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
      "local_path": "reference/Langchain/articles/give-your-agents-an-interpreter/article.md",
      "url": "https://www.langchain.com/blog/give-your-agents-an-interpreter",
      "title": "give-your-agents-an-interpreter",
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

# 언제 무엇을: 실행 표면 선택과 워크로드 매핑

에이전트가 "말하는(say)" 것을 넘어 "행동하는(do)" 단계로 가면, 코드를 실제로 실행할 장소가 필요해진다. 그런데 "실행할 장소"는 하나가 아니다. 언어 런타임만 가진 **인터프리터(interpreter)**, 풀 머신을 주는 **샌드박스(sandbox)**, 그리고 샌드박스를 에이전트에 붙이는 두 가지 **연결 패턴(Agent-in-Sandbox / Sandbox-as-Tool)**까지 — 이들은 각각 다른 액션 표면(action surface), 다른 보안 경계, 다른 비용·지연 프로파일을 갖는다. 이 챕터는 "이 워크로드에는 어떤 실행 표면을 골라야 하는가"라는 매핑 문제를 다룬다. 정확한 시그니처/CLI/파라미터 정본은 다루지 않으며(그건 공식 docs 캐싱 필요, discovery-only), 여기서는 **선택의 멘탈 모델과 결정 규칙**에 집중한다.

## 핵심 개념 (Mental Model)

실행 표면을 고를 때 핵심 축은 두 개다. **(1) 기본 액션 표면이 얼마나 넓은가**, **(2) 격리 경계가 어디에 그어지는가**.

먼저 표면의 스펙트럼을 정렬하면 이렇게 된다.

- **순수 툴 루프(tool loop)**: 모델이 한 번에 하나의 툴을 호출하고 관찰(observation)을 보고 다음을 정한다. 디버깅·평가가 쉽지만, 중간 단계가 대부분 다음 단계의 입력으로만 쓰일 때는 어색하고 라운드트립이 많아진다 [src: give-your-agents-an-interpreter].
- **인터프리터(interpreter)**: 에이전트 루프 안에서 도는 작은 임베디드 런타임. 기본값은 **언어 기능만** — 파일시스템·네트워크·셸·패키지 설치·wall-time이 없다. 필요한 능력은 호스트가 명시적 브리지(bridge)로 하나씩 노출해야 한다 [src: give-your-agents-an-interpreter].
- **샌드박스(sandbox)**: 에이전트에게 사실상 "자기만의 컴퓨터" — 파일시스템·셸·패키지 매니저·네트워크·코드 실행·영속 상태를 갖춘 환경. 시작점이 넓고, 거기서 권한을 깎아 내려가는 방식이다 [src: give-your-ai-agent-its-own-computer].

여기서 결정적 통찰은 **시작점의 방향이 반대**라는 점이다. 샌드박스나 bash는 "컴퓨터처럼 생긴 것"에서 출발해 제약을 거는 반면, 인터프리터는 "언어 런타임"에서 출발해 능력을 의도적으로 더해 간다. 이 차이가 액션 표면, 예측 가능성, 테스트 용이성을 결정한다 [src: give-your-agents-an-interpreter].

두 번째 축인 **격리 경계**는 보안의 본질이다. 에이전트가 실행하는 코드는 정의상 신뢰할 수 없다 — 모델 생성, 유저 프롬프트, 클론한 레포, 설치한 패키지 어디서든 올 수 있다 [src: give-your-ai-agent-its-own-computer]. 컨테이너 경계는 격리 경계가 아니다. 컨테이너는 커널을 호스트와 공유하므로 커널 익스플로잇이 관통한다 — 보고된 사례로 Copy Fail은 732바이트 스크립트로 주요 리눅스 배포판을 루팅한다 [src: langsmith-sandboxes-generally-available]. 그래서 신뢰 불가 코드를 실행하려면 하드웨어 수준 분리(하드웨어 가상화 microVM, 자체 커널)가 필요하다는 것이 LangSmith Sandboxes의 전제다 [src: give-your-ai-agent-its-own-computer].

세 번째로, 샌드박스를 쓰기로 했다면 "어디에 붙일 것인가"라는 **연결 패턴**이 남는다. 에이전트가 샌드박스 *안에서* 도는 Pattern 1(Agent IN Sandbox)과, 에이전트는 밖에서 돌고 샌드박스를 *툴처럼* 원격 호출하는 Pattern 2(Sandbox as Tool)다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 이 선택이 API 키의 위치, 반복 속도, 상태 분리를 좌우한다.

요약하면: **표면 폭(인터프리터 → 샌드박스)** 과 **격리 위치(브리지 경계 vs microVM 경계 vs 연결 패턴)** 두 축으로 워크로드를 매핑하는 것이 이 챕터의 멘탈 모델이다. durable execution/체크포인트의 정본은 CH-11, 스트리밍은 CH-12, Skills는 CH-82, deep agents 플랫폼 운영(managed/fleet/deploy)은 Part 10을 참조한다 — 여기서는 표면 선택만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

표면 폭과 격리 경계를 한 그림에 겹쳐 보면 선택 공간이 보인다.

```mermaid
flowchart TB
    M[모델 / 에이전트 루프]

    subgraph LOOP["에이전트 루프 내부 (호스트 런타임)"]
      M -->|한 번에 한 툴| TL[순수 툴 루프]
      M -->|eval 코드 작성| INT[인터프리터<br/>언어기능 only]
      INT -.명시적 브리지.-> BR{{tools.fetch<br/>tools.readFile<br/>tools.task}}
    end

    subgraph ISO["격리 경계 = microVM (자체 커널)"]
      direction TB
      SBX[샌드박스<br/>fs · shell · pkg · net · state]
    end

    BR -->|호스트가 실제 실행| SBX
    TL -->|bash 툴| SBX
```

연결 패턴은 "에이전트가 경계의 어느 쪽에 사느냐"로 갈린다.

```
Pattern 1: Agent IN Sandbox            Pattern 2: Sandbox as Tool
┌──────────────────────────┐          ┌──────────────┐   API   ┌────────────┐
│  Sandbox (microVM)        │          │ 에이전트       │ ──────> │ Sandbox    │
│  ┌────────────────────┐   │          │ (로컬/서버)    │  실행    │ (원격)      │
│  │ 에이전트 + 프레임워크 │   │ <─net─>  │ 상태/메모리    │ <────── │ 코드만 격리  │
│  │ API 키 (내부)        │   │  HTTP/WS │ API 키 (외부)  │  결과    │            │
│  └────────────────────┘   │          └──────────────┘         └────────────┘
└──────────────────────────┘
 로컬 개발 미러 · 강결합           빠른 반복 · 키 분리 · 병렬/관심사 분리
```

Pattern 1은 로컬 개발을 그대로 미러링하고 에이전트-환경이 강하게 결합되지만, 키가 샌드박스 안에 살아야 하고 LLM 생성 코드가 bash 툴 이상의 권한을 가질 수 없다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. Pattern 2는 키를 밖에 두고, 에이전트 상태와 실행 환경을 깔끔히 분리하며, 병렬 원격 샌드박스와 "실행할 때만 과금"이 가능하다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

## 코드 워크스루 (annotated)

먼저 가장 좁은 표면인 인터프리터. 기본값은 언어 기능뿐이고, 외부 세계는 명시적 브리지를 통해서만 닿는다. 아래 스크립트는 `fetch`·`read_file`·`task`를 호스트가 의도적으로 브리지했을 때만 동작한다는 점이 핵심이다 [src: give-your-agents-an-interpreter].

```javascript
// 인터프리터 코드: 기본값에는 이 능력들이 없다 — 호스트가 브리지해야만 호출된다
const response = tools.fetch("https://docs.langchain.com");   // 네트워크: 브리지 필요
const file = tools.readFile("SPEC.md");                        // 스코프된 FS: 브리지 필요
const subagentOutput = tools.task({ description: "..." });      // 서브에이전트 위임: 브리지 필요
```

위 코드의 "값이 산다(state)"는 성질이 인터프리터의 두 번째 용도다. REPL처럼 한 번 정의한 변수가 다음 `eval` 호출에서도 살아 있어, 중간 값을 stdout으로 뱉거나 파일로 직렬화했다가 복원할 필요가 없다 — 메시지 히스토리는 "지금 추론할 것", 파일시스템은 "durable 아티팩트", 인터프리터 상태는 "나중에 쓸 수도 있는 라이브 작업값"이라는 3분할이 성립한다 [src: give-your-agents-an-interpreter].

다음은 프로그래매틱 툴 콜링(PTC) — 대용량 데이터에서 모델 컨텍스트로 들여보낼 것을 코드가 선별하는 패턴이다. 모델이 1만 개 문서를 일일이 라운드트립하지 않고, 코드가 점수화·필터링한 뒤 선택된 슬라이스만 서브에이전트에 위임한다 [src: give-your-agents-an-interpreter].

```javascript
// 코드가 검색 공간을 제어하고, 모델 컨텍스트로 무엇을 보낼지 결정한다
const candidates = documents
  .map((doc) => ({ doc, score: scoreDocument(doc, query) }))
  .filter(({ score }) => score > 0.75)
  .sort((a, b) => b.score - a.score)
  .slice(0, 10);

const reports = await Promise.all(
  candidates.map(({ doc }) =>
    tools.task({ description: `Extract evidence from ${doc.id}`,
                 subagent_type: "general-purpose" })));
```

이 스타일은 매 작은 단계마다 모델 라운드트립을 만드는 대신 중간 출력을 런타임에 보관하고 최종 결과/선별 증거만 반환한다. 보고된 결과(reported)로는 일부 태스크에서 토큰을 최대 35% 절감했다 [src: give-your-agents-an-interpreter]. 정확한 미들웨어 시그니처/옵션은 공식 docs 캐싱 필요(discovery-only).

이제 샌드박스 표면. "한 번의 호출로 컴퓨터를 준다"는 모델이다 — 셸을 주고 결과를 받는다 [src: give-your-ai-agent-its-own-computer].

```python
# 샌드박스: 풀 머신을 받아 그 안에서 임의 명령을 실행한다
sandbox = client.create_sandbox()
result = sandbox.run("pip install pandas && python analysis.py")
print(result.stdout)
```

마지막으로 연결 패턴 선택. Pattern 2(Sandbox as Tool)에서는 에이전트가 로컬/서버에서 계획하고, 코드 실행이 필요할 때만 원격 샌드박스를 백엔드로 호출한다 — 키는 밖에, 실행만 안에서 격리된다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

```python
# Pattern 2: 에이전트는 밖에서 돌고, 샌드박스는 backend(툴)로 주입된다
backend = DaytonaSandbox(sandbox=Daytona().create())
agent = create_deep_agent(model=..., backend=backend)
result = agent.invoke({"messages": [{"role": "user", "content": "Run a small python script"}]})
```

흐름은 다음과 같다: 에이전트가 로컬에서 계획 → 코드 생성 → 원격 샌드박스 API 호출로 실행 → 결과 반환 → 로컬에서 계속 추론 [src: the-two-patterns-by-which-agents-connect-sandboxes]. 위 코드의 클래스·파라미터 정확명은 공식 docs 캐싱 필요(discovery-only)이며, 여기서는 패턴 형태만 근거로 쓴다.

## 결정 표 · Use-When / Avoid-When

| 실행 표면 | Use-When | Avoid-When | 근거 |
|---|---|---|---|
| 순수 툴 루프 | 즉각 관찰에 대한 추론이 필요, 단계 수가 적고 디버깅·평가 단순성이 우선 | 중간 단계가 대부분 다음 단계 입력으로만 쓰여 라운드트립이 폭증할 때 | [src: give-your-agents-an-interpreter] |
| 인터프리터 | 스코프된 능력 위에 코드 수준 제어흐름/조합이 필요, 풀 환경은 과함, 예측 가능성·반복성 중시, 대용량 데이터 선별, 모델 무관 PTC | 위협 모델이 프로세스/VM 격리를 요구할 때(인터프리터는 격리 대체재가 아님) | [src: give-your-agents-an-interpreter] |
| 샌드박스 | 코드 실행·검증, 코딩/CI/데이터 파이프라인, 멀티스텝 상태 영속, 0→수천 버스트(RL/eval), 유저 공급 입력 실행 | 고정 스키마 API만 호출하고 동적 코드를 절대 실행하지 않을 때(예: 인용만 반환하는 검색 에이전트) | [src: give-your-ai-agent-its-own-computer] |
| Pattern 1 (Agent IN Sandbox) | 에이전트-환경 강결합, 프로덕션이 로컬 개발을 미러링, 프로바이더 SDK가 통신 레이어를 대신 처리 | 빠른 반복이 필요(이미지 재빌드·재배포 느림), 키를 샌드박스 밖에 둬야 함, IP/프롬프트 유출 우려, LLM 코드에 bash 이상 권한을 주고 싶지 않을 때 | [src: the-two-patterns-by-which-agents-connect-sandboxes] |
| Pattern 2 (Sandbox as Tool) | 에이전트 로직을 빠르게 반복, 키를 밖에 유지, 에이전트 상태와 실행 환경 분리, 병렬 원격 실행, 실행 시에만 과금 | 작은 실행이 매우 많아 네트워크 지연 누적이 치명적일 때(스테이트풀 세션으로 일부 완화) | [src: the-two-patterns-by-which-agents-connect-sandboxes] |

**컨테이너로 충분한가?** 알려진·검증된 애플리케이션 코드(웹서버, 백그라운드 잡)를 스테이트리스하게 격리할 때는 적합하지만, 임의 의존성 설치·모델 생성 스크립트·장기 세션 상태 영속에는 설계상 맞지 않으며 커널 공유로 인해 격리 경계가 아니다 [src: langsmith-sandboxes-generally-available].

## Failure Modes & Troubleshooting

- **컨테이너를 격리로 착각**: 커널 공유로 커널 익스플로잇이 관통한다(Copy Fail 사례). "Docker면 안전"은 신뢰 불가 코드에 대해 거짓. → 하드웨어 가상화 microVM으로 격리 경계를 옮긴다 [src: langsmith-sandboxes-generally-available].
- **`eval` 경계를 격리로 착각**: JS `eval` 바운더리는 격리가 아니다 — 보고된 사례로 n8n은 표현식 샌드박스 우회와 Python 태스크 실행기 탈출 CVE가 있었다 [src: langsmith-sandboxes-generally-available].
- **공급망 공격이 런타임까지 침투**: preinstall 단계에서 검증 전에 실행되는 웜(Shai-Hulud 보고 사례)이 패키지 설치 워크플로를 그대로 노린다. → 신뢰 불가 코드 실행은 격리된 환경으로 밀어낸다 [src: give-your-ai-agent-its-own-computer].
- **Pattern 1에서 권한 과다 노출**: Nuno Campos가 지적하듯, 에이전트가 샌드박스 안에 있으면 어떤 부분도 bash 툴 이상의 권한을 가질 수 없다 — web fetch 툴을 붙이면 LLM 생성 코드가 무제한 fetch를 할 수 있는 보안 위험이 된다. Sandbox-as-Tool이면 보안 경계가 bash 툴 주위에 그어져 LLM 코드보다 더 높은 권한의 툴을 둘 수 있다 [src: the-two-patterns-by-which-agents-connect-sandboxes].
- **Pattern 1에서 키/IP 유출 면적 확대**: 키가 샌드박스 안에 살면 침해·프롬프트 인젝션 시 탈취 위험이 커지고, 에이전트 코드·프롬프트 전체 유출이 쉬워진다 → 키는 네트워크 레이어 auth proxy로 주입해 런타임이 시크릿을 만지지 않게 한다 [src: the-two-patterns-by-which-agents-connect-sandboxes][src: give-your-ai-agent-its-own-computer].
- **콜드 스타트로 GPU 유휴/에이전트 대기**: VM 부팅 2분을 기다리게 하면 안 된다. 즉시 시작이 안 되면 GPU가 CPU 프로비저닝을 기다리며 유휴 상태가 된다 → blueprint(프리워밍)·스냅샷/포크로 부팅을 초 단위로 [src: give-your-ai-agent-its-own-computer].
- **인터프리터로 격리를 대체하려는 시도**: 인터프리터는 액션 표면을 좁히지만, 위협 모델이 프로세스/VM 격리를 요구하면 샌드박스를 대체하지 못한다. 두 표면을 합쳐 쓴다(좁은 기본값 + 필요 시 microVM) [src: give-your-agents-an-interpreter].
- **잘못된 경로로의 진행 비용**: 에이전트가 틀린 경로로 가면 처음부터 재빌드. → 스냅샷/copy-on-write 포크로 복원해 다시 시도(열 갈래를 하나 값에 근접하게) [src: give-your-ai-agent-its-own-computer].

## Worked Example

**시나리오**: 매장 운영 보고용 데이터 분석 에이전트. 매니저가 CSV를 올리면 에이전트가 Python으로 집계·검증하고, 미리보기 리포트를 띄워 공유한다. 입력 CSV와 분석 스크립트는 부분적으로 모델/유저 유래라 신뢰 불가다.

1. **표면 폭 결정**: 단순 집계는 인터프리터의 제어흐름으로 충분해 보이지만, "Python을 실제로 설치·실행하고 파일을 다룬다"는 요구가 있으므로 샌드박스가 정답이다. 고정 스키마 API만 호출하는 게 아니라 동적 코드를 실행하므로 인터프리터만으로는 부족하다 [src: give-your-ai-agent-its-own-computer]. 단, 1만 행 중 이상치만 모델 컨텍스트로 들여보내는 선별 로직은 인터프리터/PTC로 얹어 토큰을 아낀다 [src: give-your-agents-an-interpreter].

2. **격리 경계 결정**: CSV·스크립트가 신뢰 불가이고 공급망/커널 리스크가 실재하므로 컨테이너가 아니라 microVM로 격리한다 [src: langsmith-sandboxes-generally-available].

3. **연결 패턴 결정**: 대시보드 백엔드는 자주 바뀌고(빠른 반복), 매장 DB/외부 API 키를 샌드박스 밖에 두어야 하며, 여러 매장 분석을 병렬로 돌리고 싶다 → **Pattern 2 (Sandbox as Tool)**. 에이전트 상태(대화·추론)는 서버에 남고 실행만 격리되며, 샌드박스 장애가 에이전트 상태를 잃지 않는다 [src: the-two-patterns-by-which-agents-connect-sandboxes].

4. **운영 프리미티브 매핑**: 리포트 미리보기는 인증된 Service URL로 공유(포트 포워딩 불필요), 외부 API 호출은 auth proxy로 키를 네트워크 레이어에서 주입해 런타임이 시크릿을 만지지 않게, 동일 레포·deps가 깔린 blueprint로 콜드스타트 제거, 잘못된 분석 경로는 스냅샷/포크로 복원 [src: give-your-ai-agent-its-own-computer]. 샌드박스는 creator-private 기본값이라 만든 사람과 워크스페이스 admin만 접근한다 [src: langsmith-sandboxes-generally-available].

5. **결과**: "말하는" 검색 에이전트였다면 샌드박스가 과했겠지만, 코드를 실행해 검증하고 아티팩트를 내보내는 이 워크로드는 정확히 샌드박스가 필요한 자리다 [src: give-your-ai-agent-its-own-computer]. 보고된 사례로 monday.com의 Sidekick이 보안 환경에서 코드를 작성·실행해 데이터 분석·멀티미디어 생성 워크플로를 돌리는 것이 같은 형태다 [src: langsmith-sandboxes-generally-available].

## 근거 (Sources)
- [src: give-your-ai-agent-its-own-computer]
- [src: give-your-agents-an-interpreter]
- [src: langsmith-sandboxes-generally-available]
- [src: the-two-patterns-by-which-agents-connect-sandboxes]
