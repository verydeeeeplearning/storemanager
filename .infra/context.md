> 현재 운영 환경은 미지정 상태입니다. 이전 환경 폐쇄와 새 배포 조건은 [운영 환경 상태](../docs/operations/GCP_ENVIRONMENT_STATUS.md)를 따릅니다.

# .infra/context.md — 사실 SOT

```yaml
stage: context
mode: brownfield-scan
goal: GCP 기반 DevOps 파이프라인 — 버그/이슈 자동 리포팅 + 자동 대응
scanned_at: 2026-08-07
repo: verydeeeeplearning/storemanager (github, https remote)
```

## 1. 색인

- §2 자산 목록 — 읽은 것 / 못 읽은 것 / 아예 없는 것
- §3 사실 — 워크로드·배포·CI·관측·시크릿 표면 (전 항목 source)
- §4 진단 — "버그 자동 리포팅·자동 대응"을 막는 구체적 코드/인프라 지점 7건
- §5 충돌 — 판정 필요 4건 (문서 vs 코드 3, 사실 vs 사실 1)
- §6 의도 — 문서에만 있고 코드에 없는 것
- §7 원문 발췌 — 판단 근거가 된 구절 전문

## 2. 자산 목록

### 읽은 것
| 자산 | 경로 | 층 |
|---|---|---|
| 공통 지침 | `AGENTS.md`, `CLAUDE.md`, `docs/HARNESS_PROTOCOL.md` | L2 |
| 배포 토폴로지 플랜 | `docs/plans/PLAN_34_production_runtime_deployment.md` (§0~§11, A.1~A.12 헤딩) | L2 |
| 프로덕션 배포 워크플로 | `.github/workflows/backend-deploy.yml` (741줄 전문) | L1 |
| 테스트 게이트 | `.github/workflows/backend-tests.yml` (116줄 전문) | L1 |
| 웹 E2E 게이트 | `.github/workflows/e2e.yml` (76줄 전문) | L1 |
| 알림 워크플로 | `.github/workflows/discord-notify.yml`, `todo-digest.yml` (전문) | L1 |
| 라이브 어댑터 점검 | `.github/workflows/live-adapter-checks.yml` (전문) | L1 |
| GCP 부트스트랩 | `deploy/gcp/bootstrap-production.sh` (함수 목록 + `enable_apis`·`set_github_variables` 본문) | L1 |
| API 진입점 | `src/infrastructure/api/main.py` (330–460 전문, 라우트 인덱스) | L1 |
| 관측 어댑터 | `src/infrastructure/observability/otel_exporter.py` (전문) | L1 |
| 의존성 | `pyproject.toml`, `package.json` | L1 |
| env 표면 | `.env.example` (관측·알림 라인) | L1 |
| 인시던트 신호 | `src/infrastructure/runtime/incident_signals.py` (head 60), `src/domain/services/business_sli.py` (head 40) | L1 |

### 못 읽은 것 (스캔 범위 밖 — 필요 시 후속)
- `backend-deploy.yml`이 호출하는 스크립트 본문: `scripts/db/migrate_storeos.py`, `bootstrap_storeos_runtime.py`, `contract_runtime_executable_digest.py`, `check_readiness_manifest.py`
- `src/infrastructure/composition.py` 전문 (관측 tracer/exporter 배선 지점)
- `src/infrastructure/outbox/worker.py` DLQ 처리 본문
- 실행 중인 GCP 리소스 — **접근 불가**. 이 스캔은 레포 사실만이며 실제 프로젝트에 무엇이 떠 있는지는 확인하지 않았다.

### 아예 없는 것 (→ infra-spec 질문지가 된다)
1. **알림 정책·대시보드·업타임 체크 정의가 레포 어디에도 없다.** `grep -rl "Cloud Monitoring|Error Reporting|alert policy|uptime check" docs/` → `docs/specs/project_description_internal_20260628.md` 1건뿐(서술 언급).
2. **IaC 없음.** Terraform/OpenTofu/Pulumi 파일 0개. GCP 리소스는 `bootstrap-production.sh`(명령형 bash) + `gcloud` 인라인 호출(`backend-deploy.yml`)로만 만들어진다.
3. **`web`(Next.js) 배포 경로 부재 ✅ 해소됨 (2026-09-03 재확인).** 스캔 시점(2026-08-07)에는 `deploy/api/Dockerfile` 하나뿐이었으나, 이후 `deploy/web/Dockerfile` 과 `.github/workflows/web-deploy.yml` 이 생겼다. Dockerfile 은 지금 4개다(api·web·ingest-worker·kp-db). `test/unit/deploy/test_infra_spec_freshness.py` 가 이 사실을 실물과 대조한다.
4. **GitHub Issue 자동 생성 경로 없음.** `gh issue`/`issues:` API 호출 0건.
5. **런타임 장애 알림 경로 없음.** Discord webhook은 *배포 결과*(`backend-deploy.yml:719-741`)와 *PR/push*(`discord-notify.yml`)와 *TODO digest*만 보낸다.
6. **로그 구조화(JSON) 설정 없음.** `logging.basicConfig`/`Formatter` 호출 0건 (`main.py`, `composition.py`).
7. **staging 환경 없음.** GitHub environment는 `production`(`backend-deploy.yml:24`)과 `live-adapter-checks`(`live-adapter-checks.yml:13`) 2개.

## 3. 사실

### 3.1 워크로드 · 진입점
| 항목 | 값 | source |
|---|---|---|
| 백엔드 런타임 | Python 3.12, FastAPI + uvicorn | `pyproject.toml:6,12-13` |
| 백엔드 진입점 | `src/infrastructure/api/main.py:create_app` (FastAPI factory) | `main.py:203` |
| liveness | `GET /healthz` — 프로세스 생존만, 인증 없음 | `main.py:418-422` |
| readiness | `GET /readyz` — 인증 필요(401), 의존성 probe, drain 시 503 | `main.py:424-434` |
| 자율 루프 구동 | `POST /tick` — OIDC/shared-secret 인증, drain 시 503, `tick_runner()` 실행 | `main.py:436-454` |
| 제품 라우터 | 18개 `include_router` (agent_runs·automation·control_plane·customer_cases·dashboard·deep_agent_jobs·eval_promotion·incidents 등) | `main.py:622-724` |
| 웹 | Next.js (`web/`), pnpm 10.29.2, Node 22 | `package.json:5,26`, `web/next.config.ts` |
| 모바일 | Expo (`mobile/`) — typecheck만 CI에 있음 | `package.json:"typecheck"` |

### 3.2 데이터 의존성
| 의존 | 클라이언트 | source |
|---|---|---|
| 운영 Postgres (Supabase, 서울) | `psycopg[binary]>=3.2` | `pyproject.toml:14` |
| LangGraph 체크포인터 | `langgraph-checkpoint-postgres>=3.1` (session-mode 직결 5432) | `pyproject.toml:24`, `PLAN_34:138` |
| 지식 플레인 DB | self-host PG16+AGE+pgvector, 별도 DB (`KP_APP_DATABASE_URL`) | `PLAN_34:60`, `backend-deploy.yml:248` |
| 큐 | **DB-as-queue** — `run queue` 테이블 + `FOR UPDATE SKIP LOCKED`. 브로커 없음 | `PLAN_34:54,124-126` |
| outbox / DLQ | Postgres outbox + DLQ 컬럼, `/tick` 내 1패스 relay | `PLAN_34:126,141-143`, `src/infrastructure/outbox/worker.py` |
| LLM | NVIDIA ChatNVIDIA(`z-ai/glm-5.2`) 텍스트, OpenAI 임베딩/비전 | `pyproject.toml:16-17`, `backend-deploy.yml:342` |

### 3.3 배포 파이프라인 (실제로 도는 것)
| 항목 | 값 | source |
|---|---|---|
| 트리거 | **`workflow_dispatch` 전용 — 수동 실행만** | `backend-deploy.yml:3-4` |
| 동시성 | `store-os-production-backend`, `cancel-in-progress: false` | `backend-deploy.yml:6-8` |
| 인증 | keyless WIF (`id-token: write` + `google-github-actions/auth@v2`) | `backend-deploy.yml:10-12,276-281` |
| 환경 | GitHub environment `production` (보호 환경), 타임아웃 240분 | `backend-deploy.yml:23-24` |
| 게이트 | `backend-tests.yml` 재사용 호출 → 성공해야 deploy | `backend-deploy.yml:15-21` |
| 이미지 | `docker build -f deploy/api/Dockerfile`, 태그=`GITHUB_SHA`, digest로 고정 배포 | `backend-deploy.yml:291-322` |
| 취약점 게이트 | Trivy `HIGH,CRITICAL` → `exit-code: 1` | `backend-deploy.yml:303-310` |
| 사전 검증 | 모델 provider smoke(Cloud Run Job, 일회성 생성 후 trap 삭제) | `backend-deploy.yml:324-346` |
| 마이그레이션 | Cloud Run Job 3종: `migrate` → `checkpointer-setup` → `runtime-bootstrap` (전용 migration SA) | `backend-deploy.yml:348-401` |
| 롤백 스냅샷 | 배포 전 service/IAM/scheduler 상태 JSON+SHA256SUMS 캡처 → artifact 업로드(7일) | `backend-deploy.yml:403-527` |
| 롤아웃 | zero-traffic candidate + tag → `/readyz` 검증 → 100% cutover → `/tick` 스모크 | `backend-deploy.yml:529-618` |
| 되돌리기 경계 | digest-less 리비전 삭제 후 **forward-only**(스키마 v1 자동 롤백 비활성) | `backend-deploy.yml:625-717` |
| 자동 롤백 | 실패/취소 시 `deploy/gcp/restore-production-snapshot.sh` (단, drain irreversible 이후는 불가) | `backend-deploy.yml:703-717` |
| Scheduler | `* * * * *` (1분), Asia/Seoul, OIDC, 재시도 3회, backoff 10s~5m | `backend-deploy.yml:578-584` |
| Cloud Run 스펙 | min=0 max=20, concurrency 20, cpu 2 / mem 2Gi, timeout 900s, VPC egress `private-ranges-only` | `backend-deploy.yml:542-547` |
| 배포 후 알림 | Discord webhook 1건 (gate/deploy 결과 + sha + run URL) | `backend-deploy.yml:719-741` |

### 3.4 CI 게이트 (PR)
| 워크플로 | 게이트 내용 | source |
|---|---|---|
| `backend-tests` | uv lock check → ruff check → ruff format --check → mypy src → pytest(+cov) → `pytest -m security` → `pytest -m readiness` → readiness manifest 체크. 실 PG16 서비스 + kp-db(AGE/pgvector) 컨테이너 기동, `STOREOS_REQUIRE_PG=1`로 skip을 실패로 승격 | `backend-tests.yml:29-116` |
| `e2e` | typecheck(web+mobile) → vitest → next build → Playwright(chromium, `E2E_MOCK=1`) → 실패 시 trace artifact 업로드(7일) | `e2e.yml:16-76` |
| `live-adapter-checks` | 매일 20:17 UTC cron + 수동. 실 NVIDIA/OpenAI/LangSmith/Supabase/KP 시크릿으로 라이브 스모크 | `live-adapter-checks.yml:3-53` |
| `discord-notify` | PR opened/reopened/ready/closed + main push → Discord (webhook 없으면 graceful skip) | `discord-notify.yml:10-53` |
| `todo-digest` | `docs/회의록/TODO.md` push → Discord embed | `todo-digest.yml:9-31` |

### 3.5 관측 표면 (현재)
| 항목 | 값 | source |
|---|---|---|
| 액세스 로그 | `_log.info("access method=%s path=%s status=%s dur_ms=%d")` — **평문 포맷 문자열**, 헤더/바디 미로깅 | `main.py:349-361` |
| 미처리 예외 | `_log.exception(...)` 후 sanitized 500 `{"detail":"internal_error"}` | `main.py:363-369` |
| 도메인 에러 | 타입→상태코드 매핑(403/409/422/429), `_log.warning`. 미매핑은 `_log.exception`+500 | `main.py:374-402` |
| 로거 | `logging.getLogger("storeos.api")`, **basicConfig/Formatter 설정 없음** | `main.py:150` |
| LangSmith | `LANGSMITH_TRACING=true`, project `retired-project` (배포 env로 주입) | `backend-deploy.yml:537`, `.env.example:50-53` |
| OTel | `OtelTraceExporter` — tracer 미주입 시 no-op. `OTEL_EXPORTER_OTLP_ENDPOINT` **미설정이 기본** | `otel_exporter.py:19-69`, `.env.example:161` |
| trace redaction | `prepare_trace_export`가 fail-closed redaction 경계 | `otel_exporter.py:50-54` |
| drain flush | SIGTERM 시 `force_flush`/`shutdown` | `otel_exporter.py:30-39`, `main.py:181-201` |
| 카나리 | `RUNTIME_CANARY_RECONCILIATION_ENABLED=true`, `INITIAL_PERCENT=5`, salt=SHA — 런타임 아티팩트 카나리(모델/프롬프트), **트래픽 카나리 아님** | `backend-deploy.yml:537`, `src/infrastructure/evaluation/*` |

### 3.6 활성화된 GCP API (부트스트랩이 켜는 것 전부)
`artifactregistry`, `cloudscheduler`, `cloudresourcemanager`, `compute`, `iam`, `iamcredentials`, `run`, `secretmanager`, `serviceusage`, `sts` — **`monitoring`·`clouderrorreporting`·`pubsub`·`cloudtrace`·`cloudbuild` 없음.**
source: `deploy/gcp/bootstrap-production.sh:257-271`

### 3.7 시크릿 · 아이덴티티
| 항목 | 값 | source |
|---|---|---|
| 서비스 계정 4종 | deploy / api-runtime / migration / scheduler (역할 분리) | `bootstrap-production.sh:473-484` |
| 런타임 시크릿 | 13개 정확 일치 강제(추가·누락 시 배포 실패): `STOREOS_APP_DSN`, `NVIDIA_API_KEY`, `OPENAI_API_KEY`, `KP_APP_DATABASE_URL`, `TOOL_RECEIPT_HMAC_KEY`, `SUPABASE_*`×3, `LANGSMITH_API_KEY`, `MCP_MANIFEST_JSON`, `STOREOS_SCOPED_CREDENTIALS_JSON`, `SANDBOX_CONTROL_ENDPOINT`, `OUTBOX_DISPATCH_HMAC_KEY` | `backend-deploy.yml:247-262` |
| 시크릿 주입 | Cloud Run `--set-secrets`(버전 고정 `name:version`), 이미지 bake 금지 | `backend-deploy.yml:548`, `PLAN_34:136` |
| GitHub 변수 | `bootstrap-production.sh`가 `gh variable set --env production`으로 29개 주입 | `bootstrap-production.sh:495-531` |

### 3.8 제품 측 인시던트 기계 (있음 — 단, DevOps용 아님)
| 항목 | 값 | source |
|---|---|---|
| 인시던트 신호 워커 | `PostgresIncidentSignalWorker` — durable state에서 신호 재구성, 멱등 project, HTTP 입력 telemetry 신뢰 안 함 | `incident_signals.py:1-6,32-50` |
| 비즈니스 SLI | `BusinessSliKind` 20+종 (`DEAD_LETTER`, `POLICY_DRIFT`, `MODEL_DRIFT`, `COST_DRIFT`, `RUNTIME_DRIFT`, `PROJECTION_LAG` 등) 결정론 평가 | `business_sli.py:16-42` |
| 범위 | **테넌트 RLS 범위의 *매장* 인시던트(PLAN_40 F09 / PLAN_43)** — 소프트웨어 장애가 아니다 | `incident_signals.py:1-6` |

## 4. 진단 — "자동 리포팅·자동 대응"을 막는 지점

```
D1 · src/infrastructure/api/main.py:150,354,366 · 평문 로그(basicConfig/JSON formatter 없음)
   → Cloud Logging에 textPayload·severity=DEFAULT로 들어간다. Error Reporting은
     구조화된 stack_trace 또는 severity>=ERROR + reportLocation을 요구하므로
     예외가 그룹화되지 않는다. "자동 리포팅"의 1차 신호원이 통째로 비어 있다.
   → 필요: 구조화 로깅(JSON, severity, trace 상관) 또는 Error Reporting 클라이언트

D2 · deploy/gcp/bootstrap-production.sh:257-271 · monitoring/errorreporting/pubsub API 미활성
   → 알림 정책·업타임 체크·로그 기반 지표를 만들 API 자체가 꺼져 있다.
   → 필요: API 활성화 + 알림 채널(Notification Channel) 리소스

D3 · src/infrastructure/api/main.py:451-453 · /tick 실패가 500 응답에만 담긴다
   → Scheduler가 3회 재시도 후 조용히 포기한다(backend-deploy.yml:583).
     /tick이 자율 루프의 유일한 구동원(PLAN_34:52,121)이므로 이 실패는
     "에이전트가 아무것도 안 하는 상태"인데 알림 경로가 없다.
   → 필요: Scheduler job 실패 → 알림 정책, 또는 tick 에러의 구조화 방출

D4 · .github/workflows/backend-deploy.yml:719-741 · 알림이 "배포 결과" 1회성
   → notify job은 gate/deploy 결과만 보낸다. 배포 후 프로덕션에서 발생하는
     오류·지연·DLQ 적재는 어떤 채널로도 나가지 않는다.
   → 필요: 런타임 신호 → 알림 파이프라인(배포 파이프라인과 분리)

D5 · IaC 0개 (Terraform/Pulumi 없음), GCP 리소스 = 명령형 bash + 인라인 gcloud
   → 알림 정책·대시보드·로그 싱크를 추가하면 그 정의가 어디에도 버전 관리되지 않는다.
     `bootstrap-production.sh`는 1회성 부트스트랩이라 drift 감지가 없다.
   → 필요: 관측/알림 리소스를 선언적으로 둘 위치 결정 (Terraform 도입 vs bash 확장)

D6 · deploy/api/Dockerfile 단일 · web(Next.js) 배포 경로 없음
   → PLAN_34:29는 web도 Cloud Run이라고 하지만 빌드/배포 산출물이 없다.
     사용자가 실제로 만나는 표면(대시보드)의 오류는 파이프라인 밖에 있다.
   → 필요: web 범위 포함 여부 판정(§5 C1)

D7 · 없음: 이슈 트래커 배선 · GitHub Issues 자동 생성 0건
   → "자동 리포팅"의 목적지가 정의돼 있지 않다. Discord webhook은 append-only 채널이라
     중복 제거·상태 전이(open→triaged→fixed)·담당자 배정을 담지 못한다.
   → 필요: 리포트 목적지(Issue vs Discord vs 자체 테이블) 결정 — spec 최우선 질문
```

## 5. 충돌 — 판정 필요

| # | 유형 | 내용 | 기본 판정 |
|---|---|---|---|
| C1 | ~~문서 있음 / 코드 없음~~ | `PLAN_34:25,29,116`는 `web`(Next.js)도 Cloud Run 컨테이너라고 명시 | **✅ 해소됨 (2026-09-03)** — `deploy/web/Dockerfile` + `web-deploy.yml` 이 실재한다. 문서와 코드가 정합한다 |
| C2 | 값이 다름 | `PLAN_34:58` D34-7 "prod 배포 = **자동**(gate 통과 시 main→prod)" vs `backend-deploy.yml:3-4` `on: workflow_dispatch` **수동 전용** | **사실 채택**(현재 수동) + "자동 대응"이 자동 배포까지 포함하는지 요구사항으로 승격 |
| C3 | 값이 다름 | `PLAN_34:56` D34-5 리전 = "서울(**ap-northeast-2**)" (AWS 표기) vs `backend-deploy.yml:27` 기본값 `asia-northeast3` (GCP 서울) | **사실 채택**(`asia-northeast3`). 문서 표기 오류로 기록, 판정 불필요 |
| C4 | 문서 있음 / 코드 없음 | `PLAN_34:55` D34-4 "Discord = 빌드/배포/**장애** 알림" vs 실제 장애 알림 경로 0건(§4 D4) | **미구현 예정** — 이번 스펙의 핵심 대상 |

## 6. 의도 (문서에만 — 코드에 아직 없음)

- `PLAN_34:234` blue/green·canary **트래픽** 자동화 → "무중단이 *비즈니스* 요구가 될 때" 도입 (현재는 아티팩트 카나리만)
- `PLAN_34:238` "미룬 항목은 silent cap이 아니라 트리거를 명시한다. 트리거 도달을 `pytest -m readiness`/**관측 지표**로 감지" → 관측 지표 기반 트리거 감지가 전제돼 있으나 지표 파이프라인 미배선
- `PLAN_34:57` D34-6 "환경 = prod 단일 + PR preview" → PR preview 환경도 미배선
- `AGENTS.md` "Hermes Agent는 내부 팀 운영(production 분리)이라 두 하네스의 대상이 아니다" → 내부 운영 에이전트 개념이 존재하지만 이 레포에 코드 없음
- `PLAN_37` 문의하기(사용자 피드백 표면) → 사용자발 이슈 리포팅의 잠재 입력원

## 7. 원문 발췌

> **PLAN_34 §0.3 D34-4** — "**Discord = notify-only** — 빌드/배포/장애 알림 + HITL 딥링크만. 승인 표면 아님 | §0.1·§3.7·Phase 5"

> **PLAN_34 §0.3 D34-7** — "**prod 배포 = 자동(gate 통과 시 main→prod)** — 창업자 선택. 게이트 + `/readyz` smoke + graceful drain이 리스크 완충"

> **PLAN_34 §1** — "**내구성은 데이터층(Supabase Postgres)에, 컴퓨트층(컨테이너)은 stateless·교체가능하게.**"

> **PLAN_34 §8 주석** — "미룬 항목은 silent cap이 아니라 **트리거를 명시**한다. 트리거 도달을 `pytest -m readiness`/관측 지표로 감지."

> **PLAN_34 §3.4** — "`GET /healthz` (liveness): 프로세스 생존만. 의존성 검사 금지(의존성 죽었다고 컨테이너 재시작하면 thundering)."

> **`main.py:351`** — "method/path/status/duration만 — Authorization 등 헤더·바디는 절대 로깅하지 않는다."

> **`main.py:365`** — "내부 traceback/메시지는 절대 응답에 노출하지 않고 server-side로만 로깅(safe 500)."

> **`main.py:371-373`** — "라우터별 translate가 놓친 DomainError의 앱 수준 안전망(진단 #17) — 예: cross-tenant 시도가 403 대신 sanitized 500으로 기록되어 **모니터링 의미론이 왜곡**되는 것을 막는다."

> **`incident_signals.py:1-6`** — "Trusted F09 signal reconstruction from durable Store OS state. The worker never accepts telemetry fields from an HTTP caller."

> **`AGENTS.md` 작업 원칙** — "권한·격리·룰엔진은 프롬프트가 아니라 **코드/테스트로 강제**한다(SPEC §5.1). 시크릿은 env로만 다룬다."
