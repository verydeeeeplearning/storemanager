# 기술 스펙 — 내 가게 매니저 (Store OS)

> **성격**: 이 저장소가 **실제로 무엇으로, 어떻게 만들어져 있는가**를 기술하는 엔지니어링 문서다.
> 제품이 *무엇을 해야 하는가*(행동 계약)는 `내가게매니저_제품SPEC_v1.0.md`가 소유한다.
>
> **충돌 위계** (`docs/HARNESS_PROTOCOL.md §0`): 제품SPEC·`TESTING.md` > `src/domain/interfaces/ports/` > PLAN_27/28/29 > 개별 PLAN > **본 문서**.
> 본 문서는 계약을 재정의하지 않는다. 코드와 어긋나면 **코드가 이긴다.**
>
> **작성일**: 2026-08-07

---

## 1. 시스템 개요

**내 가게 매니저(Store OS)** 는 자영업 매장 운영을 대신 수행하는 **에이전트 운영체제**다. 사람이 요청할 때 응답하는 챗봇이 아니라, **주기적으로 스스로 깨어나(tick) 매장 상태를 감지하고 판단해 행동을 제안·집행**하는 자율 루프다.

핵심 설계 명제는 하나다 — **에이전트의 자율성은 프롬프트가 아니라 코드와 테스트로 제한한다.**

권한 강제, 테넌트 격리, 자율성 게이트, 룰엔진 결정성은 전부 LLM 지시문 밖에 있다. LLM이 무엇을 출력하든 바꿀 수 없는 층에서 강제된다. 이 명제가 아키텍처 전반의 형태를 결정한다.

### 1.1 아키텍처 한 줄 요약

```
Cloud Scheduler ──POST /tick──> FastAPI (api 컨테이너)
                                   │
                                   ├─ RunQueue.claim_due (SKIP LOCKED, lease)
                                   ├─ GraphRunDriver → LangGraph capability graph
                                   │     Sense → Orient → Decide → [Gate] → Act
                                   │                                 │
                                   │                          interrupt() → HITL
                                   │                          (PostgresSaver 체크포인트)
                                   ├─ Outbox dispatch (멱등, exactly-once)
                                   └─ TickReport
```

외부 부작용은 **그래프가 직접 일으키지 않는다.** 전부 outbox에 적재된 뒤 승인·인가를 통과해야 dispatch된다. 이것이 "자동 제출 금지" 불변식의 물리적 근거다.

---

## 2. 기술 스택 (실측)

### 2.1 백엔드

| 항목 | 값 |
|---|---|
| 언어 | Python **≥3.12** (컨테이너는 3.12.13) |
| 패키지 매니저 | **uv** (`uv.lock` frozen, `package = false` 가상 프로젝트) |
| 웹 프레임워크 | FastAPI ≥0.135 + uvicorn[standard] ≥0.34 |
| 에이전트 런타임 | **langgraph ≥1.2,<2** · langchain ≥1.3,<2 · langchain-core ≥1.4,<2 |
| 비동기 서브에이전트 | **deepagents ≥0.6.11,<0.7** (MON-03 dossier 전용) |
| 지속 체크포인트 | langgraph-checkpoint-postgres ≥3.1,<4 (PostgresSaver) |
| MCP | langchain-mcp-adapters ≥0.3,<0.4 + jsonschema ≥4.26 |
| DB 드라이버 | psycopg[binary] ≥3.2 |
| LLM (텍스트) | **langchain-deepseek ≥1,<2** (ChatDeepSeek, `deepseek-v4-flash`) — PLAN_44 Phase 4 |
| LLM (임베딩·비전) | openai ≥2,<3 — **OKF 전용** |
| 관측성 | **langfuse ≥4.14.4,<5**(self-host) · opentelemetry-sdk ≥1.20 + OTLP HTTP exporter (env-gated, 기본 off) |
| 보안 | PyJWT[crypto] ≥2.10 (JWKS ES256/RS256) · cryptography ≥49 (Ed25519) · google-auth (Cloud Scheduler OIDC) · Pillow ≥12.2 (이미지 정화) |

> **langgraph 1.x floor가 하드 요구사항**이다. 0.x→1.x에서 `interrupt`/`Command`/`PostgresSaver` API가 대변경돼 하위 버전에서는 import 자체가 깨진다.

**개발 도구**: pytest ≥9.0 · pytest-cov ≥6.0 · ruff ≥0.6 (line-length 100, `E,F,I,UP,B`) · mypy ≥1.11 (`files = ["src"]`)

### 2.2 프론트엔드

| 표면 | 스택 |
|---|---|
| 웹 대시보드 (`web/`) | **Next.js 16.2.10** · React 19.2.7 · TypeScript 6.0.3 · `@supabase/ssr` 0.12.0 · vitest 4.1.10 |
| 직원 앱 (`mobile/`) | **Expo 57.0.4** · expo-router · expo-secure-store · `@supabase/supabase-js` 2.110.2 |
| 워크스페이스 | pnpm (`pnpm-workspace.yaml`: `web`, `mobile`) |
| E2E | Playwright (`e2e/`) |

---

## 3. 아키텍처 — Clean Architecture 4계층

의존은 **안쪽으로만** 흐른다. 이 규칙은 권고가 아니라 `test/harness/test_clean_arch_boundaries.py`의 **AST import 가드가 강제**한다. 위반 import는 pytest 실패다.

```
domain (107 py)  ←  application (50 py)  ←  infrastructure (148 py)
   외부의존 0          ports에만 의존           외부의존 합법 (유일)
```

### 3.1 계층별 구성 (실측 파일 수) (2026-09 시점 값, 현재와 다름)

> **2026-10-08 PLAN_70 개정.** 이 절과 바로 위 그림의 파일 수(domain 107, application 50, infrastructure 148)와 하위 폴더별 수는 2026-09 시점의 측정값이며 현재와 다릅니다. 2026-10-08 측정에서는 세 계층이 각각 약 229개, 59개, 352개의 `.py` 파일입니다. 숫자는 다시 어긋나므로 현재 값은 계층마다 `git ls-files -- 'src/domain/*.py' | wc -l`처럼 직접 측정합니다(`src/application`, `src/infrastructure`도 같은 방식입니다). 또한 `capability_tick`과 `kernel`은 PLAN_44 Phase 3(`d009c83a`)에서 삭제했고, `composition.py`는 `src/infrastructure/composition/` 패키지로 나뉘었습니다.

**`src/domain/` — 107 파일**

| 하위 | 수 | 내용 |
|---|---|---|
| `services/` | 53 | 도메인 서비스 — 판정 로직의 정본. api에서 추출된 순수 함수군 |
| `entities/` | 21 | `attendance` `manager_case` `incident` `customer_case` `payroll` `shift` `margin` `grant` `write` 등 |
| `value_objects/` | 15 | `enums` `identifiers` `approval` `approval_saga` `run_state` `executable_digest` `model` 등 |
| `interfaces/` | 12 | **`ports/` 패키지** — 단일 포트 표면 |
| `errors/` | 1 | 도메인 예외 |

**stdlib + `src.domain` 외 import 0.** ORM·HTTP·프레임워크 객체가 이 층에 들어오지 않는다.

**`src/application/` — 50 파일**
`use_cases/` 34개가 중심. `automations/` `rbac` `capability_tick` `run_context` `kernel`.
**infrastructure를 직접 import하지 않는다** — 포트 인터페이스에만 의존한다.

**`src/infrastructure/` — 148 파일**

| 하위 | 수 | 역할 |
|---|---|---|
| `api/` | 25 | FastAPI 라우터 + `main.py`(앱 팩토리) |
| `runtime/` | 20 | tick 루프·그래프 드라이버·체크포인터·리스·쿼터·canary |
| `okf/` | 15 | 지식 플레인 어댑터(AGE·pgvector·인입·비전) |
| `drivers/` | 13 | 외부 데이터 소스(bizinfo·data.go.kr·법령·POS·국세청) |
| `persistence/` | 10 | Postgres 리포지토리·RLS 스코프·**마이그레이션** |
| `model/` | 9 | ModelGateway·프로바이더·예산원장·감사싱크 |
| `kernel/` | 9 | 커널 |
| `evaluation/` | 7 | eval·promotion |
| `outbox/` | 6 | 아웃박스 디스패치·사가 |
| `agents/` | 6 | inner agent·MON-03 deep agent·모델 리플레이 |
| `observability/` | 4 | LangSmith·OTel exporter |
| `sandbox/` `policy/` `memory/` `mcp/` `deploy/` `storage/` `security/` `auth/` | 각 2~3 | — |
| `composition.py` | 1 | **composition root** — DI가 일어나는 유일한 장소 |

### 3.2 Contract-first: `ports` 패키지

`src/domain/interfaces/ports/`가 **단일 포트 표면**이다. 물리 파일은 주제별로 나뉘고 `__init__.py`가 전량 재수출한다 — import 경로는 `src.domain.interfaces.ports` 하나로 유지된다.

| 모듈 | 클래스 수 | 소유 계약 |
|---|---|---|
| `tool_execution.py` | 16 | 툴 호출·정책 게이트·실행 봉투 |
| `eval_automation.py` | 8 | 평가·승급·자동화 |
| `state_runtime.py` | 11 | 상태 저장·런큐·체크포인트 |
| `model_gateway.py` | 12 | 모델 호출·예산·데이터클래스 |
| `runtime_control.py` | 7 | 런타임 노브 |
| `inner_agent.py` | 6 | bounded inner loop |
| `adapters.py` | 3 | 외부 어댑터 |
| `knowledge.py` | 3 | OKF 지식 플레인 |
| `policy.py` | 3 | 정책 스냅샷 |
| **합계** | **69** | |

> **2026-10-08 PLAN_70 개정.** 위 표의 모듈, 클래스 수, 합계는 2026-09 시점의 값이며 현재와 다릅니다. `inner_agent.py`는 PLAN_44 Phase 3(`d009c83a`)에서 삭제했습니다. 2026-10-08 측정에서 `model_gateway.py`는 13개, `runtime_control.py`는 10개로 늘었고, 표에 없는 모듈이 많이 추가되었습니다. 예를 들어 `assistant.py`, `work_plan.py`, `manager_wakeups.py`, `manager_reassessment.py`, `onboarding.py`, `manager_source_events.py`, `manager_instruction_conflicts.py`가 있습니다. 이 표는 '클래스 수'가 Protocol만 센 값인지 모든 최상위 클래스를 센 값인지 정의하지 않습니다. 위 측정은 모든 최상위 클래스 기준이며, 현재 값은 `ports/`의 각 모듈에서 최상위 `ClassDef`를 세는 AST 명령으로 측정합니다. 예: `uv run python -c "import ast,pathlib;print({p.name:sum(isinstance(n,ast.ClassDef) for n in ast.parse(p.read_text(encoding='utf-8')).body) for p in sorted(pathlib.Path('src/domain/interfaces/ports').glob('*.py')) if p.name not in ('__init__.py','common.py')})"`

**포트 변경 규약**: 계약을 바꾸면 한 PR 안에서 `ports/` 패키지 + `test/unit/domain/test_runtime_contracts.py`(sentinel) + `TESTING.md`를 함께 갱신한다.

---

## 4. 도메인 모델

### 4.1 세 개의 독립 축 (SPEC §5.3)

혼동하기 쉬운데, 서로 다른 축이다.

| 축 | 값 | 의미 |
|---|---|---|
| **MutabilityTier** | T0~T3 | 에이전트가 **바꿀 수 있는가**. `T0` = 룰엔진·결제·RBAC → **에이전트 변경 영구 불가** |
| **AutonomyLevel** | L0~L4 | 에이전트가 **얼마나 스스로 하는가**. L0 관찰 → L4 오토파일럿 |
| **ActionRiskTier** | R0~R4 | 행동이 **얼마나 위험한가**. 런타임 계약이라 `ports`에 위치 |

`Role`은 5종: `platform` · `tenant` · `store_mgr` · `staff` · **`agent`**.
에이전트는 독립 주체로 모델링되며 **staging까지만** 가능하다 — 최종 제출 권한이 없다.

### 4.2 Capability 카탈로그 (13개, 실제 outer run 허용 5개)

`src/domain/services/capability_catalog.py`가 서버 소유 메타데이터로 보유한다. 각 capability는 **어떤 판단 방식을 쓸 수 있는지**를 선언하고, 그 선언이 런타임에서 강제된다.

| id | 기능(F01~F10) | 용도 | 데이터등급 | 최대위험 | 판단 방식 |
|---|---|---|---|---|---|
| `mgr01` | F03,F05,F06 | manager_intake | confidential | R2 | typed_model, bounded_inner_agent |
| `mon03` | F06 | grant_match | internal | R3 | outer_graph, typed_model, **bounded_inner_agent, async_deep_agent** |
| `exe01` | F02 | manual_check | internal | R3 | outer_graph, typed_model, **bounded_inner_agent** |
| `peo01` | F03 | schedule_explain | confidential | R3 | outer_graph, typed_model |
| `peo02` | F02,F03,F04 | schedule_explain | confidential | R3 | outer_graph, typed_model |
| `lab01` | F04 | support_reply | confidential | R2 | outer_graph, typed_model |
| `mon02` | F05,F10 | margin_explain | internal | R1 | **deterministic** |
| `exe02` | F07 | order_proposal | internal | **R4** | deterministic |
| `int01` | F01,F10 | store_monitor | internal | R1 | deterministic |
| `int02` | F03,F07,F10 | demand_forecast | internal | R2 | deterministic |
| `inc01` | F09 | store_monitor | confidential | R2 | deterministic |
| `gro01` | F08 | review_reply | confidential | R3 | deterministic, typed_model |
| `gro03` | F10 | campaign_preview | confidential | R3 | deterministic |

**DecisionMode 5종** — 아래로 갈수록 자유도가 크고, 그만큼 좁은 capability에만 허용된다.

1. `deterministic` — 룰엔진. LLM 미개입. `ruleset` 아티팩트 필수
2. `outer_graph` — LangGraph 상태머신. `graph` 아티팩트 필수
3. `typed_model` — 구조화 출력 모델 호출. `prompt`+`model`+`model_policy` 3종 필수
4. `bounded_inner_agent` — 제한된 LangChain 내부 루프
5. `async_deep_agent` — 비동기 Deep Agent. **`async_job_kind` 지정 필수**

**`async_deep_agent`는 `mon03`만 허용한다.** `bounded_inner_agent`는 `mon03`·`exe01`에 허용하며, `mgr01`은 실제 자료 조회·비공개 지시 해석을 위한 staged 계약이다. `mgr01`의 메시지 생산자·실행 프로필·결과 소비자가 연결되기 전에는 `outer_graph`를 허용하지 않는다. 조회 결과는 관측이며 정규화 이벤트나 Decision의 권한 근거를 대신하지 않는다.

카탈로그는 `__post_init__`에서 **불변식을 생성 시점에 강제**한다 — 예: `typed_model`인데 `model_policy` 아티팩트가 없으면 객체 생성 자체가 실패한다.

---

## 5. 런타임 — 자율 루프

### 5.1 `POST /tick` — 한 패스

`src/infrastructure/runtime/tick.py::run_tick()`. 외부 스케줄러가 호출하는 유일한 진입점이다.

```python
run_tick(queue, run_store, outbox, driver, dispatcher, scope, worker_id,
         limit=10, quota=None, lease_heartbeat_seconds=60.0,
         deadline_monotonic=None, required_run_window_seconds=0.0) -> TickReport
```

**설계 특성**

- **멱등** — lease claim + outbox UNIQUE 제약의 조합으로 보장. 중복 tick이 중복 부작용을 만들지 않는다
- **DB-as-queue** — 별도 메시지 브로커 없음. `claim_due`가 `SKIP LOCKED`로 경합 없이 단건 클레임
- **리스 하트비트** — `_LeaseHeartbeat`가 장기 실행 run의 리스를 갱신. 갱신 실패 시 `lease_lost`로 기록
- **데드라인 인지** — `deadline_monotonic` 초과 예상 시 새 run을 시작하지 않고 `deadline_exhausted` 반환 (Cloud Run 요청 타임아웃 대응)
- **쿼터 방어** — 쿼터 거부된 run은 그래프에 진입하지 않으며, `max_claims = min(100, limit*10)`로 스캔을 제한해 **한 테넌트가 스케줄러 한 요청을 독점하지 못하게** 한다
- **입력 검증** — `limit`은 0~100 정수만 허용

**`TickReport`** 필드: `advanced` `completed` `dispatched` `quota_denied` `claimed` `driven` `lease_lost` `deadline_exhausted`.

> `completed`는 **terminal 전이된 run 전부**다 — `failed`·`policy_denied` 포함. 성공 여부의 정본은 `graph_runs.termination_reason`이지 이 필드가 아니다.

### 5.2 그래프 (`runtime/graph_driver.py`)

세 종류의 그래프가 정의돼 있다.

| 빌더 | 상태 | 용도 |
|---|---|---|
| `build_ooda_graph()` | `OodaState` | Sense → Decide → Act 기본 루프 |
| `build_hitl_graph()` | `OodaState` | `_gate` 노드로 승인 개입 |
| **`build_capability_graph()`** | `CapabilityState` | **실제 `/tick` 기본 드라이버**. `_capability_gate` + `ExecutionClaim` |

`GraphRunDriver`가 실행 주체이고 `build_capability_driver()`가 조립한다.

체크포인트에 상태를 넣기 전 `_checkpoint_safe_signals` / `_checkpoint_fact` / `_checkpoint_observation`이 **직렬화 안전 형태로 정규화**한다 — 임의 객체가 durable 저장소에 들어가지 않는다.

### 5.3 HITL (Human-in-the-Loop)

LangGraph `interrupt()`로 그래프를 멈추고, **PostgresSaver 체크포인트**에 상태를 저장한다. 승인은 다음 tick에서, 심지어 **다른 인스턴스에서도** resume할 수 있다 (크로스-tick·크로스-인스턴스 durable resume).

`WAITING_APPROVAL` → `mark_resuming` → 새 인스턴스가 durable checkpoint에서 재개.

### 5.4 Outbox — 외부 부작용의 유일한 통로

```
그래프 Act ──> outbox INSERT (트랜잭션 내)
                   │
                   ├─ AggregateDispatchAuthorizer  (인가)
                   ├─ AuthorizedDispatcher          (승인 연결 확인)
                   └─ HttpOutboxDispatcher          (실제 발송)
```

`aggregate_saga.py`가 다단계 외부 행동을 사가로 관리하며 `AggregateSagaConflict`로 경합을 감지한다. 재시도 가능/불가 오류를 `AggregateRetryableDispatchError` / `AggregatePermanentDispatchError`로 분리한다.

**승인되지 않은 행동은 outbox에 들어가도 dispatch되지 않는다.** 승인-아웃박스-resume이 원자 계약으로 묶이기 전까지, 실제 실행 승인은 제품 표면에서 fail-closed다.

---

## 6. 데이터 평면

### 6.1 State Plane — Postgres + RLS

**마이그레이션 71개** (`persistence/migrations/`, `0001_init` ~ `0071_okf_ingest_purge`). 번호는 단조 증가하며 되돌리지 않는다.

> Knowledge Plane은 **별도 계보**를 갖는다 — `persistence/kp_migrations/`(2개: `0001_okf` · `0002_okf_rls`). 두 DB가 물리적으로 분리돼 있으므로 마이그레이션도 섞이지 않는다.

**테넌트 격리는 이중 방어**다.

1. **RLS (PostgreSQL Row Level Security)** — `current_setting('app.tenant_id', true)`로 행 수준 강제
2. **명시적 predicate** — 애플리케이션 쿼리에도 tenant 조건을 명시

```python
# src/infrastructure/persistence/tenant_scope.py
conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (claims,))
```

세 번째 인자 `true` = **트랜잭션 로컬**. 커넥션 풀에서 스코프가 새지 않는다.

> **fail-closed 설계**: GUC 미설정 시 `current_setting(..., true)`가 `NULL`을 반환하고 RLS가 **0행**을 준다. 설정을 깜빡하면 "전부 보임"이 아니라 "아무것도 안 보임"이 된다.

주요 마이그레이션 이정표:
`0002_rls`(RLS 기반) · `0003_durable`(지속성) · `0016_runtime_approval_outbox_atomicity`(승인-아웃박스 원자성) · `0025_agent_runtime_identity` · `0026_model_budget_ledger` · `0027_graph_run_snapshot_immutability` · `0028_checkpoint_rls` · `0040_sandbox_exactly_once` · `0048_runtime_executable_digest` · `0057_approved_action_saga` · `0064_delegation_policy_versions` · `0065_aggregate_effect_kill_switch`

### 6.2 Knowledge Plane — 별도 DB (`kp-db`)

State Plane과 **물리적으로 분리된 Postgres 16** 인스턴스다.

| 구성 | 내용 |
|---|---|
| 확장 | **Apache AGE**(그래프) + **pgvector**(임베딩) |
| 어댑터 | `okf/age_adapter.py` — Cypher lock-in 가드 포함 |
| 인입 | `raganything_ingest.py` → `ingest_queue.py` → `ingest_processor.py` |
| 비전 | `vision_gateway.py` + **`image_sanitizer.py`** (Pillow 기반 EXIF 제거·이미지 폭탄 방어) |
| 암호화 | `at_rest.py` — pgcrypto 기반 저장 시 암호화 |
| 코퍼스 | `law_corpus.py` `law_concept.py` — 법령 조문 |
| 격리 | `kp_app` 롤이 **`NOBYPASSRLS`** — 어댑터를 우회한 직접 쿼리로도 RLS를 뚫을 수 없음이 테스트로 실증됨 |

**판정 경계**: RAG는 **근거·소싱**이지 판정이 아니다. 최종 판정은 항상 결정론적 룰엔진이 한다.

---

## 7. ModelGateway

모든 LLM 호출은 `src/infrastructure/model/gateway.py` 한 곳을 통과한다.

| 모듈 | 역할 |
|---|---|
| `deepseek_provider.py` | **텍스트 기본** — ChatDeepSeek (`deepseek-v4-flash`) |
| `openai_provider.py` | **OKF 임베딩·비전 전용** — `text-embedding-3-small` / **1536차원 고정** |
| `routing_gateway.py` | 용도·데이터등급 기반 라우팅 |
| `budget_ledger.py` | **durable 예산 원장** — DB 지속. 프로세스 재시작이 예산을 리셋하지 않음 |
| `resilient_provider.py` | 재시도·폴백 |
| `replay_gateway.py` | 결정론적 리플레이 (테스트·감사) |
| `audit_sink.py` | 호출 감사 기록 |

**데이터 등급 강제**: capability의 `default_data_class`(`internal`/`confidential`)가 어떤 모델에 무엇을 보낼 수 있는지를 제한한다. 등급 하향(downgrade) 시도는 `test/security/test_safe_model_data.py`·`test_model_gateway_privacy.py`가 막는다.

임베딩 모델·차원은 **composition root에서 하드 강제**된다 — `text-embedding-3-small`/1536이 아니면 기동 시 거부한다(pgvector 스키마와 결속돼 있어 불일치가 조용한 오염을 만들 수 없다).

**국외 이전 주의**: OpenAI 임베딩은 국외 전송이다. 실매장 PII 인입 전에 ⓐ in-VPC 전환 또는 ⓑ 국외이전 동의 게이트가 선행돼야 한다.

---

## 8. API 표면

`src/infrastructure/api/main.py`가 앱 팩토리다. 라우터 **18개** 등록.

### 8.1 앱 직속 엔드포인트

| 메서드 | 경로 | 용도 |
|---|---|---|
| GET | `/healthz` | 생존 확인 |
| GET | `/readyz` | 준비 확인 (의존성 프로브) |
| **POST** | **`/tick`** | **자율 루프 구동** — Cloud Scheduler OIDC 검증 + shared secret |
| POST | `/v1/actions` | 행동 제안 |
| GET | `/v1/stores` | 매장 목록 |
| GET | `/v1/approvals` | 승인 대기 목록 |
| POST | `/v1/approvals/{approval_id}/decision` | 승인 결정 |

### 8.2 라우터 (prefix 보유분)

`/v1/agent-memory` · `/v1/agent-runs` · `/v1/automations` · `/v1/control` · `/v1/deep-agent-jobs` · `/v1/evals` · `/v1/growth`

그 외 라우터 모듈: `manager` `dashboard` `operations` `schedules` `incidents` `customer_cases` `finance` `grants` `operation_sessions` `pos_webhooks` `product_approvals` `feature_flags` `internal_operations` `soft_memory` `control_plane` `eval_promotion` `automation` `authz` `auth`.

**인증**: Supabase JWT를 **JWKS 비대칭 검증**(ES256/RS256)한다. 알고리즘 allowlist + `aud`/`iss` 검증 포함.
**타입 동기화**: `scripts/tools/generate_openapi_types.py`가 OpenAPI → TS 타입을 생성하고, `test_openapi_types_generation.py`가 drift를 pytest에서 차단한다.

---

## 9. 프론트엔드

### 9.1 웹 (`web/`, 106 파일) (2026-09 시점 값, 현재와 다름)

> **2026-10-08 PLAN_70 개정.** 위 제목의 106 파일은 작성 시점의 값이며, 어떤 기준으로 센 값인지는 재현하지 못했습니다. 2026-10-08 측정에서 `web/`은 `git ls-files -- web` 기준으로 약 720개 파일이고, 그중 `.ts`와 `.tsx`가 약 700개입니다. 현재 값은 `git ls-files -- web | wc -l`로 측정합니다. 9.2의 `mobile/`은 `archive/mobile/`로 옮겨 동결했고, 2026-10-08 측정에서 추적 파일이 31개입니다(`git ls-files -- archive/mobile | wc -l`).

Next.js App Router. `app/[surface]` 동적 라우트가 표면들을 다룬다.

주요 컴포넌트: `ManagerBriefingSurface` `ManagerCaseDetailSurface` `IncidentOwnerSurface` `DelegationPolicySurface` `LaborCorrectionSection` `LiveFeatureSurface` `SurfaceClient` `AppNav`.

> **2026-10-07 PLAN_70 개정.** 위 목록에서 `IncidentOwnerSurface` 와 `SurfaceClient` 는 PLAN_70 Phase 2 GS에서 삭제했고, `AppNav` 는 파일이 이미 없다. `app/[surface]` 가 다루는 표면은 `web/lib/surfaces.ts` 의 8개 키(라이브 화면 6장 `labor`·`monitoring`·`forecast`·`franchise`·`social`·`location` 과 브리핑 `owner`·`hq`)이고, 키별 렌더러 선택은 `web/lib/surface-render.ts` 가 맡는다. 원문 문장은 당시 기록으로 남긴다.

`app/api/`가 **BFF 계층**이다. 신형 `manager-*` BFF는 타임아웃(504)·연결실패(502)·상태 화이트리스트·크기 제한을 갖춘다.

### 9.2 모바일 (`mobile/`, 20 파일) (2026-09 시점 값, 현재와 다름)

Expo 57 + expo-router. 직원용 — 매직링크 인증, `expo-secure-store`로 토큰 보관. clock-in/out·업무·동의 표면.

---

## 10. 테스트 아키텍처

**2,601 테스트 수집** (수집 에러 0). 활성 `awaiting_impl` RED 스텁 **0개**.

| 디렉터리 | 파일 수 | 강제하는 것 |
|---|---|---|
| `unit/` | 231 | 도메인 불변식·판정 로직 |
| `integration/` | 141 | RLS·체크포인터·아웃박스·OKF (실 PG 필요) |
| **`security/`** | **70** | **침투·회귀** |
| `harness/` | 9 | **self-check** — 미러 parity·clean-arch AST 가드·계약 sentinel |
| `e2e/` | 9 | capability 전체 루프 (Python. Playwright 아님) |
| `readiness/` | 8 | 출시 게이트 (SPEC §18) |
| `evals/` | 8 | 평가 스위트 |

### 10.1 마커

```
awaiting_impl(plan)  RED 스텁 — GREEN 전까지 자동 skip
security             침투/회귀
integration          인프라 통합
e2e_loop             capability 운영 루프 (Sense→Orient→Decide→Act→Learn)
readiness            출시 게이트
cheap_grader / llm_judge / capability / regression   EDD×Loop 평가 게이트
```

> ⚠️ **`pytest` 전체 통과 ≠ 완료.** `awaiting_impl`은 자동 skip되므로 잔여 RED는 `pytest -m awaiting_impl --collect-only`로 별도 확인한다.

### 10.2 보안 테스트 분류 (70개 실측)

강제 대상이 명확하다:

- **테넌트 격리**: `cross_tenant` `jwt_rls` `okf_kp_rls` `checkpoint_tenant_isolation` `rls_global_row_readonly` `isolation_surfaces`
- **자동 제출 금지**: `no_auto_submit` `capability_graph_no_auto_submit` `labor_no_autosubmit` `labor_eligibility_no_verdict_submit` `campaign_direct_dispatch_forbidden`
- **권한 상승**: `privilege_escalation` `rbac_matrix` `manager_case_control_authority`
- **인젝션**: `prompt_injection` `okf_cypher_injection` `okf_cypher_static_guard` `okf_search_injection` `kakao_template_injection`
- **프라이버시**: `pii_policy` `trace_redaction` `notify_secret_redaction` `model_gateway_privacy` `consent_and_purpose` `staff_consent`
- **업로드**: `upload_magic_bytes` `upload_path_traversal` `vision_image_sanitization`
- **경계**: `trust_boundary` `egress_allowlist` `notify_channel_allowlist` `mcp_sandbox_production_boundary` `unknown_capability_fail_closed` `deploy_surface`

### 10.3 계층 분담

| 하네스 | 대상 |
|---|---|
| `e2e/` (Playwright, TS) | **웹 UI 표면** |
| `test/` (pytest, Python) | **커널 불변식 + capability 루프** |

계획 문서에서 말하는 "E2E"는 `test/e2e/`의 Python 전체 루프 테스트를 뜻한다. Playwright가 아니다.

---

## 11. 배포

### 11.1 컨테이너 (`deploy/api/Dockerfile`)

**멀티스테이지 + 공급망 하드닝**:

```
builder:  python:3.12.13-slim-trixie@sha256:423ed6...   ← SHA digest 고정
          + uv 0.10.0@sha256:78a7ff...                  ← SHA digest 고정
          uv sync --frozen --no-dev

runtime:  cgr.dev/chainguard/wolfi-base@sha256:02dab7... ← SHA digest 고정
```

**Debian 런타임을 쓰지 않는 이유**가 주석에 명시돼 있다 — 미수정 HIGH/CRITICAL OS CVE가 남아 있어, 빌드 툴체인은 폐기되는 builder에 두고 런타임은 최소 Wolfi 이미지에 고정 CPython만 넣는다.

**이미지 포함물**: `src/` + 스크립트 5종 + `docs/release/lab01`(검수 증거) + `pyproject.toml`/`uv.lock`.
기동 시 **이미지 바이트에서 executable digest를 재계산**한다 — env 주장(claim)을 신뢰하지 않는다.

non-root 실행. 시크릿 비-bake.

### 11.2 로컬 (`deploy/local/compose.yaml`)

4개 서비스: `api` · `storeos-migrate` · `storeos-db` · **`kp-db`**(PG16+AGE+pgvector).
사람 콘솔 설정 없이 로컬 개발이 가능하다.

### 11.3 프로덕션 (계획: Cloud Run + Cloud Scheduler)

- compute는 **stateless**. durability는 전부 데이터층
- Cloud Scheduler → `POST /tick` (Google 서명 OIDC 검증 + shared secret)
- `bootstrap-production.sh` · `restore-production-snapshot.sh`(롤백)
- **상태**: 코드 경로 구현 완료. 실제 rollout은 GCP WIF·Secret Manager·protected environment 입력과 사인오프 대기

---

## 12. CI 게이트

워크플로 6종: `backend-tests.yml` · `backend-deploy.yml` · `e2e.yml` · `live-adapter-checks.yml` · `discord-notify.yml` · `todo-digest.yml`

### `backend-tests.yml` 게이트 순서 (실측)

```
1. kp-db 이미지 빌드 (PG16+AGE+pgvector, GHA 캐시) + 기동
2. uv sync --frozen --group dev
3. pnpm install --frozen-lockfile     ← 비-mock BFF↔FastAPI/PG 게이트용
4. uv lock --check                    ← 락 무결성
5. ruff check .
6. ruff format --check src test scripts
7. mypy src
8. pytest --cov=src --cov-report=term       ← 전체 (커버리지 정보성)
9. pytest -m security                       ← 실 PG RLS 포함
10. pytest -m readiness --junitxml=...
11. fresh technical readiness manifest gate
```

실패는 자문 신호이며 머지를 막지 못한다(`CONTRIBUTING.md` §5). `backend-deploy.yml`은 수동 게이트 + environment 보호 + 이미지 digest 고정 + Trivy 스캔 + 롤백 스냅샷을 갖춘다.

---

## 13. 보안 불변식 (코드/테스트가 강제)

| 불변식 | 강제 지점 |
|---|---|
| 테넌트 간 데이터 격리 | RLS GUC + 명시 predicate + `pytest -m security` |
| 에이전트 자동 제출 금지 | outbox 인가 체인 + `no_auto_submit` 계열 5종 |
| T0(룰엔진·결제·RBAC) 에이전트 변경 불가 | `MutabilityTier` + 도메인 서비스 |
| 데이터 등급 하향 금지 | ModelGateway 라우팅 + `safe_model_data` |
| Cypher/SQL 인젝션 | 파라미터화 + `okf_cypher_static_guard` |
| KP 어댑터 우회 불가 | `kp_app` 롤 `NOBYPASSRLS` |
| 이미지 기반 공격 | `PillowImageSanitizer` (EXIF·bomb) |
| 알 수 없는 capability | fail-closed |
| 시크릿 | env 전용. 추적 파일 내 하드코딩 0건 |
| 테스트 표면(`/api/test/*`) | prod 비활성 |

**설계 원칙**: 이 저장소에서 실제로 지켜진 규칙은 **전부 테스트/CI가 강제하는 것들**이었다. 문서에만 적힌 규칙은 드리프트했다.

---

## 14. 현재 구현 상태와 한계

> 상태의 **정본은 `docs/plans/PLAN_00_index.md §1.1 Active Plan Registry`** 다. 아래는 요약이며 라이브 수치를 여기 박지 않는다.

### 구현된 것

- Clean Architecture 4계층 + AST 가드 (위반 0)
- LangGraph active runtime — `/tick` 실배선, durable HITL, 정책 게이트, 예산, 실 툴
- bounded LangChain inner loop · soft memory(propose-only) · MON-03 async Deep Agents · reviewed MCP · approved-outbox remote sandbox
- 12 capability 카탈로그, 71+2 마이그레이션, 2,601 테스트
- 웹·모바일 수직 슬라이스, Playwright critical flow
- Docker 이미지 + CI 배포 워크플로 (코드 경로)

### 남은 것 (게이트별)

| 게이트 | 내용 |
|---|---|
| **사람 검수** | LAB-01 노무 정확도·자격 노출 — 독립 노무 전문가 **Ed25519 서명** 필요. 코딩 에이전트가 대신할 수 없음 |
| **사람 검토** | PLAN_43 incident의 reviewed runbook·forbidden-action 안전 검토 |
| **외부 자원** | GCP WIF·Secret Manager·protected `production` environment·실 tenant baseline |
| **벤더 심사** | 카카오 알림톡 채널·템플릿 심사, POS 실배선 |
| **운영 설정** | LangSmith project·OTLP collector 실 sink |
| **법무** | 세무(MON-01)는 Phase 2 착수 전 확인 필요 |

### 알려진 구조 부채

`docs/audits/REPO_DIAGNOSIS_20260718.md`가 정본이다. 요약하면 — `infrastructure/api` 거대 모듈(최대 3,312줄)에 인가 SQL·오류 매핑이 중복되어 이미 실제 발산을 일으켰고, 잔여 추출 작업은 `WORKLIST_api_domain_extraction.md`가 추적한다.

---

## 15. 개발자 진입 경로

```
1. AGENTS.md              ← 세션마다 자동 주입. 라우팅
2. docs/HARNESS_PROTOCOL.md  ← 작업 규약(TDD·게이트·종속규칙)
3. PLAN_00_index.md §1.1     ← 지금 무엇이 막혀 있는가 (정본)
4. PLAN_25 ▶ 다음 실행 작업   ← 지금 무엇을 할 것인가
5. 해당 PLAN_NN Phase        ← RED 테스트 경로 → GREEN 구현 파일
```

**자가검증** (완료 선언 전 필수):

```bash
ruff check src test
ruff format --check src test scripts
mypy src
pytest -m "not awaiting_impl"
pytest -m security
```

**환경**: `uv sync --frozen --group dev` (백엔드) · `pnpm install` (웹) · `docker compose -f deploy/local/compose.yaml up` (DB 2종)
