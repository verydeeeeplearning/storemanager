# 구현 계획 — PLAN_34 Production Runtime Deployment Topology

**My Shop Manager · Durable Runtime Contract → 물리 배포 토폴로지 Overlay**

| 항목 | 내용 |
|---|---|
| 문서 | Deployment topology / infrastructure 배포 계약 overlay |
| 상태 | Proposed Overlay — Local Contract GREEN / Real Rollout Pending Sign-off |
| 작성일 | 2026-06-24 |
| 입력 | 멀티뷰포인트 아키텍처 리뷰(런타임·SRE·보안·실용 4렌즈) + 사용자 확정 결정 3종 |
| 대상 | PLAN_25 WBS, PLAN_27 runtime contract, PLAN_28/29 overlay, PLAN_06 readiness, PLAN_08 Phase 2 ops |
| 성격 | 기존 계획을 대체하지 않는 **배포 토폴로지 grounding overlay**. 런타임 메커니즘 미소유 |
| 규약 | 전역 CLAUDE.md Feature Planning & TDD Protocol + Clean Architecture + `HARNESS_PROTOCOL.md` |

> **핵심 판단**: PLAN_26~29는 *런타임 행동 계약*(durable run state machine, gateway, snapshot, trace sink)을 정의하지만, 그 계약이 **어떤 컨테이너·호스트·구동 메커니즘으로 물리 배포되는지**는 어느 문서도 소유하지 않는다. PLAN_34는 그 공백 — Docker·Cloud Run/Scheduler·Supabase·`/tick`·health/drain·DB-as-queue·CI/CD(Discord)·secrets injection **+ 지식 플레인(OKF/RAG-Anything) 배포 토폴로지** — 만 소유한다. 런타임 메커니즘은 PLAN_27, control-plane vocab은 PLAN_28, sink는 PLAN_29, privacy/readiness는 PLAN_06, Phase 2 tenant ops는 PLAN_08, **지식 플레인의 어댑터/검색/인입 *메커니즘*은 PLAN_32**가 계속 소유한다(PLAN_34는 그 *물리 배선*만).

---

## 0. 결론 / 포지셔닝

### 0.1 PLAN_34가 소유하는 것 (deployment topology only)

| 영역 | 소유 항목 |
|---|---|
| 컨테이너 | `web`(Next.js)·`api`(FastAPI+driver) 2종 빌드 단위, uv 멀티스테이지 Dockerfile, 로컬 compose |
| 구동 메커니즘 | Graph Driver(asyncio) + **Cloud Scheduler → `/tick`** 으로 자율·주기 루프 구동 (scale-to-zero 유지) |
| 큐 | **DB-as-queue** (`run queue` 테이블 + `FOR UPDATE SKIP LOCKED`) — 브로커 없이 claim 멱등 |
| 가용성 | liveness/readiness 분리, node 경계 graceful drain, rolling 배포 |
| 배포 대상 | Cloud Run(`web`·`api`) + Cloud Scheduler + Supabase(managed Postgres) **+ 지식 플레인 DB(self-host PG16+AGE+pgvector) + Ingest Job(Cloud Run Job)** |
| 시크릿 | 런타임 주입(이미지 비-bake), `service_role` 배포 레벨 격리 |
| 지식 플레인 배포 | OKF/RAG-Anything **물리 배선**: self-host PG+AGE+pgvector(운영 DB와 분리)·인입 worker compute·egress-0 VPC·모델 호스팅 배치. *어댑터/검색/격리 메커니즘은 PLAN_32 소유* (§2.6·A.12) |
| **관측 싱크 배포** | **self-host Langfuse 물리 배선**(D34-11): web/worker + PG·ClickHouse·Redis·S3호환 스토리지, in-region, api에서 도달 가능한 주소. *envelope·redaction·retention 메커니즘은 PLAN_29 소유* (A.13) |
| CI/CD | uv 빌드·테스트 게이트 파이프라인 + Discord 알림(webhook) + 배포 게이트 |

### 0.2 PLAN_34가 위임하는 것 (mechanism 미소유)

| 위임 대상 | 소유 권한 |
|---|---|
| PLAN_27 | durable run state machine, `ToolPolicyGateway`, approval/outbox **atomicity 계약**, `ModelGatewayPort`, C5 GUC/JWT RLS 정책, subagent lifecycle, interrupt resume 재실행 안전성(CS-2) |
| PLAN_28 | static registry vocab, `PolicySnapshotRef`, readiness manifest schema |
| PLAN_29 | Langfuse/OTel sink **계약**, `ObservabilityEnvelope`, retention/redaction 운영. ⚠️ *싱크가 self-host로 바뀌면서 **물리 배포**는 PLAN_34로 넘어왔다* — D34-11·A.13 |
| PLAN_06 | PII data classification, trace redaction substance, cost model, autonomy guardrails, readiness threshold |
| PLAN_08 | Phase 2 tenant quota, full control plane, KEDA/canary 자동화 |
| PLAN_32 | OKF/RAG-Anything **어댑터·검색·인입·테넌트격리 메커니즘**(OKFPort, LightRAG 배선, 4스토어 lifecycle, egress-0 모델 콜백, citation). PLAN_34는 그 *물리 배포 토폴로지*만(A.12) |
| SPEC / `ports.py` | 계약 권위(행동·시그니처). PLAN_34는 *배선*만, 계약 *정의*는 안 함 |

> 충돌 시 위 위임 대상이 이긴다(`HARNESS_PROTOCOL.md §0` Store OS wins). PLAN_34는 advisory가 아니라 *배포 실현*이지만, 계약을 재정의하지 않는다.

### 0.3 확정 결정 (2026-06-24~25 사용자 sign-off)

| ID | 결정 | 영향 |
|---|---|---|
| D34-1 | **자율·주기 실행** — 에이전트 루프(MON-03·EXE-01·PEO-01·MON-02)는 사용자 미관여 상태에서 주기 구동 | Graph Driver + `/tick` 필수, SSE는 보조 |
| D34-2 | **Cloud Run + Cloud Scheduler + Supabase** — scale-to-zero 유지, Scheduler가 `/tick` 주기 호출 | §3.2·§3.4·Phase 4 |
| D34-3 | **DB-as-queue (Phase 1)** — Redis/SQS 미도입, Postgres가 큐·체크포인트·DB 단일 의존 | §3.3, §8 트리거 |
| D34-4 | **Discord = notify-only** — 빌드/배포/장애 알림 + HITL 딥링크만. 승인 표면 아님 | §0.1·§3.7·Phase 5 |
| D34-5 | ~~**데이터 리전 = 서울(ap-northeast-2)**~~ → 🔴 **번복됨: 도쿄(ap-northeast-1)** (2026-08-15, 태환 · PLAN_25 W0.6-a). 실 프로젝트 pooler가 `aws-0-ap-northeast-1`이고, 빈 프로젝트 상태에서 서울 재생성을 **권고받고도** 도쿄로 진행하기로 명시 판단했다. ⚠️ 이 번복이 D34-5의 근거("국내 거주")를 무효화한다 — PII가 국외에 놓이므로 **PIPA 국외이전 근거(W0.4)가 필수 입력으로 승격**된다 | A.8·Risk(PIPA)·PLAN_25 W0.6-a |
| D34-6 | **환경 = prod 단일 + PR preview** — 2개 매장 파일럿. staging은 트래픽 증가 시 도입(§8) | Phase 4·§8 |
| D34-7 | **prod 배포 = 자동(gate 통과 시 main→prod)** — 창업자 선택. 게이트 + `/readyz` smoke + graceful drain이 리스크 완충 | Phase 5·A.9 |
| D34-8 | **checkpoint 테넌트 격리 = tenant-prefixed thread_id**(`{tenant}:{run_id}`, app-enforced fail-closed, 구현 `graph_driver.py:_thread_id`·`d7f6297`). checkpoint 테이블은 라이브러리 관리(tenant_id 컬럼 없음)라 DB-RLS는 **`thread_id LIKE '{tenant}:%'` prefix 술어 정책으로 실매장 PII 전 추가**(방어심도 follow-up, A.11 검증) | §3.6·PLAN_27 T5·A.11 |
| D34-9 | **지식 플레인 graph store = self-host PG16 + Apache AGE + pgvector (AGE GO)** — 운영 Supabase DB와 **분리된 전용 DB**. Cloud SQL은 AGE 미지원 → GCE VM/컨테이너 self-host, 직접연결(5432, session mode). LightRAG 4스토어(KV·Vector·Graph·DocStatus) 단일 PG 공존. workspace 앱레벨 격리(fail-closed, PLAN_32 D3). ⚠ AGE 실설치 검증은 P0 confirmation gate로 잔존(설계는 GO 고정) | A.12·PLAN_32 §1.3·§1.4 |
| D34-11 | **트레이스 싱크 = self-host Langfuse (2026-08-15 개정)** — 평가·관측 단일 싱크. hosted LangSmith 목적지를 접었다(*싱크가 둘이면 국외이전 표면이 두 배*, AGENTS.md §5). ⚠️ **이 결정이 PLAN_34의 footprint를 바꿨다**: 예전 싱크는 시크릿 한 줄(`LANGSMITH_API_KEY`)이면 끝이었으나, self-host는 **배포해야 하는 서비스**다(web·worker + PG·ClickHouse·Redis·S3호환). 이 행이 없던 동안 PLAN_34에는 Langfuse 언급이 0건이었다 — 결정은 AGENTS.md에 착지했는데 그 결과를 떠안는 계획서가 몰랐다 | A.13·§2·§5 |
| D34-10 | **지식 플레인 인입 = Cloud Run Job(비동기, outbox 트리거)** — MinerU `backend=pipeline`(CPU 시작·GPU 옵션, 완전 로컬). **임베딩·rerank = 서울 in-VPC 관리형 엔드포인트**(self-host HTTP 또는 Vertex AI asia-northeast3, ModelGateway 경유, 2026-06-25), VLM=ModelGateway. scale-to-zero api와 분리, **통제 밖 egress 0(in-region·DPA·VPC connector)**. 읽기/검색은 api in-process OKFPort | A.12·PLAN_32 §1.2·§1.5·PLAN_27 T6 |

---

## 1. 핵심 원칙 — Durability in the data layer, stateless compute

> **내구성은 데이터층(Supabase Postgres)에, 컴퓨트층(컨테이너)은 stateless·교체가능하게.**

이 한 줄이 "AI 런타임 정교함(PLAN_27)"과 "2인 팀 운영 현실"을 화해시킨다. correctness(HITL resume·outbox 멱등·tenant 격리)는 PLAN_27 계약대로 **DB에** 박히므로, 컴퓨트 토폴로지를 가장 단순한 형태(컨테이너 1종에 driver 내장, managed 호스트, 브로커 0)로 출시할 수 있고, 나중의 worker fleet 분리는 **재설계가 아니라 배포 설정 변경**이 된다. 컨테이너를 언제 죽여도 안전한 이유는 resume 시 마지막 super-step부터 재실행되고(PLAN_27 CS-2), 모든 부작용이 멱등키/outbox 뒤에 있기 때문이다.

---

## 2. Target Topology (Launch)

```
                 ┌─────────────┐
   사장님 ─HTTPS─▶│    web      │  Cloud Run (stateless, scale 0..N)
 (브라우저/       └──────┬──────┘  Next.js: 대시보드 + 매직링크 모바일웹
  모바일웹)             │ JWT
                       ▼
        ┌────────────────────────────────────────┐
        │  api  (Cloud Run, FastAPI async)         │  min=0, Scheduler가 깨움
        │  ┌────────────────────────────────────┐  │
        │  │ HTTP: auth · CRUD · enqueue · SSE   │  │
        │  ├────────────────────────────────────┤  │      ┌─ LangGraph active + deepagents planned
        │  │ Graph Driver (asyncio)              │──┼─────▶│  ToolPolicyGateway (PLAN_27)
        │  │  · /tick: due/resumable run 구동    │  │      │  ModelGatewayPort  (PLAN_27)
        │  │  · SSE: 사용자 watch 시 스트리밍     │  │      └────────┬──────────
        │  ├────────────────────────────────────┤  │               ▼
        │  │ Outbox Relay (tick 내 1 패스)        │  │       LLM provider (Anthropic …)
        │  └────────────────────────────────────┘  │
        │  GET /healthz (live) · GET /readyz (ready)│
        └──────────────┬─────────────────────────┘
                       │ tenant JWT / set_config(LOCAL) — 트랜잭션 경계 (PLAN_27 T5)
                       ▼
        ┌────────────────────────────────────────┐
        │  Supabase Postgres (managed)            │  ◀── 모든 durability
        │   · RLS 도메인 테이블                    │
        │   · LangGraph checkpointer (resume 원천) │
        │   · outbox (idempotency key · DLQ)       │
        │   · run queue (FOR UPDATE SKIP LOCKED)   │
        └────────────────────────────────────────┘

  Cloud Scheduler ──(OIDC 인증)──▶ POST /tick   (예: 1분 주기)  ※ 자율 루프 구동원
  Discord  ◀── webhook : 빌드/배포/장애 알림 + HITL 딥링크 ONLY (승인 표면 아님)
  Secrets : Cloud Run secret 참조(런타임 주입) · service_role 별도 격리 서비스계정

  api ──OTLP/HTTP(redacted span)──▶ Langfuse (self-host, in-region)   ※ D34-11 · A.13
        · 목적지 = OTEL_EXPORTER_OTLP_ENDPOINT (인증은 LANGFUSE_* 에서 파생)
        · ⚠️ localhost 불가 — Cloud Run에서 localhost는 그 컨테이너 자신이다
```

**움직이는 부품: 컨테이너 2종 + Supabase + Scheduler + Discord webhook + 관측 싱크(self-host Langfuse).** 브로커·worker fleet·k8s 없음. PLAN_26 §0.2(HPA/KEDA·canary는 Phase 2)와 정합.

---

## 3. 컴포넌트 계약

### 3.1 컨테이너 단위
- `web`: Next.js, 완전 stateless, JWT를 백엔드로 전달. scale 0..N 자유.
- `api`: FastAPI(async). HTTP 처리 + Graph Driver + Outbox Relay를 **한 프로세스**에 둔다(Launch). LLM 호출이 IO-bound(await)이므로 async 동시성이 다수 run을 한 인스턴스에서 처리. 분리 트리거는 §8.

### 3.2 Graph Driver + `/tick` (자율 루프 구동 — D34-1/D34-2)
- `POST /tick`: Cloud Scheduler가 OIDC 인증으로 주기 호출. 한 패스에서 (a) `run queue`의 due/resumable run을 claim, (b) 각 run을 다음 interrupt 또는 완료까지 그래프 구동, (c) Outbox Relay 1 패스 실행.
- scale-to-zero를 유지하면서 자율 루프가 멈추지 않게 하는 핵심. `/tick`은 **멱등**(같은 run 중복 claim 금지 §3.3)이고 wall-clock 상한 내에서 종료(다음 tick이 이어받음 — 부분 진행도 체크포인트에 durable).
- SSE 스트리밍은 사용자가 실시간으로 보는 run에만(보조 경로). 연결 끊겨도 체크포인트가 진실원천이라 재연결 시 resume.

### 3.3 DB-as-queue (D34-3)
- `run queue` 테이블에 `claim`은 `SELECT … FOR UPDATE SKIP LOCKED LIMIT n` + 상태 전이(트랜잭션). 동시 tick/인스턴스가 같은 run을 잡지 않음 → **at-least-once + 멱등키**가 안전망(exactly-once는 추구하지 않음, PLAN_27 outbox와 정합).
- 가시성 타임아웃(claim 후 미진전 run 회수)·재시도 카운트·DLQ 컬럼. 실제 outbox **atomicity 계약은 PLAN_27 Task 3 소유** — 여기선 *구동/claim 배선*만.

### 3.4 Health checks
- `GET /healthz` (liveness): 프로세스 생존만. 의존성 검사 금지(의존성 죽었다고 컨테이너 재시작하면 thundering).
- `GET /readyz` (readiness): Supabase 도달 + checkpointer 쿼리 가능 + ModelGateway 설정 로드. 실패 시 트래픽 제외. Cloud Run 헬스 프로브에 연결.

### 3.5 Graceful drain
- SIGTERM 수신 → `/readyz` 503 전환(새 트래픽·새 claim 중단) → **현재 node 경계까지만** 진행 후 체크포인트 commit → 종료. 미완 run은 큐에 durable로 남아 다음 인스턴스/tick이 resume. interrupt 노드 resume 재실행 안전성은 PLAN_27 CS-2가 보장.

### 3.6 Secrets + service_role 격리 (배포 레벨)
- 모든 시크릿은 Cloud Run secret 참조로 **런타임 주입**, 이미지에 bake 금지. 로테이션 가능.
- `service_role` 키(RLS 우회)는 사용자-컨텍스트 경로에서 물리 분리: 일반 작업은 anon+JWT(RLS 적용) 경로, 시스템 작업만 별도 좁은 모듈/서비스계정. 정책 substance는 PLAN_27 T5·PLAN_08.
- **2개 DB 연결 경로 분리(검증 A.11)**: ① 테넌트 RLS 질의 = transaction-mode 풀러(6543) + `set_config(...,true)` LOCAL GUC. ② LangGraph checkpointer = session-mode/직결(5432) — psycopg prepared/pipeline이 풀러 transaction mode와 충돌하기 때문.
- **checkpoint 테넌트 격리(D34-8 구현)**: checkpoint 테이블엔 tenant_id 컬럼이 없으므로 `thread_id`를 **tenant-prefixed**(`{tenant_id}:{run_id}`)로 발급한다. **현재 = app-enforced prefix 격리**(`graph_driver.py:_thread_id`, fail-closed; security 회귀 가드 `d7f6297`). **prefix 기반 RLS 정책**(`thread_id LIKE '{tenant}:%'`, PLAN_27 T5 범위)은 **미배선 — 실매장 PII 전 추가할 방어심도 잔여**(checkpoint 테이블은 라이브러리 관리라 ALTER 정책 필요).

### 3.7 Outbox Relay
- `/tick` 패스 내 1회 실행: pending outbox를 멱등 dispatch, 실패는 재시도/DLQ. Discord 발송도 이 경로(알림 only).

---

## 4. Architecture (Clean Architecture 레이어 매핑)

| 레이어 | 이 PLAN의 컴포넌트 | 책임 |
|---|---|---|
| Domain | (없음 — 계약은 PLAN_27 `ports.py` 소유) | — |
| Application | (없음 — use case는 capability PLAN 소유) | — |
| Infrastructure | `/tick`·`/healthz`·`/readyz` 핸들러, Graph Driver 배선, DB-queue claim 어댑터, Outbox Relay 구동, composition root 시크릿 주입 | 외부 배선·구동. 포트 구현체 조립 |
| Frameworks/Ops | Dockerfile, compose, Cloud Run/Scheduler 설정, CI/CD yaml | glue·배포 |

> PLAN_34는 거의 전적으로 **infrastructure + composition root + ops**다. domain/application에 코드를 넣지 않는다(종속규칙은 `test/harness/test_clean_arch_boundaries.py`가 강제). driver는 `ports.py` 포트에만 의존.

---

## 5. Dependencies

### 착수 전 선행
- [ ] PLAN_27 Task 1(Durable Runtime State Machine) 계약 동결 — checkpointer/state 계약이 있어야 driver 배선 가능
- [ ] PLAN_27 Task 3(Approval/Outbox atomicity) 계약 — relay 구동의 대상
- [ ] PLAN_27 Task 5(C5 RLS) 계약 — tenant 전파 배선의 대상
- [ ] `ports.py`에 `ModelGatewayPort`·`ToolPolicyGateway` 표면 존재(PLAN_26 Wave 2 — 완료)

### 외부 의존
- uv (의존성·lockfile), Docker, Cloud Run, Cloud Scheduler, Supabase(Postgres + `langgraph-checkpoint-postgres` 또는 동등), Discord webhook
- **self-host Langfuse 스택**(D34-11·A.13): `langfuse/langfuse:3` + `langfuse-worker:3` + PG·ClickHouse·Redis·S3호환 스토리지. **로컬은 `deploy/local/langfuse/compose.yaml`로 기동 검증 완료**(2026-08-16) — 잔여는 in-region 호스팅뿐

---

## 6. Test Strategy

**TDD 원칙**: 배포 계약도 테스트 가능한 형태로 RED 먼저. 인프라는 계약(엔드포인트 동작·멱등성·drain 행동)으로 검증한다.

| Test Type | 대상 | 위치 |
|---|---|---|
| Unit | `/tick` claim 멱등(같은 run 중복 claim 0), readiness 의존성 반영, drain 시 새 claim 중단 | `test/unit/deploy/` |
| Integration | tick 다중 인스턴스 동시 claim race(SKIP LOCKED), outbox relay 재시도→DLQ, 부분 진행 후 다음 tick resume | `test/integration/test_tick_driver.py` |
| Security | service_role 경로 분리(사용자 경로에서 service_role 미사용), 시크릿 trace 미노출 | `test/security/` (PLAN_27 T5·PLAN_06와 정합) |
| Readiness | `/healthz`·`/readyz` 존재·계약, drain 안전성 | `pytest -m readiness` |
| Build | Dockerfile `uv sync --frozen` 재현성, 이미지 non-root·시크릿 비-bake | CI 단계 |

> 2026-06-25 기준 로컬 계약 테스트는 materialized GREEN이며 신규 RED 스텁은 없다. 실제 Cloud Run/Scheduler/Supabase rollout 중 새 테스트가 추가되면 `@pytest.mark.awaiting_impl("PLAN_34 Phase/Task …")`로 출처를 단다(`HARNESS_PROTOCOL.md §2`).

---

## 7. Implementation Phases

### Phase 1: uv 멀티스테이지 Docker + 로컬 compose
**Goal**: 재현 가능한 빌드. **Status**: Local contract GREEN / real Docker artifact pending
- RED: `test/unit/deploy/test_build_contract.py` — 이미지가 non-root, `uv.lock` frozen, 시크릿 비-bake임을 메타로 검증(또는 CI 단계 스크립트 계약).
- GREEN: `api`/`web` 멀티스테이지 Dockerfile(builder: `uv sync --frozen --no-dev` → runtime: `.venv`만 복사, `UV_COMPILE_BYTECODE=1`), `compose.yaml`(api+web+local postgres), `.python-version` 핀.
- REFACTOR: 레이어 캐싱(pyproject+lock 먼저 복사), 공통 base 추출.
- **QG**: 빌드 성공, 이미지 스캔(Trivy) 게이트, non-root 확인, `uv sync --frozen` 드리프트 0.

### Phase 2: Health/Readiness + Graceful drain
**Goal**: 안전한 교체. **Status**: Local contract GREEN / real handler wiring pending
- RED: liveness는 의존성 미검사, readiness는 Supabase/checkpointer/ModelGateway 미도달 시 503, SIGTERM 후 새 claim 중단을 검증하는 실패 테스트.
- GREEN: `/healthz`·`/readyz` 핸들러, SIGTERM 핸들러(readyz 503 → node 경계 commit → exit).
- REFACTOR: 프로브 타임아웃·의존성 검사 캐싱.
- **QG**: drain 중 in-flight run 손실 0(큐에 durable), readiness가 의존성 반영, Clean Arch 종속규칙 통과.

### Phase 3: `/tick` Graph Driver + DB-as-queue claim 멱등 (자율 루프)
**Goal**: 자율·주기 구동. **Status**: Local contract GREEN / real scheduler+DB adapter pending
- RED: 동시 tick 2개가 같은 run을 claim하지 않음(`FOR UPDATE SKIP LOCKED`), 부분 진행 후 다음 tick이 체크포인트에서 resume, 가시성 타임아웃 run 회수, 중복 outbox dispatch 0(멱등키).
- GREEN: `POST /tick` 핸들러, `run queue` claim 어댑터(포트 구현), driver 루프(due/resumable → 다음 interrupt/완료까지), outbox relay 1 패스.
- REFACTOR: claim 배치 크기·wall-clock 상한 튜닝, relay 백오프.
- **QG**: claim race 테스트 green, at-least-once+멱등 검증, outbox atomicity는 PLAN_27 T3 계약 준수(재정의 금지).

### Phase 4: Cloud Run + Scheduler + Supabase + 관측 싱크 배포 + secrets injection
**Goal**: 운영 환경 1개. **Status**: Local security contract GREEN / real Cloud Run rollout pending
- RED: 배포 후 smoke — `/readyz` 200, Scheduler `/tick` 호출이 due run을 구동, 시크릿이 런타임 주입(이미지 grep 0), service_role 경로 분리 검증. **+ 트레이스 싱크 도달성 smoke**: span 1건 push → Langfuse에서 조회 성공(§A.13 — readiness는 주소 *존재*만 보므로 도달성은 여기서만 잡힌다).
- GREEN: Cloud Run 서비스 2종(`web`·`api`, min-instances=0), Cloud Scheduler 잡(OIDC → `/tick`, 주기), Supabase 연결(풀러 transaction mode + `set_config` LOCAL), Cloud Run secret 참조 배선, service_role 전용 서비스계정, **self-host Langfuse 스택(A.13) + `OTEL_EXPORTER_OTLP_ENDPOINT`/`LANGFUSE_*` 주입**.
- REFACTOR: tick 주기·동시성 상한·풀 크기 상한 튜닝.
- **QG**: 자율 루프가 scale-to-zero에서도 구동, cross-tenant 0(`pytest -m security`), 시크릿 비-노출, rollback 경로(직전 리비전) 존재, **싱크 smoke 통과**(미통과 시 trace readiness는 fail-closed 유지).

### Phase 5: CI/CD 파이프라인 + Discord 알림 + 배포 게이트
**Goal**: 머지→배포 자동화 + 가시성. **Status**: Local contract GREEN / real workflow pending
- RED: 파이프라인이 `ruff`/`mypy`/`pytest -m "not awaiting_impl"`/`pytest -m security` 실패 시 배포 차단, Discord 알림 페이로드 계약(빌드/배포/장애), webhook 시크릿 env-only.
- GREEN: CI 워크플로(uv 캐시 → 게이트 → 이미지 빌드/스캔 → Cloud Run 배포 → smoke), Discord webhook 알림 단계(성공/실패/장애 + HITL 딥링크), 배포 게이트(게이트 실패 시 promote 차단).
- REFACTOR: 캐시 최적화, 알림 noise 축소(요약).
- **QG**: 게이트 실패가 배포를 막음(증거), Discord는 알림 only(승인 표면 아님 — 보안 비양보), 시크릿 env-only, 미러 센서/clean-arch 통과.

---

## 8. Evolution Triggers (지금 안 함 + 도입 트리거)

| 미루는 것 | 도입 트리거 | 근거 |
|---|---|---|
| `api` ↔ worker 컨테이너 분리 | 백그라운드 run이 API p95 지연 침해 / tick이 wall-clock 내 큐를 못 비움 | durability가 DB에 있어 *설정 변경*으로 분리 |
| 전용 broker(Redis/SQS) + KEDA | DB-queue 경합·polling 비용 과다 / 큐깊이 스케일 필요(테넌트 수십~수백) | PLAN_26 §0.2 Phase 2 |
| 상시 worker(min-instances≥1) | tick 지연 민감 루프 등장 / Scheduler 주기로 SLA 미달 | D34-2는 scheduler로 시작 |
| blue/green·canary 자동화 | 무중단이 *비즈니스* 요구 | PLAN_26·PLAN_11 Phase 2 |
| 멀티리전·독립 ModelGateway 서비스 | 규모/팀 공유 | PLAN_08 |
| 체크포인트 스키마 마이그레이션 도구 | state 스키마 호환 깨는 변경 | 그 전엔 incompatible 배포 전 in-flight drain |

> 미룬 항목은 silent cap이 아니라 **트리거를 명시**한다. 트리거 도달을 `pytest -m readiness`/관측 지표로 감지.

---

## 9. Risk Assessment

| Risk | P | I | Mitigation |
|---|---|---|---|
| scale-to-zero로 자율 루프 정지 | Med | High | Cloud Scheduler `/tick` 주기 호출(D34-2). 또는 min-instances=1 fallback |
| 풀러 transaction mode에서 RLS tenant 누수 | Med | Crit | `set_config(LOCAL)` 트랜잭션 경계 강제 + `pytest -m security` race 시나리오(PLAN_27 T5) |
| tick 중복 claim/중복 부작용 | Med | High | `FOR UPDATE SKIP LOCKED` + 멱등키 + outbox atomicity(PLAN_27 T3) |
| 단일 컨테이너 과부하 | Low | Med | async IO-bound라 여유. §8 분리 트리거로 감지 |
| 계약 중복/충돌(PLAN_27과) | Med | Med | PLAN_34는 *배선*만, 계약 재정의 금지(§0.2). 충돌 시 PLAN_27 wins |
| 시크릿 이미지 bake/로그 노출 | Low | Crit | 런타임 주입 + CI grep 게이트 + trace redaction(PLAN_06) |

---

## 10. Rollback Strategy

- **Phase 1~3 실패**: 코드/Dockerfile 되돌림. 런타임 무영향(미배포).
- **Phase 4 실패**: Cloud Run 직전 리비전으로 즉시 롤백(트래픽 전환). 큐/체크포인트는 durable이라 데이터 손실 없음. **단** 체크포인트 state 스키마를 깨는 배포였다면 구버전이 신규 체크포인트를 못 읽을 수 있음 → incompatible 배포는 in-flight drain 후 진행(§8).
- **Phase 5 실패**: 파이프라인 단계 비활성화, 수동 배포로 폴백. Discord 알림 단계는 독립 토글.

---

## 11. Progress Tracking
- Phase 1 (Docker/compose): local contract GREEN; real Docker/compose artifact pending
- Phase 2 (health/drain): local contract GREEN; real handler wiring pending
- Phase 3 (/tick·DB-queue): local contract GREEN; real DB adapter/Scheduler pending
- Phase 4 (Cloud Run/Scheduler/싱크 배포): local security contract GREEN; **관측 싱크는 로컬 스택 기동·실 span 관통까지 실측 GREEN**(2026-08-16, A.13); real rollout pending
- Phase 5 (CI/CD·Discord): local CI contract GREEN; real workflow pending
- Overall: local deployment-readiness contract GREEN; production rollout pending sign-off

---

## 12.5 Upstream Reconciliation Ledger (PLAN_26 wave 모델)

PLAN_34는 하류 문서이므로 배포 기질이 드러내는 계약 제약을 상류에 흡수했다(2026-06-25). 로컬 배포-readiness 계약은 GREEN이며, 실제 Cloud Run/Scheduler/Supabase/CI rollout은 운영 사인오프 후 진행한다:

| # | 배포 기질 제약 (PLAN_34) | 흡수 위치 (상류) | 핵심 |
|---|---|---|---|
| 1 | scale-to-zero + Scheduler `/tick` 구동 (§3.2) | **PLAN_27 Task 1** PLAN_34 반영 | advance-and-yield, tick 경계 nonce/CAS 불변, per-request timeout은 tick에만 적용 |
| 2 | DB-as-queue claim `FOR UPDATE SKIP LOCKED` (§3.3) | **PLAN_27 Task 3** PLAN_34 반영 | claim(구동) ↔ outbox(외부효과 1회) 경계, 가시성 타임아웃 회수 시 CS-2가 중복 no-op |
| 3 | 풀러 transaction mode (§3.6) | **PLAN_27 Task 5** PLAN_34 반영 | GUC는 `set_config(...,true)` 트랜잭션-LOCAL 강제, fail-closed RED 변종 |
| 4 | Cloud Run 60m 요청 타임아웃 (§3.2) | **PLAN_27 Task 1** (#1에 통합) | run은 다중 tick에 분산 → 플랫폼 한도와 독립 |
| 5 | 응답 후 CPU freeze (§3.2) | **PLAN_29 §4.5** PLAN_34 반영 | span export는 tick 종료 전 flush 또는 durable 적재, 백그라운드 flush 금지 |
| 6 | node 경계 drain + checkpoint schema 버저닝 (§3.5·§10) | **PLAN_28 §4** + **PLAN_06 Phase 6** | deployment-readiness manifest entries 7종, 롤백 호환 |

> PLAN_34의 local contract detail-out은 완료했다. 충돌 시 상류가 이긴다(§0.2). 실제 rollout detail-out은 운영 계정/시크릿 사인오프 후 진행한다.

> **트리아지(proposed→accepted)**: 위 6개 흡수분 + PLAN_27/29의 "PLAN_34 반영(proposed)" 서브섹션은 포트 freeze 페어 사인오프와 local readiness GREEN을 충족했다. 문서 status는 실제 rollout 사인오프 전까지 Proposed Overlay로 유지한다.

## 12. Notes & Learnings
- 멀티뷰포인트 리뷰(런타임·SRE·보안·실용 4렌즈)에서 도출. 4렌즈 합의: **durability in data layer → compute 단순화가 안전**(§1). 보안 비양보 항목(RLS 전파·service_role 격리·tool 게이트·시크릿)은 단순화가 건드리지 않음.
- 비용: 인프라 비용 < LLM 토큰 비용. per-tenant 토큰 캡·prompt caching·모델 티어링이 인프라 정교화보다 우선(PLAN_06 cost·ModelGateway가 자리).
- Discord 역할 확정 필요시: **알림 only**로 시작. HITL 승인은 매직링크 세션에서만(행위자 인증 바인딩). 승인을 Discord로 옮기려면 별도 보안 재설계.
- PLAN_34는 PLAN_27의 *운영적 실현*이지 divergence가 아니다 — 모든 P0 Task가 이 토폴로지에 1:1 매핑(§0.2 위임표).
- **결정이 footprint를 바꾸면 배포 계획서가 그것을 알아야 한다**(2026-08-16). 2026-08-15 싱크 개정(hosted LangSmith → self-host Langfuse)은 AGENTS.md·PLAN_29·코드에는 전부 반영됐는데 **PLAN_34에는 언급 0건**이었다. 시크릿 한 줄이던 것이 6컨테이너 서비스가 됐는데도 배포 인벤토리는 그대로였다. 위임(§0.2)은 *메커니즘*을 넘기는 것이지 *물리 배선*까지 넘기는 게 아니다 — 싱크가 self-host가 되는 순간 배선은 이쪽으로 돌아온다. 앞으로 "hosted → self-host" 전환이 생기면 **§0.1 배포 대상 행을 먼저 고친다**.

---

## Appendix A — 구체화 아티팩트 (design sketch · status Proposed)

> 상류 동결 전이므로 **finalize가 아니라 detail-out**이다(§0.2). 아래는 GREEN 단계가 산출할 아티팩트의 구체 스케치 + Phase별 RED 스텁 인벤토리. LangGraph API 부분은 context7 라이브 검증(2026-06-25: `PostgresSaver.from_conn_string`·`.setup()`·`graph.invoke(Command(resume=…), {"configurable":{"thread_id":…}})`)에 정렬.

### A.1 배포 레이아웃

```text
/                      # api(FastAPI) 루트 — pyproject.toml · uv.lock · .python-version · Dockerfile
  src/infrastructure/api/main.py          # app + /tick·/healthz·/readyz 라우터
  src/infrastructure/deploy/              # run_queue claim 어댑터·drain·outbox_relay 구동(composition root)
  test/unit/deploy/ · test/integration/   # A.10 RED 스텁
/web                   # Next.js 루트 — 별도 Dockerfile · package.json(pnpm)
compose.yaml           # 로컬: db + api + web
.github/workflows/backend-deploy.yml      # A.9 파이프라인
```
> Clean Arch: 배포 코드는 `src/infrastructure/` + composition root에만(§4). domain/application 무침투.

### A.2 uv 멀티스테이지 Dockerfile — `api` (Phase 1 GREEN 산출)

```dockerfile
# syntax=docker/dockerfile:1.9
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
# 의존성 레이어 먼저(코드 변경에도 캐시 재사용)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.12-slim AS runtime
RUN useradd -m app                         # non-root (Phase 1 QG)
COPY --from=builder --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH"
USER app
WORKDIR /app
EXPOSE 8080
CMD ["uvicorn", "src.infrastructure.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
```
> `web`(Next.js)은 별도 `node:slim` 멀티스테이지(`pnpm build` → `next start`). 시크릿 비-bake, `.python-version`/`uv.lock` 커밋.

### A.3 `compose.yaml` — 로컬 (Phase 1)
```yaml
services:
  db:   { image: postgres:16, environment: { POSTGRES_PASSWORD: postgres }, ports: ["5432:5432"] }
  api:  { build: ./, env_file: .env.local, depends_on: [db], ports: ["8080:8080"] }
  web:  { build: ./web, env_file: ./web/.env.local, ports: ["3000:3000"] }
```

### A.4 `run_queue` DDL + claim SQL (Phase 3 GREEN — §3.3)
```sql
CREATE TABLE run_queue (
  run_id     uuid PRIMARY KEY,
  tenant_id  uuid NOT NULL REFERENCES tenants(id),
  thread_id  text NOT NULL,                 -- LangGraph join key
  status     text NOT NULL CHECK (status IN ('due','claimed','done','failed')),
  due_at     timestamptz NOT NULL DEFAULT now(),
  claimed_by text,                          -- lease owner(instance id)
  lease_expires_at timestamptz,             -- 가시성 타임아웃
  attempts   int NOT NULL DEFAULT 0
);
CREATE INDEX run_queue_due_idx ON run_queue (due_at) WHERE status = 'due';
```
```sql
-- 한 tick: due + 만료-claim(가시성 타임아웃 회수)을 원자 claim
WITH picked AS (
  SELECT run_id FROM run_queue
  WHERE status='due' OR (status='claimed' AND lease_expires_at < now())
  ORDER BY due_at
  FOR UPDATE SKIP LOCKED
  LIMIT :batch
)
UPDATE run_queue q
   SET status='claimed', claimed_by=:instance,
       lease_expires_at = now() + :lease, attempts = attempts + 1
  FROM picked WHERE q.run_id = picked.run_id
RETURNING q.run_id, q.tenant_id, q.thread_id;
```

### A.5 `/tick` 핸들러 계약 (Phase 3 — advance-and-yield, PLAN_27 T1)
```python
@router.post("/tick")
async def tick(_=Depends(verify_scheduler_oidc)):          # Cloud Scheduler OIDC only
    claimed = await run_queue.claim(batch=TICK_BATCH, instance=INSTANCE_ID, lease=LEASE)
    for run in claimed:
        async with tenant_tx(run.tenant_id):               # set_config('app.tenant_id', …, true) — PLAN_27 T5
            cfg = {"configurable": {"thread_id": run.thread_id}}
            payload = _resume_or_input(run)                # Command(resume=decision) | 초기 입력
            result = await graph.ainvoke(payload, cfg,     # 다음 interrupt/완료까지만
                                         config={"recursion_limit": STEP_BUDGET})
            if _is_interrupted(result):
                await run_queue.mark_waiting(run.run_id)    # graph_runs.status='waiting_approval'
            else:
                await run_queue.mark_done(run.run_id)
    await outbox_relay.run_once()                          # PLAN_27 T3 멱등 dispatch
    await observability.flush()                            # PLAN_29 §4.5 freeze 전 flush
    return {"claimed": len(claimed)}
```
> per-run `wall_clock` 가드로 한 tick이 플랫폼 요청 한도(Cloud Run 60m) 아래 유지. checkpointer=`AsyncPostgresSaver`(session-mode/직결, 테넌트 풀러와 분리 — A.11). `recursion_limit`=per-tick super-step 상한이며 run 전체 `step_budget`은 별도 누적 카운터로 강제(A.11). `thread_id`는 tenant-prefixed(`{tenant_id}:{run_id}`, D34-8).

### A.6 `/healthz` · `/readyz` (Phase 2 — §3.4)
```python
@router.get("/healthz")                  # liveness: 프로세스만 (의존성 검사 금지)
async def healthz(): return {"status": "ok"}

@router.get("/readyz")                    # readiness: 의존성 반영
async def readyz():
    ok = all(await asyncio.gather(db_reachable(), checkpointer_queryable(),
                                  model_gateway_configured(), READINESS_FLAG()))
    return JSONResponse({"ready": ok}, status_code=200 if ok else 503)
```

### A.7 Graceful drain 시퀀스 (Phase 2 — §3.5)
```text
SIGTERM
  -> READINESS_FLAG = False         # /readyz 503 → 새 트래픽/claim 제외
  -> 진행 중 ainvoke 는 다음 checkpoint 경계까지만 완료(중간 중단 금지)
  -> outbox_relay/observability flush
  -> 미완 run 은 run_queue status='claimed' lease 만료로 다음 인스턴스가 회수(CS-2 안전)
  -> exit 0
```

### A.8 Cloud Run + Scheduler 설정 스케치 (Phase 4 — D34-2)
> **확정값(2026-06-25, 데이터 리전은 2026-08-15 개정)**: GCP compute region=**asia-northeast3(서울)**,
> 데이터 region=Supabase **ap-northeast-1(도쿄)** — ⚠️ **compute는 서울, 데이터는 도쿄로 갈렸다.**
> 예전 문구는 "둘 다 서울이나 클라우드가 달라 이름만 상이"였는데, D34-5 번복으로 더 이상
> 사실이 아니다. 리전 이름이 비슷해 혼동하기 쉬우니 여기서 못박는다. prod 자동배포 창업자 확정(D34-7). Discord notify-only 확정(D34-4). Scheduler 인증=전용 SA OIDC. env 변수명은 루트 `.env.example`(시크릿 값은 env/secret manager 전용).
```text
gcp region      : asia-northeast3(서울) — Cloud Run/Scheduler compute (2026-06-25 확정)
data region     : Supabase ap-northeast-1(도쿄) — PII at-rest ⚠️국외 (D34-5 번복, 2026-08-15)
env             : prod 단일 + PR preview (D34-6) · deploy=gate 통과 시 자동 ✅확정 (D34-7)
run service api : min-instances=0, concurrency=N, --set-secrets(런타임 주입), SA=api-sa
run service web : min-instances=0
scheduler 'tick': every 1m, OIDC(scheduler-invoker SA, roles/run.invoker) → POST https://api.../tick
service_role    : 전용 SA(system-sa)만; api-sa 는 anon+JWT(RLS) 경로 (PLAN_27 T5/§3.6)
notify          : DISCORD_WEBHOOK_URL(notify-only, D34-4) — 빌드/배포/장애 + HITL 딥링크
```

### A.9 CI/CD 파이프라인 스켈레톤 + Discord (Phase 5)
```yaml
name: backend-deploy
on: { push: { branches: [main] } }
jobs:
  gate:                                   # 머지 게이트
    steps:
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: uv run ruff check src test && uv run mypy src
      - run: uv run pytest -m "not awaiting_impl"
      - run: uv run pytest -m security
  build-deploy:
    needs: gate                           # 게이트 실패 = 배포 차단
    steps:
      - run: docker build … && trivy image …   # 스캔 게이트
      - run: gcloud run deploy api … && gcloud run deploy web …
      - run: curl -fsS https://api.../readyz    # smoke
  notify:
    needs: [gate, build-deploy]
    if: always()
    steps:
      - run: curl -X POST "$DISCORD_WEBHOOK" -d '{...상태+HITL 딥링크...}'   # 알림 only(승인 표면 아님)
```

### A.10 Phase별 테스트 인벤토리 (local contract GREEN)

| Phase | 파일 | 테스트 함수 |
|---|---|---|
| 1 | `test/unit/deploy/test_build_contract.py` | `test_image_runs_as_non_root` · `test_uv_lock_is_frozen` · `test_secret_not_baked_in_image` |
| 2 | `test/unit/deploy/test_health.py` | `test_liveness_skips_dependency_check` · `test_readiness_reflects_dependencies` |
| 2 | `test/integration/test_graceful_drain.py` | `test_sigterm_stops_new_claims` · `test_drain_loses_no_inflight_run` |
| 3 | `test/integration/test_tick_driver.py` | `test_concurrent_tick_no_double_claim` · `test_partial_progress_resumes_next_tick` · `test_visibility_timeout_reclaims` · `test_outbox_no_duplicate_dispatch_on_reclaim` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| 4 | `test/security/test_deploy_surface.py` | `test_secret_runtime_injected_not_in_image` · `test_service_role_path_isolated` |
| 5 | `test/unit/deploy/test_ci_contract.py` | `test_gate_failure_blocks_deploy` · `test_discord_is_notify_only` · `test_webhook_secret_env_only` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |

> Phase 3·4의 cross-tenant/service_role 케이스는 PLAN_27 T3/T5에 추가한 RED(§12.5 #2·#3)와 짝을 이룬다 — 같은 불변식을 배포 표면에서 재확인.

### A.11 검증 결과 (context7 라이브 확인 2026-06-25 · 잔여만 착수 시 재확인)

| 항목 | 결론 | 잔여 |
|---|---|---|
| checkpointer ↔ Supabase pooler | `PostgresSaver`/`AsyncPostgresSaver`는 psycopg prepared statement/pipeline을 써서 **풀러 transaction mode(6543)와 충돌**. → **2개 연결 경로 분리**: checkpointer=session-mode/직결(5432), 테넌트 RLS 질의=transaction-mode 풀러(LOCAL GUC). (대안: `prepare_threshold=None`로 prepared 비활성) | impl 시 정확한 psycopg 플래그·연결 문자열 확정 |
| checkpoint tenant 격리 (D34-8) | stock 스키마(`checkpoints`/`writes`)는 **`thread_id`(TEXT) PK만, tenant_id 컬럼 없음**. → RLS는 **tenant-prefixed `thread_id`**(`{tenant_id}:{run_id}`) + prefix 정책 `split_part(thread_id,':',1)::uuid = app.current_tenant_id()`로 구현. saver가 thread_id로 키잉하므로 호환 | `.setup()` 후 RLS 정책 추가 마이그레이션 위치 확정 |
| Cloud Run CPU 할당 | `/tick`은 **요청 *중*** 실행 → CPU 요청-스코프로 충분. freeze 우려는 응답 후 work에만 → flush를 tick 반환 전 강제(§4.5). **always-allocated 불필요**(비용↓) | 응답 후 async work 추가 시 재검토 |
| recursion_limit ↔ step_budget | `recursion_limit`=invoke당 super-step 상한(`GraphRecursionError`). → **per-tick 상한**. run 전체 `step_budget`(PLAN_26)은 tick 누적 카운터로 별도 강제 | run 누적 카운터를 run_queue/state 중 어디 둘지 확정 |
| ports.py RunQueuePort | `run_queue` claim은 checkpointer/outbox와 별 표면 → **신규 포트 후보**(RunQueuePort: claim/mark_done/mark_waiting/reclaim) | 신규 시 단일 PR 동기화(ports.py+계약테스트+TESTING) |

### A.12 지식 플레인(OKF / RAG-Anything) 배포 토폴로지 (D34-9·D34-10 — 2026-06-25 확정)

> PLAN_34는 *물리 배선*만 소유. 어댑터·검색·인입·격리 *메커니즘*은 **PLAN_32**(§0.2 위임). 이 섹션은 PLAN_32가 요구하는 인프라 footprint를 배포 토폴로지로 흡수한다(이전엔 PLAN_34에 미반영 → 본 절로 reconcile).

```text
                        ┌─────────────────────────────────────────────┐
  사장님 ─업로드─▶ api (Cloud Run, scale 0..N) ─읽기/검색(in-process OKFPort, async D5-A)
                        │  업로드 검증(타입·크기·악성·중복) → outbox(PLAN_27 T6)
                        ▼
                  Ingest Job (Cloud Run Job, 비동기)            ── egress-0 (VPC connector)
                  · MinerU backend=pipeline (CPU 시작, GPU는 처리량 필요 시 전환, D7 — 완전 로컬)
                  · 임베딩·rerank = 서울 in-VPC 엔드포인트(self-host 또는 Vertex asia-northeast3, ModelGateway 경유)
                  · VLM 캡션 = ModelGateway. 통제 밖(국외·3rd party) egress 0
                  · ephemeral working_dir → 처리 후 삭제 (at-rest PII, PLAN_32 §4)
                        │ (4스토어 write)
                        ▼
   ┌──────────────────────────────────────────────────────────────────────────┐
   │  지식 플레인 DB = self-host PG16 (GCE VM/컨테이너, 운영 Supabase와 분리)        │
   │   + Apache AGE   (graph)        ← 직접연결 5432 session mode (AGE 요구)        │
   │   + pgvector     (vector, confirmed)                                          │
   │   + KV / DocStatus                                                            │
   │   격리: 테넌트별 workspace + 어댑터 앱레벨 강제(fail-closed, PLAN_32 D3)        │
   │        law_common(global) + tenant:{id}. workspace 미지정/빈값=거부            │
   └──────────────────────────────────────────────────────────────────────────┘

  운영 state(Store OS) = Supabase managed PG (RLS 보호) — 지식 플레인 DB와 별개.
  ※ LightRAG 테이블은 Store OS RLS 자동적용 불가(PLAN_32 §1.4) → 별도 DB + 앱레벨 격리가 정합.
```

**왜 분리 self-host인가** (PLAN_32 §1.3 R2 근거):
- Supabase managed는 `CREATE EXTENSION age` 미허용 가능성 高 + AGE는 session GUC(`search_path=ag_catalog`)가 필요해 transaction pooler(6543)·`TenantScope` GUC와 충돌. Cloud SQL도 AGE 미지원.
- LightRAG 4스토어는 GUC-RLS 훅 미노출 → 운영 DB에 섞으면 RLS 보장 깨짐. **별도 DB로 분리하면 운영 RLS 무결성 유지 + AGE 자유 사용.**

**배포 파라미터** — ✅ **스케치가 아니라 실물이다** (2026-08-29, 진단 A10). `backend-deploy.yml` 이 워커 이미지를 빌드·push 하고 Job 둘과 Scheduler 둘을 만든다. 🔴 그전까지 이 절은 *설계였고 배포 워크플로에 `okf` 문자열이 **0건**이었다 — 업로드가 `pending` 으로 쌓이고 파기 요청은 표시에서 멈춘 채 KP 인덱스에 문서가 남았다. 둘 다 오류가 아니라 침묵이다:
```text
kp-db        : GCE VM (또는 컨테이너) PG16 + AGE + pgvector, region=asia-northeast3, 직결 5432
               백업: PITR/스냅샷(self-managed). 접근: api·ingest만(VPC 내부, 공개 IP 없음)
이미지        : store-os-okf-worker — deploy/local/ingest-worker/Dockerfile 로 빌드해
               Artifact Registry 로 push, Job 은 **다이제스트**로 고정.
               ⚠ 경로의 `local` 은 낡은 이름이다(그 Dockerfile 자체가 운영용이라 적는다).
               🔒 API 이미지로 대신할 수 없다 — MinerU 파서 모델을 빌드 시점에 굽는다.
okf-ingest   : Cloud Run Job, cpu=4 mem=8Gi task-timeout=60m, --command python
               --args /app/scripts/workers/run_okf_ingest_worker.py
               Scheduler `*/10 * * * *` (Asia/Seoul). 큐가 비면 claim 0건으로 즉시 끝난다.
okf-purge    : **같은 이미지, 다른 command** — /app/scripts/workers/run_okf_purge_worker.py
               cpu=1 mem=2Gi task-timeout=15m, Scheduler `*/5 * * * *`.
               🔒 인입보다 **자주** 친다: 비용 0이고 늦으면 법적 의무가 밀린다.
               한 프로세스로 합치지 않는 이유도 같다 — 파기가 임베딩을 기다리면 안 된다.
               (`test_the_purge_loop_is_never_rarer_than_the_ingest_loop` 가 고정)
               트리거: Cloud Scheduler → Run Admin API `:run` (OAuth). outbox 아님 —
               워커가 `okf_ingest_jobs` 를 직접 claim 한다.
embed/rerank : 서울 in-VPC 관리형 엔드포인트(self-host KURE/ko-reranker HTTP 또는 Vertex AI asia-northeast3),
               ModelGateway 경유. in-region·DPA·no-retention. 모델·dim 색인 전 동결(R3, 관리형은 버전 핀 필수)
networking   : api/ingest ↔ kp-db ↔ embedding 전부 in-VPC. 외부 model egress 0 (5경로 차단, PLAN_32 §4)
secrets      : KP_DATABASE_URL(**쓰기**) = `GCP_KP_INGEST_SECRET_REF`, 이 두 Job 에만.
               🔒 API 서비스에는 주지 않는다 — 거기 있는 `KP_APP_DATABASE_URL` 은 읽기다.
               쓰기 DSN 을 상시 표면에 두면 인입 워커에만 있어야 할 권위가 넓어진다
               (`test_the_kp_write_dsn_reaches_only_the_okf_jobs` 가 고정).
               STOREOS_MIGRATION_DSN(소유자 롤) — 워커는 **전 테넌트**를 claim 한다.
               app DSN 폴백 없음: 폴백은 '설정 누락'을 '조용히 0건'으로 바꾼다.
⚠ 취약점 게이트  : 워커 이미지에는 **걸지 않았다**. torch·MinerU 등 수 GB ML 스택이라
               HIGH/CRITICAL 차단을 그대로 걸면 우리가 못 고치는 CVE 로 배포가 상시 막힌다.
               보안 판단이므로 사람이 정한다 — 그 부재를
               `test_the_okf_worker_image_is_not_vulnerability_gated_and_we_said_so` 가 등재한다.
```

> ⚠ **잔여(P0 confirmation, 설계는 GO 고정)**: ① ✅ **해소(2026-06-26)** — AGE 실설치/`create_graph` 동작 로컬 docker(`deploy/local/compose.yaml` kp-db, `pgvector/pgvector:pg16`+AGE `release/PG16/1.5.0`)에서 실측: `age 1.5.0`·`vector 0.8.3` 설치·`create_graph`·cypher 정점/간선(한글 라벨)·pgvector 코사인거리 전부 GREEN ② `POSTGRES_WORKSPACE` 동적 주입 vs 테넌트별 인스턴스 풀 확정(PLAN_32 D3) ③ raganything/lightrag 버전 핀(P0 lockfile) ④ MinerU CPU 처리량 측정 후 GPU 전환 시점. 메커니즘 상세는 PLAN_32 P0~P1.
>
> ⚠ **임베딩 1차(MVP)=OpenAI API 잠정**(사용자 결정 2026-06-25): in-VPC 엔드포인트는 *목표*이고, 1차는 OpenAI `text-embedding-3-*`를 쓴다. **국외이전 게이트**: 실매장 PII 인입 전 in-VPC 전환 OR W0.4 국외이전 동의 완료(PLAN_32 §4 단계적 적용). 전환 시 dim 상이하면 전체 재임베딩.

---

### A.13 관측 싱크(self-host Langfuse) 배포 토폴로지 (D34-11 — 2026-08-16 신설)

> PLAN_34는 *물리 배선*만 소유. envelope·redaction·retention *메커니즘*은 **PLAN_29**(§0.2 위임).
> 이 절은 **2026-08-15 싱크 개정이 만든 배포 의무를 흡수한다** — 그전까지 PLAN_34에는 Langfuse 언급이 0건이었다.

**왜 이 절이 뒤늦게 생겼나.** 싱크가 hosted LangSmith였을 때 PLAN_34가 할 일은 시크릿 한 줄이었다. self-host로 바꾼 결정은 AGENTS.md §5에 착지했지만, 그 결정이 *배포해야 할 서비스를 하나 늘렸다*는 사실은 어디에도 적히지 않았다. **착지 ≠ 활성화**가 계획서 층에서 재현된 사례다.

**로컬은 이미 GREEN이다**(실측 2026-08-16): `deploy/local/langfuse/compose.yaml`로 6컨테이너 기동, `/api/public/health` 200, 프로덕션 조립 `build_trace_exporter()`가 실 span 관통, `sessionId` 채워짐·`userId` None 확인. 아래는 **그 스택을 prod로 옮기는 footprint**다.

```text
  api (Cloud Run, asia-northeast3) ──OTLP/HTTP──▶ langfuse-web ──▶ ClickHouse (span 본체)
        · OTEL_EXPORTER_OTLP_ENDPOINT = https://<in-region 주소>/api/public/otel/v1/traces
        · 인증 = LANGFUSE_PUBLIC_KEY/SECRET_KEY에서 파생(Basic). 헤더 env 손입력 금지
        · 🚨 localhost 불가 — Cloud Run에서 localhost는 그 컨테이너 자신이다

  langfuse-web / langfuse-worker   : 컨테이너 2종 (langfuse/langfuse:3 · langfuse-worker:3)
  ├─ postgres    : Cloud SQL PG (asia-northeast3) — ⚠️ Store OS 상태평면과 **다른 인스턴스**
  ├─ clickhouse  : self-host(GCE) — GCP 관리형 없음. ClickHouse Cloud는 국외이전이라 배제
  ├─ redis       : Memorystore (또는 동거 컨테이너)
  └─ object store: GCS(S3 호환 interop) 또는 self-host MinIO — 버킷 **사전 생성 필수**
```

**최소 형태(파일럿 2매장 권장)**: 컴포넌트를 빼는 선택지는 없다 — 전부 Langfuse 요구사항이다. 대신 **GCE VM 1대에 위 compose를 그대로** 올리는 것이 최소 배포다(kp-db와 같은 결). 트래픽이 늘면 web/worker만 Cloud Run으로 분리한다.

**비양보 항목**:
- **in-region(서울)** — D34-5와 동일 근거. 싱크를 국외에 두면 self-host를 고른 이유가 사라진다.
- **운영 DB와 분리** — Langfuse에는 `tenant_id`·RLS 개념이 없다. 같은 인스턴스에 얹으면 평가 데이터가 테넌트 RLS 경계를 공유하는 척만 하게 된다.
- **시크릿 런타임 주입** — `NEXTAUTH_SECRET`·`SALT`·`ENCRYPTION_KEY`·`LANGFUSE_*` 전부 Secret Manager. 로컬 compose의 값은 **전부 `local-dev-only`**이며 그대로 승격 금지.
- **`TELEMETRY_ENABLED=false`** 유지.
- **EE 라이선스 미설정** — 보존 통제 지점은 데이터셋 입구 redaction(`FeedbackFlywheelEntry`)이지 Langfuse retention이 아니다(8.0a).
- **`langfuse.user.id`를 주지 않는다** — `actor_id`는 예전에도 지금도 나가지 않는다(`test_trace_schema.py`가 고정).

**기동 시 밟게 될 함정 3종**(로컬에서 이미 밟았다 — compose 주석이 정본): ① 단일 노드는 `CLICKHOUSE_CLUSTER_ENABLED=false` 필수(없으면 PG 마이그레이션 통과 *후* code 139) ② `ENCRYPTION_KEY`는 따옴표 필수(전부 숫자면 YAML이 정수로 파싱) ③ 객체 스토리지 버킷 사전 생성(없으면 기동은 되고 업로드에서 조용히 실패).

> ⚠️ **알려진 한계 — "설정됨"은 "도달 가능"이 아니다.** readiness의 `trace_sink` 항목은
> `_trace_sink_configured()` = `bool(OTEL_EXPORTER_OTLP_ENDPOINT)`이다. 즉 **주소가 틀려도 ready**로 읽힌다.
> OTLP는 배치 전송이라 실패해도 예외가 나지 않으므로 조용히 죽는다. rollout 시 도달성 확인은
> readiness가 아니라 **배포 후 smoke**(span 1건 push → Langfuse 조회)로 잡는다. Phase 4 QG에 포함.

---

*PLAN_34 Production Runtime Deployment Topology · 2026-06-24(구체화 2026-06-25 · 관측 싱크 A.13 추가 2026-08-16) · 팀 내부 전용*
