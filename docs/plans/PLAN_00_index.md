# 구현 계획 — 마스터 인덱스 (PLAN_00)

**My Shop Manager · Implementation Plan Index & ADR**

| 항목 | 내용 |
|---|---|
| 문서 | 구현 계획 마스터 인덱스 (분할 계획 세트의 spine) |
| 상태 | Accepted planning registry — active Phase 1 contracts GREEN, real rollout/human sign-offs pending |
| 작성일 | 2026-06-14 |
| 기반 | `내가게매니저_제품SPEC_v1.0.md` + 진단 보고서 + 데이터소스 리서치 v2.0 |
| 방법 | ralplan 합의(인라인 RALPLAN-DR 심의) |
| 규약 | 전역 CLAUDE.md "Feature Planning & TDD Protocol" + Clean Architecture |

---

## 1. 목적

SPEC을 **구현 가능한 단위로 분할한 상세 계획 문서 세트**로 전개한다. 각 자식 문서는 전역 프로토콜의 TDD 단계(RED→GREEN→REFACTOR)·품질 게이트·Clean Architecture 체크리스트를 따른다. 본 문서는 그 세트의 **인덱스·빌드 순서·공통 규약·ADR**이다.

---

### 1.1 Active Plan Registry

> ### 🔴 사용자 결정 3건 — 외부·인프라 작업 보류 (2026-08-19)
>
> | 항목 | 결정 | 뜻 |
> |---|---|---|
> | 카카오 알림톡(PLAN_37 §3) | **보류** | 채널 개설·템플릿 심사 진행하지 않는다 |
> | Supabase 콘솔 실셋업(PLAN_25 W0.6) | **폐기** | GCP 마이그레이션 때 **다른 DB 로 이전**할 예정이라 콘솔 작업이 무의미 |
> | GCP 배포 사인오프(PLAN_34) | **나중** | 나머지가 어느 정도 마무리된 뒤 진행 |
> | LAB-01 독립 노무 사인오프(PLAN_36·28) | **나중** | 같은 이유로 뒤로 미룬다 |
>
> ⇒ **근시일 사람 작업 0건.** 남은 것은 전부 구현이다.
>
> 🔴 **그 상태가 무엇을 뜻하는지 분명히 해 둔다 — 개발은 계속되지만 출시는 열리지 않는다.**
>
> `lab01_calc_accuracy`·`lab01_eligibility_exposure` 두 행은 readiness manifest 에서
> `release_claim_allowed=false` 로 남고, `labor_rate_set_2026.sql`·`holiday_calendar_2026.sql`
> 은 **DRAFT 로 대기**한다. 즉 LAB-01 은 실 요율이 아니라 초안값으로 돈다.
>
> 🔒 **그러므로 이 보류가 "LAB-01 을 실사용해도 된다" 로 읽히면 안 된다.** 2026 요율·공휴일·
> 5인 분기 계산과 연차/퇴직금 자격 임계가 틀리면 그 책임은 점주가 진다. 코딩 에이전트가
> 사인오프를 대신하거나 readiness 값을 바꾸는 것은 **여전히 금지**다 — 보류는 *"아직 안
> 받았다"* 이지 *"필요 없다"* 가 아니다.
>
> ⇒ 출시 판단(`PLAN_25` W8/W13 파일럿 포함)은 이 사인오프가 돌아온 뒤에 다시 세운다.
>
> ### 🔬 곁가지 — CI 시크릿 진단에서 내가 틀린 결론을 두 번 냈다 (2026-08-19)
>
> `live-adapter-checks` 가 계속 죽어서 원인을 두 번 잘못 짚었다:
> ① *"environment 시크릿이라 안 읽힌다"* → 레포 시크릿으로 옮겨도 실패.
> ② *"`environment:` 선언 자체가 시크릿을 막는다"* → 선언을 빼도 실패.
>
> **답은 측정이 줬다.** 길이만 찍는 스텝 하나:
> `DEEPSEEK_API_KEY len=0 · OPENAI_API_KEY len=0 · CONTROL(discord) len=121`.
> 대조군이 121 이므로 잡은 레포 시크릿을 정상적으로 읽는다 — **두 키가 빈 값으로 저장돼**
> 있었다(`gh secret set` 비대화형 실행 시 stdin EOF → 빈 값이 조용히 저장된다).
>
> 🔒 **②는 교란된 대조였다.** 두 워크플로가 서로 다른 시크릿을 쓰는데 그 차이를
> `environment:` 로 돌렸다. **같은 시크릿을 양쪽에서 보게 하는 대조군**을 처음부터 넣었어야
> 했고, 넣자마자 한 번에 끝났다. 구조 차이를 원인으로 지목하기 전에 **같은 것을 두 곳에서
> 재라**.
>
> 🔒 **카카오 보류는 코드 상태와 이미 일치한다** — `production.env.example` 의 커넥터 목록이
> `none` 이고 `test_no_outbound_connector_is_open_in_the_reviewed_posture` 가 그것을 지킨다.
> ⚠️ 다만 지금 카카오를 막고 있는 것은 그 플래그만이 아니라 **`KakaoNotifyDriver.send` 미구현**
> 이기도 하다. 미구현이 정책 노릇을 하는 상태이므로, 구현하는 날 플래그가 유일한 벽이 된다.
>
> ⚠️ **Supabase 이전은 "콘솔 작업 하나" 보다 훨씬 크다.** Supabase 는 이 레포에서 DB 만이
> 아니라 **인증(매직링크)** 도 맡고 있고, 상태 플레인은 **RLS + `app.tenant_id` GUC**
> (`GucTenantScope`)에 얹혀 있다. 다른 DB 로 옮긴다는 것은 그 셋을 함께 옮긴다는 뜻이다 —
> 이전 계획을 세울 때 이 세 축을 각각 적어야 한다(지금은 결정만 기록하고 착수하지 않는다).
 (운영 상태 단일 표면)

`status`는 세 층으로 분리한다. `doc_status`는 문서 합의 상태, `implementation_status`는 실제 구현 상태, `gate_status`는 capability 착수/출시를 막는 게이트 상태다.

| plan_id | doc_status | implementation_status | gate_status | blocking_gate | next_action | supersedes/superseded_by | last_reviewed |
|---|---|---|---|---|---|---|---|
| PLAN_00 | Accepted | Planning Registry | Open | — | 본 레지스트리 최신화 | supersedes stale "자식 문서 작성 대기" 상태 | 2026-06-18 |
| PLAN_01 | Accepted | Impl Complete (실행계약 GREEN) | Open | — | 포트 freeze 페어 사인오프 + SPEC 코드블록 동기화 완료(2026-06-25). DB 어댑터(PostgresStateRepository·Outbox·GucTenantScope) 로컬 PG 배선 GREEN. LangGraph infra 바인딩 GREEN(`runtime/graph_driver.py`·`checkpointer.py`, PostgresSaver durable HITL — uv.lock 반영 완료, 감사 F-C). **F-D /tick 실배선 GREEN(PLAN_38 Phase 4~7, 2026-06-27)** — capability HITL 그래프가 기본 /tick driver(정책 게이트·budget·모델콜·durable HITL 실구동, INV-1~6 강제). 잔여=Cloud rollout(PLAN_34). **KernelOrchestrator(레거시 OODA) 정리 완료** — PLAN_44 Phase 0(2026-08-14)에서 미배선 오케스트레이터·전용 테스트 3종 제거, 동등 불변식은 살아있는 경로(`test_capability_graph_no_auto_submit`·`test_resume_exactly_once`·`test_runtime_state_machine`)가 강제 | PLAN_26/27 overlay applied · PLAN_44가 에이전트 층 제거 소유 | 2026-08-14 |
| PLAN_02 | Accepted | Impl Complete (어댑터 GREEN, seam 검증) | Open | — | 실 어댑터 배선(Supabase Storage·라이브 키·K-Startup 2차)은 composition root/운영계정 | PLAN_26/27 overlay applied | 2026-06-19 |
| PLAN_03 | Accepted | Impl Complete (전 Phase GREEN, seam) + 실 PG rendered_results(0009, 2026-06-25) | Open | — | Vision provider·Storage는 composition root. PostgresRenderedResultStore(0009)·실 PG cross-tenant 격리 GREEN. 잔여=real VFS/subagent/async adapter 고도화 및 PLAN_37 항목별·다중사진 redesign | 첫 capability 수직 슬라이스 완료 | 2026-06-25 |
| PLAN_04 | Accepted | Impl Complete (전 Phase GREEN, seam) + 실 PG 전체 루프·bizinfo 라이브 검증 + data.go.kr 2차 드라이버(2026-06-26) | Open | — | BizinfoDriver crtfcKey 주입 transport·composition(ingest_bizinfo_grants)·전역 service-role 적재·jsonb 어댑터·라이브 검증 GREEN. **data.go.kr 1421000/bizinfo 2차 라우트 드라이버**(`BizinfoDataGoKrDriver`, 증분 registDe·분야 searchLclasId, 라이브 total=1588 검증, `4371f74`) GREEN. 잔여=공고 cron 적재·real VFS/subagent 운영 고도화 | MON-03 수직 슬라이스 완료 | 2026-06-26 |
| PLAN_05~05B | Accepted | Impl Complete (전 Phase GREEN, seam) + 실 PG 배선(05 staff/shifts 0010·05B MON-02 0006, 2026-06-25) | Open | — | 05(PEO-01) 실 PG staff/shifts·audit 정합(0010)·confirm_schedule store_id GREEN; 05B(MON-02) 실 PG end-to-end(0006)+ModelGateway NVIDIA text provider 배선(OpenAI=OKF 임베딩·비전 전용). 잔여=실 POS·카카오 발송(composition root) | PLAN_25 WBS governs schedule | 2026-07-13 |
| PLAN_06 | Accepted | Active GREEN (privacy/eval/quality/readiness + local deployment readiness deterministic gates) | Blocking | real rollout + human sign-offs | active `awaiting_impl` 0개. 다음은 운영값/법무값 확정과 실 adapter/composition-root 배선 | PLAN_26 overlay applied | 2026-06-25 |
| PLAN_08~23 | Accepted | In Progress (로컬 Postgres/FastAPI composition·web/mobile vertical slice GREEN; PLAN_21→35/36 superseded) | Blocking | vendor/legal/identity/hosted activation | runtime approval CAS→linked outbox→resume, control/quota, POS webhook, eval/canary, growth/internal ops, dashboard/mobile, automation event→review를 로컬 검증. 외부 publish/send·실 credential·hosted rollout은 별도 | PLAN_07 governs Phase 2 | 2026-07-13 |
| PLAN_24 | Accepted event log | Reference | Open | — | 반영 완료 항목을 ADR/CHANGELOG로 승격 | meeting delta source | 2026-06-18 |
| PLAN_25 | Accepted | Execution Plan | Blocking | real rollout + human sign-offs | 라이브 포인터 갱신 완료: M1 포트 freeze 및 PLAN_06/28/29/34 active readiness 충족, 다음 차례=실어댑터/composition-root 배선 + 운영 배포 사인오프 | governs WBS/schedule | 2026-06-25 |
| PLAN_26 | Applied | Overlay Reconciled | Open | — | 잔여 drift 발견 시 PLAN_01/06/25에 흡수 | feeds PLAN_27 | 2026-06-18 |
| PLAN_27 | Accepted as P0 Gate | Active GREEN + 실 런타임 배선(PostgresRunQueue·/tick·GraphDriver) + durable HITL(PostgresSaver·/tick 크로스-tick resume, 2026-06-26) | Blocking | real scheduler wiring | Tasks 0-7 계약/seam + DB-as-queue claim(SKIP LOCKED)·run_tick·실 LangGraph GraphDriver(interrupt/resume) GREEN. **B1 langgraph PostgresSaver**(`8550d6c`, degrade-safe 크로스-인스턴스 durable resume)·**B2 /tick durable HITL**(`c9510a9`, gate 주차 WAITING_APPROVAL→mark_resuming→새 인스턴스 durable checkpoint resume) GREEN. 잔여=Cloud Run/Scheduler 실배포·checkpoint prefix-RLS(D34-8 방어심도)·puller GUC LOCAL 운영 검증 | supersedes weaker runtime wording | 2026-06-26 |
| PLAN_28 | Accepted Overlay | Local readiness tests GREEN; fresh release claim has 2 LAB-01 sign-off blocks | Blocking | `lab01_calc_accuracy`·`lab01_eligibility_exposure` independent sign-off + real rollout | 33 readiness tests pass; manifest correctly retains the two human-verification rows as `release_claim_allowed=false` | complements PLAN_27; does not supersede runtime mechanics | 2026-07-13 |
| PLAN_29 | Accepted Overlay | **트레이스 싱크 = self-host Langfuse로 단일화 (2026-08-15, PLAN_46)** — 프로덕션 조립 `build_trace_exporter()`가 실 span을 Langfuse OTLP로 관통 검증. Active GREEN | Blocking | 운영 Langfuse 인스턴스 배포(**PLAN_34 A.13** — 로컬 스택은 GREEN, 잔여는 in-region 호스팅) | **개정 사유**: hosted LangSmith를 유지하면 싱크가 둘이 되어 국외이전 표면이 두 배다 — Langfuse를 self-host로 고른 이유가 정확히 그것이었다. 메커니즘(OTel + `prepare_trace_export` fail-closed redaction)은 무변경, **목적지만** `/api/public/otel/v1/traces`로 전환. 속성은 `langsmith.*`→`storeos.*` + 매핑 필드 `langfuse.session.id`(세션 묶기 복구, 실측 `sessionId: null`→채워짐). 🔒 필드 집합 불변 — `actor_id`는 여전히 미노출(`langfuse.user.id` 안 준다). OTLP 인증은 `LANGFUSE_*`에서 **파생**(시크릿 두 출처 금지, 갱신 시 조용한 401 방지). **LangSmith 배선은 제거**(2026-08-15, 사용자 지시) — 어댑터·builder·전용 테스트·`LANGSMITH_*` env·CI 시크릿·직접 의존 전부. `RuntimeTracePublisher`는 fan-out이 아니라 단일 싱크 export다. ⚠️ `langsmith` 패키지는 LangChain 전이 의존이라 설치본에는 남는다(우리 배선만 제거). 배포 시크릿 `LANGSMITH_API_KEY`→`LANGFUSE_SECRET_KEY`. 이전 근거였던 **C2 LangSmith 실전송 검증**(`fc1130a`)은 히스토리로만 유지 | complements PLAN_28; does not own manifest schema | 2026-08-15 |
| PLAN_31 | Proposed | Insight Register (Tier 0 applied) | Open | — | Tier 1/2 권고를 대상 PLAN QG에 흡수 완료; 트리아지 후 채택분 ADR 승격 | PLAN_30 핸드북 기반 교차분석; Tier 0 계약은 ports.py 반영 | 2026-06-19 |
| PLAN_32 | Proposed Overlay | AGE 실어댑터 GREEN + RAG-Anything 인입 파이프라인 핵심완성·품질코어·법령 코퍼스 실적재(2026-06-26) | Open | — | **AgeOKFAdapter** GREEN + 실 kp-db 통합테스트 9개. **A5 인입 파이프라인** 전 경로(Ph0~Ph5: MinerU 파싱→임베딩→4스토어, host enqueue→worker→kp-db e2e)·**A6 RELATES traversal**(`c9bd513`)·**A8 인입 거버넌스**(D12/D10/D9, `78f4a15`) GREEN. **하위문서 PLAN_32A**(품질코어: furniture 필터·노이즈 지표·L2 vision 브리지 P0/P1/P2)·**PLAN_32B**(LawDriver·golden 러너·pgcrypto at-rest·코퍼스 manifest·근로기준법145+최저임금법40+기간제법32=217조문 실적재·별표 vision docker 검증 role_llm_funcs 0) GREEN. 🔴 **2026-08-17 잔여 재서술** — 구 문구("A7 dim A/B 동결·A10 인입측 자동승급 e2e·전14법령 대량적재·운영 GCE 배포")는 심각도를 낮춰 적었다. 실측: **(1) 적재 경로가 지금 돌지 않는다** — PLAN_39(2026-07-13/14)가 임베딩에 ModelGateway 예산 회계를 강제하며 `run_context` 를 요구하게 됐고 배치 호출부는 갱신되지 않았다. `_build_okf_adapter` 가 `run_context`/`state_conn_factory` 없이는 `None` 을 돌려주므로 `build_okf_ingest_adapter()` 가 항상 `None` 이다(`composition.py:3444-3457`). ⚖️ *조용히* 깨진 것은 아니다 — `test/integration/test_law_ingest_live.py:29-35` 가 *"LAW_OC를 채워도 A10 전까지 열리지 않습니다(실측 2026-08-16)"* 라고 명시해 뒀다. 문제는 그 사실이 레지스트리에서 "e2e 잔여" 로 축약된 것. 따라서 **A10 의 실체 = 관리자/배치용 run_context 경로 신설**이고 전14법령은 스케일업이 아니라 **원상복구 다음**이다(매니페스트·순회 로직은 `law_corpus.py:23-38` 에 이미 14개 전부). **(2) 제품 기능(업로드→검색)이 HTTP 에 양방향 모두 미배선** — `build_knowledge_ingestion`(`composition.py:3536`) 호출자 **0건**, `api/main.py` 에 `okf` **0건**, 인입 워커 상시구동 배포 정의 없음(`deploy/local/ingest-worker/Dockerfile:3` 이 "운영은 Cloud Run Job" 이라 적는데 그 Job 이 레포에 없다). **(3) A7 은 "미결" 보다 "이미 커밋된 기본값"** — `kp_migrations/0001_okf.sql:17` 이 `vector(1536)`. 바꾸려면 마이그레이션+전체 재임베딩. 전문: `docs/audits/AUDIT_remaining_plan_20260817.md` §10. 🔴 **2026-08-18 정정 — (1)·(2)는 더 이상 사실이 아니다.** **(1)** 적재 경로: `build_okf_ingest_run_context` 신설 + 결정 ⓑ(`PlatformCorpusBudgetLedger`)로 전역 코퍼스가 `graph_runs` 없이 임베딩을 통과한다. **(2)** 제품 기능: `POST/GET/DELETE /v1/knowledge/documents` 가 `KNOWLEDGE_CORPUS_UPLOAD` 플래그 뒤에 섰고, `build_knowledge_ingestion` 호출자는 composition 이며, `ingest-worker` 이미지에 `ENTRYPOINT`(파기 루프)가 생겼다. ⬜ **남은 것은 인입(pending) 소비 하나**이고 그것은 코드가 아니라 **회계 결정**에 걸려 있다 — 업로드 잡은 `scope="tenant"` 이고 계획서 §7 R5·#18 이 *테넌트 인입 예산 상한*을 요구하는데, 그러려면 capability→`feature_ids` 가 필요하고 `F01..F10` 은 도메인 두 곳이 강제하는 **닫힌 열거**에 번호마다 비즈니스 SLI 정의가 붙는다(= 제품 판단). 갈래는 `test_the_worker_is_blocked_by_accounting_not_by_gcp` 가 소유한다 | PLAN_01/02 종속, PLAN_05/03/04 소비처, 배포=PLAN_34 A.12. 설계=PLAN_32 v2.1·하위 32A/32B | **2026-08-17** |
| PLAN_33 | Proposed Overlay | In Progress (P0~P4 소유분 GREEN + P3 local registry/event→review boundary) | Open | — | schedule/event registry와 idempotent review inbox API는 PLAN_07에 위임되어 GREEN. cron/event bus worker와 goal trigger는 fail-closed이고, HITL·promotion 메커니즘은 PLAN_27/11이 소유 | EDD×Loop 합성 thin overlay; 메커니즘 미소유. 반영맵=docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md | 2026-07-13 |
| PLAN_34 | Proposed Overlay | Local Contract GREEN + `/tick` 로컬 런타임·kp-db 기동(2026-06-25) | Blocking | 운영 배포 사인오프 | 배포 기질 제약 6종 흡수 + readiness tests GREEN. `/tick` 엔드포인트·DB-as-queue·graceful drain·kp-db(AGE) 로컬 동작. **D34-11·A.13 신설(2026-08-16): 관측 싱크(self-host Langfuse) 물리 배포를 흡수** — 싱크가 hosted였을 땐 시크릿 한 줄이었으나 self-host 개정(2026-08-15)이 배포 대상을 하나 늘렸고 그 사실이 이 계획서에 반영돼 있지 않았다(언급 0건). 로컬 스택은 기동·실 span 관통 실측 GREEN, 잔여는 in-region 호스팅. 잔여=Cloud Run/Scheduler/Supabase/**Langfuse 스택**/env/secrets/CI 실제 rollout(사인오프) | 배포 토폴로지 overlay; D34-1 자율·주기 / D34-2 Cloud Run+Scheduler / D34-3 DB-as-queue / **D34-11 self-host 트레이스 싱크** | 2026-08-16 |
| PLAN_35 | Accepted | Impl GREEN (도메인·분류기·영속 0007·실 어댑터 루프·점주 알림·e2e, 2026-06-25) | Open | — | 도메인+결정론 분류(grace 5분)·영속(0007)·실 PG 루프·notify_attendance(점주/대표)+e2e GREEN. 잔여=web 표면·카카오 알림톡(PLAN_37 §3) | PEO-01 쌍(계획 vs 실제). LAB-01 입력원 | 2026-06-25 |
| PLAN_36 | Proposed | Impl GREEN (도메인·영속 0008·실 어댑터 루프·선제 지급의무 알림·Ed25519 검수 로더(0013/0037)·web `labor` live 표면) · ✅ W0.5 노무사법 검토 완료 | **Blocking** | `lab01_calc_accuracy`·`lab01_eligibility_exposure` 독립 노무 전문가 사인오프 | 개발측 잔여 없음. `labor_rate_set_2026.sql`·`holiday_calendar_2026.sql`은 DRAFT로 대기하며, 독립 검토자가 `docs/release/lab01/2026-review-package.json` digest에 Ed25519 서명해야 `lab01_rules.py` 로더가 실값을 적재하고 release claim이 열린다. 코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 바꾸면 안 된다 | PLAN_35 기록부 입력. 세무 형제 | 2026-07-17 |
| PLAN_37 | Proposed Overlay | Phase 1 피드백 amendments | Open | — | EXE-01 사진 재설계(항목별·다중·점주선택) + 문의하기(👍👎 대체) + 카카오 부분개방 + 온보딩 동의. 반영 대상 문서 체크리스트 보유 | 기존 capability/UX 변경 overlay | 2026-06-25 |
| PLAN_38 | Accepted | **Phase 1~9 + F-J evidence closeout GREEN(2026-07-17) — 잔여 0** | Open | — | **Phase 4~7(F-D)**: capability HITL 그래프(durable)·sensor 레지스트리·build_model_gateway가 기본 /tick driver(INV-1~6). **Phase 8**: R7 인입방어·env-parity 센서·otel flush·AuditSink·임베딩 비용·setup-once. **Phase 9 GREEN(2026-06-27)**: 9A 드라이버(업로드 매직바이트·notify 채널 allowlist/카카오 injection·OKF vision_gateway 경유 **PillowImageSanitizer** EXIF/bomb 가드)·9B OKF(**KP-db kp_app NOBYPASSRLS RLS** 어댑터우회 직접쿼리로 증명·Cypher lock-in 가드·corpus quarantine 게이트)·9C 동시성(SKIP LOCKED·outbox exactly-once·tick per-conn)·sec-reaudit. **F-J 구현은 age_adapter 단일 트랜잭션으로 반영됨**; rollback/orphan negative test evidence는 2026-07-17 closeout(`test/integration/test_okf_age_adapter.py::test_upsert_is_atomic_across_age_and_pgvector`, 실 kp-db GREEN — 고아 vertex 0 실증). 제외=PLAN_34 위임. 정본=`PLAN_38_audit_remediation.md` | 감사 보고서 evidence closeout 완결. PLAN_01 F-D 행 해소(✅) | 2026-07-17 |
| PLAN_39 | Accepted | **M0.1~M6 production code path + local technical gate GREEN; hosted rollout pending** | Blocking | LAB-01 독립 검수와 protected production environment/GCP WIF·Secret Manager·tenant baseline 입력 후 deploy workflow 실행 | full pytest/security/web E2E/typecheck/build/Docker/Trivy GREEN; NVIDIA GLM live smoke GREEN | PLAN_27 runtime·PLAN_11 eval·PLAN_29 observability 소유권 유지 | 2026-07-13 |
| PLAN_40 | Applied | WP0~WP3 local GREEN (WP3-B manager API/RBAC/briefing·F02 live read model·delegation snapshot replay gate GREEN, 2026-07-17) | Open | — | WP3-B 완료: `/v1/manager` + composition root 배선(`build_manager_service`)·실 PG briefing projection·security RBAC(staff/cross-store/revoked 403)·delegation CAS/replay/precedence/RLS·frozen v3 snapshot 게이트. 다음=WP4 feature productization | Draft family decisions absorbed into owning plans; decision log=`PLAN_40_agentic_manager_adoption_record.md` | 2026-07-17 |
| PLAN_41 | Accepted | Not Started | Blocking | settlement provider/source contract + golden statement | connector decision 뒤 first RED 활성화 | PLAN_40 F05-B split | 2026-07-14 |
| PLAN_42 | Accepted | Impl GREEN (CustomerCase 도메인·PG·manual API·web `reviews` 표면 배선, 2026-07-17) | Open | — | `test/unit/customer/test_customer_case.py` RED→GREEN 완료. `customer_cases.py`(PostgresCustomerCaseService)가 composition root(`build_customer_case_service`)로 배선됨. 잔여=외부 publish/환불·쿠폰은 exact approval/outbox 전까지 계속 금지 | PLAN_40 F08 split | 2026-07-17 |
| PLAN_43 | Accepted | Impl GREEN (incident 도메인·runbook policy·signal worker·PG·API·web `incidents` 표면, 2026-07-17) | Open | ✅ **2026-08-17 해제(태환, `AUDIT_remaining_plan_20260817` §0.5 D-C)** — `F09_INCIDENTS` 를 **켠다.** 🔒 구 문구 *"사람 검토 전 기능을 열지 않는다"* 와 배포 예시(`production.env.example:25` 가 이미 이 플래그를 싣고 있었다)가 **정면 충돌**했고, 그 자세를 `test_the_reviewed_production_posture_round_trips` 가 GREEN 으로 고정해 아무 센서도 못 잡았다. 결정은 **문서 쪽을 고치는 것**이다. 근거: 위험한 하위경로(런북 자동실행)는 `REVOKE INSERT ON incident_runbook_versions FROM app`(`0058:308`)으로 **별도로 잠겨 있어** 켜져도 "직원 신고 → 사람이 직접 종결" 까지만 돈다. ⚠️ **남은 것**: `forbidden_actions` 컬럼은 사람이 채우도록 스키마가 강제하는데 **애플리케이션이 절대 읽지 않는다**(§4) — 실제로 읽어 강제할지, **감사 기록 전용**임을 명시할지 결정 필요. 그리고 검토용 런북 스캐폴딩(PLAN_36 의 review-package 같은 것)이 `inc01` 에는 **아직 없다** | 구현은 GREEN(first RED 4종 GREEN 전환, `build_incident_service` 배선). 잔여=reviewed runbook·forbidden-action registry의 안전·운영 사람 검토와 외부 연락 connector | PLAN_40 F09 split | 2026-07-17 |
| PLAN_44 | Accepted | **✅ Phase 0~5 전량 Complete (2026-08-14)** | Closed | — | 에이전트 실행 층 제거 완료: src 19파일 8,101 LOC, 전체 diff **-18,090줄**. 골격 무손상(수정 4파일 34줄). OpenAPI 166→157(계획 13개→**실측 9개** 정정 — `/tick`·manager case 3종은 에이전트 의존 0). provider **NVIDIA→DeepSeek 7지점** 전환, `deepagents==0.7.5` 고정. 스키마=**(a) 보존**(파괴 0). Phase 1이 삭제 전에 구멍 2개 발견: outbox 직접실행 가드(→Task 3.2a 인가 결속)·체크포인트 살균(→`domain/services/checkpoint_safety.py` 이전). 신설 센서 **57건**(예산 13·체크포인트 31·인가 11·테넌시 2) 전부 뮤테이션 실증. 검증: uv venv 전량 GREEN, security 347·readiness 36·e2e_loop 19(감소분=제거 기능 소유분 일치) | 후속 이식=**PLAN_45**(도너 인수 요구 **125건** 이관). 잔여 사람작업=`HUMAN_ACTIONS.md` §11 | 2026-08-14 |
| PLAN_45 | Accepted | **Phase 1·2·4 Complete · Phase 3 다음 (2026-08-14)** | Open | Phase 3 루프 배선 |  도너 `store-os`(deepagents 0.7.5) 에이전트 엔진을 골격 위에 **접합**. 도너=105파일/5,281 LOC·포트 17개·HTTP 0·진입점 없음·RLS/outbox 없음 → "교체"가 아니라 "접합". 최대 갭=`resolve_chat_model`→`ModelGatewayPort`(단일 지점, 용이)·`ExecutorPort`/`NotifierPort`→approval+outbox(난이도 최고). 인수 요구사항 21건+(PLAN_44 triage (iii)). **결정(2026-08-14): DeepSeek 전환 7개 지점**(`provider_allowlist` 포함 — 누락 시 전 모델콜 fail-closed) · **MCP 통합 배포**(분리 안 함, 재검토 트리거 3종 명시) · **middleware 6종→3종**(골격이 못 보는 것만). **보류: soft memory·model replay 존폐**(기본 처분=보존). **Phase 1**=요구 125건 전건 판정(도너 11·골격 31·신규 51·소멸 32). **Phase 2**=권위 경계 접합부 4종(executor·notifier·model·search) — 도너 집행·알림·모델·검색이 각각 승인stager·outbox·ModelGateway·ToolPolicyGateway 뒤로만 흐른다. 신설 센서 67건·실 PG 6건·뮤테이션 10종. **Phase 2.6/2.7**=도너 엔진 94파일 + 자체 스위트 614 tests 착지(`{domain,application,infrastructure}/agents/`). 🚨 도너에 tenant_id·RLS·outbox·멱등·승인 개념이 **없어**(전 트리 grep 0) 도너 DB 경로(`persistence/postgres.py`, `thread_id=case_id` 체크포인터)는 의도적 제외 — 노무/근태 4파일도 PLAN_35/36 소유라 제외. ⚠️ **착지≠배선**: `/tick`은 여전히 503. 잔여=Phase 3(루프 배선 44건)·5(MCP)·6(계약 회복 검증) | PLAN_39 superseded_by 예정. PLAN_27 골격 계약 준수 필수. PLAN_34 토폴로지 무변경. **P0 활성화 결함·죽은 자산 처분은 PLAN_46이 소유** | 2026-08-14 |
| PLAN_46 | Accepted | **Phase 1~9 Complete (2026-08-15)** — 도너 활성화 종료 | **Blocking** | 🔴 LAB-01 독립 노무 사인오프 · hosted rollout (코드 잔여 0) | **착지 ≠ 활성화**가 이 플랜의 주제였다. PLAN_45가 도너 94파일을 GREEN으로 착지시켰으나 전수 조사에서 **107개 중 53개가 production 미도달**이고 **안전 속성 2개가 꺼진 채**였다(F-1 `AlwaysGrounded`·F-2 `ConsoleNotifier`). 뿌리는 `build_container`의 optional 포트 10개 + 도너 dev 기본값. **P0-A 3건 종료**(`716306d`). **F-11**(도구 호출 채널 미배선) → Phase 3B가 `ModelRequest.tool_schemas`를 1급 계약으로 열고 **C2를 실 DeepSeek로 실증**(2026-08-15). **F-13 신규·해소**: `_messages_payload`·`_to_messages` 양쪽이 `tool_call_id`/`tool_calls`를 버려 **툴 호출 뒤 두 번째 모델 호출이 항상 죽고** 있었다 — C2가 한 턴만 재서 못 본 칸이다(Phase 9). **Phase 8**: 평가=self-host Langfuse, 기존 `eval_automation` 포트 뒤 어댑터. 실 인스턴스 기동·8.3 관통 검증 완료. 승격 판정 단일 소유자(PLAN_11)를 센서로 고정. **실측으로 내린 리스크 3건**: reasoner 비용(0.486 KRW/호출) · grounding 과차단(0/12) · F-11. 잔여는 코드가 아니라 사람 게이트다 | 9 Phase 전부 종료. F-12는 `capability`(비차단) 측정으로 상주 — recursion_limit=30에서 5 pass/1 fail | 2026-08-15 |

| PLAN_47 | Proposed | **Phase 0 진행 중** | **Blocking** | 🔴 **2026-08-17 동기화** — 이 칸은 `PLAN_47` 본문보다 낡아 있었다(본문 `:10` 이 **같은 날** R5·D8-e 해소·B2 완료로 자체 정정했는데 레지스트리만 안 따라옴). 정본은 `PLAN_47 :10`: ~~R5·D8-e~~ 해소(D10) · ~~B2 web 배포 경로~~ 완료(`deploy/web/Dockerfile`·`web-deploy.yml` 실재 — 웹 우선 전환으로 **소멸이 아니라 격상**) → 남은 것 = **P1·P5**(형식상 사람 결정이나 권고 기본값이 `feature_gate.py:71` 에 이미 코드화·가동 중 — 남은 것은 확정 도장) · **B1 과금·PG**(진짜 사람/사업 결정) · **B3 LAB-01 서명**(외부 전문가). ⚠️ **B1 은 확인이 필요하다** — 이 행의 구 `implementation_status` 는 "B1 해소" 라 적었고 `PLAN_47 :10` 은 blocking 이라 적는다. 둘 중 하나가 틀렸고 이 진단은 어느 쪽인지 판정하지 않았다 | 2026-08-14 앱 설계 산출물(`docs/application/` 22문서 + 스토리보드 65화면) 착지 후 **전수 실측**으로 세운 출시 계획. 🔑 **무게중심이 설계 예상과 반대였다** — 기능 백엔드(라우터 15종·`/v1` 계약 157개)와 웹 BFF(40여 라우트 전량 실프록시·표면 24 중 15 실배선)는 이미 두꺼운데, ① **프론트↔백 전선이 한 번도 꽂힌 적 없고**(`web/`에 `.env` 부재 → `STOREOS_API_URL` 미정의 → 전 표면 `503 manager_upstream_not_configured` fail-closed) ② **온보딩·인증이 그린필드**(`legal_holder`·`canonical_store`·`store_claim`·`entitlement`·`provisional` 전부 src 0파일)다. 즉 남은 일의 대부분은 **새로 만드는 것이 아니라 잇는 것**이다. E2E 18건은 `E2E_MOCK=1`로만 돌아 이 공백을 못 드러냈다 — *초록 스위트가 결선을 증명하지 않는다*. **배포 차단 결함 3건**: B1(`backend-deploy.yml`이 미정의 `LANGFUSE_*` 2개 참조 → `set -u` unbound variable 즉사, 유입=`461b1ae` — ✅ **해소 + 센서 `test_workflow_env_parity.py`**) · B2(web 배포 경로 0건) · B3(LAB-01 서명 부재가 **프로덕션 마이그레이션 73건 전체**를 막는다 — 기능이 아니라 롤아웃이 물려 있다) | 설계 정본=`docs/application/`. 배포=PLAN_34, LAB-01 서명=PLAN_36, 인입=PLAN_32 위임 | 2026-08-16 |
| PLAN_48 | Accepted | **Phase 1~4 Complete · Phase 5 Pending** | Open | — | **Phase 5 잔여.** 온보딩 **인증 제거**(사업자 인증 + PASS) = 결정 **[D10]**. 명의자 인증·국세청 진위확인·`identity/sessions`·`business-verifications`·`registration-items`·`/v1/consents` 를 제품 경로에서 제거하고 그 자리에 **결제(D-day 게이트)** 를 넣었다. 22개 설계 문서에 전파 완료. 🔒 죽은 개념이 **문구로 되살아나는 것**을 `web/lib/grace-copy.test.ts` 가 금지 문자열 6종으로 막는다(렌더 테스트는 못 잡는다 — 잘못된 문구도 렌더에 성공한다). `test_no_blocking_uniqueness.py` 가 "차단하지 않는다"를 스키마로 고정(뮤테이션 4회 실측). **2026-08-17 독립 진단**: `web/` 전체에서 D10 삭제 개념 잔존 **1건뿐이고 그것은 금지를 명시한 주석**이었다 — 문서·코드·문구 3층 모두 깨끗 | PLAN_49 가 D10 이후 온보딩 화면을 소유 | 2026-08-17 |
| PLAN_49 | Accepted | **M0~M2 코드 가능분 Complete · M3~M5 부분 · M6 Complete(2026-08-17)** | **Blocking** | 🔴 **미구현 화면 9장 — 전부 백엔드/정책 대기** (2026-08-17 갱신. 정본 = `docs/specs/SPEC_화면_배선.md` §4: ✅34 · 🟡5 · ⬜9, **착수 가능 0장**. 즉 병목이 화면에서 그 앞단으로 옮겨갔다) | **M3 설정 허브 → M4 F05~F10 화면 + `/store` 진입 링크.** ✅ **M6 완료**: 플래그 배포 배선(M6.1 — 미조치 시 BFF 53경로 중 32경로가 `503` 로 조용히 잠겼다) · 저하 경로 3신호(M6.2) · brand-sprite 오탐(M6.3) · catch-all 허용목록(M6.4, **실 경로 주입 1건 발견·차단**, BFF↔백엔드 경로 대조 38→44). **마이파이소 프론트 전면 개정**(기존 `web/` 24표면 → 데모 IA 6 nav 웹 셸). 🔒 **웹 우선**(2026-08-16 사용자 결정) — Expo 는 동결이지 삭제가 아니다. 🔴 **2026-08-17 정정: *"직원 표면은 `mobile/` 이 계속 소유한다"* 조항은 삭제됐다** — `mobile/` 은 설계상 8장인 직원 화면 중 라우트가 **2개**뿐이라 실물 없는 약속이었다. 직원 표면도 `web/` 이 소유하며 `B0`·`F3a`·`F3b`·`F3c` 가 착지했다. 실익=인앱결제 심사 소멸, 대가=푸시·오프라인. §0.4 미구현 5경로(`workspaces/provisional`·`map-confirm`·`map-search`·`subscriptions/current`·`payment-methods`) **전부 구현**. **2026-08-17 독립 진단(subagent 5종, §7.5)**: 백엔드 claim **17/17 사실**(과장 0)이나 프론트는 자기신고보다 얇다 — 화면 **9/23**·셸 이관 **10/37**·배선 실관통 검증 **1/53**. 결함 7건(D-1~D-7) 원장화, 그중 D-1(플래그)이 배포 차단 | PLAN_47 온보딩 도메인·PLAN_48 D10 위임. 배포=PLAN_34 | 2026-08-17 |
| PLAN_50 | Accepted | **Phase 1 Complete (2026-08-17)** | Open | — | 🔴 **`redacted:` 는 지켜지지 않은 약속이었다.** 사고·고객문의 인입이 `redacted:` 참조를 **필수**로 받는데 그것이 가리키는 텍스트를 저장하는 곳이 레포에 **0건**이었다 — 에이전트 경로마저 `f"redacted:{dedupe_key}"` 로 dangling ref 를 만든다(`incidents.py:607`), 도메인 검증은 `startswith("redacted:")` 뿐, 테스트 8곳은 자리표시자. 그래서 F09 는 **사고가 무엇인지 아무도 모르는** 상태였다(직원 접수뿐 아니라 에이전트 생성분도). Phase 1=도메인 규칙+`0078` 테이블(복합FK·RLS·추가전용)+`POST /v1/redacted-summaries` 배선, 신규 테스트 **48건**(도메인 27·라우터 10·PG 7·security 4), OpenAPI 168→**169 paths**. 🔒 D-1 **PII 는 마스킹이 아니라 거부**(한국어 인명 마스킹은 신뢰 불가) — 양성 대조(`119`·`3번 냉장고`·`-18도`)를 게이트로 고정. 잔여=Phase 2(읽기+dangling `resolved:false`)·Phase 3(`F4` 직원 접수 화면+점주 노출) | PLAN_43(F09)·PLAN_42(F08) 공통 의존. 소비자=PLAN_49 `F4` | 2026-08-17 |
| PLAN_51 | Accepted | **Phase 0·1·2·3S·3·4·5a·5b·5c·6 Complete · 7 Partial (2026-08-17)** | Open | — | 🔴 **파이프는 서 있는데 물을 붓는 쪽이 비어 있었다.** 관측 자산(fail-closed redaction·속성 투영·OTLP exporter·인증 파생·내구 trajectory·SIGTERM drain·배포 env)은 전부 구현돼 있는데 실 에이전트 경로가 내는 span 이 **3종**이고 그마저 **서로 다른 trace 로 흩어져** 도착했다. 지금은 실 run 하나가 Langfuse 에서 **trace 1건·span 6개·root 1개**로 보인다(실 싱크 회수 확인). **독립 검토 5건이 REVISE 판정**(`review_plan51_SYNTHESIS.md`, 필수 수정 22건)했고 그중 처방 7건을 교체했다 — 원안이 ① **PII 유출을 지시**(`_safe_ref` 통과형 판별식 + `payload_ref` 무조건 export, 센서 3종이 전부 통과) ② **검증 수단을 잘못된 층에 배치**(배치 전송 실패가 `export()→True` **뒤** 워커 스레드에서 일어난다) ③ **권장한 traceparent 방식이 계층을 만들지 못함**(실측: 형제 N개 + dangling parent, 그런데 테스트는 통과)했다. **Phase 0 신설**(유출 축소·목적지 보증 — self-host 강제가 코드에 0줄이었고 hosted endpoint 가 Basic 인증까지 받았다) · `driver.call` 을 완료 신호에서 **제거**(SPEC:1290 위반 + 카나리가 완료 run 을 전부 error 로 센다) · 커버리지 판정은 **경고+카운터**로 끝난다(raise 하면 관측 미달 하나가 tick 을 무한 재시도로 만든다) · 사람 결정 D-5·D-6·D-7 **전부 확정**(2026-08-17): 단일 프로젝트+**개발자만 접근** · 보존 무제한 수용 · 파기는 **ref 만 남기면 충분**(🔒 전제 = 관측에 원문 없음 → Phase 0 불변식에 의존하므로 SC-8 3중 검사가 하중을 받는다). 잔여 = `usage` 실배선(3층 운반)·span 지속시간(값 있고 운반 없음)·readiness 매니페스트 등재(**소유자=사람 결정**)·제품 API 17곳 커넥션 풀(범위 밖) | 관측 계약 정본=PLAN_29(§B:427 stale LangSmith 방언 정정 대상) · 운영 인스턴스 배포=PLAN_34 · 승격 게이트=PLAN_11 | 2026-08-17 |
| PLAN_52 | Accepted | **Phase 1~6 Complete (2026-08-19)** | Open | — | 🔴 **업로드된 문서가 지식 그래프가 되는 경로는 한 번도 돈 적이 없었다** — `okf_ingest_jobs` 전 기간 0행. 실 워커 이미지 + 실 kp-db + 실 DeepSeek/OpenAI 로 통과시키며 벽 **9개**를 찾아 전부 고쳤다(상태 미러 `eb5b324` · 코퍼스 원장 extraction route `1a198f7` · **`system_prompt` 이 모델에 도달한 적 없음** `fe0eef8` · **런당 모델 호출이 1회** `69978ba`+`72e6d97` · 게이트웨이 오진단 `f5f3014` · 조립 게이트+CI `f8e5714` · 모델명 마이그레이션 `dd8c1b1` · **LightRAG 리더 롤이 문서 원문 열람 가능** `130bbc9`). 최종 실측: `doc_status=processed` · `vdb_entity=24` · `vdb_relation=24`, 한국어 엔티티·관계 정상. ✅ **운영 실행 수단 배선 완료(2026-08-29, 진단 A10)** — 구 문구는 *인입·파기 워커에 Cloud Run Job 이 없고 이미지가 push 되지 않는다*였다. `backend-deploy.yml` 이 이제 `store-os-okf-worker` 이미지를 빌드·push 하고 Job 둘(`OKF_INGEST_JOB`·`OKF_PURGE_JOB`)과 Scheduler 둘(`*/10`·`*/5`)을 만든다. 🔒 그 공백을 등재하던 3단언이 실제로 빨개져 이 갱신을 강제했다. 이제 같은 자리가 **양성 센서 5건**으로 바뀌었다(잡·스케줄·이미지 다이제스트·쓰기 DSN 격리·취약점 게이트 부재의 명시). ⬜ 잔여는 코드가 아니라 **값**이다 — `GCP_KP_INGEST_SECRET_REF`(KP 쓰기 DSN)와 `GCP_OKF_*` 변수 4개가 protected `production` environment 에 있어야 하고, 그건 B6·D 그룹이다 | PLAN_32 인입 메커니즘의 조립 층. 물리 배포는 PLAN_34 A.12 소유 | 2026-08-19 |
| PLAN_53 | Draft | Pending (착수 전) | Open | — | 🔴 **2026-08-20 실 백엔드 관통 검증에서 5건.** 관통 자체는 된다(34 라우트 200 · 쓰기 UI→BFF→API→DB 왕복 · Playwright 90/90). 핵심은 **F1 이 살아남은 방식**이다 — `auto_closed_count` 를 웹이 읽고 백엔드가 **한 번도 만들지 않는데**(`grep src/` 0건) 유닛도 E2E 도 영원히 초록이었다. 그 필드가 존재하는 곳이 `briefing-triage.test.ts:131` 과 fixture `manager-briefing-e2e.ts:166` 둘뿐이라 **테스트가 production 이 못 만드는 값을 스스로 공급**했다. 게다가 이 공백은 `test_bff_backend_path_parity.py` docstring 이 *"스키마·응답 형태는 보지 않는다"* 로 **이미 적어 두었다** — 적는 것과 센서를 만드는 것은 다른 일이다. Phase 1 = 계약 필드 parity 센서(그것이 F1 의 RED), Phase 2 = 생산, Phase 3 = 갈래 쿠키 함정(fixture 신원+실 권한 혼합이 인가 결함처럼 보이는 403 을 만든다), Phase 4 = `/v1/onboarding/status` 화면당 2~3회 중복(`AppShell.tsx:40` + `React.cache()` 0건), Phase 5 = **prod 빌드 관통이 로컬에서 원리적으로 불가**(`/api/test/session` 이 404), Phase 6 = 로컬 E2E 플래키(로컬 11 workers vs CI 1) 🔴 **D-1 미확정으로 Phase 2 차단**: *"무엇이 자동 종결인가"* 판별식이 사양에 없다(`grep auto_clos src/` 0건). 노출 **요구**는 정해져 있다(`41_기능별_화면_매핑_F01-F10.md:86` L4 투명 노출) — 요구는 결정, 정의는 공백. D-2·D-5 는 **측정 후** 묻는다. D-3 = Phase 5 를 PLAN_34 에 위임할지 확인| 진단 출처=`docs/operations/E2E_관통검증_리포트_20260820.md`. Phase 5 는 PLAN_34 A.12 배포 영역과 겹칠 수 있다(D-3) | 2026-08-20 |
| PLAN_54 | Draft | **§4 62/62 Phase 착지 · M1~M5 Exit 실측 완료 — M1 4/4 · M2 2+2부분 · M3 대체측정 · M4 3+1부분 · M5 2+1부분(`e2e:live` 33 passed 실행 검증) (2026-08-24)** | Open | — | 🔴 **2026-08-21 업무 9묶음 완결 로드맵 (thin overlay).** 진단(`14_업무묶음_구현진단`)이 기능을 사용자 업무 9묶음으로 다시 묶어 완결률을 쟀다 — 38%. 결론은 *"백엔드가 없다"* 가 아니었다: FastAPI 179 경로/201 오퍼레이션·BFF 64 라우트가 실재하는데 **누를 버튼이 없다**. 진짜 백엔드 공백은 둘뿐(운영 세션 생성 — `operation_sessions.py:984` 에 INSERT 는 있으나 HTTP 라우트 0·production 호출자 0; 실행 승인 대기열). ⚠️ **구현 결함이기 전에 설계 범위다** — `SPEC_화면_배선` 48장이 화면마다 상류를 **조회 1개씩만** 배정한다. 그래서 2026-08-17 감사의 *"안 만든 것 0장"* 과 진단의 *"행동 화면 0장"* 이 둘 다 참이다. **M0 ✅ Complete**(시연 방어 — 시드 UTC 영업일 3곳 → `SEOUL_TODAY`, 브리핑 카드 3장 복구, ③단계 spec 신설, `e2e:demo` **44 passed**). **다음 한 걸음 = x5**: 이 브랜치는 CI 가 **아예 돌지 않는다**(트리거가 `pull_request`+`push:[main]`) — draft PR 하나로 붙인다(1.5h). 총량 ≈61 dev-day(9묶음 40.13 + 횡단 5.5 + 통합세금 15.0), 유효 2.4 FTE 로 6.5~7주. ⚠️ 에이전트 층 추정이 2.6배 갈린다(4.5 vs 11.7) — 61~70 으로 읽는다. 🔵 **2026-08-24 동기화**: §4 의 **62개 Phase 가 전부 착지**했다(항목↔커밋 대조는 PLAN_54 §10). C6-6 이 마지막이었고 그것만 커밋이 둘이다 — `7ab1bd7` 은 *"부르는 곳이 없다"* 를 **센서로 등재**한 것이고 실제 배선은 `f6164f3` 다(등재를 착지로 세면 이 칸이 두 달 먼저 초록이 된다). 🔴 **그러나 착지 ≠ 마일스톤 Exit 이다** — §2 의 Exit 은 완주(실 PG 왕복·브라우저 완주·뮤테이션)를 묻고 **조항별 대조를 한 적이 없다**. 이 레포는 *"착지 ≠ 활성화"* 를 PLAN_45→46 에서 이미 겪었다(94파일 GREEN 착지 뒤 53개 production 미도달). 🔴 **x5 는 사용자 지시로 보류** — 두 워크플로가 `push:[main]` 이라 이 브랜치는 CI 가 **한 번도 돌지 않는다**. 따라서 위 62개의 초록은 전부 *"작업자 기계에서 초록"* 이며, 이는 결함이 아니라 **알고 받아들인 상태**다. 🔵 **같은 날 이어서**: **M1 Exit 4조항을 조항별로 실측해 전부 충족**시켰다(②·③은 뮤테이션·실측이 이미 조항이 요구한 그대로 되어 있었고, ①·④는 공백을 찾아 그 자리에서 메웠다 — ① `preparation_boundary` 가 함수 파라미터로 건네져 기존 별칭 추적이 닿지 않는 무검증 자리였다, ④ `_MIN_COMPONENT_TEST_FILES` 하한이 실제 20장인데 1이라 19장이 지워져도 통과였다). `pytest test/harness` 372 passed(370+2). 🔵 **이어서 M2**: 서술(8/21)이 낡아 "세션 라우트 없음"이라 적고 있었는데 C5 Ph1(`2764a7b`)이 이미 열어 뒀다 — `openapi()` 로 재측정. 4조항 중 ①은 충족, ②는 공백(면제 화면 렌더 테스트 0줄)을 찾아 `InspectionSession.test.tsx` 신설로 메웠다(20→21장), ③은 실 PG 로 증명되나 브라우저 완주가 없어 부분 충족, ④는 ②·③이 브라우저 완주가 없어 잴 대상 자체가 없다(미측정). 🔵 **이어서 M3**: §2 에 M3 `**Exit**` 줄 자체가 없다(계획서 저작 공백, 5개만 존재) — §2 를 임의로 고치지 않고 형제 마일스톤 모양의 **제안**을 PLAN_54 §10 에만 적어 그것에 대고 쟀다. C9(지원사업)은 API 완주까지는 실 PG·뮤테이션으로 증명되나(`test_grant_dossier_completion.py`) 운영 인입 Job 배포는 PLAN_34 소유의 별도 rollout 대기(코드/IaC 는 C9-7 에 착지). C7(손님 접점)은 각 라우트가 실 PG 로 개별 증명되나 C7-7 이 새로 이은 3단 연쇄는 컴포넌트 레벨(fetch 스텁)까지만. 둘 다 브라우저 완주 0건. 🔵 **이어서 M4**: 4조항 중 3개 충족 — ② `graph_runs`·`approval_requests` 둘 다 production-path 실 PG 테스트로 확인, ③은 `policy_hook.py:781`(`PolicyBoundExecutor.execute` 의 raise 가드)을 직접 `if False:` 로 무력화해 2테스트 RED 확인 후 원복 GREEN(관련 3파일 50 passed)으로 **이번에 직접 검증**, ④ `driver_kind:"agent"` 실 PG 확인. ①은 부분 충족 — run 생성·승인 staging·검토함노출→승인→resuming 전이가 각각 다른 real-PG 테스트 3개에 조각나 있고 하나로 잇는 테스트가 없다(상세 PLAN_54 §10). 🔵 **이어서 M5**: 코드를 읽는 대신 `pnpm run e2e:live` 를 실 Postgres 위에서 직접 실행했다 — 33 passed, 0 failed, exit 0. ①(등록→결제→활성 완주)·③(`/work` 403 이 설명으로 읽힌다, 테스트 이름에 `[M5 Exit ③]` 로 그대로 태그돼 있다) 은 실행으로 충족 확인. ②는 부분 충족 — 초대 수락이 `users`·`staff`·`tenant_memberships` 를 실 PG 로 만드는 것은 확인했으나, Exit 문구가 함께 명명한 `shifts`·`attendance_records` 는 이 스위트 어디에도 문자열 자체가 없어(0건) 만들지도 세지도 않는다(백엔드 real-PG 커버리지는 별도로 있음). M1~M5 Exit 실측이 이것으로 일단락됐다 — M6 은 사람·계정 작업이라 대상 밖. 🔵 **같은 날 이어서 잔여 4건 진행**: **M5②** shifts·attendance_records 실측 — attendance_records 는 직원 세션으로 `/work` 출근→퇴근 완주해 충족, shifts 는 requester 가 자기 승인함에 못 뜨는 maker-checker 이중 시행(list-query+processor 두 계층)이 원인이라 결함이 아니라 구조적으로 닫을 수 없음을 증명(`c7ad296`). **M2**: `09-checklist-and-inventory.spec.ts` 신설로 ②③④ 전부 브라우저 완주로 충족 전환 — 가는 길에 `reset_live_e2e.py` 의 `work_sessions`/`attendance_records` 미청소와 `OrderProposalStart.tsx` 의 `useState` 초기화 함정(재고 0개 매장이 첫 재고를 적고 곧바로 발주안을 만들면 버튼이 영구 비활성) 둘 다 발견해 같은 커밋에서 수정, 38/38 통과(`895b09a`). **M3**: C7 세그먼트→캠페인→발송안 3단 연쇄를 API 로만 실 PG 관통시키는 테스트를 신설해 ①을 조각 단위에서 연쇄 단위로 승격(`4974c58`). 🔵 **같은 날 다시 이어서 M4①·live E2E 잔여**: `test_mon03_agent_lifecycle_pg.py` 신설로 run 생성→interrupt→승인→resume→완주를 한 실 PG 테스트로 이어 M4①을 충족 전환(`c81b7e3`) — mon03 이 production 에서 절대 interrupt 하지 않는다는 기존 사실에 더해 interrupt→승인을 잇는 다리가 production 코드에 아예 없다는 새 구멍을 발견해 test-only 다리로 우회(production 코드 변경 없음, 별도 PLAN 여부는 미정). 이어서 C7·C9 live E2E 스펙(`10-campaigns.spec.ts`·`11-grants.spec.ts`)을 신설해 M3 의 브라우저 완주를 충족 전환하고 풀스위트 40/40 으로 확인(`f689015`) — 가는 길에 이 하네스 자체의 구멍 둘을 더 찾아 고쳤다: `reset_live_e2e.py` 가 F07(재고·발주) 증빙 6표+`inventory_items`+`manager_cases` 를 매장 삭제 전에 안 지워 두 번째 전체 실행마다 FK 위반으로 죽던 것(`9975ad7`), `auth.setup.ts` 의 세션 `actorId`(임의 이메일)와 dev bypass 가 항상 돌려주는 `identity.actor_id`(고정 UUID)가 달라 본인전용 쓰기(`POST /api/consents` 등)가 전부 403 이던 것(`f689015`). **PLAN_54 코드 쪽 잔여 = M4①의 interrupt→승인 다리를 production 코드로 만들지(별도 PLAN 여부 plan 소유자 판단) + C9③ 운영 Cloud Run Job 실배포(PLAN_34 소유, 코드/IaC 는 이미 착지) 뿐** | 메커니즘 미소유(thin overlay). 소유자: PLAN_03·04·05·05B·14·16·18·35·36·40·42·43·45·46·47·49·50·53 | 2026-08-24 |
| PLAN_55 | Draft | **Phase 5.0 Complete · 5.A Complete · Phase 1 RED (2026-08-24)** | Open | — | 🔴 **UI/UX 전면 재설계 + 실행형 채팅 표면.** 사용자 지적 3건(*UI/UX 가 별로다 · 채팅형 UI 가 없다 · MyPAISO 와 전혀 다르다*)에서 출발. 진단: ① 지금 화면은 `demo/cheongsolro9` **고객사 스킨**이라 마이파이소와 다른 것이 정상이고 ② 그것과 별개로 구현이 설계 정본(`prototypes/데모웹앱/웹버전` 26화면)을 따라간 적이 없다 — 프로토타입 W-TODAY 는 KPI 5·긴급 배너·체크박스 승인표를 갖는데 구현 `/today` 는 KPI 3·배너 없음·`자세히 보기` 링크뿐(1차 진단 `10_UIUX_진단` §3.2 가 이미 *"확인하는 방법이 화면에 없다"* 로 등재) ③ 채팅은 빠뜨린 것이 아니라 SPEC §1.4·§5.1 이 **명시적으로 배제**한 것. **사용자 결정 3건(2026-08-24)**: 브랜드=청솔로9 유지 · 채팅=**실행형까지** · 순서=**병행**(트랙 A 디자인 / 트랙 B 채팅, 접점은 `AppShell.assistantSlot` 하나). 🔵 **Phase 5.0 Complete** — SPEC §1.4·§5.1 개정. 원 비목표를 **지우지 않고** 경계를 명시했다(*채팅이 유일한 입구*는 여전히 금지, 넓힌 것은 조회와 승인 행 생성 둘뿐, 자동 제출 금지 T3 불변). 🔵 **Phase 5.A Complete** — 집행형 권위 계약을 열었다. 🔒 **집행 = 효과가 아니라 승인 행 생성**(`ApprovalBoundExecutor`): 채팅 성공 응답이 *"보냈습니다"* 가 아니라 *"승인 대기 1건을 만들었습니다"* 다. 배선은 이미 서 있었고(`composition.py:2876`) 비어 있던 것은 **권위 계약 3줄**이었다. RED(센서를 목표 상태로 재작성)→GREEN→**뮤테이션 2건**(①`lab01` 투입 시 4개 불변식 동시 발화 ②카탈로그만 되돌리면 양방향 단언 **정확히 1건** — 좁은 뮤테이션이 좁게 터져 도구 정상 확인)으로 완주. 🔴 **집행 대상이 3→2 로 줄었다**: `PLAN_54 M4` 는 `exe01`·`peo01`·`peo02` 를 지목했지만 그 문장은 **F03 확정 집행이 결정론 경로로 배선되기 전에** 쓰였다 — `peo01` 은 판단이 preparation 에 얼려 `aggregate_payload_hash` 로 결속돼 있어 ReAct 가 다시 판단하면 갈라지고 그 어긋남은 **점주가 승인을 누른 뒤에야** 드러난다. `test_prepared_decision_consumer.py` 가 이 부재를 이미 단언으로 지키고 있었고 내 변경을 그 자리에서 막았다(**좁은 실행이었으면 놓쳤다** — `test/harness` 전체 1,407건을 돌려 잡았다). 제외 사유를 **구별해 기록**: `lab01`=노무사 Ed25519 서명 대기(오면 열린다) · `peo01`=결정론 경로 소유(**영원히 안 열린다**). 🔵 **Phase 1 RED** — 디자인 스케일 센서 신설. 실측: `globals.css` 858줄에 `font-size` **145건 16종**·`border-radius` **67건 8종**·간격 **319건 20종+** 이 스케일 없이 흩어져 있다(17·19·22px 같은 1회용 값). 전략은 일괄 재작성이 아니라 **래칫** — 시연 직전에 858줄을 갈아엎으면 47화면에 회귀가 난다. 가는 길에 **파서를 두 번째로 같은 함정에 빠뜨렸다**(주석 속 `--sub:` 를 선언으로 읽음, 2026-08-21 에 `brand-tokens.test.ts` 가 겪고 고친 그 버그) — 수정이 파일 하나에만 있었기 때문이라 `css-tokens.ts`·`contrast.ts` 로 **파서·대비계산을 단일 출처화**했다. 잔여 = Phase 1 GREEN(스케일 선언)·2(셸 라이트 전환 + 이모지 3개 제거 + 슬롯)·3(프리미티브)·4(어휘·내부식별자 노출)·5.B(대화 계약)·5.C(채팅 UI)·6(시연 12화면) | 선행 진단=`docs/biz/청솔로9_미팅_20260822/10_UIUX_진단_개선계획.md`(Phase 1~5 종료) · 설계 정본=`prototypes/데모웹앱/_설계브리프.md` · 집행 배선 소유=PLAN_54 C3 · `lab01` 게이트=PLAN_36 | 2026-08-24 |
| PLAN_56 | Draft | **Phase 1 Complete (2026-08-25)** | Open | — | 🔴 **화면 정보밀도·분석 깊이 보강.** 시연 캡처 8장을 보고 나온 사용자 피드백 7건(정책이 얇다 · 화면이 monotone · 마진에 원가/공헌이익이 없다 · 알림함에 정보가 없다 · 운영허브에 볼 것이 없다 · 승인함에 판단 근거가 없다 · *"금액만 찍혀 있는 것보다 다른 형태"*)에서 출발. 🔴 **진단: 화면이 얇은 첫 번째 이유는 자료 부족이 아니었다** — 계약(DTO)과 렌더 코드를 대조하니 백엔드가 이미 보내는데 화면이 안 읽는 필드가 알림함 **26/31** · 마진 줄 **8/13** · 정책 5+3 · 승인함 7 이었다(실측 2026-08-25). 이 레포 **다섯 번째** 같은 결함이다(`parser-discards-what-backend-sends` · PLAN_54 C2 의 마진 6필드 유실). **사용자 결정 D1~D5 확정**: 변동비=메뉴별 부자재·포장 **금액**(요율인 결제·배달 수수료는 v1 범위 밖 — 판매가가 바뀌면 조용히 틀리므로 `excluded_costs` 에 남긴다) · 재료비는 **쪼개지 않음** · BEP **만들되 `forbidden_claims` 를 고쳐 적는다**(`operating_profit` 금지는 유지) · `staff.hourly_wage_krw` **추가**(개인 임금 정보라 읽기 경계·RLS·트레이스 제외·파기 넷을 RED 로 먼저) · 공석 정의는 만들지 않음. 🔵 **Phase 1 Complete** — 시각 어휘 프리미티브 **7종**(구성막대·격차막대·스파크라인·사분면·히트맵셀·파레토·도넛) 신설 + **계약 커버리지 래칫 센서**. 🔒 프리미티브는 *거짓말이 될 입력을 렌더 전에 거부*한다 — 합이 안 맞는 구성은 정규화 없이 `null`, 자료 없는 날은 0 이 아니라 빈칸, 그림 옆에 항상 같은 값의 텍스트, **조각 2개 이하 도넛은 막대로 대체**(사용자 질문 *"파이그래프는 어떠니"* 에 대한 답 — 각도는 근접값 비교에 약해서 카페라떼 62.5% 와 바닐라라떼 61.8% 가 **2.5°** 차이다). ⚠️ 커버리지 센서는 *소스에 접근 모양이 있는가*만 본다 — **얇아지는 것은 막지만 두꺼움을 증명하지 않는다**(정책 화면이 `thresholds` 를 새 정책 payload 로만 읽어도 통과). 표시 쪽은 `e2e/demo/tests` 가 지킨다. 가는 길에 첫 CSS 가 원시 px 9개로 래칫에 걸렸고(`gap: 6px`·`font-size: 18px`) 클래스 4개가 정의 없이 쓰였다 — 둘 다 기존 센서가 잡았다. 뮤테이션 2건(예산 −1 · 소비자에서 `row.zone` 제거) 전부 CAUGHT. 잔여 = Phase 2(마진 9열+클릭 상세 도넛)·3(공헌이익·BEP, 백엔드)·4(정책 기능 10종 매트릭스)·5(승인 결정 카드)·6(알림함)·7(운영허브 실지표+근무표 히트맵)·8(**시연 문서 캡처 29장이 전부 낡았다** — 구 어두운 셸 화면이고 재생성 스펙은 `fullPage:false` 라 긴 화면이 잘린다) | 선행=PLAN_55(셸·표·프리미티브). 피드백 출처=2026-08-25 시연 캡처 리뷰. 마진 계약 소유=PLAN_54 C2 · 근무표 매트릭스=PLAN_55 C4 | 2026-08-25 |
| PLAN_57 | Draft | **Complete (2026-08-25)** | Open | — | 🔴 **점검 현황의 쓰는 쪽 — 사진 제출 경로 + 자동배정 신호.** `PLAN_56` 으로 빈 표를 채우다 그 뒤에 숨어 있던 것이 드러났다: 화면이 **없는 기능 둘을 말하고 있었다**([[empty-table-hides-a-false-green]]). ① `자동 처리된 것` 구획이 그리던 것은 `tasks.filter(overdue)` — 그냥 기한 지난 업무였고 봉투에 자동배정 신호가 아예 없다. ② `체크 판정` 표의 값은 시연 시드가 raw INSERT 로 심은 것이었다 — `drivers/web_upload.py`(완성)와 `use_cases/receive_manual_photo.py`(완성)의 **호출자가 둘 다 0건**이라 `manual_checks` 는 읽는 쪽만 있었다([[readers-without-a-writer]]). **사용자 결정 2건(2026-08-25)**: D1 자동배정=백엔드에 신호를 만든다(문구만 바꾸지 않는다) · D2 체크 제출=직원 사진 제출 경로를 만든다(시드로 두지 않는다). 🔵 **Phase 1 Complete** — 거짓말부터 멈췄다(제목 `기한이 지난 업무`, 자동판독 주장 제거, 하단 문구를 참인 부정문으로). 뮤테이션 2건 CAUGHT. 🔵 **Phase 2 Complete** — 판정을 **증빙과 다른 표**에 append-only 로 쌓는다(`manual_check_judgments`, 마이그레이션 0092). 증빙을 UPDATE 하면 *"원래 무엇이 제출됐나"* 가 사라진다. append-only 는 주석이 아니라 **권한**으로 강제한다(`GRANT SELECT, INSERT`). 가는 길에 `manual_checks.submitted_by` 가 홀로 `uuid` 인 것을 발견해 `text` 로 넓혔다 — 제품의 actor id 는 어디서나 text 라, *"쓰는 쪽이 없다"* 위에 **"쓰려고 해도 타입이 안 맞는다"** 가 한 겹 더 있었다. 또 `test/conftest.py` 의 격리 목록에 **42개 테이블이 빠져 있던 것**을 찾아 `pg_tables` 와 양방향 대조하는 센서로 등재했다. 🔵 **Phase 3 Complete** — 제출 라우트(`POST /v1/operations/manual-checks`) + BFF + 직원 `/work` 업로드 폼. 통합 16 · AST 호출자 센서 3(양성 대조 포함) · 웹 유닛 6. 🔒 토큰 검증기 자리에 **세션**을 넣되 주체가 일치할 때만 tenant 를 내준다 — 나중에 누가 클라이언트 입력을 그 자리에 흘리면 그 순간 거부된다. 가는 길에 `test_clock_injection_hygiene` 가 **주입 시계 우회**를 잡았고(그 상태에서는 KST 자정 경계 테스트를 *쓸 수조차* 없었다) 고친 뒤 경계 3건(UTC 15:00 앞뒤 1초 + 일치구간 양성대조)을 신설했다([[timezone-boundary-defects]]). 🔵 **Phase 4 Complete** — 판정 라우트 + 점주 판정 칸. 🔒 붙일 수 있는 판정은 **봉투가 정한다**(`available_judgments`) — 화면이 상태를 보고 다시 계산하면 눌렀을 때 409 가 나는 버튼이 생긴다([[ui-capability-vs-backend-authority]]). 🔴 멱등키가 처음엔 `crypto.randomUUID()` 여서 **주석이 약속한 멱등을 지키지 못했다**(난수 키는 재시도와 두 번째 행동을 구별하지 못한다) — `judge-<증빙>-<판정>` 으로 고치고, 그것이 안전한 전제(한 증빙에 같은 판정이 두 번 붙지 못한다)를 전이 그래프를 **실제로 걷는** 도메인 센서로 고정했다. 뮤테이션 4건 전부 CAUGHT(청크 제거·난수 키·`judgeable` 기본값 뒤집기·시계 우회). 🔵 **Phase 5 Complete** — 자동배정 신호를 **새 자료로** 만들었다(마이그레이션 0093 `assignment_origin`/`assignment_basis`, `POST /v1/staff-tasks/auto-assign`, 봉투 `normal_summary.auto_assigned_tasks`). 🔒 `allowed_a0_actions` 를 **읽되 도구 게이트웨이는 건드리지 않았다** — 그 잠금이 지키는 것은 *"정책 한 줄이 R3 알림을 동기 실행으로 바꾸지 못한다"* 이고, 업무 지시에는 원래 승인 게이트가 없다. 우리가 연 것은 **담당자 선택**이지 새 실행 권한이 아니다. 🔴 마이그레이션의 `CHECK` 이 처음엔 **NULL 을 통과**시켜 막으려던 바로 그 행(근거 없는 `auto`)만 정확히 새 나갔다(`btrim(NULL) <> ''` = NULL, SQL 은 NULL 을 위반으로 세지 않는다) — 통합 테스트가 `DID NOT RAISE` 로 잡았다. 거절은 **셋으로** 가른다(`policy_absent`·`policy_forbids`·`no_candidate`) — 점주가 해야 할 행동이 셋 다 다르다. Phase 1 의 제목은 **되돌리지 않았다**: 그때 지운 것은 *기한 지난 업무를 자동이라 부르던 것*이고 지금 만든 것은 다른 자료다. 🔵 **Phase 6 Complete** — 시연 시드가 이제 **제품 경로로** 증빙을 만든다(`submit_manual_check`+`judge_manual_check`+`auto_assign_staff_task`), raw INSERT 금지를 AST 센서로 등재(🥇 docstring 을 걷어낸다 — 새 함수의 *"예전에는 INSERT … 였다"* 라는 **설명**이 첫 실행에서 그대로 걸렸다). 가는 길에 **조립 지점이 `storage=` 를 넘기지 않는 것**을 발견했다 — 라우트·BFF·화면이 다 있는 채로 사진 제출은 **모든 환경에서 503** 이었다([[wiring-exists-vs-wiring-runs]]). 그리고 데모 리셋이 시드가 만든 자동배정 업무를 *"스위트가 만든 것"* 으로 보고 **매 실행 앞에서 지우고 있었다**([[sync-list-cannot-count-itself]] — 제목이 함수 안 리터럴이라 보존 목록이 그것을 몰랐다) | 선행=PLAN_56(빈 표를 채우다 발견). 자동배정 게이트 소유=PLAN_54 C3 · 업로드 드라이버=PLAN_02 · 수신 use case=PLAN_03 | 2026-08-25 |

### 1.1.1 Remaining Implementation Scope & Human Gates (2026-07-17 동기화)

| PLAN_58 | Draft | **Phase 0·A0·A1·2·3a Complete (2026-08-26)** | Open | — | 🔴 **시연 LLM 가동 — 대화 표면 LLM + exe01 집행.** 08-22 시연에 AI 가 하나도 안 보인 원인은 *"안 켰다"* 가 아니라 **LLM 으로 들어가는 살아 있는 입구가 0개**였다는 것. 🔵 **Phase A1** 대화 표면을 우측 상단 헤더 → **우하단 앵커**로 옮기고 재설계(사용자 요구 2026-08-26). 선행 세션이 우하단을 *"상담 위젯의 형태"* 로 거부해 뒀는데, 그 성질을 만드는 것은 좌표가 아니라 **라벨 없는 원형 버블**이므로 앵커만 옮기고 라벨·정보구조는 그대로 뒀다. 가는 길에 결함 2건 (입구가 표 마지막 줄을 덮음 · 375px 에서 패널이 레일을 덮음) — 둘 다 기존 5개 기하 단언을 **전부 통과하는 상태**에서 어겼다. 🔵 **Phase A0** 시연 마진 순위가 **뒤집혀 있었다** — 캡처 spec 의 `DEMO-LATTE`(팔수록 손해) 26행이 누적돼 수성점이 62.5% 로 시나리오가 지목하는 칠곡점(63.1%)보다 낮았다. 리셋 확장 + **생산자 역추적 센서**. ⚠️ 착수 근거였던 *"menu_costs 가 2곳뿐"* 은 **틀린 진단**이었다(조인이 테넌트 기본 행을 떨어뜨렸다) — 살아 있는 API 에 직접 물어 뒤집었다. 🔵 **Phase 2·3a** 대화 표면이 **실 DeepSeek** 를 탄다. 정책은 `platform_snapshot_for` 로 얼려 **도구 0개**(프롬프트가 아니라 정책이 실행을 막는다). 규칙이 놓치거나 **틀리던** 질문을 모델이 잡는다 (*"어느 지점이 제일 안 남아요?"* → 규칙 `store_list`❌ / 모델 `margin_ranking`✅). 🔴 문을 열며 **선행 결함 1건**을 찾았다: `platform_snapshot_for` 가 `NoDelegationDeclaration` 에 없는 필드를 읽어 **부르는 순간 죽었다**(PLAN_54 C3 이 해시에 두 줄을 더한 자리). 유일한 production 호출자인 OKF 인입이 아직 안 돌아 아무도 몰랐다 — **OKF 인입도 같은 자리에서 죽는다**. 잔여 = Phase 3b(문장 생성·포트 계약 확장)·1·4(스트리밍/SSE) · 갈래 B(5 관측 writer·6 exe01 집행·7 A+C 사슬)·8(시연 마감) | 선행=PLAN_55 Phase 5(계약 소유)·PLAN_57(`manual_checks`·`staff`·`attendance_records` 를 채워 갈래 B 차단 해제). ⚠️ **번호 주의**: `PLAN_56` 은 화면 정보밀도(`PLAN_56_screen_depth.md`)이고 이 문서는 **58** 이다 | 2026-08-25 |
| PLAN_59 | Draft | **Phase 1~9 Complete (2026-08-27)** | Open | — | 🔴 **디자인 리뷰 리메디에이션 — 81건.** 서로 다른 시점 6개(흐름·상태·반응형·접근성·모션·토큰)이 실 백엔드·실 Postgres 위에서 독립으로 계측해 89건을 내고, 수렴 8건을 접어 81건(P0 3·P1 35·P2 34·P3 9). 진단 정본=`docs/design/design-review-2026-08-26-점주-일상흐름.md`. **사용자 결정 4건(2026-08-26)**: DC-01 ≤768px 하단 탭바 · DC-02 다단 프리셋을 내린다 · DC-03 동의 화면을 고객 동의 **조회** 화면으로 재정의 · DC-05 일괄 승인만 확인·단건은 5초 유예 취소. 🔵 **Phase 1 Complete** — 포커스 링. 실측: 표면 25장의 탭 정거장 **367개 중 204개(55.6%)** 가 WCAG 1.4.11 의 3:1 미만이었다 — 색 `#4e8af7` 이 세 자리에 하드코딩돼 있고 레일 면(`--rail-bg`)에서 **2.72:1** 이었기 때문. `--focus-ring` 토큰 하나로 **204 → 0**. 값은 짐작이 아니라 링이 실제로 놓이는 **다섯 면을 되읽어** 고른다(최소 7.37:1). 센서 2종 신설(`e2e/tests/focus-visible.spec.ts` 20건 · `design-tokens.test.ts` 포커스 링 묶음) · 뮤테이션 3/3 CAUGHT · e2e 뮤테이션 17/20 빨개짐. 가는 길에 둘 — ① 저장된 세션이 만료돼 25경로가 전부 `/login` 이었는데 **정거장 2개씩 잡히며 초록**이 났다(양성 대조를 센서로 등재) ② `contrast()` 가 3자리 hex 를 안 받아 `--panel: #fff` 면이 계산 밖에 있었다(계산기 쪽을 넓혔다). 🔵 **Phase 1~9 Complete (2026-08-27)** — 81건 전부 처리. 셸·하단 탭바·랜드마크·스위쳐, 좁은 폭 고정폭, 표 행동 도달·터치 하한, 실패·로딩·비활성 한 벌, 흐름·매장 범위·승인 마찰, 동의 화면 재정의(DC-03), 어휘·표기 단일 출처, 토큰·죽은 코드. 웹폰트 3분할로 첫 그림 **2,057,688 → 251,628 B (−87.8%)**. 🔴 리뷰가 못 본 것 다섯을 센서가 꺼냈다(키워드 `white` 13곳 · `target="_blank"` 둘째 자리 · `role="alertdialog"` 둘째 자리 · `/work/more` 의 `h1→h3` 건너뜀 · `PendingWiring` 의 절 제목 강등). ⚠️ **F-08 은 처방이 틀렸다** — 전제를 재 보니 거짓이라 따르지 않고 둘로 갈랐다(`PendingWiring` 점선=미완 / `NoStoreYet` 실선=빈 상태). 잔여 = 없음 | 선행 진단=`docs/design/design-review-2026-08-26-*` · 렌즈별 원본=`docs/design/2026-08-26-렌즈별-원본/` · 선행 UI/UX=PLAN_55·56·57 · 셀 소유=PLAN_55 | 2026-08-26 |
| PLAN_60 | Accepted | **P0~P4·P6·P7 실행 완료 · P5 는 PLAN_58 소유 (2026-08-29)** | Open | — | 🔴 **실서비스 전환 — 시연에서 프로덕션으로.** 근거=`docs/audits/DIAGNOSIS_20260827_실서비스_전환.md`(7 subagent 독립 진단 + 작성자 기계 대조 + 시연 후 §13.2·결정 반영 §13.3). **사용자 결정 8건(U1~U8, 2026-08-27)**: U1 우선순위 없음 → **순서는 의존관계가 정한다** · U2 기획된 전 기능 production level · U3 에이전트 쓰기 도구까지 · U4 **종착점=코드·배선 완결**(게이트 열리면 즉시 뜨는 상태 — GCP 는 병렬 트랙) · U5 청솔로9=**실고객**, 현 디자인 유지(⇒ **A′3 브랜드 되돌림 삭제**) · U6 **카카오 제외**(⇒ **D4 게이트 소멸**) · U7 지원사업은 **자동 제출만 제외**, 기능 유지 · U8 알림은 **앱 안 알림함만**(⇒ **A9 가 갭으로 승격** — 외부 채널이 없으면 in-app 이 유일 경로인데 `notification_deliveries` 를 읽는 곳이 `web/` 에 0건). **Phase P0~P7**: P0 기준선(🔴 CI 가 6일째 0회 · `origin/main` 대비 137 커밋 앞섬 → draft PR 재개, A11 실명 센서 96% 수정, U6·U7 을 센서로 고정) → P1 **prod 에서 프로세스가 뜬다**(A1 결제 골격·A2 `deep_agent_runtime` 주입 — 둘 다 env 로 못 푸는 조립 크래시) → P2 에이전트 종단 관통(A3 트리거는 `mon03`·`exe01` 만 — **`peo01` 은 결정론 경로 소유가 의도**) → P3 쓰기 개방 → P4 알림 도달 → P5 LLM 실답변(owner=PLAN_58 Phase 3b) → P6 기능 완결(P0 만 선행 · 병렬) → P7 종착점 고정(T1 prod 부팅·T2 부재 시 동작 선언·T3 **게이트→활성화 지도 센서**). 🔒 이 문서는 메커니즘 미소유 — 순서·Exit·게이트·종착점 정의만. **2026-08-29 진행**: A3 해소(등록부를 **채우는 쪽** 신설 — `AutomationProvisioner` 가 활성 매장마다 `exe01`·`mon03` 기본 자동화를 수렴시키고, 서비스 주체는 `app` 역할이 만들 수 없으므로 Job 에만 service-role DSN 을 준다) 로 **아무것도 없는 테넌트에서 `/tick` 이 집을 수 있는 자율 run 까지 관통**(`test_agent_write_walkthrough.py`). A5~A7·A9·A10·A11·A12·A13·A14 종료. 잔여 코드 = **P5(LLM 실답변, owner=PLAN_58)** 뿐이고 나머지는 B 그룹(외부 인프라)·D 그룹(사람 결정) | 선행=PLAN_54(M0~M5 완료)·PLAN_58(P5 owner)·PLAN_34(B그룹 owner)·PLAN_46(에이전트 층 owner) | 2026-08-29 |
| PLAN_61 | Draft | **Phase 0~3 Complete (2026-08-31)** | Open | — | 🔴 **기준 평면과 워크플로 엔진 — 운영 문서를 실행 가능한 선언으로.** 근거=경쟁 분석(리드플래닛·리드데이타) → 업무지도 79건 → 워크플로 패턴 11 → 시스템 설계. **사용자 결정 5건**: Q1 `P1`·`P3` 을 **한 엔진 + 옵션**으로 · Q3 **계산은 tool · 판정은 agent · 권한은 사람** · Q3-a 운영 매뉴얼은 **문서에 있다** → 변수를 채우고 필요하면 문서를 refer · 🔴 **Q4 소규모에는 그 문서가 없다 — 결정론적 부분을 줄여 나간다**(없는 기준을 상세히 요구하면 UX 가 망가진다) · Q5 차단은 **M2(사람이 한 번 확인)부터**. 🔴 **발견 ① '없다' 가 아니라 '설계는 있는데 배선이 없다'** — `Manual`(본사 층위 `tenant_id`)·`distribute_manual`·`Recipe`+`Ingredient` 가 도메인에 **실재**하고 테이블·API·production 호출자만 0건이다(전수 grep). 원설계가 옳았고 구현이 매장 단위로 좁게 갔다 ⇒ Phase 1 은 **복원**. 🔴 **발견 ② 지금 코드는 기준 부재를 '전부 통과' 로 다룬다** — `judge()` 가 `manual.required_item_ids() <= done_ids` 인데 매뉴얼이 비면 `frozenset() <= done_ids` 가 **항상 True** 라서 **무조건 `PASS`**(`manual_eval.py:27`). 시스템이 안 도는 것이 아니라 **의미 없는 초록**을 낸다. 그리고 이 계획의 첫 판(*"인용 없는 판정 거부"*)은 **반대편 극단**이었다 — 기준 없는 고객에게 fail-closed. **둘 다 판단이 아니다.** ⇒ **기준을 입력이 아니라 산출물로** 놓고 **성숙도 M0(없음)·M1(관측/업종기본값)·M2(사람 확인)·M3(문서)** 를 1급 개념으로. `Citation`(인용)을 **`Grounding`(근거) 4종**(`OBSERVED`·`DEFAULT`·`CONFIRMED`·`DOCUMENT`)으로 넓혀 **근거 없는 판정 거부는 유지하되 기준이 0이어도 M1 로 돈다**. M0·M1 은 **단정 금지**(생성자 불변식). 🥇 기반 둘이 이미 있다: `AutonomyLevel.L0(관찰)` · `CriteriaProposal`+`RefreshCriteria`(다만 **기각에서 배우는 방향뿐** — 부재→후보 방향이 없다). 실측 착수선: `operation_templates.store_id` **NOT NULL·PK·UNIQUE 3개·복합 FK**(`0062:6,18-21`) · 주기 `open`·`close` **둘뿐**(`0062:9`) · **`REVOKE UPDATE`**(append-only, `0062:636`) · 기한 **±1440분**(`operation_session.py:116`) · `RunContext` 가 나르는 것 **넷**(`ports/sense.py:41`) · 저작 화면 **0장**(`test_operation_authoring_surface_gap.py` 가 이미 공백 등재). 🥇 **nullable 선례가 레포에 있다** — `automation_registry.store_id` 가 이미 `uuid NULL` + 같은 복합 FK(`0024:8,21`). 복합 FK 는 `MATCH SIMPLE` 이라 문제가 아니고 **진짜 문제는 PK 와 UNIQUE** ⇒ partial index 둘. **Phase P0~P8**: P0 접합부 3건을 **먼저 잰다**(V1 `store_id` nullable · V2 **필드 추가 후 진행 중 checkpoint 재개** · V3 OKF 가 매뉴얼 문서를 통과시키는가 — 셋 다 증상이 원인을 안 닮는다) → P1 선언 층위(브랜드 1벌 → 매장 상속) → P2 스키마 확장 + **성숙도**(`BLOCK` 은 M2 미만이면 `WARN` 으로 **강등되고 그 사실이 남는다**) → P3 엔진 노드 9단(`act` 무 agent · `compute` tool 전용) → P4 `WorkflowBinding` → P5 **근거 평면 + 성숙도별 판정**(빈 선언 `INVALID` 로 결함 수정 — 값은 안 더한다) → 🔴 **P6 기준 부트스트랩**(업종 기본값 선탑재로 **첫날 M1** · 관측→`OBSERVED` · **한 번에 하나** 확인 카드 · 확인→M2 **+ 철회**) → P7 배포 엔진 → P8 저작·추출·승급. 🥇 **P5·P6 은 붙여서 한다** — 5 는 읽는 쪽, 6 은 쓰는 쪽이고, 5 만 끝내면 평면이 비어 화면의 *"아직 없습니다"* 가 **정상 저하처럼 보인다**. 🔒 **커널 무변경**. ⚠️ **범위 밖**: `P5` 통신 엔진 · 완전 자동 추출 · 관측에서 **주기** 추론 · 저작 화면 정보구조(**D-1 기획 황동건** — 확인 카드는 이것과 **별개**라 안 기다린다) · 법정 `gates` 값(**D-2 가맹거래사**) · **업종 기본값 수치(D-3)** — 셋 다 *구조는 만들고 값은 비운다* — **2026-08-31 진행**: **P0 접합부 3건 완료**(15 passed) — V1 안전하나 계획이 셋을 몰랐다(참조가 **둘**이다 · 제약 이름이 63자에서 잘린다 · **PK 드롭과 DROP NOT NULL 을 한 문에 못 쓴다**) · V2 `RunContext` 는 **직렬화되지 않는다**(`RunStateStore` 에서 매번 재구성 — 조건은 새 필드의 기본값) · V3 통과하나 `page_idx`·`doc_id` 를 개념에 **못 싣는다**(스키마 고정, 조용히 버려짐) ⇒ **`citation_ref` 에 `doc_id#p{n}`** 로 접는다(인입 파이프라인 무변경). **P1 선언 층위 완료**(신규 21 · 기존 F02/operation 249 그대로 · mypy·ruff·format 통과) — `0097_work_plan_scope.sql`(층위) + 🔴 **계획에 없던 `0098_brand_plan_visibility.sql`**: 계획서가 *"RLS 술어는 `tenant_id` 뿐"* 이라 적은 것이 **틀렸고**(다른 표의 정책을 봤다 — grep 모양의 결론), `f02_has_store_role(NULL, …)` 이 `store_manager` 에게 거짓이라 **상속이 RLS 에서 막혀 있었다**(본사 표준을 실행하는 사람이 점장인데 그가 못 읽는다). 🥇 넓히기 전에 범위를 **측정**했다 — 그 함수를 쓰는 정책이 7개 표에 있는데 `store_id` 가 nullable 인 것은 방금 연 **둘뿐**이라 나머지는 새 분기를 탈 수 없다. 🥇 그것을 잡은 것은 **양성 대조**다(거부 단언만 있는 격리 테스트는 아무것도 증명하지 않는다 — 0행의 이유가 격리가 아니라 멤버십 부재였다). 🥇 뮤테이션이 **안 잡히는 것도 결과**였다(정책 첫 절이 이미 막는 다층 방어) — 내가 넓힌 절을 겨냥해 `OR TRUE` 로 바꾸자 매장 격리 단언 **하나만** 빨개졌다. 🥇 해시 회귀 단언이 매장 `content_sha256` 을 지켰다 — 브랜드는 `store_id` 키를 **빼고**(`null` 이 아니라) 매장 규칙은 그대로 뒀다(`operation_sessions.template_sha256` 이 FK 로 본다). ⚠️ `Manual` 이관은 **미뤘다** — 남은 소비자 셋이 전부 Phase 5·7 의 것이라 `test/harness/test_work_plan_supersedes_manual.py` 가 공백을 센서로 등재한다 — **P2 스키마 확장 + 성숙도 완료**(신규 39 · 기존 F02/operation 317 그대로 · mypy·ruff 통과) — `0099_work_plan_options.sql`. 🔴 **주기 CHECK 가 두 표에 있었다** — 템플릿만 풀면 *"선언은 됐는데 실행이 안 된다"* 가 되고 그 증상은 원인을 안 닮는다(`operation_sessions` 쪽도 함께 풀었다). 🥇 **성숙도 규칙이 테스트를 쓰면서 정해졌다**: 처음엔 *"`standard_text` 가 있으면 M1"* 로 잡았는데 그러면 사람이 쓴 기준으로 차단하는 경로가 성립하지 않는다 ⇒ **사람이 선언에 직접 쓴 기준은 그 저작 자체가 확인(M2)** 이고 M1 은 *"우리가 깔았지 사람이 고른 것이 아닌"* 업종 기본값의 자리다. 🥇 **기한 상한의 소유자**가 설계 결정이었다 — 항목만 보면 `P1`(하루)인지 `P3`(90일 역산)인지 알 수 없으므로 **항목은 144일까지 허용하고 주기가 있을 때만 `WorkPlan` 이 ±1440 을 강제**한다(상한을 없애지 않고 **넓혔다**). 🔴 **내 RED 기대값 둘이 틀렸다** — `lead_days=(90,30,7)` 에서 D-7 이 *"아직 미래"* 라고 적었는데 today 가 D-92 라 셋 다 미래였다. 코드가 옳고 내 산수가 틀렸다 ⇒ **RED 를 쓸 때의 기대값도 측정 대상이다**. 🥇 뮤테이션: `can_block()` 을 `return True` 로 바꾸자 성숙도를 지키는 **3건만** 빨개졌다(발화 개수의 모양이 옳다). — **P3 엔진 노드 9단 완료**(신규 15 · harness 470 + 관련 326 그대로 · mypy·ruff 통과) — `work_engine.py`(`plan → gate → observe → compute → judge → route → decide → act → record`) + `work_engine_judges.py`. 🔴 **3.6 Q1 재판정 = `P2` 는 이 엔진에 남는다.** 판정 기준은 *"`deadline` 분기가 `plan` 노드 안에서 조건 **하나**로 끝나면"* 이었는데 실측은 더 강했다 — 엔진의 `trigger_kind`·`lead_days`·`anchor`·`Recurrence`·`DEADLINE` 참조가 **0건**이고 16건 전부 도메인 전개에 있다. 패턴별 분기가 엔진에 **하나도 없다**. 대가는 `target_date` 가 `P1` 에서 언제나 `None` 인 선택 필드가 된 것뿐이고 빠뜨리면 `InvalidValue` 로 fail-closed 한다. 🔴 **도메인 dataclass 를 그래프 상태에 넣으면 안 된다**(실측) — langgraph 가 `Occurrence` 를 왕복시키긴 하지만 *"will be blocked in a future version"* 경고를 내고 **`tuple` 이 `list` 로** 돌아온다(무손실이 아니다) ⇒ 상태는 평범한 값만, 판정 노드가 `_occurrence()` 로 되짓는다. 🔴 **`expand()` 의 빈 튜플이 두 뜻이었다** — *"오늘 열 회차가 없다"* 와 *"차단됐다"*. 엔진이 그 둘을 못 가르면 **한가함과 차단이 같은 로그**가 된다 ⇒ 도메인에 `blocking_gates()` 를 따로 두고 `expand` 가 그것을 쓴다(바깥에서 다시 세면 규칙이 두 벌이 된다). 🔴 **`route="human"` 이 `NO_ACTION` 으로 적히고 있었다** — 사람을 기다리는 run 이 완료처럼 보인다 ⇒ `NEEDS_HUMAN` 으로 갈랐다. ⚠️ **받아 가는 쪽은 아직 없다**(검토함 다리 결속=P4 · 확인 카드=P6). 🔴 **`ActionBinding` 기본값을 지웠다** — `work_engine_act` 는 등록되지 않은 도구라 정책이 언제나 DENY 하고 엔진은 *"집행이 없었다"* 로 조용히 지나간다([[hard-fail-default-needs-a-supplier]]). 🥇 **`act` 를 두 겹으로 막았다** — 행동 단언(판정 뒤 모델 호출 0)은 *지금* 안 부른다만 말하므로 **AST 단언**을 더해 *부를 수단이 없다*까지 고정했다. 🥇 뮤테이션 둘 다 정확히 한 건씩(`승인 검사 제거` → 적재 0 단언 · `judge 가 computed 를 덮음` → `assert 999 == 40`). 🔒 3.5 는 **`Manual` 을 새로 import 하지 않고** 했다(판정자는 `check_id -> ManualCheckEvalResult` 만 받고 나머지는 호출자가 `partial` 로 닫는다) — `test_work_plan_supersedes_manual` 목록이 그대로다. 🥇 **미도달 센서가 옳게 울었다** — `test_donor_reachability` 가 새 모듈 둘을 *"우발적 dead code"* 로 잡았고 실제로 아직 아무도 안 부른다(`/tick` 배선=P4) ⇒ `_AWAITING_ENGINE_CUTOVER` 로 등재했고 **P4 가 끝나면 그 두 줄을 지워야 초록**이다(양방향 센서). | 선행=PLAN_03(EXE-01 판정 경로·`distribute_manual` 원설계)·PLAN_32(OKF)·PLAN_40 F02(`operation_templates` 계약)·PLAN_57(점검 쓰는 쪽)·PLAN_60(런타임 기준선·U1~U8) | 2026-08-31 |

계획 문서는 번호상 **PLAN_61까지** 존재한다(2026-07-14 PLAN_40 채택과 신규 bounded workstream PLAN_41~43 등록, 2026-08-15 PLAN_44~46 도너 이식/활성화, 2026-08-16 PLAN_47 앱 출시 계획·**PLAN_48 온보딩 인증 제거(D10)**·**PLAN_49 마이파이소 프론트 개정**, 2026-08-17 **PLAN_50 정제 요약 저장소**·**PLAN_51 Langfuse 관측 완결**, 2026-08-19 **PLAN_52 OKF 인입 파이프라인 조립**, 2026-08-20 **PLAN_53 E2E 관통 진단 리메디에이션**, 2026-08-21 **PLAN_54 업무묶음 완결 로드맵**, 2026-08-24 **PLAN_55 UI/UX 재설계 + 실행형 채팅**, 2026-08-25 **PLAN_56 화면 정보밀도·분석 깊이 보강**, 2026-08-25 **PLAN_57 점검 현황의 쓰는 쪽**, 2026-08-25 **PLAN_58 시연 LLM 가동**, 2026-08-26 **PLAN_59 디자인 리뷰 리메디에이션**, 2026-08-27 **PLAN_60 실서비스 전환**, 2026-08-31 **PLAN_61 기준 평면과 워크플로 엔진**).
>
> 🔴 **2026-08-19 — 같은 일이 또 일어났다.** `PLAN_52` 는 6 Phase 를 구현·검증·push 하고도 이 레지스트리에 **행이 없었다**(인수인계 준비 중 발견). 바로 위 2026-08-17 정정이 *"계획서를 쓰는 것과 그것을 레지스트리에 꽂는 것은 별개의 일이다"* 라고 적어 둔 그 실패다 — **주의로는 재발을 못 막는다.** 등재 여부를 강제하는 센서가 없다는 것이 진짜 공백이다. 현재 Phase 1에서 "남은 plan"은 문서 번호가 아니라 아래 활성 구현 묶음과 `gate_status=Blocking` 여부로 판단한다.

> 🔴 **2026-08-17 정정**: 이 문단은 오래 *"번호상 PLAN_47까지"* 로 적혀 있었고 PLAN_48·49 행이 위 레지스트리에 **아예 없었다.** 그래서 `AGENTS.md` 의 결정론적 4단계(레지스트리 → `PLAN_25` 포인터 → 상세 PLAN)를 그대로 따르면 **한 달 전 작업(PLAN_40 WP4)에 착지**했다 — 진행 중인 마이파이소 작업이 라우팅에 보이지 않았다. **계획서를 쓰는 것과 그것을 레지스트리에 꽂는 것은 별개의 일이다.**

> **동기화 규칙(2026-07-18 명문화)**: 자식 PLAN의 상태(implementation_status·잔여)를 바꾸는 커밋은 **같은 PR에서 본 §1.1 해당 행과 `last_reviewed`를 함께 갱신**한다(HARNESS_PROTOCOL §5 "단일 PR 동기화"와 동일 원칙). 레지스터가 자식 문서보다 뒤처지는 드리프트를 막는다.

> 📋 **Agent 실행용 통합 작업 보드**: `docs/plans/WORKLIST_remaining_phase1.md` — Phase 1 잔여 작업을 ID·상태·담당(🤖/👤)·선행·RED/GREEN 경로·수용 게이트·의존성 정렬로 단일 보드화(advisory 집계; 본 §1.1 레지스터가 정본). 다음 한 걸음은 그 보드 §2 실행 순서에서 `⬜ & 🤖 & 선행✅` 첫 작업.

| 구분 | 남은 구현 범위 | 현재 판단 |
|---|---|---|
| Active green, release-blocking by rollout | PLAN_06 crosscutting | privacy/eval/quality/readiness + PLAN_34 local deployment readiness active tests GREEN. Production rollout은 사람 사인오프 전까지 blocked |
| Active green, release-blocking by rollout | PLAN_27 runtime mechanisms | 계약/센서/port freeze 및 runtime delegated sensors GREEN/DB-skip. 실제 scheduler/DB queue/GUC LOCAL 운영 검증은 infra rollout에서 수행 |
| Local green, release-blocking by sign-off/rollout | PLAN_28 readiness/control-plane-ready | `pytest -m readiness` 37 collected(manifest 추적 33 + manifest 자기검증 4) 전부 pass; fresh manifest는 **LAB-01 독립 검수 2건만** release claim 차단(`release_claim_allowed=false`, 둘 다 `source_plan=PLAN_36`), PLAN_34 deployment entries는 collected/passing |
| Active green, release-blocking by rollout | PLAN_29 observability | observability readiness entries + env-gated OTel exporter GREEN. **싱크=self-host Langfuse 단일화(2026-08-15)** — 로컬 실 span 관통 검증 완료. **LangSmith 배선은 존치가 아니라 제거됐다**(2026-08-15 사용자 지시 — 어댑터·builder·전용 테스트·env·CI 시크릿·직접 의존). ⚠️ `langsmith` 패키지 자체는 LangChain 전이 의존이라 설치본에 남는다. 운영 Langfuse **인스턴스 배포는 PLAN_34 A.13**이 소유(2026-08-16 신설 — 그전까지 PLAN_34에 Langfuse 언급 0건이었다) |
| Partial GREEN, residual quality/ops | PLAN_32 OKF Knowledge Plane | AgeOKFAdapter + ingest core + PLAN_32A quality core + PLAN_32B core corpus GREEN. 잔여=A7 임베딩 dim A/B 동결·A10 인입측 자동승급 e2e(컨테이너+실 OpenAI 필요)·전14법령 대량적재. ✅ **운영 배포(A.12)는 2026-08-29 에 배선 완료** — 워커 이미지 push + Job/Scheduler 둘씩이 `backend-deploy.yml` 에 있다(잔여는 시크릿 **값**이지 배선이 아니다). ⚠️ **full lifecycle delete 는 2026-08-18 까지 반쪽이었다** — 이 칸은 2026-07-17 에 *"delete=purge_pending→**worker purge**→행 제거"* 로 ✅ 를 적었지만, 그 가운데 단계를 부르는 production 코드가 **0건**이었다(`claim_pending_purge_job`·`purge_doc_index_job`·`finish_purge` 는 각자 있었고 순서를 아는 것은 docstring 뿐). 즉 파기 요청이 표시에서 멈추고 KP 인덱스는 남았다 — 실패가 아니라 침묵이라 아무도 못 봤다. ✅ **2026-08-18 해소**: `okf/ingest_worker.drain_purge_jobs` + `scripts/run_okf_purge_worker.py` + Dockerfile `ENTRYPOINT`(이미지는 있었고 루프가 없었다) + 요청 라우트 `DELETE /v1/knowledge/documents/{docId}`(생산자도 0건이었다). 통합테스트가 상태가 아니라 **행의 소멸**을 단언한다. reindex=delete-then-insert(migration 0071) — ✅ **인입 소비자도 2026-08-18 에 섰다** — `drain_ingest_jobs` + `ingest_handler` + `scripts/run_okf_ingest_worker.py`. 컨테이너에서 실 kp-db 로 인입·파기 왕복을 확인했다(4개 테이블 생성 → 0 소멸, 파기 중 모델 호출 0회). reindex 가 만드는 pending 잡도 이제 소비된다 |
| Local contract green, rollout pending | PLAN_34 deployment overlay | 로컬 배포 계약 GREEN. **CI/CD 배선(코드)은 이미 작성돼 있다**(2026-07-17 정정 — `.github/workflows/backend-deploy.yml`이 backend-tests gate·trivy 스캔·Cloud Run api/migration/checkpoint step 보유). 잔여는 "배선"이 아니라 protected `production` environment·GCP WIF·Secret Manager 등 **외부 자원 입력과 사인오프 후 실행 증거** |
| Backend/mobile GREEN, Kakao pending | PLAN_35 PEO-02 출퇴근·근태 | 도메인·분류기·영속(0007)·실 PG 루프·점주 알림·e2e GREEN. 직원앱의 clock-in/out·업무·동의 local API 연결 GREEN. 잔여=점주 실 read-model web 확장·카카오 알림톡 |
| **Impl GREEN, blocked by sign-off** | PLAN_36 LAB-01 노무 | ✅ W0.5 노무사법 검토 완료(2026-06-25). **개발측 잔여 없음**(2026-07-17 정정): 선제 지급의무 알림·web `labor` live 표면 모두 GREEN. 유일 잔여=`labor_rate_set` 실값을 여는 **독립 노무 전문가 Ed25519 서명**(readiness 2건 차단 중) |
| Partial GREEN | PLAN_37 amendments | 4개 중 **문의하기 ✅**(백엔드 `/v1/inquiries` + web — 단 신규 웹 셸에는 미배선, `SPEC_화면_배선` G3), **EXE-01 사진 ⬜**(🔴 **2026-08-17 정정**: 이전 "도메인은 항목별·다중 지원, 잔여=UX" 는 **틀렸다** — `manual.py:14-19` `ChecklistItem(id, description, required)` 에 사진 필드가 **0개**이고 `requires_photo` 는 `src/`·`test/` 통틀어 **0건**이다. 같은 파일 §1.1 의 PLAN_03 행이 "잔여=redesign" 이라 적은 것이 맞다. 도메인·`judge()` 룰·use case·`StoragePort` 다중키까지 전부 신규), **온보딩 동의 🟡**(메커니즘 GREEN — `/consent-terms`, 잔여=👤 동의문서 문구), 카카오 부분개방 ⬜🔒(채널 심사 **+ 코드 게이트 부재**: "근무·출퇴근·업무지시만" 을 강제하는 정책 계층이 `src/` 에 0건이라 `send()` 구현 시점이 곧 정책을 어겨도 못 잡는 시점 — `AUDIT_remaining_plan_20260817` §5) |
| In progress, local vertical slices green | PLAN_08~23 | 로컬 migration/JWT/RLS와 FastAPI composition이 runtime approval CAS→linked outbox→resume, control/quota, POS signed webhook, eval promotion/canary, growth/internal-operation read/preview, dashboard inspector, mobile clock/tasks/consent, automation event→review를 검증한다. 외부 publish/send·실 credential·Kakao 심사·법률/세무·hosted/native/cloud rollout·실 platform identity/config는 여전히 별도 게이트 |

| 사람 개입 항목 | 연결 문서 | 필요한 확인 |
|---|---|---|
| ~~Final pricing number/founder sign-off~~ → **운영 중 결정**(2026-06-26) | PLAN_00 C4, PLAN_06 cost | ✅ 최종 가격은 **출시·운영을 하면서 결정**(현 시점 못 박지 않음). cost 게이트는 잠정값으로 진행하고 운영 데이터로 확정 |
| 개인정보보호법 입력 | PLAN_25 W0.4, PLAN_06 W7.1 | **직원 동의문서 = 사용자가 전달 → 개발 반영**(2026-06-26): 동의 문구·범위(근무시간·사진·위치)는 개발 시 결정 사항 아님. **2026-07-17 정정**: 개발측 *메커니즘*은 GREEN — 목적 제한(`test_consent_and_purpose.py`·`test_dossier_document_purpose.py`), retention(`test_checkpoint_retention_pg.py`), redaction(`test_trace_redaction.py`·`test_notify_secret_redaction.py`·`test_model_gateway_privacy.py`). 잔여는 개발이 아니라 **👤가 전달할 동의문서 문구·보관기간 등 정책값**이다(메커니즘 ≠ 정책값) |
| 세무 검토 | PLAN_25 W0.5, MON-01(세무) | 세무사법 경계 — MON-01(Phase 2) 착수 게이트. **노무(LAB-01)는 2026-06-25 검토 완료**(게이트 해제) |
| 카카오 알림톡 | PLAN_37 §3, PLAN_02 | 비즈니스 채널·알림톡 템플릿 심사·비용 (근무·출퇴근·업무지시 알림만 파일럿 개방) |
| 공급자 OAuth·실 publish/send | PLAN_09~10, PLAN_12~18 | Google/Meta/Kakao/MOLIT/supplier·POS의 파트너 등록, OAuth/가맹점 동의, production credential과 실제 publish/send는 로컬 draft/webhook 검증으로 대체할 수 없음 |
| 실제 platform identity/config | PLAN_08, PLAN_23, PLAN_34 | hosted Supabase project/JWKS·tenant/membership bootstrap·운영 env/secrets를 사람 권한으로 설정한 뒤에만 실제 사용자 API를 열 수 있음 |
| 인프라/시크릿 결정 | PLAN_25 W0.6, PLAN_29, PLAN_34 | ✅ 결정 확정. **로컬 개발은 docker compose(`deploy/local/compose.yaml`: kp-db PG16+AGE+pgvector / storeos-db)로 사람 콘솔 불요** — 개발측이 진행. hosted Supabase/LangSmith 콘솔 셋업은 **배포 사인오프(아래)에서만** 필요 |
| OKF Knowledge Plane 기술 결정 | PLAN_32 | AGE GO 확정. **임베딩=OpenAI `text-embedding-3-*` 확정(2026-06-26, 사용자 결정)** — ⚠ 실매장 PII 인입 전 ⓐin-VPC 전환 OR ⓑW0.4 국외이전 동의 게이트. D3·D12·임베딩 dim 동결값은 **구현 중 측정으로 확정(사용자 결정 불요)** |
| 배포 사인오프 | PLAN_34 | Cloud Run/Scheduler/**Supabase Tokyo**(⚠️2026-08-15 D34-5 번복, PLAN_25 W0.6-a — PIPA 국외이전 근거 W0.4 필수)/env/secrets, Discord notify-only, prod/preview/auto-deploy 정책 |
| 파일럿 현장 확인 | PLAN_25 W8/W13 | 3개 매장 + 청춘로 커피 피드백, 출시 판단 |

상태값:

- `doc_status`: Draft / Proposed / Accepted / Applied / Superseded / Archived.
- `implementation_status`: Not Started / Awaiting Impl / In Progress / Green / Blocked.
- `gate_status`: Open / Blocking / Passed / Waived / Superseded.

### 1.1.2 Removed Documents (2026-08-07 레포 정리)

아래 문서는 **역할이 끝났거나 다른 문서에 완전히 흡수**되어 삭제됐다. 전부 git 히스토리(`d1fbef4` 이전)에서 복구 가능하며, 삭제로 잃은 활성 계약은 없다. 이 표는 "그 문서가 어디 갔는가"에 답하기 위한 것이다.

| 삭제된 문서 | 사유 | 현재 정본 |
|---|---|---|
| `PLAN_32_handbook_learning_site.md` | ✅ Complete(2026-06-19). **PLAN_32 번호를 OKF와 중복 점유**하던 별건 문서 | 산출물=MkDocs 사이트(`mkdocs.yml`). PLAN_32 번호 정본=`PLAN_32_okf_knowledge_plane_raganything.md` |
| `PLAN_30_langchain_agent_handbook.md` | ✅ 109/109 챕터 완료된 reference-authoring plan. §1.1에 자체 행 없음 | 산출물=`reference/Langchain/playbook/handbook/`. 분석=`PLAN_31` |
| `PLAN_21_cap_PEO-02.md` | Superseded 배너 보유. §1.1 "PLAN_21→35/36 superseded" | `PLAN_35`(출퇴근·근태) + `PLAN_36`(LAB-01 노무) |
| `M1_port_contract_freeze_readiness_20260619.md` | M1 포트 동결 2026-06-25 완료된 사인오프 증거 패키지 | `PLAN_25` §M1 · `src/domain/interfaces/ports/` |
| `drafts/plan_40_agentic_handoff/` 7문서 | Draft family decisions **absorbed into owning plans** | `PLAN_40_agentic_manager_adoption_record.md` + `PLAN_41~43` |
| `audits/llm_agent_readonly_20260627/` 7파트 | 레인별 원시 산출물. CONSOLIDATED가 흡수 | 같은 디렉터리 `CONSOLIDATED.md` |
| `audits/repo_quality_ponytail_iteration_1·2.md` | 중간 반복본. iteration_3이 최종 통합 | `repo_quality_ponytail_iteration_3.md` + `..._implementation_20260628.md` |

> **유지 결정**: `PLAN_24_meeting_20260617.md`는 삭제 후보였으나 **활성 계획 7건이 결정 근거로 인용**하고 §1.1에 라이브 행을 보유해 존치한다.

### 1.2 Document Authority & Conflict Resolution

| 문서 | 권한 범위 | 충돌 시 우선순위 |
|---|---|---|
| 제품기획서 | 시장·고객·가치제안·Phase/Non-goal·가격 방향 | 의도와 사업 판단의 원천 |
| 제품SPEC | 런타임 행동, 데이터 모델, 권한, tool/model 계약, capability acceptance | 구현 행동 계약의 최상위 기준 |
| `TESTING.md` | 백엔드 Agent Kernel/capability 테스트 경로·마커·실행 명령 | 테스트 게이트는 TESTING.md가 우선 |
| `e2e/SSOT.md` | 웹 Playwright critical flow | UI E2E 범위/작성 규칙 우선 |
| PLAN_00 | 활성 계획 레지스트리, 최신 PLAN 판정, ADR index | 어떤 PLAN이 현재 기준인지 판단 |
| 개별 PLAN_01~23 | workstream별 구현 접근, RED/GREEN, quality gate | 해당 범위 상세 구현 기준 |
| PLAN_24 | 회의 델타/event log | 결정 원천 기록. 반영 완료 후 ADR/CHANGELOG로 승격 |
| PLAN_25 | 일정, WBS, owner, milestone | 일정·작업 순서 기준. 상세 테스트 계약은 개별 PLAN/TESTING 우선 |
| PLAN_26/27 | overlay/correction contract | Accepted 항목은 SPEC/PLAN/TESTING에 흡수되어야 함 |
| PLAN_28 | control-plane-ready kernel overlay | Phase 1/Phase 2 AgentOps boundary와 registry/readiness/eval compatibility는 PLAN_28을 따른다. runtime mechanics는 PLAN_27, privacy/readiness substance는 PLAN_06, marker semantics는 TESTING.md가 우선 |
| PLAN_29 | LangSmith/OTel observability operational overlay | LangSmith sink 운영계약은 PLAN_29를 따른다. 제품 행동/NFR/수용기준은 제품SPEC, runtime mechanics는 PLAN_27, readiness manifest schema는 PLAN_28, privacy vocabulary는 `docs/specs/data-classification.md`, marker semantics는 TESTING.md가 우선 |
| PLAN_31 | 핸드북 인사이트 레지스터(분석·권고) | **advisory**. 채택 전까지 비구속이며, 채택분은 대상 PLAN/SPEC/`ports.py`에 반영될 때만 효력. 계약 권위는 여전히 PLAN_27/28·SPEC·ports.py가 우선 |
| PLAN_32 | OKF Knowledge Plane 실어댑터(RAG-Anything 검색·인입·격리·lifecycle) | **어댑터 구현**. 검색·인입·테넌트격리·문서 lifecycle 메커니즘 소유. 단 계약권위=SPEC/`ports.py`, 판정경계=결정적 룰엔진(RAG는 근거·소싱이지 판정 아님), privacy/at-rest=PLAN_06, trace/cost=PLAN_29, eval 정확도게이트=PLAN_33이 우선 |
| PLAN_33 | EDD×Loop 합성 오버레이(4중 루프 배치·게이트 3종·정지/Automations/환류 계약) | **thin overlay**. 평가 *배치규칙·계약·센서*만 소유. eval 임계/promotion=PLAN_11, 정지 강제 배선=PLAN_27, LangSmith sink=PLAN_29, readiness=PLAN_06, 계약 권위=SPEC/ports.py가 우선(메커니즘 미소유) |
| PLAN_34 | Production 배포 토폴로지(컨테이너·Cloud Run/Scheduler·/tick·DB-queue·health/drain·CI/CD·secrets) | **deployment overlay**. 물리 *배선*만 소유. 런타임 메커니즘=PLAN_27, control-plane vocab=PLAN_28, observability sink=PLAN_29, privacy/readiness substance=PLAN_06, Phase 2 tenant ops/KEDA/canary=PLAN_08, 계약 권위=SPEC/ports.py가 우선(계약 재정의 금지) |

문서 간 충돌 발견 시 수정 순서는 `SPEC/TESTING`의 실행 계약을 먼저 맞추고, `PLAN_00` 레지스트리와 개별 PLAN을 그에 동기화한다.

---

## 2. RALPLAN-DR 합의 요약

### 2.1 Principles (원칙)

1. **Phase 1 MVP에 집중하되 기반은 day-1.** 멀티테넌시(tenant_id+RLS)·식별자·감사·OKF/State는 처음부터, 기능은 **C2 확정 4개**(EXE-01·MON-03·PEO-01·MON-02)로 좁힌다(SPEC §19, PLAN_24).
2. **Clean Architecture 종속 방향 준수.** 문서 분할도 레이어(도메인←유스케이스←어댑터←프레임워크)를 반영한다.
3. **각 capability는 테스트 가능한 수직 슬라이스.** TDD로 독립 배포·롤백 가능해야 한다.
4. **공유 인프라(기반·드라이버)는 한 번만 수평 설계**해 capability가 재사용한다.
5. **범위별 SSOT를 분리**: 제품기획서=시장/가치, SPEC=행동 계약, TESTING/e2e=실행 게이트, PLAN_00=활성 레지스트리, 개별 PLAN=workstream 상세. 모든 PLAN은 SPEC 섹션 번호로 추적하고 진단 정정·리서치 소싱을 인라인 참조한다.

### 2.2 Decision Drivers (상위 3)

1. **문서가 길다** → 한 파일은 인지 한계를 넘는다. 분할 + 인덱스 필수.
2. **종속성**: 모든 capability가 기반(RLS·kernel·식별자)과 드라이버에 의존 → 기반·드라이버를 먼저 고정해야 capability를 병렬 작성 가능.
3. **MVP 우선순위**: 외부 의존 없이 즉시 착수 가능한 모듈이 8개(리서치 §8) → capability 문서는 MVP부터.

### 2.3 Viable Options (분할 방식)

| 옵션 | 구조 | Pros | Cons |
|---|---|---|---|
| **A. 레이어별** | foundation/kernel/drivers/capabilities/crosscutting | Clean Arch와 1:1, 종속순서 명확 | capability가 레이어를 가로질러 cross-doc 참조 폭증, "기능 단위 진행" 어려움 |
| **B. Phase별** | phase1/phase2/phase3 + 모듈 | 출시 정렬 | 기반 작업이 Phase에 흩어짐, 재사용성↓, 한 Phase 문서가 다시 비대 |
| **C. 하이브리드 (채택)** | 기반(수평) + 드라이버(수평) + capability별 수직 슬라이스 + 크로스커팅 | 기반·드라이버 1회 설계, capability는 독립 TDD 슬라이스, 종속순서 유지 | 파일 수↑ → 인덱스로 보완 |

> **단일 안으로 수렴한 이유**: A는 기능 단위 진행·TDD 슬라이스와 충돌, B는 기반 분산·문서 비대 재발. C만이 원칙 1·2·3과 드라이버 2·3을 동시에 만족.

### 2.4 Architect 반론·긴장·합의 (인라인 steelman)

- **Antithesis (가장 강한 반론)**: "capability 수직 슬라이스는 기반·드라이버와 강결합돼, 기반 문서가 바뀌면 모든 capability 문서가 흔들린다. 차라리 레이어별(A)로 변경 파급을 한 레이어에 가두는 게 유지보수에 낫다."
- **Tradeoff tension**: 변경 격리(A 유리) ↔ 기능 단위 진행성·독립 배포·TDD(C 유리). 초기 구현 단계에서는 **진행성·독립 검증**이 변경 격리보다 가치가 크다(아직 기반이 자주 바뀌지만, capability는 슬라이스로 빠르게 끝내야 PMF 검증).
- **Synthesis (종합)**: C를 채택하되 **기반·드라이버 문서를 "계약(인터페이스) 우선"** 으로 작성해 결합을 약화한다. capability 문서는 기반의 *구체 구현*이 아니라 *포트/계약*(예: `state_query`, `notify_send`, RLS 불변식)에만 의존하도록 명시 → A의 변경 격리 이점을 C 안에서 흡수.

### 2.5 Critic 평가 (인라인)

- 원칙↔옵션 일관성: ✅ C가 원칙 1~5 충족.
- 대안 공정성: ✅ A·B의 실질 장점(변경격리·출시정렬)을 명시하고 synthesis로 일부 흡수.
- 리스크 완화 명확성: ✅ "계약 우선" + 인덱스 + 종속 그래프.
- 테스트 가능 수용기준: ✅ 자식 문서마다 TDD 단계·품질게이트 강제(§5).
- 검증 단계 구체성: ✅ 빌드 순서·게이트 정의.
- **Verdict: APPROVE** (당시 조건: ① 자식 문서는 SPEC 섹션 번호 추적 ② 기반/드라이버는 계약 우선 ③ 미해결 결정 C1~C6·MVP 3번째는 문서에 TODO로 명시). 이후 C1~C6과 C2 MVP 4개 결정으로 superseded.

---

## 3. ADR — 구현 계획 문서 구조

- **Decision**: 구현 계획을 **하이브리드(C)** 로 분할한다 — 마스터 인덱스 + 기반(수평) + 드라이버(수평) + capability별 수직 슬라이스 + 크로스커팅.
- **Drivers**: 문서 길이, 종속성(기반→capability), MVP 우선순위.
- **Alternatives considered**: A 레이어별(변경격리 우수하나 기능 진행성 약화), B Phase별(출시정렬이나 기반 분산·비대 재발).
- **Why chosen**: 진행성·독립 TDD·재사용을 동시 충족, "계약 우선"으로 결합 약화하여 A의 이점 일부 흡수.
- **Consequences**: 파일 수 증가(인덱스로 관리), 기반 계약 변경 시 영향받는 capability를 인덱스 종속표로 추적.
- **Follow-ups**: C1~C6 결정, C2 MVP 4개 확정, 자식 문서 순차 작성.

---

## 4. 문서 세트 맵

> 각 자식 문서는 `docs/plans/` 하위. SPEC 섹션을 추적하고 진단·리서치를 인라인 참조한다.

| 파일 | 범위 | SPEC 근거 | 종속 | 우선 |
|---|---|---|---|---|
| **PLAN_00_index.md** (본 문서) | 인덱스·ADR·규약·순서 | 전체 | — | — |
| **PLAN_01_foundation.md** | 멀티테넌시·RLS·State 스키마·Runtime Identity·Durable Execution/Outbox·Approval Model·RBAC·OKF thin adapter·Agent Kernel 스켈레톤(graph·checkpointer·HITL) | §1·§2·§3·§5·§6·§7 + 진단 S1·S2·S3·#10 | — (최우선) | P0 |
| **PLAN_02_drivers.md** | 모바일웹 업로드+Vision, 기업마당, 소진공, 기상청, 법제처, notify_send / 계약(포트) 우선 | §4.6·§13 + 리서치 v2.1 §10·**§11(실존검증 2026-06-19)** | 01 | P0 |
| **PLAN_03_cap_EXE-01.md** | 매뉴얼 디지털화+사진인증 (수직 슬라이스, TDD) | §12.2 | 01,02 | P1(MVP) |
| **PLAN_04_cap_MON-03.md** | 지원금 헌터 (수직 슬라이스, TDD) | §9.4 | 01,02 | P1(MVP) |
| **PLAN_05_cap_PEO-01.md** | AI 스케줄러(근로기준법 제약 체크) | §8.2 | 01,02 | P1(MVP) |
| **PLAN_05B_cap_MON-02.md** | 순마진 계산기(결정적, 외부의존 0) | §9.3 | 01,(02) | P1(MVP) |
| **PLAN_06_crosscutting.md** | 보안·PII Data Classification·Trace Redaction·Cost Model·Autonomy Guardrails·eval→promotion·Production Readiness Tests | §15·§16·§17·§18 + 진단 S4·S7·S8·S9·S10 | 01~05 | P1(상시) |
| **PLAN_07_phase2.md** | 멀티테넌트·카카오·POS·eval/L3·잔여 capability 11개·대시보드 (프로그램 계획, PLAN_08~23 스폰) | §19 Phase 2 | 01~06 | P2 |
| **PLAN_24_meeting_20260617.md** | 2026-06-17 회의 결정의 계획 세트 반영 changelog(델타·액션아이템·CSF·문서별 매핑) | 회의록 | 00~07,20 | 기록 |
| **PLAN_25_phase1_wbs.md** | Phase 1 WBS(W0~W8) + 13주 주차별 To-Do + 마일스톤·종속그래프 | 01~06 | 01~06,24 | 실행 |
| **PLAN_26_agentops_cloudnative_revision.md** | Cloud-native AgentOps Playbook(`files (2).zip`) → SPEC/PLAN 개정 overlay. 기존 25개 구현계획을 대체하지 않고 운영계약·게이트웨이·trace/SLO/readiness 보강 델타만 정의 | 01·03~05·13·15~18 + Playbook Part A/B3~B8 | 00,01,02,06,08,11,23,25 | 개정 |
| **PLAN_27_agent_runtime_orchestration_contract.md** | Agent runtime/orchestration correction plan. Durable run state machine, all-tool gateway boundary, approval/outbox atomicity, ModelGateway privacy contract, policy snapshot, C5 RLS consistency, async identity handoff, subagent lifecycle. **Tasks 1-5는 PLAN_25 capability start의 P0 gate** | §3·§4·§5·§7·§15·§16·§18 + PLAN_26 후속 검증 | 종속: 26 / 적용 대상: 01·02·06·07·08·11·25 | P0 보정 |
| **PLAN_28_agentops_control_plane_ready_kernel.md** | Full AgentOps control plane을 Phase 1에 구현하지 않고도 Phase 2 control plane을 붙일 수 있게 static registry vocabulary, `PolicySnapshotRef`, readiness manifest, eval refs, OKF/RAG metadata vocabulary, PLAN_25 gate split을 고정하는 thin overlay | §3·§4·§15·§16·§18 + PLAN_27 후속 consensus | 종속: 27 / 적용 대상: 00·06·11·25·27·TESTING | P0/P1 보정 |
| **PLAN_29_langsmith_observability_contract.md** | LangSmith/OTel observability 운영계약. Hosted/self-host/off sink routing, `ObservabilityEnvelope`, redaction/retention/purge, eval dataset privacy, cost/SLO/readiness evidence를 고정하는 thin overlay | §15·§16·§17·§18 + PLAN_28 readiness manifest contract | 종속: 06·27·28 / 적용 대상: 00·06·11·25·27·28·TESTING·data-classification | P1/W7.2·W7.6 보정 |
| **PLAN_31_handbook_insights_application.md** | PLAN_30 핸드북(109챕터)×시스템 설계 교차분석 인사이트 레지스터(106 finding 생존). Tier 0 계약 4종(typed injection_policy·PolicySnapshotRef·notify category·subagent lifecycle)은 `ports.py` 반영, Tier 1/2는 대상 PLAN QG에 흡수, confirmation 19 | 전체(핸드북 패턴 vs 시스템) | 종속: 30 / 적용 대상: 01·02·04·06·11·27·`ports.py` | 분석/보강 |
| **PLAN_34_production_runtime_deployment.md** | Durable runtime 계약의 물리 배포 토폴로지. uv 멀티스테이지 Docker·Cloud Run/Scheduler·Supabase·Graph Driver/`/tick`·DB-as-queue(`FOR UPDATE SKIP LOCKED`)·health(live/ready)/graceful drain·secrets 런타임주입+service_role 격리·CI/CD(Discord 알림). 5 Phase. 메커니즘 미소유 — PLAN_27/28/29/06/08 위임 | §1·§3·§15·§16·§18 운영 grounding | 종속: 27(T1/3/5)·28·29·06 / 적용 대상: 25 WBS 운영 단계 | P1 배포 |

---

## 5. 공통 규약 (모든 자식 문서)

전역 CLAUDE.md "Feature Planning & Implementation Protocol"을 따른다:

- **TDD 단계**: 각 Phase는 RED(실패 테스트 먼저) → GREEN(최소 구현) → REFACTOR.
- **Clean Architecture 체크리스트**: 도메인 무의존, 유스케이스는 포트 인터페이스에만 의존, DI는 composition root, DTO 경계.
- **품질 게이트(Phase별)**: 빌드·테스트 통과, 린트/타입, 종속규칙, 보안, 수동확인.
- **문서 템플릿**: Overview/Success Criteria → Architecture(레이어 매핑) → Dependencies → Test Strategy → Phases(체크박스) → Quality Gate → Risk → Rollback → Progress → Notes.
- **추적성**: 모든 항목에 SPEC 섹션 번호 + (해당 시) 진단 정정#/리서치§ 인용.
- **계약 우선(본 ADR)**: PLAN_01·02는 포트/계약(시그니처·불변식)을 먼저 확정, capability는 계약에만 의존.
- **RED 경로 materialization**: 현재 selectable `awaiting_impl` 스텁은 0개다. Phase 2의 순수 규칙·로컬 schema·API/surface 센서 일부는 materialize됐지만, 자식 PLAN에 적힌 external/hosted integration RED 경로 다수는 아직 backlog reference다. 신규 RED는 owning PLAN 착수 시 테스트 파일을 생성하고 루트 `TESTING.md`에 편입한 뒤 GREEN 전환 시 마커를 제거한다.

---

## 6. 빌드 순서 (종속 그래프)

```
PLAN_01 기반 (RLS·식별자·kernel·승인·OKF)  ← 최우선, 단독 선행
        │
        ▼
PLAN_02 드라이버 (계약 우선; 업로드/Vision·기업마당·법제처…)
        │
   ┌────┼─────────────┐
   ▼    ▼             ▼
PLAN_03 PLAN_04 PLAN_05 PLAN_05B  ← MVP capability(4개), 기반+필요 드라이버 후 병렬
EXE-01  MON-03  PEO-01  MON-02
   └──────┴───────┴───────┘
        │
        ▼
PLAN_06 크로스커팅 (보안·PII·trace·cost·autonomy·eval·readiness) ← 상시 병행, 출시 게이트
```

- **P0 선행**: PLAN_01 → PLAN_02. (capability의 모든 종속이 여기 고정)
- **P1 병렬**: PLAN_03/04/05는 기반+자기 드라이버 확정 후 동시 진행 가능.
- **P1 상시**: PLAN_06는 capability와 병행하며 출시 전 게이트.
- **지식 플레인(OKF 실어댑터)**: PLAN_32(RAG-Anything 통합)는 PLAN_01/02(StoragePort·ModelGateway·outbox) 이후 착수하는 인프라 워크스트림이다. PLAN_05/03/04 capability가 소비처(OKFPort)이며 어댑터가 생기면 자동 강화된다. **P0 AGE GO/NO-GO**가 착수 게이트(§1.1 PLAN_32 행 참조).
- **상시 오버레이(thin overlay)**: PLAN_33(EDD×Loop 합성)은 PLAN_06와 함께 상시 병행하는 평가 오버레이다. 평가 계약·센서·배치규칙만 소유하고 메커니즘은 PLAN_11(eval/promotion)·PLAN_27(정지·HITL gateway)·PLAN_29(LangSmith sink)·PLAN_07(Automations 인박스)에 위임한다(§1.1 레지스트리·§1.2 권위표 참조).
- **배포 오버레이(deployment overlay)**: PLAN_34(Production 배포 토폴로지)는 PLAN_27/28/29/06 계약을 물리 배포(Docker·Cloud Run/Scheduler·Supabase·`/tick`·DB-queue·CI/CD)로 grounding하는 **하류 문서**다. 상류 계약 동결 후 P0→P5 detail-out하며, 배포 기질 제약 6종은 §12.5 reconciliation으로 상류(PLAN_27 T1/T3/T5·28 §4·29 §4.5·06 P6)에 흡수 완료. 메커니즘 미소유.

---

## 7. Decision Register (잔여 결정·부분 확정)

| ID | 결정 | 영향 문서 |
|---|---|---|
| C1 | 룰엔진 build-vs-buy (노무·세무) — Phase 1은 자체 룰 2-레이어 방향, PEO-02/MON-01 Phase 2 착수 시 buy/build 재판정 | PLAN_05·21, PLAN_20 |
| ~~C2~~ ✅ | **MVP = 4개 확정** (EXE-01·MON-03·PEO-01·MON-02) | PLAN_05·05B |
| ~~C3~~ ✅ | 자체 Driver 범위 — 리서치 v2.0로 확정 | PLAN_02 |
| ~~C4~~ ✅ | 비용 **산식·구조 확정**(본사료+지점단가, MRR 정합). 가격 *숫자*는 창업자 확정 | PLAN_06 |
| ~~C5~~ ✅ | **Phase 1: backend-mediated GUC 트랜잭션 로컬(전용 app role) + service_role 금지 + direct access 비활성 / Phase 2: JWT direct path 강화** | PLAN_01·08·27 |
| ~~C6~~ ✅ | **4계층 trace + redaction default-on + per-tenant off + Data Classification** | PLAN_06 |
| D34-1~8 | **PLAN_34 배포 결정 8종(2026-06-24~25 확정)**: 자율·주기 / Cloud Run+Scheduler+Supabase / DB-as-queue / Discord notify-only / 리전=~~서울~~→**도쿄**(D34-5 번복 2026-08-15) / prod 단일+preview / 자동배포 / checkpoint 격리=tenant-prefixed thread_id(app-enforced, prefix-RLS 정책은 실매장 PII 전 follow-up — 2026-06-26 정정). 상세=PLAN_34 §0.3 | PLAN_34·27(T5)·06·25·28·29 |

> 과거 **MVP 3번째 권고**는 C2에서 superseded. 현재 활성 결정은 **MVP 4개 = EXE-01·MON-03·PEO-01·MON-02**다. C4는 가격 산식·구조는 accepted, 최종 가격 숫자는 창업자 sign-off 전까지 partial로 관리한다. 향후 `docs/adr/` 또는 `docs/decisions/` 도입 시 C1~C6과 D1~D9를 ADR로 승격한다.

---

## 8. 진행 현황

- [x] PLAN_00 인덱스·ADR (본 문서)
- [x] PLAN_01 기반 (7 Phase: 도메인·포트 → State/RLS → Identity → Kernel → Write-path/RBAC → Outbox → OKF)
- [x] PLAN_02 드라이버 (5 Phase: 베이스 → 업로드/Vision → 기업마당 → 소진공/기상청/법제처 → notify)
- [x] PLAN_03 EXE-01 (5 Phase: 매뉴얼도메인 → 캡처/무결성 → 판정 → 알림/배포 → Learn/E2E)
- [x] PLAN_04 MON-03 (5 Phase: 도메인/매칭 → 수집 → 매칭/초안 → 알림/T3 → Learn/E2E)
- [x] PLAN_05 PEO-01 스케줄러 (5 Phase) — **C2 확정: MVP 4개**
- [x] PLAN_05B MON-02 순마진 (4 Phase) — **C2 확정: MVP 4개**
- [x] PLAN_06 크로스커팅 (6 Phase: PII → Trace → Guardrails → Promotion → Cost → Readiness)
- [x] PLAN_07 Phase 2 프로그램 계획 (6 WS)
- [x] **PLAN_08~23 Phase 2 상세 (16개)**: 08 멀티테넌트 · 09 카카오 · 10 POS · 11 eval/승급 · 12 GRO-01 · 13 GRO-02 · 14 GRO-03 · 15 INT-01 · 16 INT-02 · 17 INT-03 · 18 EXE-02 · 19 EXE-03 · 20 MON-01 · 21 PEO-02 · 22 PEO-03 · 23 대시보드
  - ⚠️ 번호 주의: 21 PEO-02(출퇴근)은 2026-06-25 현장 피드백으로 **Phase 1 승격 → 현 정본은 PLAN_35**(§1.1 레지스트리). 위 21번은 historical 슬롯이다.
- [x] **PLAN_24 회의 반영 기록 (2026-06-17)**: 회의↔계획 델타 9건(D1~D9) 반영, 액션아이템·CSF 기록. 타깃 수정: PLAN_04·05·05B·06·07·20.
- [x] **PLAN_25 Phase 1 WBS & 일정 (2026-06-17)**: WBS W0~W8 + W8A(총 ~116 dev-day) + 13주 주차별 To-Do + 마일스톤 M1~M6 + PLAN_27/28/29 gate 종속그래프.
- [x] **PLAN_28 AgentOps Control-Plane-Ready Kernel (2026-06-18)**: full control plane 구현은 Phase 2로 유지하면서 Phase 1 static registries, replayable snapshot refs, readiness manifest, eval refs, OKF/RAG vocabulary, gate split을 고정.
- [x] **PLAN_29 LangSmith Observability Contract (2026-06-19)**: LangSmith/OTel sink 운영계약, observability envelope, redaction/retention/purge, eval dataset privacy, cost/SLO/readiness evidence를 고정.
- [x] **PLAN_31 핸드북 인사이트 반영 분석 (2026-06-19)**: PLAN_30 핸드북 109챕터를 시스템 설계(27 PLAN + SPEC + `ports.py`)에 교차분석(108→106 finding 생존, false-gap 2 제거). **Tier 0 계약 4종을 `ports.py`에 반영**(typed injection_policy·`PolicySnapshotRef`+async carrier·`ToolCallEnvelope` notify category·`SubagentRuntimeManifest`/`BudgetLedger`/`FailureEnvelope`; 계약 테스트 GREEN). **Tier 1/2 권고를 PLAN_01·02·04·06·11·27 Quality Gate/RED/Notes에 흡수**. confirmation 19개로 기존 설계 정렬 확인. 상태: **Proposed(미트리아지)** — 채택분은 ADR 승격.
- [x] **PLAN_34 Production 배포 토폴로지 (2026-06-25)**: durable runtime 계약의 물리 배포(uv Docker·Cloud Run/Scheduler·Supabase(~~서울~~→**도쿄**, 2026-08-15 번복)·`/tick`·DB-as-queue·health/drain·CI/CD·secrets). 배포 기질 제약 6종을 상류(PLAN_27 T1/T3/T5·28 §4·29 §4.5·06 P6)에 reconciliation 흡수. 결정 D34-1~8 확정. 메커니즘 미소유(하류 overlay) — 상류 동결 후 P0→P5 detail-out.

Overall: 계획 문서는 PLAN_38까지 존재한다(2026-06-25 PLAN_35/36/37 추가, 2026-06-27 PLAN_38 추가). **진행률의 단일 출처는 §1.1 Active Plan Registry의 `implementation_status`/`gate_status`** 이며 여기에 고정 카운트를 박지 않는다(stale 방지 — AGENTS.md anti-stale 패턴과 일치). + **PLAN_24 회의 반영 기록**. **MVP = EXE-01 + MON-03 + PEO-01 + MON-02 (4개, 회의 06-17 재확정)** · 테스트베드 = **서리단 3호점 + 청솔로 커피** · 마케팅(리뷰/SNS)은 **Phase 2 유지** · C1~C6 결정 완료(C4 가격숫자만 창업자 확정) · Phase 3(PLAN_30+)는 착수 시 스폰

추가 개정 overlay: **PLAN_26 AgentOps Cloud-native 개정** + **PLAN_27 Runtime Contract P0 보정** + **PLAN_28 AgentOps Control-Plane-Ready Kernel** + **PLAN_29 LangSmith Observability Contract** — Playbook은 advisory이고, capability implementation은 PLAN_25의 capability-start / agentic-async capability-start / release gate split을 따른다. 후속 수정은 PLAN_01/02/06/08/11/23/25/27/28/29/TESTING에 흡수한다.

---

## 9. Notes & Learnings

- ralplan 합의는 서브에이전트 불안정으로 인라인 RALPLAN-DR로 수행(투명 고지).
- "계약 우선" 합성안이 capability↔기반 결합 리스크의 핵심 완화책.
- 자식 문서는 한 번에 하나씩 작성(문서 길이 관리), 작성 시 SPEC 최신본 + 진단 정정 반영.
- **2026-06-17 회의 반영**: 계획 세트(06-14)는 회의에서 대부분 확정·정렬됨. 델타(세무 HITL 구조·스케줄러 가중치/L1·순마진 파킹통장·지원금 API primary+월 보조 크롤링·직원 동의/제3자 금지·테스트베드)는 [PLAN_24](./PLAN_24_meeting_20260617.md)에 단일 기록하고 영향 문서에 타깃 반영. CSF 4(법률경계·프라이버시·현장적응·모듈화)는 출시 게이트와 정합.

---

*내 가게 매니저 · 구현 계획 마스터 인덱스 PLAN_00 · 팀 내부 전용 · 2026-06-14*
