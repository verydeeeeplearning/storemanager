# PLAN_70 Phase 4 그래프 묶음(1차) 실행 결과

상태: 항목 1, 2, 3 모두 완료. PG 시험은 실행하지 않았고 재실행 목록을 아래에 적었습니다. 4.0 결정과 다르게 한 것은 없습니다.

표기: 커밋 trailer는 이 세션의 시스템 지침이 정한 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 를 썼습니다(공통 지침의 Opus 5.5 표기와 다릅니다. 실제 실행 모델 기준입니다).

## 커밋 해시

| 항목 | 커밋 | 내용 |
|---|---|---|
| 1 (4.2 + 4.7) | `7575f090` | general-purpose 하위 에이전트와 내장 `execute` 끄기, 단일 조립 함수 |
| 2 (4.3 + 4.8) 전반 | `fcf0f324` | `require_store_scope`, `resolve_store_id` 두 번째 방어, `parts._agent_context` |
| 3 (4.4 + 4.9) 전반 | `3846ed37` | `RunAuthorityMiddleware`, 컨테이너의 `run_guard` 필드와 순서, PG 시험 파일 |
| 2 후반 + 3 후반 | `83514242` | `runtime.py` driver의 매장 검사와 `run_guard` 연결, driver 시험, 기존 시험 1개 단언 수정 |
| 2 PG 시험 | `2675136d` | `test_tick_runtime.py`의 mon03 run에 매장 부여, 매장 없는 run 거부 PG 시험 추가 |

## 잡았던 잠금 (모두 커밋 직후 해제, 마지막 `ls`로 확인)

- 항목 1: `apps`, `ecosystem-test`
- 항목 2 전반: `parts`, `src-infrastructure-agents-context.py`
- 항목 3 전반과 2 후반: `apps`, `container`, `parts`, `runtime`, `tick-driver-test`
- 2 PG 시험: `test-integration-test_tick_runtime.py`
- 마지막 확인: `locks/`에 남은 것은 `declared-surface`, `fakes`, `ports`, `runtime` 이고 모두 `owner.txt`가 `registry-pack` 입니다. 이 담당의 잠금은 없습니다.
- 참고: 공통 지침의 `rm -rf` 명령은 권한 거부되어, 내가 만든 `owner.txt`를 지우고 `rmdir`로 해제했습니다(내용이 이 담당의 것임을 확인한 뒤).

## 항목 1. 4.2 + 4.7 general-purpose 하위 에이전트 끄기 (`7575f090`)

### RED

- `test/unit/agents/test_no_general_purpose_subagent.py`(모듈 전체 `pytestmark = security`), `test/harness/test_deep_agent_single_assembly.py`, 공용 도우미 `test/support/agent_graph_probe.py`.
- 수정 전 실행: 단위 파일 13 failed, 3 passed(통과 3개는 양성 대조군). 핵심 실패 줄:
  - `assert frozenset({'general-purpose'}) == frozenset()` (patrol, concierge, `GatewayBoundModel`, 운영 진입점 `_default_agent_graph` 4조합)
  - `assert frozenset({'a...ral-purpose'}) == {'analyst'}` (analyst를 넘긴 조립)
  - `assert 'execute' not in frozenset({'delete', 'draft', ..., 'execute', ...})` (명령 실행을 지원하는 시험용 백엔드에서 내장 `execute`가 모델에게 보임)
  - `ImportError: cannot import name 'deep_agent_assembly'` (멱등, fail-closed 시험)
- 단일 조립 센서 수정 전: `AssertionError: 단일 조립 파일이 없다` (1 failed, 6 passed. 통과 6개는 위반 소스를 만들어 발화를 보는 대조군).
- 양성 대조군: 맨 `create_deep_agent`(대조군 전용 클래스 `ControlModel`)에서 `{general-purpose}`, 이름 있는 하위 에이전트와 함께면 `{general-purpose, scout}`, `execute`를 지원하는 백엔드(`ShellStateBackend`)에서는 모델이 `execute`를 봅니다. 대조군은 수정 전에도 통과합니다.
- 도우미는 `task` 도구를 두 방법(존재하지 않는 이름으로 호출해 받는 허용 목록, 도구 설명의 에이전트 목록 구간)으로 읽고 둘이 다르면 실패합니다.

### GREEN

- 신설 `src/infrastructure/agents/deep_agent_assembly.py`: `assemble_deep_agent`(src에서 `create_deep_agent`를 부르는 유일한 자리), `harness_profile_key`(문자열 모델은 그 문자열, 모델 객체는 deepagents 조회 순서와 같게 `deepagents._models.get_model_provider/identifier`로 계산), `disable_general_purpose`(키별 멱등 등록, 잠금으로 스레드 안전), `declared_subagent_names`, `assert_no_general_purpose`(조립 직후 `task` 허용 목록에 `general-purpose`가 있으면 `SubagentPolicyError`).
- 프로필: `general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)`, `excluded_tools={"execute"}`(우리 집행 도구는 `agent_execute`라 영향이 없습니다).
- `src/infrastructure/agents/apps.py`의 두 호출을 `assemble_deep_agent`로 교체했고 `create_deep_agent` import를 지웠습니다.
- `test/harness/test_langchain_ecosystem.py`의 `_REQUIRED_SYMBOLS`에 `HarnessProfile`, `GeneralPurposeSubagentProfile`, `register_harness_profile`과 `deepagents._models`의 두 함수를 더했습니다.

### 변이 확인

- `excluded_tools` 제거: `test_the_builtin_execute_tool_is_hidden_from_*` 2개 빨강. 조립 직후 `assert_no_general_purpose` 제거: fail-closed 시험 1개 빨강. `enabled=True`: 12개 빨강. 모두 되돌리고 `cmp`로 확인했습니다.

### 실행한 확인

- `ruff check src test scripts` 통과(그 시점), 바꾼 파일 `ruff format --check` 통과, `mypy` 700개 파일 통과.
- `test_no_general_purpose_subagent.py` + `test_deep_agent_single_assembly.py` + `test_langchain_ecosystem.py`: 38 passed.
- `test/unit/agents test/integration/agents test/e2e/agents`: 962 passed, 27 skipped, 5 failed. 실패 5개는 모두 `test_tick_driver_composition.py`이고 같은 작업 트리에서 예산 묶음이 `runtime.py`를 고치는 중이라 생긴 것으로 이 항목과 무관합니다(이후 다시 돌렸을 때 통과).

### 계획서와 설계에 반영할 내용

- 4.7의 조립 함수는 `apps.py` 안이 아니라 신설 모듈 `src/infrastructure/agents/deep_agent_assembly.py`의 `assemble_deep_agent`입니다. Phase 5 매니저 에이전트는 이 함수를 거쳐야 합니다.
- 현재 운영 백엔드는 `StateBackend` 기본이라 deepagents가 내장 `execute`를 이미 스스로 숨기고 있었습니다(`filesystem.py`의 `supports_execution`). 프로필의 `excluded_tools`는 백엔드가 바뀌어도 숨김이 유지되는 이중 방어이고, 모델 요청에서만 도구를 뺍니다(ToolNode의 `tools_by_name`에는 남습니다).

### 남은 문제

- 4.2 보고서의 선택 시험 8번(dossier와 매니저 intake 그래프에 `task` 도구가 없다는 고정)은 하지 않았습니다. 두 그래프는 `create_agent`라 GP가 생길 수 없습니다.
- `GatewayBoundModel._get_ls_params` 명시 선택안은 하지 않았습니다(키를 모델 객체에서 계산하므로 필요하지 않습니다).
- `deepagents._models`(내부 모듈) 의존이 생겼습니다. `test_langchain_ecosystem.py`가 두 함수의 존재를 먼저 검사하고, 조립 직후 검사가 키 어긋남을 조립 실패로 바꿉니다.

## 항목 2. 4.3 + 4.8 매장 ID 없는 run 거부 (`fcf0f324`, `83514242`, `2675136d`)

### RED

- `test/unit/agents/test_agent_run_requires_a_store.py`(변환 지점, `require_store_scope`, `resolve_store_id`): 수정 전 29 failed, 8 passed(통과 8개는 정상 매장 대조군). 핵심 실패: `Failed: DID NOT RAISE TenantScopeViolationError`(변환 지점에 `None`과 'None', 'null', 'undefined' 대소문자 변형), `AttributeError: module 'src.infrastructure.agents.context' has no attribute 'require_store_scope'`. 빈 문자열과 공백은 HEAD에서도 `InvalidIdentifierError`로 거절되지만 기대 예외 종류가 달라 같이 빨강입니다.
- `test/unit/agents/test_agent_driver_refuses_a_storeless_run.py`(driver): 수정 전 10 failed, 1 passed. 실패 줄: `assert harness.researched == []`(조사 착수가 이미 일어남), `DID NOT RAISE`. 검사 항목은 조사 착수, 추적 기록, 체크포인터 연결, 그래프 조립, 그래프 구동이 모두 0건인지입니다.
- PG(미실행): `test/integration/test_tick_runtime.py::test_a_storeless_run_is_refused_before_it_reaches_the_model`(`TenantScopeViolationError`가 로그에 있고 `ModelCallBlocked`가 없음).

### GREEN

- `src/infrastructure/agents/context.py`: `require_store_scope(identity) -> StoreId`(없음, 공백, 'none'/'null'/'undefined' 전체 일치(대소문자 무시)면 `TenantScopeViolationError`), `resolve_store_id`의 두 번째 방어(`_refuse_placeholder`). 'None-Mart', 'nullable.store' 같은 정상 이름은 막지 않습니다(시험으로 고정).
- `src/infrastructure/composition/parts.py`의 `_agent_context`가 `require_store_scope`를 부릅니다.
- `src/infrastructure/composition/runtime.py` driver 클로저: '명시 주입 필수' 검사 뒤, `research_for(ctx, scope)` 바로 앞에서 `require_store_scope(ctx.identity)`를 부릅니다. `build_tick_runtime`, `_build_default_agent_driver`는 건드리지 않았습니다.

### 변이 확인

- 자리표시 집합 비우기: 21개 빨강. `_agent_context` 옛 변환으로 복귀: 10개 빨강. driver의 `require_store_scope` 제거: 10개 빨강(조사 착수가 일어남). 모두 되돌리고 확인했습니다.

### 실행한 확인

- 변환 지점 커밋 시점: `test/unit/agents test/integration/agents test/e2e/agents` 1004 passed 27 skipped, 관련 비PG 258 passed.
- driver 커밋 시점: `test/unit/agents test/unit/runtime test/unit/test_composition.py test/unit/api/test_app.py test/unit/deploy test/unit/model test/unit/observability test/unit/test_checkpointer_setup.py test/unit/test_demo_seed_failure_is_loud.py test/unit/test_manager_demo_guard.py test/integration/agents test/e2e/agents test/readiness/test_prod_assembly.py` 2121 passed 28 skipped.

### 계획서와 설계에 반영할 내용

- 설계 §4.11 3번은 사실이지만 범위를 바로잡아야 합니다(보고서 결론 1과 같음). `("store","None")` 칸은 같은 테넌트 안이고, 다른 테넌트로 새지 않습니다.
- Phase 5 선행 조건(D4, 이미 4.0 결정 표에 있음): 소유자·본사의 매니저 메시지 run은 지금 항상 `store_id=None`으로 만들어지므로(`manager_message_run_handoff.py:56-64`), 에이전트 그래프 경로에 올리면 이 거부에 걸립니다. 5.2에서 run 매장을 정해야 합니다.
- 알려진 '비슷한 모양' 두 곳(`run_factory.py:435`의 `thread:{tenant}:{store}:{session}`, `executor_seam.py:153`의 `identity.store_id or ""`)은 건드리지 않았습니다(보고서 A절).

### 남은 문제

- 이미 쓰는 PG 시험 중 매장 없는 run을 운영 `build_agent_tick_driver`로 구동하는 것이 더 있을 수 있습니다. 정적으로 확인한 것은 `test_tick_runtime.py`의 `test_a_mapped_run_reaches_the_model_boundary` 하나(수정함)이고, 나머지는 PG 담당이 재실행으로 확인해야 합니다(아래 목록).

## 항목 3. 4.4 + 4.9 그래프 실행 중 중지 확인 (`3846ed37`, `83514242`)

### RED

- RED-A `test/integration/agents/test_run_authority_middleware.py`(PG 없음): 수정 전 `ModuleNotFoundError: No module named '...middleware.run_authority'`로 수집 실패. 클래스를 만든 뒤 순서 시험 2개가 `TypeError: build_container() got an unexpected keyword argument 'run_guard'`로 실패(동작 시험 6개는 통과).
- RED-B `test/unit/agents/test_tick_driver_run_authority.py`(PG 없음): 수정 전 3 failed, 1 passed(대조군). 실패: `DID NOT RAISE RunStopRequested`, `DID NOT RAISE VersionUnavailable`, `AssertionError: 실행 확인이 1번뿐이다`.
- RED-C `test/integration/test_agent_stop_mid_graph_pg.py`(PG 필요, 미실행): 시험 3개. (1) 도구 실행 중 중지 요청 UPDATE(`manager_case_control._stop_runs`와 같은 열 4개 + `run_version+1`)가 들어오면 모델이 1번만 불리고 `RunStopRequested`로 멈추며 run이 `cancelled`, `stop_consumed_at` 채움. (2) DB를 바꾸지 않는 대조군이 모델 2번, 완료. (3) `run_version`만 올리면 `VersionUnavailable`로 멈추고 완료로 기록되지 않음. 파일은 PG 없이 수집되고 skip됩니다.

### GREEN

- 신설 `src/infrastructure/agents/middleware/run_authority.py`: `RunAuthorityMiddleware(assert_runnable=...)`. `before_model`과 `wrap_tool_call`(모든 도구 호출)이 주입된 함수를 부르고 예외를 가공하지 않습니다. 비동기 훅은 `asyncio.to_thread`로 확인 함수를 부릅니다. application 계층을 import하지 않습니다.
- `agents/config/container.py`: `Container.run_guard`(선택 필드), `build_container(run_guard=...)`. `online_middleware` 순서는 TenantScope, RunAuthority, ReviewGate, (커널), ModelCallBudget, IdentityOutputGuard. 가드 없는 컨테이너의 순서는 그대로입니다.
- `composition/parts.py`의 `_default_agent_container`가 `run_guard`를 받아 `build_container`에 넘깁니다(`test_agent_container_wiring.py` 통과).
- `composition/runtime.py` driver: run마다 `RunAuthorityMiddleware(assert_runnable=...)`를 만들어 `build_deps(run_guard=...)`로 넘깁니다. `assert_runnable`은 driver 시작에 쓰는 `resolve_context`를 같은 인자(`run_id`, `scope`, `lease_owner`, `run_version`)로 다시 부릅니다. `build_agent_tick_driver`의 시그니처는 그대로입니다.
- `agents/apps.py`는 머리말 순서 설명만 고쳤습니다.
- 기존 시험 1개 단언 수정: `test_tick_driver_composition.py::test_driver_loads_this_runs_own_identity_and_policy`가 `resolve_context` 호출 횟수 1을 고정하고 있었습니다. 같은 함수를 그래프 안에서 다시 부르므로 '어느 run을 읽었는지'(집합 일치)와 '읽었는가'로 바꿨습니다. 시험을 숨긴 것이 아니라 단언 대상을 호출 횟수에서 읽은 run으로 옮긴 것이며 커밋 본문에 적었습니다. 이 파일은 작업 트리에서 CRLF였고 git이 LF로 정규화합니다.
- 공용 도우미 `test/support/tick_driver_kit.py`(driver 조립 대역과 `build_driver`)를 새로 만들어 항목 2의 driver 시험과 RED-B가 같이 씁니다.

### 변이 확인

- `before_model` 확인 제거: 4개 빨강. `wrap_tool_call` 확인 제거: 2개 빨강. 비동기 확인 제거: 1개 빨강. 가드를 ReviewGate 뒤로 이동: 순서 시험 2개 빨강. `run_guard` 연결 제거: RED-B 3개 빨강. 모두 되돌리고 `cmp`로 확인했습니다.

### 단계 수 측정 (2차 묶음이 `recursion_limit` 조각 크기를 정할 때 씁니다)

운영 조립(`build_patrol_agent`, `build_concierge_agent` + `online_middleware`)에서 `ScriptedChatModel`이 `retrieve_criteria`를 0/1/3/5번 부른 뒤 끝나는 대본의 **최소 `recursion_limit`**을 잰 값입니다(스크립트: 스크래치패드 `plan70/g1/measure_steps.py`).

| 그래프 | 가드 없음 | 가드 있음 | 모델 호출당 단계 |
|---|---|---|---|
| patrol | 5, 9, 17, 25 | 6, 11, 21, 31 | 4에서 5 |
| concierge | 6, 11, 21, 31 | 7, 13, 25, 37 | 5에서 6 |

모델 호출 수를 N이라 하면 최소 `recursion_limit`은 patrol 가드 없음 `4N+1`, 가드 있음 `5N+1`, concierge 가드 없음 `5N+1`, 가드 있음 `6N+1` 입니다. 기본값 60에서 처리 가능한 모델 호출 수는 patrol 14에서 11, concierge 11에서 9로 줄었습니다(`(60-1)//5`, `(60-1)//6`). 이 값은 도구 호출 1개씩 이어지는 대본 기준이고, 하위 에이전트 `task` 호출, 요약 middleware 호출, 한 응답에 도구 호출이 여럿인 경우는 더 달라질 수 있습니다. 가드는 모델 호출 전(`before_model`)에서 노드 1개, 도구 호출 전(`wrap_tool_call`)은 노드를 더하지 않습니다.

### 실행한 확인

- 위 항목 2의 두 확인과 같습니다. `test/harness test/security`는 1314 passed, 24 failed였고 24개 전부 등록부 묶음의 작업 중 파일(`ApprovedOutboxRef` 포트, work engine 시험)입니다. 이 담당의 파일은 없습니다.

### 계획서와 설계에 반영할 내용

- 4.9의 확인 질의는 보고서 결정 2(a)대로 `resolve_context` 재사용입니다. 호출마다 `PostgresRunStateStore.load`(연결 1개, `SELECT * FROM graph_runs`)와 정책 복원이 일어납니다. 모델 호출당 1회, 도구 호출당 1회입니다(비용은 측정하지 않았습니다. 결정 2의 (b)로 바꾸는 판단은 측정 후입니다).
- 설계 §4.5의 목표 순서 '매장 범위, 실행 확인, 도구 정책'과 현재 순서가 같은 방향입니다. 도구 정책 middleware(4.14 이후)는 RunAuthority 바로 뒤가 맞습니다.

### 남은 문제

- `RunStopRequested` 또는 `VersionUnavailable`이 그래프 중간에서 날 때 체크포인트는 도구 경계에 남습니다(InMemory 시험에서는 확인하지 못했고 PG 시험 (3)이 완료로 기록되지 않음만 봅니다). `VersionUnavailable`은 `run_tick`에서 `settle`의 CAS가 실패해 lease 만료까지 run이 그대로 남고, 재claim 뒤 체크포인트에서 이어 갑니다(코드 읽기, PG에서 확인 필요).
- 아직 막지 못하는 것: 이름 있는 하위 에이전트(`analyst`, `searcher`) 안의 호출(4.12a), 이미 시작된 모델 호출과 도구 호출(반영 시점은 '다음 호출 전'), 도구 안에서 오래 걸리는 외부 호출 도중의 중지.

## PG 재실행 필요

PG 담당은 아래를 PG 환경 변수를 주고 실행합니다. 이 담당은 PG를 실행하지 않았습니다.

1. 새 파일(한 번도 실행하지 못함, 추측이 섞여 있음): `test/integration/test_agent_stop_mid_graph_pg.py` 3개. 확인할 가정: `StaticPolicyProvider` 스냅샷이 `RunContextResolver.resolve`를 통과함, 슈퍼유저 연결의 `UPDATE ... run_version+1`이 `graph_runs`의 감사 트리거와 CHECK를 통과함, `ClaimedRun.lease_owner`가 `resolve`에 그대로 쓰일 수 있음, `report.completed == (run_id,)`.
2. 수정함(재실행 필요): `test/integration/test_tick_runtime.py`(mon03 run에 `DB_STORE_A` 부여와 `stores` 행 삽입, 새 시험 `test_a_storeless_run_is_refused_before_it_reaches_the_model`. 로그에 `TenantScopeViolationError`가 나오는지 확인).
3. 조립 경로가 `assemble_deep_agent`를 지납니다(항목 1): `test/integration/test_approval_staging_recovery_pg.py`, `test/integration/test_mon03_agent_lifecycle_pg.py`, `test/integration/test_orphan_approval_recovery_pg.py`.
4. 운영 `build_agent_tick_driver` 또는 `build_tick_runtime`으로 구동하므로 (a) 그래프 안에서 `resolve_context`를 다시 부르고 (b) 매장 없는 run을 거부합니다. 매장 없는 mon03/exe01 run을 만든 시험이 있으면 `TenantScopeViolationError`로 실패합니다: `test/integration/test_tick_selects_the_work_engine.py`, `test_schedule_single_owner_approval_pg.py`, `test_tenant_quota.py`, `test_outer_retry_fairness_pg.py`, `test_outer_retry_wall_clock_pg.py`, `test_outer_run_retry_pg.py`, `test_manager_message_tick_e2e_pg.py`, `test_manager_reassessment_tick_e2e_pg.py`, `test_manager_recheck_tick_e2e_pg.py`, `test_manager_responsibility_rounds_pg.py`, `test_tick_gateway_budget_pg.py`. mgr01 단계 분기는 가드보다 앞에서 반환하므로 영향이 없습니다. 실패하면 시험의 run에 실제 매장(`store_id=DB_STORE_A`와 `stores` 행)을 주는 것이 맞고, 검사를 완화하면 안 됩니다.

## 2차 묶음에 넘길 것

- **`recursion_limit` 조각 크기(4.5, 4.10):** 위 단계 수 표를 쓰십시오. patrol 기본 60은 모델 호출 약 11회, concierge는 약 9회입니다. 하위 에이전트 `task` 호출과 요약 middleware 호출이 더하는 단계는 측정하지 않았습니다. lease 600초, tick 요청 제한 900초 안에 들도록 조각 크기를 정할 때 모델 호출 1회의 실제 시간과 `resolve_context` 호출 비용(모델 호출당 1회, 도구 호출당 1회)도 반영해야 합니다.
- **4.12a 하위 에이전트에 실행 확인 넣기:** `build_agent_subagents(container=...)`가 `container`를 받으므로 `container.run_guard`로 같은 인스턴스를 꺼내 spec의 `middleware`에 넣을 수 있습니다(인스턴스는 상태가 없어 부모와 공유해도 됩니다). 클래스는 하위 에이전트 spec에 넣어도 동작합니다(RED-A가 `create_deep_agent`의 일반 middleware로 확인). 보고서 4.12 시험 8번(`online_middleware`에서 부모 전용을 뺀 집합 = 상속 목록)은 `RunAuthorityMiddleware`를 '상속 대상'으로 분류해야 합니다. 이름 있는 하위 에이전트는 부모의 `context`(매장 ID)를 받지만 `TenantScopeMiddleware`는 spec에 따로 넣어야 한다는 보고서 실측 S2, S3와 같은 규칙입니다.
- **`seal_subagent` 강제(4.12a):** `deep_agent_assembly.assemble_deep_agent`가 `subagents` 인자의 유일한 통로이므로 '봉인을 거치지 않은 spec은 조립에 들어가지 못한다'는 검사는 그 함수에 두는 것이 자연스럽습니다. 해당 파일에는 잠금 표 키가 없으니 `src-infrastructure-agents-deep_agent_assembly.py` 키로 잠그십시오. 하위 에이전트의 모델 객체는 spec의 `model`로 따로 조회되므로, 다른 모델 클래스를 쓰면 그 키의 하네스 프로필은 부모와 별개입니다(지금 analyst, searcher는 부모와 같은 `GatewayBoundModel` 클래스).
- **한도 종류 기록(4.10):** `RunStopRequested`는 `run_tick`이 `consume_stop_request`로 `cancelled` 처리합니다. `VersionUnavailable`이 그래프 중간에서 나면 `run_tick`이 `version_unavailable` 결과를 만들지만 `settle`이 CAS로 거부해 run이 lease 만료까지 남습니다. 4.10이 종료 사유를 정리할 때 이 경로를 함께 보십시오.
- **폭주 제동(4.15):** 같은 `before_model`/`wrap_tool_call` 자리에 놓이는 middleware가 되므로 `RunAuthorityMiddleware` 뒤에 두면 중지가 폭주 제동보다 먼저 반영됩니다. 컨테이너 순서 시험(`test_run_authority_middleware.py`의 순서 3개)을 같이 고치십시오.
- **`ModelCallBudget` 위치:** 가드는 `ModelCallBudget`보다 바깥입니다. 중지된 run이 예산 계산 전에 멈춥니다.
- **Phase 5:** `assert_runnable`이 함수 하나이므로 접수자 권한 확인(5.4)을 같은 자리에 합친 함수를 `run_guard`에 주면 됩니다. 소유자·본사 대화 run의 매장 ID 결정(D4)이 먼저입니다.

## 4.0 결정과 다르게 해야 할 이유

없음. 보고서와 다르게 한 곳은 있습니다: 4.7 조립 함수를 `apps.py` 안이 아니라 신설 모듈로 두었고, 4.9 시험의 RED-B를 기존 `test_tick_driver_composition.py`가 아니라 새 파일에 두었으며(보고서 권고), 항목 2의 driver 시험도 새 파일입니다.

## 마지막 확인

잠금 디렉터리에 이 담당의 잠금은 없습니다(남은 4개는 `registry-pack` 소유).
