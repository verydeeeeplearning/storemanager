# LangGraph 구현 베스트 프랙티스 감사

**감사일**: 2026-07-14

**범위**: Store OS의 LangGraph outer runtime, durable HITL, checkpoint 보안·보존, node retry/failure recovery, bounded LangChain inner agent 경계

**판정**: **기본 구조 적합, 감사 중 발견된 P1은 구현 보완됨. 최종 배포 판정은 루트 최종 게이트와 hosted rollout evidence 전까지 보류.**

이 문서는 현재 로컬 worktree의 구현 품질을 평가한다. Cloud Run 배포, 외부 credential, 실제 tenant 데이터, 독립 노무 검수까지 완료됐다는 증거는 아니다.

## 1. 근거 우선순위

1. Store OS 정본: `AGENTS.md`, `docs/HARNESS_PROTOCOL.md`, `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`, `src/domain/interfaces/ports.py`, `TESTING.md`.
2. 저장소 playbook: `reference/Langchain/playbook/lookup.yml`의 `hitl_resume`, `approval_outbox`, `model_gateway`, `capability_harness` 카드·체크리스트. 이 자료는 advisory이며 Store OS 계약보다 우선하지 않는다.
3. 라이브 공식 문서:
   - [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
   - [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
   - [LangGraph fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance)
   - [LangGraph backward compatibility](https://docs.langchain.com/oss/python/langgraph/backward-compatibility)
   - [LangGraph subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)
   - [LangChain custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom)

공식 문서와의 핵심 정렬점은 다음과 같다.

- interrupt는 durable checkpointer와 안정적인 `thread_id`를 필요로 하며, resume에는 같은 thread와 `Command(resume=...)`를 사용한다.
- resume 시 interrupt를 호출한 node가 처음부터 다시 실행되므로 interrupt 이전 작업은 순수하거나 멱등이어야 한다.
- transient failure만 exception type으로 좁혀 node `RetryPolicy`를 적용해야 하며, 결정적 오류는 재시도로 숨기면 안 된다.
- production checkpoint는 영속 저장소를 사용하고, 무한 증가를 막는 보존 정책을 둔다.
- stateless inner/subgraph는 `checkpointer=False`를 사용할 수 있지만, durable authority와 HITL은 outer graph가 소유해야 한다.
- `before_model`·`after_model`·wrap hook은 cross-cutting guard에 적합하지만, tenant 권한·승인·외부효과 권위 자체를 prompt나 middleware에만 맡기면 안 된다.

## 2. 현재 구현에서 잘 된 부분

| 영역 | 판정 | 구현 근거 |
|---|---|---|
| Outer authority | 적합 | `src/infrastructure/runtime/graph_driver.py`가 frozen runtime context, typed decision, tool policy, HITL, outbox를 한 lifecycle에 둔다. inner/deep agent는 outer authority를 우회하지 않는다. |
| Durable HITL | 적합 | `thread_id={tenant_id}:{run_id}`, `interrupt()`, 동일 thread의 `Command(resume=...)`, single-use resume/outbox 계약을 사용한다. 외부효과는 approval 뒤 outbox로 제한한다. |
| Production persistence | 적합 | `src/infrastructure/runtime/checkpointer.py`가 production에서 `PostgresSaver`를 사용하고, durable 구성 실패를 fail-fast하며 tenant-bound RLS connection을 강제한다. |
| Tenant isolation | 적합 | checkpoint thread prefix와 PostgreSQL FORCE RLS가 함께 작동한다. superuser/BYPASSRLS runtime connection을 거부한다. |
| State minimization | 적합 | graph state는 raw payload 대신 bounded metadata와 opaque ref를 저장한다. PII/sensitive fact는 text-derived digest도 남기지 않는다. |
| Failure provenance | 적합 | `src/infrastructure/runtime/node_safety.py`가 raw provider/tool exception을 checkpoint-safe error로 정규화하고, raw error text를 durable state에 복제하지 않는다. |
| Same-tick terminalization | 적합 | persisted safe node failure는 `GraphRunDriver.drive()`와 golden shadow runtime에서 같은 tick에 판독·종료한다. raw 또는 비영속 오류는 호출자에게 다시 올린다. |
| Retry scope | 적합 | `enqueue_dossier`, `stage`, `consume_resume`처럼 durable idempotency를 가진 carrier만 sanitized transient exception에 재시도한다. 결정적 오류와 실제 action 본문에는 blanket retry를 두지 않는다. |
| Lease/fencing | 적합 | `src/infrastructure/kernel/run_queue.py`와 `src/infrastructure/runtime/tick.py`가 CAS lease, `run_version` fencing, heartbeat, expired-lease non-resurrection을 강제한다. |
| Inner agent/middleware | 적합 | bounded inner loop와 model/tool hook은 context·budget·guardrail을 보조하며, identity/policy/HITL/outbox의 최종 권위는 outer runtime에 남긴다. |

## 3. 발견 사항과 보완 상태

### P1-1. Checkpoint serializer의 객체 복원 범위가 넓었음 — 보완됨

기존 serializer 기본값은 crafted msgpack extension이 임의 모듈 객체 복원을 시도할 여지를 남겼다. `src/infrastructure/runtime/checkpointer.py`는 현재 다음처럼 strict serializer를 주입한다.

```python
JsonPlusSerializer(allowed_msgpack_modules=None)
```

센서: `test/unit/test_checkpointer_setup.py`는 허용되지 않은 constructor가 실행되지 않음을 검증한다.

### P1-2. Sensitive fact의 SHA-256 digest가 사전 대입 공격 표면이었음 — 보완됨

전화번호·이메일처럼 후보 공간이 작은 값은 raw text를 저장하지 않아도 무염 SHA-256 digest로 역추정될 수 있다. 현재 `src/infrastructure/runtime/graph_driver.py`는 PII flag 또는 identity-data detector가 sensitive로 판정하면 `content_ref=None`을 저장한다. `src/infrastructure/evaluation/shadow_runtime.py`도 raw `input_ref`를 graph state가 아닌 runtime context로 전달한다.

센서:

- `test/integration/test_checkpoint_state_json_safe.py`
- `test/integration/test_golden_shadow_checkpoint_safety.py`
- `test/security/test_model_gateway_privacy.py`

### P1-3. Outer lease보다 가능한 model execution window가 길었음 — 보완됨

이전 300초 lease는 provider timeout × retry × inner turns의 최악 구간보다 짧아 동일 run의 동시 소유 가능성이 있었다. 현재 구성은 다음을 함께 강제한다.

- 기본 outer lease 600초, heartbeat 60초.
- provider retry window × `INNER_AGENT_MAX_TURNS` + safety margin보다 lease가 짧으면 startup fail.
- heartbeat가 lease를 갱신하지 못하면 stale worker는 transition/checkpoint를 하지 않는다.
- quota-denied claim은 live-run execution cap을 소비하지 않는다.

구현: `src/infrastructure/composition.py`, `src/infrastructure/kernel/run_queue.py`, `src/infrastructure/runtime/tick.py`

센서: `test/unit/runtime/test_tick_outer_lease.py`, `test/integration/test_run_queue_pg.py`, `test/integration/test_tenant_quota.py`

### P1-4. 구버전 interrupt node를 제거한 뒤 checkpoint가 완료처럼 보일 수 있었음 — 보완됨

LangGraph는 최신 배포 graph를 기존 checkpoint에도 적용하므로, 중단된 thread가 가리키는 node를 rename/remove하면 호환되지 않는다. 실제 `InMemorySaver` 재현에서도 구버전 `gate`에서 멈춘 checkpoint를 `gate_v2` graph로 읽었을 때 `next=()`인 완료형 snapshot으로 관측됐다.

`GraphRunDriver`는 이제 `graph.get_state()`보다 먼저 frozen `RuntimeIdentity`·`executable_digest`를 현재 deployment artifact manifest와 대조한다. 불일치하면 checkpoint를 완료로 해석하거나 provider/tool을 호출하지 않고 `version_unavailable`로 종료한다. 호환 변경은 add-then-remove와 in-flight drain을 따르고, 제거된 실행 artifact를 신버전 graph로 억지 재개하지 않는다.

구현: `src/infrastructure/runtime/graph_driver.py`, `src/application/run_context.py`, `src/infrastructure/runtime/artifacts.py`

센서: `test/integration/test_graph_driver.py::test_paused_old_graph_version_is_rejected_before_new_graph_state_lookup`

### P2-1. Transient node retry와 persisted task failure 회수 — 보완됨

모든 node에 blanket retry를 적용하지 않았다. retry 가능한 오류를 `GraphTransientNodeError`로 sanitize하고, 중복을 막는 durable key/CAS가 있는 carrier만 `RetryPolicy(max_attempts=3)`를 사용한다. retry되지 않거나 소진된 safe failure는 checkpoint에서 판독해 같은 tick에 terminal outcome으로 바꾼다.

구현: `src/infrastructure/runtime/node_safety.py`, `src/infrastructure/runtime/graph_driver.py`, `src/infrastructure/evaluation/shadow_runtime.py`

센서: `test/unit/runtime/test_node_safety.py`, `test/integration/test_graph_driver.py`, `test/integration/test_golden_shadow_checkpoint_safety.py`

### P2-2. Terminal checkpoint가 무기한 쌓일 수 있었음 — 보완됨

`src/infrastructure/runtime/checkpoint_retention.py`가 tenant별 bounded sweep를 제공한다.

- terminal run만 대상.
- active lease, waiting approval, resuming run은 제외.
- tenant GUC + checkpoint RLS를 통과한 `PostgresSaver.delete_thread()`만 사용.
- `FOR UPDATE SKIP LOCKED`와 batch limit로 scheduler 작업을 제한.
- 삭제 실패를 숨기지 않고 tick report에 노출.

구현 배선: `src/infrastructure/composition.py`, `.env.example`의 `CHECKPOINT_RETENTION_DAYS`·`CHECKPOINT_RETENTION_BATCH_SIZE`

센서: `test/unit/runtime/test_checkpoint_retention.py`, `test/security/test_checkpoint_retention_pg.py`, `test/unit/runtime/test_checkpoint_retention_composition.py`

### P2-3. Pending approval에 명시적 만료가 없었음 — 구현 변경 중, 루트 검증 대기

동시 작업 중인 구현은 frozen `PolicySnapshot`의 approval timeout을 기준으로 pending approval과 `waiting_approval` run을 한 transaction에서 `expired`/`timed_out`으로 닫고, approval-vs-expiry race에 단일 CAS winner를 강제한다. legacy/invalid timeout snapshot은 fail-closed 대상으로 설계됐다.

현재 후보 경로:

- `src/infrastructure/kernel/approval_expiry.py`
- `src/infrastructure/persistence/migrations/0049_hitl_approval_timeout.sql`
- `test/integration/test_hitl_approval_expiry_pg.py`
- `test/unit/runtime/test_hitl_approval_expiry_composition.py`

이 항목은 본 문서 작성 시점에 다른 작업자가 수정 중이다. **구현 완료나 GREEN으로 간주하지 않으며**, migration·race test·composition wiring을 루트 최종 게이트가 통과한 뒤에만 완료로 승격한다.

## 4. Sensitive observation restart 정책

Sensitive observation의 raw text는 process-local ephemeral cache에만 있고 checkpoint에는 authority metadata·opaque ref만 남는다. process가 observation 이후 재시작되어 raw text를 복원할 수 없으면 runtime은 재수집으로 우회하지 않고 sanitized failure로 종료한다.

이는 availability보다 privacy와 replay integrity를 우선하는 의도적 fail-closed 정책이다. 같은 fact를 다시 sensing하면 원 시점의 입력과 다를 수 있고, 원문을 checkpoint에 저장하면 consent·retention·erasure 경계를 위반할 수 있다.

Encrypted sensitive persistence는 다음 외부 결정이 모두 확정되기 전까지 의도적으로 deferred다.

- 정보주체 동의 및 목적 제한.
- 데이터 종류별 retention/삭제 SLA.
- KMS 소유자, key rotation, tenant별 key scope, 복구·폐기 절차.
- checkpoint backup·replica·trace까지 포함한 암호화/삭제 증거.

따라서 현재 남는 운영 trade-off는 “sensitive observation 처리 중 process restart 시 해당 run 재시도 대신 실패”다. 이 실패율이 SLO를 위협한다는 실제 측정이 생기고 위 거버넌스가 확정될 때만 encrypted persistence를 추가한다.

## 5. 검증 증거

아래는 이 감사 과정에서 이미 확인된 결과만 적는다. 서로 다른 시점의 targeted run을 합산해 하나의 최종 suite 수치로 만들지 않는다.

| 명령/범위 | 확인 결과 | 의미 |
|---|---|---|
| `pytest -q test/unit/test_checkpointer_setup.py` | 10 passed | strict serializer와 연결 실패 정책 |
| `pytest -q test/integration/test_graph_checkpointer_durable.py test/security/test_checkpoint_tenant_isolation.py` | 13 passed | durable round-trip와 tenant isolation |
| PII checkpoint targeted integration selection | 44 passed | raw/digest 비저장과 restart fail-closed |
| PII/security targeted selection | 90 passed | model/checkpoint privacy 경계 |
| golden shadow/eval promotion PostgreSQL selection | 18 passed | shadow checkpoint safety와 promotion boundary |
| outer lease targeted selection | 40 passed | renew/fencing/lost-lease 동작 |
| timing/config/deploy targeted selection | 54 passed | provider→inner→lease→tick window 정합 |
| quota PostgreSQL targeted selection | 26 passed | quota denial이 global live cap을 고갈시키지 않음 |
| `pytest -q test/integration/test_graph_driver.py test/integration/test_capability_graph.py test/integration/test_golden_shadow_checkpoint_safety.py` | 51 passed | replay 없이 persisted safe failure 종료 |
| `pytest -q -m readiness` | 36 passed | technical readiness 센서; 독립 LAB 검수는 별도 |
| `pytest -q -m e2e_loop` | 13 passed | capability loop 회귀 |
| `ruff check src test` | GREEN | Python lint |
| `mypy src` | GREEN, 236 source files | static type gate |

`targeted selection`으로 표시한 행은 루트/작업자 세션에서 pass 수를 확인했지만 이 문서에 exact argv가 보존되지 않은 실행이다. 재현 명령인 것처럼 꾸미지 않고 결과의 범위만 기록했다.

### 루트 최종 게이트에서 갱신

위 targeted 결과 이후 checkpoint retention과 approval expiry 변경이 겹쳤다. 따라서 이전의 full `pytest -q` GREEN은 유용한 baseline이지만 **현재 worktree의 최종 acceptance evidence가 아니다**. 루트 작업자는 동시 변경이 멈춘 뒤 serial PostgreSQL 환경에서 full pytest, security, readiness, e2e loop, Ruff, mypy를 다시 실행하고 그 최종 결과를 `TESTING.md`와 PLAN 정본에 기록해야 한다. 이 감사 문서에는 미실행 결과나 예상 수치를 placeholder로 기록하지 않는다.

## 6. 최종 판정과 남은 조건

- 새 P0 finding은 없다.
- durable HITL, stable thread, outbox idempotency, Postgres/RLS checkpoint, strict serialization, PII-minimized state, typed retry, lease heartbeat, terminal retention은 LangGraph production BP와 정렬된다.
- approval expiry는 코드 후보가 존재하지만 루트 최종 검증 전까지 **pending verification**이다.
- sensitive observation restart 실패는 결함을 숨긴 fallback이 아니라 명시적인 privacy fail-closed 선택이다. encrypted persistence는 consent/retention/KMS 결정 전에는 추가하지 않는다.
- hosted production 완료 주장은 실제 GCP/Supabase/Secret Manager/외부 endpoint 설정과 rollout run evidence가 생길 때만 가능하다.

현재 판정은 **“코드 구조 conditional accept, production release evidence pending”**이다.
