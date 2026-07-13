# Agent Runtime Production Rollout

이 문서는 M0.1–M6 agent runtime을 `main`에서 production으로 올리는 실행 절차다. 배포 workflow는
코드 품질 게이트, immutable image, migration, LangGraph checkpointer RLS, insert-only runtime
baseline, zero-traffic readiness, 100% 전환, Scheduler OIDC smoke, 실패 시 rollback을 자동 수행한다.

## 1. 코드가 자동으로 수행하는 범위

1. `backend-tests.yml`의 lint, type, 전체 pytest, security, readiness를 통과한다.
2. digest-pinned action과 Dockerfile로 image를 빌드하고 HIGH/CRITICAL 취약점을 차단한다.
3. 전용 migration identity로 additive migration과 app role을 적용한다.
4. LangGraph checkpointer schema 및 tenant RLS를 설정한다.
5. 보호된 exact mapping에서 누락된 최초 `known_good=100` route만 삽입한다.
6. candidate를 traffic 0으로 띄우고 `/readyz`를 확인한 뒤 100% 전환한다.
7. Cloud Scheduler가 Google OIDC custom audience로 `/tick`을 호출하도록 구성한다.
8. active `/readyz`와 `/tick` smoke가 실패하면 직전 revision으로 rollback한다.

## 2. 사람이 제공해야 하는 최소 외부 입력

다음 값은 코드가 추론하거나 임의 생성하면 안 되는 실제 계정·사업자 데이터다.

- billing이 연결된 GCP project와 서울 region(`asia-northeast3`)
- GitHub OIDC를 신뢰하는 Workload Identity Provider 및 deploy/runtime/migration/scheduler service account
- 실제 Supabase project, owner user UUID, tenant/store/membership, tenant policy
- production DSN과 provider/API credentials를 담은 Secret Manager secret
- 검토된 MCP server URL/schema/credential ref와 원격 sandbox control-plane endpoint/profile
- tenant별 최초 artifact 선택인 `RUNTIME_BASELINE_ROUTES_JSON`
- NVIDIA production endpoint에 사용할 새 API key와 해당 endpoint의 이용 조건/용량
- 2026 실 노무 요율·공휴일·계산 분기 정확도와 연차/퇴직금 자격·점주 노출에 대한 독립 노무 전문가 승인

채팅이나 git에 노출된 키는 사용하지 않는다. 반드시 폐기 후 새 값을 Secret Manager에 넣는다.

2026-07-13 preflight에서 GitHub 저장소에는 protected `production` environment와 필수 variables가
없었고, 로컬에는 `gcloud`/GCP credential이 없었다. 이는 코드로 안전하게 추론할 수 없는 실제 운영
계정 입력이다. 또한 fresh readiness manifest는 `lab01_calc_accuracy`와
`lab01_eligibility_exposure`만 차단하고 있다. 위 외부 입력과 독립 검수 없이는 workflow를 억지로
GREEN 처리하지 않는다.

## 3. GitHub `production` environment 변수

Repository Settings에서 protected environment `production`을 만들고 아래 variables를 설정한다.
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
| `GCP_API_SERVICE` | Cloud Run service name |
| `GCP_MIGRATION_JOB` | migration job name |
| `GCP_CHECKPOINTER_SETUP_JOB` | checkpointer setup job name |
| `GCP_RUNTIME_BOOTSTRAP_JOB` | insert-only runtime bootstrap job name |
| `GCP_TICK_JOB` | Scheduler job name |
| `GCP_TICK_AUDIENCE` | exact HTTPS custom audience |
| `GCP_MIGRATION_SECRET_REF` | admin/migration DSN secret version ref |
| `GCP_APP_DSN_SECRET_REF` | app-role DSN secret version ref |
| `GCP_RUNTIME_SECRET_MAP` | Cloud Run `ENV=secret:version` bindings |
| `OUTBOX_DISPATCH_ENDPOINT` | private HTTPS relay origin |
| `SANDBOX_CONTROL_CREDENTIAL_REF` | server-owned sandbox credential ref |
| `SANDBOX_ALLOWED_NETWORK_HOSTS_JSON` | reviewed hostname array |
| `SANDBOX_ALLOWED_SECRET_REFS_JSON` | reviewed credential-ref array |
| `SANDBOX_EXECUTION_PROFILES_JSON` | pinned image/network/limit profile object |
| `RUNTIME_ARTIFACTS_JSON` | exact artifact bundle array, 최대 32건/30 KiB |
| `RUNTIME_BASELINE_ROUTES_JSON` | 모든 tenant × 5 capability exact mapping |

`GCP_RUNTIME_SECRET_MAP`은 최소 다음 env binding을 포함해야 한다.

```text
STOREOS_APP_DSN,STOREOS_ADMIN_DSN,NVIDIA_API_KEY,OPENAI_API_KEY,
KP_DATABASE_URL,KP_APP_DATABASE_URL,TOOL_RECEIPT_HMAC_KEY,
SUPABASE_URL,SUPABASE_PUBLISHABLE_KEY,SUPABASE_SERVICE_ROLE_KEY,
LANGSMITH_API_KEY,MCP_MANIFEST_JSON,STOREOS_SCOPED_CREDENTIALS_JSON,
SANDBOX_CONTROL_ENDPOINT,OUTBOX_DISPATCH_HMAC_KEY
```

`MCP_MANIFEST_JSON` binding은 위 map에서 정확히 한 번 추출한다. runtime bootstrap job에는
admin DSN과 이 manifest secret만 주입하며 다른 runtime credential은 migration service account에
노출하지 않는다. bootstrap은 manifest의 exact schema, capability allowlist, exposed tool 충돌,
tenant policy 도구 존재성, artifact의 `tool_registry_version == manifest.version`을 모두 확인한 뒤에만
초기 route를 insert한다.

## 4. 최초 business/runtime bootstrap

`scripts/bootstrap_storeos_runtime.py`는 business identity를 만들지 않는다. 첫 배포 전에 실제 onboarding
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
- candidate readiness 실패: traffic 0 상태로 종료한다.
- active smoke 실패: workflow가 직전 revision 100%로 되돌린다.
- runtime artifact 불일치: manifest나 route를 임의 수정하지 말고 새 image/artifact bundle로 재배포한다.
- 노출된 API key: 즉시 revoke/rotate하고 workflow를 다시 실행한다.
