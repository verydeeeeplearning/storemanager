# Agent Runtime Production Rollout

현재 운영 환경 상태는 [GCP 운영 환경 상태](GCP_ENVIRONMENT_STATUS.md)를 먼저 확인합니다. 이전 고객 환경은 폐쇄했고 새 운영 프로젝트는 아직 지정하지 않았습니다.

이 문서는 M0.1–M6 agent runtime을 `main`에서 production으로 올리는 실행 절차다. 배포는 자동 main
push가 아니라 명시적 `workflow_dispatch`로만 시작한다. workflow는
코드 품질 게이트, immutable image, migration, LangGraph checkpointer RLS, insert-only runtime
baseline, zero-traffic readiness, 100% 전환, Scheduler OIDC smoke를 수행한다. executable-digest
contract 이전 실패는 자동 rollback하고, contract 경계 이후는 아래 forward-only 절차를 따른다.

## 1. 코드가 자동으로 수행하는 범위

1. `backend-tests.yml`의 lint, type, 전체 pytest, security, readiness를 통과한다.
2. digest-pinned action과 Wolfi/Python 3.12 runtime Dockerfile로 image를 빌드하고, unfixed 예외 없이 HIGH/CRITICAL 취약점을 차단한다.
3. 전용 migration identity로 additive migration과 app role을 적용한다.
4. LangGraph checkpointer schema 및 tenant RLS를 설정한다.
5. 보호된 exact mapping에서 누락된 최초 `known_good=100` route만 삽입한다.
6. candidate를 traffic 0으로 띄우고 `/readyz`를 확인한 뒤 100% 전환한다. candidate 검증 실패 시
   기존 service의 배포 전 traffic 비율·tag를 정확히 복원하고 최초 service면 삭제한다.
7. Cloud Scheduler가 Google OIDC custom audience로 `/tick`을 호출하도록 구성한다.
8. active `/readyz`와 `/tick` smoke가 실패하면 배포 전 Cloud Run traffic 비율·tag와 Scheduler mutable
   설정·ENABLED/PAUSED 상태를 정확히 복원한다. 최초 배포였다면 새 Cloud Run service와 Scheduler job을 삭제한다.

## 2. 사람이 제공해야 하는 최소 외부 입력

다음 값은 코드가 추론하거나 임의 생성하면 안 되는 실제 계정·사업자 데이터다.

- 승인된 새 프로젝트에 자원과 IAM을 생성할 수 있는 GCP 사용자 인증과 결제 연결
- `verydeeeeplearning/storemanager` production environment variable을 설정할 수 있는 GitHub CLI 인증
- 실제 private network와 중복되지 않는 Direct VPC subnet CIDR
- 실제 Supabase project, owner user UUID, tenant/store/membership, tenant policy
- production DSN과 provider/API credentials의 신규 Secret Manager version
- 검토된 MCP server URL/schema/credential ref와 원격 sandbox control-plane endpoint/profile
- tenant별 최초 artifact 선택인 `RUNTIME_BASELINE_ROUTES_JSON`
- DeepSeek production endpoint에 사용할 새 API key와 해당 endpoint의 이용 조건/용량
  (⚠️ 2026-08-19 정정 — 이 줄은 `NVIDIA`라 적고 있었다. PLAN_44가 텍스트 모델을 DeepSeek로
  옮겼고 `nvidia_provider.py`도 `langchain-nvidia` 의존도 레포에 없다. 같은 문서 §3의
  env 블록은 2026-08-17에 고쳐졌는데 이 산문 두 줄이 남아 있었다)
- 2026 공식자료 rules package의 요율·공휴일·계산 분기와 연차/퇴직금 자격·점주 노출에 대한 독립
  노무 전문가 검토, exact-target Ed25519 서명, trusted public-key keyring

채팅이나 git에 노출된 키는 사용하지 않는다. 반드시 폐기 후 새 값을 Secret Manager에 넣는다.

2026-07-13부터 VPC, Artifact Registry, service account, WIF, Secret Manager container, IAM 및 GitHub
environment variable 설정은 `deploy/gcp/bootstrap-production.sh`가 멱등적으로 수행한다. 또한 fresh
readiness manifest는 `lab01_calc_accuracy`와
`lab01_eligibility_exposure`만 차단하고 있다. 위 외부 입력과 독립 검수 없이는 workflow를 억지로
GREEN 처리하지 않는다.

### 2.1 GCP/GitHub 멱등 bootstrap

Cloud Shell에서 이 저장소를 clone한 뒤 non-secret config만 작성한다.

```bash
# 승인된 새 프로젝트 ID를 환경 변수 GCP_PROJECT_ID로 먼저 지정합니다.
cp deploy/gcp/production.env.example deploy/gcp/production.env
# production.env에 검토된 endpoint, sandbox policy, artifact/tenant route만 입력
bash deploy/gcp/bootstrap-production.sh deploy/gcp/production.env --preflight-only
bash deploy/gcp/bootstrap-production.sh deploy/gcp/production.env --infrastructure-only
# Secret Manager UI에서 16개 container에 실제 값을 각각 새 version으로 입력
bash deploy/gcp/bootstrap-production.sh deploy/gcp/production.env
```

스크립트는 필수 API, custom VPC/subnet, immutable Docker repository, deploy/API/migration/scheduler
service account, `main` + GitHub `production` environment에 고정된 OIDC provider, 최소 IAM을 생성한다.
또한 모든 secret container를 서울 단일 user-managed replica로 생성하고 API identity와 migration
identity에 필요한 secret만 개별 accessor로 연결한다. deploy identity는 secret 값을 읽지 못한다.

Cloud Run은 Secret Manager의 별도 regional-secret API를 [지원하지 않으므로](https://docs.cloud.google.com/run/docs/configuring/services/secrets#limitations),
Cloud Run과 호환되는 global resource에 `user-managed` 서울 단일 replica를 사용한다. 이는 secret
데이터를 서울에만 복제하면서 Cloud Run `--set-secrets` 통합을 유지한다. `--infrastructure-only`는
빈 container만 만들며 값이나 version을 받거나 저장하지 않는다. 노출된 키(§2 마지막 문단)를 폐기한 뒤
새 값을 포함한 모든 값을 Secret Manager UI에서 version으로 입력한다. 마지막 bootstrap은 값을
읽지 않고 최신 enabled version의 **숫자만** 조회해 GitHub 변수를 불변 version에 pin한다. workflow는
`:latest`, 누락·여분 binding, app DSN 불일치와 artifact/tenant route 불일치를 거부한다.

## 3. GitHub `production` environment 변수

bootstrap script가 GitHub environment `production`을 만들고 아래 variables를 `gh variable set --env`로 동기화한다.
실제 secret 값은 GitHub variable에 넣지 않고 Secret Manager 참조만 둔다.

| Variable | 의미 |
|---|---|
| `GCP_PROJECT_ID`, `GCP_REGION` | 운영 project와 region |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | GitHub OIDC WIF provider resource name |
| `GCP_DEPLOY_SERVICE_ACCOUNT` | deploy orchestrator SA |
| `GCP_API_RUNTIME_SERVICE_ACCOUNT` | Cloud Run API SA |
| `GCP_MIGRATION_SERVICE_ACCOUNT` | migration/checkpointer/bootstrap SA |
| `GCP_SCHEDULER_SERVICE_ACCOUNT` | `/tick` invoker SA |
| `GCP_ARTIFACT_REPOSITORY` | Artifact Registry repository |
| `GCP_VPC_NETWORK`, `GCP_VPC_SUBNET` | API 및 DB 작업용 Direct VPC network/subnet |
| `GCP_API_SERVICE` | Cloud Run service name |
| `GCP_MIGRATION_JOB` | migration job name |
| `GCP_CHECKPOINTER_SETUP_JOB` | checkpointer setup job name |
| `GCP_RUNTIME_BOOTSTRAP_JOB` | insert-only runtime bootstrap job name |
| `GCP_TICK_JOB` | Scheduler job name |
| `GCP_TICK_AUDIENCE` | exact HTTPS custom audience |
| `GCP_MIGRATION_SECRET_REF` | admin/migration DSN secret version ref |
| `GCP_APP_DSN_SECRET_REF` | app-role DSN secret version ref |
| `GCP_LAB_REVIEW_KEYS_SECRET_REF` | trusted Ed25519 reviewer public-key keyring의 숫자 version ref |
| `GCP_RUNTIME_SECRET_MAP` | Cloud Run `ENV=secret:version` bindings |
| `OUTBOX_DISPATCH_ENDPOINT` | private HTTPS relay origin |
| `SANDBOX_CONTROL_CREDENTIAL_REF` | server-owned sandbox credential ref |
| `SANDBOX_ALLOWED_NETWORK_HOSTS_JSON` | reviewed hostname array |
| `SANDBOX_ALLOWED_SECRET_REFS_JSON` | reviewed credential-ref array |
| `SANDBOX_EXECUTION_PROFILES_JSON` | pinned image/network/limit profile object |
| `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON` | pinned MCP/sandbox/outbox live-probe evidence contract |
| `RUNTIME_ARTIFACTS_JSON` | exact artifact bundle array, 최대 32건/30 KiB |
| `RUNTIME_BASELINE_ROUTES_JSON` | 모든 tenant × 5 capability exact mapping |

`GCP_RUNTIME_SECRET_MAP`은 최소 다음 env binding을 포함해야 한다.

> 🔒 **이 목록을 손으로 옮겨 쓰지 마라.** `bootstrap-production.sh`가
> `RUNTIME_SECRET_KEYS`(`:25-39`)로 자동 생성하는 것이 정본이고, 워크플로가 요구하는 집합은
> `backend-deploy.yml:269-276`의 `required=(...)` 배열이다. **셋 중 이 문서만 낡을 수 있다** —
> 실제로 2026-08-17 진단에서 낡아 있었다(아래).
>
> ⚠️ **2026-08-17 정정** — 이 블록은 `NVIDIA_API_KEY`·`LANGSMITH_API_KEY`를 싣고 있었다.
> PLAN_44가 텍스트 모델을 **DeepSeek**로 옮기고(`ChatDeepSeek`), 2026-08-15에 트레이스 싱크가
> **self-host Langfuse**로 단일화되면서 두 이름은 코드에서 사라졌는데 이 런북만 남았다.
> 옛 이름으로 map을 채우면 `secret_refs` 집합이 `required`와 어긋나 **"Validate immutable
> production configuration" 스텝에서 즉시 실패한다**(개수 비교 + 존재 검사, `:271-283`).
> 코드(`bootstrap-production.sh`)는 처음부터 정확했다 — 낡은 것은 이 문서 하나였다.

> 🔒 **PLAN_66 OBS-01 현재 계약** — Langfuse OSS 프로젝트 `LANGFUSE_SECRET_KEY`는 실제
> OTLP 인증에 사용되므로 `GCP_RUNTIME_SECRET_MAP`으로 Secret Manager에서 API·worker에
> 주입한다. `LANGFUSE_PUBLIC_KEY`는 비밀이 아니므로 GitHub environment variable로 공급한다.
> 서버 내부 세션/암호화 비밀 및 Enterprise license와 혼용하지 않는다.
>
> 🗃️ 아래는 2026-09-04의 미배포 상태 정정 기록이다. 현재 배선은 위 계약과 목록을 따른다.
> ⚠️ **2026-09-04 정정** — `LANGFUSE_SECRET_KEY` 를 이 목록에서 뺐다. Terraform 은 09-03 에
> 그것을 마운트에서 빼고 시크릿 항목도 없앴는데(앱이 읽는 경로가 없고, 빈 시크릿을 마운트하면
> 컨테이너가 뜨지 않는다) 부트스트랩·워크플로·이 런북은 여전히 18개를 말하고 있었다. 워크플로가
> 개수를 비교하므로 배포가 첫 검증에서 죽었을 것이다. Langfuse 를 세우는 날 네 곳을 함께 되살린다.
> 그리고 `PAYMENT_GATEWAY_API_KEY`(토스페이먼츠 시크릿 키, B1 결정 2026-09-04)를 더했다 —
> 벤더명 `toss` 는 시크릿이 아니라 워크플로 runtime env 가 준다.

```text
STOREOS_APP_DSN,STOREOS_WORKSPACE_PROVISIONING_DSN,DEEPSEEK_API_KEY,OPENAI_API_KEY,
KP_APP_DATABASE_URL,TOOL_RECEIPT_HMAC_KEY,
SUPABASE_URL,SUPABASE_PUBLISHABLE_KEY,SUPABASE_SERVICE_ROLE_KEY,
LANGFUSE_SECRET_KEY,
MCP_MANIFEST_JSON,STOREOS_SCOPED_CREDENTIALS_JSON,
SANDBOX_CONTROL_ENDPOINT,OUTBOX_DISPATCH_HMAC_KEY,BIZINFO_CRTFC_KEY,
AT_REST_KEY,STOREOS_PHONE_HASH_PEPPER,
NAVER_CLIENT_ID,NAVER_CLIENT_SECRET,
PAYMENT_GATEWAY_API_KEY
```

`KP_DATABASE_URL`은 이 map에 넣지 않는다. `kp-database-url` secret은 migration/ingestion
identity만 읽을 수 있고, public API/tick은 RLS가 강제되는 `KP_APP_DATABASE_URL`만 받는다.
bootstrap 재실행은 writer secret에 남은 API accessor도 제거한다.

전체 16개 container는 runtime 13개와 privileged 3개(`storeos-migration-dsn`, `kp-database-url`,
`lab01-trusted-reviewer-keys`)다. `LAB01_TRUSTED_REVIEWER_KEYS_JSON`은 migration job에만
`GCP_LAB_REVIEW_KEYS_SECRET_REF`로 주입된다. API/tick은 LAB reviewer keyring과 KP writer DSN을 받지 않는다.

`MCP_MANIFEST_JSON` binding은 위 map에서 정확히 한 번 추출한다. runtime bootstrap job에는
`STOREOS_MIGRATION_DSN`과 이 manifest secret만 주입하며 다른 runtime credential은 migration service account에
노출하지 않는다. bootstrap은 manifest의 exact schema, capability allowlist, exposed tool 충돌,
tenant policy 도구 존재성, artifact의 `tool_registry_version == manifest.version`을 모두 확인한 뒤에만
초기 route를 insert한다.

`RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`은 secret이 아닌 exact contract다. MCP probe는 reviewed manifest의
`side_effects=none` tool을 실제 authenticated discovery/invoke하고 trusted projection digest를 비교한다.
sandbox probe는 network/credential이 없는 `readiness` 전용 profile로 health와 짧은 no-side-effect execution
evidence를 모두 확인한다. outbox probe는 기존 relay HMAC key로 signed health request/response를 검증한다.
셋 중 하나라도 누락·timeout·schema/evidence 불일치면 candidate `/readyz`가 503으로 traffic 전환을 차단한다.
non-production은 외부 live probe를 요구하거나 호출하지 않는다.

## 4. 최초 business/runtime bootstrap

`scripts/db/bootstrap_storeos_runtime.py`는 business identity를 만들지 않는다. 첫 배포 전에 실제 onboarding
결과로 `tenants`, `stores`, `tenant_memberships`, `tenant_policies`가 존재해야 한다. 각 tenant policy는
양수 model budget/quota, `z-ai/glm-5.2`, canonical tool allowlist를 포함해야 한다.

`RUNTIME_ARTIFACTS_JSON`에는 deployment가 실행할 모든 exact bundle을 넣는다. 각 artifact는
`artifact_ref`, `capability`, `graph_version`, `prompt_version`, `agent_version`, `model_name`,
`tool_registry_version`, `model_policy_version`, `policy_version`, `okf_commit_sha`,
`ruleset_version`만 가진다. `RUNTIME_BASELINE_ROUTES_JSON`은 다음 exact 형태다.

현재 image에 실제로 컴파일된 구현은 `graph-v1`, `prompt-v1`, `agent-v1`이다. 동일 capability의
여러 artifact는 이 non-model bundle을 공유해야 하며 model만 canary할 수 있다. prompt/graph/agent
변경은 새 구현과 새 image를 배포한 뒤 그 image가 지원하는 version으로 manifest를 갱신한다.

```json
[
  {
    "tenant_id": "00000000-0000-0000-0000-000000000000",
    "capability": "mon03",
    "artifact_ref": "mon03-release-ref"
  }
]
```

실제 값으로 tenant마다 `mon03`, `exe01`, `peo01`, `peo02`, `lab01`을 모두 제공한다. bootstrap은
route가 전혀 없는 tenant/capability에만 삽입하며 기존 route drift·candidate 자동 승급·부분 mapping을
거부한다. 이후 변경은 authenticated eval/promotion API와 canary 증거 경로만 사용한다.

## 5. 배포 및 확인

`backend-deploy.yml`에는 push trigger가 없다. protected `production` environment의 외부 입력과 LAB-01
서명 검증이 준비된 뒤 운영자가 아래처럼 `main`을 명시해 시작한다.

```powershell
gh workflow run backend-deploy.yml --ref main
gh run list --workflow backend-deploy.yml --limit 5
gh run watch <run-id> --exit-status
```

배포 성공 조건은 workflow의 `gate`와 `deploy`가 모두 success이고, candidate 및 active smoke가 각각
`.status == "ready"`, `/tick`이 `.status == "ok"`을 반환하는 것이다. Discord는 알림만 수행하며
승인·배포 권한이 없다.

운영 후에는 LangSmith/OTLP에서 tenant 원문 없이 run/step/guardrail/model/tool/canary trace가
수집되는지, Scheduler가 exact OIDC service account/audience로 1분 주기 실행되는지, outbox와 sandbox
서명이 검증되는지 확인한다.

## 6. 실패 처리

- migration/checkpointer/bootstrap 실패: candidate를 만들지 않으며 transaction drift 원인을 수정한다.
- candidate 생성 전에 Cloud Run export·IAM·traffic/tag와 Scheduler 설정/상태를 SHA256 검증 가능한
  `production-rollback-<run_id>-<attempt>` artifact로 7일 보존한다. artifact 업로드가 실패하면 production
  mutation을 시작하지 않는다.
- candidate readiness/active smoke 실패 또는 일반 workflow 취소: `always()` finalizer가 배포 전 Cloud Run
  service 설정·custom audience·IAM·traffic/tag 전체와 Scheduler description, schedule, time zone,
  HTTP target/OIDC, retry/deadline 및 ENABLED/PAUSED 상태를 복원하고 실패한 candidate revision을 삭제한다.
  최초 배포였다면 새 service와 Scheduler job을 삭제한다.
- rollback 일부라도 실패하면 exit 70으로 종료하고 성공으로 보고하지 않는다.
- GitHub의 force-cancel, runner 소실, GitHub/GCP control-plane 장애는 in-process finalizer 실행을 보장하지
  않는다. 이 경우 보존 artifact를 내려받아 같은 production WIF identity로
  `SNAPSHOT_DIR=<artifact-directory> bash deploy/gcp/restore-production-snapshot.sh`를 실행하고 검증 결과가
  GREEN일 때만 재배포한다.
- runtime artifact 불일치: manifest나 route를 임의 수정하지 말고 새 image/artifact bundle로 재배포한다.
- 노출된 API key: 즉시 revoke/rotate하고 workflow를 다시 실행한다.

## 7. Executable digest expand/contract

- 일반 migration job은 `0048_runtime_executable_digest.sql`의 **expand**만 적용한다. 이 구간에는 기존 schema-v1 revision과 새 schema-v2 revision이 함께 쓸 수 있다.
- 새 revision의 active smoke가 끝나고 100% traffic 전환과 tag 제거가 확인된 뒤, workflow는 manifest에 digest가 없는 이전 revision만 삭제해 old writer를 drain한다.
- 그 다음 별도 `contract_runtime_executable_digest.py` job이 짧은 writer lock 안에서 모든 digest guard를 원자적으로 설치한다. 기존 v1 run/job은 성공 경로로 재개하지 않고 `version_unavailable`로만 종료된다.
- DB migration과 contract는 **forward-only**다. digest-less revision 삭제 전 실패만 snapshot으로 자동 복구한다. 삭제 후 실패에는 schema-v1 rollback을 시도하지 않으며, 활성 v2 revision을 유지한 채 원인을 수정하고 contract job을 재실행한다. 이후 app rollback도 executable-digest 호환 image를 새 revision으로 재배포하는 방식으로 한다.
