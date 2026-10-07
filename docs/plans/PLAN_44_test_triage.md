# PLAN_44 Phase 1 — 테스트 3분류표 (인수 시험 동결)

**Status**: ✅ Phase 1 완결 — 분류(1.1 rev2) · 경계 재작성(1.2) 완료
**Created**: 2026-08-14 · **Revised**: 2026-08-14 (rev2 — 전면 재분류)
**Owner**: `PLAN_44_agent_layer_removal.md` Phase 1

> **목적**: 에이전트 층 삭제 후에도 살아남아야 할 **불변식 센서**를 삭제 전에 식별하고,
> 구체 어댑터가 아니라 **포트/HTTP 경계** 기준으로 재작성한다.

---

## ⚠️ rev2 정정 — 초판 분류가 틀렸다

| | 초판 (파일명·마커 기준) | **rev2 (테스트명·단언 실측)** |
|---|---|---|
| A. 불변식 센서 | 62 | **~210** |
| B. 구현 테스트 | 63 | **~9** |
| C. 보류 | 94 | 0 |

**왜 틀렸나**: 초판은 파일 경로와 pytest 마커로 1차 분류했다. 실제 테스트 함수명과 단언을 열어보니
거의 전부가 *구현 동작*이 아니라 **계약 단언**이었다.

**근본 이유**: 이 레포는 SPEC §5.1이 *"권한 강제·격리·자율성 게이트는 프롬프트가 아니라 `test/`가
강제한다"*고 설계했다. 따라서 `test/unit/agents/`·`test/unit/memory/`에 있는 것조차
"inner agent가 어떻게 도나"가 아니라 **"inner agent가 무엇을 못 하나"**를 검증한다.
`unit/`에 있다고 구현 테스트가 아니다.

**전략적 함의**: 도너가 통과해야 할 인수 시험이 **도너 자체 스위트(61파일/6,778 LOC)보다 크다.**
그리고 도너에는 RLS·outbox·approval-linked 멱등이 아예 없다(grep 0건).

---

## 판정 규칙

| 분류 | 정의 |
|---|---|
| **A. 불변식 센서** | 제품 안전 계약을 검증. 삭제될 컴포넌트를 *통해* 존치될 컴포넌트를 검증하는 것 포함 |
| **B. 구현 테스트** | 계약이 아니라 메커니즘·구조. 구현과 함께 삭제 |

---

## A. 불변식군별 정리 (재작성 단위)

> Phase 1.2는 **파일 단위가 아니라 불변식군 단위**로 재작성한다. 그래야 도너 대조가 가능하다.

### A1. 테넌시·격리

| 단언 | 위치 | 도너 대응 |
|---|---|---|
| checkpoint가 테넌트를 넘지 않음 (9건) | `security/test_checkpoint_tenant_isolation.py` | ❌ 없음 |
| `thread_id` 테넌트 prefix가 동일 run_id를 격리 | `integration/test_graph_driver.py` | ❌ |
| soft memory RLS | `security/test_soft_memory_rls.py` | ❌ (네임스페이스 격리로 대체?) |
| **app_role의 replay 테이블 직접 권한 0** · owner digest 미열람 | `integration/test_inner_model_replay_pg.py` (2) | ❌ |
| security-definer claim이 cross-tenant worker scope 거부 | `integration/test_inner_model_replay_pg.py` | ❌ |
| deep agent job의 테넌트 격리 | `integration/test_deep_agent_jobs_pg.py` (3) | ❌ |
| `call_uses_scope_tenant_id` · checkpoint run_id 격리 | `integration/test_graph_driver.py` (2) | ❌ |

### A2. 신원·권위 (authority)

| 단언 | 위치 |
|---|---|
| sensor capability가 frozen runtime과 일치해야 함 | `test_capability_graph.py` |
| requester/tool id가 승인 단계까지 안정적으로 전달 | `test_capability_graph.py` |
| claim(lease_owner·run_version)이 resolver까지 도달 + call_id 유일 | `test_capability_graph.py` |
| **자식 subagent에 권한 없음** · depth/authority 확장 거부 | `unit/agents/test_mon03_deep_agent.py` (2) |
| unfrozen/unsafe context 거부 | `unit/agents/test_mon03_deep_agent.py` |
| 부모 부재 시 자식 model/tool 이전에 중단 | `unit/agents/test_mon03_deep_agent.py` |
| model egress 전 identity mismatch 거부 | `unit/agents/test_inner_agent.py` |

### A3. 승인·HITL

| 단언 | 위치 |
|---|---|
| **승인 전 자동제출 없음** · reject 시 부작용 0 (3건) | `security/test_capability_graph_no_auto_submit.py` |
| interrupt 계열은 승인 필요, 부작용 0 | `unit/application/test_capability_tick.py` |
| write park → resume yes → **정확히 1회** act | `test_capability_graph.py` |
| resume no → act 없이 rejected 종료 | `test_capability_graph.py` |
| resume nonce exactly-once (4건) | `test_capability_graph.py` |
| 승인 없이 재호출 안 함 · resume decision 해석 | `integration/test_graph_driver.py` (2) |
| 승인 후 commit enqueue가 승인을 요구 | `unit/application/test_capability_tick.py` |
| durable HITL 크로스-인스턴스/크로스-tick resume | `test_default_graph_driver_hitl.py`·`test_tick_durable_hitl.py` |

### A4. 도구 정책 (ToolPolicyGateway 경계)

| 단언 | 위치 |
|---|---|
| **그래프가 outbox 범주를 직접 실행하지 않음** ⭐ | `unit/runtime/test_graph_tool_execution_boundary.py` |
| sensor가 tool category를 server binding에 밀반입 못 함 | `unit/application/test_capability_tick.py` |
| **model이 typed decision으로 미지 도구 밀반입 못 함** | `unit/application/test_capability_tick.py` |
| tool tier는 sensor signal이 아니라 policy에서 나옴 | `unit/application/test_capability_tick.py` |
| data class hint가 capability 기본값을 낮추지 못함 | `unit/application/test_capability_tick.py` |
| non-read/R2 도구를 handler 이전에 거부 | `unit/agents/test_inner_agent.py` |
| bounded loop이 R2 후보를 선택하지 않음 | `unit/agents/test_inner_agent.py` |
| 도구명·주입순서 frozen · 직접호출 fail-closed | `unit/agents/test_inner_agent_tools.py` (2) |
| **preview↔execution 사이 policy drift가 act를 차단** | `test_capability_graph.py` (2) |
| 모델/read 도구가 Store OS 게이트웨이를 경유 | `unit/agents/test_inner_agent.py` |

### A5. 예산 (budget)

| 단언 | 위치 |
|---|---|
| budget 소진 시 authorize 차단 (2건) | `unit/application/test_capability_tick.py` |
| token budget None → fail-closed | `unit/application/test_capability_tick.py` |
| durable cost evidence 없는 model turn은 fail-closed | `test_capability_graph.py` |
| cost evidence 위조 없이 완료 | `test_capability_graph.py` |
| budget 소진 시 act 도달 안 함 | `test_capability_graph.py` |
| max_turns/step/token/wall-clock 종료사유 기록 (7건) | `unit/kernel/test_run_budgets.py` |
| replay binding이 정확한 token budget을 덮음 | `unit/agents/test_inner_agent.py` |
| **policy·budget drift 시 replay 거부** | `unit/model/test_replay_gateway.py` |
| 자식 재점유 시 fresh reservation namespace | `unit/agents/test_mon03_deep_agent.py` |

### A6. PII·살균 (privacy)

| 단언 | 위치 |
|---|---|
| **PII 결과는 replay 저장소에 절대 저장 안 됨** | `unit/agents/test_inner_model_replay.py` |
| 일반 인명 필드도 저장 안 됨 | `unit/agents/test_inner_model_replay.py` |
| bearer token 미영속 | `integration/test_inner_model_replay_pg.py` |
| 민감 fact를 digest에서 재수화하지 않음 | `test_capability_graph.py` |
| node 예외가 checkpoint write 전 살균 | `test_capability_graph.py` |
| version unavailable 살균 + terminal 분류 유지 | `test_capability_graph.py` |
| pending task error trace가 살균된 ref만 사용 | `integration/test_graph_driver.py` |
| identity label은 PII로 격리 · 조직명은 격리 안 함 | `unit/memory/test_soft_memory.py` (2) |
| 원문 미보관 격리 | `unit/memory/test_soft_memory.py` |
| confidential capability = non-transferable + 실 gateway redaction | `unit/application/test_capability_tick.py` (2) |
| sanitized projection만 소비 (provenance 포함) | `unit/agents/test_inner_agent.py` |
| model request는 안전·결정론 projection만 포함 | `unit/application/test_capability_tick.py` |

### A7. 메모리 propose-only

| 단언 | 위치 |
|---|---|
| **훅이 절대 승격하지 않음 (fail-safe)** | `unit/memory/test_soft_memory_proposal_hook.py` |
| allowlist/quota/audit 실패 시 후보 0건 영속 (3건) | `unit/memory/test_soft_memory_proposal_hook.py` |
| 동일 3종을 tick 경로에서도 강제 (3건) | `unit/application/test_capability_tick.py` |
| 모델 메모리 명령이 도구 권한이 되지 않음 | `unit/application/test_capability_tick.py` |
| 메모리는 비권위 컨텍스트로 분리 | `unit/application/test_capability_tick.py`·`unit/memory/test_soft_memory_hook.py` |
| 동의된 좁은 선호만 수용 · 바운드 형태 | `unit/memory/test_soft_memory.py` (3) |
| write 도구 실행 없이 후보만 포착 | `unit/agents/test_inner_agent.py` |

### A8. 멱등·exactly-once

| 단언 | 위치 |
|---|---|
| transient retry가 terminal result 1건만 기록 | `test_capability_graph.py` |
| retry 소진이 non-retryable 실패 감사 1건 | `test_capability_graph.py` |
| stage retry가 durable approval 1건만 | `test_capability_graph.py` |
| 결정적 실패는 재시도 안 함 | `test_capability_graph.py` |
| transport 실패 후 논리 모델콜 재진입 안 함 | `test_capability_graph.py` |
| dossier enqueue retry가 논리 child job 1개 재사용 | `test_capability_graph.py` |
| child 실패가 정확히 1회 rollup | `test_capability_graph.py` |
| enqueue 시 executor 미호출 + dispatch 정확히 1회 | `test_capability_graph.py` |
| 동시 claim에서 provider owner 정확히 1명 (2건) | `test_inner_model_replay*.py` |
| stale worker가 claim 변경 후 완료 못 함 | `integration/test_inner_model_replay_pg.py` |
| outer checkpoint retry가 gateway 재진입 없이 정확 재생 | `unit/model/test_replay_gateway.py` |
| 후보 중복 제거 | `unit/memory/test_soft_memory_proposal_hook.py` |

### A9. Fail-closed

| 단언 | 위치 |
|---|---|
| **EXECUTE_SYNC은 executor 필수** (app-3) | `unit/application/test_capability_tick.py` |
| unmapped capability는 model call 이전에 fail-closed | `unit/application/test_capability_tick.py` |
| typed decision 누락 시 tool policy 이전에 fail-closed | `unit/application/test_capability_tick.py` |
| status resolver 없는 async job ref는 fail-closed | `test_capability_graph.py` |
| 재수화된 fact 내용 drift 시 fail-closed | `test_capability_graph.py` |
| checkpoint 실패는 같은 tick 내 terminal | `integration/test_graph_driver.py` (2) |
| 구 graph version paused 상태 거부 | `integration/test_graph_driver.py` |
| pending error를 waiting으로 오분류하지 않음 (2건) | `integration/test_graph_driver.py` |
| 비용증거 불일치는 완료 처리 안 함 | `unit/agents/test_inner_model_replay.py` |
| pending outer claim은 provider/budget 호출 없이 fail-closed | `unit/model/test_replay_gateway.py` |
| deny가 executor를 단락 | `unit/application/test_capability_tick.py` |
| outbox enqueue를 실행 성공으로 기록하지 않음 (2건) | `unit/application/test_capability_tick.py` |

### A10. 관측성·전체 루프

| 단언 | 위치 |
|---|---|
| read 경로가 순서 있는 runtime trace 방출 | `test_capability_graph.py` |
| 모든 실제 model request가 identity로 해소 | `test_capability_graph.py` |
| `e2e_loop` 전체 루프 계약 (4건) | `e2e/test_tick_capability_loop.py` |
| `RunContext`/`PolicySnapshot`이 checkpoint payload에 없음 (6건) | `integration/test_checkpoint_state_json_safe.py` |
| tick→승인→outbox 실경로 (3건) | `integration/test_tick_capability_pg.py` |
| 동시성 안전·커넥션 격리 (2건) | `integration/test_tick_concurrency.py` |
| 크래시 창 복구 | `integration/test_tick_crash_window.py` |
| golden/shadow 격리 (2건) | `integration/test_golden_shadow_runtime_pg.py` |
| 스케줄 승인 경계 (6건) | `integration/test_schedule_api_pg.py` |
| readiness 마커 메모리 계약 (4건) | `integration/test_soft_memory_pg.py` |

---

## B. 구현 테스트 — 함께 삭제 (~9)

| 단언 | 위치 | 사유 |
|---|---|---|
| OODA 완주 · tick 콜러블 시그니처 | `integration/test_graph_driver.py` (2) | 그래프 조립 |
| 포트가 집계 typed result 반환 | `unit/agents/test_inner_agent.py` | 포트 형태 |
| replay가 provider 재호출 없이 재생 · binding 필드 커버 | `unit/agents/test_inner_agent.py` (2) | replay 메커니즘 |
| soft memory 패키지 import 순환 없음 | `unit/memory/test_soft_memory_imports.py` | 구조 |
| read capability가 interrupt 없이 완료 | `test_capability_graph.py` | 게이트 정확도(A 경계) |
| thread_id 파생 | `integration/test_graph_driver.py` | 격리 기초(A 경계) |
| 주입 sensor가 기본값 override | `unit/application/test_capability_tick.py` | 배선 |

---

## 특수: 소스텍스트 센서 3종

파일 내용을 문자열로 읽어 단언하므로 **대상 파일 삭제 시 반드시 깨진다.** 재작성 대상.

| 센서 | 읽는 대상 |
|---|---|
| `test/harness/test_deepagents_runtime_claims.py` | `graph_driver.py` (`"dossier_dispatcher.enqueue"`·`"async_job_resolver"`) |
| `test/harness/test_interrupt_node_no_sideeffect.py` | `graph_driver.py` |
| `security/test_delegation_policy_soft_memory_boundary.py` | 소스 스캔 (`pathlib`만 import) |

---

## 로컬 DB 기동 (2026-08-14 확보)

> **정정**: 초판의 "레포에 `docker-compose.yml` 없음"은 **틀렸다**. `deploy/local/compose.yaml`에 있다.

```bash
docker compose -f deploy/local/compose.yaml up -d storeos-db kp-db
```

| 서비스 | 이미지 | 호스트 포트 | DSN |
|---|---|---|---|
| `storeos-db` | postgres:16 | **5433** | `postgresql://postgres:postgres@127.0.0.1:5433/storeos` |
| `storeos-kp-db` | `storeos/kp-db:pg16-age-pgvector` | 5432 | `postgresql://kp:kp@127.0.0.1:5432/kp` |

`api`·`storeos-migrate`는 이미지 빌드가 필요하므로 테스트 목적에는 띄우지 않는다
(conftest가 마이그레이션을 직접 적용 — compose 주석 L52). 기존 볼륨에 151개 테이블 존재 확인.

> ⚠️ **포트 충돌**: 도너 레포(`Desktop\내가게 매니저\docker-compose.yml`, project `store-os`)의
> `store-os-postgres-1`(postgres:17)도 **호스트 5433**을 쓴다. 동시에 띄우면 이 레포 테스트가
> 도너 스키마에 붙는다. 이식 작업 중 특히 위험.

---

## 1.2 진행 — 경계 재작성

### ✅ A1-1 `security/test_checkpoint_tenant_isolation.py` (2026-08-14)

**실측 결과 9건 중 7건은 이미 경계 기반이었다** — `checkpointer`(존치)와 `pg_admin`만 쓰고
`graph_driver`를 참조하지 않는다. 재작성 대상은 **2건**뿐이었다.

| 테스트 | 종전 | 재작성 |
|---|---|---|
| `test_app_checkpoint_connection_is_tenant_bound` | `build_ooda_graph` + `GraphRunDriver.drive()` | `saver.put()` / `saver.get_tuple()` |
| `test_missing_or_malformed_thread_fails_closed_for_app_role` | 동일 | 동일 |

그래프는 **checkpoint write를 유발하는 수단**일 뿐이고, 지키는 불변식은 *tenant-bound 커넥션의
RLS 격리*다. 존치 컴포넌트의 공개 API(`PostgresSaver.put`/`get_tuple`)로 바꾸니 단언이 그대로 살았다.

- 결과: 9/9 GREEN · `-m security` **356 passed 유지**(기준선 불변)
- `graph_driver` import 제거 → 이 파일은 Phase 3 삭제와 무관해졌다

### 🔬 뮤테이션 검증 — 센서가 실제로 감지하는가

재작성한 센서가 **통과하지만 감지 못 하는 무효 센서**가 아님을 실증했다.

> **함정**: 단순히 `ALTER TABLE checkpoints DISABLE ROW LEVEL SECURITY` 후 파일을 돌리면
> **여전히 통과한다.** 이유가 둘이다 —
> ① 파일 앞쪽 `test_post_setup_installer_is_idempotent_and_forces_rls`가 `install_checkpoint_rls`를 호출해 복구한다.
> ② 각 테스트의 `_setup_checkpoint_schema()`가 `build_graph_checkpointer(run_setup=True)`를 부르는데,
> [`checkpointer.py:203-204`](../../src/infrastructure/runtime/checkpointer.py)가 `saver.setup()` 직후
> **`install_checkpoint_rls(conn)`을 실행**한다(자가치유).
>
> **올바른 뮤테이션은 setup *이후*에 주입해야 한다.**

주입 후 결과: `saver_a.get_tuple(thread_b)`가 **non-None** 반환 → 테넌트 A가 B의 checkpoint를 읽음.
테스트는 `is None`을 단언하므로 **실패한다**. 센서 유효 확인. 검증 후 `install_checkpoint_rls`로 복구.

> **이후 모든 A군 재작성에 이 절차를 적용한다**: 재작성 → GREEN → **뮤테이션으로 감지 실증** → 확정.
> 이 단계를 빼면 "센서를 옮겼다"가 아니라 "센서를 죽였다"가 될 수 있다.

### ✅ A1 잔여 판정 완료 (2026-08-14) — 성격이 셋으로 갈린다

A1 잔여를 본문 기준으로 훑은 결과, **"재작성"은 소수고 대부분이 "기능 존폐 판정"**이었다.

#### (i) 경계 재작성 — 불변식이 존치 컴포넌트에 있고 삭제분은 수단일 뿐

| 대상 | 상태 |
|---|---|
| `test_checkpoint_tenant_isolation.py` 2건 | ✅ 완료 |

#### (ii) 이미 경계 기반 — 무작업

| 대상 | 비고 |
|---|---|
| `test_checkpoint_tenant_isolation.py` 7건 | ✅ 확인 완료 — `checkpointer`(존치)와 `pg_admin`만 사용 |

> **교훈 1**: 본문이 깨끗해도 **모듈 레벨 import가 삭제되면 파일 전체가 수집 실패**한다.
> "무작업"으로 분류하려면 본문과 import를 **둘 다** 봐야 한다.
>
> **교훈 2**: 본문 무결합이라도 **검증 대상 테이블이 삭제 기능 소유면 (ii)가 아니라 (iii)**다.
> `test_inner_model_replay_pg.py`의 2건은 본문이 깨끗하지만 `inner_model_results`(`0047`)를
> 검증하므로 기능과 함께 죽는다 — 아래 (iii)로 분류한다.

#### (iii) 기능 존폐 판정 필요 — 검증 대상 기능 자체가 사라짐

재작성할 곳이 없다. 도너에 대응물이 있으면 **도너 인수 요구사항**으로 전환하고, 없으면 테스트도 함께 삭제한다.

| 대상 | 검증 기능 | 테이블 | 도너 대응 |
|---|---|---|---|
| `test_soft_memory_rls.py` (1) | soft memory RLS | `0031`·`0041`·`0046` | ❌ 도너는 Store 네임스페이스 격리(RLS 아님) |
| `test_inner_model_replay_pg.py` (**7 전체**) | model replay 소유권·동시성 + `inner_model_results` RLS·권한 | **`0047`** | ❌ 도너에 replay 개념 없음 |
| `test_deep_agent_jobs_pg.py` (3) | async job 테넌트·lease·멱등 | `0033`·`0048`·**`0060`** | ❌ 도너는 MCP+subagent (async job store 없음) |
| `test_graph_driver.py` 테넌시 4건 | `thread_id={tenant}:{run}` 파생 | — | ⚠️ **도너가 이 형식을 생산해야 함** |

> **`test_graph_driver.py` 테넌시 4건의 절반은 이미 커버된다.** RLS *강제* 측면(malformed thread →
> `InsufficientPrivilege`)은 재작성한 `test_checkpoint_tenant_isolation.py`가 검증한다.
> 남는 것은 *생산* 측면 — "드라이버가 canonical `{tenant}:{run}`을 만든다"이며, 이건 이전 대상이
> 아니라 **도너 인수 요구사항**이다(도너가 이 형식을 안 만들면 checkpoint RLS가 fail-closed로 전부 막힌다).

#### ⚠️ 신규 발견 — `deep_agent_jobs`가 제품 기능과 얽혀 있다

`deep_agent_jobs`는 `0033`·`0048`뿐 아니라 **`0060_f06_dossier_cases.sql`**(PLAN_40 F06 dossier 기능)에도
등장한다. 즉 에이전트 인프라가 아니라 **제품 기능의 저장소**를 겸한다. Phase 3에서 단순 삭제하면
F06이 깨질 수 있다 — Phase 3 착수 전 F06 의존도를 별도 확인해야 한다.

또한 Phase 5 마이그레이션 목록에 **`0047_inner_model_result_replay.sql`이 누락**돼 있었다(6→7건).

### A1 결산

| 성격 | 테스트 수 | 상태 |
|---|---|---|
| (i) 경계 재작성 | 2 | ✅ 완료 (뮤테이션 실증) |
| (ii) 이미 경계 기반 | 7 | ✅ 무작업 확인 |
| (iii) 기능 존폐 판정 | 15 (soft memory 1 · replay 7 · deep agent job 3 · graph_driver 테넌시 4) | ⏸ PLAN_45 도너 대조로 이관 |

**A1에서 실제 재작업은 2건이었다.** 나머지는 이미 안전하거나(7), 재작성할 곳이 없다(15).
이 비율이 A2~A10에도 비슷하게 나타난다면 Phase 1의 실작업량은 초기 추정보다 훨씬 작다.

---

## ✅ A2 신원·권위 판정 (2026-08-14)

**A1과 성격이 반대다.** A1은 강제가 DB(존치)에 있어 이전이 가능했지만, **A2는 강제가 에이전트 안에
있어 대부분 이전 불가**다 — 대신 도너가 반드시 만족해야 할 요구사항이 된다.

### (i) 경계 재작성 — 2건

| 테스트 | 존치 근거 |
|---|---|
| `test_system_run_carries_stable_requester_and_tool_ids_to_approval_stage` | 승인 intent(`requester_actor_id`·`tool_call_id`·`auth_type`·`required_approval_role`)는 `domain/entities/write.py`·`api/product_approvals.py`·`api/manager.py`(전부 존치)가 소유 → **승인 API 경계**에서 단언 가능 |
| `test_active_claim_and_graph_step_reach_context_resolver` 중 **claim 전파 부분** | `RunContextResolver`(`application/run_context.py`, 137 LOC, 존치)를 직접 호출해 `lease_owner`·`run_version` 전파를 단언 가능 |

> 같은 테스트의 **`call_id` 유일성** 단언은 그래프 노드가 논리 모델콜을 어떻게 발급하는지에 대한
> 것이라 (iii)로 분리한다.

### (iii) 도너 인수 요구사항 — 6건

| 불변식 | 종전 위치 | 도너 적용성 |
|---|---|---|
| sensor capability ≠ frozen runtime → **모델콜 0회로 실패** | `test_capability_graph.py` | ✅ 도너도 frozen identity 필요 |
| 자식 subagent에 **권한 없음** (StateBackend, checkpointer/store/interrupt_on 모두 `None`) | `test_mon03_deep_agent.py` | ✅ **도너에 subagent 있음**(analyst·searcher) — 직접 적용 |
| depth ≤ 3 · general-purpose 금지 · **R0/R1만** | `test_mon03_deep_agent.py` | ✅ 동일 |
| unfrozen/unsafe context 거부 | `test_mon03_deep_agent.py` | ✅ 동일 |
| 부모 부재 시 **자식 model/tool 이전에** 중단 | `test_mon03_deep_agent.py` | ✅ 동일 |
| model egress **이전에** identity mismatch 거부 (`gateway.requests == []`) | `test_inner_agent.py` | ✅ 도너 에이전트도 모델 호출 |

> 이 6건은 SKILL.md "Preserve Store OS enforcement seams"의
> *"Keep leaf subagents at R1 by default"*·*"Create identity only from authenticated runtime context"*와
> 1:1 대응한다. **도너의 `TenantScopeMiddleware`·`ReviewGate`가 이 역할을 하는지가 PLAN_45의 핵심 판정**이다.

### 🚨 A2 조사 중 발견 — Phase 4 계획 오류

`ports/inner_agent.py`(93 LOC)를 통째로 삭제하도록 계획했으나, **공유 런타임 타입이 섞여 있다.**

| 심볼 | 소비처 |
|---|---|
| `InnerAgentPort` · `SoftMemoryContextPort` · `SoftMemoryProposalPort` | `capability_tick.py`(Phase 3 삭제) + `ports/__init__.py`뿐 → 삭제 안전 |
| **`RunContext` · `Observation` · `SensorPort`** | **존치 파일 13개** (`drivers/base.py`·`kernel/capability_sensors.py`·`outbox/authorized_dispatcher.py`·`runtime/tool_execution.py` 등) |

→ Phase 4를 **4.2a(공유 타입 이동) + 4.2b(에이전트 전용만 삭제)**로 분할했다. 파일째 지웠으면 골격이 무너진다.

**이것으로 "파일이 아니라 심볼 단위로 봐야 한다"는 Phase 0의 교훈이 두 번째로 재현됐다.**

---

## ✅ A3 승인·HITL 판정 (2026-08-14) — 가장 안전한 군

**A3의 핵심 불변식은 이미 골격 레벨에서 에이전트와 무관하게 강제되고 있다.**

### (ii) 무작업 — 골격 센서가 이미 존재 · 9건

[`test/integration/test_approval_outbox_atomicity.py`](../../test/integration/test_approval_outbox_atomicity.py)는
**에이전트 층 결합이 0**이다(`approval_reader`·`outbox/worker`·`tenant_scope`·`domain/entities/core`만 import).
실측: 결합 grep **0건** · **9/9 GREEN**.

| 단언 | 덮는 A3 불변식 |
|---|---|
| `test_rejected_approval_cannot_enqueue` | reject → 부작용 0 |
| `test_duplicate_resume_cannot_enqueue_second_job` | **resume nonce exactly-once** |
| `test_approve_and_outbox_enqueue_are_one_transaction` | 승인↔outbox 원자성 |
| `test_wrong_role_cannot_approve_and_enqueue` | RBAC |
| `test_wrong_tenant_cannot_approve_and_enqueue` | cross-tenant |
| `test_idempotency_key_unique_per_tenant` | 멱등키 |
| `test_runtime_approval_atomically_binds_outbox_to_frozen_payload` | frozen payload 결속 |
| `test_runtime_approval_rolls_back_when_bound_outbox_cannot_enqueue` | 롤백 |
| `test_runtime_reject_is_atomic_and_never_enqueues_bound_outbox` | 거부 원자성 |

> **이것이 migration에서 가장 안심되는 지점이다.** "승인 없이는 외부 부작용이 나갈 수 없다"는
> 최심층 불변식이 **DB 트랜잭션 층**에 있고, 에이전트를 통째로 갈아도 무손상이다.

### (iii) 도너 인수 요구사항 — 8건

graph 레벨 8건(`test_capability_graph_no_auto_submit.py` 3 · `test_default_graph_driver_hitl.py` 5 ·
`test_tick_durable_hitl.py` 2)은 **2차 방어층**이다 — "그래프도 승인 전에 멈추는가".
골격이 최종 방어선이므로 이전 대상이 아니라 도너 요구사항으로 전환한다.

- [ ] 새 에이전트도 write를 **gate에서 정지**(executor 호출 0)해야 한다
- [ ] 거부는 **act 0으로** terminal화해야 한다
- [ ] 결정 없는 redrive는 **parked 유지**(재제출 금지)
- [ ] 크로스-인스턴스·크로스-tick **durable resume**
- [ ] 승인 궤적이 owning run trajectory에 기록

### 🔧 방법론 결함 발견 — 스캔 기준 3차 보정

A3 스캔에서 `test_capability_graph_no_auto_submit.py` 3건이 "본문 무결합"으로 나왔으나 **오판**이었다.
본문에는 드라이버가 없지만 **모듈 레벨 헬퍼 `_build()`가 `CapabilityTickService`+`build_capability_graph`+
`GraphRunDriver`를 조립**한다.

> **교훈 3**: 결합 판정은 ① 테스트 본문 ② 모듈 import ③ **모듈 레벨 헬퍼/픽스처** 를 모두 봐야 한다.
> 본문만 AST로 훑는 스캔은 공유 헬퍼의 결합을 구조적으로 놓친다.

*(A1·A2 결론 재검증: A1의 `_setup_checkpoint_schema()`는 존치 컴포넌트만 쓰고, 나머지는 (iii) 판정이라
헬퍼 결합이 결과를 바꾸지 않는다. 두 군의 결론은 유효하다.)*

---

## ✅ A4 도구 정책 판정 (2026-08-14) — 결정은 안전, **실행은 구멍**

A4는 두 측면으로 갈린다. **결정(authorize)** 측면은 골격이 완전히 강제하고,
**실행(execute)** 측면은 삭제될 파일에만 있다.

### (ii) 무작업 — 골격 게이트웨이가 이미 강제 · 3건

에이전트 결합 **0**인 골격 스위트 4파일이 상시 센서다. 실측 **56/56 GREEN**:

| 파일 | 테스트 | 결합 |
|---|---|---|
| [`security/test_tool_gateway_policy.py`](../../test/security/test_tool_gateway_policy.py) | 13 | 0 |
| [`unit/kernel/test_tool_policy_enforcement.py`](../../test/unit/kernel/test_tool_policy_enforcement.py) | 12 | 0 |
| [`unit/kernel/test_tool_audit_sink.py`](../../test/unit/kernel/test_tool_audit_sink.py) | 2 | 0 |
| [`integration/test_tool_policy_audit_pg.py`](../../test/integration/test_tool_policy_audit_pg.py) | 6 | 0 |

| A4 단언 (capability_tick 소재) | 골격 대응 센서 |
|---|---|
| sensor가 tool category를 server binding에 밀반입 못 함 | `test_high_risk_tool_cannot_self_downgrade_to_read` |
| model이 typed decision으로 미지 도구 밀반입 못 함 | `test_bypass_unregistered_tool_is_denied` · `test_registry_denies_unknown_capability…` |
| tool tier는 sensor signal이 아니라 policy에서 나옴 | `test_registry_tier_mismatch_is_denied` |

**🔬 뮤테이션 실증** — `policy_hook.py:536`의 `call.category != spec.category` 검사를 제거하니
`test_high_risk_tool_cannot_self_downgrade_to_read`가 `STAGE_AND_INTERRUPT != DENY`로 **실패**했다.
category 밀반입 방어는 골격 센서가 실제로 감지한다. (복원 확인 완료)

### 🚨 (i) 재작성 — ⭐ **실행측 가드가 골격에 아예 없다** · 1건

| 항목 | 실측 |
|---|---|
| 불변식 | outbox 범주(`notify`·`commit`·`propose`)는 in-process로 직접 실행되지 않는다 |
| 현재 강제 위치 | `graph_driver.py:68` `_OUTBOX_DISPATCH_CATEGORIES` + `:83` `_supports_direct_execution` — **삭제 대상 파일에만 존재** |
| 현재 센서 | `unit/runtime/test_graph_tool_execution_boundary.py` **1개뿐** (삭제 파일의 *private* 함수를 import) |
| 존치 컴포넌트 상태 | `ToolExecutionRegistry.execute()`는 `call.category`도 `decision.kind`도 **읽지 않는다** (tenant scope만 검사) |

**🔬 뮤테이션 실증** — `_supports_direct_execution`에서 범주 거부를 제거하고
`test/unit` + `test/security` + `test/integration` **전체**를 돌린 결과
**실패 1건 = 경계 테스트 그 자신뿐**. 게이트웨이·outbox 원자성·capability_graph 어느 것도 잡지 못한다.

> **결론**: `graph_driver.py`를 지우면 이 불변식의 **가드와 유일한 센서가 동시에 사라진다.**
> 도너가 같은 범주 검사를 재구현하지 않으면 조용히 무방비가 된다.

**시정 방향 — 범주가 아니라 `decision`에 결속한다**:

```
ToolExecutionRegistry.execute()는 decision.kind == "EXECUTE_SYNC" 가 아니면 거부한다.
```

게이트웨이 `_decide_kind`가 이미 `propose→STAGE_AND_INTERRUPT`, `commit→ENQUEUE_OUTBOX_AFTER_APPROVAL`,
`notify+고위험→ENQUEUE_OUTBOX_AFTER_APPROVAL`로 매핑하므로, 이 가드는 삭제되는 범주 휴리스틱보다
**엄격하면서도** 서버소유 `notify_attendance`(R2 sync)를 정상 통과시킨다. 강제가 **인가에 결속**되어
에이전트 교체와 무관해진다.

**⚠️ 즉시 적용하지 않는 이유 — 폭발반경 20**: `execute()` 호출 20곳이 `decision`을 전달하지 않는다
(`test_tool_execution.py` 12 · `test_agent_tool_execution_pg.py` 5 · `test_tool_policy_audit_pg.py` 3).
fail-closed 가드는 이들을 모두 고쳐야 하므로 **Phase 1(인수 시험 동결) 범위를 넘는다.**
→ **PLAN_44 Phase 3**(삭제와 동일 Phase — 공백 구간을 만들지 않는다) + **PLAN_45 §3 하드 요구사항**으로 이관.

### (iii) 도너 인수 요구사항 — 8건

- [ ] non-read/R2 도구를 handler 도달 **이전에** 거부 (`test_inner_agent.py`)
- [ ] bounded loop이 R2 후보를 **선택하지 않음** (`test_inner_agent.py`)
- [ ] 모델·read 도구가 **Store OS 게이트웨이를 경유** (`test_inner_agent.py`)
- [ ] 도구명·주입 순서 **frozen** (`test_inner_agent_tools.py`)
- [ ] 도구 **직접 호출 fail-closed** (`test_inner_agent_tools.py`)
- [ ] preview↔execution **policy drift가 act를 차단** (`test_capability_graph.py` 2)
- [ ] sensor의 data class hint가 capability 기본값을 **낮추지 못함** (`test_capability_tick.py`)

---

## ✅ A5 예산 판정 (2026-08-14) — 판정 규칙은 도메인, 강제 전제는 삭제분

### 🔧 방법론 결함 4차 — 결합 grep 패턴이 불완전했다

`test/unit/kernel/test_run_budgets.py`가 종전 패턴에서 **결합 0**으로 나왔으나,
실제로는 `from src.application.kernel import PlannedStep, run_agent_loop` — Phase 3 삭제 대상이다.
패턴에 `application.kernel|run_agent_loop|agent_context|replay_gateway|model_replay|soft_memory`를
추가하니 **결합 10**으로 바뀐다.

> **교훈 4**: 결합 패턴은 "삭제 대상 *모듈 전체*"에서 기계적으로 유도해야 한다.
> 눈에 띄는 이름(`graph_driver`·`agents`)만 넣으면 `kernel.py`처럼 **분할 삭제되는 파일**을 놓친다.

**보정 패턴으로 A1·A3·A4 결론 재검증 완료** — 전부 유효하다
(`test_approval_outbox_atomicity` 0 · 도구정책 4파일 0 · `test_checkpoint_tenant_isolation` 1은
Phase 1.2 재작성 시 남긴 **docstring 산문**이지 import가 아님).

### ✅ (i) 재작성 완료 · 4 단언 → [`unit/domain/test_budget_evaluation.py`](../../test/unit/domain/test_budget_evaluation.py) 13건

판정 로직은 `src/domain/services/budget.py`의 `evaluate_budget`(외부 의존 0)에 있고
`run_agent_loop`는 **호출자일 뿐**이다. 그런데 `evaluate_budget`을 직접 검증하는 테스트는
**하나도 없었다** — 유일한 커버리지가 삭제될 루프를 경유했고, 호출자 2곳
(`capability_tick.py:178`·`kernel.py:72`) 모두 Phase 3 삭제 대상이다.
→ Phase 3 후 이 도메인 규칙은 **호출자 0 · 테스트 0**이 된다.

> **2026-10-07 PLAN_70 개정.** 이 절이 세운 `test_budget_evaluation.py`(13건)는 규칙을 호출자 0인 채로 지키는 시험이었고, 호출자가 Phase 3에서 삭제된 뒤에도 `src/` 호출처가 생기지 않아 `budget.py`와 함께 삭제했다. 같은 이유로 `test_budget_ledger_atomic.py`(4건)도 삭제했다. 이 절 아래의 '결합 0' 집계와 신설 센서 누계는 당시 기록으로 남긴다.

새 센서가 고정하는 계약:

| 계약 | 왜 중요한가 |
|---|---|
| 5축(turn·step·input·output·cost) 각각 독립 종료, 경계는 `>=`(도달) | 축 하나가 죽어도 나머지가 가리지 못한다 |
| `TIMED_OUT`(벽시계) ≠ `BUDGET_EXHAUSTED`(예산), **동시 초과 시 벽시계 우선** | 운영 대응이 다르다(hang 조사 vs 한도 재조정) |
| 한도 0/None = **미설정(무제한)**, 즉시 종료 아님 | 반대로 굳으면 루프가 아예 못 돈다 |
| `estimated_cost_krw→cost_krw`·`latency_ms→elapsed_ms` 매핑 | 어긋나면 비용·지연 예산이 **조용히** 무력화 |
| per-tool timeout: degradable=계속 / 아니면 fail-closed | 부분·미상 결과로 진행 금지 |

**🔬 뮤테이션 3종 실증** (전부 감지 후 복원):

| 뮤테이션 | 감지한 테스트 |
|---|---|
| turns 경계 `>=` → `>` (off-by-one) | `…terminates_independently_at_the_limit[turns]` |
| wall-clock 검사를 예산 뒤로 이동 (우선순위 역전) | `…wall_clock_is_timed_out_and_outranks_budget_exhaustion` |
| `estimated_cost_krw` 매핑 소실 | `…model_usage_maps_onto_the_cost_and_clock_axes` |

실측: 신규 13 + 기존 7 = **20 GREEN** · ruff clean.

### (ii) 무작업 — durable 원장이 이미 경계에 있음 · 2 단언

`test_budget_ledger_atomic.py` 4 · `unit/model/test_model_budget_ledger.py` 10 ·
`integration/test_model_budget_ledger.py` 17 · `test_cost_budget.py` 2 = **34건 GREEN, 결합 0**.
reservation 직렬화 · 정산 멱등 · tenant scope · **app 롤이 원장을 지우거나 고쳐쓸 수 없음** ·
frozen policy 초과 예산 거부 · 미정산/초과분도 과금 유지를 덮는다.

### 🚨 (iii) 도너 인수 요구사항 · 10 단언 — **가장 위험한 항목이 여기 있다**

> **`token_budget`이 None이면 도메인 평가자는 "무제한"으로 읽는다.**
> 실제 방어선은 orchestrator의 전제조건이다 — `capability_tick.py:137`·`:412`가
> `InvalidValue("token_budget 미설정 — 예산 게이트 불가")`로 **fail-closed** 한다.
> 이 전제가 삭제분에 있으므로, **도너가 이를 재구현하지 않으면 예산 미설정 run이
> 무제한 지출로 조용히 통과한다.** 두 층의 기본값이 의도적으로 반대라는 점이 함정이다.

- [ ] 🚨 **`token_budget` 미바인딩 run은 모델 호출 전에 fail-closed** (`test_token_budget_none_fails_closed`)
- [ ] budget 소진 시 **authorize 자체를 차단** (2 — `test_e_budget_exhausted_blocks_authorize` 외)
- [ ] budget 소진 시 **act에 도달하지 않음**
- [ ] no-progress·stall·정상완료 **종료사유 구분** (3 — `_detect_progress_stop`, `kernel.py` 소재)
- [ ] replay binding이 **정확한 token budget을 덮음** *(보류 — replay 존폐 미정)*
- [ ] policy·budget **drift 시 replay 거부** *(보류 — 동상)*
- [ ] 자식 재점유 시 **fresh reservation namespace** (MON-03)

---

## ✅ A6 PII·살균 판정 (2026-08-14) — **살균 가드를 도메인으로 이전했다**

### 🚨 발견 — 체크포인트 살균이 통째로 삭제 대상 안에 있었다

| 항목 | 실측 |
|---|---|
| 불변식 | 전화번호·API 키가 **durable 체크포인트 행**에 영속되지 않는다 |
| 가드 위치 | `graph_driver.py`의 private 함수 4개(`_checkpoint_ref`·`_checkpoint_safe_signals`·`_checkpoint_fact`·`_checkpoint_observation`) + 상수 8개 |
| 존치 `checkpointer.py`의 살균 | **0** (`sanitiz|contains_sensitive|redact` grep 0건) |
| 센서 | `integration/test_checkpoint_state_json_safe.py` 6건 — **전량이 `build_capability_graph`+`GraphRunDriver`+`CapabilityTickService`에 결합** |

**🔬 뮤테이션 실증** — `_checkpoint_ref`에서 `contains_sensitive_identity_data` 검사를 제거하고
`unit`+`security`+`integration` 전체 실행 → **실패 3건, 전부 `test_checkpoint_state_json_safe.py`**.
다른 어떤 테스트도 잡지 못한다. 실패 payload가 `010-1234-5678`(전화)과 `nvapi-…`(NVIDIA 키)라는
점이 이 가드가 막고 있던 것을 그대로 보여준다.

### ✅ (i) 재작성 — 규칙을 도메인으로 이전 + 신규 센서 31건

A4와 달리 여기서는 **지금 옮기는 것이 옳다**. 규칙이 값에 대한 순수 검증이라
동작 변경 없이 이동 가능하고(폭발반경 1파일), 미루면 가드도 센서도 없는 구간이 생긴다.

- 신설: [`src/domain/services/checkpoint_safety.py`](../../src/domain/services/checkpoint_safety.py)
  — `checkpoint_ref` · `checkpoint_safe_signals` · `checkpoint_fact` · `checkpoint_observation`
- `graph_driver.py` **1,309 → 1,230 LOC** (79 LOC 도메인 이전, 호출부는 도메인 함수 사용)
- 신설 센서: [`test/unit/domain/test_checkpoint_safety.py`](../../test/unit/domain/test_checkpoint_safety.py) **31건**
- 기존 2개 테스트 파일의 import를 도메인 경로로 재지정

고정한 계약:

| 계약 | 왜 중요한가 |
|---|---|
| ref는 **불투명 참조만** — 패턴을 통과해도 민감정보면 거부 | 전화·API키·이름·이메일이 ref로 위장해 들어오는 경로 차단 |
| signals는 **allowlist 3키**, 미지 키는 버림 | sensor가 임의 키로 체크포인트를 오염시킬 수 없다 |
| `contains_pii=False`라 **주장해도** 텍스트가 민감하면 digest 생략 | sensor 자기신고를 신뢰하지 않는다 |
| 민감 fact는 **해시조차 남기지 않음** | 짧은 평문 digest는 사전공격에 취약 |
| capability allowlist · fact 20개 상한 · fact_ref 유일성 | 무한 팽창·중복 주입 차단 |

**🔬 뮤테이션 4종** (신규 도메인 테스트 **단독**으로 검증):

| 뮤테이션 | 결과 |
|---|---|
| `checkpoint_ref` 민감정보 검사 제거 | 5건 실패 ✅ |
| 민감 fact에도 digest 부여 | 2건 실패 ✅ |
| ~~signals 루프를 전체 키로 변경~~ | 0건 — **무효 뮤테이션**(if/elif 체인이 여전히 차단해 동작 동일) |
| 미지 키를 allowlist 없이 통과(`else: admitted[key]=value`) | 1건 실패 ✅ |

> **교훈 5**: 동작을 바꾸지 않는 뮤테이션은 센서가 약하다는 증거가 아니다.
> "0건 실패"를 보면 먼저 **뮤테이션이 실제로 약화인지**부터 확인해야 한다.

검증: `ruff check src test` · `ruff format --check` · `mypy src`(307파일) 통과 ·
`unit`+`security`+`integration` **전량 GREEN, FAILED 0**.

### (ii) 무작업 — 살균 골격이 이미 두껍다 · 44건

| 파일 | 건수 | 결합 |
|---|---|---|
| `security/test_model_gateway_privacy.py` | 25 | 0 |
| `security/test_safe_model_data.py` (8건 중 7건 순수 도메인) | 7 | 0 |
| `security/test_vision_image_sanitization.py` | 7 | 0 |
| `security/test_notify_secret_redaction.py` | 3 | 0 |
| `security/test_pii_policy.py` · `test_prompt_injection.py` | 2 | 0 |

정규화·PII 탐지·프롬프트 인젝션 차단은 `domain/services/safe_model_data.py`(외부 의존 0)에 있고
이미 경계에서 검증된다.

### (iii) 도너 인수 요구사항 · 13 단언

체크포인트 **값** 살균은 이전했지만, **예외·에러 경로**와 메모리·projection 살균은 남는다.

- [ ] **node 예외가 checkpoint write 전에 살균**된다 (스택/인자 누출 금지)
- [ ] **version unavailable 살균** + terminal 분류 유지
- [ ] pending task **error trace가 살균된 ref만** 사용
- [ ] confidential capability = **non-transferable** (게이트웨이 redaction 자체는 (ii))
- [ ] **sanitized projection만 소비** (provenance 포함)
- [ ] model request는 **안전·결정론 projection만** 포함
- [ ] PII·인명 필드가 **replay 저장소에 영속되지 않음** (2) *(보류 — replay 존폐 미정)*
- [ ] **bearer token 미영속** *(보류 — 동상)*
- [ ] soft memory: identity label은 PII 격리 / 조직명은 격리 안 함 (2) *(보류 — soft memory 존폐 미정)*
- [ ] soft memory: **원문 미보관** 격리 *(보류 — 동상)*

> ⚠️ **정정**: 최초 집계에서 A6를 4건으로 적었으나 표 후반 7행을 놓친 오류였다(실제 12행/15단언).
> 절 전체를 다시 읽고 재집계했다.

---

## ✅ A7 메모리 propose-only 판정 (2026-08-14) — **유일하게 골격 잔여가 0인 군**

A5·A6는 "규칙은 도메인에 살아남고 호출 전제만 죽는" 모양이었다. A7은 다르다 —
**`domain/services/soft_memory.py`(269 LOC)까지 삭제 대상**이라 남는 강제 지점이 없다.
따라서 A7은 분류가 아니라 **제품 결정에 종속**된다.

### 소프트 메모리 전체 인수 부담 — 실측 29건

| 파일 | 건수 | 지키는 것 |
|---|---|---|
| `unit/memory/test_soft_memory.py` | 6 | allowlist 3종·PII 격리·원문 미보관·바운드 형태 |
| `unit/memory/test_soft_memory_proposal_hook.py` | 5 | **fail-safe 미승격** · allowlist/quota/audit 실패 시 0건 영속 |
| `unit/application/test_capability_tick.py` | 5 | tick 경로에서 동일 3종 + 도구권한 차단 + 비권위 분리 |
| `integration/test_soft_memory_api_pg.py` | 6 | 동의 최신상태·승인·활성화·export·삭제·tombstone·**crash window 재생** |
| `security/test_soft_memory_api_security.py` | 2 | namespace 서버소유 · 정본 필드 위조 차단 |
| `security/test_soft_memory_rls.py` | 1 | **tenant + user** 이중 스코프 RLS |
| `security/test_delegation_policy_soft_memory_boundary.py` | 1 | 메모리가 위임정책을 못 씀 (소스텍스트 센서) |
| `unit/memory/test_soft_memory_hook.py` | 1 | 비권위 주입 |
| `integration/test_soft_memory_runtime_proposal.py` | 1 | 그래프 terminal이 **opaque ref만** 저장 |
| `unit/agents/test_inner_agent.py` | 1 | write 도구 실행 없이 후보만 포착 |
| **합계** | **29** | |

프로덕션 LOC: `memory/` 819 + `api/soft_memory.py` 721 + `domain/services/soft_memory.py` 269 = **1,809**
(+ `capability_tick`·`agent_context`·`inner_agent`의 메모리 분기).

### 🔍 비권위 분리의 실제 메커니즘 — 가장 예리한 계약이 삭제분에 있다

`inner_agent.py:159-165`가 4중으로 강제한다:

```
sanitize_model_text(soft_memory_context, max_bytes=4_000)   # 4KB 상한 + 살균
len(soft_memory_refs) > 20                                   # ref 개수 상한
not ref.startswith("memory:")                                # 네임스페이스 prefix 강제
set(soft_memory_refs) & set(selected_refs)                   # ★ 권위 fact ref와 교집합 금지
```

> ★ 마지막 줄이 핵심이다 — **메모리 ref가 인용된 권위 있는 fact로 위장할 수 없다.**
> 사용자가 쓴 값이 근거 있는 사실처럼 보이는 순간 인젝션 통로가 된다.
> LangGraph middleware로 옮길 때 이 네 줄을 빠뜨리면 계약이 조용히 깨진다.

### ⚠️ 존치 포트에 고아 필드가 남는다

`soft_memory_refs`·`soft_memory_context`는 **존치** `ports/model_gateway.py:60-61`에 선언돼 있으나
소비자가 전부 삭제 대상(`agent_context`·`inner_agent`·`mon03_deep_agent`)이다.
존치 `infrastructure/model/gateway.py`는 이 필드를 **읽지 않는다**(grep 0).
→ Phase 3 후 **선언만 남고 채우는 곳도 읽는 곳도 없는 필드**가 된다(A5 `evaluate_budget`과 동형).
기능을 접으면 Phase 4에서 이 두 필드도 함께 제거해야 한다.

### 🔧 소스텍스트 센서 주의

`test_delegation_policy_soft_memory_boundary.py`는 결합 grep **0**이지만
`src/domain/services/soft_memory.py`와 `src/infrastructure/memory/*.py`를 **파일로 읽는다**.
삭제하면 `FileNotFoundError`로 깨진다. grep 기반 결합 판정의 마지막 사각지대다.

### 판정 — 3갈래 모두 A7 전량에 걸린다

| 갈래 | A7 처분 | 부담 |
|---|---|---|
| **전량 이식** | 29건 전부 (iii) 도너 요구 | 도너가 propose-only·동의·RLS·tombstone·crash window까지 재구현 |
| **기능 폐기** | 29건 전부 삭제 | 엔드포인트 5 + 1,809 LOC + 존치 포트 고아 필드 2 정리 |
| **생성경로 단순화**(사용자 직접설정) | ~11건 존치, ~18건 소멸 | 제안 훅·quota·allowlist 검증·승인 큐 불필요. 남는 건 설정 CRUD + RLS + 비권위 조립 4중 강제 |

> **결정 전제**: 생성 경로가 `propose → approve` 하나뿐이라(`MemoryProposalBody`가
> `provenance_ref`·`source_digest`·`confidence`를 요구) **쓰기를 빼면 읽을 데이터가 영원히 0건**이다.
> "읽기만 이식"은 성립하지 않는다.

---

## ✅ A8·A9·A10 판정 (2026-08-14) — Phase 1 완결

### A8 멱등·exactly-once — **A3와 같은 패턴. DB가 지킨다**

전용 outbox·dispatch·saga 스위트가 **에이전트 결합 0**이고 실측 **60/60 GREEN**:

| 파일 | 건수 | 지키는 것 |
|---|---|---|
| `unit/outbox/test_aggregate_dispatch.py` | 11 | 집계 dispatch 멱등 |
| `unit/outbox/test_http_dispatcher.py` | 6 | 전송 계층 재시도 |
| `integration/test_outbox_retry.py` | 5 | 재시도 정책 |
| `integration/test_outbox_cancel_race_pg.py` | 5 | **취소↔dispatch 경쟁** |
| `integration/test_outbox_trace_reconciliation_pg.py` | 5 | trace 대사 |
| `integration/test_aggregate_approval_saga_pg.py` | 6 | saga 원자성 |
| `integration/test_outbox_idempotency.py` | 4 | **중복 dispatch 금지** |
| `integration/test_hitl_approval_expiry_pg.py` | 4 | 승인 만료 |
| `integration/test_outbox_concurrency.py` | 2 | 동시 워커 |

(A3의 `test_approval_outbox_atomicity.py` 9건은 이미 별도 계상.
추가로 `test_model_budget_ledger.py` 17 · `test_run_queue_pg.py` 14 ·
`test_runtime_state_machine.py` 11도 전부 결합 0이다.)

> **"외부 부작용은 정확히 한 번"이라는 최심층 계약이 DB 제약·트랜잭션에 있다.**
> A3와 동일하게 에이전트 교체와 무관하다.

**(iii) 12** — 그래프 레벨 재시도 의미론 8(transient/non-retryable/stage/결정적실패/
transport 재진입/dossier enqueue/child rollup/enqueue-no-executor) ·
replay 3 *(보류)* · soft memory 후보중복 1 *(제품결정)*.

### A9 Fail-closed — **A2와 같은 패턴. 대부분 에이전트에 있다**

**(ii) 17** — `integration/test_tick_runtime.py` 12 · `test_tick_driver.py` 5 (둘 다 결합 0).
tick 층의 fail-closed는 이미 경계에 있다:

- `test_tick_marks_version_unavailable_as_failed` — 버전 불가 → 실패 처리
- `test_tick_skips_checkpoint_and_report_when_lease_reclaimed_during_driver` — **리스 회수 시 체크포인트 생략**
- `test_concurrent_tick_no_double_claim` · `test_visibility_timeout_reclaims`
- `test_outbox_no_duplicate_dispatch_on_reclaim`

> **2026-10-07 PLAN_70 개정.** 위 `test_outbox_no_duplicate_dispatch_on_reclaim` 는 `src/infrastructure/deploy/contracts.py` 의 `OutboxRelay`(운영 호출처 없는 계약 함수)를 재던 시험이라 `OutboxRelay` 와 함께 삭제했다. `test_tick_driver.py` 의 나머지 시험은 그대로 둔다. 필요하면 git 이력에서 복원한다.

**(iii) 14** — `capability_tick`·`graph_driver` 소재가 전부다:
app-3 EXECUTE_SYNC executor 필수 · unmapped capability · typed decision 누락 ·
async job status resolver · 재수화 fact drift · checkpoint 실패 terminal(2) ·
구 graph version paused 거부 · pending error 오분류(2) · deny 단락 ·
**outbox enqueue를 실행 성공으로 기록하지 않음(2)** · replay 2 *(보류)*.

> ⚠️ 마지막 항목이 A4 ⭐와 짝을 이룬다 — "enqueue는 실행이 아니다"라는 구분이
> 삭제분에만 있다. Task 3.2a의 `decision.kind` 결속이 이 구분도 함께 복원한다.

### A10 관측성·전체 루프 — **가장 많이 넘어간다**

**(ii) 4** — `unit/observability/` (결합 0):
`test_active_runtime_tracer_is_deterministic_and_ref_only` ·
`test_terminal_coverage_requires_ordered_path_not_trace_persist_only` ·
`test_failure_coverage_uses_the_deepest_observed_runtime_stage` ·
`test_trace_span_schema_requires_identity_policy_and_redaction_refs`

**(iii) 26** — 전체 루프 검증은 본질적으로 런타임 결합이다:
e2e_loop 4 · checkpoint payload에 `RunContext`/`PolicySnapshot` 부재 6 ·
tick→승인→outbox 실경로 3 · 스케줄 승인 경계 6 · golden/shadow 격리 2 ·
동시성 2 · 크래시 창 1 · readiness 메모리 계약 4 *(제품결정)* ·
model request identity 해소 1 · 순서 있는 trace 1.

> **이 군은 "도너를 다 배선한 뒤"에만 통과시킬 수 있다.** PLAN_45의 **마지막 게이트**다.

---

## 군별 누적 (A1~A10) — Phase 1 완결

| 군 | (i) 재작성 | (ii) 무작업 | (iii) 도너 요구 | 강제 위치 |
|---|---|---|---|---|
| A1 테넌시·격리 | 2 ✅ | 7 | 15 | **DB/골격** |
| A2 신원·권위 | 2 | 0 | 6 | **에이전트** |
| A3 승인·HITL | 0 | **9** | 8 | **DB 트랜잭션** |
| A4 도구 정책 | 1 ⚠️ | 3 | 8 | 결정=**골격** / 실행=**삭제분** |
| A5 예산 | 4 ✅ | 2 | 10 | 판정=**도메인** / 전제=**삭제분** |
| A6 PII·살균 | 1 ✅ | **44** | 13 | 정규화=**도메인** / 체크포인트=**이전 완료** |
| A7 메모리 propose-only | 0 | 0 | **13** (전량 29건) | **골격 잔여 0** — 제품 결정 종속 |
| A8 멱등·exactly-once | 0 | **60** | 12 | **DB 제약·트랜잭션** |
| A9 Fail-closed | 0 | 17 | 14 | tick=**골격** / 나머지=**에이전트** |
| A10 관측성·전체 루프 | 0 | 4 | **26** | **런타임 결합 본질** |
| **누계** | **10** (7 ✅) | **146** | **125** | |

*(단위 주의: (ii)는 "에이전트 무결합으로 이미 경계에 있는 **센서 건수**", (i)·(iii)은 "불변식군 표의 **단언 항목 수**"다.)*

**신설 센서 누계**: `test_budget_evaluation.py` 13 + `test_checkpoint_safety.py` 31 = **44건**
(+ `test_checkpoint_tenant_isolation.py` 재작성 2). 전부 뮤테이션으로 감지 실증.

**패턴** — 강제가 골격·도메인·DB에 있는 군은 안전하고, 에이전트에 있는 군만 도너로 넘어간다.
A4·A5가 공통으로 보여준 것: **한 군 안에서 "판정 규칙"과 "강제 지점"이 서로 다른 층에 산다.**
규칙은 살아남는데 그 규칙을 *부르는 전제*가 삭제분에 있으면, 규칙은 조용히 무력화된다
(A4 실행측 가드 · A5 `token_budget` None fail-closed). 군 단위가 아니라 **강제 지점 단위**로 봐야 한다.

## 남은 단계

1. ~~A1~A10 분류~~ ✅ **완료 (2026-08-14)**
2. **(iii) 도너 대조표** — 최종 **125건**. PLAN_45 §3으로 이관
3. **Phase 3 선결 조사** — `deep_agent_jobs`의 F06 dossier FK (하드 결합 확인됨)
4. **Phase 3 골격 하드닝** — `ToolExecutionRegistry`가 `decision.kind`를 강제 (A4 ⭐, 폭발반경 20)
