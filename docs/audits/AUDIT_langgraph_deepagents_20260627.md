# 감사 보고서 — LangGraph/deepagents 구현·문서·미들웨어 안정성 전수 점검

**일자**: 2026-06-27
**대상**: `src/` 백엔드 커널(141 py) · `test/`(174 py) · `docs/`(specs 4·plans 44) · `reference/Langchain/playbook`(139)
**기준선(정답)**: 공식 스킬 9종 — `ecosystem-primer`, `deep-agents-core/orchestration/memory`, `langgraph-fundamentals/persistence/human-in-the-loop`, `langchain-middleware/fundamentals`
**방법**: 158개 서브에이전트 워크플로 — 10개 영역 Explore(Sonnet) → 기준 대조 Audit(Opus) → 적대적 Verify(Opus) → 미들웨어 분석 → 누락 비평. 총 finding 136 / **확인 116** / 반박·미확증 20.
**감사자 직접 검증(ground truth)**: 아래 §1.

> ⚠️ 본 보고서는 점검 기록이다. 수정 진행 상태는 §7 로드맵과 task 목록으로 추적한다.

---

## 1. 검증 게이트 결과 (감사자 직접 실행 — 문서 인용 아님)

워크플로 감사는 **정적 열람** 위주였다(누락 비평 gap #1). 이를 보완해 감사자가 직접 게이트를 실행·확인한 결과:

| 게이트 | 결과 | 비고 |
|---|---|---|
| `ruff check src test` | ✅ **All checks passed** | |
| `mypy src` | ✅ **Success, 141 files, 0 issue** | |
| `pytest -m "not awaiting_impl"` | ✅ **전부 통과(exit 0)**, 소수 skip(DB 의존) | 센서 GREEN |
| `pytest -m awaiting_impl --collect-only` | ✅ 활성 RED 0 (수집 0) | "0 RED" 주장 사실 |
| `langgraph-checkpoint-postgres` import | ✅ 현재 dev 환경 import OK(3.1.0 설치됨) | **단, uv.lock에는 0건** → §2 |
| `deepagents` in `uv.lock` | ✅ 0.6.11 resolve됨 | pyproject엔 버전 specifier 없음 → §4 |

### Ground-truth 정정 (감사 finding의 오류 수정)
- **[정정] `langgraph-checkpoint-postgres`**: 감사 finding `docs-core-1`은 "`>=3.1`이 resolve 불가(실제 2.x)라 import가 ModuleNotFoundError"라고 단정했으나 **틀렸다** — 3.1.0이 실존하고 현재 환경에 설치돼 `from langgraph.checkpoint.postgres import PostgresSaver`가 **성공**한다. 진짜 문제는 **uv.lock 드리프트**다(아래 §2). `>=3.1` 자체는 유효.
- **[정정] deepagents 설치 상태**: 일부 finding이 "deepagents가 lock에 없어"라고 섞어 서술했으나, deepagents는 uv.lock에 0.6.11로 **존재한다**. 정확한 리스크는 (a) pyproject에 **버전 specifier 전무**(다음 `uv lock` 시 drift), (b) **import 0건**(정체성 불일치)이다.

---

## 2. 종합 평가

| 축 | 판정 | 근거 |
|---|---|---|
| **구조(Clean Arch)** | ✅ 매우 양호 | domain 외부 import 0(grep·AST 센서 강제), application은 port-only(langgraph import 0), 모든 langgraph/openai import가 infrastructure 내부. ruff/mypy clean. |
| **LangGraph 패턴 정확도** | ✅ 양호 | StateGraph/compile/interrupt/Command(resume) 정석, thread_id 테넌트 격리, HITL 멱등성(interrupt 전 side-effect 0), 최신 1.x import 경로. |
| **운영 동작 안전성(robustness)** | ⚠️ **미입증·구멍 다수** | silent degrade, timeout/재시도/폴백 부재, 테넌트 격리 부재, budget/usage 계측 무력(0 하드코딩), 실 런타임이 placeholder 그래프. |
| **문서 정합** | ⚠️ stale 다수 | "LangGraph 미설치" 반복 단정(실제 설치·배선), checkpointer docstring stale, deepagents 정체성 과장, 진행표기 stale. |
| **의존성 위생** | ⚠️ | floor가 설치버전과 메이저 갭, deepagents 무핀, lock 드리프트(checkpoint-postgres). |
| **재현성·동적 안전** | ❓ 미검증 | 로컬 PG 없이 integration/security 다수 skip 가능성, 동시성/장애모드 미검증(§6). |

**한 줄 결론**: *"코드 구조는 깨끗하나, 실제로 안전하게·재현 가능하게 동작한다는 점은 미입증."* 가장 시급한 군은 **silent degrade 안티패턴(다수 finding의 공통 근본원인)**, **계측 0 하드코딩(budget/cost 무력화)**, **실 런타임이 정책·모델 없는 placeholder**다.

---

## 3. 확인된 finding — 치명/높음 (테마별 dedup)

### F-A. [HIGH] ModelUsage(토큰·비용·지연)가 전부 0으로 하드코딩 — budget·cost 게이트·관측 무력화
`infra-mod-okf-2`, `application-5`, `infra-api-observ-deploy-3`
- **현상**: `StaticModelGateway._run`(gateway.py:55-59)이 `input_tokens=0, output_tokens=0, latency_ms=0, estimated_cost_krw=0`을 고정. `openai_provider.py`는 응답 본문 문자열만 반환하고 `resp.usage`를 읽지 않음(검증: usage/timeout/max_retries 매칭 0).
- **영향**: 이 usage를 소비하는 `vision.py:56`은 항상 cost=0. `run_rule_policy`의 `total_cost` evaluator·token budget·비용 알림이 **실데이터로 영원히 0** → runaway 비용 차단 불가, cost 게이트가 거짓 GREEN.
- **권고**: Provider 시그니처를 `(output_text, usage)`로 확장(또는 ModelUsage 반환). gateway가 실 usage 전달, `latency_ms`는 `_run`에서 측정, 비용은 모델별 단가표로 산출.

### F-B. [HIGH] PostgresSaver 조립 실패의 무로그 silent degrade → 운영 durable HITL 손실 은닉
`runtime-kernel-8`, `infra-state-3`, `docs-core-2`, `docs-plans-specs-5`, `infra-api-observ-deploy-4`, `infra-mod-okf-4`, `tests-4` (7개 영역에서 동일 근본원인 검출)
- **현상**: `checkpointer.py:40-42`의 `except Exception: return InMemorySaver()` — DSN이 설정된 운영에서도 import/연결/`setup()`의 **모든** 예외를 로그 한 줄 없이 삼키고 휘발 저장소로 강등. 같은 repo의 `ingest_corpus`(L357)는 로그를 남기는데 **가장 치명적인 이 경로만 무로그**. (정정 2026-06-27: `_postgres_reachable`도 무로그였다 — F-B의 대조 예시에서 제외하고 별건 §5 `infra-mod-okf-12`로 추적; PLAN_38 `pg-reachable`에서 경고 추가.)
- **영향**: Cloud Run처럼 tick마다 프로세스가 교체되는 환경에서 InMemorySaver는 interrupt 상태가 프로세스 경계에서 휘발 → 승인 대기 중인 정부제출·카카오 발송이 재시작 시 **유실**되거나 checkpoint 부재로 **처음부터 재실행(중복 집행)**. 운영자는 durable이라 오인. 추가로 `setup()` 실패 시 `conn` 누수(tests-4).
- **권고**: 예외를 `ImportError`(개발=드라이버 부재)와 운영 예외로 분리. DSN 있고 운영 플래그(`STOREOS_REQUIRE_DURABLE=1`)면 **fail-fast(raise)**로 거짓 GREEN 차단, 아니면 `_log.warning(exc)` 후 폴백. `conn`은 `try/finally`로 누수 방지. → **§미들웨어 R5**.

### F-C. [HIGH→근본] uv.lock 드리프트 — `langgraph-checkpoint-postgres`가 lock에 없어 클린 빌드에서 durable HITL 로드 불가
`docs-core-1`(정정 적용)
- **현상**: pyproject가 `langgraph-checkpoint-postgres>=3.1`을 선언하지만 **uv.lock에 0건**(base `langgraph-checkpoint`만). 현재 dev 환경은 pip로 깔려 import되지만, `uv sync --frozen`으로 재현하는 **Cloud Run/CI 클린 빌드에는 빠진다** → `PostgresSaver` import 실패 → F-B의 silent degrade와 결합해 **항상 InMemory로 조용히 강등**.
- **권고**: `uv lock` 재생성으로 lock에 반영 + floor 정정(§4). 이후 DB 가용 통합 테스트로 PostgresSaver 실조립 검증. `uv lock --check`를 CI 게이트로.

---

## 4. 확인된 finding — 중간 (테마별 dedup)

### F-D. [MED] 실 `/tick` 런타임이 정책·모델·budget 없는 placeholder OODA 그래프 — KernelOrchestrator·ModelGateway는 orphan
`application-2`, `docs-core-3`, `infra-state-5`, `docs-plans-specs-4`
- **현상**: `/tick` → `composition._default_graph_driver` → `GraphRunDriver(build_ooda_graph)`. `build_ooda_graph`의 `_sense/_decide/_act`는 단지 `steps` 리스트에 문자열 append(LLM·tool·정책 0). 반면 정책 게이트·budget 루프·HITL nonce를 갖춘 `KernelOrchestrator`(kernel.py)와 `build_model_gateway()`는 **src 어디서도 인스턴스화/호출 안 됨**(grep 0). `build_ooda_graph`는 interrupt가 없어 `park_waiting`/`resume_resolver`/durable HITL 큐 전체가 **실 경로에서 한 번도 활성화 안 됨**(테스트의 `build_hitl_graph`로만 검증).
- **영향**: 문서가 약속한 "권한·격리·룰엔진·budget을 코드로 강제"가 **production 실행 경로엔 부재**. /tick은 capability 작업을 하지 않는 골격만 돈다.
- **권고**: graph_driver 노드를 KernelOrchestrator/ModelGateway 경유로 위임 배선하거나, 최소한 문서에 "현 /tick은 placeholder, KernelOrchestrator·HITL 미배선" 명시. **미배선 상태로 'Agent Kernel GREEN' 주장 금지.** → **§6 의사결정**.

### F-E. [MED] ModelGateway가 budget 인자를 받지만 강제하지 않음 (docstring과 불일치)
`infra-mod-okf-1`, `application-4`, `infra-api-observ-deploy-3`
- **현상**: `_run`/`complete`/`classify`가 `budget: TokenBudget`을 받지만 `max_input/output_tokens`·`max_cost_krw` 어디서도 검사 안 함. docstring(gateway.py:5)은 "budget도 강제한다"고 명시 → 불일치. F-A(usage 0)와 결합해 비용 폭주 방어가 실재하지 않음.
- **권고**: `_run`에서 입력 토큰 추정 + budget 초과 시 BLOCK(또는 soft-cap 경보), 또는 docstring에서 강제 주장 제거하고 책임 위치 명시.

### F-F. [MED] OpenAI provider/embedder/vision 클라이언트 timeout 미지정 — 기본 ~600s 블로킹
`infra-mod-okf-3`
- **현상**: `make_openai_provider`·`make_openai_vision_provider`·`make_openai_embedder` 모두 `OpenAI(api_key=key)`만 — timeout/max_retries 없음. openai SDK 기본 ~600s. 특히 `AgeOKFAdapter.search`가 쿼리마다 동기 호출하는 embedder가 hang하면 순차 tick 전체를 수백 초 블로킹. `drivers/base.py`의 HttpxTransport(5000ms 명시)와 비대칭.
- **권고**: `OpenAI(api_key, timeout=..., max_retries=...)` (env 조정). → **§미들웨어 R2**.

### F-G. [MED] 테넌트 순회 tick runner에 per-tenant 오류 격리 없음 — 한 테넌트 실패가 전체 중단
`infra-state-1`
- **현상**: `build_tick_runtime.runner`(composition.py:435)의 `for tid in tenant_ids:`가 `run_tick`을 try/except로 감싸지 않음. 한 테넌트 예외 → 루프 중단 → 이후 테넌트 미처리 → `/tick` 500 → 반복 시 뒤쪽 테넌트 영구 굶음. 같은 파일 `ingest_corpus`는 per-item 격리 패턴을 이미 보유.
- **권고**: 루프 본문 try/except + `_log.warning` + 다음 테넌트 진행. lease claim이라 미완 run은 다음 tick 재개로 안전. 실패 테넌트 수를 응답에 포함. → **§미들웨어 R4**.

### F-H. [MED] admin DSN 미설정 시 app role(RLS)로 tenants 조회 → 0 테넌트 silent failure
`infra-state-2`
- **현상**: `STOREOS_ADMIN_DSN` 미설정 시 admin_factory가 app DSN으로 폴백. `_list_tenant_ids`는 GUC를 설정하지 않고 `SELECT id FROM tenants` 실행 → app role은 FORCE RLS + `id = current_setting('app.tenant_id')` 정책에 막혀 **0행** → `tenant_ids=[]` → 모든 run 미처리인데 `/tick`은 `{"status":"ok","tenants":0}` 200 반환. 운영에서 admin DSN 누락 시 자율 루프 전체가 조용히 무효.
- **권고**: tenants 조회 전용 service-role/admin DSN 필수화, 또는 폴백 시 tenants=0이면 `_log.warning`/예외/readiness 경보.

### F-I. [MED] BaseDriver egress allowlist가 `policy=None`이면 우회 (fail-open)
`infra-mod-okf-5`
- **현상**: `base.py:74-77` egress 체크는 `policy is not None`일 때만. `BizinfoDriver`/`LawDriver` public 메서드가 `policy=None` 기본값 허용 → 호출자가 생략하면 allowlist 강제 통째 비활성(fail-open). `assert_no_raw_secret`는 항상 실행(fail-closed)인 것과 비대칭.
- **권고**: policy 필수화, 또는 `policy=None`을 빈 allowlist로 간주해 전 egress 차단(fail-closed).

### F-J. [MED] AgeOKFAdapter.upsert가 autocommit 하에서 AGE MERGE + pgvector INSERT 분리 실행 — 원자성 미보장
`infra-mod-okf-8`
- **현상**: `age_adapter.py:110-120` `conn.autocommit=True`에서 vertex MERGE와 `okf_embeddings` INSERT가 별도 커밋. MERGE 성공 후 INSERT 실패 시 vertex는 있는데 임베딩 없음 → hybrid search(pgvector top-k→hydrate)에서 해당 concept **영구 누락**.
- **권고**: upsert 전체를 단일 트랜잭션(autocommit=False + 명시 commit, 예외 시 롤백).

### F-K. [MED] ports.py 계약이 이미 존재하는 도메인 타입을 `Any` 플레이스홀더로 선언
`domain-2`
- **현상**: `ports.py`가 `PendingWrite=Any`, `DeliveryResult=Any`, `Actor=Any`로 선언했으나 실제 타입 존재(Actor=core.py:49, PendingWrite=write.py:24, DeliveryResult=driver_data.py:131). 결과로 `ApprovalGate`/`NotifyPort` 시그니처가 Any로 퇴화 → `@runtime_checkable` Protocol·mypy 검증력 상실. contract-first 원칙 위반.
- **권고**: 실제 import로 교체(순환 우려 시 `TYPE_CHECKING`), 3-파일 동기 PR(ports.py / test_runtime_contracts.py / TESTING.md).

### F-L. [MED] 의존성 floor가 설치/검증 버전과 메이저 갭 + deepagents 무핀
`docs-core-5`, `tests-2`, `docs-plans-specs-2`, `infra-api-observ-deploy-2`
- **현상**: `langgraph>=0.2`(설치 1.2.6 — 0.x→1.x API 대변경), `openai>=1.0`(설치 2.44.0), `langsmith>=0.1`(설치 0.9.1). `deepagents`는 **버전 specifier 전무**(0.6.11, pre-1.0 급변). 코드는 `langgraph.types.interrupt/Command`(1.x API)에 의존하므로 `>=0.2` 환경에선 import 실패.
- **권고**: `langgraph>=1.2,<2`, `openai>=2,<3`, `langsmith>=0.9`, `deepagents>=0.6.11,<0.7`. requirements-dev.txt·uv.lock 3원 동기.

---

## 5. 확인된 finding — 낮음 (그룹 요약)

**문서-구현 stale (doc_impl_mismatch)** — `application-9`, `docs-core-6/7/8`, `docs-plans-specs-1/7/8`:
- `graph_driver.py:7-8` docstring "체크포인터는 InMemorySaver, PostgresSaver는 후속 작업" → 실제 composition이 PostgresSaver 주입(stale).
- `kernel.py:4-7` "LangGraph/deepagents 미설치", 미래 경로 `infrastructure/kernel/graph.py` → LangGraph는 설치·`runtime/graph_driver.py`에 배선됨(경로·상태 불일치).
- PLAN_00 §1.1·PLAN_01 L224/239/369/395 "미설치라 연기" → 사실과 반대.
- README:25 "런타임 의존성 미추가" → 이미 추가됨.
- PLAN_00 §8 "27/27 계획 문서 완료" → PLAN_35/36/37 추가 후 stale(§1.1과 불일치).

**deepagents 정체성** — `docs-core-4`, `docs-plans-specs-3`: README:3/5·pyproject·AGENTS가 "LangGraph + deepagents 커널" 단정하나 src에 deepagents import 0건. `policy_hook.py`는 deepagents permissions를 의도적으로 우회·자체 구현.

**setup() startup 매번 호출** — `docs-core-9`, `infra-api-observ-deploy-7`, `infra-state-4`, `docs-plans-specs-9`: `app=create_app()`(모듈 import) → `build_graph_checkpointer` → `saver.setup()`. 공식 권고는 배포 1회. idempotent라 비치명적이나 콜드스타트 DDL 경합.

**기타 안정성(stability)**:
- `application-3` [correctness]: `executor=None`이면 외부효과 없이 리터럴 `"side-effect"` 기록 후 **COMPLETED** → write 미실행인데 성공 종료(silent no-op). → executor 필수화/fail-closed.
- `infra-api-observ-deploy-6`: OTel BatchSpanProcessor에 force_flush/shutdown 없음 → Cloud Run scale-to-zero 시 span 유실.
- `infra-api-observ-deploy-8`: ModelGateway.audit이 in-memory list → 재시작·멀티워커 시 휘발/분산.
- `infra-api-observ-deploy-9`: POST /tick에 앱 수준 인증·예외핸들러·로깅 미들웨어 전무(IAM 단일 방어선). → **§미들웨어 R8**.
- `infra-api-observ-deploy-15`: PostgresSaver 단일 커넥션 공유 → 멀티워커/동시 /tick 시 psycopg 동시성 오류.
- `infra-mod-okf-9`: SupabaseStorageAdapter 재시도/degrade 없음(5xx 즉시 전파).
- `infra-mod-okf-10`: 인입 RuntimeIdentity의 trace_id/run_id가 상수 `okf-ingest` → 동시 잡 trace 뭉침.
- `infra-mod-okf-11`: BaseDriver `per_tool_timeout_ms`가 관측 기록 전용(실 transport timeout 미적용) → 오해.
- `infra-mod-okf-12`: `_postgres_reachable`이 예외를 무로그 False 흡수.
- `domain-3`: `BudgetLedger`만 mutable + `debit_parent_ledger` in-place → 병렬 subagent lost-update 예산 우회 가능.
- `domain-4`: `VersionUnavailable`이 `ValueError` 상속(DomainError 계층 밖) → `except DomainError` 일괄 처리에서 누락.

**보안(anti_pattern)**:
- `infra-state-10`: app role 비밀번호가 마이그레이션에 평문 `'app'` 하드코딩(시크릿 env 원칙 위반).

---

## 6. 누락 비평 — 본 감사가 다루지 못한 영역 (후속 점검 필수)

워크플로 감사는 **정적·읽기전용**이라 다음이 미검증이다(비평가 10 gap). "구조는 깨끗"은 입증됐으나 "실제 안전 동작"은 미입증.

1. **검증 게이트 실제 실행** — ✅ 일부 보완(§1: ruff/mypy/collect). 단 **DB 의존 integration/security가 로컬 PG 없이 skip/error 되는지(커버리지 착시)** 미확인.
2. **보안 테스트 본문** — `test/security/` 27개 중 ~6개만 열람. cross_tenant·jwt_rls·no_auto_submit·pii_policy 등 **최상위 안전 계약** assertion 강도·DB 미가용 시 silent skip 미검증.
3. **드라이버 보안** — `web_upload.py`(업로드 path traversal·content-type·SSRF), `vision.py`(EXIF/SVG), `notify.py`(카카오) 미감사. PLAN_37 EXE-01 사진 재설계의 사용자 직면 표면.
4. **OKF Knowledge-Plane** — `kp_migrations/0001_okf.sql` RLS, AGE Cypher 인젝션(코퍼스 문자열 파라미터화), prompt injection 차단 미확인.
5. **웹 E2E 하네스** — `e2e/`(Playwright)·package.json 전면 미점검. "웹앱 미구현" 주장과 e2e 자산 범위 reconcile 안 됨.
6. **PLAN_00 §1.1 status ↔ 실측 교차검증** — 레지스터 GREEN 주장을 실제 suite 통과와 대조 안 함.
7. **시크릿·prod 표면** — gitleaks 스캔, `.env.example` ↔ `os.getenv` 키 diff, `/api/test/*` prod 비활성 강제 미검증.
8. **동시성·장애모드** — outbox 재시도·run_queue lease 만료·멀티워커 동시 /tick 동적 거동 미검증(integration ~60개 미열람·미실행).
9. **비용 계측 end-to-end** — usage 파싱→budget→cost 종료 경로 추적 안 됨(F-A와 연결).
10. **의존성 3원 정합** — ✅ §1에서 정정(deepagents in lock·unpinned / checkpoint-postgres lock 누락). `uv lock --check` CI 게이트 제안.

---

## 7. 미들웨어 안정성 권고 (11종, 우선순위)

> 이 repo는 `create_agent`/`ToolNode`/langchain-middleware 스택을 쓰지 않고 LangGraph StateGraph를 GraphRunDriver로 감싸므로, 미들웨어를 **LangGraph 등가물**로 적응 배치한다. langgraph/openai import는 infrastructure에만(clean-arch 센서 강제). domain `ports.py`에 `RetryPolicy`(L140)·`TimeoutPolicy`(L153)가 **이미 선언됐으나 미배선** — 매핑은 infra 경계에서만.

| # | 우선 | 미들웨어(등가) | 삽입점 | 막는 장애 |
|---|---|---|---|---|
| R2 | **HIGH** | provider 클라이언트 timeout/max_retries | `openai_provider.py` 3개 팩토리·`okf/embedding.py` | ~600s hang이 tick 전체 블로킹 (F-F) |
| R4 | **HIGH** | bulkhead 격리(테넌트 try/except) | `composition.build_tick_runtime.runner` | 한 테넌트 실패가 전체 /tick 마비 (F-G) |
| R5 | **HIGH** | degrade fail-loud + 운영 fail-closed | `checkpointer.build_graph_checkpointer` | durable HITL 무성 손실 (F-B, 다수 finding 공통 근본) |
| R1 | **HIGH** | `wrap_model_call` 등가(재시도+모델폴백) | `gateway._run` provider 콜 / `composition.build_model_gateway` | 단발 429/5xx가 run 실패·비멱등 재실행 |
| R3 | **HIGH** | 노드 `RetryPolicy` | `graph_driver.build_ooda_graph`/`build_hitl_graph` add_node | transient 노드 실패가 run 전체 실패로 격상 |
| R8 | MED | `after_model` 등가(usage 계측+budget) | `gateway._run` + Provider 계약 확장 | 비용 폭주 무방비, budget 거짓 0 GREEN (F-A/F-E) |
| R9 | MED | `wrap_tool_call` 등가(재시도 idempotent guard) | `tick.run_tick` outbox.dispatch / `kernel` executor | 일시 발송 실패가 알림/제출 영구 누락 |
| R7 | MED | ingress guardrail(인증·예외핸들러·로깅) | `api/main.py:create_app`/_tick | 인증 우회 배포 시 비용/외부효과 남용 (R8 보안) |
| R6 | MED | `recursion_limit` | `graph_driver.GraphRunDriver.drive` invoke config | (향후 루프 도입 시) 무한루프 비용 폭주 |
| R10 | MED | HITL 승인(interrupt/resume 실배선) | `_default_graph_driver`→`build_hitl_graph`+resume_resolver | 비가역 외부효과 무승인 자동집행(SPEC §5.1 T3) |
| R-ctx | LOW | 컨텍스트 요약(before_model) | (실 메시지 누적 도입 시) OodaState 확장 | 장기 run 토큰 초과로 model 실패 (현재 비차단) |

**핵심 레버리지**: 다수 HIGH finding(checkpointer silent degrade·`_postgres_reachable`·tick 격리)이 **"광범위 except 무로그 degrade"** 단일 안티패턴에서 나온다. **R5의 fail-loud 원칙을 cross-cutting 적용**하면 함께 해소. 기존 모범 패턴(`drivers/base.py` 지수백오프 재시도, `ingest_corpus` per-item 격리)을 ModelGateway·tick·checkpointer로 **확장**하는 것이 정석.

**착수 순서(레버리지×저위험)**: R2(클라이언트 timeout, 거의 1줄) → R4(테넌트 격리, 기존 패턴 복제) → R5(checkpointer fail-loud) → R1(provider 재시도/폴백) → R3(노드 RetryPolicy) → R8/R9/R7 → R6/R10(실 capability·실 비용 데이터 붙는 시점 동기). 각 변경 RED→GREEN TDD.

> API 검증(context7 라이브): `recursion_limit`은 invoke config **최상위** 키(configurable 밖). `add_node(retry_policy=...)` 존재. `wrap_tool_call`은 `handler(request)` 패턴, **yield 금지**(generator 시 NotImplementedError). 정확한 import 경로·필드명은 구현 직전 context7로 재확인.

---

## 8. 수정 로드맵 & 의사결정 필요 항목

### 즉시 수정(저위험·고가치) — 코드
- **P0**: R2(provider timeout) · R4(테넌트 격리) · R5(checkpointer fail-loud + conn 누수 방지) — F-F/F-G/F-B 해소.
- **P1**: R1(재시도/폴백) · R3(노드 RetryPolicy) · R6(recursion_limit) · R9(outbox/executor 재시도).

### 의존성 위생 — 설정
- F-C: `uv lock`으로 checkpoint-postgres lock 반영 + `uv lock --check` CI.
- F-L: floor 현실화 + deepagents 핀.

### 문서 정합 — 무위험
- §5 stale 일괄 정정(단일 출처 PLAN_00 §1.1부터). deepagents 정체성 정정.

### 사람 의사결정 필요 (단독 결정 보류)
1. **F-D / R10 (아키텍처)**: `/tick`을 (a) KernelOrchestrator·ModelGateway·HITL 그래프에 **실배선**할지 vs (b) 현 단계는 문서에 "placeholder·미배선" 명시만 하고 capability 그래프 매핑 후속으로 둘지.
2. **deepagents (F-L/정체성)**: (a) 실제 도입(subagent 하네스)할지 vs (b) pyproject 하드 의존에서 빼고 optional 격리 + 정체성 문구 정정.
3. **F-A/R8 (ModelUsage 실측)**: provider 시그니처 확장 범위(전 provider 일괄 vs OpenAI 우선).
4. **F-B 운영 fail 정책**: 운영에서 PostgresSaver 실패 시 fail-fast(raise/readyz NOT_READY) vs 경보 후 폴백.

---

## 9. 적용된 수정 (2026-06-27) — TDD·게이트 GREEN

최종 게이트: **ruff ✅ · mypy ✅(143 파일) · pytest "not awaiting_impl" ✅(exit 0) · pytest -m security ✅**.

### 코드 (안정성·정확성)
| finding | 수정 | 파일 |
|---|---|---|
| F-A | ModelUsage 실측 — provider가 resp.usage→토큰/지연/비용 반환(전 provider), 단가표 신설, gateway 정규화(str·tuple 둘 다) | `model/pricing.py`(신규)·`openai_provider.py`·`gateway.py`·`okf/embedding.py` |
| F-E | gateway budget docstring 정정 + cost soft-cap 경보(하드 강제는 run 레벨로 명시) | `model/gateway.py` |
| F-F | OpenAI provider/vision/embedder timeout+max_retries(env 조정) | `openai_provider.py`·`okf/embedding.py` |
| F-B | checkpointer fail-loud(항상 로그)+운영 fail-fast(`STOREOS_REQUIRE_DURABLE`)+conn 누수 방지+예외 좁힘 | `runtime/checkpointer.py` |
| F-G/F-H | tick 테넌트 per-tenant 오류 격리(`_run_tenants`)+errors 표면화+0테넌트 경보 | `composition.py` |
| R1 | resilient provider(transient 재시도+선택 모델 폴백, 결정적 예외 비재시도) 신설·배선 | `model/resilient_provider.py`(신규)·`composition.build_model_gateway` |
| R3 | OODA/HITL seam act 노드에 langgraph RetryPolicy(transient 한정) | `runtime/graph_driver.py` |
| R6 | GraphRunDriver.drive recursion_limit(env `GRAPH_RECURSION_LIMIT`) | `runtime/graph_driver.py` |

신규 테스트: `test_model_usage_measurement.py`·`test_resilient_provider.py`·`test_tick_tenant_isolation.py`·`test_checkpointer_degrade.py` + 기존 provider 계약 테스트 갱신.

### 의존성
- **F-C 해소**: `uv lock`으로 `langgraph-checkpoint-postgres 3.1.0`을 lock에 반영(클린 빌드에서 PostgresSaver 로드 가능). `psycopg-pool`도 추가됨.
- **F-L**: floor 현실화(`langgraph>=1.2,<2`·`openai>=2,<3`·`langsmith>=0.9`·`langgraph-checkpoint-postgres>=3.1,<4`), deepagents를 `[project.optional-dependencies].agents`로 격리·핀(`>=0.6.11,<0.7`). pyproject↔requirements-dev↔lock 3원 동기.

### 문서 정합
- 코드 docstring: `graph_driver.py`(checkpointer 주입·안정성·F-D 명시), `kernel.py`(LangGraph 설치·경로 정정·KernelOrchestrator 미배선 명시).
- `README.md`(정체성=LangGraph 기반·deepagents 예정, 의존성 서술), `AGENTS.md`(checkpointer/tick 코드 배선 완료/잔여 구체화).
- `PLAN_00 §1.1`(PLAN_01 행 미설치→배선 GREEN), `§8`(27/27 stale→§1.1 단일출처), `PLAN_01`(×4 "미설치"·경로 정정).

### 보류 (의사결정·실착수 시점 동기) — 후속
- **F-D / R10**: KernelOrchestrator·ModelGateway·HITL 그래프의 /tick 실배선 → 문서에 미배선 명시(완료), capability 그래프 매핑 시 배선(사용자 결정: seam 안정성만 보강).
- **R7**(/tick 앱 인증·예외핸들러·로깅), **R9**(outbox/executor 재시도 — 실 dispatcher[카카오·POS] 착수 시), **R-ctx**(컨텍스트 요약 — 실 메시지 누적 도입 시).
- **F-I**(egress fail-open), **F-J**(AgeOKFAdapter 원자성), **F-K**(ports.py Any 플레이스홀더), setup() 배포 1회 분리, OTel flush, ModelGateway.audit 영속, ingest identity 상수, BudgetLedger race, VersionUnavailable 계층, app role 평문 비번 — 별도 PR 권장(우선순위·범위 분리).
- **§6 누락 비평 전체**(보안 테스트 본문·드라이버 업로드/비전/알림·OKF KP RLS/AGE 인젝션·웹 E2E·동시성/장애모드·시크릿 스캔) — 로컬 PG 기동 후 동적 검증 포함 별도 점검 라운드 필요.

---

## 부록 A. 기준을 올바로 따른 점 (good_practice 42건 요약)
- Clean Arch 종속규칙 준수(domain 외부 import 0, application port-only), AST import-guard·미러 센서가 코드로 강제.
- HITL 멱등성: `_gate`가 interrupt() 먼저 호출, KernelOrchestrator는 "승인 후에만 side-effect"(interrupt 전 side-effect 0).
- thread_id 테넌트 격리(`{tenant}:{run}`), `Command(resume=)` 정석, interrupt 후 `get_state().next` 재invoke 회피.
- prod/dev checkpointer 분기(PostgresSaver/InMemorySaver), 최신 langgraph 1.x import 경로.
- outbox UNIQUE 멱등, resume nonce 1회 소비, lease 기반 claim.
- 드라이버 egress allowlist·credential_ref 주입(raw secret 금지 fail-closed), HttpxTransport timeout 명시.
- ports.py 단일 포트 표면 + 계약 회귀 sentinel, in-memory fake로 포트 검증.

## 부록 B. 산출물 위치
- 워크플로 전체 결과 JSON: 세션 scratchpad `result.json`(116 confirmed·11 middleware·10 gap 전문).
- 본 보고서가 그 요약·정정·로드맵의 정본.
