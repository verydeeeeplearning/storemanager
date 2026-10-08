# PLAN_70 Phase 4 예산 묶음 실행 결과 (p4-run-budget)

상태: 완료. 항목 1(4.1 + 4.6), 항목 2(4.16) 커밋. PG 재실행은 커밋된 HEAD `0d2973aa` 사본에서 257 passed, 2 skipped(우선 목록 41개 파일)와 834 passed, 1 failed(매니저 66개 파일, 부하 의존 시험 1건, 단독 재실행 통과). 그래프 2차 묶음 이후 PG 재실행은 4.4절 참고.

표기: 커밋 trailer는 이 세션의 시스템 지침이 정한 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 를 썼습니다(공통 지침의 Opus 5.5 표기와 다릅니다. 실제 실행 모델 기준입니다).

## 절 목록

0. 요약 (커밋 해시, 잡았던 잠금)
1. 4.1 RED와 4.6 GREEN, durable 예산 원장 연결
2. 4.16 운영 기동 거부
3. PG 재실행 (그래프 묶음, 등록부 묶음 목록)
4. 예산 묶음 영역 PG 시험 최종 실행
5. 계획서와 설계에 반영할 내용
6. 남은 문제와 다음 묶음에 넘기는 것
7. 4.0 결정과 다르게 해야 할 이유
8. 마지막 확인: 잠금 잔여

## 0. 요약

| 항목 | 커밋 | 상태 |
|---|---|---|
| 4.1 RED + 4.6 GREEN | `791de4ed` | 완료 |
| 4.16 운영 기동 거부 | `99ffed4b` | 완료 |

잡았던 잠금: `runtime`, `tick-driver-test` (두 항목 커밋 뒤 해제). 해제는 `rm -rf`가 권한 시스템에서 거부되어, 내가 만든 `owner.txt` 파일을 지우고 빈 디렉터리를 `rmdir`로 지웠습니다.

## 1. 4.1 RED와 4.6 GREEN (커밋 `791de4ed`)

### 결함 재확인

HEAD `a1374bc9`에서 `runtime.py`의 `build_tick_runtime`(2910행)과 `_build_default_agent_driver`(2544행)가 인자 없는 `build_model_gateway()`를 불렀습니다. `src` 전체에서 `build_runtime_model_gateway`의 운영 호출처는 0건이었습니다. 보고서의 줄 번호는 그대로였습니다.

### RED 시험

- `test/unit/model/test_tick_gateway_is_durable.py` (신설, 5개)
  - 양성 대조 2개(스캐너가 인자 없는 호출을 잡고 원장이 붙는 두 모양은 통과시킴, 실제 `runtime.py`에서 두 정상 모양을 찾음)는 수정 전에도 통과합니다.
  - `test_no_bare_build_model_gateway_call_in_src`(security): 수정 전 실패. `원장 없는 build_model_gateway() 호출이 2곳이다: ['src/infrastructure/composition/runtime.py:2544', 'src/infrastructure/composition/runtime.py:2910']`
  - `test_tick_runtime_hands_a_durable_gateway_to_the_agent_driver`(security): `build_tick_runtime`이 driver에 넘기는 게이트웨이를 포착해 원장과 감사 sink를 봅니다. 수정 전 실패. `예산 원장이 ['InMemoryModelBudgetLedger'] 다`
  - `test_the_default_agent_driver_fallback_also_builds_a_durable_gateway`(security): 같은 단언, `_build_default_agent_driver` 대체 경로. 수정 전 실패(같은 메시지).
- `test/integration/test_tick_gateway_budget_pg.py` (신설, PG 4개). 공급자만 대역(`make_deepseek_provider` 패치)이고 라우터, 모델별 게이트웨이, PG 원장, 감사 sink는 운영 코드입니다. 수정 전 4개 모두 실패했습니다.
  - `test_second_tick_assembly_is_stopped_by_the_first_assemblys_spend`: `Failed: DID NOT RAISE ModelCallBlocked` (두 번째 조립이 누적 0에서 시작)
  - `test_tick_model_call_counts_against_the_tenant_month`: `월 예산 예약이 run 원천으로 남지 않았다: {'n': 0, 'runs': 0}`
  - `test_tick_model_calls_leave_audit_rows`: `모델 호출이 audit_log 에 한 줄도 남지 않았다`
  - `test_ledger_outage_blocks_the_provider_call`: `Failed: DID NOT RAISE Exception` (원장 장애 중에도 메모리 원장으로 공급자 호출이 나감)
- 시험 접점은 보고서의 권고대로 `build_tick_runtime`의 포착입니다. 헬퍼만 시험하면 `build_tick_runtime`이 헬퍼를 부르지 않아도 초록이 되기 때문입니다.
- 시험 작성 중 발견한 함정: `audit_log.actor_id`는 uuid 열입니다. 기본 픽스처의 actor `actor-1`로는 감사 행이 거부됩니다(개발은 경고 후 격리, 운영은 `audit_required`로 호출 실패). 운영 run의 actor는 점주 또는 서비스 주체의 uuid라 시험도 uuid를 썼습니다.

### GREEN

- `src/infrastructure/composition/runtime.py`: `_build_tick_model_gateway(app_factory)`를 신설하고(`build_runtime_model_gateway(app_factory)`를 호출), `_build_default_agent_driver`의 대체 경로와 `build_tick_runtime` 두 곳이 이 헬퍼를 부릅니다. 새 예산 단위와 상한 값은 만들지 않았습니다. 원장 연결 실패를 메모리 원장으로 대체하는 경로를 만들지 않았습니다(fail-closed).
- `test/unit/agents/test_tick_driver_composition.py`: `comp.runtime.build_model_gateway`를 인자 없는 람다로 바꾸던 대역 5곳을 지우고 `gateway=_Gateway()`를 직접 넘기게 고쳤습니다. 작업 트리가 CRLF라 줄 끝을 보존해 고쳤고, 커밋은 `eol=lf` 속성으로 LF로 정규화됩니다.
- 문서: `docs/release/plan70/dead-code-inventory-20261007.md` 217행(삭제 명세)과 `docs/release/plan70/phase2-manifests/p2-manifest-a2.md` 343행에 '4.6에서 연결함. 이 삭제 명세는 폐기한다' 개정 표기를 덧붙였습니다. `p2-manifest-a2.md`는 이미 '유지로 바뀜'으로 적혀 있었습니다.

### 연결 뒤 바뀌는 것 (커밋 본문에도 적음)

1. 감사: 모델 호출마다 `audit_log`에 `model_gateway.*` 행이 생깁니다. 운영은 `audit_required`라 감사 쓰기 실패가 호출 실패가 됩니다.
2. 월 예산: `tenant_policies.monthly_model_budget_krw`가 `/tick` 에이전트 경로에서 처음 집행됩니다. 기본 정책의 run 누적 비용 상한이 사실상 무한(1,000,000,000원)이라 이 월 예산이 실질적인 벽입니다.
3. 근거 대조: 고정 모델이 `DEEPSEEK_REVIEW_MODEL`(deepseek-v4-pro)과 같은 run은 모델별 게이트웨이의 review 슬롯이 비어 근거 대조가 막힙니다(자기검토로 되돌아가지 않는 안전한 방향). canary 후보가 v4-pro이면 근거 대조가 전부 막힙니다.
4. 연결: 모델 호출마다 reserve와 settle이 앱 롤 연결을 엽니다(`STOREOS_DB_POOL_MAX=3`). 동시성이 높으면 대기가 생길 수 있습니다(추정, 측정 없음).
5. 관측: 운영에서 `model.turn` 트레이스가 처음으로 발화하고 `guardrail.block ...:no-cost-ref`가 사라질 수 있습니다(코드로 추론, 실행 확인 없음). 이 부분은 PG 시험에서 `ActiveRuntimeTracer.model_cost_ref`가 `model_budget_reservations`를 읽는 경로가 이제 채워진다는 점만 근거입니다.
6. 라우터: 허용 목록에 없는 고정 모델은 `route.block` 감사 후 BLOCK됩니다.

### 실행한 확인

- `uv run --frozen --no-sync ruff check src test scripts`: 이 항목의 파일은 통과했습니다. 전체 실행에서 다른 묶음의 작업 중 파일(`external_effects.py`, `tool_execution.py`, `kernel_tools.py`, `test_external_effect_registry.py`)에서 E501과 I001이 나왔고 이 항목과 무관합니다.
- 바꾼 파일 `ruff format --check` 통과. `uv run --frozen --no-sync mypy`: 700개 파일 이상 없음.
- `pytest test/unit/model/test_tick_gateway_is_durable.py test/unit/agents/test_tick_driver_composition.py`: 27 passed (4.6 커밋 상태).
- `pytest test/unit/model test/unit/test_composition.py test/unit/test_assistant_call_ceiling.py test/unit/okf/test_ingest_run_context.py test/unit/infrastructure/test_assistant_service_ports.py test/unit/agents/test_tick_driver_composition.py`: 267 passed.
- PG: `test/integration/test_tick_gateway_budget_pg.py` 4 passed (storeos_k05 컨테이너 `storeos-plan68-db-20261003`, 포트 55468).
- 변이 확인 없음(수정 전 HEAD에서 실제로 실패하는 것으로 RED를 확인했고, 헬퍼 호출을 되돌리면 곧 HEAD 상태입니다).

## 2. 4.16 운영 기동 거부 (커밋 `99ffed4b`)

### RED 시험

`test/unit/model/test_tick_gateway_prod_startup.py` (신설, 4개). 주입 지점은 `runtime.build_model_gateway`입니다. 4.6 전후로 `/tick`이 게이트웨이를 만드는 경로가 모두 이 함수를 지나므로 구현을 바꿔도 주입이 유효합니다. 운영 모양을 세우려고 `aggregate_saga_worker`, `canary_reconciler`, `build_authorized_tick_dispatcher`, MCP와 샌드박스 빌더를 대역으로 바꿨습니다.

- `test_production_refuses_to_start_when_the_model_gateway_cannot_be_built`(security): 수정 전 실패. `Failed: DID NOT RAISE RuntimeError`, 로그에 `tick model gateway unavailable (RuntimeError)`.
- 대조 `test_production_starts_when_the_model_gateway_builds`(운영이라도 조립 성공이면 기동)와 `test_development_keeps_starting_without_a_model_gateway`(개발은 경고 후 기동, 예외 메시지는 로그에 옮기지 않음)는 수정 전후 모두 통과합니다.
- `test_the_agent_driver_fallback_refuses_in_production_and_degrades_in_development`(security): `_build_default_agent_driver` 대체 경로도 같은 규칙입니다. 수정 뒤에 추가했으므로 변이로 확인했습니다. 대체 경로의 `if config._is_prod(): raise`를 지우면 `DID NOT RAISE RuntimeError`로 실패했고, 되돌린 뒤 `cmp`로 같음을 확인했습니다.

### GREEN

`runtime.py`의 `build_tick_runtime` 게이트웨이 조립 `except`에서 `prod`이면 그대로 `raise`합니다(MON-03 dossier worker의 `if prod: raise`와 같은 패턴). `_build_default_agent_driver` 대체 경로도 `config._is_prod()`면 `raise`합니다. `create_worker_app`이 모듈 import 때 `build_tick_runtime`을 부르므로 worker가 기동하지 않습니다. 개발과 시험 환경의 동작은 바꾸지 않았습니다.

### 운영 영향

운영 worker는 이제 `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`(운영 임베딩 경로 필수, `parts._embedding_route(required=True)`), `DEEPSEEK_MODEL`이 `DEEPSEEK_ALLOWED_MODELS`에 든 값을 모두 받아야 기동합니다. `backend-deploy.yml`의 런타임 환경(`DEEPSEEK_MODEL`, `DEEPSEEK_ALLOWED_MODELS`, `KP_EMBEDDING_*`)과 `RUNTIME_SECRET_MAP`이 이 값들을 싣고 있고, `test/readiness/test_prod_assembly.py`의 운영 모양 `/tick` 조립 탐침이 통과합니다(1531 passed 안에 포함).

### 실행한 확인

- ruff check와 `ruff format --check`: 바꾼 파일 통과. mypy 700개 파일 이상 없음.
- `pytest test/unit/model/test_tick_gateway_prod_startup.py test/unit/model/test_tick_gateway_is_durable.py test/unit/agents/test_tick_driver_composition.py`: 31 passed.
- `pytest test/readiness test/unit/runtime test/unit/deploy test/unit/api test/unit/test_checkpointer_setup.py test/unit/test_demo_seed_failure_is_loud.py test/unit/test_manager_demo_guard.py`: 1531 passed, 1 skipped.
- `pytest test/harness test/security`(4.6과 4.16 변경이 모두 작업 트리에 있던 상태): 1325 passed, 143 skipped, 1 xfailed, 1 failed. 실패 1건은 `test_donor_reachability`가 다른 묶음의 신설 `agents/external_effects.py`를 미도달 모듈로 본 것이며(그쪽 커밋 `8a5a34de`에서 `_MISC` 등록으로 해소됨) 이 항목과 무관합니다.

## 3. PG 재실행

PG 컨테이너 `storeos-plan68-db-20261003`(포트 55468, `storeos_k05`)이 떠 있음을 확인한 뒤 실행했습니다. PG pytest는 한 번에 한 프로세스만 실행했고 skip은 0건이었습니다(`-rs`로 확인).

### 3.1 1차 실행 (HEAD `6df57a9b` + 작업 트리에 다른 묶음의 커밋하지 않은 변경 포함, 14:17 시작)

다른 두 묶음이 아직 끝나지 않은 시점이라, 그때까지 결과 파일에 적힌 'PG 재실행 필요' 목록만 실행했습니다.

- 그래프 묶음 목록: `test_approval_staging_recovery_pg.py`, `test_mon03_agent_lifecycle_pg.py`(4절 실행에 포함), `test_orphan_approval_recovery_pg.py`
- 등록부 묶음 목록: `test_tool_policy_audit_pg.py`, `test_sandbox_outbox_dispatch_pg.py`, `test_c3_delegation_chain_pg.py`, `test_agent_run_factory_pg.py`(4절 실행에 포함), `test_aggregate_approval_saga_pg.py`, `test_async_tool_result_audit_pg.py`, `test_deep_agent_jobs_pg.py`
- 한 프로세스로 실행한 결과(`p4-budget-pg-others1.log`): `39 passed in 103.88s`, 실패 0, skip 0.

### 3.2 그래프 묶음 종료 뒤 작업 트리 실행 (HEAD `2675136d` + 다른 묶음의 작업 중 변경, 14:47 시작, 12분 19초)

그래프 묶음(1차)이 완료로 표시된 뒤, 그 묶음의 재실행 목록과 내 영역(4절 목록)을 합쳐 26개 파일을 한 프로세스로 실행했습니다(`p4-budget-pg-run2.log`). 결과는 `1 failed, 165 passed, skip 0`입니다.

실패 1건은 이 묶음 밖입니다. 작업 트리에 **그래프 2차 묶음의 4.12a 작업(커밋 전)**이 들어 있었기 때문입니다.

- 시험: `test/integration/test_tick_runtime.py::test_a_mapped_run_reaches_the_model_boundary` (그래프 1차 묶음이 `store_id`를 주도록 고친 뒤의 판본)
- 증상: `tick run failed ... failure_class=policy_denied error=SubagentPolicyError`, `ModelCallBlocked`에 닿지 못함
- 원인 메시지(진단용 플러그인으로 예외 생성 시점에 출력): `subagent 'analyst' 가 부모 middleware TenantScopeMiddleware 를 싣지 않았다 - deepagents 는 부모 middleware 를 이름 있는 하위 에이전트에 상속하지 않는다. spec 의 middleware 에 실어야 하고, 하위 에이전트에 필요 없다면 PARENT_ONLY_MIDDLEWARE 에 근거와 함께 올린다`. 호출 위치는 `parts._default_agent_graph` → `apps.build_patrol_agent` → `deep_agent_assembly.assemble_deep_agent` → `assert_subagents_inherit_parent` → `_assert_carries_parent_guards`입니다. 이 검사는 `deep_agent_assembly.py`의 **커밋하지 않은 변경**에 있습니다.
- 의미: 운영 조립(`runtime.build_agent_subagents`가 만드는 analyst spec)이 4.12a의 새 조립 검사를 아직 통과하지 못하는 상태입니다. 4.12a 담당이 spec에 `TenantScopeMiddleware`를 싣는 수정을 마친 뒤 이 시험으로 확인해야 합니다. 이 묶음에서는 고치지 않았습니다.

### 3.3 최종 실행: 커밋된 HEAD `0d2973aa`의 깨끗한 사본

작업 트리에는 2차 묶음의 커밋하지 않은 변경이 계속 들어오므로, 커밋된 상태만 시험하려고 `git archive 0d2973aa`로 만든 사본(`scratchpad/plan70/snap-0d2973aa`, `web`, `archive`, `e2e`, `docs/biz`와 `docs/release`의 증거 폴더 제외)에서 같은 `.venv`(`UV_PROJECT_ENVIRONMENT`)로 실행했습니다. 코드는 cwd 경로로 import되는 가상 프로젝트(`package = false`)라 사본의 `src`가 쓰입니다. 첫 시도는 `docs/release/lab01/2026-review-package.json`(실행 파일 digest가 요구하는 파일)을 빼서 실패와 오류 45건이 났고(`p4-budget-pg-p1.try1-snapshot-missing-docs.log`, 사본의 결함이라 결과로 치지 않음), 그 파일을 사본에 더한 뒤 다시 실행했습니다.

- 시각 15:03 시작(1차 시도) 후 재실행, HEAD `0d2973aa`, 한 프로세스, 41개 파일, 259개 시험(`p4-budget-pg-p1.log`).
- 목록: 4절 목록 22개 + 그래프 묶음 목록(`test_agent_stop_mid_graph_pg.py`, `test_schedule_single_owner_approval_pg.py`, `test_approval_staging_recovery_pg.py`, `test_orphan_approval_recovery_pg.py`, `test_tick_runtime.py` 등) + 등록부 묶음 목록(4.11: `test_tool_policy_audit_pg.py`, `test_sandbox_outbox_dispatch_pg.py`, `test_c3_delegation_chain_pg.py`, `test_agent_run_factory_pg.py`, `test_aggregate_approval_saga_pg.py`, `test_async_tool_result_audit_pg.py`, `test_deep_agent_jobs_pg.py`. 4.14 직접 영향: `test_work_engine_gate_outcome_pg.py`, `test_automation_creates_a_bound_run_pg.py`, `test_executor_seam_pg.py`, `test_eval_promotion_api_pg.py`, `test/e2e/test_work_engine_tick_live.py`. 간접 영향: `test_agent_recovery_pg.py`, `test_hitl_approval_expiry_pg.py`, `test_product_workflow_gateway_pg.py`, `test/security/test_agent_seam_tenant_isolation_pg.py`, `test_runtime_settlement_recovery_pg.py`).
- 결과: **`257 passed, 2 skipped in 923.00s (0:15:23)`**, 실패 0, 오류 0. skip 2건은 `test/e2e/test_work_engine_tick_live.py`의 `DEEPSEEK_API_KEY가 없습니다`(실모델 시험이라 키가 있어야 도는 시험이며, PG 환경 문제가 아닙니다).
- 이 결과는 4.3/4.8 이후 `test_tick_runtime.py`의 원인 시험(`store_id`를 준 판본)과 신설 `test_agent_stop_mid_graph_pg.py`(그래프 묶음이 한 번도 못 돌린 3개)가 통과한다는 뜻입니다.
- 간접 영향 중 `test_manager_*_pg.py` 66개 파일(835개 시험)은 별도 프로세스로 4.2절 끝에 적습니다.

## 4. 예산 묶음 영역 PG 시험

### 4.1 1차 실행 (HEAD `99ffed4b` 이후 `6df57a9b`까지, 14:04 시작, 11분 36초)

대상 22개 파일을 한 프로세스로 실행했습니다: 예산 원장(`test_model_budget_ledger.py`, `test_tenant_monthly_budget_pg.py`, `test_model_spend_accumulates_pg.py`, `test_runless_spend_recovery_pg.py`, `test_budget_recovery_operator_pg.py`, `test_runtime_settlement_recovery_pg.py`), 신설 `test_tick_gateway_budget_pg.py`, `/tick` 조립과 에이전트 tick(`test_tick_runtime.py`, `test_tick_driver.py`, `test_tick_selects_the_work_engine.py`, `test_manager_message_tick_e2e_pg.py`, `test_manager_reassessment_tick_e2e_pg.py`, `test_manager_recheck_tick_e2e_pg.py`, `test_manager_source_event_tick_e2e_pg.py`, `test_manager_responsibility_rounds_pg.py`, `test_manager_model_source_clock_pg.py`, `test_outer_retry_fairness_pg.py`, `test_outer_retry_wall_clock_pg.py`, `test_outer_run_retry_pg.py`, `test_tenant_quota.py`, `test_mon03_agent_lifecycle_pg.py`, `test_agent_run_factory_pg.py`).

결과(`p4-budget-pg-own.log`): `1 failed, 145 passed in 696.52s`, skip 0.

실패 1건은 4.6, 4.16과 무관하고 **그래프 묶음의 4.3/4.8 커밋 `fcf0f324`가 원인**입니다.

- 시험: `test/integration/test_tick_runtime.py::test_a_mapped_run_reaches_the_model_boundary`
- 증상: `assert 'ModelCallBlocked' in 'WARNING storeos.runtime.tick:tick.py:264 tick run failed run=... failure_class=tool_error error=TenantScopeViolationError'`
- 원인: 이 시험의 `_create_agent_run`(621행)이 `make_identity(...)`로 run을 만드는데 기본값 `store_id=None`입니다. 4.3/4.8이 `parts._agent_context`에 `require_store_scope`를 넣어, 매장 ID 없는 run을 `TenantScopeViolationError`로 거부합니다. 시험이 기대한 '모델 경계(`ModelCallBlocked`)까지 간다'가 매장 없는 run이라 그 앞에서 끊깁니다. 같은 파일의 `test_a_run_without_a_mapped_instruction_never_reaches_the_model`은 지시 가드에서 먼저 멈춰 영향이 없습니다.
- 고칠 곳(그래프 묶음 또는 주 세션): `_create_agent_run`의 `make_identity`에 `store_id=`를 넘기는 것입니다(`stores` 행이 필요한지는 확인 전). 나는 다른 묶음 범위라 고치지 않았습니다.
- 확인: 커밋 순서는 `791de4ed`(4.6), `8a5a34de`, `fcf0f324`(4.3/4.8), `99ffed4b`(4.16)이고 실패 로그의 예외는 `fcf0f324`가 새로 만든 예외 경로입니다. 4.6의 연결(`ModelCallBlocked`가 PG 원장 쪽에서 나오는지)이 원인이라면 예외 종류가 `ModelCallBlocked`나 DB 예외로 나와야 합니다.

### 4.2 최종 실행

3.3절의 한 프로세스 실행(HEAD `0d2973aa`, 257 passed, 2 skipped)이 이 영역의 최종 실행입니다. 4.1 영역의 모든 파일이 그 목록에 들어 있습니다(예산 원장 6개, 신설 `test_tick_gateway_budget_pg.py` 4개 시험, `test_tick_runtime.py`, `test_tick_driver.py`, `test_tick_selects_the_work_engine.py`, 매니저 tick e2e 5개, 외부 재시도 3개, `test_tenant_quota.py`, `test_mon03_agent_lifecycle_pg.py`, `test_agent_run_factory_pg.py`).

진단 보강: 1차 실행의 실패(4.1절)는 4.3/4.8의 매장 필수 검사를 pytest 플러그인으로 중화하고 같은 시험을 돌리면 통과했습니다(`1 passed in 11.09s`). 그 상태에서 4.6, 4.16의 연결이 `ModelCallBlocked`까지 닿는다는 뜻입니다. 그래프 묶음이 시험에 `store_id`를 주도록 고쳐(`2675136d`) 해소됐습니다.

### 4.3 `test_manager_*_pg.py` 나머지 66개 파일 (등록부 묶음의 간접 영향 목록)

HEAD `0d2973aa` 사본, 한 프로세스, 835개 시험(`p4-budget-pg-p2.log`, 15:33 시작). 결과: **`1 failed, 834 passed in 4505.18s (1:15:05)`**, skip 0.

실패 1건: `test/integration/test_manager_message_recovery_pg.py::test_worker_killed_right_after_the_review_commits_is_not_published_twice`. 증상은 `exit 3`입니다. 이 시험은 자식 프로세스가 `publish` 직후 `os._exit(137)`로 죽어야 하는데, 죽을 자리에 닿지 못하고 6번의 tick을 마쳐 `sys.exit(3)`('kill point was never reached')한 것입니다. 자식 로그에는 `tick run failed ... failure_class=tool_error error=IllegalTransition`이 2건 있었습니다.

- 원인 추정: 부하 의존 타이밍 결함입니다. 시험은 짧은 lease(`_SHORT_LEASES`)로 자식을 돌리는데, 이 실행은 다른 묶음이 같은 시간에 큰 시험 묶음을 돌리고 있어서 이 시험의 호출 시간이 56.05초였습니다(단독 실행은 7.84~8.68초). lease가 도중에 만료되어 run이 `IllegalTransition`으로 끊겼다는 해석입니다. 코드로 확인하지는 않았습니다.
- 재현 시도: 같은 사본에서 단독 실행 `1 passed`(18.30초), 파일 전체 재실행 `4 passed in 183.75s`. 두 번 모두 통과했습니다.
- 이 묶음의 4.6, 4.16과의 관련: 이 시험의 모델은 `FixedModelGateway` 대역이고 `_start_worker`가 게이트웨이를 직접 주입하므로 4.6 연결을 지나지 않습니다. 관련 없다고 판단합니다. 안정성 결함(짧은 lease에 부하가 걸리면 깨짐)은 이 시험 자체의 문제이며 이 묶음에서 고치지 않았습니다.

## 4.4 이 PG 결과가 덮지 못하는 범위

PG 결과는 모두 HEAD `0d2973aa` 사본 기준입니다. 그 뒤 그래프 2차 묶음이 `f7f0f8f5`(4.5/4.10, 4.15/4.17)를 커밋했고, 4.12/4.12a는 작업 중이었습니다(작업 트리 14:47 실행에서 4.12a의 새 조립 검사가 운영 analyst spec에 `TenantScopeMiddleware`가 없다고 거부한 것을 3.2절에 적었습니다). 2차 묶음이 끝난 뒤 다음 PG 담당이 `p4-run-graph2.md`의 'PG 재실행 필요'와 3.3절 목록을 다시 돌려야 합니다. 3.3절 목록 파일은 `scratchpad/plan70/p4-budget-pg-p1.files`(41개)와 `p4-budget-pg-p2.files`(66개)에 있고, 사본 만드는 법은 3.3절에 적었습니다.

## 5. 계획서와 설계에 반영할 내용

- 계획서 4.6 체크 완료, 4.1 체크 완료, 4.16 체크 완료(RED). 4.17의 '운영 기동 거부' 구현은 이 묶음의 4.16에서 이미 구현했습니다(설계 §4.5 5번, §4.11 3번 정정만 주 세션이 남깁니다).
- 설계 §4.11 1번 문구 '`build_runtime_model_gateway`는 정의만 있고 운영 호출자가 없습니다'는 이제 거짓입니다. 연결했다고 고쳐야 합니다(`docs/design/autonomous-manager-agent-design-20261007.md:178`).
- 설계가 적지 않은 영향 둘(테넌트 월 예산 집행 누락, 모델 호출 감사 누락)이 이 연결로 함께 닫혔다는 점을 설계 §4.11에 적을 수 있습니다.
- 4.0 결정 표의 '게이트웨이 조립 실패' 행(운영에서는 worker 기동 거부)은 구현 완료입니다.
- 4.5, 4.10이 '조각 한도'와 '모델 호출 상한 400'을 체크포인트 누적 `ModelCallBudget`으로 맡기는 설계이므로, 이제 `model_budget_reservations`의 run 합산(`max_output_tokens` 등 `budget_caps`)이 `/tick`에서 작동합니다. 이 원장은 `cancelling`, `waiting_approval`, 만료 lease, 오래된 `run_version`의 호출을 막습니다(의도한 펜싱). 중지 요청 플래그(`stop_requested_at`)는 원장이 보지 않으므로 4.4의 RED는 이 연결로 초록이 되지 않습니다(보고서 확인, 이 묶음에서 시험하지 않음).

## 6. 남은 문제와 다음 묶음에 넘기는 것

- 이 연결로 `audit_required`가 켜진 운영에서 run의 `actor_id`가 uuid가 아니면 모델 호출이 `required model audit persistence failed`로 실패합니다. 운영 run의 actor는 uuid(점주 또는 서비스 주체)라 문제는 없다고 읽었지만, `actor_id`가 비uuid인 run 생성 경로가 있으면 그 경로는 깨집니다. 그런 경로는 찾지 못했습니다(`git grep`으로 `actor_id=` 생성처를 훑음, 전수 확인은 아님).
- 원장 장애가 `ModelCallBlocked`가 아니라 DB 예외로 호출자에게 올라갑니다(`test_ledger_outage_blocks_the_provider_call`이 현재 동작을 고정). `ModelCallBlocked`로 통일할지(run 실패와 재시도 정책)는 별도 결정입니다.
- `StaticModelGateway.audit` 목록과 라우터 캐시는 인스턴스 수명 동안 늘어납니다(보고서의 인접 관찰, 이 묶음 범위 밖).
- `docs/design/*.md`, `docs/plans/PLAN_70_...md`는 지침대로 고치지 않았습니다.

## 7. 4.0 결정과 다르게 해야 할 이유

(없음)

## 8. 마지막 확인: 잠금 잔여

`ls .../scratchpad/plan70/locks/`와 각 `owner.txt` 검사에서 이 묶음(`budget`)이 쓴 잠금은 0건입니다. 남은 키(apps, ecosystem-test, runtime, subagent-authority 등)는 모두 그래프 2차 묶음 소유입니다. 내가 잡은 `runtime`, `tick-driver-test`는 4.6과 4.16 커밋 직후에 풀었고, 지금 보이는 `runtime`은 다른 묶음이 새로 잡은 것입니다.

PG 시험 전용 정리: 사본 디렉터리 `scratchpad/plan70/snap-0d2973aa`와 진단용 플러그인 `scratchpad/plan70/budget_plugin`은 스크래치 폴더 안에만 있고 레포 작업 트리에는 아무것도 남기지 않았습니다. 레포에 남긴 미추적 파일은 없습니다(내 시험 파일 3개는 모두 커밋됨).
