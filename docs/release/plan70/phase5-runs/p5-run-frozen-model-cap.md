# 2026-10-09 frozen 모델 호출 한도 결선

읽기 검토에서 실제 매니저 조립이 `context.control.max_turns`를 쓰지 않고 `build_manager_agent`의 기본 모델 호출 상한 400을 사용한다는 것을 확인했습니다. `RunContextResolver`는 저장된 `PolicySnapshot.budget_caps.max_turns`를 제어값으로 복원하지만, 새 조립의 `max_model_calls` 인자에 전달하지 않았습니다.

`src/infrastructure/composition/manager_agent.py`의 실제 `build_manager_agent` 호출에 `min(DEFAULT_MAX_MODEL_CALLS, context.control.max_turns)`를 전달했습니다. 부모 상한은 frozen 정책과 기존 하드 상한 가운데 작은 값입니다. 조사 하위 에이전트는 기존 조립 규칙대로 부모 상한과 하위 상한 20 가운데 작은 값을 상속합니다. 기본 하드 상한 400과 기존 하위 상한 20은 바꾸지 않았습니다.

## RED와 GREEN

신규 `test/unit/infrastructure/test_manager_agent_frozen_cap.py`는 실제 `_drive_manager_agent`, Deep Agent 조립, `AgentGraphDriver`, `GatewayBoundModelFactory`, `StaticModelGateway`를 호출합니다. DB 저장소와 관측은 단위 시험의 대역이며 모델 응답은 고정합니다. 제어값은 실제 `RunContextResolver._control_from_policy`로 frozen 정책에서 복원합니다.

- RED: 수정 전 신규 시험 3건이 모두 실패했습니다. frozen 한도 2에 닿은 부모와 두 조사 하위 에이전트가 추가 모델 응답을 받아 `completed`로 끝났습니다. 실행 시간은 5.40초입니다.
- GREEN: 같은 시험 3건이 4.48초에 통과했습니다. 부모는 provider 2회 뒤, 하위 조사는 부모 1회와 하위 2회 뒤 다음 provider 호출 전에 `budget_exhausted`로 끝납니다. 하위 그래프의 호출 수는 기존 계약대로 부모 그래프의 호출 수와 별도로 셉니다. 전체 토큰과 비용의 합산 한도는 같은 gateway 원장이 유지합니다.
- 실제 정책에서 제어값을 복원하는 준비를 보강한 뒤 기존 manager 조립·runner 시험과 함께 39건이 8.22초에 통과했습니다. 소유 ruff와 composition 소스 1개의 mypy도 통과했습니다.

## 실제 PostgreSQL 회귀 시험

`test/integration/test_manager_agent_composition_pg.py`에 부모·마진 조사·지원사업 조사 3건을 추가했습니다. 실제 tenant policy provider가 한도 2를 run에 얼리고 실제 resolver가 복원합니다. 실제 private source 권한, durable checkpoint, DCM-009, 현재 lease, 모델 예산 PG 정산을 그대로 사용합니다. 한도 뒤 추가 provider 호출이 없고, `completed`나 답변 publication을 만들지 않는지 확인합니다.

기존 성공 흐름 2건과 신규 한도 3건을 포함해 총 5건의 수집을 확인했습니다. 이 작업에서는 PostgreSQL이나 브라우저를 실행하지 않았습니다. 실행과 전체 검증은 coordinator가 맡습니다. 현재 기록은 이 결선 수리의 국소 검증이며 Phase 5 전체 완료를 뜻하지 않습니다.
