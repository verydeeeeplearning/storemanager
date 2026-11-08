#!/usr/bin/env bash
set -euo pipefail

readonly PROJECT_ID="${GCP_PROJECT_ID:?GCP_PROJECT_ID must name an approved deployment project}"
readonly REGION="asia-northeast3"
readonly GITHUB_REPOSITORY="verydeeeeplearning/storemanager"
readonly GITHUB_ENVIRONMENT="production"
readonly VPC_NETWORK="${GCP_VPC_NETWORK:-mypaiso-prod}"
readonly VPC_SUBNET="${GCP_VPC_SUBNET:-mypaiso-prod-run}"
readonly ARTIFACT_REPOSITORY="store-os"
readonly API_SERVICE="store-os-api"
readonly WORKER_SERVICE="store-os-worker"
readonly MIGRATION_JOB="store-os-migrate"
readonly CHECKPOINTER_SETUP_JOB="store-os-checkpointer-setup"
readonly RUNTIME_BOOTSTRAP_JOB="store-os-runtime-bootstrap"
readonly TICK_JOB="store-os-tick"
readonly TICK_AUDIENCE="https://store-os.internal/tick"
readonly WIF_POOL="github-actions"
readonly WIF_PROVIDER="storemanager-main"

readonly DEPLOY_SA_ID="store-os-deploy"
readonly API_SA_ID="store-os-api-runtime"
readonly MIGRATION_SA_ID="store-os-migration"
readonly SCHEDULER_SA_ID="store-os-scheduler"

# 🔴 두 배열은 **같은 첨자**로 이어진다. 한쪽에만 끼워 넣으면 그 뒤가 한 칸씩 밀린다.
#    Terraform 의 `runtime_secret_by_env` 가 같은 지도의 정본이고, 네 출처의 합의는
#    `test_runtime_secret_parity.py` 가 고정한다.
# 🔒 Langfuse OSS 프로젝트 secret key는 실제 OTLP Basic 인증에 쓰이는 런타임 시크릿이다.
#    public key는 비밀이 아니므로 GitHub variable로 공급하고, 이 secret key만 Secret
#    Manager에서 API·worker에 주입한다. 서버 내부 암호화/세션 비밀과도 분리한다(OBS-01).
# ✅ PAYMENT_GATEWAY_API_KEY — 토스페이먼츠 시크릿 키 (B1 결정 2026-09-04). 맨 뒤에 더한다.
readonly -a RUNTIME_SECRET_KEYS=(
  STOREOS_APP_DSN
  STOREOS_WORKSPACE_PROVISIONING_DSN
  DEEPSEEK_API_KEY
  OPENAI_API_KEY
  KP_APP_DATABASE_URL
  TOOL_RECEIPT_HMAC_KEY
  SUPABASE_URL
  SUPABASE_PUBLISHABLE_KEY
  SUPABASE_SERVICE_ROLE_KEY
  LANGFUSE_SECRET_KEY
  MCP_MANIFEST_JSON
  STOREOS_SCOPED_CREDENTIALS_JSON
  SANDBOX_CONTROL_ENDPOINT
  OUTBOX_DISPATCH_HMAC_KEY
  BIZINFO_CRTFC_KEY
  AT_REST_KEY
  STOREOS_PHONE_HASH_PEPPER
  NAVER_CLIENT_ID
  NAVER_CLIENT_SECRET
  PAYMENT_GATEWAY_API_KEY
)
readonly -a RUNTIME_SECRET_IDS=(
  storeos-app-dsn
  storeos-workspace-provisioning-dsn
  deepseek-api-key
  openai-api-key
  kp-app-database-url
  tool-receipt-hmac-key
  supabase-url
  supabase-publishable-key
  supabase-service-role-key
  langfuse-secret-key
  mcp-manifest-json
  storeos-scoped-credentials-json
  sandbox-control-endpoint
  outbox-dispatch-hmac-key
  bizinfo-crtfc-key
  at-rest-key
  storeos-phone-hash-pepper
  naver-client-id
  naver-client-secret
  payment-gateway-api-key
)
# 🔒 첨자가 아니라 **이름**으로 가리킨다. 예전에는 `RUNTIME_SECRET_IDS[0]`·`[9]` 로
#    migration SA 에 열어 줬는데, 위 배열에서 항목 하나를 빼자 `[9]` 가 다른 시크릿을
#    가리켰다 — 첨자는 배열이 바뀌면 조용히 틀린다.
readonly APP_DSN_SECRET_ID="storeos-app-dsn"
readonly WORKSPACE_DSN_SECRET_ID="storeos-workspace-provisioning-dsn"
readonly MCP_MANIFEST_SECRET_ID="mcp-manifest-json"
readonly MIGRATION_SECRET_ID="storeos-migration-dsn"
readonly KP_WRITER_SECRET_ID="kp-database-url"
readonly LAB_REVIEW_KEYS_SECRET_ID="lab01-trusted-reviewer-keys"
#: 기업마당 인증키 — 공고 인입 Job 전용 (PLAN_54 C9 Phase 7).
readonly BIZINFO_SECRET_ID="bizinfo-crtfc-key"

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "$1 is required"
}

require_value() {
  local name="$1"
  [[ -n "${!name:-}" ]] || die "$name is required in the config file"
}

reject_secret_values() {
  local config_file="$1"
  local forbidden
  forbidden="$(IFS='|'; printf '%s' "${RUNTIME_SECRET_KEYS[*]}|KP_DATABASE_URL|STOREOS_MIGRATION_DSN|STOREOS_ADMIN_DSN|LAB01_TRUSTED_REVIEWER_KEYS_JSON|DISCORD_WEBHOOK_URL")"
  if grep -Eq "^[[:space:]]*(${forbidden})[[:space:]]*=" "$config_file"; then
    die "config files must never contain secret keys or values"
  fi
  if grep -Eqi 'nvapi-[A-Za-z0-9_-]+' "$config_file"; then
    die "an DeepSeek credential was found in the config file"
  fi
}

load_config() {
  local config_file="$1" line name wrapped value
  local seen_names='|'
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" == *=* ]] || die "invalid config line: expected NAME='value'"
    name="${line%%=*}"
    wrapped="${line#*=}"
    [[ "$name" =~ ^[A-Z][A-Z0-9_]*$ && "$wrapped" == \'*\' ]] ||
      die "invalid config line: expected NAME='value'"
    value="${wrapped:1:${#wrapped}-2}"
    [[ "$value" != *\'* ]] || die "$name contains an unsupported apostrophe"
    case "$name" in
      VPC_SUBNET_CIDR | OUTBOX_DISPATCH_ENDPOINT | \
        SANDBOX_CONTROL_CREDENTIAL_REF | SANDBOX_ALLOWED_NETWORK_HOSTS_JSON | \
        SANDBOX_ALLOWED_SECRET_REFS_JSON | SANDBOX_EXECUTION_PROFILES_JSON | \
        RUNTIME_LIVE_DEPENDENCY_PROBES_JSON | \
        PLAN40_ENABLED_FEATURE_FLAGS | \
        RUNTIME_ARTIFACTS_JSON | RUNTIME_BASELINE_ROUTES_JSON) ;;
      *) die "$name is not an allowed non-secret bootstrap setting" ;;
    esac
    [[ "$seen_names" != *"|$name|"* ]] || die "$name is duplicated in the config file"
    seen_names+="$name|"
    printf -v "$name" '%s' "$value"
  done <"$config_file"
}

validate_config() {
  local name value
  for name in VPC_SUBNET_CIDR OUTBOX_DISPATCH_ENDPOINT \
    SANDBOX_CONTROL_CREDENTIAL_REF SANDBOX_ALLOWED_NETWORK_HOSTS_JSON \
    SANDBOX_ALLOWED_SECRET_REFS_JSON SANDBOX_EXECUTION_PROFILES_JSON \
    RUNTIME_LIVE_DEPENDENCY_PROBES_JSON \
    PLAN40_ENABLED_FEATURE_FLAGS \
    RUNTIME_ARTIFACTS_JSON RUNTIME_BASELINE_ROUTES_JSON; do
    require_value "$name"
  done

  # Shape only. The reviewed vocabulary lives in feature_flags.py and the deploy
  # workflow renders from it, so restating the flag names here would create a second
  # list that drifts the next time a flag is added. An unknown name fails hard in
  # the deploy's first step, before any production mutation.
  [[ "$PLAN40_ENABLED_FEATURE_FLAGS" =~ ^(none|[A-Z][A-Z0-9_]*(,[A-Z][A-Z0-9_]*)*)$ ]] ||
    die "PLAN40_ENABLED_FEATURE_FLAGS must be 'none' or a comma-separated list of flag names"

  python3 - "$VPC_SUBNET_CIDR" <<'PY'
import ipaddress
import sys

network = ipaddress.ip_network(sys.argv[1], strict=True)
if network.version != 4 or not network.is_private or network.prefixlen > 26:
    raise SystemExit("VPC_SUBNET_CIDR must be a canonical private IPv4 /26 or larger")
PY

  [[ "$OUTBOX_DISPATCH_ENDPOINT" =~ ^https://[^[:space:]\|]+$ ]] ||
    die "OUTBOX_DISPATCH_ENDPOINT must be an existing HTTPS endpoint"
  [[ "$OUTBOX_DISPATCH_ENDPOINT" != *"://"*"@"* &&
     "$OUTBOX_DISPATCH_ENDPOINT" != *"?"* &&
     "$OUTBOX_DISPATCH_ENDPOINT" != *"#"* ]] ||
    die "OUTBOX_DISPATCH_ENDPOINT must not contain credentials, a query, or a fragment"
  [[ "$SANDBOX_CONTROL_CREDENTIAL_REF" =~ ^cred://[A-Za-z0-9._/-]+$ ]] ||
    die "SANDBOX_CONTROL_CREDENTIAL_REF must be a reviewed cred:// reference"

  for name in SANDBOX_ALLOWED_NETWORK_HOSTS_JSON SANDBOX_ALLOWED_SECRET_REFS_JSON; do
    value="${!name}"
    [[ "$value" != *$'\n'* && "$value" != *'|'* ]] ||
      die "$name must be single-line JSON without pipe characters"
    jq -e 'type == "array" and all(.[]; type == "string" and length > 0)' \
      <<<"$value" >/dev/null || die "$name must be a JSON array of non-empty strings"
  done

  [[ "$SANDBOX_EXECUTION_PROFILES_JSON" != *$'\n'* &&
     "$SANDBOX_EXECUTION_PROFILES_JSON" != *'|'* ]] ||
    die "SANDBOX_EXECUTION_PROFILES_JSON must be single-line JSON without pipe characters"
  jq -e 'type == "object" and length > 0' \
    <<<"$SANDBOX_EXECUTION_PROFILES_JSON" >/dev/null ||
    die "SANDBOX_EXECUTION_PROFILES_JSON must be a non-empty JSON object"

  [[ "$RUNTIME_LIVE_DEPENDENCY_PROBES_JSON" != *$'\n'* &&
     "$RUNTIME_LIVE_DEPENDENCY_PROBES_JSON" != *'|'* ]] ||
    die "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON must be single-line JSON without pipe characters"
  jq -e --argjson profiles "$SANDBOX_EXECUTION_PROFILES_JSON" '
    type == "object" and
    (keys | sort) == (["schema_version","tenant_id","timeout_ms","mcp","sandbox","outbox"] | sort) and
    .schema_version == 1 and
    (.timeout_ms as $timeout |
      (.tenant_id | type == "string" and test("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")) and
      ($timeout | type == "number" and floor == . and . >= 100 and . <= 5000) and
      (.mcp | type == "object" and
        (keys | sort) == (["server_name","tool_name","arguments","expected_projection_sha256"] | sort) and
        (.server_name | type == "string" and test("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")) and
        (.tool_name | type == "string" and test("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")) and
        (.arguments | type == "object") and
        (.expected_projection_sha256 | type == "string" and test("^sha256:[0-9a-f]{64}$"))) and
      (.sandbox as $sandbox |
        ($sandbox | type == "object" and
          (keys | sort) == (["health_path","execution_path","profile","health_evidence_ref","execution_evidence_ref"] | sort) and
          (.health_path | type == "string" and test("^/[A-Za-z0-9._~!$&()*+,;=:@/-]{1,255}$")) and
          (.execution_path | type == "string" and test("^/[A-Za-z0-9._~!$&()*+,;=:@/-]{1,255}$")) and
          .health_path != .execution_path and
          (.profile | type == "string" and test("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")) and
          (.health_evidence_ref | type == "string" and test("^[A-Za-z][A-Za-z0-9_.-]{0,63}:.{1,255}$")) and
          (.execution_evidence_ref | type == "string" and test("^[A-Za-z][A-Za-z0-9_.-]{0,63}:.{1,255}$"))) and
        ($profiles[$sandbox.profile] | type == "object" and
          .allowed_capabilities == ["readiness"] and
          .network_allowlist == [] and .credential_refs == [] and
          (.limits.timeout_ms | type == "number" and floor == . and . <= $timeout))) and
      (.outbox | type == "object" and
        (keys | sort) == (["path","evidence_ref"] | sort) and
        (.path | type == "string" and test("^/[A-Za-z0-9._~!$&()*+,;=:@/-]{1,255}$")) and
        (.evidence_ref | type == "string" and test("^[A-Za-z][A-Za-z0-9_.-]{0,63}:.{1,255}$"))))
  ' <<<"$RUNTIME_LIVE_DEPENDENCY_PROBES_JSON" >/dev/null ||
    die "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON does not match the exact production schema"

  [[ "$RUNTIME_ARTIFACTS_JSON" != *$'\n'* && "$RUNTIME_ARTIFACTS_JSON" != *'|'* ]] ||
    die "RUNTIME_ARTIFACTS_JSON must be single-line JSON without pipe characters"
  jq -e '
    type == "array" and length >= 1 and length <= 32 and
    all(.[];
      type == "object" and
      (keys | sort) == ([
        "agent_version", "artifact_ref", "capability", "graph_version",
        "model_name", "model_policy_version", "okf_commit_sha",
        "policy_version", "prompt_version", "ruleset_version",
        "tool_registry_version"
      ] | sort) and
      (.capability | IN("mon03", "exe01", "peo01", "peo02", "lab01")) and
      (.graph_version | IN("g1", "graph-v1")) and
      (.prompt_version | IN("p1", "prompt-v1")) and
      (.agent_version | IN("a1", "agent-v1")) and
      all(.[]; type == "string" and length >= 1 and length <= 200 and
        . == (sub("^\\s+"; "") | sub("\\s+$"; ""))))
  ' <<<"$RUNTIME_ARTIFACTS_JSON" >/dev/null ||
    die "RUNTIME_ARTIFACTS_JSON does not match the exact production schema"

  [[ "$RUNTIME_BASELINE_ROUTES_JSON" != *$'\n'* &&
     "$RUNTIME_BASELINE_ROUTES_JSON" != *'|'* ]] ||
    die "RUNTIME_BASELINE_ROUTES_JSON must be single-line JSON without pipe characters"
  jq -e '
    type == "array" and length >= 5 and length <= 500 and
    all(.[];
      type == "object" and
      (keys | sort) == (["artifact_ref", "capability", "tenant_id"] | sort) and
      (.tenant_id | test("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")) and
      (.capability | IN("mon03", "exe01", "peo01", "peo02", "lab01")) and
      (.artifact_ref | type == "string" and length >= 1 and length <= 200)) and
    (group_by([.tenant_id, .capability]) | all(.[]; length == 1)) and
    (group_by(.tenant_id) | all(.[];
      length == 5 and
      ([.[].capability] | sort) == (["exe01", "lab01", "mon03", "peo01", "peo02"] | sort)))
  ' <<<"$RUNTIME_BASELINE_ROUTES_JSON" >/dev/null ||
    die "RUNTIME_BASELINE_ROUTES_JSON must cover every required capability once per tenant"

  jq -en --argjson artifacts "$RUNTIME_ARTIFACTS_JSON" \
    --argjson routes "$RUNTIME_BASELINE_ROUTES_JSON" '
      all($routes[] as $route;
        any($artifacts[];
          .artifact_ref == $route.artifact_ref and .capability == $route.capability))
    ' >/dev/null || die "every runtime route must reference a matching artifact"
}

preflight() {
  local active_account billing repo
  for name in gcloud gh jq python3; do
    require_command "$name"
  done
  validate_config

  active_account="$(gcloud auth list --filter=status:ACTIVE --format='value(account)' | head -n 1)"
  [[ -n "$active_account" ]] || die "authenticate gcloud before running the bootstrap"
  gcloud projects describe "$PROJECT_ID" >/dev/null
  billing="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)')"
  [[ "$billing" == "True" || "$billing" == "true" ]] ||
    die "billing must be enabled for $PROJECT_ID"

  gh auth status --hostname github.com >/dev/null
  repo="$(gh repo view "$GITHUB_REPOSITORY" --json nameWithOwner --jq .nameWithOwner)"
  [[ "$repo" == "$GITHUB_REPOSITORY" ]] || die "GitHub repository access check failed"
}

enable_apis() {
  gcloud services enable --project "$PROJECT_ID" \
    artifactregistry.googleapis.com \
    cloudscheduler.googleapis.com \
    cloudresourcemanager.googleapis.com \
    compute.googleapis.com \
    iam.googleapis.com \
    iamcredentials.googleapis.com \
    run.googleapis.com \
    secretmanager.googleapis.com \
    serviceusage.googleapis.com \
    sts.googleapis.com \
    --quiet
}

ensure_service_account() {
  local account_id="$1" display_name="$2"
  local email="${account_id}@${PROJECT_ID}.iam.gserviceaccount.com"
  if ! gcloud iam service-accounts describe "$email" --project "$PROJECT_ID" >/dev/null 2>&1; then
    gcloud iam service-accounts create "$account_id" --project "$PROJECT_ID" \
      --display-name "$display_name"
  fi
}

add_project_role() {
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member "$1" --role "$2" --condition=None --quiet >/dev/null
}

ensure_network() {
  local network_mode subnet_network subnet_range project_number run_service_agent
  if gcloud compute networks describe "$VPC_NETWORK" --project "$PROJECT_ID" >/dev/null 2>&1; then
    network_mode="$(gcloud compute networks describe "$VPC_NETWORK" --project "$PROJECT_ID" --format='value(subnetMode)')"
    [[ "$network_mode" == "CUSTOM" ]] || die "$VPC_NETWORK exists but is not a custom VPC"
  else
    gcloud compute networks create "$VPC_NETWORK" --project "$PROJECT_ID" \
      --subnet-mode=custom --bgp-routing-mode=regional
  fi

  if gcloud compute networks subnets describe "$VPC_SUBNET" --project "$PROJECT_ID" \
    --region "$REGION" >/dev/null 2>&1; then
    subnet_network="$(gcloud compute networks subnets describe "$VPC_SUBNET" \
      --project "$PROJECT_ID" --region "$REGION" --format='value(network.basename())')"
    subnet_range="$(gcloud compute networks subnets describe "$VPC_SUBNET" \
      --project "$PROJECT_ID" --region "$REGION" --format='value(ipCidrRange)')"
    [[ "$subnet_network" == "$VPC_NETWORK" && "$subnet_range" == "$VPC_SUBNET_CIDR" ]] ||
      die "$VPC_SUBNET exists with a different network or CIDR"
  else
    gcloud compute networks subnets create "$VPC_SUBNET" --project "$PROJECT_ID" \
      --network "$VPC_NETWORK" --region "$REGION" --range "$VPC_SUBNET_CIDR"
  fi

  project_number="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
  run_service_agent="service-${project_number}@serverless-robot-prod.iam.gserviceaccount.com"
  gcloud compute networks subnets add-iam-policy-binding "$VPC_SUBNET" \
    --project "$PROJECT_ID" --region "$REGION" \
    --member "serviceAccount:${run_service_agent}" \
    --role roles/compute.networkUser --quiet >/dev/null
}

ensure_artifact_repository() {
  if ! gcloud artifacts repositories describe "$ARTIFACT_REPOSITORY" \
    --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1; then
    gcloud artifacts repositories create "$ARTIFACT_REPOSITORY" \
      --project "$PROJECT_ID" --location "$REGION" \
      --repository-format=docker --immutable-tags \
      --description="Store OS production images"
  else
    gcloud artifacts repositories update "$ARTIFACT_REPOSITORY" \
      --project "$PROJECT_ID" --location "$REGION" --immutable-tags --quiet
  fi
}

ensure_workload_identity() {
  local provider_condition provider_name project_number deploy_email principal_set
  provider_condition="assertion.repository=='${GITHUB_REPOSITORY}' && assertion.ref=='refs/heads/main' && assertion.sub=='repo:${GITHUB_REPOSITORY}:environment:${GITHUB_ENVIRONMENT}'"

  if gcloud iam workload-identity-pools describe "$WIF_POOL" --project "$PROJECT_ID" \
    --location global >/dev/null 2>&1; then
    gcloud iam workload-identity-pools update "$WIF_POOL" --project "$PROJECT_ID" \
      --location global --no-disabled --display-name="GitHub Actions" --quiet >/dev/null
  else
    gcloud iam workload-identity-pools create "$WIF_POOL" --project "$PROJECT_ID" \
      --location global --display-name="GitHub Actions" >/dev/null
  fi

  if gcloud iam workload-identity-pools providers describe "$WIF_PROVIDER" \
    --project "$PROJECT_ID" --location global \
    --workload-identity-pool "$WIF_POOL" >/dev/null 2>&1; then
    gcloud iam workload-identity-pools providers update-oidc "$WIF_PROVIDER" \
      --project "$PROJECT_ID" --location global --workload-identity-pool "$WIF_POOL" \
      --issuer-uri="https://token.actions.githubusercontent.com" \
      --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
      --attribute-condition="$provider_condition" --no-disabled --quiet >/dev/null
  else
    gcloud iam workload-identity-pools providers create-oidc "$WIF_PROVIDER" \
      --project "$PROJECT_ID" --location global --workload-identity-pool "$WIF_POOL" \
      --issuer-uri="https://token.actions.githubusercontent.com" \
      --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
      --attribute-condition="$provider_condition" >/dev/null
  fi

  project_number="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
  deploy_email="${DEPLOY_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  principal_set="principalSet://iam.googleapis.com/projects/${project_number}/locations/global/workloadIdentityPools/${WIF_POOL}/attribute.repository/${GITHUB_REPOSITORY}"
  gcloud iam service-accounts add-iam-policy-binding "$deploy_email" \
    --project "$PROJECT_ID" --member "$principal_set" \
    --role roles/iam.workloadIdentityUser --condition=None --quiet >/dev/null

  provider_name="$(gcloud iam workload-identity-pools providers describe "$WIF_PROVIDER" \
    --project "$PROJECT_ID" --location global --workload-identity-pool "$WIF_POOL" \
    --format='value(name)')"
  printf '%s' "$provider_name"
}

ensure_secret() {
  local secret_id="$1"
  local replication
  if gcloud secrets describe "$secret_id" --project "$PROJECT_ID" >/dev/null 2>&1; then
    replication="$(gcloud secrets describe "$secret_id" --project "$PROJECT_ID" --format=json)"
    jq -e --arg region "$REGION" '
      .replication.userManaged.replicas | length == 1 and .[0].location == $region
    ' <<<"$replication" >/dev/null ||
      die "$secret_id exists without the required single-region replication policy"
  else
    # Cloud Run cannot mount the separate regional-secret API. A global secret
    # with one user-managed Seoul replica preserves residency and integration.
    gcloud secrets create "$secret_id" --project "$PROJECT_ID" \
      --replication-policy=user-managed --locations "$REGION" \
      --labels="environment=production,managed-by=store-os-bootstrap"
  fi
}

grant_secret_access() {
  gcloud secrets add-iam-policy-binding "$1" --project "$PROJECT_ID" \
    --member "serviceAccount:$2" --role roles/secretmanager.secretAccessor \
    --condition=None --quiet >/dev/null
}

revoke_secret_access() {
  local secret_id="$1" policy member="serviceAccount:$2"
  policy="$(gcloud secrets get-iam-policy "$secret_id" --project "$PROJECT_ID" --format=json)"
  if jq -e --arg member "$member" '
    any(.bindings[]?;
      .role == "roles/secretmanager.secretAccessor" and
      any(.members[]?; . == $member))
  ' <<<"$policy" >/dev/null; then
    gcloud secrets remove-iam-policy-binding "$secret_id" --project "$PROJECT_ID" \
      --member "$member" --role roles/secretmanager.secretAccessor \
      --condition=None --quiet >/dev/null
  fi
}

secret_version_ref() {
  local secret_id="$1" version
  version="$(gcloud secrets versions list "$secret_id" --project "$PROJECT_ID" \
    --filter='state=ENABLED' --sort-by='~createTime' --limit=1 --format='value(name)')"
  version="${version##*/}"
  [[ "$version" =~ ^[1-9][0-9]*$ ]] ||
    die "$secret_id requires an enabled numeric secret version"
  printf '%s:%s' "$secret_id" "$version"
}

ensure_identities_and_iam() {
  local deploy_email api_email migration_email scheduler_email target_email
  deploy_email="${DEPLOY_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  api_email="${API_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  migration_email="${MIGRATION_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  scheduler_email="${SCHEDULER_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"

  ensure_service_account "$DEPLOY_SA_ID" "Store OS production deployer"
  ensure_service_account "$API_SA_ID" "Store OS API runtime"
  ensure_service_account "$MIGRATION_SA_ID" "Store OS migration jobs"
  ensure_service_account "$SCHEDULER_SA_ID" "Store OS tick scheduler"

  add_project_role "serviceAccount:${deploy_email}" roles/run.admin
  add_project_role "serviceAccount:${deploy_email}" roles/cloudscheduler.admin
  add_project_role "serviceAccount:${deploy_email}" roles/serviceusage.serviceUsageConsumer
  gcloud artifacts repositories add-iam-policy-binding "$ARTIFACT_REPOSITORY" \
    --project "$PROJECT_ID" --location "$REGION" \
    --member "serviceAccount:${deploy_email}" --role roles/artifactregistry.writer \
    --condition=None --quiet >/dev/null

  for target_email in "$api_email" "$migration_email" "$scheduler_email"; do
    gcloud iam service-accounts add-iam-policy-binding "$target_email" \
      --project "$PROJECT_ID" --member "serviceAccount:${deploy_email}" \
      --role roles/iam.serviceAccountUser --condition=None --quiet >/dev/null
  done
  gcloud iam service-accounts add-iam-policy-binding "$scheduler_email" \
    --project "$PROJECT_ID" --member "serviceAccount:${deploy_email}" \
    --role roles/iam.serviceAccountTokenCreator --condition=None --quiet >/dev/null
}

ensure_secrets_and_access() {
  local index secret_id api_email migration_email
  api_email="${API_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  migration_email="${MIGRATION_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"

  ensure_secret "$MIGRATION_SECRET_ID"
  grant_secret_access "$MIGRATION_SECRET_ID" "$migration_email"
  ensure_secret "$KP_WRITER_SECRET_ID"
  revoke_secret_access "$KP_WRITER_SECRET_ID" "$api_email"
  grant_secret_access "$KP_WRITER_SECRET_ID" "$migration_email"
  ensure_secret "$LAB_REVIEW_KEYS_SECRET_ID"
  revoke_secret_access "$LAB_REVIEW_KEYS_SECRET_ID" "$api_email"
  grant_secret_access "$LAB_REVIEW_KEYS_SECRET_ID" "$migration_email"

  for index in "${!RUNTIME_SECRET_IDS[@]}"; do
    secret_id="${RUNTIME_SECRET_IDS[$index]}"
    ensure_secret "$secret_id"
    grant_secret_access "$secret_id" "$api_email"
  done
  grant_secret_access "$APP_DSN_SECRET_ID" "$migration_email"
  grant_secret_access "$WORKSPACE_DSN_SECRET_ID" "$migration_email"
  grant_secret_access "$MCP_MANIFEST_SECRET_ID" "$migration_email"
  # 🔴 공고 인입 Job 은 **migration SA** 로 돈다(전역 행을 쓰므로 소유자 롤이 필요하다).
  #    위 루프는 api SA 에게만 열어 주므로, 이 한 줄이 없으면 Job 이 시크릿을 못 읽고
  #    매일 조용히 0건을 수집한다 — 0건은 이 배치에서 **정상**이라 아무 신호도 안 난다.
  grant_secret_access "$BIZINFO_SECRET_ID" "$migration_email"
}

set_github_variables() {
  local provider_name="$1" index runtime_secret_map="" version_ref
  local migration_secret_ref app_dsn_secret_ref lab_review_keys_secret_ref
  local deploy_email api_email migration_email scheduler_email
  deploy_email="${DEPLOY_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  api_email="${API_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  migration_email="${MIGRATION_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"
  scheduler_email="${SCHEDULER_SA_ID}@${PROJECT_ID}.iam.gserviceaccount.com"

  for index in "${!RUNTIME_SECRET_KEYS[@]}"; do
    version_ref="$(secret_version_ref "${RUNTIME_SECRET_IDS[$index]}")"
    [[ -z "$runtime_secret_map" ]] || runtime_secret_map+=","
    runtime_secret_map+="${RUNTIME_SECRET_KEYS[$index]}=${version_ref}"
    if [[ "${RUNTIME_SECRET_IDS[$index]}" == "$APP_DSN_SECRET_ID" ]]; then
      app_dsn_secret_ref="$version_ref"
    fi
  done
  migration_secret_ref="$(secret_version_ref "$MIGRATION_SECRET_ID")"
  secret_version_ref "$KP_WRITER_SECRET_ID" >/dev/null
  lab_review_keys_secret_ref="$(secret_version_ref "$LAB_REVIEW_KEYS_SECRET_ID")"

  gh api --method PUT "repos/${GITHUB_REPOSITORY}/environments/${GITHUB_ENVIRONMENT}" \
    >/dev/null

  while IFS=$'\t' read -r name value; do
    gh variable set "$name" --repo "$GITHUB_REPOSITORY" \
      --env "$GITHUB_ENVIRONMENT" --body "$value"
  done <<EOF
GCP_PROJECT_ID	${PROJECT_ID}
GCP_REGION	${REGION}
GCP_WORKLOAD_IDENTITY_PROVIDER	${provider_name}
GCP_DEPLOY_SERVICE_ACCOUNT	${deploy_email}
GCP_API_RUNTIME_SERVICE_ACCOUNT	${api_email}
GCP_MIGRATION_SERVICE_ACCOUNT	${migration_email}
GCP_SCHEDULER_SERVICE_ACCOUNT	${scheduler_email}
GCP_ARTIFACT_REPOSITORY	${ARTIFACT_REPOSITORY}
GCP_VPC_NETWORK	${VPC_NETWORK}
GCP_VPC_SUBNET	${VPC_SUBNET}
GCP_API_SERVICE	${API_SERVICE}
GCP_WORKER_SERVICE	${WORKER_SERVICE}
GCP_MIGRATION_JOB	${MIGRATION_JOB}
GCP_CHECKPOINTER_SETUP_JOB	${CHECKPOINTER_SETUP_JOB}
GCP_RUNTIME_BOOTSTRAP_JOB	${RUNTIME_BOOTSTRAP_JOB}
GCP_TICK_JOB	${TICK_JOB}
GCP_TICK_AUDIENCE	${TICK_AUDIENCE}
GCP_MIGRATION_SECRET_REF	${migration_secret_ref}
GCP_APP_DSN_SECRET_REF	${app_dsn_secret_ref}
GCP_LAB_REVIEW_KEYS_SECRET_REF	${lab_review_keys_secret_ref}
GCP_RUNTIME_SECRET_MAP	${runtime_secret_map}
OUTBOX_DISPATCH_ENDPOINT	${OUTBOX_DISPATCH_ENDPOINT}
SANDBOX_CONTROL_CREDENTIAL_REF	${SANDBOX_CONTROL_CREDENTIAL_REF}
SANDBOX_ALLOWED_NETWORK_HOSTS_JSON	${SANDBOX_ALLOWED_NETWORK_HOSTS_JSON}
SANDBOX_ALLOWED_SECRET_REFS_JSON	${SANDBOX_ALLOWED_SECRET_REFS_JSON}
SANDBOX_EXECUTION_PROFILES_JSON	${SANDBOX_EXECUTION_PROFILES_JSON}
RUNTIME_LIVE_DEPENDENCY_PROBES_JSON	${RUNTIME_LIVE_DEPENDENCY_PROBES_JSON}
PLAN40_ENABLED_FEATURE_FLAGS	${PLAN40_ENABLED_FEATURE_FLAGS}
RUNTIME_ARTIFACTS_JSON	${RUNTIME_ARTIFACTS_JSON}
RUNTIME_BASELINE_ROUTES_JSON	${RUNTIME_BASELINE_ROUTES_JSON}
EOF
}

main() {
  local config_file="${1:-}" mode="${2:-}" provider_name
  [[ -n "$config_file" && -f "$config_file" ]] ||
    die "usage: $0 <production.env> [--preflight-only|--infrastructure-only]"
  [[ -z "$mode" || "$mode" == "--preflight-only" || \
     "$mode" == "--infrastructure-only" ]] ||
    die "unknown option: $mode"
  reject_secret_values "$config_file"
  load_config "$config_file"
  preflight
  if [[ "$mode" == "--preflight-only" ]]; then
    printf 'preflight passed for %s\n' "$PROJECT_ID"
    return
  fi

  enable_apis
  ensure_network
  ensure_artifact_repository
  ensure_identities_and_iam
  provider_name="$(ensure_workload_identity)"
  ensure_secrets_and_access
  if [[ "$mode" == "--infrastructure-only" ]]; then
    printf 'infrastructure complete; add one enabled version to every secret, then rerun without a mode\n'
    return
  fi
  set_github_variables "$provider_name"

  printf 'bootstrap complete; add reviewed values as Secret Manager versions, then run backend-deploy.yml\n'
}

main "$@"
