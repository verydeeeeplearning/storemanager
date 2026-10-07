# WORKLIST — Phase 1 잔여 구현 작업 (Agent 실행용)

> **목적**: Phase 1에서 *지금 무엇을 구현해야 하는지*를 Agent가 한 장에서 보고 결정론적으로 집어 실행하기 위한 **통합 작업 보드**.
> **권한**: 이 문서는 **편의용 집계(advisory)** 다. 충돌 시 **SPEC/TESTING.md > `src/domain/interfaces/ports.py` > PLAN_27/28/29 > 개별 PLAN > 본 WORKLIST** 순으로 진다(`HARNESS_PROTOCOL.md §0`). 활성 상태의 **정본은 `PLAN_00_index.md §1.1 Active Plan Registry`** 다 — 본 보드와 레지스터가 다르면 레지스터가 이긴다.
> **작성**: 2026-06-26 · **최종 동기화**: 2026-07-17. 갱신 시 맨 아래 "변경 로그"에 한 줄.
>
> ⚠️ **이 보드는 실제 코드와 어긋나기 쉽다.** 2026-06-26~07-17 약 3주간 갱신되지 않아
> §F가 "웹 표면 전체 미구현"이라 단언하는 동안 실제로는 라우트 51개·웹 테스트 36개가
> 존재했고, D6·B3은 완료됐는데 ⬜로 남아 있었다. **작업을 집기 전 이 보드의 상태를
> 코드로 재확인하라.** 판정이 어긋나면 `PLAN_00 §1.1`(정본)과 코드가 이긴다.

---

## 0. Agent 사용법 (이 문서를 어떻게 쓰나)

1. **차단 게이트 확인** — `PLAN_00 §1.1` 에서 `gate_status=Blocking` 행을 본다(현재: 실 rollout + 사람 사인오프).
2. **다음 작업 선택** — 아래 **§2 실행 순서(의존성 정렬)** 에서 `상태=⬜`이고 `담당=🤖`이며 **선행 작업이 모두 ✅** 인 가장 위 작업을 집는다.
3. **상세 진입** — 그 작업 행의 `PLAN/계약`·`RED 테스트`·`GREEN 파일`을 연다. TDD: RED→GREEN→REFACTOR + 품질 게이트(`HARNESS_PROTOCOL.md §7`).
4. **계약 변경 시** — `ports.py` + `test/unit/domain/test_runtime_contracts.py` + (해당 시) `TESTING.md` 를 **단일 PR 동기화**(§5 contract-first).
5. **완료 처리** — 작업 행 `상태`를 ✅로, `PLAN_00 §1.1` 해당 행 `implementation_status`/`next_action` 갱신, 본 문서 변경 로그에 기록.

**범례**
- 상태: ✅완료 · 🟡진행/부분(seam GREEN) · ⬜미착수
- 담당: 🤖 = 로컬 docker/코드로 Agent가 바로 진행 · 👤 = 사람 입력/사인오프/외부계정 필요 · 🤖+👤 = 코드는 Agent, 트리거/값은 사람
- 차단: 🔒 = 선행 작업/사람 게이트로 현재 착수 불가

**현재 활성 RED 인벤토리**: `pytest -m awaiting_impl --collect-only` = **0개**. 신규 작업은 `src/` 구현과 동시에 해당 테스트의 `awaiting_impl` 마커를 제거하며 GREEN 전환(`TESTING.md §0`).

**로컬 인프라 (기동되어 있어야 함)**
```bash
docker compose -f deploy/local/compose.yaml up -d --build kp-db storeos-db
# kp-db   : KP_DATABASE_URL=postgresql://kp:kp@localhost:5432/kp  (PG16+AGE 1.5.0+pgvector 0.8.3)
# storeos-db: postgresql://postgres:postgres@localhost:5433/storeos (State Plane, RLS)
```

---

## A. 지식 플레인 — PLAN_32 (OKF / RAG-Anything) · *유일한 잔여 capability 묶음*

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | RED 테스트 | GREEN 파일 | 수용 게이트 |
|---|---|---|---|---|---|---|---|---|
| A1 | AGE 실설치/`create_graph` P0 실측 | ✅ | 🤖 | — | PLAN_34 A.12 P0① · PLAN_32 Q4 | — | `deploy/local/kp-db/` | `\dx`에 age/vector, `create_graph`·cypher·pgvector 실연산 GREEN (2026-06-26 완료) |
| A2 | 테넌트 격리 구현 확정 (D3) | ✅ | 🤖 | A1 | PLAN_32 §1.4 D3·D4 · P0② | `test/integration/test_okf_age_adapter.py` | `src/infrastructure/okf/age_adapter.py` | **✅ 2026-06-26**: 채택안=단일 인스턴스 + workspace **컬럼 술어**(tenant∈{self,''} AND workspace) + 앱레벨 fail-closed (POSTGRES_WORKSPACE 동적풀 불요). 실 kp-db 9테스트 GREEN: cross-tenant 0·전역 read·workspace 격리·view 격리 |
| A3 | lightrag/raganything **버전 핀 lockfile** (P0③) | ✅ | 🤖 | A5 deps 결정 | PLAN_32 §0.4 · PLAN_34 A.12 P0③ | (빌드 계약) | `deploy/local/ingest-worker/Dockerfile` | **✅ 2026-06-26**: raganything==1.3.1·lightrag-hku==1.5.4·mineru==3.4.0·torch==2.12.1(CPU) 동결. RAG-Anything=any-doc 변형 채택(사용자 결정) |
| A4 | AgeOKFAdapter ↔ 실 kp-db hybrid search 실연결 | ✅ | 🤖 | A1,A2 | PLAN_32 §1.2 · `OKFPort`(ports.py:756) | `test/integration/test_okf_age_adapter.py` | `src/infrastructure/okf/age_adapter.py`·`embedding.py` | **✅ 2026-06-26**: `OKFPort.search` 실 kp-db에서 hybrid(pgvector top-k → cypher hydrate) 결과·citation·type필터·idempotent upsert·propose staging GREEN |
| A5 | **인입 파이프라인** — 업로드→MinerU 파싱→임베딩(OpenAI)→4스토어 write | 🟢 핵심완성 | 🤖 | A1,A3,A4 | PLAN_32 §3 · §2.1 · D5·D9/D10/D12 | `smoke_*`·`e2e_ingest.py`·`test_okf_ingest_queue.py` | `deploy/local/ingest-worker/` · `okf/{raganything_ingest,ingest_queue,ingest_processor}.py` · ports.py · 0011 · composition | **🟢 전 경로 기능완성(2026-06-26)**: Ph0~Ph3·**Ph4a 실인입+한국어 엔티티추출**·**Ph5a 인입큐(RLS·멱등·fail-closed, pytest 7)**·**Ph4b+Ph5 워커 e2e(enqueue→claim→D12/D10/D9 인입→kp-db chunks/entities→processed, E2E_INGEST_PASS)** ✅. **품질코어(PLAN_32A P0+P1, 2026-06-26)**: L1a 구조 라벨 furniture 필터(`domain/services/ingest_filter.py`·MinerU enum vocab grounding)·결정론 노이즈 지표 L5.1(`ingest_metrics.py`)·parse→필터→insert 배선(`ingest_parsed_document`) — 순수 도메인·다형태 합성 fixture로 agnostic 입증, 22 단위/배선 테스트 GREEN(docker 불요). **L2 vision 브리지(PLAN_32A P2, 2026-06-26)**: `okf/vision_gateway.py::build_okf_vision_func` — async vision_model_func가 ModelGateway 경유(egress-0)·`to_thread` sync→async 브리지(D5)·purpose=`okf_ingest`(계약 추가)·D10 격리·민감 redact·BLOCK→degrade, 6테스트 GREEN. **L2 vision 워커 실배선+docker 검증 완료(2026-06-26, `2ae6672`)**: `build_okf_openai_vision`→`build_rag_anything(vision_model_func=…)` 배선, 실 법령 PDF multimodal 249 검출·vision(gpt-4o) 48/249 처리·**role_llm_funcs 에러 0**(R1 해소)·별표/표 캡션 검색가능화. 잔여(품질/운영): 라벨 vocab 실 content_list 정합·golden-set baseline/hit@5·OCR 바이너리 경로·전14법령 대량적재·배포(PLAN_34 A.12) |
| A6 | graph 관계 traversal (개념 간 RELATES 질의) | ✅ | 🤖 | A4 | PLAN_32 §1.2 | `test/integration/test_okf_age_adapter.py` | `src/infrastructure/okf/age_adapter.py` | **✅ 2026-06-26**: `relate`(RELATES 엣지·MERGE 멱등·fail-closed cross-tenant/ws 0)·`related`(1..depth 다단계 traversal·distinct·테넌트/ws 격리) 실 kp-db 4테스트 GREEN. 엣지 라벨 고정·kind 속성 파라미터(주입 0) |
| A7 | 임베딩 dim **A/B 측정 후 동결** (한국어 golden셋) | ⬜ | 🤖 | A4 | PLAN_32 §0.4 🟡 · §4 | `test/integration/test_okf_adapter.py`(정확도, PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) | golden셋 + `embedding.py` | golden셋 검색정확도 회귀 게이트 통과, dim 비가역 동결 기록 |
| A8 | D12 업로더 컨텍스트 주입 메커니즘 P1 실검증 | ✅ | 🤖 | A5 | PLAN_32 §0.4 D12 · §3 | `test/security/test_okf_injection.py` | 인입 worker | **✅ 2026-06-26**: D12(신뢰 헤더 prepend·본문 구분선 뒤 untrusted)·D10(추출 LLM 격리 래퍼)·D9(ephemeral working_dir 삭제)를 fake LightRAG 주입으로 `ingest_text_job` **배선 입증**, security 6테스트 GREEN(docker 불요) |
| A9 | MinerU CPU 처리량 측정 → GPU 전환 시점 (P0④) | ⬜ | 🤖 | A5 | PLAN_34 A.12 P0④ | (벤치) | ingest worker 설정 | 처리량/지연 측정치 기록, 전환 임계 결정 |
| A10 | injection 2경로 방어 + at-rest PII 마스킹/암호화 | 🟡 | 🤖 | A5 | PLAN_32 §4·§ Risk · PLAN_06 PII | `test/security/test_okf_search_injection.py` · `test/integration/test_at_rest_pgcrypto.py` | `okf/okf_injection.py` · `okf/at_rest.py` | **🟡 2026-06-26**: 검색측 injection 방어 primitive(quarantine/block 격리 2경로, `f3edd52`)·인입측 거버넌스(A8 D10 자동승급 차단)·**at-rest pgcrypto**(`okf/at_rest.py`, pgp_sym 암복호·`okf_source_audit` 암호화 컬럼, `5632ef1`) GREEN. 잔여=오염 엔티티 자동승급 0 **인입 e2e** 입증·full_docs/text_chunks at-rest 적용범위 확정 |

> ⚠ **국외이전 게이트(A5~A7 운영 적용 전)**: OpenAI 임베딩은 문서 원문이 미국 전송 → **실매장 PII 인입 전** ⓐin-VPC 엔드포인트 전환 OR ⓑW0.4 국외이전 동의 확보(PLAN_32 §4). **로컬 개발/합성데이터 검증은 OpenAI로 무제한 진행 가능.**
> ⚠ **계약 동기화(D5)**: `OKFPort`/`KnowledgeIngestionPort` async 변형이 필요하면 `ports.py` + `test_runtime_contracts.py` 단일 PR 동기화(PLAN_32 §5·HARNESS_PROTOCOL §5).

---

## B. 런타임 — PLAN_27 (durable execution)

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | RED/검증 | GREEN 파일 | 수용 게이트 |
|---|---|---|---|---|---|---|---|---|
| B1 | LangGraph **PostgresSaver** 배선 (크로스-tick durable HITL) | ✅ | 🤖 | — | PLAN_27 A.11 · PLAN_34 A.5 | `test_graph_checkpointer_durable.py` | `runtime/checkpointer.py` + composition | **✅ 2026-06-26**: `build_graph_checkpointer(dsn)` PostgresSaver(degrade-safe), 크로스-인스턴스 durable resume GREEN (commit 8550d6c) |
| B2 | `/tick` durable HITL — gate 주차→승인→재개 (RunQueue claim) | ✅ | 🤖 | B1 | PLAN_27 §3.3 · PLAN_34 A.4/A.5 · D34-8 | `test_tick_durable_hitl.py` | `run_queue.py`·`tick.py`·`graph_driver.py` | **✅ 2026-06-26**: run_tick이 gate interrupt를 WAITING_APPROVAL 주차(claim 제외)→mark_resuming(승인)→새 인스턴스가 Postgres durable checkpoint에서 resume→완료. resume_resolver seam. 자동제출 금지(T3) 정합 |
| B3 | checkpoint 테넌트 격리(D34-8) | ✅ | 🤖 | B1 | PLAN_34 D34-8 · PLAN_27 T5 | `test/security/test_checkpoint_tenant_isolation.py` | `runtime/graph_driver.py::_thread_id` + `migrations/0028_checkpoint_rls.sql` | **✅ 2026-07-17 갱신**: app-enforced tenant-prefixed thread_id 가드(`d7f6297`)에 더해 **잔여였던 checkpoint-table prefix-RLS가 `0028_checkpoint_rls.sql`(PLAN_39 M0.4)로 구현됨** — `storeos_checkpoint_thread_tenant(text)` 기반 RLS. 방어심도 확보 |

---

## C. Observability — PLAN_29

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | 검증 | 비고 |
|---|---|---|---|---|---|---|---|
| C1 | OTel/LangSmith real exporter 어댑터 (env-gated) | ✅ | 🤖 | — | PLAN_29 §4 | GREEN(2026-06-25) | redaction 유지, 기본 off |
| C2 | 운영 OTLP collector / LangSmith project 실전송 검증 | 🟡 | 🤖+👤 | C1, G2 | PLAN_29 §4.5 | 실 sink 전송 | **🟡 2026-06-26**: LangSmith 실전송 코드측 수정+라이브 검증 GREEN(`fc1130a`, create_run `inputs` 필수 버그 수정→실 run 생성 확인). 잔여=운영 OTLP collector·LangSmith project 콘솔 셋업(👤) |

---

## D. Capability 잔여 — PLAN_35 / 36 / 37

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | RED 테스트 | GREEN 파일 | 수용 게이트 |
|---|---|---|---|---|---|---|---|---|
| D1 | PEO-02(출퇴근) 도메인·영속·루프·알림·e2e | ✅ | — | — | PLAN_35 | `test/e2e/test_peo02_loop.py` | 0007 마이그 + src | GREEN(2026-06-25) |
| D2 | PEO-02 **web 표면** | 🟡 | 🤖 | — | PLAN_35 잔여 | (web e2e) | `/web` | **2026-07-17**: 백엔드 `/v1/attendance/clock-in`·`clock-out`·`today`·`sessions` GREEN, 웹 매니저측 정정(`/api/attendance/corrections`·`exceptions`) 배선. 잔여=점주 출퇴근 기록부 실 read model UI |
| D3 | LAB-01(노무) 도메인·영속·루프 | ✅ | — | — | PLAN_36 | (integration) | 0008 마이그 + src | GREEN, W0.5 게이트 해제(2026-06-25) |
| D4 | LAB-01 `labor_rate_set` **실값 적재** + 알림 + web | 🟡🔒 | 👤 | — | PLAN_36 잔여 | (integration) | src + 데이터 | **2026-07-17**: 개발측 완료 — `seeds/labor_rate_set_2026.sql`·`holiday_calendar_2026.sql`(DRAFT), Ed25519 검수 로더 `lab01_rules.py`(0013/0037), 선제 지급의무 알림(`notify_payment_obligation.py`) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) GREEN, web `labor` live 표면 GREEN. **잔여=독립 노무 전문가가 `docs/release/lab01/2026-review-package.json` digest에 서명해야 실값이 적재되고 release claim이 열린다.** 에이전트가 대신할 수 없다 |
| D5 | EXE-01 **사진 재설계** (항목별·다중·점주선택) | 🟡 | 🤖 | — | PLAN_37 §EXE-01 | `test/e2e/test_exe01_loop.py` | src EXE-01 + 0009 | **2026-07-17**: 도메인은 이미 항목별·다중 사진 지원 — `OperationItemDefinition`이 항목마다 독립 `evidence_rule`, `OperationEvidenceRule.allowed_kinds`(PHOTO 등). 잔여=점주 선택 플로우 UX |
| D6 | **문의하기** (👍👎 피드백 대체) | ✅ | 🤖 | — | PLAN_37 | (e2e) | src + web | **2026-07-17**: 백엔드 `/v1/inquiries` POST/GET(`internal_operations.py:2123·2136`) + 역할 검증, 웹 `inquiries` 표면 + `/api/inquiries` 프록시 GREEN |
| D7 | 온보딩 **동의** overlay | 🟡 | 🤖+👤 | — | PLAN_37 · W0.4 | (e2e) | src 온보딩 | **2026-07-17**: 메커니즘 GREEN — `consent` 표면 4항목(근태·위치·사진·알림)이 `/api/consents` GET/POST/DELETE → `/v1/control/consents`로 항목별 저장·철회. 잔여=👤가 전달할 실제 동의문서 문구 반영, **국외이전 동의 항목 포함 권장** |
| D8 | 카카오 **부분개방** UX (근무·출퇴근·업무지시 알림) | ⬜ | 🤖 | E1 | PLAN_37 §3 | (e2e) | src + NotifyPort | 카카오 채널 승인 후 |

---

## E. 외부 실연동 (composition root 배선)

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | 비고 |
|---|---|---|---|---|---|---|
| E1 | **카카오 알림톡** 실발송 — *현재 보류* | ⬜🔒 | 🤖+👤 | 👤 채널·템플릿 심사 | PLAN_37 §3 · `NotifyPort`(ports.py) | 비즈니스 채널·템플릿 심사·비용=👤. 배선=🤖 |
| E2 | **POS** 실배선 | ⬜🔒 | 🤖+👤 | 👤 POS 계정/키 | PLAN_02 | Phase 1 파일럿 범위 확인 후 |
| E3 | 기업마당 2차 수집(data.go.kr) / cron | 🟡 | 🤖 | — | PLAN_04 잔여 | **🟡 2026-06-26**: data.go.kr 1421000/bizinfo 2차 라우트 드라이버(`BizinfoDataGoKrDriver`, 증분 registDe·분야 searchLclasId) GREEN+라이브(total=1588, `4371f74`) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원). 잔여=공고 cron 적재(배포 묶음 G) |
| E4 | Supabase Storage·Vision provider 실어댑터 (PLAN_03) | 🟡 | 🤖+👤 | 👤 키 | PLAN_03 · `StoragePort` | **🟡 2026-06-26**: `SupabaseStorageAdapter`(StoragePort: put·signed_url·exists·ensure_bucket) 라이브 검증 GREEN(`3e4ffca`)·vision provider(`make_openai_vision_provider`, `0098b3c`) GREEN. 잔여=vision provider 인입 워커 풀배선·운영 키(👤)·real VFS/subagent 운영 고도화 |

---

## F. Web 표면 (Next.js) — *하이브리드: BFF·live 표면 GREEN, 일부 정적 프로토타입*

> **2026-07-17 정정.** 이전 판의 "전체 미구현, 기획 단계"는 **사실이 아니었다**. 실측:
> 비테스트 소스 76개, 라우트 51개(page 4 + API 프록시 47), 웹 테스트 14파일 36 pass.
> 다만 "완료"도 아니다 — `web/lib/surfaces.ts`는 하드코딩 문구를 담은 **정적 프로토타입
> 레지스트리**이고, 그중 live 7종만 실 서버 데이터를 조회한다. AGENTS.md의 기존 표현
> ("정적 제품 프로토타입 … 실 capability read model 미완료")이 이 문서보다 정확했다.

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | 비고 |
|---|---|---|---|---|---|---|
| F1 | Next.js 대시보드 (사장 critical flow) | ✅ | 🤖 | — | PLAN_23 · `e2e/SSOT.md` | `/owner`·`/hq` → `ManagerBriefingSurface` + 서버측 `loadManagerBriefing`으로 실 briefing 로드. `e2e/tests/owner-briefing.spec.ts` 작성 완료(2026-07-17, 웹 E2E 17 passed) |
| F2 | 모바일웹 (매직링크) | 🟡 | 🤖 | — | 제품SPEC §표면 | 매직링크 GREEN(`LoginForm`이 Supabase `signInWithOtp` 발송, `/auth/confirm` 콜백). 직원 표면 `/consent`·`/staff` 존재하나 `surfaces.ts` 정적 콘텐츠 |
| F3 | capability web 연결 | 🟡 | 🤖 | — | 각 PLAN | live 7종(schedule·labor·margin·grants·orders·reviews·campaigns)이 `LiveFeatureSurface`로 실 `/api/*` fetch. BFF 프록시 47개(manager 10·growth 5·grants 4·incidents 3·customer-cases 3 …) 실배선. 잔여=정적 프로토타입 표면의 실 read model 전환 |

---

## G. 운영 배포 rollout — PLAN_34 · *사람 사인오프 묶음 (현재 "나중")*

| ID | 작업 | 상태 | 담당 | 선행 | PLAN/계약 | 비고 |
|---|---|---|---|---|---|---|
| G1 | Cloud Run(api/web) + Cloud Scheduler(`/tick`) 실배포 | 🟡🔒 | 🤖+👤 | 👤 사인오프 | PLAN_34 §3·A.9 | D34-2. **2026-07-17**: 배포 코드 경로는 작성 완료(G5 참조) — 차단 사유는 "미구현"이 아니라 외부 자원·사인오프다 |
| G2 | hosted Supabase(Seoul) 콘솔 + service key 발급 | ⬜🔒 | 👤 | — | PLAN_34 D34-5 · W0.6 | 결정 확정, 콘솔 실셋업만 |
| G3 | kp-db GCE self-host 배포 (A.12) | ⬜🔒 | 🤖+👤 | 👤 사인오프 | PLAN_34 A.12 | 로컬 이미지 검증 완료(A1) |
| G4 | ingest = Cloud Run Job + in-VPC 임베딩 엔드포인트 | ⬜🔒 | 🤖+👤 | A5, 👤 | PLAN_34 D34-10 | 국외이전 게이트 해소 시점 |
| G5 | CI/CD (`backend-deploy.yml`) + Discord notify | 🟡🔒 | 👤 | G1 | PLAN_34 A.9 · D34-4 | **2026-07-17**: 코드 완성 — `.github/workflows/backend-deploy.yml`이 backend-tests를 gate로 호출, trivy-action(digest 핀) 스캔, Cloud Run api/migration/checkpoint step 보유. 잔여=protected `production` environment·GCP WIF·secret 입력(👤) 후 실행 증거 |
| G6 | 실매장 PII 전 **국외이전 게이트** (in-VPC 전환 OR 동의) | ⬜🔒 | 👤 | — | PLAN_32 §4 | D7 동의문서로 ⓑ 해소 가능 |

---

## H. 사람 전용 게이트 (코드 아님)

| 항목 | 상태 | 비고 |
|---|---|---|
| 최종 가격/founder sign-off | ✅ 운영 중 결정 (비차단) | PLAN_00 C4 |
| 직원 동의문서 | 👤 전달 시 🤖 반영 | 국외이전 동의 1줄 포함 권장 → G6/A 게이트 동시 해소 |
| 파일럿 현장 확인 (3개 매장+청춘로, W8/W13) | ⬜👤 | 출시 판단 |
| 세무(MON-01) 법무 확인 | ⬜👤 | Phase 2, 현재 비차단 |

---

## I. Phase 2 backlog (PLAN_08~23) — *현재 Phase 1 게이트 밖, 참고만*

tenant quota · full control plane · KEDA/canary 자동화 · MON-01(세무) · 본사↔지점 공유 scope(PLAN_32 Q3) · LightRAG Server 전환(Q1) 등. **Phase 2 trigger 전까지 RED stub materialize 안 함**, Phase 1 완료 게이트로 세지 않는다.

---

> **Advisory snapshot.** Regenerate this section from current row statuses before using it for execution; if it conflicts with `PLAN_00 §1.1` or `PLAN_25` current pointer, those files win.

## §2. 실행 순서 (의존성 정렬 — Agent는 위에서부터 집는다)

> `상태=⬜ & 담당=🤖 & 선행 ✅` 인 첫 작업이 "다음 한 걸음".

```
1. [A2] 테넌트 격리 확정          ← A1✅
2. [A3] 버전 핀 lockfile          ← A1✅   (A2와 병렬 가능)
3. [A4] hybrid search 실연결      ← A2,A3
4. [B1] PostgresSaver 배선        ← (독립, 병렬 착수 가능)
5. [A5] 인입 파이프라인           ← A1,A3,A4   ★ 가장 큰 잔여
6. [A6] graph traversal           ← A4 ✅
7. [A7] 임베딩 dim 동결           ← A4   ★ 남은 한 걸음(🤖)
8. [A8] D12 컨텍스트 주입         ← A5 ✅
9. [A10] injection/at-rest 방어   ← A5 🟡(검색측·at-rest GREEN, 인입 e2e 잔여)
10.[A9] MinerU 처리량 측정        ← A5   ★ 남은 한 걸음(🤖)
11.[B2] /tick claim 운영검증      ← B1 ✅
12.[B3] checkpoint 격리           ← B1 🟡(prefix 가드 GREEN, prefix-RLS 잔여)
─ 이후 ─
13.[D5][D6] EXE-01 사진/문의하기  ← 독립
14.[E3] 기업마당 2차/cron         ← 독립 🟡(2차 드라이버 GREEN, cron 잔여)
15.[F1→F2→F3] Web 표면 + [D2][D4][D7] 표면
16.[G*] 운영 rollout (👤 사인오프 후)
```

**병렬 가능 트랙**: ①지식플레인(A) · ②런타임(B) · ③capability/UX(D5·D6·E3) 는 서로 독립이라 동시 진행 가능.

---

## 변경 로그
- 2026-06-26: 최초 작성. A1(AGE P0 confirmation) ✅ 로컬 docker 실측 완료 반영. 가격=운영중결정·동의문서=전달반영·임베딩=OpenAI 확정 동기화(PLAN_00 §1.1.1).
- 2026-06-26 (동기화): 당일 29커밋 반영 점검 후 상태 동기화 — A5 잔여(vision 워커배선·docker·role_llm_funcs 0) 완료 제거, A10·B3·C2·E3·E4 ⬜→🟡(해당 커밋·잔여 명시), §2 실행순서 갱신. **D34-8 결정 정정**: checkpoint 격리=tenant-prefixed thread_id(app-enforced) + prefix-RLS=실매장 PII 전 방어심도 잔여로 PLAN_34와 일치. 정본=PLAN_00 §1.1.
- **2026-07-17 (drift 동기화)**: 3주간 미갱신으로 누적된 어긋남을 코드 대조로 정정. §F 제목 "전체 미구현, 기획 단계"는 **오기술**이었음(실측 라우트 51·웹 테스트 36 pass) → 하이브리드(BFF·live 7종 GREEN / 정적 프로토타입 잔여)로 재작성, F1 ✅·F2·F3 🟡. **D6(문의하기) ⬜→✅**(백엔드 `/v1/inquiries` `internal_operations.py:2123·2136` + 웹 표면). **B3(checkpoint 격리) 🟡→✅**(잔여였던 prefix-RLS가 `0028_checkpoint_rls.sql`로 구현됨). D2·D5·D7 ⬜→🟡(부분 구현 근거 명시). **D4는 🤖→👤로 소유 이전** — 개발측 완료, 독립 노무 서명 대기. G1·G5 ⬜→🟡🔒(코드 완성, 외부 자원·사인오프 차단). 머리말에 재확인 경고 추가. 근거=clean full run 2290 passed / 0 failed(2026-07-17).
