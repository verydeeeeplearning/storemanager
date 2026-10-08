# Phase 4 사전 조사: 4.1 / 4.6 durable 예산 원장

조사 기준은 브랜치 `codex/plan70-agent-manager`의 HEAD(`3c74f1bd`)입니다. 파일은 고치지 않았고 시험도 실행하지 않았습니다. 줄 번호는 모두 HEAD에서 다시 읽은 값이며, 설계 문서와 R1 증거(`docs/release/plan70/evidence/r1-deep-agents-runtime.md`)의 줄 번호보다 뒤로 밀려 있습니다.

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.1 RED: 두 tick(두 조립)에 걸친 누적 상한 | `/tick` 에이전트 게이트웨이는 메모리 원장이라 새 조립은 누적이 0에서 시작합니다. 이를 재는 시험은 없습니다 | 새 시험 파일 2개(단위 센서, PG 시험). 기존 시험 `test/unit/agents/test_tick_driver_composition.py` 5곳은 대역을 손봐야 합니다 | 센서는 아니오, 누적 시험은 예 | 예(시험이 호출할 접점 이름) |
| 4.6 GREEN: `build_runtime_model_gateway` 연결 | 운영 호출처 0건. `build_tick_runtime`과 `_build_default_agent_driver`가 인자 없는 `build_model_gateway()`를 부릅니다 | `src/infrastructure/composition/runtime.py` 2곳(2544, 2910) | 구현은 아니오, 검증은 예 | 예(라우터 사용 여부, 기동 실패 처리, 감사 sink 동반) |
| 겹침 | 4.6은 `runtime.py`의 `build_tick_runtime`과 `_build_default_agent_driver`만 바꿉니다 | 4.4, 4.9, 4.14는 같은 파일의 다른 함수를 바꿉니다 | 해당 없음 | 해당 없음 |

## 설계 §4.11 1번 주장의 판정

| 주장 | 판정 | 근거 |
|---|---|---|
| `/tick` 에이전트 경로가 메모리 예산 원장을 씁니다 | 사실(확인) | `build_tick_runtime`은 `model_gateway`가 없으면 `build_model_gateway()`를 인자 없이 부릅니다(`src/infrastructure/composition/runtime.py:2907-2910`). 운영 진입점 `worker_main`은 `model_gateway`를 넘기지 않습니다(`src/infrastructure/api/worker_main.py:117-122`). 인자가 없으면 `StaticModelGateway.budget_ledger`의 기본값 `InMemoryModelBudgetLedger`가 됩니다(`src/infrastructure/model/gateway.py:587`). `build_model_gateway`는 `conn_factory`가 있을 때만 `PostgresModelBudgetLedger`를 붙입니다(`runtime.py:3592-3603`) |
| tick이나 인스턴스가 바뀌면 누적 상한이 초기화됩니다 | 부분 사실(확인) | 게이트웨이는 `build_tick_runtime` 조립 때 한 번 만들어지고 `runner` 클로저 바깥에 있습니다(`runtime.py:2907-2913`, `runner`는 `:3052`). 같은 인스턴스의 여러 tick은 같은 메모리 원장을 공유합니다. 초기화는 인스턴스가 바뀔 때 일어납니다. worker는 `min_instance_count = 0`이고(`infra/terraform/modules/runtime/main.tf:353`) 최대 5개입니다(`infra/terraform/modules/runtime/variables.tf:133-141`). 승인 대기 뒤 재개되는 run이 다른 인스턴스에서 구동되면 run 누적 사용량이 0부터 다시 쌓입니다 |
| `build_runtime_model_gateway`는 정의만 있고 운영 호출자가 없습니다 | 사실(확인) | `git grep -w`로 `src`, `scripts`, `test`를 찾았습니다. 정의 `runtime.py:3618`, 재수출 `src/infrastructure/composition/__init__.py:198,309`, 시험 `test/unit/test_composition.py:501,515`뿐입니다. PLAN_44(`d009c83a`)가 에이전트 층을 지우기 전에는 MON-03 Deep Agent 런타임과 inner agent가 이 함수를 불렀습니다(`git show d009c83a^:src/infrastructure/composition.py` 1116행, 1699행). 도너 에이전트 경로가 인자 없는 `build_model_gateway()`로 새로 조립되면서 호출처가 끊겼습니다 |

설계가 적지 않은 영향이 둘 더 있습니다.

첫째, 테넌트 월 예산 집행이 `/tick` 에이전트 경로에서 빠져 있습니다. 월 예산(`tenant_policies.monthly_model_budget_krw`, 서울 시간 기준 월)은 `reserve_monthly_budget_from_cursor`가 집행하고, 이 함수는 `PostgresModelBudgetLedger`와 `PostgresRunlessSpendLedger`만 부릅니다(`src/infrastructure/model/monthly_budget.py`, `src/infrastructure/model/budget_ledger.py:537`, `src/infrastructure/model/spend_ledger.py:116`). 메모리 원장은 월 예산을 보지 않습니다. 그런데 기본 정책의 run 누적 상한은 사실상 없습니다. `max_cost_krw`는 `UNCAPPED_COST_KRW = 1_000_000_000`이고 입력 1,000,000, 출력 393,216 x 200입니다(`src/infrastructure/policy/postgres_policy_provider.py:49-69`). 비용 상한은 `min(상한, 월 예산)`으로만 줄어듭니다(`:276`). 따라서 실질적인 벽은 월 예산 하나이고, 현재 `/tick` 에이전트 경로에는 그 벽이 없습니다.

둘째, 같은 gateway 구성이 감사와 관측도 바꿉니다. `conn_factory`가 없으면 `audit_sink`가 붙지 않아 `/tick` 모델 호출은 `audit_log`에 행을 남기지 않습니다(`runtime.py:3592-3603`, `gateway.py:1208-1209`). 운영의 `ActiveRuntimeTracer.model_cost_ref`는 `model_budget_reservations`에 settled 행이 있을 때만 비용 참조를 냅니다(`src/infrastructure/observability/runtime_trace.py:1225-1238`). 메모리 원장은 그 행을 쓰지 않으므로 운영 `/tick` 모델 호출은 `model.turn`을 내지 못하고 `guardrail.block ...:no-cost-ref`를 냅니다(`src/infrastructure/observability/tracing_gateway.py:105-121`). 이 부분은 코드를 읽어 추론한 것이며 실행으로 확인하지 않았습니다.

## 현재 구조: 게이트웨이 조립 위치와 원장 구현

| 호출자 | 위치 | 조립 | 원장 | run 필요 | 비고 |
|---|---|---|---|---|---|
| `/tick` 에이전트 driver(`build_tick_runtime`) | `runtime.py:2907-2910` | `build_model_gateway()` | `InMemoryModelBudgetLedger` | 해당 없음 | 같은 gateway가 `build_manager_message_runtime`(`:2913-2921`)과 `_build_default_agent_driver`(`:2923`)로 흘러갑니다. 감사 sink 없음 |
| `/tick` 대체 경로 | `runtime.py:2541-2548` | gateway가 None일 때 `build_model_gateway()` | 메모리 | 해당 없음 | 첫 조립이 실패해 gateway가 None이면 한 번 더 시도합니다 |
| API 대화(assistant) | `runtime.py:184` | `build_model_gateway(budget_ledger=PostgresRunlessSpendLedger(conn_factory))` | 판정은 메모리, 월 admission과 정산은 PG(`model_spend_events`) | 아니오 | `conn_factory`를 그대로 넘기면 `run claim mismatch`가 납니다(`runtime.py:168-180`, `test/unit/test_assistant_call_ceiling.py:79`의 `test_the_assistant_gateway_settles_into_the_runless_ledger`가 고정) |
| MON-03 dossier worker | `runtime.py:2031` | `build_model_gateway(app_factory)` | `PostgresModelBudgetLedger` | 예(`deep-agent:` 위임 lease) | 라우터는 쓰지 않습니다 |
| OKF 임베딩(run 위) | `runtime.py:3728` | `build_model_gateway(state_conn_factory, budget_ledger=None)` | `PostgresModelBudgetLedger` | 예 | `/tick` 안의 검색 도구가 쓰는 임베딩은 이미 durable입니다. 텍스트 호출만 메모리입니다 |
| OKF 인입 워커 | `runtime.py:4042` | `build_model_gateway(state_conn_factory, budget_ledger=PlatformCorpusBudgetLedger)` | 메모리(`_spent_krw`가 프로세스 메모리) | 아니오 | 전역 코퍼스 전용. 일반 경로가 쓰면 안 됩니다(`budget_ledger.py` docstring) |
| `build_runtime_model_gateway` | `runtime.py:3618` | `FrozenModelGatewayRouter` | 모델별 gateway가 `PostgresModelBudgetLedger` | 예 | 운영 호출자 0건 |

원장 구현은 세 가지입니다.

- `InMemoryModelBudgetLedger`(`budget_ledger.py:206`): `(tenant, run, request)`를 키로 프로세스 안에서만 누적합니다. lease와 `run_version`을 대조하지 않고, `_records` 사전을 지우지 않습니다(`:211`). 월 예산을 보지 않습니다.
- `PostgresModelBudgetLedger`(`budget_ledger.py:346`): `graph_runs` 행을 `FOR UPDATE`로 잠그고 run 상태(`created`, `context_loading`, `planning`, `running`, `resuming`), lease 소유자, `run_version`, 만료 시각을 확인합니다. 그다음 `model_budget_reservations`에서 run 누적을 합산하고, 같은 트랜잭션에서 테넌트 월 예약(`tenant_monthly_model_budget_reservations`)을 잡습니다.
- `PostgresRunlessSpendLedger`(`spend_ledger.py:65`): run이 없는 호출용입니다. 판정은 메모리 원장에 맡기고 월 admission과 정산만 PG에 남깁니다.

선택 지점은 `build_model_gateway` 안의 `conn_factory` 유무입니다. `budget_ledger` 인자가 있으면 그것이 먼저 들어가고(`runtime.py:3592-3593`), `conn_factory`가 있으면 `setdefault`로 `PostgresModelBudgetLedger`를 붙입니다(`:3601`).

## 4.1 `/tick` 에이전트 경로가 durable 예산 원장을 쓰는지 확인하는 시험

- 현재 상태: 위 판정 표와 같습니다. 이 차이를 고정하는 시험이 없습니다. 가까운 시험은 모두 이 접점을 거치지 않습니다.
  - `test/unit/test_composition.py:480-489`(`test_model_gateway_state_factory_uses_postgres_budget_ledger`)는 `build_model_gateway(lambda: None)`를 직접 불러 `conn_factory`를 준 경우만 봅니다.
  - `test/unit/test_assistant_call_ceiling.py`는 대화 경로의 호출 모양과 값 도착만 봅니다(AST 센서와 `_SentinelLedger`).
  - `test/integration/test_model_budget_ledger.py:85-112`(`test_gateway_bound_model_carries_actual_claim_to_postgres_budget_admission`)는 `StaticModelGateway`를 손으로 만들어 PG 원장을 붙입니다. 조립을 거치지 않습니다.
  - `test/integration/test_model_budget_ledger.py:115-146`은 원장 인스턴스 하나로 누적 상한을 봅니다. 두 조립을 비교하지 않습니다.
  - `test/integration/test_tenant_monthly_budget_pg.py:106`(`test_run_and_runless_stores_share_one_monthly_cap`)은 원장을 직접 부릅니다.
  - `test/integration/test_model_spend_accumulates_pg.py:209`(`test_the_assembled_assistant_gateway_holds_the_runless_ledger`)가 대화 경로의 조립 시험이며, `/tick` 쪽에 같은 모양의 시험이 없습니다.
- 수정 위치: 새 시험 파일 2개와 기존 시험 대역 보정입니다.
- 다른 항목과 겹치는 파일: 없습니다(시험 파일). 단 `test/unit/agents/test_tick_driver_composition.py`는 4.2~4.5 시험도 같은 파일에 넣을 가능성이 높아 충돌할 수 있습니다.
- RED 시험 안: 세 층으로 나눕니다.

  **A. 단위 센서(PG 불필요, 즉시 RED).** 새 파일 `test/unit/model/test_tick_gateway_is_durable.py`를 제안합니다.
  1. `test_no_bare_build_model_gateway_call_in_src`: `src/**/*.py`를 AST로 훑어 `build_model_gateway`의 인자 없는 호출(위치 인자 0개, `budget_ledger` 키워드 없음)을 찾고 비어 있어야 한다고 단언합니다. HEAD에서는 `runtime.py:2544`, `:2910` 두 곳이 걸려 RED입니다. 양성 대조로 같은 스캐너가 대화 경로의 `budget_ledger=` 호출과 `build_runtime_model_gateway` 안의 `conn_factory` 호출을 찾는지 먼저 확인합니다(`test_assistant_call_ceiling.py`와 같은 방식). 이 센서는 소스를 읽을 뿐이라 값이 도착하는지는 보지 못하므로 B와 짝으로 둡니다.
  2. `test_tick_runtime_hands_a_durable_gateway_to_the_agent_driver`: `runtime._build_default_agent_driver`를 인자 포착용 대역으로 바꾸고 `build_tick_runtime(app_factory=lambda: None, admin_factory=lambda: None, dispatcher=lambda ref: ref)`를 `driver` 없이 부른 뒤, 포착한 `gateway`가 라우터이고 `gateway.text_gateway_factory(<모델>).budget_ledger`가 `PostgresModelBudgetLedger`이며 `gateway.embedding_gateway.budget_ledger`도 그렇다고 단언합니다. HEAD에서는 `StaticModelGateway`(메모리)라 RED입니다. 주의: `driver is None` 분기가 개발 환경 변수만으로 조립되는지(MCP, sandbox, 서명 키 등)는 이 조사에서 확인하지 못했습니다(추정). 시험 작성 때 필요한 `monkeypatch`를 맞춰야 합니다.

  **B. PG 시험(누적이 실제로 걸리는지).** 새 파일 `test/integration/test_tick_gateway_budget_pg.py`(`pytestmark = pytest.mark.integration`)를 제안합니다. 픽스처는 `test_model_budget_ledger.py`의 `_seed`, `_run`, `_lease` 패턴과 `test_tenant_monthly_budget_pg.py`의 `_insert_policy`를 재사용합니다.
  1. `test_second_tick_assembly_is_stopped_by_the_first_assemblys_spend`: run 하나를 만들고(누적 상한 출력 100, 호출당 출력 60) lease를 겁니다. "첫 인스턴스"는 `build_tick_runtime`을 포착 방식으로 조립해 얻은 gateway, "둘째 인스턴스"는 같은 방법으로 다시 조립한 gateway입니다. 공급자 호출은 `src.infrastructure.model.deepseek_provider.make_deepseek_provider`를 대역으로 바꿔(`build_model_gateway`가 호출 시점에 가져오므로 가능) 호출 횟수를 셉니다. 첫 gateway로 `GatewayBoundModelFactory(ctx, gateway)`를 통해 호출하고 출력 55로 정산합니다. 둘째 gateway로 같은 run을 호출하면 `ModelCallBlocked`(이유 `remaining model budget exhausted`)가 나고 공급자 호출 수가 늘지 않아야 합니다. 55 + 60 > 100이기 때문입니다. HEAD에서는 둘째 조립의 메모리 원장이 0에서 시작하므로 호출이 통과해 RED입니다. 수치는 설계 안이며 `estimate_cost_krw`가 호출마다 최소 1원을 내므로(`src/domain/services/model_pricing.py`) 비용 대신 토큰 상한으로 걸어야 합니다.
  2. `test_tick_model_call_counts_against_the_tenant_month`: `tenant_policies`에 월 예산을 작게 넣고(`_insert_policy`), 포착한 gateway로 한 번 호출한 뒤 `tenant_monthly_model_budget_reservations`에 `source='run'` 행이 생겼는지, 월 예산을 넘기는 둘째 호출이 `tenant monthly model budget exhausted`로 막히는지 단언합니다. HEAD에서는 행이 0건이라 RED입니다. 기본 run 상한이 사실상 무한이므로(위 판정 표) 이 시험이 실제 운영에서 의미 있는 벽을 재는 시험입니다. 정책 행이 없으면 `reserve_monthly_budget_from_cursor`가 통과시키고 월 예약 행을 만들지 않으므로(`monthly_budget.py:82`) 정책 행 삽입이 필수입니다.
  3. (선택) `test_ledger_outage_blocks_the_provider_call`: 원장 연결 팩토리가 예외를 내면 공급자 호출이 0번이어야 합니다. 현재 동작은 아래 결정 4에 있습니다.

  **C. 조립 시험(대화 경로와 같은 모양, PG).** `test_model_spend_accumulates_pg.py:209`처럼 `DATABASE_URL`을 환경에 넣고 `build_tick_runtime`을 조립한 뒤 `composition.close_connection_pools()`를 `finally`에서 부릅니다(전역 커넥션 풀이 뒤 시험의 TRUNCATE와 다투는 것을 막기 위한 기존 규약). A-2의 PG 버전이며 B와 합쳐도 됩니다.
- 결정이 필요한 것: B가 부를 접점이 `build_tick_runtime`을 통한 포착인지, 4.6이 새로 만들 이름 있는 헬퍼(예: `_build_tick_model_gateway(app_factory)`)인지입니다. 권고안은 헬퍼를 만들어 두 호출처가 같은 헬퍼를 부르게 하고, 시험은 `build_tick_runtime`의 포착으로 건다는 것입니다. 헬퍼만 시험하면 `build_tick_runtime`이 헬퍼를 부르지 않아도 초록이 되기 때문입니다(`test_assistant_call_ceiling.py`가 적은 "호출 모양이 맞아도 값이 도착하지 않을 수 있다"와 같은 함정).
- 확인과 추정: 기존 시험 목록과 줄 번호는 확인입니다. A-2의 조립 환경, B의 수치, `make_deepseek_provider` 대역이 `DEEPSEEK_API_KEY`와 `DEEPSEEK_MODEL`을 어떻게 요구하는지는 추정입니다. `test_model_spend_accumulates_pg.py:230-232`가 `DEEPSEEK_API_KEY=test-only-not-called`, `DEEPSEEK_MODEL`을 환경에 넣는 선례입니다.

## 4.6 `build_runtime_model_gateway`를 `/tick` 에이전트 경로에 연결

- 현재 상태: 위 구조 표와 같습니다. `build_runtime_model_gateway(conn_factory, *, deepseek_timeout_s=None, deepseek_max_retries=None)`는 허용 모델 집합(`DEEPSEEK_ALLOWED_MODELS`, 기본은 `DEEPSEEK_MODEL` 하나)을 읽어 `FrozenModelGatewayRouter`를 만듭니다(`runtime.py:3618-3659`). 라우터는 `request.identity.model_name`으로 모델별 `build_model_gateway(conn_factory, text_model=...)`를 처음 쓸 때 만들어 캐시하고(`src/infrastructure/model/routing_gateway.py:61-70`), 임베딩은 별도 gateway 하나로 보냅니다(`:55-59`). 허용 목록에 없는 모델은 `route.block` 감사 후 BLOCK합니다(`:72-95`).
- 수정 위치:
  1. `build_tick_runtime`(`runtime.py:2907-2912`): `gateway = model_gateway`가 None일 때 `build_model_gateway()` 대신 `build_runtime_model_gateway(app_factory)`를 씁니다. 이 한 곳이 운영 경로를 바꿉니다. 같은 gateway가 `build_manager_message_runtime`(`:2913-2921`)과 `_build_default_agent_driver`(`:2923-2931`)로 전달되므로 에이전트 driver, mgr01 해석과 계획 소비자, 근거 대조(`parts.build_agent_grounding`), 업무 엔진(`build_work_engine_supplier`)이 모두 같은 gateway를 씁니다.
  2. `_build_default_agent_driver`(`runtime.py:2541-2548`): 대체 경로의 `build_model_gateway()`를 같은 헬퍼로 바꾸거나, 대체 경로를 없애고 호출자가 gateway를 반드시 넘기게 합니다. 지금은 첫 조립이 실패해 None이 넘어오면 같은 실패를 한 번 더 시도합니다.
  3. 두 곳이 같은 선택을 하도록 비공개 헬퍼 하나를 두는 것을 권합니다(두 곳이 어긋나면 4.1 센서 A-1이 잡습니다).
- 넘겨야 할 의존:
  - DSN/연결: `app_factory`(= `config._conn_factory(app_dsn)`, 앱 롤)를 넘깁니다. dossier worker(`runtime.py:2031`)와 같은 롤입니다. 앱 롤에 필요한 권한은 migration에 있습니다(`0026_model_budget_ledger.sql`의 `GRANT SELECT/INSERT/UPDATE ... TO app`, `0111`, `0112`). 원장은 호출마다 연결을 열고 `GucTenantScope(tenant_id)`로 RLS를 적용합니다(`budget_ledger.py:416-417`).
  - 테넌트: 원장이 `request.identity.tenant_id`로 스스로 씁니다. 별도로 넘길 것이 없습니다.
  - run 문맥: 모든 `/tick` 모델 요청이 이미 `build_agent_model_request(ctx, ...)`를 거쳐 `lease_owner=ctx.lease_owner`, `run_version=ctx.run_version`을 싣습니다(`src/infrastructure/agents/model_seam.py:225-246`). 호출처는 `GatewayBoundModelFactory`(`:158`), `standard_judge._ask_model`(`standard_judge.py:202`), `dossier_producer`(`:143`)이고 `src`의 직접 `.complete()` 호출은 이 셋 외에 대화(`assistant/`)와 OKF뿐입니다. `ctx`는 `RunContextResolver`가 `claimed.lease_owner`, `claimed.run_version`으로 만듭니다(`runtime.py:1709-1714`). 따라서 추가 인자는 필요 없습니다.
  - 타임아웃: 기존과 같이 `deepseek_timeout_s=None`, `deepseek_max_retries=None`을 두면 환경 변수(`DEEPSEEK_TIMEOUT_S`, `DEEPSEEK_MAX_RETRIES`)를 따릅니다. 운영 환경은 `DEEPSEEK_ALLOWED_MODELS=deepseek-v4-flash,deepseek-v4-pro`, `DEEPSEEK_MODEL=deepseek-v4-flash`를 이미 싣고 있습니다(`.github/workflows/backend-deploy.yml:797`).
- 다른 호출자와의 차이:
  - 대화 경로는 run이 없으므로 `PostgresModelBudgetLedger`를 쓰면 안 되고(`run claim mismatch`), 이 변경은 대화 경로를 건드리지 않습니다. `test_assistant_call_ceiling.py`가 그 경계를 고정합니다.
  - dossier worker는 이미 durable이며 라우터가 없습니다. 이 변경 후 `/tick`과 dossier worker의 모델 선택 규칙이 달라집니다(`/tick`: 고정된 모델로 라우팅, worker: 환경 모델 하나). 둘을 맞출지는 결정 1에 적었습니다.
  - OKF 임베딩은 `/tick` 안에서 이미 run 위 PG 원장을 씁니다(`runtime.py:3728`). 변경 후 같은 run의 텍스트와 임베딩이 같은 `model_budget_reservations` 합산에 들어갑니다. 지금은 임베딩만 합산됩니다.
- 이 변경이 함께 바꾸는 동작(검증 필요):
  1. 감사 sink: `RepositoryAuditSink`가 붙어 `/tick` 모델 호출마다 `audit_log`에 `model_gateway.*` 행이 생기고, 운영에서는 `audit_required=True`라 감사 쓰기 실패가 `RuntimeError("required model audit persistence failed")`로 호출을 실패시킵니다(`runtime.py:3602-3603`, `gateway.py:1207-1216`).
  2. 관측: 운영에서 `model.turn`이 처음으로 발화합니다(위 판정 표 둘째 영향). `validate_terminal`의 커버리지 기대와 트레이스 양이 바뀝니다. `test/unit/agents/test_tick_driver_tracing.py`와 `test/integration/test_trace_*` 계열을 같이 돌려야 합니다(추정, 이름은 미확인).
  3. 상태 확인: PG 원장은 `cancelling`과 `waiting_approval` run, 만료된 lease, 오래된 `run_version`의 호출을 막습니다. 즉 lease를 잃은 인스턴스의 호출은 다음 모델 호출에서 차단됩니다. 이는 의도한 펜싱입니다. 반면 중지 요청 플래그(`stop_requested_at`)는 원장이 보지 않습니다(원장 SQL에 없음). 중지 요청은 다음 claim에서만 소비되므로(`src/infrastructure/kernel/run_queue.py:359-380`) 4.4의 RED는 이 변경으로 초록이 되지 않습니다.
  4. 라우터 특성: 허용 목록에 없는 고정 모델은 BLOCK됩니다. 고정 모델이 `DEEPSEEK_REVIEW_MODEL`(deepseek-v4-pro)과 같은 run은 모델별 gateway의 review 슬롯이 비어(`runtime.py:3554`) 근거 대조 호출이 막힙니다. 막히는 방향이라 안전하지만 canary 후보가 v4-pro라면 근거 대조가 전부 막힙니다.
  5. 연결 비용: 모델 호출마다 reserve와 settle 트랜잭션이 각각 연결을 엽니다. 앱 롤 풀 크기는 `STOREOS_DB_POOL_MAX=3`입니다(`backend-deploy.yml:797`). 동시성 4, 인스턴스당 호출이 겹치면 대기할 수 있습니다(추정, 측정 없음).
- 기존 시험에 미치는 영향(확인):
  - `test/unit/agents/test_tick_driver_composition.py`의 364, 392, 448, 556, 718행이 `comp.runtime.build_model_gateway`를 인자 없는 람다로 바꿉니다. 대체 경로가 `build_runtime_model_gateway`를 부르면 이 패치는 더 이상 가로채지 않습니다. 개발 환경에서는 `build_runtime_model_gateway(lambda: None)`가 조립되므로(`test_composition.py:492-504` 선례) 대부분 통과할 것으로 보이나(추정), 대역이 의도를 잃습니다. 보정 방법은 `gateway=_Gateway()`를 직접 넘기는 것입니다.
  - `test/unit/test_composition.py`의 `test_runtime_model_gateway_uses_deployment_model_allowlist`(`:492`), `test_runtime_model_gateway_rejects_missing_default_model`(`:507`)은 그대로 유지됩니다.
  - `docs/release/plan70/phase2-manifests/p2-manifest-a2.md:343`과 `docs/release/plan70/dead-code-inventory-20261007.md:217`은 4.6 결과에 따라 `build_runtime_model_gateway`와 `routing_gateway.py`의 삭제 명세를 폐기하거나(연결할 때) 삭제로 되돌립니다(연결하지 않고 `build_model_gateway(app_factory)`로 갈 때).
- 다른 항목과 겹치는 파일: `src/infrastructure/composition/runtime.py`(4.4, 4.9가 `build_agent_tick_driver`의 `driver` 클로저를, 4.14가 `build_agent_kernel_tools`와 `_build_default_agent_driver`의 `kernel_tools_for`를 바꿀 수 있음). 4.6이 바꾸는 줄(2541-2548, 2907-2912)은 그 함수들과 겹치지 않으므로 한 파일에서 따로 커밋할 수 있습니다. `parts.py`는 4.6이 바꾸지 않습니다. 4.3(`StoreId("None")`)이 `parts.py:2837`의 `_agent_context`를 바꾸고, 4.2와 4.7이 `src/infrastructure/agents/apps.py`(`create_deep_agent`, `SubAgent`)를, 4.5가 `src/infrastructure/agents/tick_driver.py`(`recursion_limit`)를 바꿉니다. 4.6은 이 셋과 겹치지 않아 Phase 4에서 가장 먼저, 독립 커밋으로 낼 수 있습니다.
- RED 시험 안: 4.1의 A와 B를 그대로 씁니다(4.1이 RED, 4.6이 GREEN이므로 같은 시험입니다).
- 결정이 필요한 것: 아래 '결정이 필요한 것' 절.
- 확인과 추정: 호출처, 줄 번호, 생성자 인자, 요청에 lease가 실리는 경로는 확인입니다. 연결 풀 대기, `model.turn` 변화의 실제 양, canary 후보가 v4-pro인지는 추정이거나 미확인입니다.

## 결정이 필요한 것

| 번호 | 결정 | 선택지 | 권고안과 근거 |
|---|---|---|---|
| 1 | 연결 대상 | (a) `build_runtime_model_gateway(app_factory)`(계획서 문구). 고정 모델 라우팅과 PG 원장과 감사 sink가 함께 옵니다. (b) `build_model_gateway(app_factory)`. dossier worker와 같고 PG 원장과 감사 sink만 옵니다 | (a)를 권합니다. 준비 상태 검사 `_runtime_registry_ready`가 `model_versions`의 모든 트래픽 행의 모델이 `DEEPSEEK_ALLOWED_MODELS`에 있기만 하면 통과시키므로(`runtime.py:888-921`), 허용 모델 중 `DEEPSEEK_MODEL`이 아닌 모델로 고정된 run이 존재할 수 있습니다. 단일 gateway는 그런 run을 `model ... not allowed`로 막습니다(`gateway.py:1357-1358`). (b)로 가면 `routing_gateway.py`와 `build_runtime_model_gateway`가 다시 죽은 코드가 되어 phase2 manifest의 삭제 명세를 되살려야 합니다. 단 (a)는 canary 후보가 review 모델과 같을 때 근거 대조가 막히는 부작용이 있으므로 4.6 커밋 메시지에 적어야 합니다 |
| 2 | 예산 단위 | 현재 있는 두 층을 유지: (i) run 누적(고정된 정책 스냅샷의 `budget_caps`, `model_budget_reservations`), (ii) 테넌트 서울 월 비용(`tenant_policies.monthly_model_budget_krw`, run과 runless와 매장 전부 합산). 매장 단위나 일 단위 원장은 없습니다(`store_id`는 기록만 됨, `max_runs_per_day`는 run 개수) | Phase 4에서는 새 단위를 만들지 않고 연결만 합니다. 이유: (ii)가 실질적인 벽이고 이미 `run`과 `runless`를 한 잠금으로 직렬화합니다(`monthly_budget.py:99`). 매장 단위가 필요하면 별도 설계가 필요합니다 |
| 3 | 상한 값의 출처 | run 누적 상한은 코드 상수(`PostgresPolicyProvider._DEFAULT_BUDGET_CAPS`)이고 비용은 `min(1e9원, 월 예산)`입니다. 월 예산은 `tenant_policies` 컬럼으로 관리 API(`control_plane.py`)에서만 설정하며 기본값 0은 run 생성을 거부합니다(`0015_phase2_platform.sql:77`, `postgres_policy_provider.py:273-274`) | 이 연결 작업에서는 값을 바꾸지 않고 4.10 '한도 값 정리'에 넘기기를 권합니다. 단 4.10은 run 비용 상한이 사실상 월 예산과 같다는 사실을 입력으로 받아야 합니다. 매니저의 회차 run은 모델을 자주 부르므로 run별 비용 상한을 월 예산보다 낮게 두고 싶은지는 제품 판단입니다 |
| 4 | 원장 장애 시 동작 | 현재 동작: PG `reserve`가 DB 예외를 내면 게이트웨이가 잡지 않고(`gateway.py:669`, `:915`에 try 없음) 예외가 driver까지 올라가 공급자 호출은 일어나지 않고 run 시도가 실패해 바깥 재시도 정책으로 갑니다. `settle` 실패는 게이트웨이가 잡아 `mark_unknown`을 남기고 BLOCK("model usage settlement pending reconciliation")을 돌려주며 예약은 월 합계에 남습니다(`gateway.py:753`, `:1014`). 대화용 runless 원장은 reserve 실패를 명시적 거절 반환으로 처리합니다(`spend_ledger.py:129-138`) | fail-closed를 유지하고 메모리 원장으로 대체하는 경로를 만들지 않기를 권합니다. 대체 경로가 곧 이번에 막으려는 결함입니다. 다만 `PostgresModelBudgetLedger.reserve`가 예외를 올리는 방식과 runless의 반환 방식이 다르므로, 장애를 `ModelCallBlocked`로 통일할지(run 실패 vs 재시도)는 4.1 선택 시험 B-3으로 현재 동작을 고정한 뒤 정하면 됩니다 |
| 5 | 기동 실패 처리 | `build_tick_runtime`은 gateway 조립 예외를 prod에서도 경고 로그로 삼키고 `agent_driver=None`, `driver_kind="unconfigured"`로 기동합니다(`runtime.py:2909-2912`, `:3045-3049`, `:3233`). 라우터는 `DEEPSEEK_MODEL`이 `DEEPSEEK_ALLOWED_MODELS`에 없으면 `RuntimeError`를 냅니다(`runtime.py:3635`) | prod에서는 기동 시 예외를 올리기를 권합니다. dossier worker가 이미 그렇게 합니다(`runtime.py:2031-2037`). 4.6 이후에는 환경 변수 오타 하나가 에이전트 전체를 조용히 끄므로(run은 claim되고 실패) 위험이 커집니다. 단 이것은 4.6 범위를 넘는 동작 변경이라 사용자 확인이 필요합니다 |
| 6 | 감사 sink 동반 | 연결하면 `/tick` 모델 호출이 `audit_log`에 행을 남기고 prod에서 감사 쓰기 실패가 호출 실패가 됩니다 | 받아들이기를 권합니다. dossier worker, OKF 경로와 같은 규칙이고 모델 호출 감사가 빠진 것이 오히려 결함입니다. 다만 `audit_log` 쓰기량이 늘므로 보존 기한 정책이 있는지 확인이 필요합니다(미확인) |

## 겹치는 파일 요약

| 파일 | 4.1/4.6 | 다른 Phase 4 항목 | 충돌 위험 |
|---|---|---|---|
| `src/infrastructure/composition/runtime.py` | `build_tick_runtime`(2907-2912), `_build_default_agent_driver`(2541-2548) | 4.4, 4.9: `build_agent_tick_driver`의 `driver` 클로저(1700-1960). 4.14: `build_agent_kernel_tools`(2247), `_build_default_agent_driver`의 `kernel_tools_for` 인자 | 같은 파일이지만 줄 범위는 다릅니다. 4.14가 `_build_default_agent_driver`를 같이 만지면 같은 함수 안에서 인접 편집이 됩니다 |
| `src/infrastructure/composition/parts.py` | 바꾸지 않음 | 4.3: `_agent_context`(2837), 4.1~4.5 전반의 `_default_agent_graph`와 `_default_agent_container` | 없음 |
| `src/infrastructure/agents/` 조립 파일 | 바꾸지 않음 | 4.2, 4.7: `apps.py`. 4.5: `tick_driver.py`. 4.12: `subagent_authority.py` | 없음 |
| `test/unit/agents/test_tick_driver_composition.py` | 대역 5곳 보정 | 4.2~4.5가 같은 파일에 시험을 추가할 가능성 | 병합 충돌 가능. 4.1 시험은 새 파일로 분리하면 줄입니다 |
| `test/unit/test_composition.py` | 변경 없음 | 없음 | 없음 |
| `docs/release/plan70/phase2-manifests/p2-manifest-a2.md`, `dead-code-inventory-20261007.md` | 연결하면 삭제 명세 폐기 표기 | 없음 | 문서 갱신 누락만 주의 |

실행 묶음 제안: 4.1의 A-1과 A-2(RED)를 먼저 커밋하고, 4.6(GREEN)과 B 시험을 같은 묶음으로 낼 수 있습니다. 4.6은 Phase 4의 다른 항목과 파일 범위가 겹치지 않아 순서에 제약이 없습니다. 다만 4.4, 4.9가 만들 실행 확인 middleware의 시험은 PG 원장이 붙은 뒤에도 같은 결과를 내는지(`cancelling`, 만료 lease가 원장에서 먼저 막히는 경우와 겹치는지) 4.6 이후에 확인하는 편이 안전합니다.

## 확인과 추정

확인(HEAD에서 직접 읽음):
- `/tick`의 게이트웨이 조립 두 곳과 `worker_main`이 gateway를 넘기지 않는 것
- `build_model_gateway`의 `conn_factory`에 따른 원장과 감사 sink 선택
- 세 원장 구현의 검사 항목(lease, run_version, 상태, 월 예약)
- 모든 `/tick` 모델 요청이 lease와 `run_version`을 싣는 경로
- 기본 정책 상한이 사실상 무한이고 월 예산으로만 접힌다는 것
- `PlatformCorpusBudgetLedger`의 `_spent_krw`가 프로세스 메모리라는 것(인접 사실, 이번 범위 밖)
- worker가 scale-to-zero이고 최대 5개라는 것
- 기존 시험이 `/tick` 조립을 거치지 않는다는 것(위 목록)

추정(코드를 읽어 추론했거나 실행하지 못한 것):
- 운영 `/tick` 에이전트 호출이 현재 `model.turn`을 못 낸다는 것
- 개발 환경 변수만으로 `build_tick_runtime`의 `driver is None` 분기가 시험에서 조립되는지
- 시험 B의 토큰 수치
- 연결 풀 대기와 `audit_log` 증가량, `claimed` 상태가 모두 `_MODEL_CALLABLE_STATUSES` 안에 있는지(`CLAIMABLE_STATES`는 `waiting_approval`, `cancelling`, 종결 상태를 뺀 나머지이고 `dispatching`이 포함되지만 `src`에서 이 상태로 전이시키는 코드는 찾지 못했습니다)
- 인접 관찰: 장기 실행 gateway의 `StaticModelGateway.audit` 목록(`gateway.py:584`)과 `InMemoryModelBudgetLedger._records`는 지우는 코드가 없어 인스턴스 수명 동안 늘어납니다. 4.6 후 `/tick` 경로에서는 원장 쪽이 PG로 바뀌어 `_records`는 사라지지만 `audit` 목록은 남습니다. 이번 범위 밖입니다.
