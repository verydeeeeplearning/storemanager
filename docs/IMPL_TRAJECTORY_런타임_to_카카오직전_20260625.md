# 구현 Trajectory — 런타임 spine → 카카오 직전 (일회성 작업지시서)

> ✅ **완료 (2026-06-25)**: Phase 0.1(deps)·A(`/tick` spine)·D(OTel/LangSmith)·0.2(kp-db AGE)·C(OKF AGE 실어댑터)·B(실 LangGraph) 전부 머지(PR #28·#29·#30·#31). **카카오·POS STOP 경계 도달.** 다음=카카오/POS(외부·사람 게이트)·durable HITL(PostgresSaver)·capability별 그래프 매핑. 본 문서는 폐기 가능.

> **성격**: PLAN 문서가 아니다. "지금 → 카카오/POS 직전"까지의 **구체 구현 순서·파일·RED→GREEN·게이트**를 잇는 **일회성 work-order**다. 계약·소유권의 정본은 PLAN_27/34/32/29 + `ports.py`이며, 이 문서는 그 트랙을 *순서대로 실행*하기 위한 운영 노트다. 작업이 끝나면 PLAN_00 §1.1·PLAN_25에 결과를 반영하고 본 문서는 폐기 가능.
> **작성**: 2026-06-25 · **범위 경계**: 카카오 알림톡·POS는 **제외**(외부 채널/파트너 게이트 — PLAN_37 §3, PLAN_02 Phase 2).

---

## 0. 현재 사실 (코드 점검 2026-06-25)

| 항목 | 상태 | 근거 |
|---|---|---|
| `storeos-db` (State Plane, 5433) | ✅ 가동·도달 | `deploy/local/compose.yaml` storeos-db, 373 tests GREEN |
| `kp-db` (PG16+AGE+pgvector, 5432) | ⛔ **미기동**(연결 timeout) | compose `kp-db`(build ./kp-db) 존재하나 컨테이너 down |
| Checkpointer 포트 | ✅ **이미 구현** | `PostgresRunStateStore.{create,load,compare_and_set(CAS),checkpoint,checkpoints,consume_resume_nonce}` + `graph_runs`/`graph_checkpoints`(0003) |
| Outbox relay | ✅ **이미 구현** | `OutboxService.dispatch(scope, dispatcher)` + `outbox`(0003) |
| `/tick` 엔드포인트 | ❌ 없음 | `api/main.py`는 `/healthz`·`/readyz`만. 주석=PLAN_34 Phase 3 |
| RunQueue (DB-as-queue) | ⚠️ in-memory 계약만 | `deploy/contracts.InMemoryRunQueue`(claim_due·advance_tick) — Postgres 어댑터 부재 |
| langgraph / deepagents / langsmith | ❌ 미설치 | `pyproject` deps = fastapi·uvicorn·psycopg·openai 뿐 |
| opentelemetry | ✅ 설치됨 | `python -c import opentelemetry` OK |
| 활성 `awaiting_impl` RED | 0개 | `pytest -m awaiting_impl --collect-only` = 0 |

**핵심 통찰**: 런타임 spine의 어려운 절반(durable state machine·CAS·checkpoint·outbox)은 **이미 GREEN**이다. 남은 건 **(a) DB-as-queue RunQueue 어댑터 + (b) `/tick` 구동 핸들러 + (c) graceful drain**, 그리고 그 위에 **(d) 실 LangGraph 그래프**, **(e) OKF/AGE 실어댑터**, **(f) 관측성 real exporter**다.

---

## 1. Trajectory DAG (실행 순서)

```
Phase 0  의존성·로컬 인프라 설치 (설치 게이트 해제)
   ├─ 0.1 langgraph·langsmith·deepagents pyproject 추가 + uv lock
   └─ 0.2 kp-db(AGE) 컨테이너 build+up + EXTENSION age/vector  ──┐ (Phase C 선행)
                                                                  │
Phase A  /tick 런타임 spine  (PLAN_34 §3.2–3.7, PLAN_27 T1)       │  ← Phase 0.1 불요(순수 psycopg)
   ├─ A1 PostgresRunQueue 어댑터 (DB-as-queue, SKIP LOCKED)
   ├─ A2 /tick 핸들러 (claim→drive→checkpoint→outbox)
   ├─ A3 /readyz 확장 (checkpointer·queue probe) + graceful drain
   └─ A4 composition 배선 + readiness manifest entry
                                                                  │
Phase B  실 LangGraph 그래프  (PLAN_27 T6, deepagents)            │  ← Phase 0.1 + A
   ├─ B1 GraphDriverPort 어댑터 (langgraph StateGraph + checkpointer)
   └─ B2 capability 1종(MON-03 권장) 실 그래프 구동 e2e
                                                                  │
Phase C  OKF Knowledge Plane 실어댑터  (PLAN_32) ◀───────────────┘
   ├─ C1 kp-db 스키마(AGE graph + pgvector) 마이그레이션
   ├─ C2 OKFPort 어댑터 (search/view/propose_patch, cypher+vector)
   └─ C3 임베딩 provider(OpenAI) + capability 소비처 1종 연결
                                                                
Phase D  관측성 real exporter  (PLAN_29)   ← A 권장 선행(span 발생원)
   ├─ D1 OTel OTLP exporter 어댑터 (env-gated, no-op default)
   └─ D2 LangSmith tracer 배선 (LANGSMITH_TRACING on/off)

──────────── ⛔ STOP: 카카오 알림톡 · POS (PLAN_37 §3 / PLAN_02 Phase 2) ────────────
```

**권장 실행 순서**: 0.1 → A → D → 0.2 → C → B.
- A를 먼저(외부 의존 0, 즉시 가치=자율 루프). D는 A의 span을 실어 나르므로 A 직후.
- C(OKF)는 kp-db(0.2) 선행. B(실 LangGraph)는 가장 무겁고 deepagents 패턴 학습 필요 → 마지막.
- **각 Phase는 독립 PR**. RED→GREEN→REFACTOR + 품질게이트(`ruff`/`mypy`/`pytest -m "not awaiting_impl"`/`-m security`) 통과 후 다음.

---

## Phase 0 — 의존성·로컬 인프라 설치

### 0.1 런타임 의존성 추가
**파일**: `pyproject.toml` (dependencies), `uv.lock`
- `dependencies`에 추가: `langgraph>=0.2`, `langsmith>=0.1`, `deepagents` (버전은 context7/PyPI로 최신 확인 — AGENTS.md: 공식 API는 context7 MCP 우선).
- `uv lock` 재생성. 설치 검증: `python -c "import langgraph, langsmith, deepagents"`.
- ⚠️ 이 패키지들은 lazy import로만 사용(composition root). domain/application은 절대 import 금지(clean-arch 센서가 강제).
**게이트**: 없음(로컬 설치). **검증**: import OK + `pytest -m "not awaiting_impl"` 회귀 GREEN.

### 0.2 kp-db (AGE) 로컬 기동
**대상**: `deploy/local/compose.yaml` kp-db (image `storeos/kp-db:pg16-age-pgvector`, build `./kp-db`)
- `docker compose -f deploy/local/compose.yaml up -d kp-db` → 5432 노출.
- 접속 후 `CREATE EXTENSION IF NOT EXISTS age; CREATE EXTENSION IF NOT EXISTS vector;` 성공 확인.
- `.env.local` `KP_DATABASE_URL=postgresql://kp:kp@localhost:5432/kp` 도달 확인.
**게이트**: PLAN_32 "AGE 실설치 confirmation(P0)" — **로컬 기동·EXTENSION 성공이 이 confirmation을 충족**(운영은 GCE, PLAN_34 A.12 별도). 실패 시 Phase C 보류.

---

## Phase A — `/tick` 런타임 spine (외부 의존 0)

> 소유: PLAN_34 §3.2–3.7 (물리 배선) + PLAN_27 Task 1 (durable state 계약). 기존 `PostgresRunStateStore`·`OutboxService`를 재사용하고 **DB-as-queue claim**과 **`/tick` 패스**만 신설한다.

### A1. PostgresRunQueue 어댑터 (DB-as-queue)
**RED**: `test/integration/test_run_queue_pg.py` (mark `integration`)
- `test_claim_due_skips_locked_no_double_claim`: 두 워커가 동시에 claim → 같은 run 이중 claim 0 (SELECT … FOR UPDATE SKIP LOCKED).
- `test_visibility_timeout_reclaims`: lease 만료(`lease_expires_at < now()`) run은 다른 워커가 재claim.
- `test_advance_marks_done_or_requeues`: 부분 진행 → 다음 tick resume, 완료 시 status=completed.
- `test_tenant_isolated_claim`: claim은 RLS/explicit tenant 술어로 cross-tenant 0.
**GREEN**: `src/infrastructure/kernel/run_queue.py` — `PostgresRunQueue(conn_factory)`:
- `claim_due(worker_id, *, limit)`: `UPDATE graph_runs SET lease_owner=%s, lease_expires_at=now()+interval, run_version=run_version+1 WHERE run_id IN (SELECT run_id FROM graph_runs WHERE status IN ('queued','interrupted') AND (lease_owner IS NULL OR lease_expires_at<now()) ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT %s) RETURNING …` — `deploy.contracts.InMemoryRunQueue` 계약과 동일 시맨틱.
- `release`/`complete(run_id, termination_reason)`: status 전이(CAS=run_version, `compare_and_set` 패턴 재사용).
- service-role 경로(전역 워커) vs app role 선택은 composition. **claim은 lease 기반 멱등**.
**계약 정합**: `deploy.contracts.InMemoryRunQueue`가 fake, 본 어댑터가 real — fixture만 교체(HARNESS_PROTOCOL §5).
**게이트**: `ruff`/`mypy`/integration GREEN.

### A2. `/tick` 핸들러
**RED**: `test/integration/test_tick_endpoint.py` (FastAPI TestClient)
- `test_tick_claims_drives_checkpoints`: due run 1개 시드 → `POST /tick` → run 진행 + `graph_checkpoints`에 경계 기록 + 응답에 advanced run_id.
- `test_tick_idempotent_no_double_claim`: 연속 2회 `/tick`(동일 워커풀) → 같은 run 이중 처리 0.
- `test_tick_outbox_relay_one_pass`: pending outbox → `/tick` 1패스에서 멱등 dispatch(중복 0).
- `test_tick_wallclock_bounded_resumes`: step 한도 초과 시 부분 진행 체크포인트 후 종료, 다음 tick이 이어받음.
**GREEN**: `src/infrastructure/api/main.py` `POST /tick` 추가 + `src/infrastructure/runtime/tick.py` `run_tick(queue, driver, run_store, outbox, *, worker_id, max_runs, deadline)`:
1. `queue.claim_due(worker_id)` → 2. 각 run을 `driver.drive(run)`로 다음 interrupt/완료까지(Phase A는 **seam driver**=기존 kernel 한 스텝; Phase B에서 실 LangGraph로 교체) → 3. `run_store.checkpoint(...)` 경계 기록 → 4. `outbox.dispatch(scope, dispatcher)` 1패스 → 5. `queue.complete/release`.
- worker_id는 인스턴스 고유(env `HOSTNAME` 등). **OIDC 인증은 배포(PLAN_34 A) 단계 — 로컬은 무인증, 운영 헤더 검증 hook만 seam**.
**게이트**: integration GREEN + `pytest -m security`(cross-tenant claim 0) 유지.

### A3. `/readyz` 확장 + graceful drain
**RED**: `test/integration/test_graceful_drain.py`(기존 보강) + `test/readiness/`
- `test_readyz_probes_checkpointer_and_queue`: State DB·checkpointer 쿼리 가능·queue 도달 시 ready, 미도달 시 503.
- `test_sigterm_drains_then_checkpoints`: drain 신호 → `/readyz` 503 + 새 claim 중단 + 진행 중 run은 node 경계까지 후 checkpoint commit(미완은 큐에 durable).
**GREEN**: `composition.build_readiness_probe`에 checkpointer/queue probe 추가; `api/main.py` SIGTERM 핸들러 → `app.state.accepting_traffic=False`. (PLAN_34 §3.4·§3.5)
**게이트**: `pytest -m readiness` GREEN.

### A4. composition 배선 + readiness manifest
**GREEN**: `src/infrastructure/composition.py` `build_tick_runtime()` (queue·driver·run_store·outbox 조립, env DSN 분리: 테넌트 RLS=6543 pooler / checkpointer=5432 직결 — PLAN_34 §3.6). PLAN_28 readiness manifest에 `/tick` runtime entry 추가(active·passing).
**게이트**: 전체 `pytest -m "not awaiting_impl"` + `-m security` + `-m readiness` GREEN.

---

## Phase B — 실 LangGraph 그래프 (deepagents)

> 소유: PLAN_27 Task 6 (subagent/graph 실배선). Phase 0.1·A 선행. **handbook 2차 참조 필수**(deepagents subagent 설계 — AGENTS.md Harness Playbook). 공식 API는 context7 MCP로 라이브 검증.

### B1. GraphDriverPort 어댑터
**RED**: `test/integration/test_graph_driver_langgraph.py`
- `test_drive_runs_to_interrupt`: 그래프가 HITL interrupt 노드에서 멈추고 checkpoint 남김.
- `test_resume_from_checkpoint`: resume nonce 소비 후 같은 노드 재실행 안전(PLAN_27 CS-2).
- `test_termination_reason_recorded`: 완료/실패/interrupt별 `termination_reason` 기록.
**GREEN**: `src/infrastructure/runtime/graph_driver.py` — langgraph `StateGraph` + checkpointer(기존 `graph_checkpoints` 백킹 or langgraph Postgres saver를 어댑터로 래핑) 구현. Phase A의 seam driver를 이 어댑터로 교체(`/tick`은 포트만 의존).
**게이트**: integration GREEN + 기존 capability e2e 회귀 유지.

### B2. capability 1종 실 그래프 e2e (MON-03 권장)
**RED**: `test/e2e/test_mon03_graph_e2e.py` — 기업마당 수집(stub fetch)→매칭→초안→알림을 **실 LangGraph 그래프 + 실 PG checkpointer + /tick 구동**으로 통과.
**GREEN**: MON-03 use case들을 그래프 노드로 조립(context_loaded→plan→tool→reduce). deepagents subagent 경계는 handbook 패턴 따름.
**게이트**: e2e GREEN. ⚠️ 나머지 3 capability 그래프화는 후속(이 Phase는 1종 reference 구현으로 패턴 확립).

---

## Phase C — OKF Knowledge Plane 실어댑터 (PLAN_32)

> 소유: PLAN_32 v2.1 (OKFPort 실어댑터). Phase 0.2(kp-db+AGE) 선행. thin adapter 원칙(deep lock-in 금지, SPEC §6).

### C1. kp-db 스키마 마이그레이션
**GREEN**: `src/infrastructure/persistence/kp_migrations/0001_okf.sql` (kp-db 전용 DSN) — AGE graph(`SELECT create_graph('okf')`) + concept 노드/엣지 + `concept_embeddings`(pgvector `vector(1536)`, ivfflat/hnsw 인덱스) + tenant/workspace 컬럼(D4=workspace+RLS).
**게이트**: kp-db에 적용 성공 + 인덱스 생성.

### C2. OKFPort 어댑터
**RED**: `test/integration/test_okf_adapter.py` (kp-db 미가용 시 graceful skip)
- `test_search_hybrid`: 텍스트+vector 하이브리드 검색 → tenant/workspace 격리.
- `test_view_concept`: concept_id로 노드+관계 조회.
- `test_propose_patch_is_pendingwrite`: 직접 쓰기 0 — patch는 PendingWrite로만(승인 경유). R-tier 준수.
**GREEN**: `src/infrastructure/okf/age_adapter.py` — `OKFPort.{search,view,propose_patch}` cypher(AGE) + pgvector. propose_patch는 `pending_writes`로 staging(자동 commit 금지).
**게이트**: integration(kp-db) GREEN + `-m security`(cross-tenant/workspace 0).

### C3. 임베딩 provider + 소비처 연결
**GREEN**: OpenAI 임베딩 provider(composition, `OPENAI_API_KEY` env) + capability 1종(EXE-01 매뉴얼 or MON-03)에서 OKF 검색 소비. 임베딩 모델·차원은 PLAN_32 §0.4 진행중 결정 — 확정값 적용.
**게이트**: e2e GREEN. ⚠️ 임베딩/D3/D12 측정 확정은 사람 결정(PLAN_32) — 미확정 시 기본값+TODO.

---

## Phase D — 관측성 real exporter (PLAN_29)

> 소유: PLAN_29 (observability sink/exporter). opentelemetry 설치됨. env-gated — 미설정 시 no-op(테스트·로컬 안전).

### D1. OTel OTLP exporter 어댑터
**RED**: `test/integration/test_otel_exporter.py`
- `test_envelope_to_span_redacted`: `ObservabilityEnvelope` → OTLP span 변환 시 PII redaction 유지(PLAN_06 trace redaction).
- `test_exporter_noop_without_endpoint`: `OTEL_EXPORTER_OTLP_ENDPOINT` 미설정 시 no-op(예외 0).
**GREEN**: `src/infrastructure/observability/otel_exporter.py` — `domain/services/observability.py`의 envelope를 OTLP로. composition에서 endpoint env 주입.
**게이트**: integration GREEN + trace redaction 보안 회귀 유지.

### D2. LangSmith tracer 배선
**RED**: `test/integration/test_langsmith_tracer.py`
- `test_tracing_off_no_calls`: `LANGSMITH_TRACING` off → 클라이언트 호출 0.
- `test_run_metadata_minimal`: run_id/tenant/termination_reason 최소 필드만(PII 제외).
**GREEN**: `src/infrastructure/observability/langsmith_tracer.py` (`LANGSMITH_API_KEY` env, 기본 off). 운영 project/RBAC는 사람 결정(완료=store-os-prod/dev).
**게이트**: integration GREEN. ⚠️ 실 전송 검증은 운영 project 콘솔 셋업(사람) 후.

---

## 2. STOP 경계 (이번 trajectory 제외)
- **카카오 알림톡**: 비즈니스 채널·템플릿 심사·비용 = 외부/사람 게이트(PLAN_37 §3). 파일럿 개방 범위=근무·출퇴근·업무지시 3종. NotifyPort 채널 정책 seam은 Phase D 무관하게 별도.
- **POS(토스플레이스)**: 수수료/연동 절차(PLAN_02 Phase 2).
- **Cloud Run/Scheduler/Supabase Seoul 실 rollout**: 배포 사인오프(PLAN_34) — 본 trajectory는 로컬까지.

---

## 3. 완료 후 반영 (trajectory 종료 시)
- PLAN_00 §1.1: PLAN_27(T1/T6 실배선)·PLAN_32(OKF 실어댑터)·PLAN_29(exporter)·PLAN_34(`/tick` 로컬) implementation_status 갱신.
- PLAN_25: ▶다음 포인터를 "카카오·POS(외부 게이트)"로 이동.
- TESTING.md: 신규 테스트(run_queue·tick·graph_driver·okf·otel·langsmith) 매핑 추가.
- 본 문서 폐기 또는 `_done` 마킹.

## 4. 공통 규약 (전 Phase)
- TDD: RED→GREEN→REFACTOR. domain 외부의존 0 · application은 `ports.py`만 · DI는 composition root만(clean-arch 센서 강제).
- 신규 포트(GraphDriverPort 등) = 단일 PR 동기화(`ports.py` + `test_runtime_contracts.py` sentinel).
- 시크릿은 env 전용, 커밋/출력 금지. 외부 라이브러리는 lazy import(composition).
- 각 Phase = 독립 브랜치→PR→main. 게이트 전부 통과 후 머지.
