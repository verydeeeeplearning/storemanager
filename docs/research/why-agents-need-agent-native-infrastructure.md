# 왜 에이전트에게는 새로운 인프라가 필요한가

**— Cloud-native를 넘어, Agent-native Managed 인프라의 등장 —**

> **부제** · 같은 모델을 써도 인프라 설계에 따라 결과가 달라진다. AWS Deep Insight의 "로컬→프로덕션" 여정과 LangChain의 인프라 스택으로 읽는, 에이전트 시대의 새 인프라 카테고리.
>
> **작성 기준일** 2026-06-27 · **형식** 학습용 long-form(.docx 변환 전제) · **1차 사례** AWS Deep Insight(Part 3, 2026-04-22) · **근거 코퍼스** LangChain 2026 블로그 107편
>
> 본 문서는 Word/PDF 변환을 전제로 제목 위계(`#`/`##`/`###`)·표·코드펜스를 일관되게 사용한다. 본문 인용은 `[src: slug]`(LangChain 블로그) 와 `[AWS Deep Insight]`(러닝 케이스) 두 가지다. 출처 규약은 **부록 D** 참조.

---

## 이 문서가 답하는 네 가지 질문

| # | 질문 | 다루는 곳 |
|---|---|---|
| 1 | 일반 **cloud-native** 인프라와 **agent-native** 인프라는 무엇이 다른가? | §1 워크로드 차이, §2 primitive별 정밀 비교 |
| 2 | agent-native 인프라에는 어떤 **기술적 고민**이 있는가? 왜 *develop→production 속도*가 경쟁력인가? | §3 (3.1~3.11, 해자) |
| 3 | **같은 서비스**를 두 방식으로 지으면 무엇이 갈리는가? (실측 비교) | §4 |
| 4 | **LangChain**이 제공하는 인프라 서비스는 무엇인가? | §5 제품 지도 |
| — | 대안·반대사례·용어·출처 | 부록 A~D |

---

## TL;DR — 한 장 요약

- **에이전트 = 모델 + 하네스(Harness).** 모델은 텍스트를 입출력할 뿐, durable state·코드 실행·실시간 지식·환경 셋업을 *out-of-the-box로 못 한다.* 이 넷은 전부 인프라(하네스) 레벨 기능이다. `[src: the-anatomy-of-an-agent-harness]`
- **에이전트 워크로드는 cloud-native의 12-factor 전제를 거의 모든 항목에서 위반한다.** 비결정성·분~시간 단위 장기실행·신뢰 불가 코드 실행·중단/재개 상태성·무기한 HITL 대기·멀티테넌트 세션 격리 — stateless·요청-응답·scale-to-zero 가정과 정면충돌한다.
- **"기능이 단순"해도 인프라는 방대하다.** AWS Deep Insight는 *CSV→DOCX 리포트*라는 한 줄짜리 기능인데, 동시 사용자 **둘**에서 깨졌고(추론·실행 자원경합), 프로덕션화에 추론/실행 분리·microVM 격리·외부 상태·VPC 다층방어가 필요했다. `[AWS Deep Insight]`
- **에이전트는 "연산"이 아니라 "대기와 추론"이다.** 실측 22.5분 세션에서 순수 코드 실행은 19.8초 — **LLM 추론이 코드 실행의 61배**. 그래서 요청-응답·프로세스 점유 과금 모델이 비용·자원 양쪽에서 어긋난다. `[AWS Deep Insight]`
- **같은 단어, 다른 의미.** "큐·스토리지·검색·재시도·로드밸런서·배포"가 두 세계에서 서로 다른 것을 가리킨다(§2). cloud-native primitive 위에 "설정"으로 얹을 수 없고, 별도의 런타임 계약이 필요하다.
- **선택은 '능력'이 아니라 '떠안는 양'이다.** cloud-native로도 된다(AWS가 증명). 다만 ALB sticky session·세션 매니저·S3 폴링 HITL·VPC 다층방어·O(N²) 체크포인트까지 전부 *내 인프라로 소유*하게 된다. agent-native managed는 이를 *런타임 안으로 흡수*한다.
- **모델은 상품화돼도 인프라 소유는 해자로 남는다.** "모델 중립성 > 클라우드 중립성" — labs는 매 분기 leapfrog하고 lock-in은 token이 아니라 harness·memory에 걸린다. `[src: model-neutrality]`
- **develop→production 속도가 새 경쟁축이다.** 코딩 에이전트가 구현 비용을 0에 수렴시키자 병목은 "프로덕션까지의 마찰"로 이동했다. `langgraph deploy`/`deepagents deploy` 단일 명령이 cloud-native에서 수 주 걸리는 플랫폼 작업을 번들한다.
- **다만 만능은 아니다.** 단발 stateless 호출·저빈도 배치·규제상 self-host·비용 역전 구간에서는 agent-native managed가 과할 수 있다(부록 B).

---

## 러닝 케이스 데이터시트 — AWS Deep Insight (이후 섹션 공통 참조)

> 이 박스가 케이스 수치의 **정본**이다. 이후 섹션은 이 숫자를 짧게 참조한다.

| 항목 | 내용 |
|---|---|
| 무엇 | 사용자가 **CSV + 분석 질문** 업로드 → 멀티에이전트가 코드 실행 → 최종 **DOCX 리포트** 생성 |
| 로컬 버전 | 코드 실행 `subprocess.run()` 한 줄, 단일 **EC2** self-hosted. 단일 요청 성공, **동시 요청 시 추론·실행 자원경합으로 줄줄이 실패** |
| Decision 1 | 추론(**AgentCore Runtime**) ↔ 실행(**AWS Fargate**, 시간제한 없음·Dockerfile 자유도) 분리, 사이에 **ALB**(분배·Health Check·**Sticky session**), `write_and_execute_tool`=Base64 파일쓰기+`subprocess`+timeout 2단계 |
| Decision 2 | **S3**를 세션별 prefix로 격리 → ① 결과물 아카이브 ② Context 외부화(외부 메모리) ③ HITL 사이드채널(3초 polling·최대 5분·`plan_review_keepalive`) |
| Decision 3 | 전 워크로드 **Private Subnet** + **VPC Endpoint** + **Security Group** + **IAM 최소권한** 다층 방어. 전략 = "인젝션 차단"이 아니라 "성공해도 **blast radius 제한**" |
| AgentCore 선택 이유 | ① **microVM 세션 격리**(커널 수준, 종료 시 메모리 초기화) ② **장기 실행**(세션당 최대 8h) ③ **Active-CPU 과금**(I/O 대기가 실행시간 30~70% → 대기 중 CPU 0, 0까지 scale-down) ④ VPC+PrivateLink |
| 실측 세션 | **22.5분**, 830건·14일치 매출, **79회** Fargate 실행, **순수 코드 실행 합계 19.8초 → 추론이 실행의 61배** |
| 자가 복구 | Validator 2회 실패(#40,#42) → #46 자가 복구. 비결: 별도 retry/classifier 없이 **stderr를 tool result 문자열로 그대로 LLM에 반환**("실패를 숨기지 않음") |
| 토큰 회계 | input 806K / output 91K / **cache read 412K(90% 할인)** / cache write 52K |
| 운영 디테일 | 에이전트별 모델 ID를 `.env` 수정+재배포로 교체 = **"재빌드 없는 운영 루프"** |
| 세 교훈 | ① 추론과 코드 실행을 분리하라 ② 신뢰성은 분산 시스템의 **연결점**(sticky ALB·Health Check·S3 외부 상태)에서 만들어진다 ③ "개발의 단순함 vs 프로덕션 요구"는 양립 불가 — dev/prod 두 버전 분리 |

> **⚠️ 중요한 사실(이후 §4·§6 논지에 쓰임).** AWS가 추론 실행에 쓴 **AgentCore Runtime은 그 자체가 *agent-native managed* 제품**이다(microVM 세션 격리·8h 장기 세션·Active-CPU 과금은 범용 cloud-native 프리미티브가 아니다). 즉 *AWS조차 순수 cloud-native만으로는 짓지 못하고 agent-native managed primitive에 손을 뻗었다.* 이 사실은 "agent-native 인프라"라는 카테고리를 **부정**하는 게 아니라 **정당화**하는 더 강한 증거다.

---

## 문서 지도 (목차)

- **§0 들어가며** — 기능은 단순한데, 인프라는 왜 이렇게 어려운가
- **§1 에이전트 워크로드는 질적으로 다르다** — 새 인프라가 필요한 근본 이유 (6가지 차이)
- **§2 Cloud-native vs Agent-native** — primitive별 정밀 비교 + "같은 이름, 다른 의미"
- **§3 기술적 고민들** — durable execution·subagent·streaming·HITL·sandbox·memory·fault tolerance·authz·observability·**retrieval**, 그리고 *develop→production 속도라는 해자*
- **§4 같은 서비스를 두 방식으로** — 실측 비교 분석(컴포넌트 인벤토리·비용·실패모드·HITL·person-week)
- **§5 LangChain의 Agent-native 인프라 스택** — 6레이어 제품 지도 + 사업모델 서사
- **§6 결론** — 왜 이 카테고리는 구조적 필연인가
- **부록 A** 대안 지형 · **부록 B** 쓰지 말아야 할 때 · **부록 C** 용어집 · **부록 D** 출처·인용 규약

## 0. 들어가며 — "기능은 단순한데, 인프라는 왜 이렇게 어려운가"

### 한 줄로 설명되는 기능, 한 분기를 잡아먹는 인프라

AI 에이전트를 처음 만들어 본 사람은 거의 같은 경험을 한다. 데모는 30분이면 돌아간다. 모델에 프롬프트를 주고, 도구 몇 개를 붙이고, `while` 루프로 감싸면 "동작하는 에이전트"가 나온다. 그런데 이걸 실제 사용자에게 내보내려는 순간, 기능 명세 한 줄이 인프라 백로그 수십 줄로 폭발한다. 2024년 하반기부터 2026년 상반기까지, 수많은 팀이 PoC를 프로덕션으로 옮기며 공통적으로 부딪힌 벽이 바로 이것이다. "Building a useful agent is getting easier. Running them in production is still hard." [src: introducing-managed-deep-agents]

이 문서는 그 간극 — **에이전트를 만드는 일과 운영하는 일 사이의 비대칭** — 이 왜 생기는지, 그리고 그 간극을 메우려 등장한 *agent-native managed 인프라*가 기존 cloud-native 인프라와 무엇이 다른지를 다룬다. 추상적으로 시작하지 않기 위해, 문서 전체를 관통하는 러닝 케이스로 **AWS Deep Insight**를 쓴다.

### 러닝 케이스: "CSV → DOCX 리포트"라는 단순한 기능

AWS Deep Insight의 기능은 한 문장으로 끝난다. *사용자가 CSV 파일과 분석 질문을 올리면, Multi-Agent가 데이터를 분석해 최종 DOCX 리포트를 만들어 준다.* [AWS Deep Insight] 입력도 출력도 명확하고, 비즈니스 로직도 복잡하지 않다. 기획서로 보면 주니어 개발자가 며칠이면 만들 법한 기능이다.

로컬 개발도 실제로 그렇게 끝났다. 코드 실행은 `subprocess.run()` 한 줄, 배포는 EC2 한 대(self-hosted)였다. 단일 요청은 깔끔하게 성공했다. 문제는 **동시 요청**에서 터졌다. 두 사용자가 같이 들어오자, "에이전트의 추론(LLM 호출)과 코드 실행이 같은 Runtime에서 자원을 다투어" 한 건만 성공하고 나머지가 줄줄이 실패했다. [AWS Deep Insight] 이 단 하나의 장애가, 단순한 기능을 방대한 인프라 설계로 끌고 들어가는 출발점이 된다.

여기서 핵심을 짚자. 이것은 트래픽이 많아서 생긴 문제가 아니다. 동시 사용자 **둘**에서 깨졌다. 원인은 부하가 아니라 **에이전트라는 워크로드의 구조** 자체에 있었다. 추론과 실행이라는 성질이 전혀 다른 두 부하가 한 프로세스 안에서 뒤섞여 있었던 것이다.

### 단순한 기능이 불러온 인프라 결정들

Deep Insight 팀이 프로덕션으로 가며 내린 결정을 보면, "CSV→DOCX"라는 명세에서는 상상하기 어려운 항목들이 등장한다.

| 결정 | 무엇을 했나 | 왜 cloud-native 기본기로 안 됐나 |
|---|---|---|
| **추론·실행 분리** | 추론은 AgentCore Runtime, 코드 실행은 AWS Fargate(시간제한 없음 + Dockerfile로 한글폰트·pandoc 빌드). 사이에 ALB로 요청 분배·Health Check·Sticky session | 단일 EC2의 `subprocess.run()`은 추론과 실행이 CPU를 다툰다. 실행 환경(pandoc 등)과 추론의 수명·자원 요건이 다르다 [src: the-two-patterns-by-which-agents-connect-sandboxes] |
| **microVM 세션 격리** | 세션마다 커널 수준 격리, 세션 종료 시 메모리 초기화 | 표준 컨테이너는 호스트 커널을 공유하는 namespace/cgroup이라, 에이전트가 *생성한* 신뢰 불가 코드에는 위협모델이 부족하다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |
| **장기 실행** | 세션당 최대 8시간, 상태 유지 멀티턴 | 서버리스(Lambda/Cloud Run)는 stateless·시간제한이라 분~시간 단위 루프와 근본 충돌 [src: runtime-behind-production-deep-agents] |
| **Active-CPU 과금** | LLM·도구 I/O 대기가 실행시간의 30~70%. 대기 중 CPU 과금 0, 0까지 scale-down/auto scale-up | 컨테이너를 통째로 켜 두면 추론이 외부 응답을 기다리는 내내 과금된다 [src: the-two-patterns-by-which-agents-connect-sandboxes] |
| **완전한 네트워크 격리** | 모든 워크로드 Private Subnet(IGW 없음) + VPC Endpoint + Security Group + IAM 최소권한 | 전략이 "인젝션을 막는다"가 아니라 "성공해도 blast radius 제한". 프롬프트 인젝션 평균 성공률이 84.30%이기 때문 [AWS Deep Insight] |
| **S3 중간 저장소** | 세션별 prefix 격리. (a) 결과물 아카이브 (b) Context 외부화=에이전트 외부 메모리(Note-taking) (c) HITL 사이드채널 | 스트리밍-only Runtime은 입력 수신이 안 돼, 사람 승인을 받으려고 S3 polling(3초 간격, 최대 5분 PLAN_FEEDBACK_TIMEOUT)과 keepalive 이벤트로 SSE idle timeout을 우회해야 했다 |

마지막 항목이 특히 시사적이다. 사람이 계획을 검토(Human-in-the-loop)하도록 만들려는데, 스트리밍 전용 런타임은 도중에 입력을 받지 못한다. 그래서 팀은 S3를 폴링하는 사이드채널과 idle timeout 방지용 `plan_review_keepalive` 이벤트라는, 사실상 *작은 durable 메시지 큐*를 손으로 다시 발명했다. 핵심 이점은 컴포넌트 간 느슨한 결합이지만, 뒤에서 보겠지만 이 패턴은 agent-native 런타임이 `interrupt()`/`Command(resume=...)`로 1급 제공하는 기능이다 — checkpoint에 상태를 저장하고 무기한 멈췄다가 정확히 그 지점에서 재개하는 능력. [src: runtime-behind-production-deep-agents]

### 실측이 말해 주는 것: 에이전트는 "연산"이 아니다

Deep Insight의 한 실측 세션은 이 워크로드의 정체를 숫자로 보여준다. [AWS Deep Insight]

- 총 소요: **22.5분** (830건, 14일치 매출 분석)
- Fargate 코드 실행: **79회**, 순수 실행시간 합계 **19.8초**
- 즉, **LLM 추론 시간이 코드 실행의 61배**
- Validator가 2회 실패(#40, #42) 후 #46에서 자가 복구 — 별도 retry/classifier 없이, `stderr`를 tool result 문자열로 LLM에 그대로 돌려주자 모델이 스스로 고쳤다(하네스가 실패를 "숨기지 않음")
- 토큰: input 806K / output 91K / **cache read 412K**(90% 할인) / cache write 52K

이 한 세션이 cloud-native의 운영 가정 여러 개를 동시에 깬다. 첫째, 작업의 본질은 "연산"이 아니라 **대기와 추론**이다 — 그래서 워커/커넥션을 점유하는 요청-응답 모델이 비용·자원 양쪽에서 맞지 않는다. 둘째, 단일 run이 `POST /api/checkout 200 OK 342ms`처럼 요약되지 않는다. 22.5분짜리, 79번의 도구 호출이 얽힌 trajectory를 status code로 "잘 됐는지" 판정할 수 없다. [src: production-monitoring] 셋째, 실패 복구가 코드 분기가 아니라 **모델의 추론**에서 일어난다 — 그래서 stack trace가 아니라 trace(추론 맥락)가 디버깅의 1급 자산이 된다. [src: agent-observability-powers-agent-evaluation]

### 왜 이런 일이 구조적으로 벌어지는가

근본 원인은 에이전트의 정의에 있다. **에이전트 = 모델 + 하네스(Harness)**, 그리고 "모델이 아닌 모든 것이 하네스다." [src: the-anatomy-of-an-agent-harness] 모델은 (대개) 텍스트를 입력받아 텍스트를 출력할 뿐이고, out-of-the-box로 다음 네 가지를 *못* 한다.

1. 상호작용 간 **durable state** 유지
2. **코드 실행**
3. **실시간 지식** 접근
4. **환경 셋업**과 패키지 설치

이 넷은 전부 "harness level features", 즉 **인프라 레벨 기능**으로 규정된다. [src: the-anatomy-of-an-agent-harness] Deep Insight가 EC2 한 대에서 출발해 AgentCore Runtime + Fargate + S3 + VPC로 분화한 것은, 정확히 이 네 가지를 프로덕션 품질로 떠받치려는 과정이었다. 추론과 실행을 분리한 것(②), 8시간 세션과 멀티턴 상태(①), VPC 격리 속에서의 도구·환경 구성(③④) — 명세에 없던 모든 항목이 여기서 파생된다.

cloud-native 스택에 이 빈칸이 있는 이유도 같은 틀로 설명된다. 12-factor 앱은 stateless·무공유를 미덕으로 삼는다. 그런데 에이전트 런타임의 요구 — 무기한 정지·재개, cross-thread memory, 모델 결정 trace, 동시 입력 조정 — 는 바로 그 stateless 가정을 *깨는* 항목들이다. [src: runtime-behind-production-deep-agents] SQS+Lambda+Redis+K8s HPA를 아무리 잘 조합해도, "매 LLM 호출 경계에서 상태·실행·지식을 토큰으로 직조했다 회수하는" 메커니즘은 그 위에 얹는 것으로 채워지지 않는다. 운영 레이어를 직접 소유하려는 팀은 결국 "runtime infrastructure, file storage, tool configuration, sandbox execution, thread state, tracing, feedback loop를 에이전트 자체와 *나란히* 유지보수하게" 되고, 이 부담은 "에이전트가 사용자에게 닿기도 전에" 과도하게 커진다. [src: introducing-managed-deep-agents] Deep Insight 팀이 한 기능을 위해 분리 결정·sticky ALB·S3 사이드채널·VPC 다층 방어를 손수 배선한 것이 바로 이 "운영 역전"의 교과서적 사례다.

그리고 이 전환은 빠르다. 소프트웨어 구축 방식은 약 20년마다 바뀌는데(on-prem→cloud가 직전), 에이전트로의 전환은 "몇 년이 아니라 몇 달 단위"로 진행된다. [src: model-neutrality] 인프라 선택을 미루면 lock-in·예측 불가 가격·실패한 마이그레이션의 청구서가 cloud 때보다 한 자릿수 빠르게 복리로 쌓인다.

### Deep Insight가 스스로 정리한 교훈

이 케이스의 결론은 셋이다. [AWS Deep Insight]

1. **추론과 코드 실행을 분리하라.** 성질이 다른 두 부하를 한 런타임에 두면 동시성에서 깨진다.
2. **신뢰성은 분산 시스템의 연결점에서 만들어진다.** sticky ALB, Health Check 게이트, S3 외부 상태 — 안정성은 컴포넌트가 아니라 그 *사이*에 산다.
3. **"개발의 단순함"과 "프로덕션 요구"는 양립 불가하며, 둘은 다른 목표다.** 그래서 dev/prod 두 버전을 명확히 분리한다.

여기에 한 가지 운영 디테일이 따라온다. 환경변수 외부화를 통한 **"재빌드 없는 운영 루프"** — 에이전트별 모델 ID를 `.env` 수정과 재배포만으로 바꾸고, 코드는 손대지 않는다. [AWS Deep Insight] 이는 모델이 매 분기 leapfrog하는 시대에 모델 교체를 1급 운영 동작으로 다루려는 시도이며, 뒤 섹션에서 다룰 *모델 중립성(model neutrality)* 논의의 작은 예고편이다.

### 이 문서가 답할 네 가지 질문

Deep Insight의 여정은 더 큰 질문들로 자연스럽게 이어진다. 이 문서는 다음 순서로 답한다.

1. **cloud-native vs agent-native는 무엇이 다른가** — stateless 요청-응답을 전제한 인프라와, 모델 추론을 매 스텝 감싸는 실행 계층의 차이.
2. **agent-native의 기술적 고민은 무엇인가** — durable execution과 checkpoint(O(N²) 저장 폭발과 그 해법까지), microVM 샌드박스, HITL interrupt/resume, agent streaming, 멀티테넌시·인가, 관측성·평가 같은 새 primitive들.
3. **같은 이름의 서비스라도 무엇이 다른가** — "큐", "스토리지", "검색", "재시도"가 cloud-native와 agent-native에서 어떻게 갈라지는지 같은 축으로 비교.
4. **LangChain이 내놓은 인프라 서비스는 무엇인가** — 위 고민들에 대응하는 구체적 제품 계층.

구체적 제품 카탈로그는 뒤 섹션의 몫이다. 여기서는 한 가지만 확실히 해 두자. **Deep Insight의 기능은 정말로 단순했다.** 인프라가 어려웠던 것은 기능이 복잡해서가 아니라, "모델을 둘러싸고 유용한 일을 하게 만드는 기계(machinery)" — 즉 하네스와 그 아래 런타임 — 가 cloud-native가 채운 적 없는 새로운 종류의 인프라이기 때문이다. [src: the-anatomy-of-an-agent-harness]

## 1. 에이전트 워크로드는 질적으로 다르다 — 새 인프라가 필요한 근본 이유

지난 15년간 우리가 배운 프로덕션 인프라의 상식은 한 문장으로 압축된다: **무상태(stateless)·요청-응답(request/response)·12-factor**. 요청이 들어오면 워커가 받아 밀리초 안에 응답을 돌려주고 풀로 복귀한다. 상태는 앱 밖(DB·Redis)으로 밀어내고, 컴퓨트는 stateless로 만들어 수평 확장하며, idle 시 scale-to-zero가 미덕이다. Kubernetes HPA·ALB·SQS·Lambda가 모두 이 가정 위에 서 있다.

문제는, **에이전트 워크로드가 이 가정을 거의 모든 항목에서 위반한다**는 것이다. LangChain의 표현을 빌리면 "유용한 에이전트를 *만드는* 건 점점 쉬워지지만 프로덕션에서 *운영*하는 건 여전히 어렵다 — 단일 모델 호출(`more than a model call`)이 아니라 durable execution·streaming·memory·files·tool access·human approval·sandboxes·tracing이라는 새 원시요소 묶음이 필요하기 때문" [src: introducing-managed-deep-agents]. 이 절에서는 에이전트 워크로드의 6가지 질적 차이가 cloud-native 가정과 정확히 어디서 충돌하는지를 본다.

이 차이가 추상이 아님을 보여주는 러닝 케이스가 **AWS Deep Insight**다. "사용자가 CSV와 분석 질문을 올리면 최종 DOCX 리포트를 생성"하는 Multi-Agent로, 기능 자체는 단순하다. 그런데 실측 단일 세션이 **22.5분** 걸렸고, 830건의 14일치 매출을 분석하며 Fargate에서 **79회** 코드를 실행했는데 *순수 코드 실행 시간 합계는 19.8초*였다 — 즉 **LLM 추론 시간이 코드 실행의 61배** [AWS Deep Insight]. "기능은 단순한데 프로덕션 인프라 고민은 방대하다"는 이 비대칭이 이 문서 전체의 논지다.

### 1.1 비결정성 — 같은 입력이 같은 실행경로를 보장하지 않는다

전통 SW는 결정적이다. `POST /api/checkout`은 정의된 코드 패스를 타고, 회귀 테스트로 행동을 고정하며, UI/폼/API가 입력을 구조화(bounded)해 80~90%의 코드 패스를 사전 커버한다. 에이전트는 정반대다. LLM은 생성 시 확률적 샘플링을 써서 "표현·맥락·지시 순서의 미세한 변화에 다르게 반응"하고, 같은 입력·같은 코드가 다른 출력을 낼 수 있다 [src: production-monitoring]. 입력 공간도 무한하다 — "환불해줘"라는 동일 의도가 `I want to return my order` / `order #12345 refund please`처럼 무수히 다르게 표현되어, "실제 사용자가 쓰기 전엔 에이전트가 어떻게 쓰일지 완전히 예측할 수 없다" [src: production-monitoring].

이것이 깨뜨리는 cloud-native 가정은 **"배포 전 테스트로 검증한다"**와 **"status code로 헬스를 판정한다"**이다. 에이전트는 `200 OK`이면서도 잘못된 작업을 10배 비용으로 성공할 수 있어, HTTP 상태코드 기반 SLO가 품질을 보증하지 못한다 [src: production-monitoring]. Datadog/New Relic식 4 golden signals(지연·트래픽·에러·포화)는 "가능한 코드 패스를 안다"는 전제 위에 설계됐는데, 에이전트는 그 전제 자체가 없다.

### 1.2 장기 실행 — 밀리초가 아니라 분·시간 단위 단일 세션

에이전트 루프(`prompt→reason→tool call→observe→repeat`)는 단일 run이 수십 번 모델을 호출하고 subagent를 spawn하며 human approval을 무기한 대기하므로 **"분 또는 시간(minutes or hours)"**에 걸친다 [src: runtime-behind-production-deep-agents]. AWS 케이스의 22.5분 세션이 정확히 이 그림이다 [AWS Deep Insight].

stateless 핸들러는 요청을 받아 즉시 반환하고 워커를 풀에 돌려주도록 설계됐다. 분 단위 루프를 그 위에 올리면 워커/커넥션을 점유한 채 로드밸런서·게이트웨이 **idle timeout**에 끊기거나, 도중 크래시 시 토큰과 tool 부작용을 날린 채 처음부터 재시작한다 [src: runtime-behind-production-deep-agents]. AWS가 추론(AgentCore Runtime, 세션당 최대 8시간)과 실행(Fargate, 시간제한 없음) 사이에 **ALB sticky session**을 둔 이유가 이것이다 — 세션 연속성을 LB 계층에서 강제로 붙들어야 했다 [AWS Deep Insight]. 그리고 추론이 LLM/도구 I/O 대기로 실행시간의 30~70%를 보내므로 AWS는 **Active-CPU 과금**(대기 중 CPU 과금 0, 0까지 scale-down)을 택했다 [AWS Deep Insight]. 전통 컨테이너의 "프로세스가 떠 있는 내내 과금"과 정반대 비용 모델이다.

### 1.3 자율적 외부 도구·코드 실행 — 신뢰할 수 없는 코드를 매 태스크 격리

에이전트의 기본 실행 전략은 미리 정의된 도구 호출이 아니라 **"bash + 코드 실행"**으로 모델에게 컴퓨터를 주는 것이다. 모델이 fixed tool set에 갇히지 않고 런타임에 코드로 자기 도구를 즉석 설계하기 때문이다 [src: the-anatomy-of-an-agent-harness]. AWS의 `write_and_execute_tool`이 Base64 파일쓰기 + `subprocess+timeout` 2단계로 이를 구현한다 [AWS Deep Insight].

cloud-native와의 충돌은 **신뢰경계**에 있다. "전통 컨테이너는 *알려진·검증된* 애플리케이션 코드를 돌리도록 설계됐지만, 에이전트가 생성한 코드는 *신뢰할 수 없고 예측 불가능*하다. 웹서버는 알려진 연산 집합을 다루지만, 에이전트는 악성 명령을 포함해 무엇이든 시도할 수 있다" [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. Docker 이미지 스캔·서명은 *사전에 존재하는 산출물*을 검증하는데, 런타임에 즉석 생성되는 코드에는 스캔 대상 자체가 없다. 그래서 각 sandbox를 Linux 네임스페이스가 아니라 **하드웨어 가상화된 microVM**으로 돌려 커널 수준 격리를 준다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] — AWS도 같은 이유로 AgentCore Runtime의 microVM 세션 격리(세션 종료 시 메모리 초기화)를 선택했다 [AWS Deep Insight]. K8s NetworkPolicy/Security Group은 L3/L4(IP·포트)이고 IAM은 API 호출 단위라, "컨테이너 안에서 *어떤 바이너리*가 *어떤 도메인*으로 나가는가"를 프로세스 단위로 통제하지 못한다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents].

여기서 AWS 케이스의 핵심 교훈이 나온다. 로컬에서는 `subprocess.run()` 한 줄·단일 EC2로 충분했고 단일 요청은 성공했다. 그러나 **동시 요청이 들어오자 "에이전트 추론과 코드 실행이 같은 Runtime에서 자원을 다퉈" 한 건만 성공하고 줄줄이 실패**했다 [AWS Deep Insight]. 이 자원 경합이 "추론과 실행을 분리하라"(Decision 1)는 결론의 출발점이었다.

### 1.4 상태성·durability — 중단·재개와 체크포인트

에이전트 루프 어디서 crash·deploy·transient failure가 터져도 그 앞의 작업을 지워선 안 된다 [src: runtime-behind-production-deep-agents]. LangGraph 런타임은 매 super-step을 persistence layer(기본 PostgreSQL)에 checkpoint하고 `thread_id`를 persistent cursor로 둬, 워커가 죽으면 lease가 release되고 다른 워커가 *최신 checkpoint부터* 이어받는다 [src: runtime-behind-production-deep-agents]. 무상태 컨테이너는 이 능력이 없어서, SQS+Lambda+별도 상태저장소를 직접 조립해도 보통 "run 단위 재실행"으로 퇴화한다.

더 중요한 건, 이 durability가 cloud-native에는 *없던 비용 곡선*을 만든다는 점이다. messages·files는 append-only accumulator라 매 step full snapshot을 쓰면 checkpoint N이 step 1~N 전체를 담아 **스토리지가 O(N²)로 폭발**한다 — 200턴 코딩 에이전트가 checkpointer에 5.3GB를 직렬화한다 [src: delta-channels-evolving-agent-runtime]. stateless 서비스는 매 step 누적 상태를 직렬화할 일이 없으므로 이 문제가 아예 발생하지 않는다. 그래서 LangGraph는 step당 diff만 저장하는 **Delta Channels**로 5.3GB를 129MB(약 41배)로 줄이는데, 이는 *런타임이 checkpoint 표현(채널 타입)을 소유*해야만 가능한 최적화다 [src: delta-channels-evolving-agent-runtime]. AWS 케이스도 같은 철학을 S3로 풀었다 — **세션별 prefix 격리** S3를 (a) Fargate 결과물 영속 아카이브, (b) Context 외부화(에이전트의 외부 메모리), (c) HITL 사이드채널의 3중 용도로 썼다 [AWS Deep Insight].

장애 처리 자체도 워크플로 엔진 안에 있어야 한다. 프로덕션에서 터지는 network failure·tool call error·LLM rate limit의 retries·timeouts·fallbacks 보일러플레이트는 비즈니스 로직보다 길고, LangGraph는 `RetryPolicy`·`TimeoutPolicy`·`error_handler`를 `add_node`에 직접 붙여 정책이 *보호 대상 로직 바로 옆에* 살게 한다 [src: fault-tolerance-in-langgraph]. cloud-native처럼 재시도를 서비스 메시·게이트웨이·호출부 래퍼에 흩으면, 노드(=모델/tool 호출) 단위로 backoff·예외 분류를 일관되게 합성할 수 없다. AWS 케이스는 더 미니멀한 방식으로 같은 원리를 보였다 — Validator가 2회 실패(#40,#42)한 뒤 별도 retry/classifier 없이 **stderr를 tool result 문자열로 그대로 LLM에 반환**하자 에이전트가 #46에서 자가 복구했다("하네스가 실패를 숨기지 않는다") [AWS Deep Insight].

### 1.5 HITL/interrupt — 무기한 정지 후 슬롯 반납

human approval을 기다리는 에이전트는 인간이 "30초 뒤"에 답할지 "3일 뒤"에 답할지 모른다. 그 창 동안 **워커 프로세스나 client connection을 묶어두는 것은 viable하지 않다** — 에이전트는 진짜로 멈춰 resource를 free하고 worker를 release한 뒤, 나중에 *정확히 그 지점에서* prior state intact 재개해야 한다 [src: runtime-behind-production-deep-agents]. LangGraph의 `interrupt()`는 checkpointer를 트리거해 full graph state를 `thread_id` 키로 durable storage에 쓰고 프로세스가 자원을 반납한 뒤 무기한 대기하며, `Command(resume=...)`가 분·시간·일 뒤 도착하면 멈춘 곳에서 재개된다 [src: runtime-behind-production-deep-agents].

stateless HTTP 요청을 수십 분 이상 열어두면 idle timeout에 끊긴다. 폴링/콜백으로 우회해도 "정확히 멈춘 지점에서 재개"를 직접 보장해야 하므로 사실상 durable execution 엔진을 재발명하게 된다. AWS 케이스가 이 한계를 생생히 드러낸다 — **스트리밍-only인 AgentCore Runtime은 입력 수신이 불가능**해서, HITL을 S3 polling(3초 간격, 최대 5분 `PLAN_FEEDBACK_TIMEOUT`)으로 우회하고 `plan_review_keepalive` 이벤트로 SSE idle timeout을 막아야 했다 [AWS Deep Insight]. interrupt/resume이 1급이 아닌 인프라 위에서 HITL을 얹으면 이런 사이드채널·keepalive 보일러플레이트가 필연적으로 생긴다.

### 1.6 멀티테넌트 세션 격리 — 데이터 격리·대리행위·운영자 접근

마지막으로, 여러 엔드유저의 장기 세션이 같은 런타임 위에서 동시에 돌기 때문에 격리가 **단일 미들웨어가 아니라 3개 분리된 primitive**(데이터 격리·대리행위·운영자 접근)로 풀려야 하고, 런타임이 *매 요청에* 강제해야 한다 [src: runtime-behind-production-deep-agents]. cross-tenant 누수는 thread·assistant·run·memory read 어느 핸들러 하나에 ownership 필터를 빠뜨리면 발생한다. AWS는 이를 인프라 토폴로지로 풀었다 — VPC 모드 + PrivateLink로 모든 워크로드를 Private Subnet(IGW 라우팅 없음)에 두고 VPC Endpoint(AWS 백본만 경유)·Security Group·IAM 최소권한으로 다층 방어(Defense in Depth)를 깔았다. 전략은 "인젝션을 막는다"가 아니라 "성공해도 blast radius를 제한"이며, 그 근거로 **프롬프트 인젝션 평균 성공률 84.30%**를 인용한다 [AWS Deep Insight].

그리고 이 격리를 *에이전트마다 별도 인프라*로 풀면 cloud-native 안티패턴이 발생한다. multi-turn memory·HITL·fault-tolerant 실행을 위한 고volume checkpoint write마다 전용 Postgres가 필요해, "50개 프로덕션 배포면 인프라가 선형 증가"한다 [src: announcing-the-langchain-mongodb-partnership-the-ai-agent-stack-that-runs-on-the-database-you-already-trust]. agent-native checkpointer는 이를 고정비용으로 붕괴시켜 "N databases become 2"로 만든다.

### 1.7 한눈에 보는 대비

| 차원 | cloud-native 가정 (12-factor) | 에이전트 워크로드의 현실 | 충돌 지점 |
|---|---|---|---|
| **실행 경로** | 결정적, 사전 enumeration 가능, 테스트로 고정 | 비결정적, 무한 입력, `200 OK`로 품질 판정 불가 [src: production-monitoring] | "배포 전 테스트 검증"·status-code SLO 붕괴 |
| **수명** | 밀리초 요청, 워커 즉시 반납, scale-to-zero | 분~시간 단일 세션, 수십 모델 호출 [src: runtime-behind-production-deep-agents] | LB/게이트웨이 idle timeout, 워커 점유 |
| **코드 실행** | 알려진·검증된 이미지, 스캔·서명 | 런타임 생성 untrusted 코드, 매 태스크 격리 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] | 네임스페이스 격리 부족 → microVM 필요 |
| **상태** | stateless, 상태는 외부 DB로 | step별 checkpoint, append-only로 O(N²) 폭발 [src: delta-channels-evolving-agent-runtime] | 재개·time-travel을 직접 재발명 |
| **HITL** | 동기 응답, 정적 단계 경계만 정지 | 무기한 정지+자원 반납, 임의 지점 재개 [src: runtime-behind-production-deep-agents] | 커넥션 점유, keepalive 사이드채널 |
| **멀티테넌시** | 워크로드(서비스 계정) 단위 정적 신원 | 데이터 격리·on-behalf-of 대리·운영자 RBAC 3중 [src: runtime-behind-production-deep-agents] | 배포당 전용 DB → 선형 비용 |

요약하면, AWS Deep Insight의 세 가지 교훈 — **(1) 추론과 코드 실행을 분리하라, (2) 신뢰성은 분산 시스템의 연결점(sticky ALB·Health Check·S3 외부 상태)에서 만들어진다, (3) "개발의 단순함과 프로덕션 요구는 양립 불가, 둘은 다른 목표"** [AWS Deep Insight] — 은 위 6가지 질적 차이를 한 팀이 stateless EC2 위에서 처음부터 다시 발견한 기록이다. 이 차이들이 *우연한 운영 디테일*이 아니라 워크로드의 본질이기 때문에, 이를 매번 손으로 조립하지 않으려면 별도의 **agent-native managed 인프라**가 필요하다. 다음 섹션에서는 이 6가지 차이가 어떤 구체적 primitive(durable execution·checkpoint·sandbox·interrupt·streaming·tracing)로 매핑되는지를 정밀하게 비교한다.

## 2. Cloud-native 인프라 vs Agent-native 인프라 — primitive별 정밀 비교

클라우드 네이티브 엔지니어가 에이전트 인프라를 처음 볼 때 겪는 가장 큰 함정은 **"이미 다 있는 것들이네"** 라는 착각이다. 큐, 스토리지, 로드밸런서, 재시도, 미들웨어 — 단어가 전부 익숙하다. 문제는 이름이 같다는 사실이 *의미가 같다*는 보장을 전혀 주지 않는다는 점이다. cloud-native primitive는 **stateless 요청-응답**을 전제로 십수 년에 걸쳐 최적화됐다. 요청은 밀리초 단위로 끝나고, 워커는 상태를 들고 있지 않으며, 실패하면 그냥 재배달하면 된다. 반면 agent-native primitive는 **durable, long-running, 중단 가능한(interruptible) 루프**를 전제로 한다. 한 번의 run이 수십 번의 모델 호출과 subagent 분기를 거쳐 수 분에서 수 시간까지 이어지고, 사람의 승인을 기다리며 무기한 잠들 수도 있다 [src: runtime-behind-production-deep-agents]. 전제가 다르면 같은 단어라도 책임지는 불변식(invariant)이 갈라진다. 이 챕터는 그 갈라짐을 primitive 단위로 해부한다.

핵심 관찰 하나를 먼저 못박자. AWS의 멀티에이전트 사례(CSV+질문 → DOCX 생성)에서 팀은 추론을 `subprocess.run()`으로 단일 EC2에 욱여넣었다가 동시 요청 시 추론·실행 자원경합으로 무너졌고, 결국 **추론을 AgentCore Runtime**(microVM 세션격리·세션당 8시간·Active-CPU 과금)으로 떼어냈다 [AWS Deep Insight]. 여기서 결정적인 사실은 AgentCore Runtime 자체가 범용 cloud-native가 아니라 **AWS가 별도로 만든 agent-native managed 제품**이라는 것이다. microVM 세션격리·8시간 세션·Active-CPU 과금은 Lambda나 ECS의 기본형이 아니다. 즉, AWS조차 순수 cloud-native로는 에이전트를 못 받쳐서 agent-native managed primitive에 손을 뻗었다 — 이것이 "agent-native는 별도 카테고리"라는 주장의 가장 강한 외부 증거다.

### 2.1 마스터 변환표 (translation table)

각 행은 [agent-native primitive | 가장 가까운 cloud-native 대응물 | cloud-native로 흉내 내면 새는 지점(leak)]로 읽는다. "새는 지점"이란 cloud-native primitive를 그대로 가져다 쓸 때 *조용히 깨지는* 불변식을 뜻한다.

| Agent-native primitive | 가장 가까운 cloud-native 대응물 | cloud-native로 흉내 내면 새는 지점 (leak) |
|---|---|---|
| **Durable 장기 실행 루프** (managed task queue + 자동 checkpoint) [src: runtime-behind-production-deep-agents] | stateless 요청-응답 핸들러 (Lambda / ECS task) | 요청 핸들러는 ms 단위 완료를 전제 → 모델 호출·subagent·HITL 대기로 수 시간 점유하면 타임아웃·워커 고갈. 크래시 시 "마지막 완료 step부터 재개"가 없어 처음부터 재시작 [src: runtime-behind-production-deep-agents] |
| **상태 = checkpointer + `thread_id`** (super-step마다 영속 cursor) [src: runtime-behind-production-deep-agents] | 외부 캐시/DB(Redis·Postgres)에 세션 상태 수동 저장 | 직접 만들면 "어느 step까지 커밋됐나"의 원자성·재개 cursor 의미가 없다. 상태가 그래프 실행과 분리돼 부분 실패 시 정합성 보장 불가 |
| **Delta Channel 상태 직렬화** (step마다 diff만, K마다 full snapshot) [src: delta-channels-evolving-agent-runtime] | full snapshot을 매 step DB에 write | append-only `messages`/`files`는 매 step 전체 재직렬화 시 **O(N²)**. 200턴 코딩세션이 5.3GB까지 부풀고(출처 주장) write amplification·serialize 비용 폭증. Delta는 129MB·41× 절감(출처 주장) [src: delta-channels-evolving-agent-runtime] |
| **미들웨어 6-hook** (`before_agent`/`before_model`/`wrap_model_call`/`wrap_tool_call`/`after_model`/`after_agent`) [src: how-middleware-lets-you-customize-your-agent-harness] | HTTP 미들웨어 (요청 진입/응답 이탈 2지점) | HTTP 미들웨어는 요청 경계만 감싼다. 루프 *내부*의 모델 호출 직전 PII 마스킹·tool 출력 게이팅 지점이 없어, 정책이 "모델이 기억할 때만" 동작하는 best-effort로 전락 [src: runtime-behind-production-deep-agents] |
| **microVM-per-session 격리** (하드웨어 가상화·커널 레벨) [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] | 컨테이너 / Linux namespace 격리 | 컨테이너는 *알려진·검증된* 앱 코드를 위해 설계됐다. 에이전트 생성 코드는 untrusted·예측불가 → namespace 공유 커널은 탈출 표면이 넓다. microVM은 커널 레벨로 격리 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |
| **Auth Proxy 사이드카** (자격증명을 outbound 시 주입, 샌드박스에 시크릿 미투입) [src: runtime-behind-production-deep-agents] | env var / Secrets Manager로 컨테이너에 시크릿 주입 | 시크릿을 샌드박스 안에 두면 prompt injection으로 탈취된 에이전트가 그대로 exfiltrate. "샌드박스는 호스트를 지키지 샌드박스 내부를 지키지 않는다" — 시크릿이 코드/로그에 절대 안 들어가야 함 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |
| **Agent stream = channel × namespace** (typed event + projection + scoped subscription) [src: token-streams-to-agent-streams] | SSE / WebSocket 토큰 델타 스트림 | 단일 토큰 스트림은 "어느 step·어느 subagent가 낸 이벤트인가"를 못 싣는다. 트리형 에이전트 작업을 평탄화 → 프런트가 직접 파싱·재조립. subagent 하나만 구독·새로고침 후 재연결(replay 없이)이 불가 [src: token-streams-to-agent-streams] |
| **HITL = `interrupt()` / `Command(resume=...)`** (그래프 상태를 durable 저장 후 무기한 대기, 임의 JSON 재개값) [src: runtime-behind-production-deep-agents] | 콜백 URL + 외부 상태머신 (Step Functions 등) | 직접 만든 콜백 상태머신은 "정확히 멈춘 그 지점에서, 사람 응답을 그 호출의 반환값으로" 재개하는 의미를 손으로 봉합해야 한다. `interrupt()`는 코드 어디에나·조건문 안에·tool 함수 내부에 동적 배치 [src: runtime-behind-production-deep-agents] |
| **per-node RetryPolicy + error_handler** (transient만 선별, 소진 후 핸들러 atomic 전이) [src: fault-tolerance-in-langgraph] | LB / 서비스메시 재시도 (전체 요청 재배달) | 메시 재시도는 요청을 통째로 다시 보낸다 → side-effect 있는 step(좌석예약·결제)이 중복 실행. node 단위로 transient(5xx·ConnectionError)만 재시도하고 `ValueError`/`TypeError` 같은 버그는 안 재시도, 소진 시 SAGA 보상 경로로 atomic 전이 [src: fault-tolerance-in-langgraph] |
| **Active-CPU·세션 과금/오토스케일** (8h 세션, 대기 중 워커 슬롯 반납) [AWS Deep Insight] | RPS·CPU·프로세스 점유 기반 오토스케일 | RPS 기준 스케일러는 "수 시간 대기하는 run"을 비정상으로 본다. 추론이 실행의 **61배** 시간을 먹는(순수 실행 19.8s, 전체 22.5분; 출처 주장) 워크로드에서 프로세스 점유 과금은 대기 시간을 그대로 청구. HITL 대기 중엔 슬롯 반납이 필요 [AWS Deep Insight] |
| **Trace + online eval** (실행 트리 + LLM-as-judge) [src: production-monitoring] | metrics / logs / APM (latency·traffic·errors·saturation) | APM은 `POST /checkout 200 342ms`로 요약한다. 에이전트는 status code로 "잘 됐나"를 못 답한다 — 품질이 자연어 대화 *안에* 산다. 입력·출력 자체를 관측하고 trajectory를 평가해야 함 [src: production-monitoring] |
| **on-behalf-of 위임** (Agent Auth: 사용자 OAuth 토큰을 런타임에 부여) [src: runtime-behind-production-deep-agents] | 정적 service account / 단일 IAM role | 정적 SA는 "에이전트가 *그 사용자의* 캘린더·Slack·repo로 행동"하는 테넌트별 위임을 표현 못한다. 인증(@auth.authenticate)·인가(소유권 태깅+filter dict)·on-behalf 토큰·운영자 RBAC 3계층이 합성돼야 함 [src: runtime-behind-production-deep-agents] |

### 2.2 "같은 이름, 다른 의미" 표

사용자가 **똑같은 단어로 부르지만** cloud-native와 agent-native에서 가리키는 대상이 갈라지는 6개 용어다. 갈라지는 이유는 거의 항상 같다: 한쪽은 stateless 메시지를, 다른 쪽은 *재개 가능한 상태 cursor*를 다룬다.

| 용어 | Cloud-native 의미 | Agent-native 의미 |
|---|---|---|
| **큐 (queue)** | SQS — at-least-once 메시지 배달, 소비 후 폐기 | durable run lease + checkpoint cursor(`thread_id`) [src: runtime-behind-production-deep-agents] |
| **스토리지 (storage)** | S3 / 블록 볼륨 — 불투명 바이트 객체 | thread-scoped checkpoint(단기) + namespace store(장기·semantic) [src: runtime-behind-production-deep-agents] |
| **검색 (search)** | Elasticsearch 텍스트/키워드 인덱스 | trace tree 위 실행경로 탐색 + semantic memory 의미검색 [src: production-monitoring] |
| **재시도 (retry)** | LB/메시 at-least-once 재배달 (요청 통째) | transient만 선별하는 per-node 정책 + 소진 후 보상 [src: fault-tolerance-in-langgraph] |
| **로드밸런서 (load balancer)** | RPS 기준 stateless 분배 (+ sticky session) | run lease 할당 + 크래시 워커의 checkpoint 인수 + double-texting 동시성 제어 [src: runtime-behind-production-deep-agents] |
| **배포 (deploy)** | 컨테이너 이미지 교체, 커넥션 드레이닝 | run 진행 중 배포를 *살아남기*(mid-run survival), 설정 번들링 [src: runtime-behind-production-deep-agents] |

**큐.** SQS는 메시지를 한 번 이상 배달하고 ack 후 잊는다. 에이전트의 "큐"는 메시지가 아니라 *실행 중인 run의 점유권(lease)*이다. 워커가 죽으면 lease가 풀리고 다른 워커가 **최신 checkpoint부터** 같은 run을 이어받는다 [src: runtime-behind-production-deep-agents]. 메시지를 다시 던지는 게 아니라 상태 cursor를 넘겨받는다 — 의미가 근본적으로 다르다.

**스토리지.** S3는 바이트를 보관할 뿐 "어느 대화의 몇 번째 step"이라는 의미를 모른다. agent-native 스토리지는 단기(thread별 checkpoint)와 장기(namespace tuple로 조직된 store, embedding 기반 semantic search)로 갈리며, 둘 다 *재개·시간여행·테넌트 격리*의 1급 객체다 [src: runtime-behind-production-deep-agents].

**검색.** Elasticsearch는 텍스트를 토큰 인덱스로 찾는다. 에이전트 디버깅에서 "검색"은 자연어 prompt-response 쌍에 대한 semantic search이자, 수천 trace를 클러스터링해 실패 모드를 찾아내는 trace tree 탐색이다 [src: production-monitoring]. (특정 백엔드 제품명 — 예: SmithDB Vortex류 object-store 위 trace 엔진 — 은 본 근거 8편에 없으므로 구현 세부는 *업계 일반/공식 docs 확인 권장*으로 둔다.)

**재시도.** 메시는 요청 전체를 다시 보낸다. side-effect 있는 step에서 이건 중복 결제로 직결된다. agent-native 재시도는 node 단위로 **transient만**(5xx·ConnectionError) 가려내고 프로그래밍 버그(`ValueError` 등)는 재시도하지 않으며, 소진되면 보상(SAGA) 경로로 atomic 전이한다 [src: fault-tolerance-in-langgraph].

**로드밸런서.** ALB는 stateless 요청을 RPS로 흩뿌린다(AWS 사례에서도 추론/실행 사이 분배·HealthCheck·sticky session 용도) [AWS Deep Insight]. agent-native의 등가물은 "어느 워커가 어느 run의 lease를 들고 있나"의 할당과, 사용자가 작업 중 추가 메시지를 보낼 때의 double-texting 전략(enqueue/interrupt/rollback) 결정이다 [src: runtime-behind-production-deep-agents].

**배포.** cloud에서 배포는 이미지를 바꾸고 커넥션을 비우는 일이다. agent-native에서 배포의 1차 요구사항은 *진행 중 run이 배포를 넘어 살아남는 것* — durable execution이 있어야 mid-run 배포가 작업을 지우지 않는다 [src: runtime-behind-production-deep-agents].

### 2.3 마무리

표 전체가 한 방향을 가리킨다. agent-native primitive는 cloud-native 위에 **설정 값(config) 몇 개로 얹을 수 있는 것이 아니다.** 둘의 차이는 튜닝 파라미터가 아니라 *전제하는 실행 계약*에 있다 — stateless 요청 vs durable·재개 가능한 상태 cursor. checkpointer 없이 `thread_id`를, full-snapshot 위에 Delta Channel을, HTTP 미들웨어로 6-hook을, 컨테이너로 microVM을, env var로 Auth Proxy를 흉내 내려는 순간 위 "leak" 칸의 불변식이 조용히 깨진다. 그래서 AWS조차 범용 cloud-native가 아니라 AgentCore Runtime이라는 별도 agent-native managed primitive를 끌어왔다 [AWS Deep Insight]. 결론은 분명하다: 프로덕션 에이전트는 cloud-native 인프라를 *재해석한* 별도의 런타임 계약을 요구하며, 그 계약을 처음부터 새로 조립하지 않으려면 durable execution·checkpoint·middleware·sandbox·trace를 1급 primitive로 제공하는 런타임이 필요하다.

## 3. Agent-native 인프라가 풀어야 하는 기술적 고민들 (그리고 develop→production 속도라는 해자)

에이전트의 기능이 "단순"해도 프로덕션 인프라 고민은 방대하다. AWS Deep Insight 케이스가 그 전형이다 — CSV와 분석 질문을 받아 DOCX 리포트를 만드는 Multi-Agent는 개념상 한 줄로 요약되지만, 로컬에서 단일 EC2에 `subprocess.run()` 한 줄로 코드를 실행하던 버전을 프로덕션에 올리자 곧바로 무너졌다. 단일 요청은 성공했지만 동시 요청이 들어오자 "에이전트 추론과 코드 실행이 같은 Runtime에서 자원을 다퉈" 한 건만 성공하고 줄줄이 실패했다 [AWS Deep Insight]. 이 절은 그 무너짐을 메우는 데 필요한 agent-native 원시요소들을 하나씩 짚는다. 공통 주제는 하나다: 모델은 out-of-the-box로 durable state 유지·코드 실행·실시간 지식 접근·환경 셋업을 못 하므로 이 넷은 본질적으로 하네스(인프라) 레벨 기능이며, cloud-native 스택에는 이를 "매 LLM 호출 경계에서 토큰으로 직조하는" 메커니즘이 없다 [src: the-anatomy-of-an-agent-harness].

### 3.1 Durable execution & checkpointing — 토대

에이전트 실행 루프(prompt→reason→tool call→observe→repeat)는 밀리초에 반환되는 웹 요청과 시간 척도가 다르다. 단일 run이 분·시간에 걸쳐 수십 번 model call을 하거나 subagent를 spawn하거나 human approval을 무기한 대기한다 [src: runtime-behind-production-deep-agents]. 그래서 각 graph 실행의 super-step이 persistence layer(기본 PostgreSQL)에 checkpoint를 쓰고 `thread_id`가 run의 persistent cursor가 된다. 워커가 크래시하면 run의 lease가 release되고 다른 워커가 latest checkpoint부터 이어받는다 [src: runtime-behind-production-deep-agents]. cloud-native라면 SQS + Lambda + 별도 상태 저장소를 직접 조립하고 멱등성·부분상태 복원을 손수 짜야 하며, 보통 "run 단위 재실행"으로 퇴화한다.

문제는 매 step 전체 스냅샷이다. messages·files는 append-only accumulator라 checkpoint N이 step 1~N 전체를 담아 storage가 O(N²)로 폭발한다 — 200턴 코딩 에이전트가 checkpointer에 5.3GB를 직렬화한다 [src: delta-channels-evolving-agent-runtime]. **Delta Channels**(LangGraph 1.2, deepagents v0.6 기본 활성)는 step당 diff만 쓰고 `snapshot_frequency=K`(기본 50)마다 full snapshot을 써서 5.3GB → 129MB(약 41×)로 줄인다. 복구는 nearest snapshot까지 최대 K step만 walk back하면 되어 resume latency가 평평하다 [src: delta-channels-evolving-agent-runtime]. 단 reducer가 batching-invariance(`reducer(reducer(s,[w1,w2]),[w3,w4]) == reducer(s,[w1,w2,w3,w4])`)를 만족해야 하며, 위반하면 snapshot 경계를 넘는 세션에서만 상태가 조용히 발산한다 [src: delta-channels-evolving-agent-runtime]. 이런 정합성 불변식을 런타임 차원에서 강제하는 채널 추상화 자체가 agent runtime이 제공하는 새 인프라 계약이다. Deep Insight는 이 문제를 다르게 풀었다 — checkpoint를 키우는 대신 Context를 S3로 외부화(Note-taking)해 에이전트 외부 메모리로 삼았다 [AWS Deep Insight].

### 3.2 장기 실행 & background subagents

inline subagent는 tool calling 시맨틱 때문에 supervisor를 deadlock에 빠뜨린다. subagent가 한 시간 걸리면 tool call이 answer될 때까지 supervisor는 다른 것을 reason할 수 없다('fire and hope for the best') [src: running-subagents-in-the-background]. **Async Subagents**는 블로킹 호출을 task-queue형 도구 집합(`start_async_task`·`check_async_task`·`update_async_task`·`cancel_async_task`·`list_async_tasks`)으로 바꿔 'fire-and-forget'이 아닌 **'fire-and-steer'**를 가능케 한다. subagent가 stateful하게 자기 thread를 유지하므로 supervisor가 mid-task에 course-correct하거나 취소한다 [src: running-subagents-in-the-background]. Agent Protocol(threads+runs) 위에 서 있어 경량 오케스트레이터가 서로 다른 하드웨어·모델의 전문 에이전트에 위임하는 이종 배포까지 수백~수천 규모로 확장된다 [src: deep-agents-v0-5]. 일반 SQS/Celery는 thread 컨텍스트를 보존하지 않아 mid-task 후속 지시·재개를 표현하지 못한다.

### 3.3 스트리밍: 토큰 스트림 → 에이전트 스트림

token completion streaming은 'solved problem'이지만 graph-shaped·stateful·interruptible·multimodal 에이전트 스트리밍은 다음 층위다 [src: token-streams-to-agent-streams]. 핵심은 **channel(무엇)과 namespace(어디)의 분리**다 — channel은 재사용 가능한 concern(messages·values/updates·tools·lifecycle·checkpoints·custom:*), namespace는 event가 agent tree의 어디서(root graph, nested subgraph, subagent) 났는지를 기술한다 [src: token-streams-to-agent-streams]. raw 청크 스트림에는 이 1급 메타데이터가 없어 클라이언트가 정규식으로 subgraph와 subagent를 한 transcript로 collapse하게 된다. 또 이벤트가 ordering 메타데이터를 실어, browser refresh 후 UI가 thread에 reattach해 buffered event를 catch up하고 run 재시작/중복 없이 재연결한다(서버는 Last-Event-ID로 gap 없이 replay) [src: token-streams-to-agent-streams]. Deep Insight는 스트리밍-only Runtime이 입력을 못 받는 한계를 우회하려 `plan_review_keepalive` 이벤트를 흘려 SSE idle timeout을 막았다 [AWS Deep Insight] — 정확히 이 "라이브 run을 살려두는" 책임이 agent-native 스트리밍이 흡수하는 영역이다.

### 3.4 HITL / interrupt & resume

`interrupt()`는 정적 breakpoint가 아니라 checkpoint 기반 동적 일시정지다. 호출 시 full graph state를 `thread_id` 키로 durable storage에 쓰고 process가 resource를 free한 뒤 무기한 대기한다. `Command(resume=...)`가 분·시간·일 뒤 도착하면 그 값이 `interrupt()`의 반환값이 되어 정확히 멈춘 곳에서 재개된다 [src: runtime-behind-production-deep-agents]. resume은 임의 JSON 값을 받아 approve/reject뿐 아니라 편집된 draft·누락 컨텍스트 주입까지 가능하다. cloud-native에서 사람 승인 게이트는 보통 워크플로 상태를 DB에 직렬화하고 별도 콜백 엔드포인트로 재진입시키는 커스텀 상태머신이며, 정적 단계 경계에서만 멈출 수 있다. Deep Insight는 스트리밍-only 제약 때문에 입력을 받지 못해 S3 polling(3초 간격, 최대 5분 `PLAN_FEEDBACK_TIMEOUT`)을 HITL 사이드채널로 썼다 [AWS Deep Insight] — managed 런타임이 `interrupt`/`resume`을 1급으로 줬다면 이 폴링 루프 자체가 불필요했을 자리다.

### 3.5 Sandboxed 코드 실행 — 연결의 두 패턴

전통 컨테이너는 알려진·검증된 코드를 돌리도록 설계됐지만 에이전트 생성 코드는 신뢰 불가·예측 불가다 — "웹서버는 알려진 연산을, 에이전트는 임의·악성 명령을 시도한다" [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. 그래서 각 sandbox는 Linux 네임스페이스가 아니라 하드웨어 가상화 **microVM**에서 돌고(커널 수준 격리), 시크릿은 **Auth Proxy**로 외부화돼 런타임에 닿지 않는다 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]. Deep Insight의 AgentCore Runtime 선택 이유가 정확히 이것이다 — microVM 세션 격리, 세션당 최대 8시간 장기 실행, LLM/도구 I/O 대기(실행시간의 30~70%)에 CPU 과금 0인 Active-CPU 모델, VPC+PrivateLink 격리 [AWS Deep Insight].

에이전트와 sandbox를 잇는 두 아키텍처 패턴은 트레이드오프가 갈린다:

| 차원 | Pattern 1 (Agent IN Sandbox) | Pattern 2 (Sandbox as Tool) |
|---|---|---|
| API 키 위치 | sandbox 내부 → 침해 시 키·IP 유출 | sandbox 밖 → 침해해도 키 안전 |
| 권한 경계 | 전체 에이전트(LLM 코드가 무제한 web fetch) | bash 도구 둘레(도구가 LLM 코드보다 높은 권한 가능) |
| 과금 | 프로세스 전체 런타임 | 코드 실행 시에만, 병렬 다중 sandbox |
| 장애 영향 | 에이전트 상태 동반 소실 | 추론 상태가 밖에 살아 백엔드 교체 가능 |

[src: the-two-patterns-by-which-agents-connect-sandboxes]

Deep Insight는 사실상 Pattern 2를 직접 구현했다 — 추론은 AgentCore Runtime, 실행은 시간제한 없는 AWS Fargate(Dockerfile build-time에 한글폰트·pandoc 자유 설치)로 분리하고, 사이에 ALB가 요청 분배·Health Check 게이트·Sticky session(세션 연속성)을 맡았다. `write_and_execute_tool`은 Base64 in-process 파일쓰기 + `subprocess`+timeout 2단계였다 [AWS Deep Insight]. 더 좁은 격리가 필요할 땐 **interpreter**(QuickJS)가 답이다 — 기본값에 filesystem·network·shell이 없고 모든 능력은 explicit bridge로만 더해지는 allow-list 모델이며, PTC(Programmatic Tool Calling)로 모델 왕복 없이 도구를 호출해 일부 작업에서 최대 35% 토큰을 절감한다 [src: give-your-agents-an-interpreter].

### 3.6 메모리 / 컨텍스트: 외부화·압축·continual learning

Context Rot 때문에 런타임이 토큰 예산을 능동 관리해야 한다 [src: the-anatomy-of-an-agent-harness]. Deep Agents는 tool response가 20,000 tokens를 넘으면 filesystem으로 오프로드하고 path reference + 첫 10줄 preview로 치환하며, context가 윈도우의 85%를 넘으면 오래된 tool call을 파일 포인터로 truncate한다 [src: context-management-for-deepagents]. 요약은 working memory를 줄이되 원본을 canonical record로 보존해 복구 가능성을 남긴다. 단 에이전트는 추가는 잘하지만 압축(일반화)을 못 해(예: cold outreach를 무시하도록 일반화하는 대신 vendor를 하나씩 나열) 명시적 compaction 개입이 필요하다 [src: how-we-built-agent-builders-memory-system]. short-term은 `thread_id` scope checkpoint에, long-term은 namespace tuple 기반 store(예: `(user_id, "memories")`)에 살며, 후자는 API로 queryable하고 self-host 시 데이터 소유·이식성까지 인프라 요건이 된다 [src: runtime-behind-production-deep-agents]. 메모리 write는 prompt injection 공격면이라 기본 HITL 승인으로 게이트한다 [src: how-we-built-agent-builders-memory-system].

### 3.7 Fault tolerance: retries / timeouts / error handlers

프로토타입이 못 보는 에러(network failure, tool call error, rate limit)가 실전에서 터지고, retries·timeouts·fallbacks 보일러플레이트가 비즈니스 로직보다 길다 [src: fault-tolerance-in-langgraph]. LangGraph는 세 primitive를 `add_node`에 직접 붙여 fault tolerance가 보호 대상 로직 바로 옆에 살게 한다:

- **RetryPolicy** — per-node attempt 단위. 기본 `retry_on`이 보수적이라 `ConnectionError`·5xx 같은 transient만 재시도하고 `ValueError`·`TypeError`(거의 항상 프로그래밍 버그)는 재시도하지 않는다 [src: fault-tolerance-in-langgraph].
- **TimeoutPolicy** — `run_timeout`(hard wall-clock)과 `idle_timeout`(progress 없는 최대 시간)을 구분. idle_timeout은 streamed chunk·child event마다 reset되어 "오래 걸리지만 살아있는 스트리밍"과 "진짜 hang"을 분별한다 [src: fault-tolerance-in-langgraph].
- **error_handler** — retry 소진 후에만 발화, checkpoint에 ERROR write를 커밋한 뒤 같은 superstep에 atomic 전이로 스케줄되어 핸들러 도중 크래시해도 재개가 핸들러를 다시 잡는다 [src: fault-tolerance-in-langgraph].

이것이 SAGA 보상 패턴(reserve→pay→issue를 역순 undo)을 워크플로 엔진 안에서 자연스럽게 합성한다. cloud-native라면 service mesh·게이트웨이·호출부 래퍼에 재시도를 흩어 4xx/5xx와 버그/일시장애를 구분하지 못한다. Deep Insight의 우아함은 별도 retry/classifier 없이 stderr를 tool result 문자열로 그대로 LLM에 반환해 Validator 2회 실패(#40,#42) 후 자가 복구(#46)를 끌어낸 것이다 — 하네스가 실패를 "숨기지 않으면" 모델이 스스로 고친다 [AWS Deep Insight].

### 3.8 인가(authorization)의 두 유형

에이전트 인가는 "도구 호출 시 누구로 인증하느냐"의 문제이며 두 유형으로 갈린다 [src: two-different-types-of-agent-authorization]:

1. **on-behalf-of** — Alice가 쓰면 Alice의 Notion만, Bob 정보는 차단. (1) 지금 쓰는 사람을 식별하고 (2) user ID를 런타임 도구 credential로 매핑해야 한다. 채널(Slack user ID)→플랫폼 ID 매핑이 필요하다.
2. **고정 자체 자격(Claw)** — 누가 돌리든 동일 credential. 다양하게 호출될 수 있어 민감 행동은 HITL로 게이트한다(예: Email Agent의 발송).

cloud-native IAM은 워크로드(service account) 단위 정적 신원이라, 한 공유 에이전트가 호출자별로 다른 자격으로 위임하는 개념이 1급으로 없다. Deep Insight의 완전한 네트워크 격리(Private Subnet·VPC Endpoint·Security Group·IAM 최소권한)는 다층 방어 전략을 보여준다 — "인젝션을 막는다"가 아니라 "성공해도 blast radius를 제한한다"(프롬프트 인젝션 평균 성공률 84.30%) [AWS Deep Insight].

### 3.9 Observability / eval

전통 APM은 latency·traffic·errors·saturation을 추적하지만, 에이전트는 입력·출력 자체를 관측해야 한다 — `POST /api/checkout 200 OK 342ms`로 요약되는 헬스가 자연어 대화 품질을 설명하지 못한다 [src: production-monitoring]. 에이전트 trace는 수백 MB·10만 줄·200 step에 달해 사람이 파싱할 수 없고(분산추적은 수백 바이트), 실패해도 stack trace가 없다 — 실패한 것은 코드가 아니라 추론이기 때문이다 [src: agent-observability-powers-agent-evaluation]. 사람의 trace 검토는 시간당 50~100건이 한계라 하루 1,000건이면 매일 10~20시간이 들어 LLM-as-judge가 필수가 된다 [src: production-monitoring]. 평가는 결정적 코드 체크(schema·exact-match·tool correctness)와 LLM-as-judge(helpfulness·full trajectory)로 이원화되며, online eval은 reference-free로 프로덕션 트래픽에 상시 돈다 [src: traces-start-agent-improvement-loop]. 핵심 전환: **프로덕션이 "버그를 잡는 곳"에서 "무엇을 테스트할지 발견하는 곳"으로 바뀐다** — production trace가 곧 test case가 된다 [src: agent-observability-powers-agent-evaluation]. Deep Insight 실측이 왜 observability가 추론에 초점을 둬야 하는지 증명한다 — 22.5분 세션에서 79회 Fargate 실행의 순수 코드 실행 합계는 19.8초, 즉 **LLM 추론이 코드 실행의 61배**였다 [AWS Deep Insight]. 병목이 코드가 아니라 추론에 있으니 프로파일링도 trace에서 결정 패턴을 봐야 한다.

### 3.10 해자: develop → production 속도

코딩 에이전트가 코드 작성 비용을 사실상 0으로 떨어뜨리면서 병목이 구현에서 리뷰·orchestration으로 이동했고, develop→production 속도 자체가 EPD의 새 경쟁축이 됐다 [src: how-coding-agents-are-reshaping-engineering-product-and-design]. 그런데 위 3.1~3.9를 직접 소유하면 "agent가 사용자에게 닿기도 전에" 런타임 인프라·file storage·tool config·sandbox 실행·thread state·tracing·feedback loop를 에이전트 자체보다 더 크게 떠안게 된다 [src: introducing-managed-deep-agents]. 이 운영 역전을 managed가 흡수한다:

- **재빌드 없는 운영 루프** — Deep Insight는 에이전트별 모델 ID를 `.env` 수정+재배포로 교체했다(코드 무변경) [AWS Deep Insight]. 같은 원리로 harness profile은 코드 변경 없이 벤치마크 점수를 12~20점 끌어올린다(gpt-5.2-codex 52.8%→66.5%) [src: deep-agents-0-6].
- **단일 명령 배포** — `deepagents deploy` 하나가 멀티테넌트 배포·세션당 sandbox·MCP/A2A/HITL/memory 엔드포인트 세 가지를 번들해 30+ 엔드포인트를 자동 기동한다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. `langgraph deploy`는 Postgres(영속)·Redis(스트리밍)·Docker 빌드까지 수동 인프라 셋업 없이 프로비저닝한다 [src: introducing-deploy-cli]. cloud-native라면 각각 수 주의 플랫폼 작업이다.
- **자기개선 루프** — LangSmith Engine이 trace를 감시→failure를 named issue로 clustering→root cause 진단→fix PR과 회귀 방지 eval까지 자동으로 닫는다 [src: interrupt-2026-overview]. trace가 dense feedback 신호가 되어 usage→trace→eval→better harness의 flywheel을 돈다 [src: better-harness-a-recipe-for-harness-hill-climbing-with-evals].

Deep Insight가 남긴 세 교훈이 이 절 전체를 압축한다: (1) 추론과 코드 실행을 분리하라, (2) 신뢰성은 분산 시스템의 연결점(sticky ALB·Health Check·S3 외부 상태)에서 만들어진다, (3) "개발의 단순함과 프로덕션 요구는 양립 불가 — 둘은 다른 목표"다 [AWS Deep Insight]. agent-native managed 인프라의 존재 이유가 바로 이 셋을 매번 직접 배선하지 않고 빌려, 팀이 agent behavior에만 집중하면서도 dev→prod 속도를 해자로 만드는 데 있다.

### 3.11 실시간 지식 접근 — Retrieval·메모리 검색을 인프라 primitive로

LLM은 학습 컷오프 시점에 얼어붙은 가중치다. 박제된 사실 위에서 동작하므로, 어제 들어온 주문도, 30분 전 사장이 정정한 포맷 선호도 모델 자체로는 알 수 없다. 따라서 "지금 이 순간의 지식"을 모델에 공급하는 일 — retrieval과 메모리 — 은 모델 기능이 아니라 **하네스(인프라) 레벨의 책임**이다. Sarah Wooders의 표현을 빌리면 "에이전트 하네스에 메모리를 꽂아 달라는 건 자동차에 운전을 꽂아 달라는 것과 같다. 컨텍스트를, 따라서 메모리를 관리하는 것은 하네스의 핵심 역량이자 책임이다" [src: your-harness-your-memory]. 이 절은 durable execution/checkpoint 기초(다른 절)와 겹치지 않게, 오직 "지식·검색·메모리" 축만 다룬다.

**Short-term과 long-term의 인프라적 분리.** 메모리는 컨텍스트의 한 형태일 뿐이다. 단기 메모리(대화 메시지, 큰 tool 결과)는 하네스가 thread 단위로 다루고, 장기 메모리(세션 간 메모리)는 하네스가 읽고 갱신해야 한다 [src: your-harness-your-memory]. 달리 말하면 전자는 thread checkpoint(휘발/세션 스코프), 후자는 namespace store(테넌트 스코프, 의미 검색 대상)다. 둘은 저장소도 수명도 다르므로 인프라에서 명시적으로 분리해야 한다. 핵심은 소유권이다 — **"하네스를 소유하지 않으면 메모리를 소유하지 못한다"** [src: your-harness-your-memory]. 메모리가 모델 제공자 API 뒤(예: 서버사이드 compaction, stateful Responses류)에 잠기면 모델 교체 시 이전 thread를 재개할 수 없고, 장기 메모리 자체에 대한 가시성·소유권을 잃는다 [src: your-harness-your-memory]. 그래서 open harness는 BYO-DB·self-host를 1급으로 둔다: Deep Agents는 Mongo·Postgres·Redis 플러그인을 갖고, self-host 가능하며, 자기 DB를 메모리 store로 가져올 수 있다 [src: your-harness-your-memory]. Agent Builder가 메모리를 "파일"로 표현하되 실제로는 Postgres에 저장하고 가상 파일시스템으로 노출하는 것(저장층은 S3·MySQL 등으로 교체 가능) [src: how-we-built-agent-builders-memory-system]도 같은 원리다 — 포트(인터페이스) 하나에만 의존하고 저장소 구현은 갈아끼우는 클린 아키텍처식 발상이다.

**에이전트 메모리 검색이 전통 검색과 다른 점.** 첫째, 메모리 write는 prompt-injection 공격면이다. Agent Builder는 메모리 갱신을 기본 HITL 게이트로 막고(명시적 사람 승인 필요), 위험을 감수하는 사용자만 "yolo mode"로 끌 수 있게 했다 [src: how-we-built-agent-builders-memory-system]. 민감 행동을 프롬프트가 아니라 코드/정책으로 강제한다는 점에서, 앞서 본 인가·자동제출 게이트와 같은 계열이다. 둘째, 압축·일반화가 어렵다. 에이전트는 append는 잘 하지만 generalize를 못 한다 — 한 사례로 이메일 어시스턴트가 "콜드 아웃리치 전부 무시"로 자신을 갱신하는 대신 무시할 vendor를 하나씩 나열했다 [src: how-we-built-agent-builders-memory-system]. 그래서 명시적 `/remember`·compaction 트리거, background(예: 일 1회 cron) 일반화 같은 보완책이 등장한다 [src: how-we-built-agent-builders-memory-system]. 셋째, 컨텍스트 외부화와 retrieval이 결합한다: tool 결과가 20,000 토큰을 넘으면 파일시스템으로 오프로드하고 path + 첫 10줄 preview로 치환하며, 윈도우 85%를 넘으면 오래된 tool call을 파일 포인터로 truncate한다 [src: context-management-for-deepagents]. 요약 시에도 원본 메시지는 파일시스템에 정본으로 보존해 needle-in-the-haystack 사실을 나중에 retrieval로 복구한다 [src: context-management-for-deepagents]. 더 나아가 모델이 적절한 시점에 스스로 compaction을 호출하고 최근 10%만 남기는 자율 압축도 가능하다 [src: autonomous-context-compression]. 즉 메모리 검색은 "외부화된 파일을 다시 끌어오는 retrieval"과 한 몸이다. 메모리 검색의 마지막 1마일인 의미 검색은 glob/grep을 출발점으로 두고 점진 도입되는 단계이며 [src: how-we-built-agent-builders-memory-system], 메모리 스코프는 agent/user/org 수준으로 분리된다 [src: continual-learning-for-ai-agents][src: how-we-built-agent-builders-memory-system].

**검색 인프라의 재설계 — SmithDB 사례.** 에이전트 trace는 전통 검색의 가정을 깬다. 모든 이벤트가 `inputs`/`outputs`에 바이트 대부분을 싣고 1MB+ 페이로드가 흔하며(출처 주장), 로그 엔진의 통상 source:index 비가 약 1:1.25인 데 비해 LangSmith trace는 평균 1:1.9에 가까웠다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 전통 로그 엔진은 "작은 문서 수십억 개"를 가정하지만 여기선 "거대한 문서 수십억 개"여서 인덱스 경제학이 역전된다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 게다가 모든 durable 데이터를 object storage에 두어 compute를 stateless로 유지하므로(라운드트립 ~100ms), Tantivy의 mmap·로컬 디스크·랜덤 I/O 무료 가정이 맞지 않는다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 그래서 SmithDB는 Vortex(컬럼나 포맷)+DataFusion 위에 inverted index를 first-principles로 재설계해, 검색을 다른 술어와 같은 scan 파이프라인으로 push down했다(P50 400ms는 출처 주장) [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 교훈: 에이전트 시대의 "검색"은 Elasticsearch/Lucene 시절 가정을 그대로 쓸 수 없다.

**단일 데이터 플레인.** 배포마다 전용 벡터 DB·상태 DB를 따로 세우면 인프라가 에이전트 수에 비례해 선형 증가한다. MongoDB 파트너십은 이를 단일 데이터 플레인으로 접어 "N databases become 2"로 만든다 — 체크포인트·메모리 write를 한 클러스터가 흡수하고, 벡터 데이터가 운영 데이터와 같은 곳에 살아 sync 잡·최종 일관성·이중 접근제어가 사라진다 [src: announcing-the-langchain-mongodb-partnership-the-ai-agent-stack-that-runs-on-the-database-you-already-trust].

**cloud-native managed search와의 대비.** Elasticsearch/OpenSearch/Pinecone 같은 managed search는 색인·ANN·확장은 잘 풀지만, 에이전트 인프라가 요구하는 건 그 이상이다. 검색이 상태(state)·trace·메모리 거버넌스와 **같은 평면(plane)** 에 있어야 한다 — retrieval 결과, 모델 추론, 상태 전이를 한 trace로 거슬러 디버깅하고 [src: announcing-the-langchain-mongodb-partnership-the-ai-agent-stack-that-runs-on-the-database-you-already-trust], 메모리 write를 HITL로 게이트하며, 테넌트 스코프 격리를 동일 접근제어로 강제해야 한다. 별도 벡터 DB를 옆에 붙이면 색인은 얻지만 이 거버넌스 한 평면을 잃는다. 결론은 분명하다: retrieval·메모리 검색을 외부 SaaS에 위탁해 인프라 primitive 밖으로 밀어내기만 하지 말고, 테넌트 격리·접근제어·멱등 처리·자율성 게이트가 사는 같은 데이터 플레인 안의 1급 primitive로 둘 것. (managed search의 세부 SLA·하이브리드 검색 동작은 업계 일반론이므로 공식 docs 확인 권장.) 그래야 "메모리를 소유"하고, 그 위에서 사용자 상호작용이라는 독점 데이터 플라이휠을 쌓을 수 있다 [src: your-harness-your-memory].

## 4. 같은 서비스를 두 방식으로 짓는다면 — 실측 비교 분석

> **⚠️ 라벨에 대한 정정 — 이 비교를 정확히 읽는 법.** 아래에서 AWS 경로를 편의상 **(A) 순수 cloud-native(직접 조립)** 로 부르지만, 엄밀히 AWS가 추론 실행에 쓴 **AgentCore Runtime은 그 자체로 *agent-native managed* 제품**이다(microVM 세션 격리·세션당 8h·Active-CPU 과금은 범용 cloud-native가 제공하지 않는다). 따라서 (A)는 "*cloud primitive 위에 self-assembly하되 일부 agent-native managed 부품을 끌어다 쓴 경로*"로 읽어야 한다. 그리고 이 사실 자체가 핵심을 강화한다 — **AWS조차 순수 cloud-native만으로는 짓지 못하고 agent-native managed primitive에 손을 뻗었다.** 진짜 스펙트럼은 *이분법*이 아니라 **"agent-native primitive를 얼마나 직접 조립하느냐 ↔ 얼마나 managed로 빌리느냐"** 의 연속선이다(아래 §4.8 참조).

앞 절들이 "왜 에이전트 인프라가 다른가"를 원리로 다뤘다면, 이 절은 **하나의 동일한 제품을 두 방식으로 실제 구현했을 때** 무엇이 달라지는지를 숫자로 비교한다. 러닝 케이스는 AWS가 공개한 **Deep Insight** — 사용자가 CSV와 분석 질문을 올리면 멀티 에이전트가 코드를 돌려 최종 DOCX 리포트를 만드는 "데이터 분석 에이전트"다. 기능 명세는 한 문장이지만(`업로드 → 분석 → 리포트`), 프로덕션 인프라 고민은 방대하다는 것이 핵심이다 `[AWS Deep Insight]`.

- **(A) 순수 cloud-native(직접 조립)**: ECS/Fargate + ALB + (SQS/Redis) + S3 + 자체 checkpoint + 자체 trace 파이프라인 + 자체 HITL 사이드채널 + VPC/SG/IAM. AWS의 실제 구현이 정확히 이 길이다.
- **(B) agent-native(managed)**: LangGraph Server + checkpointer + LangSmith + Sandboxes + Deploy.

두 방식 모두 **돌아간다**. 차이는 "되냐 안 되냐"가 아니라, **얼마나 많은 미분화 무거운 작업(undifferentiated heavy lifting)을 내가 직접 떠안느냐**에 있다.

### 4.1 출발점이 같았다 — 분리는 선택이 아니라 강제였다

AWS의 로컬 버전은 코드 실행이 `subprocess.run()` 한 줄, 단일 EC2 self-hosted였다. 단일 요청은 성공했다. 그러나 동시 요청이 들어오자 **"에이전트 추론과 코드 실행이 같은 Runtime에서 자원을 다퉈"** 한 건만 성공하고 나머지가 줄줄이 실패했다 `[AWS Deep Insight]`. 이것이 분리 결정의 출발점이다. 즉 두 워크로드(LLM 추론 vs 임의 코드 실행)는 수명·자원요건·신뢰경계가 근본적으로 다르며, 한 컨테이너에 묶는 cloud-native 기본형은 동시성에서 깨진다 `[src: the-two-patterns-by-which-agents-connect-sandboxes]`.

그래서 AWS는 추론을 **AgentCore Runtime**(microVM 세션 격리, 세션당 최대 8시간, Active-CPU 과금), 실행을 **AWS Fargate**(시간제한 없음, Dockerfile build-time 자유도로 한글폰트·pandoc 설치)로 쪼개고, 사이에 **ALB**를 넣어 요청 분배·Health Check 게이트·**Sticky session**으로 세션 연속성을 잡았다 `[AWS Deep Insight]`. agent-native에서는 이 분리축이 프레임워크에 1급으로 모델링되어 있다 — `Sandbox as Tool` 패턴은 추론 상태를 sandbox 밖에 두고 코드 실행만 격리 호출한다 `[src: the-two-patterns-by-which-agents-connect-sandboxes]`.

### 4.2 내가 소유·운영하는 컴포넌트 인벤토리

같은 7개 관심사를, 두 방식이 각각 무엇으로 채우는지가 가장 큰 차이를 만든다.

| 관심사 | (A) 순수 cloud-native — 내가 소유·운영 | (B) agent-native — 런타임이 제공 |
|---|---|---|
| 추론 실행 격리 | AgentCore Runtime microVM(또는 직접 firecracker 배선) | LangSmith Sandboxes — 하드웨어 가상화 microVM `[src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]` |
| 코드 실행 격리 | Fargate Task 수명주기 직접 관리(GlobalFargateSessionManager) | sandbox-backed execution(code·shell·file I/O) 내장 `[src: introducing-managed-deep-agents]` |
| 요청 분배·세션 연속성 | ALB + Health Check + **Sticky session** 직접 튜닝 | 런타임 thread 라우팅 + Last-Event-ID 재연결 `[src: token-streams-to-agent-streams]` |
| 중간 상태/체크포인트 | S3 prefix 격리 + 자체 직렬화·복구 로직 | checkpointer(기본 PostgreSQL) + Delta Channels `[src: delta-channels-evolving-agent-runtime]` |
| HITL 사이드채널 | S3 polling(3초) + keepalive 이벤트 자작 | `interrupt()`/`Command(resume=...)` `[src: runtime-behind-production-deep-agents]` |
| 트레이스·디버깅 | 자체 로깅 + APM 위에 직접 구축 | LangSmith 자동 wiring(run·trace·thread) `[src: agent-observability-powers-agent-evaluation]` |
| 네트워크·시크릿 격리 | VPC/Private Subnet/VPC Endpoint/SG/IAM 다층 배선 | VPC 모드 + **Auth Proxy**(시크릿이 런타임에 미진입) `[src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]` |

(A)에서 7개 행은 전부 **내가 만들고 패치하고 온콜로 지키는 시스템**이다. 에이전트가 50개로 늘면 checkpoint write를 받는 전용 Postgres가 배포마다 필요해 인프라가 에이전트 수에 선형 증가한다 — agent-native checkpointer는 이를 단일 공유 데이터 플레인으로 collapse한다("N databases become 2") `[src: announcing-the-langchain-mongodb-partnership-the-ai-agent-stack-that-runs-on-the-database-you-already-trust]`.

### 4.3 비용 모델 — 61배 추론 지배가 모든 것을 바꾼다

AWS의 실측 세션 한 건: **22.5분**, **830건 14일치 매출** 분석, **79회 Fargate 실행**, 그런데 **순수 코드 실행 합계는 19.8초**. 즉 **LLM 추론 시간이 코드 실행의 61배**다 `[AWS Deep Insight]`. 이 한 숫자가 비용 모델을 갈라놓는다.

- 추론 워크로드는 LLM/도구 I/O 대기가 실행시간의 **30~70%**를 차지한다. AgentCore의 **Active-CPU 과금**은 대기 중 CPU 과금을 0으로 만들고 0까지 스케일다운한다 `[AWS Deep Insight]`. 만약 추론을 "프로세스 전체 런타임 동안 과금"되는 Fargate Task 하나에 그냥 붙여뒀다면, 61:1의 대기 시간 대부분을 **vCPU를 점유한 채 돈으로 태운다**.
- agent-native의 `Sandbox as Tool`은 **코드 실행 시에만 과금**하고 여러 원격 sandbox를 병렬 실행하며, idle 시 자동 pause로 미사용 리소스를 과금하지 않는다 `[src: the-two-patterns-by-which-agents-connect-sandboxes]`. 추론 상태가 sandbox 밖에 살기 때문에 sandbox 장애가 에이전트 상태를 날리지도 않는다.

토큰 회계도 인프라가 좌우한다. 같은 세션의 토큰은 regular input **806K** / output **91K** / **cache read 412K(90% 할인)** / cache write **52K** `[AWS Deep Insight]`. cache read가 input의 절반을 차지한다 — prompt caching을 런타임이 관리하느냐 마느냐가 직접 비용이다.

### 4.4 실패 모드 — 신뢰성은 "연결점"에서 만들어진다

cloud-native에서 분 단위 루프를 stateless 핸들러에 올리면, 워커·커넥션을 점유한 채 ALB idle timeout에 걸리거나, 도중 크래시 시 토큰과 tool 부작용을 날린 채 처음부터 재시작한다 `[src: runtime-behind-production-deep-agents]`. AWS가 신뢰성을 얻은 곳은 정확히 **분산 시스템의 연결점** — sticky ALB, Health Check, S3 외부 상태 — 였고, 이를 전부 손으로 배선했다 `[AWS Deep Insight]`.

흥미로운 건 **복구 방식**이다. AWS의 Validator는 #40, #42에서 두 번 실패한 뒤 별도 retry/classifier 없이 **#46에서 자가 복구**했다. 비결은 stderr를 tool result 문자열로 그대로 LLM에 반환해 하네스가 실패를 "숨기지 않은" 것이다 `[AWS Deep Insight]`. agent-native는 같은 직관을 런타임 primitive로 박아둔다 — `RetryPolicy`의 기본 `retry_on`은 transient(ConnectionError·5xx)만 재시도하고 `ValueError`·`TypeError`는 "거의 항상 프로그래밍 버그"라 재시도하지 않으며, 재시도 소진 후에야 `error_handler`가 checkpoint에 ERROR write를 커밋하고 같은 superstep에 atomic 전이된다 `[src: fault-tolerance-in-langgraph]`. (A)에서는 이 "5초 뒤 될 것 vs 코드 버그"의 분별을 SQS 재배달이나 LB 재시도가 못 하므로 직접 구현해야 한다.

또한 checkpoint를 직접 S3에 매 step full snapshot으로 쓰면 messages·files가 append-only라 **O(N²) 스토리지 폭발**이 난다(200턴 코딩 세션이 5.3GB) `[src: delta-channels-evolving-agent-runtime]`. agent-native는 Delta Channels로 step당 diff만 저장해 동일 세션을 **129MB(약 41×↓)** 로 줄인다 — 직접 조립하면 이 diff/snapshot 스케줄과 batching-invariant reducer 계약까지 손수 보장해야 한다.

### 4.5 HITL — 두 방식의 난이도 격차가 가장 큰 지점

스트리밍-only Runtime은 입력을 받을 수 없다. 그래서 AWS는 HITL 승인을 위해 **S3 polling(3초 간격, 최대 5분 `PLAN_FEEDBACK_TIMEOUT`) + `plan_review_keepalive` 이벤트로 SSE idle timeout 방지**라는 사이드채널을 자작했다 `[AWS Deep Insight]`. 즉 사람 승인 게이트 하나를 위해 폴링 루프·타임아웃·keepalive를 전부 인프라로 짠 것이다.

agent-native에서 이것은 함수 호출 한 줄이다. `interrupt()`가 runtime checkpointer를 트리거해 full graph state를 `thread_id` 키로 durable storage에 쓰고 **프로세스가 자원을 free한 뒤 무기한 대기**한다. 분·시간·일 뒤 `Command(resume=...)`가 도착하면 그 값이 `interrupt()`의 반환값이 되어 **정확히 멈춘 곳에서** 재개되며, resume은 임의 JSON이라 approve/reject뿐 아니라 편집된 draft·누락 컨텍스트 주입까지 받는다 `[src: runtime-behind-production-deep-agents]`. AWS의 "5분 폴링 + keepalive" 한 묶음이 여기서는 워커를 점유하지 않는 1급 primitive로 사라진다.

### 4.6 관측·디버깅

200스텝·22.5분 trajectory에서 무언가 틀리면 **stack trace가 없다 — 실패한 것은 코드가 아니라 추론**이기 때문이다 `[src: agent-observability-powers-agent-evaluation]`. "왜 step 23에서 edit_file 대신 read_file을 골랐나"에 답하려면 각 결정의 prompt·context를 보존한 reasoning trace가 stack trace를 대체해야 한다. cloud-native APM(Datadog·OTel span)은 지연·트래픽·에러·포화(4 golden signals)와 `POST /api/checkout 200 OK 342ms`에 최적화돼 있어, 에이전트의 입력·출력 자체를 담지 못한다 `[src: production-monitoring]`. (A)에서는 semantic search over prompts·thread 데이터 모델·평가 루프 통합을 Datadog 위에 직접 구축해야 한다("requires significant custom development"). (B)에서는 모든 run이 LangSmith에 자동 연결되어 trace가 곧 디버깅·평가·개선 루프의 단일 토대가 된다 `[src: agent-observability-powers-agent-evaluation]`.

### 4.7 결론 — 두 방식은 "능력"이 아니라 "떠안는 양"의 문제다

AWS Deep Insight는 (A) 길로도 프로덕션에 도달했다. 그 사실이 핵심을 증명한다: **cloud-native로도 된다.** 다만 그 대가로 ALB sticky session 튜닝, Fargate 세션 매니저, S3 3중 용도(아카이브·컨텍스트 외부화·HITL 폴링 사이드채널), VPC/SG/IAM 다층 방어, 그리고 stderr를 LLM에 되먹이는 복구 패턴까지 **전부 자기 인프라로 소유**하게 됐다. AWS 스스로 내린 교훈도 같다 — (1) 추론과 코드 실행을 분리하라, (2) 신뢰성은 연결점에서 만들어진다, (3) **"개발의 단순함과 프로덕션 요구는 양립 불가, 둘은 다른 목표"** 라 dev/prod 두 버전을 명확히 분리하라 `[AWS Deep Insight]`.

agent-native가 하는 일은 이 목록을 "없애는" 게 아니라 **런타임 안으로 흡수**하는 것이다. microVM 격리, checkpointer durable execution, Delta Channels, `interrupt()/resume`, 자동 트레이스, Auth Proxy는 (A)에서 수 주~수개월의 플랫폼 작업이지만 (B)에서는 `deepagents deploy` 단일 명령이 자체 LangSmith Deployment 서버와 30개 이상의 엔드포인트를 기동해 번들한다 `[src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]`. 환경변수 외부화로 모델 ID를 `.env` 수정만으로 교체하는 "재빌드 없는 운영 루프"를 AWS가 손수 만든 것처럼 `[AWS Deep Insight]`, agent-native는 그런 운영 편의를 기본값으로 제공한다.

따라서 선택은 능력의 유무가 아니라 **미분화 무거운 작업의 소유 비중**이다. 같은 22.5분짜리 리포트 한 장을 만들기 위해, 한쪽은 7개 인프라 컴포넌트를 직접 짓고 지키며 61배 추론 대기를 vCPU로 태울 위험을 안고, 다른 쪽은 그 7개를 런타임 계약으로 빌려 에이전트 행동 자체에만 집중한다. 제품이 단순할수록 이 격차는 더 선명해진다 — 인프라 부담이 기능 복잡도가 아니라 **"장기 실행·비결정·상태 보유"라는 워크로드 성격**에서 나오기 때문이다.

### 4.8 그래서 얼마나 차이가 나는가 — 운영 공수·비용의 정량 스케치

앞 절들의 정성적 비교를 거칠게라도 숫자로 환산해 보자. 아래 표의 person-week는 *정밀 견적이 아니라 상대적 크기 감각*을 위한 추정이며(팀 숙련도·요건에 따라 크게 변동), 핵심은 절대값이 아니라 **(A)와 (B)의 비율**이다.

| 인프라 관심사 | (A) 직접 조립 — 최초 구축 + 상시 유지 | (B) agent-native managed | 비고 |
|---|---|---|---|
| 추론/실행 분리 (런타임+세션 매니저) | 2~4 person-week + 상시 온콜 | 설정 수준 (≈0) | AWS는 `GlobalFargateSessionManager`를 손수 구현 `[AWS Deep Insight]` |
| Sticky 라우팅·세션 연속성 | 1~2 pw + LB 튜닝 | thread 라우팅 내장 `[src: token-streams-to-agent-streams]` | ALB sticky cookie·Health Check 게이트 |
| 체크포인트/durable execution | 3~6 pw + O(N²) 대응 | checkpointer+Delta Channels 내장 `[src: delta-channels-evolving-agent-runtime]` | 직접 짜면 보통 "run 단위 재실행"으로 퇴화 |
| HITL pause/resume | 1~3 pw (폴링·keepalive·타임아웃) | `interrupt()`/`Command(resume=…)` 한 줄 `[src: runtime-behind-production-deep-agents]` | 가장 격차 큰 항목 |
| 트레이스·평가 파이프라인 | 4~8 pw (Datadog 위 커스텀) | LangSmith 자동 wiring `[src: agent-observability-powers-agent-evaluation]` | "requires significant custom development" |
| 코드 sandbox 격리 | 2~5 pw (microVM·시크릿 분리) | Sandboxes+Auth Proxy 내장 `[src: introducing-langsmith-sandboxes-secure-code-execution-for-agents]` | 보안 위협모델까지 직접 소유 |
| 멀티테넌시·인가 | 2~4 pw + 회귀 위험 상시 | 3-primitive 강제 내장 `[src: runtime-behind-production-deep-agents]` | 핸들러 한 곳만 빠뜨려도 cross-tenant 누수 |
| **합계(감각)** | **대략 15~30+ person-week + 영구 유지보수·온콜** | **수 일~주 + 런타임 구독** | 제품이 단순할수록 (A)의 고정비가 더 두드러짐 |

요점은 분명하다. **이 공수는 기능 복잡도가 아니라 "장기 실행·비결정·상태 보유"라는 워크로드 성격에서 나온다.** 그래서 Deep Insight처럼 *기능이 단순한* 제품일수록, 직접 조립 경로의 인프라 고정비가 기능 대비 더 비대해진다.

비용 모델도 같은 결로 갈린다. 실측에서 **추론 시간이 코드 실행의 61배**이고 추론은 LLM/도구 I/O 대기로 시간의 30~70%를 보낸다 `[AWS Deep Insight]`. 추론을 "프로세스가 떠 있는 내내 과금"되는 컨테이너 한 대에 그냥 붙여두면, 그 61:1 대기의 대부분을 **vCPU를 점유한 채 돈으로 태운다.** Active-CPU(대기 중 0)·`Sandbox as Tool`(코드 실행 시에만 과금, idle 자동 pause) `[src: the-two-patterns-by-which-agents-connect-sandboxes]` 같은 과금 모델이 *agent-native 인프라의 1급 설계 목표*가 되는 이유다. 여기에 토큰 회계(cache read가 input의 절반 `[AWS Deep Insight]`)까지 더하면, **비용 절감의 레버는 compute가 아니라 추론/토큰 쪽에 압도적으로 몰려 있고**, 그 레버(prompt caching·모델 라우팅·context 외부화)는 전부 런타임이 소유할 때 가장 잘 당겨진다.

마지막으로, 같은 서비스에서 "같은 이름, 다른 의미"(§2)가 어떻게 구체화되는지 Deep Insight로 못 박아 두자. **큐**는 SQS 메시지가 아니라 *재개 가능한 run lease+checkpoint cursor*였고(AWS는 이를 sticky session+S3로 흉내 냄), **스토리지**는 블록/오브젝트가 아니라 *세션 prefix로 격리된 외부 메모리*였으며, **재시도**는 LB 재배달이 아니라 *stderr를 모델에 되먹여 추론으로 복구*하는 것이었고, **HITL**은 동기 응답이 아니라 *폴링+keepalive로 흉내 낸 무기한 일시정지*였다. 네 가지 모두, agent-native 런타임에서는 손으로 발명할 필요 없는 1급 primitive다.

## 5. LangChain의 Agent-native 인프라 스택 — 제품 지도

앞 절들에서 정의한 에이전트 인프라의 고민거리 — durable state, 무기한 정지·재개, sandbox 격리, context 예산 관리, HITL, 비결정적 실행의 관측·평가, 위임 신원(delegated identity), 모델 중립성 — 을 LangChain은 **하나의 통합 스택**으로 제품화했다. 핵심 구조는 3세대 진화다: `langchain`(chaining, 2023) → `langgraph`(durable·stateful 런타임) → `deepagents`(batteries-included harness), 그리고 뒤의 두 계층은 모두 LangGraph 런타임 위에 선다 [src: on-agent-frameworks-and-agent-observability]. 이 절은 각 제품이 *어떤 primitive를 managed로 흡수하는지*를 레이어별로 매핑한다. 비교의 러닝 케이스로는, 같은 능력을 cloud-native로 손수 조립했던 AWS Deep Insight(CSV→분석→DOCX 멀티에이전트)를 옆에 둔다 — 그쪽은 sticky ALB·S3 polling·GlobalFargateSessionManager로 직접 배선했다 [AWS Deep Insight].

### 5.1 스택 한눈에 보기

| 레이어 | 제품 | managed로 흡수하는 primitive(섹션 2~3) | 대표 메커니즘 |
|---|---|---|---|
| ① OSS 런타임 | **LangGraph** | durable execution, checkpoint, 재개, fault tolerance | StateGraph, super-step checkpoint, Delta Channels, RetryPolicy |
| ② Managed 런타임 | **LangGraph Platform / Deployment(Agent Server)** | task queue, 영속, streaming, HITL, double-texting, cron, 멀티테넌시 | Postgres+Redis 자동 프로비저닝, typed streaming, store |
| ③ Harness | **Deep Agents / Managed Deep Agents / deploy CLI** | 미들웨어 스택, sandbox, subagent 위임, 메모리 소유 | 30+ endpoint, Context Hub, PTC interpreter |
| ④ 관측·운영 | **LangSmith(+Fleet, Sandboxes, LLM Gateway, Engine)** | trace, eval, 자기개선, 격리 실행, 거버넌스 | 자동 trace wiring, microVM, online eval, Engine 자동 PR |
| ⑤ 구축 가속 | **Agent Builder** | no-code 합성, 템플릿, 도구 연결 | virtual filesystem 메모리, Arcade MCP Gateway |
| ⑥ 생태계 | **NVIDIA·GCP·MongoDB 파트너십** | 컴파일타임 가속, 조달, durable state 통합 | speculative execution, Marketplace, Checkpointer |

### 5.2 ① LangGraph OSS 런타임 — durable execution의 토대

모든 것의 바닥은 LangGraph가 매 super-step을 persistence layer(기본 PostgreSQL)에 checkpoint로 쓰고 `thread_id`를 run의 persistent cursor로 삼는 것이다. 워커가 크래시하면 run의 lease가 release되고 다른 워커가 최신 checkpoint부터 무손실로 이어받는다 [src: runtime-behind-production-deep-agents]. `interrupt()`는 이 checkpointer를 트리거해 full state를 durable storage에 쓰고 프로세스가 자원을 반납한 채 무기한 대기하다가, 분·시간·일 뒤 도착한 `Command(resume=...)`로 정확히 그 지점에서 재개된다 — 정적 breakpoint가 아니라 checkpoint 기반 동적 일시정지다 [src: runtime-behind-production-deep-agents].

장기 실행의 비용 문제도 런타임이 소유한다. messages·files는 append-only라 매 step full snapshot을 쓰면 storage가 O(N²)로 폭발해, 200턴 코딩 세션이 5.3 GB에 이른다. **Delta Channels**(langgraph 1.2 신규 primitive)는 normal step엔 diff만, `snapshot_frequency`마다 full snapshot만 써서 동일 워크로드를 129 MB(약 41×)로 줄이되 resume latency는 평평하게 유지한다 [src: delta-channels-evolving-agent-runtime]. 안전 계약은 reducer의 batching-invariance다. fault tolerance는 `add_node`에 직접 붙는 세 primitive로 합성된다: per-node attempt에 적용되며 transient만 재시도하는 `RetryPolicy`, wall-clock과 progress 기반 idle을 구분하는 `TimeoutPolicy`, 재시도 소진 후 ERROR write를 checkpoint에 commit하고 같은 superstep에 atomic 전이되는 `error_handler` [src: fault-tolerance-in-langgraph]. AWS가 Validator 2회 실패 후 stderr를 tool result로 그대로 LLM에 되돌려 자가복구시킨 패턴 [AWS Deep Insight]을, 이 계층은 RetryPolicy/error_handler로 표준화한다.

### 5.3 ② LangGraph Platform / Deployment — managed Agent Server

OSS 런타임을 직접 서버로 띄우는 대신, Agent Server는 task queue·영속·streaming·cron·멀티테넌시를 묶어 API로 제공한다. **double-texting**(run 중 새 입력)을 enqueue(기본)·reject·interrupt·rollback 4전략 중 하나의 1급 입장으로 처리하고 [src: runtime-behind-production-deep-agents], **typed streaming**은 channel(무엇)과 namespace(어디)를 분리해 graph로 fan-out하는 실행을 평평한 token 스트림이 아니라 *agent work의 live tree*로 흘린다. 이벤트가 ordering 메타데이터를 실어 browser refresh 후 in-flight run에 재연결·버퍼 재생까지 한다 [src: token-streams-to-agent-streams]. 정확히 AWS가 스트리밍-only Runtime의 입력 수신 불가를 S3 polling(3초 간격)+`plan_review_keepalive` 이벤트로 우회한 그 문제 [AWS Deep Insight]를, 이 계층은 Last-Event-ID 기반 thread streaming으로 기본 해결한다.

long-term memory는 thread-scoped checkpoint로 풀 수 없어 namespace tuple(예: `(user_id, "memories")`) 기반 **store**가 별도로 산다 — 기본 PostgreSQL, embedding으로 semantic search, self-host 시 자기 DB라 소유·이식 가능 [src: runtime-behind-production-deep-agents]. **cron**이 런타임에 내장되어 3am 스케줄 run도 user run과 동일한 durability·tracing·auth·retry를 받고 [src: runtime-behind-production-deep-agents], 멀티테넌시는 데이터 격리·대리행위(Agent Auth OAuth)·운영자 RBAC의 3개 분리된 primitive로 매 요청 강제된다. 진입 장벽은 `langgraph deploy` 단일 명령이 Docker 이미지 빌드 + Postgres(영속)+Redis(streaming) 프로비저닝을 자동화하고 `list`·`logs`·`delete` 라이프사이클까지 준다는 점이다 [src: introducing-deploy-cli].

### 5.4 ③ Deep Agents / Managed Deep Agents / deploy CLI — open alternative

`create_agent`는 의도적으로 미니멀한 core 루프만 구현하고 6개 hook(before/after_agent, before/after_model, wrap_model_call, wrap_tool_call)을 노출하며, 프로덕션 capability는 거의 전부 named middleware로 사상된다 — SummarizationMiddleware, FilesystemMiddleware, SubAgentMiddleware, ModelFallbackMiddleware, PIIMiddleware, PromptCachingMiddleware [src: how-to-build-a-custom-agent-harness]. Deep Agents는 이 미들웨어를 opinionated 스택으로 미리 조립한 harness다. 위에 **sandbox backend**(Daytona·Modal·Runloop·LangSmith Sandboxes 한 줄 교체), **async subagents**(Agent Protocol 위 start/check/update/cancel — fire-and-forget이 아닌 fire-and-steer), **Context Hub**(LangSmith 백드 버전관리 파일시스템, commit·환경 태깅으로 staging→production 승격), **code interpreter/PTC**(모델 왕복 없이 코드 안에서 도구 호출, 일부 작업 35% 토큰 절감)가 얹힌다 [src: deep-agents-0-6][src: give-your-agents-an-interpreter].

`deepagents deploy`는 이 harness를 자체 LangSmith Deployment 서버와 번들해 MCP·A2A·Agent Protocol·HITL·memory를 포함한 **30+ endpoint**를 한 명령으로 기동한다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. 포지션은 명확하다: Claude Managed Agents와 아키텍처(harness·agent server·sandbox)는 동일하나 그쪽은 walled garden이다. 진짜 lock-in은 모델이 아니라 **memory**에 있고, 메모리가 폐쇄 API 뒤로 들어가면 데이터 플라이휠 소유권을 잃는다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. Deep Agents는 MIT 오픈소스, model-agnostic(OpenAI·Anthropic·Bedrock·Ollama…), 메모리는 AGENTS.md·skills·files 개방 표준으로 self-host DB에 남는다 — managed의 운영성과 소유권을 동시에 취한다. **Managed Deep Agents**(`/v1/deepagents` API)는 정의는 내 repo에, durable thread·checkpoint·HITL·Context Hub·sandbox 실행은 LangSmith에 두는 분업으로, "Building is getting easier, running in production is still hard"의 빈칸을 메운다 [src: introducing-managed-deep-agents].

### 5.5 ④ LangSmith — observability·evals·Fleet·Sandboxes·SmithDB

에이전트는 코드 재독으로 디버그할 수 없으므로(결정이 모델 안에 있다) trace가 1급 입력이다. 모든 LangSmith Deployment는 tracing project에 자동 연결되어 model call·tool call·subagent·middleware hook의 full execution tree를 구조화 메타데이터로 query 가능하게 만든다 [src: runtime-behind-production-deep-agents]. 이 trace가 개선 루프의 연료다 — LangSmith Skills로 코딩 에이전트에 trace 접근을 주자 eval 성능이 17%→92%로 뛰었다 [src: traces-start-agent-improvement-loop]. 위에:

- **Evals**: 결정적 code check와 LLM-as-judge를 이원화하고, online evaluator는 reference-free로 10~20% 샘플링해 프로덕션 트래픽에서 prompt injection·PII·bias를 상시 분류 [src: production-monitoring][src: reusable-langsmith-evaluator-templates].
- **Insights Agent / Engine**: Insights는 사전 정의 없이 패턴을 *발견*하고, **LangSmith Engine**은 production failure를 named issue로 clustering→root cause 진단→수정 PR→재발 방지 online evaluator 생성까지 루프를 자동으로 닫는다 [src: interrupt-2026-overview].
- **Fleet**: 위임 신원을 두 타입으로 제품화 — on-behalf-of로 호출 유저 자격을 쓰는 **Assistants**, 고정 자체 자격의 **Claws**. native 트레이싱이 곧 "어떤 에이전트가 누구를 대신해 어떤 credential로 각 step에서 무엇을 했나"의 감사 추적이자 HITL 통제 표면이 된다 [src: introducing-langsmith-fleet].
- **Sandboxes**: 각 sandbox가 Linux 네임스페이스가 아니라 hardware-virtualized **microVM**에서 돌아 커널 수준 격리를, **Auth Proxy**가 시크릿을 네트워크 계층에서 주입해 자격증명이 런타임에 닿지 않게 한다. copy-on-write fork·warm pool·idle 자동 pause [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents][src: interrupt-2026-overview]. AWS가 microVM 세션 격리 + Private Subnet + VPC Endpoint로 "성공해도 blast radius 제한"을 직접 설계한 다층 방어 [AWS Deep Insight]를, 이 계층은 thread에 sandbox를 붙이는 1급 객체로 제공한다.
- **LLM Gateway**: base_url swap 한 번으로 hard spend cap(도달 시 402)·PII redaction·audit를 trace 옆에 통합 [src: interrupt-2026-overview].
- **SmithDB(내부)**: 에이전트 trace(평균 source:index 1:1.9, 1MB+ 페이로드)가 전통 로그 엔진 가정을 깨자, Vortex(객체 스토리지 컬럼나 포맷)+DataFusion으로 재설계해 대형 중첩 JSON 위 P50 trace tree load 92ms를 낸다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage][src: interrupt-2026-overview].

결정적으로 LangSmith는 프레임워크 독립적이다 — OTEL을 emit하는 무엇이든 ingest하고, OSS를 안 쓰는 Clay·Harvey·Vanta도 관측·평가로만 의존한다 [src: on-agent-frameworks-and-agent-observability].

### 5.6 ⑤ Agent Builder — 구축 가속

Agent Builder는 if-this-then-that 분기 매핑이 아니라 "처음부터 에이전트로" 설계돼 계획·반복하고 sensitive task 전 승인을 구한다 [src: langsmith-agent-builder-generally-available]. 이미 수천 개가 프로덕션에 배포됐다. 메모리는 Postgres에 저장하되 LLM이 잘 다루는 **virtual filesystem**으로 노출하고(COALA의 procedural=AGENTS.md, semantic=skills), 쓰기는 prompt injection 공격면 때문에 기본 HITL로 게이트한다 [src: how-we-built-agent-builders-memory-system]. Template Library 7종 + Arcade MCP Gateway의 **8,000개 도구**가 idea→deploy를 즉시화하고, 작업별 BYO-model(OpenAI·Anthropic·Gemini + open 모델)로 cost/latency를 trade-off한다 [src: introducing-agent-builder-template-library]. AWS가 에이전트별 모델 ID를 `.env` 수정+재배포로 교체한 "재빌드 없는 운영 루프" [AWS Deep Insight]가, 여기선 model gateway 추상으로 1급화된다.

### 5.7 ⑥ 엔터프라이즈·생태계

| 파트너 | 흡수하는 layer | 핵심 |
|---|---|---|
| **NVIDIA** | 컴파일타임 가속·보안 런타임 | AI-Q Blueprint(deep research #1), NeMo Guardrails, NIM 2.6× throughput, parallel/speculative execution [src: nvidia-enterprise] |
| **GCP Marketplace** | 조달·청구 | 통합 billing·committed spend 차감하되 Vertex Model Garden 200+ 모델 유지(클라우드 종속 ≠ 모델 종속) [src: langsmith-is-now-available-in-google-cloud-marketplace] |
| **MongoDB** | durable state 통합 | Checkpointer로 배포당 전용 Postgres를 단일 Atlas로 collapse("N databases become 2"), Kai Security가 한 달→하루 출시 [src: announcing-the-langchain-mongodb-partnership-the-ai-agent-stack-that-runs-on-the-database-you-already-trust] |

규모는 OSS 누적 다운로드 10억+·practitioner 100만+, 그 위 LangSmith가 enterprise 300+·Fortune 10 중 5곳·trace 15B+·token 100T+를 처리한다 [src: nvidia-enterprise].

### 5.8 사업모델 서사 — 오픈소스 → 생태계 → agent-native managed infra

이 지도는 한 방향의 깔때기다. **오픈소스 중립 harness**(LangGraph·Deep Agents)로 개발자 채택을 선점하고 → NVIDIA·MongoDB·GCP **생태계 distribution**으로 확산한 뒤 → 그 채택이 만드는 **trace 데이터**를 관측성·배포·런타임·자기개선이라는 **agent-native managed infra**로 수익화한다. 단일 하이퍼스케일러가 복제하기 어려운 중립 포지션이며, trace 소유가 continual learning(eval 생성·harness 튜닝·post-training)의 구조적 해자가 된다 [src: nvidia-enterprise].

포지셔닝의 한 문장은 **"모델 중립성 > 클라우드 중립성"**이다. 클라우드는 계약 갱신·outage 때(몇 년에 한 번) 전환하지만, labs는 매 분기 leapfrog하고 lock-in을 token이 아니라 harness에 건다 — harness가 비즈니스 로직이 사는 곳이라 풀기 더 어렵다 [src: model-neutrality]. 더 깊은 차이는 *행사 시점*이다: 클라우드 중립성은 계약 경계에서 멈추지만, 에이전트 중립성은 **단일 run을 따라가야** 한다 — coding step엔 Claude, image step엔 GPT, 한 provider가 rate-limit하면 mid-execution failover, 비싼 모델이 정당화 안 되면 더 싼 모델로 drop [src: model-neutrality]. 이 런타임-요청 단위 라우팅은 IaC 같은 정적 추상화로 표현되지 않으며, (1)open source (2)multi-model out of the box (3)profile-aware한 harness — 즉 Deep Agents — 에서만 성립한다. LangChain의 스택 전체는 이 한 베팅의 제품화다: **모델은 상품화돼도, 그 모델들을 매 step 갈아끼우며 durable하게 굴리고·관측하고·소유하게 하는 agent-native managed 계층은 사라지지 않는다.**

## 6. 결론 — 왜 이 카테고리는 정당화되는가

### 6.1 논지의 재확인: 에이전트는 코드만으로 완성되지 않는다

이 문서를 관통하는 정의는 단순했다. **Agent = Model + Harness**, 그리고 "모델이 아닌 모든 것이 하네스(harness)"다 [src: the-anatomy-of-an-agent-harness]. 모델은 (대개) 텍스트/이미지/오디오/비디오를 받아 텍스트를 내놓을 뿐, out-of-the-box로는 ①상호작용을 가로지르는 durable state 유지 ②코드 실행 ③실시간 지식 접근 ④환경 셋업·패키지 설치 중 어느 것도 하지 못한다. 이 네 가지는 전부 "harness level features"로 규정되며, "LLM의 구조는 유용한 일을 시키려면 그것을 감싸는 어떤 기계장치(machinery)를 반드시 요구한다" [src: the-anatomy-of-an-agent-harness]. 즉 프로덕션 에이전트의 본질적 난이도는 단일 모델 호출이 아니라 그것을 둘러싼 **시스템 계층**에 있다 — "Building a useful agent is getting easier. Running them in production is still hard" [src: introducing-managed-deep-agents].

러닝 케이스가 이 추상을 가장 압축적으로 증명한다. AWS Deep Insight는 CSV와 질문을 받아 DOCX 리포트를 내는 멀티에이전트로, **기능 자체는 단순**하다. 그러나 로컬에서 `subprocess.run()` 한 줄로 코드를 돌리던 구성을 단일 EC2에 올리자, 동시 요청 시 "에이전트 추론과 코드 실행이 같은 Runtime에서 자원을 다퉈" 한 건만 성공하고 나머지가 줄줄이 실패했다 [AWS Deep Insight]. 코드는 그대로인데, 프로덕션이 요구한 것은 추론/실행 분리, 세션 격리, 외부화된 상태, 네트워크 봉쇄라는 **인프라 결정의 묶음**이었다. 기능의 단순함과 프로덕션 요구는 양립 불가하며 둘은 다른 목표라는 교훈 [AWS Deep Insight]이, 곧 "모델 + 하네스" 정의의 현장 버전이다.

### 6.2 왜 cloud-native가 흡수하지 못하는가 — 새 primitive의 목록

핵심은 이 하네스 요구가 기존 cloud-native 스택 위에 얹는 설정 작업이 아니라, **그 스택의 전제를 깨는 새 primitive**라는 점이다. cloud-native 앱도 DB에 상태를, 컨테이너에 실행을 둔다. 그러나 그것을 "모델 추론 스텝마다 컨텍스트로 주입하고 회수하는" 메커니즘은 없다 [src: the-anatomy-of-an-agent-harness]. 상태·실행·지식을 매 LLM 호출 경계에서 토큰으로 직조하는 책임이 12-factor 무상태 모델에는 부재하다.

| 에이전트 요구 | 깨지는 cloud-native 전제 | 요구되는 agent-native primitive |
|---|---|---|
| 분/시간 단위 루프, 무기한 HITL 대기 | 밀리초 요청·워커 풀 반납, LB idle timeout | durable execution(super-step checkpoint, thread_id 커서, lease 재할당) [src: runtime-behind-production-deep-agents] |
| 200턴 누적 상태 직렬화 | 매 스텝 full-snapshot이면 O(N²) 폭발(5.3GB) | Delta Channels(diff 저장, 41× 절감) [src: delta-channels-evolving-agent-runtime] |
| 모델 호출 전후·도구 호출 전후 결정적 제어 | HTTP 파이프라인 미들웨어엔 그 hook 의미론 없음 | 6-hook middleware(before_model·wrap_tool_call·after_model …) [src: how-middleware-lets-you-customize-your-agent-harness] |
| 신뢰 불가·즉석 생성 코드 격리 | 이미지 스캔·서명은 사전 검증된 코드 전제 | microVM 세션 격리 + auth proxy(시크릿이 런타임에 안 닿음) [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |
| 모델이 런타임에 경로 결정 | 코드 재독·stack trace로 디버그 불가 | 자동 wiring된 execution-tree trace + playground [src: runtime-behind-production-deep-agents] |
| 누적 메모리가 곧 자산 | stateless 무공유가 미덕 | BYO-DB·파일표준 메모리, self-host 소유권 [src: your-harness-your-memory] |

이 목록의 어느 항도 "Datadog 대시보드 추가"나 "SQS+Lambda 조립"으로 메워지지 않는다. PII 차단·비용 상한 같은 정책은 프롬프트가 아니라 코드에 있어야 하고 streaming·HITL pause/resume·retries·background run·long-lived thread **모든 모드를 관통**해 매번 발화해야 한다 [src: runtime-behind-production-deep-agents]. 게다가 모델이 똑똑해져도 이 계층은 사라지지 않는다 — "잘 구성된 환경·올바른 도구·durable state·검증 루프는 base 지능과 무관하게 모든 모델을 더 효율적으로 만들고", deterministic policy enforcement·production readiness guardrails·use-case business logic은 "None of that moves into the model"이다 [src: how-middleware-lets-you-customize-your-agent-harness]. 미해결 연구 과제들(수백 에이전트 병렬 조율·자기 트레이스로 자기 수정·JIT 도구 조립)조차 전부 모델 바깥의 인프라 문제라, 정적 IaC 프로비저닝으로는 표현조차 되지 않는다 [src: the-anatomy-of-an-agent-harness].

### 6.3 AWS 케이스가 입증하는 '연결점의 신뢰성'

Deep Insight의 세 결정은 위 primitive들을 손으로 재발명한 기록이다. **Decision 1**은 추론(AgentCore Runtime, microVM 세션 격리·세션당 8시간·Active-CPU 과금)과 실행(Fargate)을 분리하고 그 사이에 ALB sticky session, Health Check 게이트, `subprocess+timeout` 2단계 실행을 끼웠다. **Decision 2**는 S3를 세션별 prefix로 격리해 결과 아카이브·컨텍스트 외부화·HITL 사이드채널(스트리밍-only Runtime이 입력을 못 받으므로 3초 polling + keepalive 이벤트)로 썼다. **Decision 3**은 전 워크로드를 Private Subnet+VPC Endpoint+최소권한 IAM으로 묶어, "인젝션을 막는다"가 아니라 "성공해도 blast radius를 제한"하는 다층 방어를 택했다(프롬프트 인젝션 평균 성공률 84.30% 인용) [AWS Deep Insight].

실측이 메커니즘의 정당성을 못 박는다. 22.5분 세션에서 79회 Fargate 실행의 **순수 코드 실행 합계는 19.8초**, 즉 LLM 추론이 코드 실행의 **61배**였다 — Active-CPU 과금(대기 중 CPU 0)과 추론/실행 분리가 왜 옳은지를 숫자로 보여준다. Validator가 2회 실패(#40,#42)한 뒤 별도 retry/classifier 없이 자가 복구(#46)했는데, 비결은 하네스가 **stderr를 tool result 문자열로 그대로 LLM에 반환**해 실패를 숨기지 않은 것뿐이다 [AWS Deep Insight]. 이것이 LangGraph가 RetryPolicy·error_handler를 "보호 대상 로직 바로 옆"에 두는 fault-tolerance 철학과 정확히 같은 결이다 [src: fault-tolerance-in-langgraph]. 그래서 이 케이스의 교훈 — "신뢰성은 분산 시스템의 연결점(sticky ALB, Health Check, S3 외부 상태)에서 만들어진다" [AWS Deep Insight] — 은 곧 managed runtime이 흡수하려는 표면 그 자체다. AWS가 ALB·S3 polling·VPC로 손수 배선한 것을, 에이전트 전용 스택은 checkpointer·store·interrupt()·sandbox로 1급 제공한다 [src: runtime-behind-production-deep-agents].

### 6.4 카테고리가 정당화되는 이유, 그리고 새 경쟁축

따라서 "에이전트 전용 managed 인프라"는 마케팅 카테고리가 아니라 **구조적 필연**이다. 직접 소유하면 "runtime infrastructure, file storage, tool configuration, sandbox execution, thread state, tracing, and feedback loops를 에이전트와 나란히 유지"하게 되어, 비용이 에이전트가 사용자에게 닿기도 전에 과도하게 커진다 [src: introducing-managed-deep-agents]. 동시에 폐쇄형 managed로 도망치면 메모리가 API 뒤로 들어가 데이터 플라이휠 소유권을 잃는다 — "If you don't own your harness, you don't own your memory" [src: your-harness-your-memory]. 정답은 둘의 단점을 동시에 피하는 **개방형 managed**다: 에이전트 정의는 내 repo(AGENTS.md·skills·tools.json)에 두고 운영 인프라만 빌리며, 모델·샌드박스·프로토콜 전 계층을 오픈 표준(MIT·MCP·A2A·Agent Protocol)으로 묶어 lock-in을 제거한다 [src: introducing-managed-deep-agents] [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents].

이 카테고리의 가치가 결정적으로 드러나는 지점이 **develop→production 속도**다. 코딩 에이전트가 코드 작성 비용을 사실상 0으로 떨어뜨리면서 병목은 구현에서 리뷰·조정으로 옮겨갔고, 프로토타입은 폭증한다 [src: how-coding-agents-are-reshaping-engineering-product-and-design]. 이 흐름에서 이기는 팀은 더 똑똑한 모델을 가진 팀이 아니라, 아이디어를 프로덕션으로 옮기는 마찰이 가장 낮은 팀이다. cloud-native 경로는 멀티테넌트 오토스케일 배포·세션당 샌드박스·MCP/A2A/HITL/memory 엔드포인트를 각각 별도 인프라 프로젝트로 세워 수 주가 걸린다. agent-native 경로는 이를 단일 명령으로 번들한다 — `langgraph deploy` 한 번이 Docker 빌드·Postgres(영속)·Redis(스트리밍)를 자동 프로비저닝하고 [src: introducing-deploy-cli], `deepagents deploy`는 30개 이상의 표준 엔드포인트를 가진 수평 확장 서버를 띄운다 [src: deep-agents-deploy-an-open-alternative-to-claude-managed-agents]. AWS 케이스가 ALB·Fargate·S3·VPC로 며칠을 들여 세운 추론/실행 분리와 외부 상태를, 이 카테고리는 인프라 셋업 없이 제공한다.

정리하면 세 명제가 카테고리를 정당화한다. **(1)** 에이전트는 코드가 아니라 코드+하네스+런타임이다 — Deep Insight의 "단순한 기능, 방대한 프로덕션 고민"이 이를 보여준다 [AWS Deep Insight]. **(2)** 그 하네스/런타임 요구(durable execution, 매-호출 결정적 정책, microVM 격리, 모델-결정 trace, 소유 가능한 메모리)는 cloud-native의 stateless·정적 프로비저닝 전제를 깨므로 흡수되지 않는다 [src: runtime-behind-production-deep-agents]. **(3)** 모델 성능이 올라도 이 레버는 남고 [src: how-middleware-lets-you-customize-your-agent-harness], 모델은 상품화되는 반면 인프라 소유는 develop→production 속도와 데이터 플라이휠이라는 지속 가능한 해자가 된다 [src: introducing-langchain-labs]. 모델은 매 분기 leapfrog하지만, 더 빠르게 그리고 더 안전하게 프로덕션에 닿는 능력 — 그것이 다음 20년의, 이번엔 몇 년이 아니라 몇 달 단위로 복리화되는 [src: model-neutrality] 경쟁축이다.

## 부록 (Appendix)

> 본 부록은 본문의 단일 벤더 서술을 교정하고, 독자가 "우리 워크로드에 agent-native managed가 맞는가"를 스스로 판정할 수 있는 도구를 제공한다. 부록 A·B의 시장 주장 다수는 로컬 코퍼스 근거가 약하므로 명시적으로 hedge했다 — **채택 전 각 제품 공식 docs로 사양·가격을 반드시 재확인하라.**

### 부록 A. 대안 지형 — agent-native managed는 LangChain만이 아니다

LangGraph Platform/LangSmith는 agent-native managed 런타임의 한 선택지일 뿐, 유일한 답이 아니다. 인접·경쟁 지형을 카테고리별로 정리한다. (아래 모든 행은 **업계 일반 지식**이며 정확한 기능·SLA·가격은 공식 docs 확인이 필수다.)

| 제품 / 카테고리 | managed로 제공하는 것 | agent-native 관점 강점 | 공백 / 주의 |
|---|---|---|---|
| **AWS Bedrock AgentCore** (러닝 케이스 채택) | agent 런타임·메모리·게이트웨이·아이덴티티·observability를 managed로 | 세션 격리 microVM, IAM 통합, 장기 실행 agent 1급 지원 | AWS 종속, agent 프레임워크는 별도 결정 필요 |
| **Temporal / Inngest / Restate** | durable execution workflow 엔진(재시도·상태 영속·타임아웃) | 크래시 안전 orchestration의 검증된 토대 | **agent 특화 아님** — HITL·스트림·LLM 루프는 직접 구축 |
| **Modal / Daytona / Runloop / E2B** | 코드 실행 sandbox(격리 컴퓨트, 빠른 스폰) | agent의 도구 실행·코드 인터프리터 격리에 최적 | sandbox만 제공 — 런타임·상태·평가는 범위 밖 |
| **Vercel Workflow DevKit / Cloudflare Agents·Durable Objects** | durable serverless(pause/resume, 엣지 영속 상태) | 서버리스 비용 모델, 엣지 지연·확장성 | 생태계 종속, 무거운 멀티 agent 패턴은 미성숙할 수 있음 |
| **OpenAI Agents·Assistants / Google Vertex Agent Builder** | 모델+agent 오케스트레이션 일체형 플랫폼 | 자사 모델과 긴밀 통합, 빠른 시작 | **클라우드·모델 종속**, 포터빌리티·커스텀 harness 제약 |

**AWS Bedrock AgentCore** — 러닝 케이스 [AWS Deep Insight]가 로컬 개발에서 프로덕션까지 실제로 운영한 제품으로, agent 런타임 자체를 managed로 제공한다. microVM 세션 격리와 AWS 아이덴티티 통합이 강점이나, agent 프레임워크 선택은 여전히 사용자 몫이다. (업계 일반 지식 — 채택 전 공식 docs로 사양·가격 확인 필수.)

**Temporal / Inngest / Restate** — durable execution의 사실상 토대지만 LLM 루프·HITL·스트리밍은 내장하지 않는다. 이미 이 위에 워크플로 플랫폼을 운영 중이라면 agent를 그 위에 얹는 편이 합리적일 수 있다. (업계 일반 지식 — 공식 docs 확인 권장.)

**Modal / Daytona / Runloop / E2B** — agent가 생성한 코드·도구 호출을 안전히 격리해 실행하는 sandbox 계층이며, 런타임/상태/평가는 다른 컴포넌트로 채워야 한다 [src: the-two-patterns-by-which-agents-connect-sandboxes]. (업계 일반 지식 — 공식 docs 확인 권장.)

**Vercel Workflow DevKit / Cloudflare Agents·Durable Objects** — durable serverless로 pause/resume·영속 상태를 서버리스 비용 모델로 제공한다. 엣지 지연·자동 확장이 매력적이나 무거운 멀티 agent 토폴로지는 검증 사례가 적다. (업계 일반 지식 — 공식 docs 확인 권장.)

**OpenAI Agents·Assistants / Google Vertex Agent Builder** — 자사 모델과 결합된 일체형 플랫폼으로 시작이 빠르지만, 클라우드·모델 종속과 커스텀 harness 제약이 트레이드오프다. (업계 일반 지식 — 공식 docs 확인 권장.)

**결론: 정답은 워크로드에 달렸다.** durable orchestration이 핵심이면 Temporal 계열, 코드 실행 격리가 핵심이면 sandbox 계열, agent 루프·HITL·평가까지 일관된 managed가 필요하면 LangGraph Platform/AgentCore 계열이 후보다. 단일 벤더가 모든 축에서 최적인 경우는 드물다.

### 부록 B. agent-native managed를 *쓰지 말아야* 할 때 — 의사결정 가이드

managed agent 런타임은 만능이 아니다. 아래 중 하나라도 강하게 해당하면 채택을 재고하라.

- [ ] **(1) 단발 stateless LLM 호출 / 단순 RAG Q&A** — 멀티턴 루프·durable state·HITL이 없다면 agent 런타임의 핵심 가치를 쓰지 못한다. 일반 서버리스 함수 + 벡터 검색이 더 싸고 단순하다.
- [ ] **(2) 저빈도 / 배치성 워크로드** — 하루 몇 번 도는 작업에 상시 런타임·세션 인프라는 과투자다. 크론 + 큐로 충분한 경우가 많다.
- [ ] **(3) 규제·데이터 주권으로 self-host가 강제됨** — 단, **오픈 런타임(LangGraph 등)은 self-host가 가능**하므로 "managed 거부 = 프레임워크 거부"가 아님에 유의하라. managed *서비스*만 제외하고 오픈 런타임을 직접 호스팅하는 절충안이 존재한다.
- [ ] **(4) 비용 역전 임계점** — 트래픽이 커지면 managed 프리미엄이 직접 운영 인건비를 초과하는 손익분기가 온다. 예상 호출량·세션 시간으로 managed 단가 vs (인프라+SRE 인건비)를 추정해 교차점을 계산하라.
- [ ] **(5) 기존 Temporal/K8s 투자가 크고 durable execution을 이미 보유** — 팀이 이미 크래시 안전 orchestration을 운영 중이라면, agent 루프만 그 위에 얹는 편이 새 런타임 도입보다 총비용이 낮을 수 있다.

> 위 5개 중 0~1개 해당이면 managed 검토가 합리적, 2개 이상이면 일반 서버리스·self-host·기존 플랫폼 재사용을 먼저 비교하라.

### 부록 C. 용어집 (Glossary)

| 용어 | 한 줄 정의 |
|---|---|
| **Harness** | 모델을 둘러싸 도구·메모리·제어 루프를 엮는 실행 골격 [src: how-to-build-a-custom-agent-harness] |
| **Durable Execution** | 크래시·재시작에도 진행 상태가 보존되어 중단 지점부터 재개되는 실행 모델 [src: fault-tolerance-in-langgraph] |
| **Checkpointer** | 각 단계의 상태 스냅샷을 영속화해 재개·시간여행을 가능케 하는 컴포넌트 |
| **thread_id** | 하나의 대화/세션 상태 계열을 식별하는 키 |
| **super-step** | 한 번에 진행되는 그래프 실행 단위(노드 묶음의 원자적 전진) |
| **Delta Channels** | 상태 전체가 아닌 변경분(delta)만 전파하는 런타임 채널 [src: delta-channels-evolving-agent-runtime] |
| **microVM** | 컨테이너보다 강한 커널 수준 격리를 빠른 부팅으로 제공하는 경량 VM |
| **Sandbox** | agent의 코드·도구 실행을 격리하는 컴퓨트 환경 [src: the-two-patterns-by-which-agents-connect-sandboxes] |
| **Auth Proxy** | sandbox의 네트워크 접근을 자격증명 노출 없이 중개·통제하는 프록시 [src: introducing-langsmith-sandboxes-secure-code-execution-for-agents] |
| **HITL** | Human-in-the-loop — 실행 중 사람 승인·개입 지점 |
| **interrupt() / Command(resume)** | 그래프를 멈춰 승인 받고(interrupt) 재개(resume)하는 HITL 프리미티브 |
| **Double-texting** | 이전 응답 완료 전 사용자가 새 입력을 보내는 동시성 상황 |
| **Agent Stream (channel×namespace)** | 채널과 네임스페이스로 구분되는 실시간 출력 스트림 |
| **Middleware hook** | harness 동작을 가로채 커스터마이즈하는 확장점 [src: how-middleware-lets-you-customize-your-agent-harness] |
| **RetryPolicy / error_handler** | 노드 실패 시 재시도·오류 처리 전략 [src: fault-tolerance-in-langgraph] |
| **Store (namespace memory)** | 네임스페이스로 구획된 장기 메모리 저장소 |
| **on-behalf-of authorization** | agent가 사용자 권한으로 외부 자원에 접근하는 위임 인가 |
| **Trace** | 실행의 단계별 입력·출력·도구 호출 기록 |
| **Eval (online/offline)** | 운영 트래픽 기반(online) 또는 데이터셋 기반(offline) 품질 평가 [src: agent-observability-powers-agent-evaluation] |
| **LLM-as-judge** | 출력 품질을 LLM이 채점하는 평가 방식 |
| **PTC (Programmatic Tool Calling)** | 도구 호출을 자연어가 아닌 코드로 프로그래밍 [src: give-your-agents-an-interpreter] |
| **MCP** | Model Context Protocol — 도구·자원을 모델에 연결하는 개방 프로토콜 |
| **A2A** | Agent-to-Agent — agent 간 상호운용 통신 프로토콜 |
| **Agent Protocol** | agent 실행·배포의 표준 인터페이스 규약 |
| **Context Engineering** | 컨텍스트 윈도에 무엇을 어떻게 담을지 설계하는 작업 |
| **Context Rot** | 컨텍스트가 길어질수록 관련성·정확도가 저하되는 현상 |

### 부록 D. 출처 & 인용 규약

- **러닝 케이스 1차 출처**: AWS Machine Learning Blog, *"하네스 엔지니어링으로 본 Deep Insight – 로컬 개발에서 프로덕션 운영까지의 설계 여정"*(Part 3), Yoonseo Kim 외, 2026-04-22, Amazon Bedrock AgentCore. 본문·부록에서 **[AWS Deep Insight]** 로 축약 인용한다.
- **LangChain 코퍼스 인용**: 본문에서 **[src: \<slug\>]** 로 표기하며, slug는 `langchain.com/blog/<slug>` URL에 대응한다(예: `[src: delta-channels-evolving-agent-runtime]` → `langchain.com/blog/delta-channels-evolving-agent-runtime`).
- **hedge 규약**: 추측·일반 지식 기반 주장은 "(업계 일반, 공식 docs 확인 권장)"처럼 명시적으로 표시한다. 단정하지 않는다.

> **마케팅성 수치 disclaimer.** 본문에 등장하는 일부 성능 수치 — 예: 프롬프트 인젝션 성공률 84.30%, trace 접근 후 eval 17%→92% 개선, harness profile 12~20점 향상 — 는 **단일 출처(주로 벤더 자체 블로그·러닝 케이스)의 "주장"이며 독립적 제3자 벤치마크가 아니다.** 측정 조건·표본·비교 기준이 공개되지 않은 경우가 있어 재현성이 보장되지 않는다. 의사결정에 인용할 때는 "출처 주장"임을 반드시 병기하고, 가능하면 자체 워크로드로 재측정해 검증하라.
