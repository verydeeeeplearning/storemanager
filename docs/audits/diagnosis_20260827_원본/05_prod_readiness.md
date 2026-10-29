> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# Production readiness 실측 (2026-08-27)

STATUS: 완료

## 0. 측정 방법과 한계

- 작업 디렉터리 `C:/Users/aquap/Desktop/내 가게 매니저`, 파이썬 `PYTHONPATH=. .venv/Scripts/python.exe`. `gh` CLI 인증 확인됨(`verydeeeeplearning`) — GitHub Actions 실행 기록을 실측할 수 있었다.
- **C-1은 실제로 세웠다.** `src.infrastructure.api.main`(= `deploy/api/Dockerfile`의 `CMD uvicorn src.infrastructure.api.main:app`과 동일 모듈, 즉 진짜 프로덕션 엔트리포인트)을 `APP_ENV=prod` + 더미 값으로 새 서브프로세스에서 반복 import하며, 죽는 지점을 하나씩 채워가는 방식으로 관통시켰다. 스크립트: `<scratchpad>/boot_prod.py`(1~12번째 게이트까지 순차 통과), `<scratchpad>/boot_prod_bypass_onboarding.py`(그 뒤 게이트를 보려고 `build_onboarding_service`만 몽키패치로 무해화 — 그 외 전부 실코드). DB에는 실제로 연결하지 않았다(DSN은 더미, 연결 실패는 무시 — 조립 시점 오류만 관심사).
- 이 방법의 한계: (a) MCP 서버·remote sandbox 실행 서비스는 실물이 없어 "매니페스트가 파싱 가능한 형태"까지만 확인했다 — 실제 서버가 응답해야 통과하는 상위 계약(예: 실제 sha256 프로젝션 일치)은 검증 못 했다. (b) `TICK_AUTH_MODE=shared_secret` 경로로 실측했는데, 실제 배포는 `google_oidc`를 쓴다(§4 확인) — 코드는 읽었으나 OIDC 경로 자체를 부팅으로 관통하지는 않았다. (c) `/tick`의 `runner()` 클로저 내부(실제 HTTP POST 호출 시에만 도는 부분)는 조립 시점 실험 범위 밖이다.
- 판정 표기: **확인(실측)** = 실제로 코드를 실행해 재현, **확인(정적)** = 소스 읽기로 조건이 명백함, **미확인** = 시도했으나 결론 못 냄.
- 사람이 쓴 인수인계 문서 `docs/operations/HANDOFF_20260819_GCP배포.md`(2026-08-19)를 발견해 교차 대조에 썼다 — 그 문서의 핵심 주장 중 내가 **독립적으로 재검증한 것**: git에 커밋된 실 시크릿 15개(§2), RLS 커버리지(§2), `pytest test/security` 결과(§2), 배포 워크플로 gap 센서(§2·4), LAB-01 readiness 차단(§4). 재검증 못 하고 인용만 한 것은 §6에 명시했다.
- 🔒 **자기점검 기록**: `pytest test/security -q`를 처음 돌릴 때 `addopts`의 `-q` + 내 `-q` = `-qq`가 되어 `N passed` 줄이 사라졌다(CLAUDE.md가 경고한 바로 그 함정). exit code만 보고 "469 passed"라 적을 뻔했다 — `--tb=short -rN`으로 재실행해 실제 숫자를 회수했다. 아래 §2 수치는 그 재실행 결과다.

---

## 1. `APP_ENV=prod` 조립 거부 전수표

### 1.0 실측 부팅 로그 — 순서대로 막힌 지점 (진짜 엔트리포인트, 실제로 실행)

`app = create_app(tick_secret=build_tick_auth_secret(), tick_token_verifier=build_tick_token_verifier(), plan40_feature_flags=...)` (`main.py:811`)를 모듈 임포트 시점에 실행한 실제 로그. 각 단계는 이전 단계를 더미 값으로 채운 뒤 재실행한 결과다.

| # | 실패 지점 (파일:줄) | 무엇이 없어서 | 채운 더미 값 |
|---|---|---|---|
| 1 | `composition.py:2614 build_tick_auth_secret` | `TICK_SHARED_SECRET`(TICK_AUTH_MODE 기본값 shared_secret) | 더미 시크릿 |
| 2 | `composition.py:104-106 build_runtime_artifact_resolver` | `RUNTIME_ARTIFACT_MANIFEST_JSON`+`SERVICE_VERSION` | `compose_runtime_artifact_manifest()`(실제 함수)로 생성 |
| 3 | `composition.py:1749 build_secure_mcp_runtime_from_env` | `MCP_ENABLED=true` | 설정 |
| 4 | `composition.py:1753` | `MCP_MANIFEST_JSON` | — |
| 5 | `secure_runtime.py:357 MCPRegistryManifest.__post_init__` | 서버 목록이 **비어 있으면 거부**(`servers=[]`는 "MCP servers must be explicit and unique"로 실패) — 최소 1개 이상의 **실제로 리뷰된 MCP 서버**가 있어야 함 | `test/unit/mcp/test_secure_runtime.py`의 픽스처와 동일한 형태의 가짜 서버 1개 |
| 6 | `composition.py:2015 _tool_receipt_key` | `TOOL_RECEIPT_HMAC_KEY`(32바이트+) | 더미 키 |
| 7 | `composition.py:1795 build_remote_sandbox_from_env` | `SANDBOX_ENABLED=true` | 설정 |
| 8 | `sandbox/remote.py:426 RemoteSandboxAdapter.__post_init__` | `SANDBOX_CONTROL_ENDPOINT`가 path/userinfo 없는 순수 origin이어야 함 | 형식 수정 |
| 9 | `composition.py:2083 build_runtime_live_dependency_probes` | `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`+`SANDBOX_EXECUTION_PROFILES_JSON`(정확한 스키마·정규식·`sha256:`+64hex 포맷) | 가짜지만 스키마상 유효한 JSON 조립 |
| 10 | `composition.py:1110 _embedding_route` | `OPENAI_API_KEY` | 더미 키 |
| 11 | `composition.py:855 build_onboarding_service` | `STOREOS_PHONE_HASH_PEPPER`, 이어서 `STOREOS_SERVICE_DSN` | 더미 값 |
| 12 | `composition.py:877` → `onboarding_mock.py:82,42 MockPaymentGatewayAdapter.__init__` | **막을 방법이 없음** — `payment_gateway=MockPaymentGatewayAdapter()`가 `build_onboarding_service()` 안에서 **무조건** 생성되고, 그 생성자가 `APP_ENV=prod`면 자기 자신을 거부한다(`MockAdapterInProduction`). 레포에 실 `PaymentGatewayPort` 구현체가 **존재하지 않는다**(grep 확인: `class.*PaymentGateway`는 이 Mock 하나뿐). | **채울 수 없음** |

**실측 크래시 원문**:
```
File "src/infrastructure/composition.py", line 877, in build_onboarding_service
    payment_gateway=MockPaymentGatewayAdapter(),
File "src/infrastructure/drivers/onboarding_mock.py", line 82, in __init__
    _refuse_in_prod("MockPaymentGatewayAdapter", env)
File "src/infrastructure/drivers/onboarding_mock.py", line 42, in _refuse_in_prod
    raise MockAdapterInProduction(...)
src.infrastructure.drivers.onboarding_mock.MockAdapterInProduction: MockPaymentGatewayAdapter is a mock adapter and must not run with APP_ENV=prod
```

**결론 1**: 오늘 시점 `main.py`를 그대로 `APP_ENV=prod`로 띄우면, 다른 모든 시크릿·인프라가 완벽히 준비돼 있어도 **API 프로세스 자체가 import 시점에 죽는다.** 원인은 미설정 env가 아니라 **실 결제 게이트웨이 어댑터가 아직 구현되지 않은 것**이다(AGENTS.md가 "B1(벤더 선정, 사람)"으로 표시한 항목). 이것은 매장 등록 화면 하나의 문제가 아니라 **전체 API 기동**을 막는다 — `build_onboarding_service()`가 `create_app()`에서 무조건 호출되기 때문이다.

**추가 실측 — onboarding만 우회하고 계속 진행** (`build_onboarding_service`를 몽키패치로 `None` 반환하게 만듦, 그 외는 전부 실코드):

| # | 실패 지점 | 무엇이 없어서 |
|---|---|---|
| 13 | `composition.py:2178 build_sandbox_tool_executor_from_env` | `SANDBOX_EXECUTION_PROFILES_JSON`의 `image_ref`가 **digest-pinned**(`repo@sha256:...`)이어야 함 — 태그(`:diag`)는 거부(`sandbox/tool_executor.py:49`) |
| 14 | `composition.py:3617 build_tick_runtime` | **`APP_ENV=prod requires the MON-03 Deep Agent runtime`** — 아래 §1.1 |

**결론 2**: onboarding 크래시를 우회해도 그 다음으로 반드시 `/tick`(자율 에이전트 루프) 조립이 막힌다. 이것도 env로 채울 수 없다.

### 1.1 가장 중요한 미배선 발견 — `/tick`은 현재 배선상 prod에서 **항상** 조립 실패한다

`build_tick_runtime()`(`composition.py:3476-3702`)의 조건:
```python
deep_runtime = deep_agent_runtime          # composition.py:3615
if prod and drive is None and deep_runtime is None:
    raise RuntimeError("APP_ENV=prod requires the MON-03 Deep Agent runtime")  # :3617
```
- `drive`는 `driver` 파라미터의 별칭(:3528) — `create_app()`은 `build_tick_runtime()`을 호출할 때 `driver`를 **넘기지 않는다**(`main.py:358-363`, 인자는 `mcp_runtime`·`sandbox_runtime`·`trace_exporter`·`artifact_resolver`뿐).
- `deep_agent_runtime` 파라미터도 `create_app()`이 **넘기지 않는다** — `create_app()` 시그니처(`main.py:226-263`)에 이 이름 자체가 없다.
- 전수 확인: `grep -r "deep_agent_runtime" src/` → **`composition.py`의 함수 시그니처 1곳뿐.** `grep -n "deep_agent" main.py` → 무출력.
- 즉 실제 프로덕션 엔트리포인트를 통하는 한, 이 raise는 **env로 우회할 방법이 없는 무조건 실패**다. 실측(위 #14)으로 재현했다.
- **테스트 스위트도 이 경로를 검증하지 않는다.** `test/unit/api/test_app.py`·`test_app_hardening.py`의 모든 `create_app(...)` 호출은 `readiness_probe=`·`tick_runner=` 등을 **항상 명시적으로 주입**한다 — "아무 인자 없이 `APP_ENV=prod`로 실제 조립되는" 경로를 통과시키는 테스트가 0건이다. `test_app_hardening.py:49`의 사람이 직접 남긴 주석: *"(APP_ENV 분기 마운트가 도입되면 prod 분기를 직접 토글하는 테스트로 강화한다.)"* — 이 정확한 공백을 이미 알고 있었다는 자기 증거다.
- `build_authorized_tick_dispatcher`(:2192-2194)도 별도로 `sandbox_runtime is None`이면 prod에서 "production /tick requires the remote sandbox runtime"을 던진다 — `/tick`은 **(a) 실제 remote sandbox 서비스 (b) MON-03 Deep Agent 런타임 주입** 둘 다 필요한데, (b)를 주입하는 production 호출자가 코드베이스 어디에도 없다.
- `build_automation_event_worker()`(`composition.py:443`)도 같은 패턴: 정의는 있지만 실제 호출자는 `scripts/seed/seed_franchise_demo.py`(시연용 시드 스크립트) **하나뿐**이다. Cloud Scheduler·Cloud Run Job 등 운영 트리거가 이 함수를 부르는 자리는 0건 — "자율 자동화가 승인 요청을 만드는 경로" 자체가 프로덕션에 배선돼 있지 않다.
- `backend-deploy.yml`이 실제로 주입하는 `runtime_env`(§4에서 원문 확인)에도 결제 게이트웨이나 `deep_agent_runtime`에 대응하는 변수가 전혀 없다 — 즉 실제 배포가 이 지점까지 갔다면 **파이프라인 자체도** 이 두 크래시를 피할 방법이 없었다.

### 1.2 나머지 `_is_prod()`/`APP_ENV` 게이트 전수 (정적 확인, `composition.py` 기준)

**A그룹 — 시크릿/설정값 (사람이 값만 넣으면 원칙적으로 풀림)**

| 자리 | 무엇이 없으면 막히나 | 무엇이 못 도나 | 분류 |
|---|---|---|---|
| `:2614 build_tick_auth_secret` | `TICK_SHARED_SECRET`(TICK_AUTH_MODE=shared_secret일 때) | `/tick` 인증 — 단, 실 배포는 `TICK_AUTH_MODE=google_oidc` 사용(§4) | 설정 |
| `:104 build_runtime_artifact_resolver` | `RUNTIME_ARTIFACT_MANIFEST_JSON`+`SERVICE_VERSION` | 전체 앱 | 설정(배포 파이프라인이 빌드마다 생성) |
| `:2015 _tool_receipt_key` | `TOOL_RECEIPT_HMAC_KEY`(32B+) | MCP/sandbox 도구 호출 authorization 전체 | 설정 |
| `:2050 build_tick_outbox_dispatcher` | `TICK_OUTBOX_DISPATCHER=http`+`OUTBOX_DISPATCH_ENDPOINT`+`OUTBOX_DISPATCH_HMAC_KEY` | `/tick` 실행결과 전달(outbox relay) | 설정 |
| `:855/:861 build_onboarding_service` | `STOREOS_PHONE_HASH_PEPPER`, service DSN | 온보딩 서비스(§1.0에서 어차피 뒤에서 mock으로 막힘) | 설정(비가역 — 나중에 켜도 기존 해시 소급 불가) |
| `:183/:190 build_workspace_provisioning_service` | service DSN + `SUPABASE_URL`+`SUPABASE_SERVICE_ROLE_KEY` | 가입 직후 TRIAL 워크스페이스 자동생성 | 설정 |
| `:363/:370 build_invitation_acceptance_service` | 同 위 | 초대 수락 API 전체 | 설정 |
| `:1110 _embedding_route` | `OPENAI_API_KEY`(+ `KP_EMBEDDING_PROVIDER=openai`,`KP_EMBEDDING_MODEL=text-embedding-3-small`,`KP_EMBEDDING_DIM=1536` 리터럴 고정값) | OKF 임베딩 전체, eval/promotion 서비스도 내부에서 경유 | 설정 |
| `:4028 build_model_gateway` | `DEEPSEEK_API_KEY` | 전체 ModelGateway(에이전트 텍스트 추론) | 설정 |
| `:4180 build_okf_adapter` | `KP_APP_DATABASE_URL` | OKF 읽기(RLS reader) | 설정 |
| `:4482 build_okf_ingest_adapter` | `KP_DATABASE_URL` | OKF 인입(특권 어댑터) | 설정 |
| `:4389 build_okf_ingest_run_context` | `OKF_INGEST_TENANT_ENV` | 코퍼스 인입 비용 귀속 | 설정(사람이 테넌트 id 지정) |
| `:4629 resolve_at_rest_key` | `AT_REST_KEY` | 원본 업로드 at-rest 암호화 — 없으면 **인입 워커 자체가 안 뜬다** | 설정(비밀키 발급) |
| `:907 build_map_search_adapter` | `NAVER_CLIENT_ID`+`NAVER_CLIENT_SECRET` | 매장 등록 지도 검색(단, §1.0에서 이미 payment mock에 막힘) | 설정 |
| `:480/:485 build_automation_event_worker` | `RUNTIME_CANARY_SALT_VERSION`+아티팩트 매니페스트 | 자율 자동화 승인요청 생성(단, §1.1 — production 호출자가 애초에 없음) | 설정+미배선 중첩 |
| `:935/:939 build_product_workflow_gateway` | 同 위 | `graph_runs`의 **유일한 production 생산자** — 없으면 `/tick`이 claim할 일이 영원히 0건 | 설정 |
| `:3525 build_tick_runtime` | 실 dispatcher(TICK_OUTBOX_DISPATCHER 체인) | `/tick` | 설정 |
| `:3555/:3569` 同 | (checkpoint retention/HITL expiry는 DSN만 있으면 자동 구성 — 사실상 DATABASE_URL 하나로 해소) | `/tick` | 설정(파생) |

**B그룹 — 실 외부 인프라/서비스가 있어야 채울 수 있는 것 (설정만으로 불가능)**

| 자리 | 무엇이 없으면 막히나 | 무엇이 못 도나 | 분류 |
|---|---|---|---|
| `:1749/:1753/:1777 build_secure_mcp_runtime_from_env` | `MCP_ENABLED=true`+**최소 1개 이상의 실제 리뷰된 MCP 서버**(정확한 input/output JSON-schema·sha256 해시·action_risk_tier 등 완전한 pinned 계약) | MCP 도구 전체 — AGENTS.md가 "MCP는 Phase 5가 소유한다"로 명시한 항목 | **외부 인프라+미구현** |
| `:1795/:2194 build_remote_sandbox_from_env`/`build_authorized_tick_dispatcher` | `SANDBOX_ENABLED=true`+`SANDBOX_CONTROL_ENDPOINT`(실 origin)+`SANDBOX_CONTROL_CREDENTIAL_REF` — **실제로 응답하는 remote sandbox 실행 서비스** | `/tick`의 도구 실행 경로 전체(에이전트가 코드를 실행하는 유일한 방법) | **외부 인프라**(`deploy/gcp/`에 sandbox 서비스 정의 0건) |
| `:2083 build_runtime_live_dependency_probes` | `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`(실제 MCP 서버 응답의 sha256, 실제 sandbox health/exec 경로) | `/readyz`가 검증 못 하면 prod에서 조립 자체가 실패 | 위 두 인프라가 실재해야 진짜 값 채움 가능 |

**C그룹 — 미구현/미배선 (설정을 아무리 채워도 코드가 없어서 막힘, 우회 불가)**

| 자리 | 무엇이 없으면 막히나 | 무엇이 못 도나 | 분류 |
|---|---|---|---|
| `composition.py:877`+`onboarding_mock.py:36-44` | 실 `PaymentGatewayPort` 구현체(현재 Mock뿐) | **API 프로세스 전체 기동**(§1.0 결론1) | 사람 결정 대기(B1 벤더 선정)+미구현 |
| `composition.py:3617` | production에서 `deep_agent_runtime`을 구성해 `create_app()`에 전달하는 코드 | `/tick`(자율 에이전트 실행 루프) 전체 | 미배선(PLAN_45 이후 이 파라미터를 채우는 production 호출자가 생기지 않음) |
| `composition.py:443 build_automation_event_worker` | 이 함수를 주기적으로 호출하는 Cloud Scheduler/Run Job | "자율" 자동화가 승인 요청을 실제로 만드는 경로 | 미배선(시드 스크립트에만 호출자 존재) |

---

## 2. 보안·격리

**test/security 실행 (실측, 재확인 포함)**
```
증거: PYTHONPATH=. .venv/Scripts/python.exe -m pytest test/security --tb=short -rN
결과: 469 passed, 1 warning in 102.19s (0:01:42)
PYTEST_EXIT=0
```
(1차 시도에서 `-q`를 추가로 붙여 `-qq`가 되는 바람에 `N passed` 줄이 사라지는 것을 직접 겪었다 — `--tb=short -rN`으로 재실행해 확정.) `test/security/`는 오늘 기준 80개 파일(`ls test/security/*.py | wc -l`)이고, 경로 기준 수집이라 마커 유무와 무관하게 전부 수집됐다.

⚠️ **주의할 구분**: AGENTS.md가 광고하는 표준 명령은 `pytest -m security`(마커 기준)이고, 2026-08-19 인수인계 문서가 발견한 바로는 `test/security/`의 77개 파일 중 **12개는 `security` 마커가 없어 그 마커-기준 호출에서 한 번도 수집되지 않는다**(전체 `pytest`로는 돌기 때문에 아무도 몰랐다는 기록). 나는 **경로 기준**(`pytest test/security`)으로 돌려 이 12개도 포함해 469개를 통과시켰다 — 마커 갭 자체는 여전히 남아 있고(`test/harness/test_security_skip_guard.py`에 "판정 필요"로 등재돼 수정되지 않음), 어느 파일이 보안 게이트 소속인지는 여전히 열린 범위 판단이다.

**RLS 커버리지 (마이그레이션 정적 분석, 두 독립 방법으로 교차검증)**
- 전체 테이블 수: `src/infrastructure/persistence/migrations/*.sql`(93개 파일)의 `CREATE TABLE` 리터럴을 grep → **164개** 유니크 테이블명. 독립적으로 `test/conftest.py`의 `_DB_TABLES`(테스트 격리 목록 — `test_db_isolation_covers_every_table.py`가 실 스키마와의 완전 일치를 강제하는 살아있는 센서)를 파싱 → **동일하게 164개.** 두 방법이 정확히 일치.
- RLS `ENABLE`+`FORCE` 문 탐색: 처음엔 리터럴 `ALTER TABLE <이름> ENABLE ROW LEVEL SECURITY`만 찾아 44개였다 — 이것은 **과소집계**였다. 나머지는 `DO $$ ... FOREACH <변수> IN ARRAY ARRAY[...] LOOP EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', <변수>) ... END LOOP; END; $$;` 형태의 동적 루프로 걸린다(변수명이 `t`이거나 `table_name`이거나 파일마다 다름 — 변수명 고정 정규식으로는 일부를 놓친다). 변수명 비의존 정규식(`FOREACH\s+\w+\s+IN\s+ARRAY\s+ARRAY\[...]`)으로 재집계:
  ```
  결과: RLS ENABLE(+FORCE) 대상 = 167개 (164개 추적 테이블 전부 + checkpoints/checkpoint_writes/checkpoint_blobs 3개)
  → 164개 추적 테이블 중 RLS 미적용 = 0개
  ```
  마지막 3개(`checkpoints`·`checkpoint_writes`·`checkpoint_blobs`)는 LangGraph 체크포인터가 별도 스크립트(`scripts/db/setup_storeos_checkpointer.py`, `backend-deploy.yml`의 "Initialize LangGraph checkpointer schema and tenant RLS" 스텝)로 만드는 표라 `CREATE TABLE` 목록엔 없지만 같은 마이그레이션의 RLS 루프가 함께 처리한다 — 정합적이다.
- **결론: 추적되는 164개 테이블 전부(100%) + 체크포인터 3개, 총 167개가 `ENABLE ROW LEVEL SECURITY`+`FORCE ROW LEVEL SECURITY` 문을 가진다.** 정책(`CREATE POLICY`) 자체도 리터럴 검색(58개 테이블에서 발견)과 같은 동적 루프 메커니즘(`0002_rls.sql`에서 `tenant_isolation`·`tenant_or_global_read`·`tenant_insert`·`tenant_update`·`tenant_delete` 정책을 같은 테이블 배열에 대해 `EXECUTE format('CREATE POLICY ... ON %I ...', t)`로 생성하는 것을 확인) 둘 다로 부여된다 — 나머지 110개도 이 공용 템플릿으로 정책을 받는 것으로 보이나, 정책의 **의미적 정확성**(각 정책의 USING/WITH CHECK 조건이 실제로 옳은가)까지는 SQL 텍스트 검사로 보증할 수 없다 — 그건 `test/security`의 469건이 행동으로 검증하는 영역이고 그건 GREEN이다.

**테스트 표면(`/api/test/*`) prod 차단**
- 백엔드(FastAPI): 애초에 그런 라우트가 **0개**다. `test/unit/api/test_app_hardening.py::test_no_debug_or_test_routes_mounted`가 `app.routes`를 열거해 `/api/test`·`/system`·`/debug`·`/internal/test` 접두 라우트가 없음을 확인하는 회귀 가드로 상시 GREEN(위 469건에 포함).
- 웹(Next.js BFF): `web/app/api/test/session/route.ts:27`
  ```
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  ```
  `web/app/api/test/seed/route.ts`도 동일 패턴(grep 확인). Next.js가 `next build`/`next start`에서 `NODE_ENV=production`을 자동 설정하므로 실제 프로덕션 빌드에서는 `E2E_MOCK` 값과 무관하게 404다.

**`scripts/dev/run_local_dev_api.py` — 인증 우회 스크립트가 배포 이미지·prod에 못 들어오는지**
- Dockerfile 확인: `deploy/api/Dockerfile`은 `scripts/`를 통째로 복사하지 않고 `bootstrap_storeos_runtime.py`·`contract_runtime_executable_digest.py`·`migrate_storeos.py`·`run_grants_ingest.py`·`setup_storeos_checkpointer.py`·`smoke_model_providers.py` 6개만 파일 단위로 COPY한다 — `run_local_dev_api.py`는 이 목록에 없다.
- 조립 시점 거부: `build_local_dev_identity_resolver`/`build_local_dev_user_scope_resolver`가 `is_prod(env)`면 `LocalDevResolverInProduction`을 던진다.
- 둘 다 `test/unit/test_local_dev_api_guard.py`(17개 테스트)로 고정돼 있고 **실행해 확인**:
  ```
  증거: pytest test/unit/test_local_dev_api_guard.py -v → 17 passed in 0.37s, EXIT=0
  ```

**git에 커밋된 실 시크릿 (오케스트레이터 주장 재확인)**
```
증거: git ls-tree -r origin/main --name-only | grep -i "\.env" →
  .env.bak.20260815
  .env.example
  deploy/gcp/production.env.example
  web/.env.example
```
`.env.bak.20260815`가 오늘(2026-08-27)도 여전히 `origin/main`에 추적 파일로 있다. `docs/operations/HANDOFF_20260819_GCP배포.md`(§1.1)에 따르면 이 파일의 값 채워진 키 144개 중 15개(SUPABASE_SECRET_KEY·SUPABASE_SERVICE_ROLE_KEY·SUPABASE_ANON_KEY·SUPABASE_PUBLISHABLE_KEY·DEEPSEEK_API_KEY·OPENAI_API_KEY·TAVILY_API_KEY·DATABASE_URL·TICK_SHARED_SECRET·DISCORD_WEBHOOK_URL·TOOL_RECEIPT_HMAC_KEY·OUTBOX_DISPATCH_HMAC_KEY·CODEF_ACCESS_TOKEN·TOSSPLACE_ACCESS_TOKEN·STOREOS_APP_DSN)가 현재 `.env`와 해시가 같다(= 지금 쓰는 키). 이것은 **알려진 채로 방치된 결정**이다 — PLAN_49 §0.6.1: "그냥 그대로 진행하고 나중에 어차피 supabase는 폐기할꺼야" → `git rm --cached` 미적용, 폐기는 Supabase 자체를 걷어낼 때 함께. `test/security/test_no_secret_files_tracked.py`가 이 파일을 "알려진 예외"로 등재해 통과시키고 있다(위 469건에 포함) — 즉 **테스트가 초록인 것은 이 노출을 못 봐서가 아니라 알고 봐주기로 한 것**이다.

---

## 3. 관측·운영

**트레이스 싱크(self-host Langfuse)**
- 배선: `build_trace_exporter()`(`composition.py:4733`)가 `OTEL_EXPORTER_OTLP_ENDPOINT` 설정 시 실 OTLP HTTP exporter(`BatchSpanProcessor`+`CountingSpanExporter`)를 구성한다. `_otlp_auth_headers()`가 `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`에서 인증 헤더를 **파생**(엔드포인트가 Langfuse OTLP 경로 `/api/public/otel`을 포함할 때만) — 시크릿 출처를 하나로 유지하려는 설계.
- PII redaction 배선 확인: `prepare_trace_export`(순수 도메인 함수, `src/domain/services/observability.py:505`)가 실제 export 경로 두 곳 모두에서 호출된다 — `src/infrastructure/observability/otel_exporter.py:121`(OTLP 실제 전송 직전)과 `runtime_trace.py:927`(영속 trajectory store 기록 경로). 즉 정의만 있는 게 아니라 **소비되고 있다.**
- ⚠️ **`build_trace_exporter()` 자체는 `_is_prod()`를 검사하지 않는다.** `OTEL_EXPORTER_OTLP_ENDPOINT` 미설정이면 prod에서도 조용히 no-op exporter를 돌려준다(예외 없음) — 즉 이것만 놓고 보면 앱은 안 죽는다. 대신 `build_readiness_probe()`가 prod 조건 블록 안에서 `trace_sink` 의존성 상태를 `/readyz`에 포함시키므로, 트레이스 싱크가 없으면 **앱은 뜨지만 `/readyz`가 `not_ready`(503)를 낸다** — 그리고 `backend-deploy.yml`의 "Deploy a zero-traffic candidate and verify it" 스텝이 정확히 이 `/readyz`를 커팅오버 전에 확인한다.
- **운영 인스턴스 존재 여부**: `deploy/local/langfuse/compose.yaml`(로컬 docker-compose)만 존재. `docs/operations/`·`deploy/`를 grep해도 실제 호스팅된 Langfuse URL은 0건 — PLAN_00 registry의 PLAN_34 행이 스스로 "잔여=Cloud Run/Scheduler/Supabase/**Langfuse 스택**/env/secrets/CI 실제 rollout"이라 적고 있다. **운영 인스턴스는 아직 없다(정적+문서 교차 확인).**

**`/healthz`·`/readyz`**
- `healthz()`(`src/infrastructure/deploy/contracts.py:52`): 조건 없이 `status="ok", 200` — 순수 liveness, 의존성 검사 0건.
- `readyz()`(같은 파일:56): 전달된 `DependencyStatus` 목록 중 하나라도 `healthy=False`면 503/`not_ready`. `build_readiness_probe()`가 prod일 때 이 목록에 채우는 항목: `state_db`·`checkpointer`·`tenant_catalog`·`outbox_dispatcher`·`model_gateway`·`knowledge_plane_reader`·`embedding_gateway`·`runtime_registry`·`trace_sink`·`mcp_runtime`·`sandbox_runtime` — 11개 전부 True여야 `/readyz`가 200이다. 즉 §1 B그룹(MCP·sandbox 실 인프라)이 실제로 살아있지 않으면 앱이 기동은 해도(가정) `/readyz`는 영원히 503이다.

---

## 4. 배포 파이프라인

**`backend-deploy.yml` 구조**
- `on: workflow_dispatch`(수동 트리거 전용, push 자동 트리거 아님 — 과거 실행은 push로 찍혔지만 워크플로 정의 자체는 현재 `workflow_dispatch`만 — grep 확인 `on:\n  workflow_dispatch:`).
- `gate` 잡 = `.github/workflows/backend-tests.yml`을 `uses:`로 재사용(reusable workflow call) — 전체 ruff/mypy/pytest(전체+security+readiness)+`scripts/checks/check_readiness_manifest.py`가 배포 전 게이트.
- `deploy` 잡은 `needs.gate.result == 'success'`일 때만 실행 — GCP Workload Identity Federation 인증, 이미지 빌드+Trivy(HIGH/CRITICAL 취약점 차단)+push, 모델 provider 라이브 스모크, 마이그레이션 Job, 체크포인터 setup Job, runtime bootstrap Job, grants-ingest Job+Scheduler, 롤백 스냅샷 캡처, **zero-traffic candidate 배포 후 `/readyz` 확인**, 트래픽 100% 전환, 레거시 리비전 drain(스키마 v1이면 **비가역** 삭제), 실패 시 자동 롤백(`restore-production-snapshot.sh`).
- 실제 배포 env 확인(`:582` 원문): `TICK_AUTH_MODE=google_oidc`(§1 실측은 shared_secret 경로였음에 유의), `MCP_ENABLED=true`, `SANDBOX_ENABLED=true`, `RUNTIME_CANARY_RECONCILIATION_ENABLED=true` 등 — 이 `runtime_env` 문자열 전체에 결제 게이트웨이나 `deep_agent_runtime` 관련 변수는 **없다**.
- `gate` 스텝의 "Validate immutable production configuration"이 `GCP_RUNTIME_SECRET_MAP`에 정확히 8개(`STOREOS_APP_DSN`·`DEEPSEEK_API_KEY`·`OPENAI_API_KEY`·`KP_APP_DATABASE_URL`·`TOOL_RECEIPT_HMAC_KEY`·`SUPABASE_URL`·`SUPABASE_PUBLISHABLE_KEY`·`SUPABASE_SERVICE_ROLE_KEY`·`LANGFUSE_SECRET_KEY`·`MCP_MANIFEST_JSON`·`STOREOS_SCOPED_CREDENTIALS_JSON`·`SANDBOX_CONTROL_ENDPOINT`·`OUTBOX_DISPATCH_HMAC_KEY`·`BIZINFO_CRTFC_KEY` — 실제로는 13개, 개수 불일치 없이 정확 일치를 요구)의 시크릿 참조가 있는지 검증한다.
- `deploy/gcp/production.env.example`이 사람에게 요구하는 값 중 `SANDBOX_EXECUTION_PROFILES_JSON`·`RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`·`SANDBOX_CONTROL_CREDENTIAL_REF`·`OUTBOX_DISPATCH_ENDPOINT`에는 파일 자체에 **"Existing reviewed production endpoints and policy. Do not use placeholders."** 라는 주석이 붙어 있다 — 배포 파이프라인 스스로도 이 값들이 "이미 존재하는, 리뷰된 운영 엔드포인트"에서 나와야 한다고 명시한다(§1 B그룹과 정합).

**2026-07-13 실패 원인 — 실측 (`gh run view 29256300183 --log-failed`)**
```
증거: gh run list --workflow=backend-deploy.yml → 1건, completed/failure, 2026-07-13T14:03:14Z, 6m4s
      gh run list --workflow=web-deploy.yml → 0건(무출력)
```
`gate / pytest` 잡의 실제 스텝별 결과:
```
uv run ruff check .                              → All checks passed!
uv run mypy src                                  → Success: no issues found in 225 source files
kp-db 기동+age/vector 확장 확인                    → age, vector 정상
uv run pytest                                    → 1486 passed, 8 skipped, 1 warning in 138.02s
uv run pytest -m security                        → 238 passed, 1256 deselected, 1 warning in 18.74s
uv run pytest -m readiness --junitxml=...        → 33 passed, 1461 deselected, 1 warning in 2.28s
uv run python scripts/checks/check_readiness_manifest.py --junit .pytest-readiness.xml →
  READINESS_FRESH_FAIL
  { "failures": ["lab01_calc_accuracy", "lab01_eligibility_exposure"], "missing": [], "ready": false }
##[error]Process completed with exit code 1.
```
**즉 유일한 배포 시도는 코드 결함이 아니라 정확히 2건의 readiness manifest 항목 — `lab01_calc_accuracy`(2026 노무 계산 정확도)와 `lab01_eligibility_exposure`(연차/퇴직금 자격 노출) — 이 독립 노무 전문가의 Ed25519 서명을 요구하는데 그 서명이 없어서 실패했다.** ruff/mypy/전체 pytest(1486)/보안(238)/readiness pytest(33) 전부 GREEN이었다. `deploy` 잡(GCP 롤아웃 전체)은 `gate`가 실패했으므로 **한 번도 시작되지 않았다** — 즉 §1에서 실측한 "MockPaymentGatewayAdapter/deep_agent_runtime 크래시"는 이 실행에서 아직 노출될 기회조차 없었다. 이 두 문제(사람 서명 부재, 앱 조립 실패)는 **서로 다른, 둘 다 살아있는 차단 사유**다.
`docs/release/lab01/` 디렉터리에는 `2026-approval.json.example`(서명 양식)과 `2026-review-package.json`(서명 대상)만 있고 실제 서명된 승인 파일은 없다 — 사람 서명이 여전히 없다는 것과 정합.

**Cloud Run Job 인벤토리**
`backend-deploy.yml`이 실제로 만드는 Cloud Run 대상은 정확히: `store-os-api`(서비스)·`store-os-migrate`·`store-os-checkpointer-setup`·`store-os-runtime-bootstrap`·`store-os-tick`(Scheduler가 매분 호출)·`store-os-grants-ingest`(+Scheduler, 매일 04:30 KST) — 총 5개 Job + 1 서비스 + 2 Scheduler. **OKF 인입/파기 워커용 Cloud Run Job은 없다** — `deploy/gcp/` 전체(`bootstrap-production.sh` 583줄 포함)에 "ingest-worker"·"purge"·해당 워커명 언급이 0건(grep 확인). 워커 이미지 자체(`deploy/local/ingest-worker/Dockerfile` — 디렉터리명은 `local`이지만 실제로는 운영 이미지, 인입/파기 양쪽 엔트리포인트를 담고 있음)를 Artifact Registry로 push하는 워크플로도 없다 — 이미지를 push하는 워크플로는 `backend-deploy.yml`(api)과 `web-deploy.yml`(web) 둘뿐. 이 공백은 `test/unit/deploy/test_backend_deploy_workflow.py`의 `test_okf_workers_have_no_production_job_yet`·`test_worker_image_is_never_pushed_to_a_registry_yet`가 "아직 없다"는 사실 자체를 센서로 등재하고 있다(아래 실행 결과에 포함, GREEN).
```
증거: pytest test/unit/deploy/test_backend_deploy_workflow.py test/security/test_no_secret_files_tracked.py --tb=short -rN
결과: 20 passed in 0.25s, EXIT=0
```
(이 GREEN은 "공백이 없다"가 아니라 "공백이 있다는 사실을 센서가 정확히 등재하고 있다"는 뜻이다 — 등재 테스트이지 해결 테스트가 아니다.)

---

## 5. 실서비스 전 반드시 닫아야 하는 것 — 우선순위 없이 전수 목록

**A. 코드/배선 (미구현·미배선 — 사람 결정 또는 개발 작업 필요, 설정만으로 불가)**
1. 실 `PaymentGatewayPort` 어댑터 구현 — 현재 Mock뿐이고 그 Mock이 `APP_ENV=prod`에서 스스로 생성을 거부해 **API 전체가 기동 불가**(§1.0). 선행 조건: B1 PG 벤더 선정(사람/사업 결정).
2. `/tick`에 `deep_agent_runtime`(MON-03 Deep Agent 런타임)을 실제로 구성해 `create_app()`/`build_tick_runtime()`에 주입하는 production 코드 — 현재 이 파라미터를 채우는 호출자가 레포 전체에 0건(§1.1).
3. `build_automation_event_worker()`를 주기적으로 호출하는 Cloud Scheduler/Run Job — 현재 호출자는 데모 시드 스크립트뿐, "자율 자동화 승인요청 생성" 경로가 production에 배선돼 있지 않다.
4. OKF 인입·파기 워커의 Cloud Run Job 정의 + 이미지 Artifact Registry push 경로(§4) — PLAN_34 A.12 소유, 코드(이미지)는 있으나 배포 정의가 없다.
5. 운영 self-host Langfuse 인스턴스 배포(PLAN_34 A.13) — 메커니즘·로컬 스택은 GREEN, in-region 호스팅 자체가 없다.
6. `pytest -m security` 마커 커버리지 공백(80개 중 다수가 마커 없이 경로로만 걸림, 2026-08-19 시점 12개 미마킹 확인 — 오늘 재확인은 못 함, §6) — 무엇이 보안 게이트 소속인지 범위 판단 필요.

**B. 외부 인프라 (실제로 존재하고 응답해야 하는 서비스 — 지금 레포 어디에도 배포 흔적 없음)**
7. 최소 1개 이상의 실제 리뷰된 MCP 서버(정확한 pinned schema/sha256/action_risk_tier 계약을 갖춘) — 없으면 prod 기동 자체가 거부(`MCP_ENABLED` 필수인데 서버 목록이 비면 파싱 단계에서 거부).
8. 실제 응답하는 remote sandbox 실행 서비스 — 없으면 `SANDBOX_ENABLED` 강제로 인해 prod 기동 자체가 거부되고, `/tick`의 도구 실행 경로 전체가 막힌다.
9. kp-db(PG16+AGE+pgvector) 운영 GCE 배포(PLAN_34 A.12) — OKF 지식 플레인 저장소.

**C. 시크릿/설정 (사람이 값을 채우면 되는 것 — §1 A그룹 전체, 요약)**
10. `TICK_SHARED_SECRET`(또는 google_oidc 모드 전환 확인) · `RUNTIME_ARTIFACT_MANIFEST_JSON`+`SERVICE_VERSION` · `TOOL_RECEIPT_HMAC_KEY` · `TICK_OUTBOX_DISPATCHER`+`OUTBOX_DISPATCH_ENDPOINT`+`OUTBOX_DISPATCH_HMAC_KEY` · `STOREOS_PHONE_HASH_PEPPER` · `STOREOS_SERVICE_DSN` · `SUPABASE_URL`+`SUPABASE_SERVICE_ROLE_KEY`(+PUBLISHABLE/ANON) · `OPENAI_API_KEY` · `DEEPSEEK_API_KEY` · `KP_APP_DATABASE_URL`/`KP_DATABASE_URL` · `OKF_INGEST_TENANT_ENV` · `AT_REST_KEY` · `NAVER_CLIENT_ID`+`SECRET` · `RUNTIME_CANARY_SALT_VERSION` · `MCP_MANIFEST_JSON`(내용 자체는 B-7 선행) · `SANDBOX_CONTROL_ENDPOINT`+`SANDBOX_CONTROL_CREDENTIAL_REF`(B-8 선행) · `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`+`SANDBOX_EXECUTION_PROFILES_JSON`(B-7·B-8 선행, digest-pinned 이미지 필수) · `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`+`OTEL_EXPORTER_OTLP_ENDPOINT`(B-5 선행) · `BIZINFO_CRTFC_KEY`.

**D. 사람 승인/결정 (레포 코드가 대신할 수 없음, 이미 문서에도 명시)**
11. LAB-01 독립 노무 전문가 Ed25519 서명 2건(`lab01_calc_accuracy`·`lab01_eligibility_exposure`) — **유일한 배포 시도가 정확히 이것 때문에 실패**(§4). `docs/release/lab01/`에 서명된 승인 파일 없음(예시 파일만 존재).
12. git 히스토리에 남은 실 시크릿 15개(`.env.bak.20260815`, 오늘도 `origin/main`에 추적 상태) — 팀 결정(PLAN_49 §0.6.1)은 "Supabase 폐기 시점에 함께 처리"이지만, GCP로 전환하며 Supabase service-role 키를 실제로 폐기·재발급하지 않으면 그 결정이 실행되지 않은 채로 새 배포에 이관될 위험.
13. B1 결제(PG) 벤더 선정 — 사업 결정, A-1의 선행조건.
14. 카카오 알림톡 비즈니스 채널·템플릿 사전심사(사람, 리드타임 수일) — `PLAN40_ENABLED_CONNECTOR_FLAGS='none'`으로 이미 꺼져 있어 이것 자체가 배포를 막지는 않지만 "기획된 모든 기능"에는 필요.
15. PIPA 동의 문구 확정(법무) — 개발 결정사항 아님.
16. 세무(MON-01) 법무 확인 — Phase 2 착수 전 필요, 현재 비차단이지만 실서비스에는 필요.
17. PLAN_41 정산(settlement) provider/source contract — Not Started.

**E. 코드 품질 게이트 (이미 GREEN, 참고용 — 실서비스를 막지는 않음)**
18. `test/security` 469 passed / RLS 167/167 / test surface 0건 — 전부 확인됨, §2.

---

## 6. 내가 틀렸을 수 있는 자리

1. **MCP/sandbox 실물 부재는 "레포 안 증거 없음"에 근거한다.** `deploy/gcp/`·`docs/operations/`에 이런 서비스의 흔적이 없다는 것으로 "없다"고 결론 냈지만, GCP 콘솔에 직접 접근하지 못했다(이 환경엔 `gcloud` 인증이 없다). 사람이 콘솔에서 수동으로 만들어 뒀을 가능성은 낮지만(유일한 배포 시도가 그 지점까지 가지도 못했으므로) 완전히 배제하지는 못한다.
2. **RLS 커버리지 수치(167/167)는 정규식 기반 SQL 텍스트 분석이지 실제 살아있는 Postgres 스키마 조회가 아니다.** `test/integration/test_db_isolation_covers_every_table.py`(정확히 이 질문을 실 DB로 답하는 테스트)는 `pg_admin` 픽스처(실 Postgres 연결)가 필요해 이번엔 돌리지 않았다. 두 독립 grep 방법(리터럴 CREATE TABLE 카운트 = `_DB_TABLES` 카운트 = 164)이 일치해 신뢰도는 높지만, 마이그레이션 텍스트에 없는 방식(예: 확장이 만드는 테이블)으로 생성된 테이블이 있다면 놓쳤을 수 있다.
3. **정책(`CREATE POLICY`)의 의미적 정확성은 검증하지 않았다.** RLS가 켜져 있고 정책이 존재한다는 것까지만 SQL 텍스트로 확인했다 — 각 정책의 `USING`/`WITH CHECK` 조건이 실제로 테넌트를 올바르게 격리하는지는 `test/security`의 행동 테스트(469 GREEN)에 위임했다.
4. **부팅 실험은 `TICK_AUTH_MODE=shared_secret` 경로만 실제로 실행했다.** 실제 배포는 `google_oidc`를 쓴다(§4에서 코드로 확인). OIDC 경로 자체의 조립을 별도로 부팅 관통하지는 않았다 — 다만 `build_tick_token_verifier()`는 같은 파일의 인접 함수라 큰 이질성은 없을 것으로 보이나 미확인이다.
5. **`/tick`의 `runner()` 클로저 내부(실제 POST 요청이 와야 도는 코드)는 조립 시점 실험 범위 밖이다.** 이 안에 추가적인 `_is_prod()` 게이트가 있는지는 정적으로 훑었지만 실제 호출로 관통하지는 않았다.
6. **2026-08-19 인수인계 문서의 모든 하위 주장을 재검증하지는 않았다.** 직접 재확인한 것: git 추적 시크릿(§2), RLS(§2), `pytest test/security`(§2), 배포 gap 센서 20건 GREEN(§4), LAB-01 readiness 차단(§4 — 07-13 로그로 직접 재현). 재확인하지 않고 인용만 한 것: "readiness 39개 중 37 통과"라는 정확한 분모(내가 본 07-13 로그는 33 passed였고 8일 뒤 문서는 39라 적어 테스트가 늘었을 가능성 — 둘 다 "LAB-01 2건만 차단"이라는 결론은 같다), "보안 마커 미부착 12개 파일"의 정확한 목록(오늘 재수집하지 않았다).
7. **`build_automation_event_worker`/OKF 워커의 "production 호출자 0건" 결론은 grep 기반이다.** 조립된 경로 문자열이 변수로 흩어져 있으면(이 레포에서 실제로 있었던 패턴 — `assembled-paths-erase-the-caller`) grep이 놓칠 수 있다. 다만 이번엔 함수명 자체를 직접 검색했고 결과가 정확히 시드 스크립트 1건으로 좁혀져 신뢰도가 높다고 판단했다.
8. **`deploy/gcp/bootstrap-production.sh`의 상세 내용(583줄)은 Cloud Run Job 언급 유무만 grep했고 전문을 읽지는 않았다** — WIF·Secret Manager 컨테이너 생성 로직 자체의 정확성은 검증 범위 밖이다.
