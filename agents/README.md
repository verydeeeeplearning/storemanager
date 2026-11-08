# Store OS Agent Server 프로젝트

PLAN76 P1의 로컬 합성 평가 진입점입니다. 기존 제품의 `/tick`과 worker 진입은 유지합니다.

| graph | 재사용하는 조립 |
|---|---|
| manager | `build_manager_agent` |
| patrol | `build_patrol_agent` |
| concierge | `build_concierge_agent` |
| dossier | `FrozenPinDossierGraphs` |
| replay | 기존 평가 서버의 `make_graph`와 `build_readonly_replay_graph` |

`langgraph.json`은 5개 factory를 등록합니다. 기본 인증은 모든 요청을 401로 거절하며, 기본 공급자는 없습니다. lifespan은 공급자 없는 서버의 기동을 거절합니다. P3 인증과 P4 HTTP 포트를 연결하기 전에는 실제 자료나 운영 자격 증명으로 실행하지 않습니다. 합성 시험은 `test/support/plan76_server.py`의 별도 인증과 명시적 대역 조립을 사용합니다.

## 조립 계약

서버의 composition root가 `configure_graph_provider`로 공급자를 설치합니다. 공급자는 인증된 tenant·매장·접수자, 접근 종류, thread를 받고 해당 Bindings를 반환합니다. 요청 설정으로 공급자·모듈 경로·모델 이름·DB 주소를 선택하지 않습니다. 공급자와 인증된 범위가 다르거나 실행 thread가 없으면 graph를 실행하지 않습니다.

manager·patrol·concierge는 기존 순서의 `RunAuthorityMiddleware`를 사용합니다. 다른 확인 함수를 가진 가드는 덮어쓰지 않습니다. 기존 middleware·도구 schema·하위 Agent·권한·호출 한도를 같은 builder에 넘깁니다. 일반 목적 하위 Agent를 추가하지 않습니다.

dossier는 기존 부모 권위·policy·prompt/skill 해시·출력 schema·lease 검사를 사용합니다. 기존 포트의 문자열과 UUID 식별자를 같은 의미로 비교합니다. 서버 진입에서는 부모의 tenant·매장·접수자도 비교하고, `DossierProjectionGuard`로 HTTP 입력이 job에 고정된 projection과 같은지 검사합니다. 원래 builder의 기본 조립에는 이 추가 진입 가드가 붙지 않습니다.

replay는 기존 `configure_replay_server`를 함께 구성해야 합니다. 현재 멤버십·원천·일회용 표 검사를 우회하지 않습니다. 신원과 실행 여부는 `ServerRuntime`에서 넘기며 요청의 동명 설정을 사용하지 않습니다.

## 입력과 저장

manager·replay의 최초 입력은 기존 `manager_agent_initial_input`으로 배포된 skill을 담습니다. dossier 입력은 기존 `_projection_input(job)`의 고정 projection입니다. P1 시험에서는 신뢰된 합성 호출자가 이 입력을 만듭니다. 외부 사용자의 입력 접수와 channel 제한은 P3의 대상입니다.

checkpointer는 `None`으로 조립하고 Agent Server가 붙입니다. concierge의 인자는 계속 필수이며, 직접 실행에서는 saver를 명시해야 합니다. 실제 로컬 서버에서 승인 대기 checkpoint·재개·반복 재개를 확인합니다.

서버가 나중에 주입한 saver에는 `ManagerCheckpointSerializer`가 자동으로 적용되지 않습니다. 기존 builder에 saver를 직접 넘기는 저장 전 가림과 다릅니다. P1은 이 차이를 시험으로 보존하며, P2의 암호화·저장 표면·기한 접근 차단과 P7의 trace 가림을 완료한 것으로 표시하지 않습니다.

장기 store(H8)는 미결입니다. P1에서는 기존 container/backend의 의미를 합성 메모리 포트로 대조합니다. 서버가 주입한 store와 도구 closure가 참조하는 store의 운영 결합은 P2·P4에서 정합니다.

## 검증

설치본은 잠금 파일의 API 0.13.3, SDK 0.4.2, Deep Agents 0.7.5, LangGraph 1.2.11을 사용했습니다. 공유 가상환경 대신 `tmp/plan76-p1-20261103/venv`에 같은 잠금 파일로 설치했습니다. 개발 버전 후보나 새 의존성을 채택하지 않았습니다.

- `test/unit/agents/test_server_graph_factories.py`: 원래 builder와의 조립 대조, 범위·공급자·중지·읽기 전용 경계입니다.
- `test/integration/agents/test_plan76_local_server.py`: 명시적으로 띄운 loopback 합성 서버의 schema·실행·checkpoint·재개·실패·복구입니다. 기본 전체 검사에서는 별도 서버가 없으면 건너뜁니다.
- 결과와 trace: [P1 검증 기록](../docs/release/plan76/p1/REPORT_p1_20261103.md).

factory의 `ServerRuntime` 주입과 서버 관리 persistence는 [공식 factory 가이드](https://docs.langchain.com/langsmith/graph-rebuild), [공식 Agent Server 설명](https://docs.langchain.com/langsmith/agent-server) 및 설치본을 대조했습니다.
