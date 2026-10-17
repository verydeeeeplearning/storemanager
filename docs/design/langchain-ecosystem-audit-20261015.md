# LangChain 생태계 최신성·활용 점검

기준일: 2026-10-15, Asia/Seoul · 대상: Store OS 재설계 v3.2와 W 설치본·연결 코드

## 1. 판정

**현재 설계의 기반 선택은 최신 공식 구조와 맞습니다. 다만 설치본은 최신 안정 배포보다 뒤에 있고, 최근 기능을 제품 계약에 연결하는 설계가 일부 빠져 있습니다.** “최신 LangChain 생태계 기술을 모두 활용하고 있다”는 판정은 할 수 없습니다.

LangGraph의 내구 실행 위에 LangChain·Deep Agents를 조합하고, 목표·위임·도메인 원장·외부 효과는 Store OS가 맡는 방향을 유지합니다. 새 범용 Agent 엔진으로 전면 교체할 근거는 찾지 못했습니다. 최근의 업무별 도구 지연 로딩, 문맥 압축·복원, 하위 Agent 문맥 모드, 예외 승인 재개를 현재 구조에 맞춰 검토하는 것이 우선입니다. [Deep Agents 공식 개요](https://docs.langchain.com/oss/python/deepagents/overview)

이번 점검은 문서·소스·설치 API·공개 release에 근거합니다. 제품 Agent를 실행하거나 실제 trace 내용을 새로 조회하지 않았습니다. 따라서 자율 운영 성공률, 현재 장애의 실행 원인, 최신 패키지 조합의 호환성은 미검증입니다. 기존 v3.2의 미선택 리뷰 12건도 해결 처리하지 않습니다.

## 2. 조사 범위와 증거

- 설계: [전체 재설계](store-os-autonomous-redesign-20261015.md), [기능 계약](store-os-autonomous-feature-contracts-20261015.md), [전환 계획](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md).
- 구현 기준: 최신 공통 W 작업 트리입니다. P의 미통합 F031 전체 구현이나 배포된 API·worker의 설치본까지 검사한 결과는 아닙니다.
- 설치 확인: W에서 `uv run --no-sync`로 배포 메타데이터와 API signature·일부 소스를 읽었습니다. `pyproject.toml`, `uv.lock`, 설치본을 구분했습니다. 의존성 설치·갱신은 하지 않았습니다.
- 최신 배포: 각 패키지의 PyPI JSON에서 2026-10-15 한국 시각 종료 이전에 업로드된 비철회·비사전배포 버전을 비교했습니다. 표의 최신값은 조회 당시 공개된 배포이며 이후 같은 날 추가 배포를 예측하지 않습니다.
- 공식 문서: LangChain 문서·프로젝트 GitHub release를 직접 조회했습니다. Context7과 codebase graph 조회 도구는 이 세션에 없어 공식 웹과 소스 검색으로 대체했습니다. 일부 문서의 옛 URL은 이동하거나 조회에 실패했으며 실제 확인한 문서만 근거로 사용했습니다.
- [설치·최신 버전·API·입력 hash 증거](../release/plan71/runs/langchain-ecosystem-audit-20261015-evidence.json)에 조회 시각, 출처, 현재 의존성 조건과 검증 범위를 남겼습니다. 모델 호출·외부 효과·DB 변경·배포는 없습니다.

## 3. 설치본과 최신 안정 배포

아래 대상은 모두 W의 설치본과 `uv.lock`이 일치했습니다. 최신값은 각 패키지의 공식 배포 메타데이터에서 확인했습니다.

| 패키지 | W 설치·lock | 조회 당시 최신 안정 배포 | 판단 |
|---|---|---|---|
| [langchain](https://pypi.org/pypi/langchain/json) | 1.3.15 | 1.4.6 | 새 per-call interrupt 등 차이 |
| [langchain-core](https://pypi.org/pypi/langchain-core/json) | 1.5.4 | 1.6.10 | 최신 상위 패키지의 요구 버전과 차이 |
| [langgraph](https://pypi.org/pypi/langgraph/json) | 1.2.11 | 1.2.15 | checkpoint·재개 관련 수정 검토 필요 |
| [langgraph-checkpoint](https://pypi.org/pypi/langgraph-checkpoint/json) | 4.1.1 | 4.3.0 | 최신 LangGraph·Postgres 어댑터와 함께 확인 |
| [langgraph-checkpoint-postgres](https://pypi.org/pypi/langgraph-checkpoint-postgres/json) | 3.1.0 | 3.2.0 | 기존 checkpoint 자료의 호환성 검증 필요 |
| [langgraph-prebuilt](https://pypi.org/pypi/langgraph-prebuilt/json) | 1.1.0 | 1.1.0 | 최신과 일치 |
| [deepagents](https://pypi.org/pypi/deepagents/json) | 0.7.5 | 0.7.25 | 정확 버전 고정 중. 새 Skills·복원 관련 기능 차이 |
| [langsmith](https://pypi.org/pypi/langsmith/json) | 0.10.18 | 0.14.8 | 정확 버전 고정 중. Deep Agents 최신 요구와 차이 |
| [langchain-deepseek](https://pypi.org/pypi/langchain-deepseek/json) | 1.1.0 | 1.1.1 | 모델 gateway와 도구 호출 회귀 확인 대상 |
| [langchain-openai](https://pypi.org/pypi/langchain-openai/json) | 1.5.0 | 1.7.2 | 전이 의존. OpenAI Decisions 전용 SDK 경로와 구별 |
| [langchain-mcp-adapters](https://pypi.org/pypi/langchain-mcp-adapters/json) | 0.3.0 | 0.3.2 | 현재 검토된 MCP 연결의 호환성 확인 대상 |
| [langchain-tavily](https://pypi.org/pypi/langchain-tavily/json) | 0.2.18 | 0.2.18 | 최신과 일치 |

최신 Deep Agents 0.7.25는 `langchain>=1.4.5`, `langchain-core>=1.6.10`, `langsmith>=0.14.8`을 요구합니다. 현재 `langsmith==0.10.18` 고정과 그대로 병용할 수 없습니다. LangChain 1.4.6은 `langgraph>=1.2.12,<1.3.0`, LangGraph 1.2.15와 Postgres 3.2.0은 checkpoint 4.3.0 이상을 요구합니다. 한 패키지 번호만 바꾸는 업데이트로 계획하지 않습니다. provider 전이 의존까지 포함한 resolver 결과는 아직 검증하지 않았습니다. [Deep Agents 메타데이터](https://pypi.org/pypi/deepagents/json), [LangChain 메타데이터](https://pypi.org/pypi/langchain/json), [LangGraph 메타데이터](https://pypi.org/pypi/langgraph/json)

### 3.1 최근 변경 중 제품과 관련 있는 내용

| 공식 변경 | Store OS에 주는 의미 |
|---|---|
| Deep Agents 0.7.22: skill을 읽을 때 관련 도구를 로딩 | 기능 확대 때 모든 도구를 처음부터 모델에 넣지 않고 업무별로 노출할 수 있음. 현재 0.7.5 API에는 이 도구 인자가 없음 |
| Deep Agents 0.7.23: pinned skills, 하위 Agent별 SkillsMiddleware 수정 | 항상 필요한 절차와 선택 절차, 하위 Agent별 도구·문맥을 구분할 후보 |
| Deep Agents 0.7.24: 요약 호출의 context overflow 복구, async fork 지원 | 장기 실행 압축·복구 및 하위 Agent 문맥 전달의 회귀 확인 대상 |
| Deep Agents 0.7.25: filesystem symlink 해석 전후의 권한 검사 | 실제 FilesystemBackend를 사용하는 경로의 영향 확인 필요. 현재 확인한 매니저의 State/Store/CompositeBackend만으로 해당 취약 경로에 노출됐다고 단정하지 않음 |
| LangChain 1.4.6: 호출별 HITL interrupt 선택 기능 | 병렬 도구 중 예외 승인이 필요한 호출을 별도로 재개하는 후보. 정상 위임 업무의 건별 승인을 늘리는 용도로 쓰지 않음 |
| LangGraph 1.2.15: checkpoint·cached writes·interrupt·DeltaChannel 관련 수정 | 현재 재개·분기·압축·중단 경로에 해당하는 수정만 영향 확인. release 목록 자체는 현재 버그 발생 증거가 아님 |

근거: [Deep Agents 0.7.22](https://github.com/langchain-ai/deepagents/releases/tag/deepagents%3D%3D0.7.22), [0.7.23](https://github.com/langchain-ai/deepagents/releases/tag/deepagents%3D%3D0.7.23), [0.7.24](https://github.com/langchain-ai/deepagents/releases/tag/deepagents%3D%3D0.7.24), [0.7.25](https://github.com/langchain-ai/deepagents/releases/tag/deepagents%3D%3D0.7.25), [LangChain 1.4.6](https://github.com/langchain-ai/langchain/releases/tag/langchain%3D%3D1.4.6), [LangGraph 1.2.15](https://github.com/langchain-ai/langgraph/releases/tag/1.2.15).

## 4. 현재 설계·구현과 공식 기능의 대응

| 영역 | 확인한 현재 상태 | 판정과 보완 방향 |
|---|---|---|
| Agent 실행 구성 | [단일 조립](../../src/infrastructure/agents/deep_agent_assembly.py)은 `create_deep_agent`를 사용. 일부 [dossier 경로](../../src/infrastructure/agents/dossier_graph_seam.py)는 `create_agent`와 `ToolStrategy` 사용 | 적합. 새 루프·출력 파서를 만들 이유 없음 |
| 내구 실행 | [tick driver](../../src/infrastructure/agents/tick_driver.py)는 `Command(resume=...)`, checkpoint와 `durability="sync"` 사용 | 적합. checkpoint가 외부 주문·결제와 원자적이라는 뜻은 아님. v3.2의 outbox·대사 경계 유지 |
| 계획 | v3.2는 목표·계획 원장과 Todo를 구분. 현재 조립에서 `TodoListMiddleware`를 명시적으로 사용하지 않음 | 공식 0.7의 Todo 선택화와 일치. Todo가 없다는 이유로 비자율 Agent로 판정하지 않음 |
| Skills | [매니저 조립](../../src/infrastructure/agents/manager_agent.py)이 주 Agent와 지정 하위 Agent에 Skills 경로 제공 | 이미 사용 중. 최신 도구 지연 로딩은 별도 확장 후보 |
| 메모리·문맥 | [전용 기억 use case](../../src/application/use_cases/manager_memory.py)와 매 호출 문맥 주입 사용. [backend](../../src/infrastructure/agents/persistence/backend.py)는 State/Store/Composite 조합 | 앱에 맞는 분리가 타당. 내장 `memory=`를 쓰지 않는 것 자체는 결함 아님. 정정·철회·검색·예산의 계약이 핵심 |
| 요약·offload | 설치된 `create_deep_agent`는 기본 summarization을 조립. 제품은 gateway 모델과 backend 전달 | 기능은 존재. 제품 모델의 문맥 한도·압축 입력·후속 접근·호출 비용 계약은 더 구체화 필요 |
| 하위 Agent | 지정 조사 Agent, 상속 검사, GP 제외, 권한·도구 범위 검사 존재 | 통제된 위임 방향 적합. 최신 isolated/fork/async 기능의 사용 여부는 별도 판단 |
| 동적 Decision | v3.2에 공통 도구로 질문·후보·기준을 runtime에 구성하는 계약 존재 | 방향 적합. 생성 모델 동적 선택 기능이나 범용 도구 선택기만으로 대체할 수 없음 |
| 모델·도구 한도 | 자체 `ModelCallBudget`, `RunawayBrakeMiddleware`와 도메인 예산 사용 | 표준 호출 수 제한과 중복되는 부분은 비교하되, 전체 목표의 돈·병렬 예약·현재 실행 권한은 별도 도메인 책임 |
| 관측·평가 | 명시 exporter와 단일 sink 규약, v3.2 전체 경로·결과·단계 평가 설계 | 공식 평가 방향과 일치. 새 실제 trace·내용 대조가 없으므로 작동 검증 완료는 아님 |

공식 근거: [문맥 관리](https://docs.langchain.com/oss/python/deepagents/context-engineering), [Skills](https://docs.langchain.com/oss/python/deepagents/skills), [Memory](https://docs.langchain.com/oss/python/deepagents/memory), [표준 middleware](https://docs.langchain.com/oss/python/langchain/middleware/built-in), [복합 Agent 평가](https://docs.langchain.com/langsmith/evaluate-complex-agent).

## 5. 후속 설계·구현에서 구체화할 항목

이 절은 이번 점검의 제안입니다. 제품 코드 변경이나 기존 리뷰의 해결 판정은 아닙니다. 현재 R0~R5에 연결하며 별도 범용 엔진이나 실행 대장을 추가하지 않습니다.

### ECO-01 — 호환되는 패키지 묶음과 재개 자료의 전환

**연결: R0, 실행 기반 변경 전.** 최신 묶음의 dependency resolution과 기존 checkpoint·장기 실행 자료의 읽기·재개·rollback을 함께 확인합니다. W의 공유 환경을 즉석 갱신하지 않고 격리된 환경에서 비교합니다.

[조립 코드](../../src/infrastructure/agents/deep_agent_assembly.py)는 `_check_fs_permission` 같은 private API를 참조합니다. 공개 설정으로 전환할 수 있는지 검토하고, 당장 유지하면 정확 버전과 호환 센서를 둡니다. 부모 guard·하위 Agent guard·기본 도구 제외·`ToolStrategy`·gateway의 실제 tool schema 전달이 보존돼야 합니다.

확인할 대표 장면은 기존 checkpoint 재개, 중단된 도구 호출, 병렬 하위 결과, 요약 후 다음 호출, 이미 시작한 outbox 효과의 대사입니다. 최신 release를 설치했다는 이유로 기존 성공 판정을 승계하지 않습니다.

### ECO-02 — 기능 확장에 맞춘 업무별 도구 로딩

**연결: R2와 R3/R4 기능 확대.** 기존 `CapabilityBinding`과 승인된 업무 Skills를 최신 Skills 도구 resolver에 연결하는 방식을 우선 비교합니다. skill의 도구명은 서버의 검토된 도구로 해석하고 매장·역할·현재 위임·지원 환경으로 제한합니다.

공식 기능은 skill을 읽은 뒤 도구를 노출하고, 관련 읽기 문맥이 압축되면 도구가 다시 비활성화될 수 있습니다. 따라서 필요한 skill 재조회와 실행 직전 권한 검사를 함께 설계해야 합니다. 도구가 보이는 것과 실행 권한이 있다는 것을 합치지 않습니다. [Skills 도구 로딩·runtime resolver](https://docs.langchain.com/oss/python/deepagents/skills)

현재 0.7.5 `SkillsMiddleware` signature는 `backend`, `sources`, `system_prompt`이며 최신 예제의 `tools=`가 없습니다. 설치본을 그대로 둔 채 최신 예제를 복사하면 안 됩니다. 업데이트 전에는 현재 도구 필터와 표준 middleware 확장점을 사용하고 별도 범용 registry를 만들지 않습니다.

비교 지표는 도구 선택 오류, 누락 대안, 문맥 토큰, 첫 유효 행동 지연, 성공 비용입니다. 동일 목표라도 매장 조건에 따라 필요한 도구와 질문이 달라지고, 도구 로딩 때문에 새 점주 승인이 생기지 않는지 확인합니다.

### ECO-03 — 문맥 압축을 제품 메모리·권한·예산에 연결

**연결: R1, R2.** 요약은 이미 내장돼 있습니다. 중복 요약기를 만들기보다 실제 gateway 모델의 context profile 또는 명시 임계값, 보존할 내용, 원문 offload 위치, 재조회 권한, 비용·trace를 확정합니다.

현재 `GatewayBoundModel`은 별도 profile 값을 설정하는 코드가 확인되지 않으며 기반 `BaseChatModel.profile` 기본값은 `None`입니다. 설치된 요약 기본값 함수는 profile이 없으면 170,000-token trigger와 최근 6개 메시지 보존으로 내려갑니다. 이것이 실제 현재 모델 한도에 맞는지 검증해야 합니다. 이번 조사에서 context overflow가 실제 발생했다고 확인한 것은 아닙니다. [공식 문맥 압축 기본값](https://docs.langchain.com/oss/python/deepagents/context-engineering)

현재 규칙·권한·미완 약속·목표 결과 기준은 요약문에만 맡기지 않고 정본에서 다시 읽습니다. 압축과 원문 offload에도 v3.2의 실제 입력 lineage·파생 ACL·삭제·철회 규칙을 적용합니다. 요약을 위한 내부 모델 호출도 gateway 비용·정책·trace를 통과하는지 실제 경로로 확인합니다. 도메인 예산 원장과 단순 모델 호출 수는 구분합니다.

인수에는 긴 대화, 큰 도구 결과, 요약 직전 규칙 철회, offload 자료 권한 회수, 압축 후 미완 업무 재개를 포함합니다. 이 결과를 보기 전까지 문맥·기억 성능을 개선했다고 보고하지 않습니다.

### ECO-04 — 예외 승인과 중단·재개를 현재 API에 맞춤

**연결: R1, R2의 예외 처리.** 명확한 지속 위임 안의 업무는 자동으로 진행한다는 제품 원칙을 유지합니다. 실제로 사람에게 새 선택을 받아야 하는 예외에만 HITL을 사용합니다.

공식 per-call interrupt는 LangChain 1.4.6 이상에서 `interrupt_mode="per_call"`로 선택합니다. 현재 설치본의 HITL 생성자는 `interrupt_on`, `description_prefix`만 받습니다. 도입 시 기존 순서 기반 decisions와 interrupt ID 기반 resume의 차이, 병렬 호출, 수정된 인자 재검사, 중단 전 효과의 멱등성을 함께 검토합니다. 자동 업그레이드나 즉시 채택을 뜻하지 않습니다. [공식 HITL](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)

### ECO-05 — 필요한 하위 Agent 방식만 선택

**연결: R2/R4 조사 작업.** 현재의 제한된 조사 하위 Agent를 기본으로 유지합니다. 최신 문서는 isolated와 부모 대화를 잇는 fork를 구분하고, async에는 시작·상태 조회·수정·취소 및 배포 구조를 제공합니다. 부모 대화 전체를 넘기는 fork는 실제 입력 자료의 접근 범위와 비용이 커지므로 항상 유리하지 않습니다. [Subagents](https://docs.langchain.com/oss/python/deepagents/subagents), [Async subagents](https://docs.langchain.com/oss/python/deepagents/async-subagents)

기존 MON-03 worker/job의 tenant 격리·receipt·예산·취소·대사 책임과 공식 async 기능을 비교합니다. 겹치는 실행 메커니즘은 재사용 후보로 삼되, 공식 async 기능이 있다고 이미 검증한 제품 job 원장을 삭제하지 않습니다. parent goal/run·하위 실행·worker attempt의 연결과 완료 후 합류 책임을 명시합니다.

Dynamic subagents, interpreter, Managed Deep Agents, 새 event stream 등은 기능 후보입니다. 현재 목표에 꼭 필요한 것은 아닙니다. 동적 Decision·동적 업무 계획을 구현하기 위해 동적 Agent 생성이나 임의 코드 실행까지 도입할 필요는 없습니다. 추가 권한·운영비·격리와 사용자 결과의 이점이 확인된 경우만 별도로 채택합니다. [Dynamic subagents](https://docs.langchain.com/oss/python/deepagents/dynamic-subagents), [Interpreters](https://docs.langchain.com/oss/python/deepagents/interpreters)

### ECO-06 — 관측·평가의 실행 증거 확보

**연결: R0 및 각 묶음의 종료 조건.** 현재 [생태계 규약](../agents/langchain-ecosystem.md)의 명시 exporter·선택된 단일 sink·본문 투영을 유지합니다. 공식 quickstart의 자동 tracing 설정을 그대로 켜지 않습니다.

공식 Agent 평가는 최종 결과와 전체 경로·단계를 함께 검토할 수 있습니다. 업장별 계획이 달라지는 제품이므로 특정 tool 순서 하나만 정답으로 고정하지 않습니다. 반드시 지켜야 할 권한·효과·결과 조건과 유효한 대안을 평가합니다. [복합 Agent 평가](https://docs.langchain.com/langsmith/evaluate-complex-agent)

대표 입력의 trace를 실제 수신한 뒤 허용된 입력·응답·도구·하위 실행·실제 결과를 대조해야 합니다. 파생 요약과 동적 도구 로딩도 포함합니다. 관측 장애 때문에 업무를 재실행하지 않습니다. 이번 점검은 이를 실행하지 않았으며, Decision 대안의 독립 정답·보정·평가 오염 등 기존 미결 지적을 최신 SDK 도입으로 해결했다고 처리하지 않습니다.

## 6. 로컬 스킬과 공식 설치본의 차이

이 세션에서 읽은 `ecosystem-primer`, `langchain-dependencies`, `deep-agents-core`는 탐색을 돕지만 일부 설명은 현재 설치본·공식 문서와 다릅니다.

| 로컬 설명 | 이번 확인과 적용 기준 |
|---|---|
| Todo가 기본 제공·항상 포함 | 공식 0.7부터 선택 기능. 필요하면 명시적으로 추가 |
| LangGraph와 Deep Agents 중 하나 선택 | 제품의 실행 계층과 Agent 구성을 나누어 조합 가능. 현재 공식 Deep Agents도 LangGraph 기반 |
| 관측 환경 변수를 항상 설정 | Store OS의 기존 exporter·개인정보·단일 sink 계약을 먼저 적용 |
| 과거 모델 예시·최소 버전을 현재 최적값으로 읽음 | 설치본·공식 release·호환성 검증을 우선. 예시 모델은 제품 채택 근거가 아님 |

공용 스킬 파일 자체는 이번 작업에서 수정하지 않았습니다. 프로젝트 [AGENTS.md](../../AGENTS.md)와 [생태계 지침](../agents/langchain-ecosystem.md)에서 이 점검을 연결해 오래된 설명이 구현 기준이 되는 것을 막습니다.

## 7. 유지할 방향과 다음 순서

1. [제품 철학](../../MEMORY.md)을 장기 기준으로 읽고, 설치 버전과 완료 상태는 이 파일에 영구 규칙으로 복제하지 않습니다.
2. 구현 재개 시 R0에서 최신 호환 묶음과 기존 checkpoint·gateway·관측 경로의 영향을 확인합니다. 정확 버전 변경은 별도 구현 변경으로 검증합니다.
3. R1에서 현재 권한·기억·문맥 압축·복원 계약을 연결합니다. R2에서 업무별 도구 로딩과 동적 판단을 함께 확인합니다.
4. 각 단계는 기존 R0~R5의 대표 업무·실제 trace·결과 인수에 통합합니다. 새 기능 이름을 채택한 수를 제품 완료율로 세지 않습니다.

이번 산출물은 철학의 지속 기록과 기술 점검입니다. v3.2 본문 세 개, 기존 64+7 실행 대장·accepted 상태, 제품 코드, 의존성 파일과 운영 설정은 변경하지 않았습니다.
