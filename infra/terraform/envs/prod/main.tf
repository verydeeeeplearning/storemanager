provider "google" {
  project = var.project_id
  region  = var.region

  # 🔴 Identity Platform 계열 API 는 요청마다 **할당량 프로젝트**를 요구하는데, provider 는
  #    ADC 의 `quota_project_id` 를 자동으로 쓰지 않는다. 이 둘이 없으면 요청이 gcloud CLI
  #    자신의 프로젝트(`764086051850`)로 청구되고 `SERVICE_DISABLED` 로 거부된다.
  #
  #    ⚠️ 증상이 원인을 닮지 않는다. API 는 `approved-project` 에 분명히 켜져 있는데도 응답은
  #    "꺼져 있다" 이고, 오류에 찍히는 프로젝트 번호는 우리 것이 아니다. 2026-09-03 실측.
  user_project_override = true
  billing_project       = var.project_id
}

data "google_project" "this" {
  project_id = var.project_id
}

# ── 활성화 API ───────────────────────────────────────────────────────────────
# 부트스트랩이 켜던 10종에 넷을 더한다.
#
#   monitoring / clouderrorreporting / pubsub
#     `.infra/spec.md` 진단 D-02. 이 셋이 꺼져 있어서 알림 정책을 만들 수단 자체가 없었다.
#     즉 관측이 부실했던 것이 아니라 관측 리소스를 선언할 자리가 없었다.
#
#   servicenetworking
#     🔴 2026-09-03 실측으로 드러났다. `google_service_networking_connection` 이
#     이것을 요구하는데 목록에 없어서 1단계 apply 가 79개 중 76개만 만들고 죽었다.
#     Cloud SQL 사설 접속을 세우는 자원이므로 데이터 평면이 통째로 막힌다.
#
#   sqladmin
#     PLAN_62 D62-09. 주 DB 가 Cloud SQL 로 간다. 지식 플레인 DB 는 Apache AGE 를
#     요구하는데 Cloud SQL 이 그것을 지원하지 않으므로 GCE 자체 호스팅으로 남는다.
locals {
  enabled_services = [
    "artifactregistry.googleapis.com",
    "cloudscheduler.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "identitytoolkit.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
    "serviceusage.googleapis.com",
    "sts.googleapis.com",
    "monitoring.googleapis.com",
    "clouderrorreporting.googleapis.com",
    "pubsub.googleapis.com",
    "sqladmin.googleapis.com",
    # 🔒 지식 플레인 VM 에 공인 IP 가 없으므로 운영자 SSH 는 IAP 터널이 유일한 경로다.
    #    자격증명 발급과 kp 마이그레이션이 이 경로를 쓴다(`modules/data/main.tf` 의
    #    `knowledge_plane_iap_ssh`).
    "iap.googleapis.com",
  ]
}

resource "google_project_service" "enabled" {
  for_each = toset(local.enabled_services)

  project = var.project_id
  service = each.value

  # API 를 끄면 그 API 로 만든 리소스가 함께 멈춘다. destroy 가 그것까지 하게 두지 않는다.
  disable_on_destroy         = false
  disable_dependent_services = false
}

# ── 아이덴티티 ───────────────────────────────────────────────────────────────
module "identity" {
  source = "../../modules/identity"

  project_id         = var.project_id
  region             = var.region
  github_repository  = var.github_repository
  github_environment = var.github_environment
  wif_pool_id        = var.wif_pool_id
  wif_provider_id    = var.wif_provider_id

  # PLAN_63 · Identity Platform. 시크릿은 여기 없다(모듈 머리말 참조).
  kakao_client_id         = var.kakao_client_id
  naver_client_id         = var.naver_client_id
  auth_authorized_domains = var.auth_authorized_domains

  depends_on = [google_project_service.enabled]
}

# ── 네트워크 ─────────────────────────────────────────────────────────────────
module "network" {
  source = "../../modules/network"

  project_id     = var.project_id
  project_number = data.google_project.this.number
  region         = var.region
  network_name   = var.network_name
  subnet_name    = var.subnet_name
  subnet_cidr    = var.subnet_cidr

  depends_on = [google_project_service.enabled]
}

# ── 이미지 저장소 ────────────────────────────────────────────────────────────
module "registry" {
  source = "../../modules/registry"

  project_id     = var.project_id
  region         = var.region
  repository_id  = var.repository_id
  deployer_email = module.identity.service_account_emails["deploy"]
}

# ── 시크릿 ───────────────────────────────────────────────────────────────────
# 🔴 그릇만 만든다. 값은 Terraform 이 넣지 않는다(state 평문 문제).
locals {
  sa = module.identity.service_account_emails

  # 런타임이 읽는 시크릿 19종. 부트스트랩의 RUNTIME_SECRET_IDS 와 같은 집합이다.
  #
  # 🔴 **환경변수 이름과 항목 ID 를 한 지도로 묶는다.** 부트스트랩 스크립트는 이 둘을
  #    `RUNTIME_SECRET_KEYS` 와 `RUNTIME_SECRET_IDS` 라는 **배열 두 개의 같은 첨자**로
  #    잇는다. 한쪽에만 항목을 끼워 넣으면 그 뒤가 통째로 한 칸씩 밀리는데, 실행 시점에는
  #    "값이 이상하다" 로만 보이고 어느 시크릿이 어느 변수에 들어갔는지는 드러나지 않는다.
  #    지도 하나로 두면 그 어긋남이 성립할 수 없다.
  # 🗃️ 이전 상태 기록(2026-09-03): 당시에는 Langfuse 스택이 미배포라 이 항목을 뺐다.
  #    현재 OBS-01 배선에서는 아래 지도의 `LANGFUSE_SECRET_KEY`가 활성화되어 있다.
  # 🔴 **당시 `LANGFUSE_SECRET_KEY` 를 여기서 뺐다** (2026-09-03). 앱이 그것을 읽는 자리는 OTLP
  #    목적지가 Langfuse 일 때 인증 헤더를 파생하는 경로 하나뿐인데
  #    (`composition.py:5880`), Terraform 은 `OTEL_EXPORTER_OTLP_ENDPOINT` 를 설정하지
  #    않는다. 즉 그 값은 마운트되기만 하고 한 번도 읽히지 않았다.
  #
  # ⚠️ 그런데 Cloud Run 은 **버전 없는 시크릿을 마운트하려 하면 컨테이너를 띄우지 않는다.**
  #    즉 읽히지도 않는 값 하나가 api 와 worker 의 기동을 막고 있었다. 마운트는 사용이
  #    아니라 **전제**다.
  #
  # 🔒 Langfuse 를 실제로 세우는 날(관측 정본은 self-host Langfuse 하나다) 이 줄을
  #    `LANGFUSE_SECRET_KEY = "langfuse-secret-key"` 로 되살리고, 같은 배포에서
  #    `OTEL_EXPORTER_OTLP_ENDPOINT` 도 함께 설정한다. 둘 중 하나만 하면 조용히 안 된다.
  # 🔴 2026-09-04 — 그 삭제가 **여기서만** 일어나 있었다. 부트스트랩·워크플로 `required`·
  #    런북은 18개(LANGFUSE 포함)를 말했고 이 지도는 17개였다. 워크플로는 GitHub 변수의
  #    지도와 `required` 의 **개수**를 비교하므로 배포가 첫 검증에서 죽었을 것이다. 네 곳을
  #    같이 맞췄고(`test_runtime_secret_parity` 가 LANGFUSE 부재까지 고정한다), 되살릴 때도
  #    네 곳을 같이 되살려야 한다.
  # ✅ PAYMENT_GATEWAY_API_KEY — 토스페이먼츠 API 개별 연동 **시크릿 키**(B1 결정
  #    2026-09-04). 값은 사람이 Secret Manager 에 넣는다. 벤더명(`toss`)은 시크릿이 아니라
  #    워크플로 runtime env 가 준다.
  runtime_secret_by_env = {
    STOREOS_APP_DSN                    = "storeos-app-dsn"
    STOREOS_WORKSPACE_PROVISIONING_DSN = "storeos-workspace-provisioning-dsn"
    DEEPSEEK_API_KEY                   = "deepseek-api-key"
    OPENAI_API_KEY                     = "openai-api-key"
    KP_APP_DATABASE_URL                = "kp-app-database-url"
    TOOL_RECEIPT_HMAC_KEY              = "tool-receipt-hmac-key"
    SUPABASE_URL                       = "supabase-url"
    SUPABASE_PUBLISHABLE_KEY           = "supabase-publishable-key"
    SUPABASE_SERVICE_ROLE_KEY          = "supabase-service-role-key"
    LANGFUSE_SECRET_KEY                = "langfuse-secret-key"
    MCP_MANIFEST_JSON                  = "mcp-manifest-json"
    STOREOS_SCOPED_CREDENTIALS_JSON    = "storeos-scoped-credentials-json"
    SANDBOX_CONTROL_ENDPOINT           = "sandbox-control-endpoint"
    OUTBOX_DISPATCH_HMAC_KEY           = "outbox-dispatch-hmac-key"
    BIZINFO_CRTFC_KEY                  = "bizinfo-crtfc-key"
    AT_REST_KEY                        = "at-rest-key"
    STOREOS_PHONE_HASH_PEPPER          = "storeos-phone-hash-pepper"
    NAVER_CLIENT_ID                    = "naver-client-id"
    NAVER_CLIENT_SECRET                = "naver-client-secret"
    PAYMENT_GATEWAY_API_KEY            = "payment-gateway-api-key"
  }

  runtime_secret_ids = sort(values(local.runtime_secret_by_env))

  # 마이그레이션 Job 이 따로 읽어야 하는 것.
  #   storeos-app-dsn      : 마이그레이션이 애플리케이션 역할로도 붙는다
  #   mcp-manifest-json    : 런타임 부트스트랩이 도구 등록부를 읽는다
  #   bizinfo-crtfc-key    : 🔴 공고 인입 Job 은 migration SA 로 돈다(전역 행을 쓴다).
  #                          이것을 빠뜨리면 Job 이 시크릿을 못 읽고 매일 조용히 0건을
  #                          수집한다. 0건은 이 배치에서 정상이라 아무 신호도 나지 않는다.
  migration_extra_secret_ids = [
    "storeos-app-dsn",
    "storeos-workspace-provisioning-dsn",
    "mcp-manifest-json",
    "bizinfo-crtfc-key",
  ]

  # 마이그레이션 전용 시크릿. api 는 읽지 못한다.
  migration_only_secret_ids = [
    "storeos-migration-dsn",
    "kp-database-url",
    "lab01-trusted-reviewer-keys",
  ]

  # 🔒 ops 전용. D62-03 의 경계가 여기서 실체가 된다. 이슈 트래커 자격증명을 제품 SA 에
  #    주면 제품 런타임이 결함 원장을 쓸 수 있게 되고 격리가 사라진다.
  ops_only_secret_ids = ["ops-issue-tracker-token"]

  # 🔴 **샌드박스 제어 서비스 전용** (PLAN_65 Phase 4). 런타임 목록에 얹지 않는다 — 얹으면
  #    공개 API 서비스가 제어 자격증명과 원장 DSN 을 함께 마운트하게 되고, 프로세스를
  #    나눈 의미가 사라진다.
  #
  # ⚠️ `sandbox-control-shared-secret` 의 값은 **두 곳에 같아야 한다.** 서버는 이 항목을
  #    `SANDBOX_CONTROL_SHARED_SECRET` 로 읽고, 클라이언트(api·worker)는 같은 값을
  #    `STOREOS_SCOPED_CREDENTIALS_JSON` 안에서 `SANDBOX_CONTROL_CREDENTIAL_REF` 가
  #    가리키는 자리로 읽는다. 한쪽만 회전하면 모든 도구 실행이 401 로 죽는데, 그 증상은
  #    *"에이전트가 도구를 안 쓴다"* 로 보인다.
  sandbox_control_secret_ids = [
    "sandbox-control-shared-secret",
    "sandbox-control-dsn",
  ]

  all_secret_ids = concat(
    local.runtime_secret_ids,
    local.migration_only_secret_ids,
    local.ops_only_secret_ids,
    local.sandbox_control_secret_ids,
  )

  accessor_by_secret = merge(
    # 런타임 시크릿은 api 와 worker 가 함께 읽는다. worker 가 /tick 을 들고 가므로
    # 같은 런타임 구성이 필요하다(D62-04).
    { for id in local.runtime_secret_ids : id => [local.sa["api"], local.sa["worker"]] },
    { for id in local.migration_only_secret_ids : id => [local.sa["migrate"]] },
    { for id in local.ops_only_secret_ids : id => [local.sa["ops"]] },
    {
      for id in local.sandbox_control_secret_ids :
      id => [local.sa["sandbox_control"]]
    },
    {
      for id in local.migration_extra_secret_ids :
      id => [local.sa["api"], local.sa["worker"], local.sa["migrate"]]
    },
  )
}

module "secrets" {
  source = "../../modules/secrets"

  project_id         = var.project_id
  region             = var.region
  secret_ids         = local.all_secret_ids
  accessor_by_secret = local.accessor_by_secret

  depends_on = [google_project_service.enabled]
}

# ── 데이터 평면 ──────────────────────────────────────────────────────────────
module "data" {
  source = "../../modules/data"

  project_id        = var.project_id
  region            = var.region
  zone              = var.zone
  network_self_link = module.network.network_self_link
  subnet_id         = module.network.subnet_id
  subnet_cidr       = var.subnet_cidr

  instance_name = var.sql_instance_name
  database_name = var.sql_database_name
  sql_tier      = var.sql_tier

  knowledge_plane_name         = var.knowledge_plane_name
  knowledge_plane_machine_type = var.knowledge_plane_machine_type
  knowledge_plane_disk_gb      = var.knowledge_plane_disk_gb
  # 🔴 `migrate` 를 주지 않는다. 그 계정은 주 DB 의 **소유자 롤 DSN** 을 읽으므로,
  #    지식 플레인 VM 이 한 번 뚫리면 전혀 다른 데이터 평면까지 넘어간다(감사 2026-09-03).
  runtime_service_account = module.identity.service_account_emails["kp"]

  # DB 에 붙어야 하는 주체만 넣는다. ops 는 제품 데이터에 접근하지 않으므로 제외한다.
  iam_database_accounts = [
    module.identity.service_account_emails["migrate"],
    module.identity.service_account_emails["api"],
    module.identity.service_account_emails["worker"],
  ]

  depends_on = [google_project_service.enabled]
}

# ── 런타임 ───────────────────────────────────────────────────────────────────
# Cloud Run 서비스 3종(api·worker·web) · Job 9종 · Scheduler 7종.
#
# 🔴 **이미지 참조는 자리표시자다.** 배포 워크플로가 digest 로 고정된 실제 참조를 밀어
#    넣고, 모듈은 `lifecycle.ignore_changes` 로 그것을 되돌리지 않는다. 여기 적힌 태그가
#    실제로 배포되는 것이 아니다. 소유권 충돌 해소는 GCP 작업 재개 시점이다(D62-12).
# ── 오브젝트 스토리지 ────────────────────────────────────────────────────────
# 사용자 업로드(직원 사진 인증 등). Supabase Storage 를 대체한다 (PLAN_63 Phase D).
#
# 🔒 서명 URL 목록에 `migrate` 를 넣지 않는다. 마이그레이션 Job 은 오브젝트를 읽고 쓸 뿐
#    공유 링크를 만들지 않는다. 필요 없는 토큰 생성 권한은 그 자체가 표면이다.
module "storage" {
  source = "../../modules/storage"

  project_id  = var.project_id
  region      = var.region
  bucket_name = "${var.project_id}-uploads"

  object_admin_members = [
    local.sa["api"],
    local.sa["worker"],
    local.sa["migrate"],
  ]

  signing_service_accounts = [
    local.sa["api"],
    local.sa["worker"],
  ]
}

# ── 샌드박스 출력 버킷 ───────────────────────────────────────────────────────
# 🔴 **제품 업로드 버킷과 반드시 분리한다** (PLAN_65 Phase 4).
#
# 러너 Job 안에서는 신뢰할 수 없는 코드가 돌고, Cloud Run 태스크에서는 메타데이터 서버가
# 도달 가능하다. 즉 그 코드가 러너 서비스 계정의 토큰을 얻을 수 있다. 그 계정에 제품 버킷
# 쓰기가 있으면 샌드박스 하나가 **다른 테넌트의 산출물을 덮어쓸 수 있는 권한**을 얻는다.
#
# 🔒 제어 서비스는 이 버킷에서 바이트를 읽어 제품 버킷으로 옮긴 뒤 참조를 원장에 적는다.
#    옮기지 않으면 원장이 가리키는 값이 나중에 바뀔 수 있고, 그러면 증거가 아니다.
#
# 🔒 서명 URL 목록이 비어 있다. 이 버킷의 객체는 사용자에게 직접 주어지지 않는다.
module "sandbox_storage" {
  source = "../../modules/storage"

  project_id  = var.project_id
  region      = var.region
  bucket_name = "${var.project_id}-sandbox-outputs"

  object_admin_members = [
    local.sa["sandbox_runner"],
    local.sa["sandbox_control"],
  ]

  signing_service_accounts = []
}

module "runtime" {
  source = "../../modules/runtime"

  project_id     = var.project_id
  region         = var.region
  service_prefix = var.service_prefix

  image     = "${module.registry.repository_url}/store-os-api:bootstrap"
  okf_image = "${module.registry.repository_url}/store-os-okf-worker:bootstrap"
  web_image = "${module.registry.repository_url}/store-os-web:bootstrap"

  service_accounts = module.identity.service_account_emails
  # 🔴 `network_id` 를 넘긴다. `network_self_link` 를 넘기면 Cloud Run 이 거부한다
  #    (`Expected a network name like projects/*/global/networks/*`). 변수 이름은
  #    `network_id` 인데 값이 self_link 였고, 이름이 어긋난 것을 아무도 잡지 못했다.
  network_id = module.network.network_id
  subnet_id  = module.network.subnet_id

  # 🔴 여기에 계산한 값을 얹지 마라. 컨테이너 안쪽 env 는 워크플로가 소유하고
  #    (`modules/runtime/main.tf` 의 `ignore_changes`), 이 인자는 그 목록에 들어가므로
  #    **선언은 되지만 적용되지 않는다.** 실측 2026-09-04: `GCS_STORAGE_BUCKET` 을 여기서
  #    `merge` 했는데 런타임에 닿지 않아 조립이 GCS 어댑터를 고르지 못했다. 버킷 이름은
  #    `outputs.tf` 의 `storage_bucket_name` 으로 나가 GitHub 변수를 거쳐 워크플로가 싣는다.
  #    센서: `test/unit/deploy/test_runtime_config_ownership.py`
  runtime_env         = var.runtime_env
  runtime_secret_refs = local.runtime_secret_by_env

  # 🔒 개별 Job 이 요구하는 것만 따로 준다. 런타임 목록에 얹으면 공개 API 서비스까지
  #    함께 읽게 되고, 특히 마이그레이션 DSN 은 소유자 역할이라 그 순간 RLS 가 무의미해진다.
  named_secret_ids = {
    migration_dsn   = "storeos-migration-dsn"
    app_dsn         = "storeos-app-dsn"
    workspace_dsn   = "storeos-workspace-provisioning-dsn"
    lab_review_keys = "lab01-trusted-reviewer-keys"
    mcp_manifest    = "mcp-manifest-json"
    bizinfo_key     = "bizinfo-crtfc-key"
    kp_ingest       = "kp-database-url"

    # 🔒 제어 서비스만 읽는다. `runtime_secret_refs` 에 넣으면 api·worker 도 마운트한다.
    sandbox_control_secret = "sandbox-control-shared-secret"
    sandbox_control_dsn    = "sandbox-control-dsn"
  }

  sandbox_output_bucket = module.sandbox_storage.bucket_name

  tick_audience = var.tick_audience

  depends_on = [module.secrets, module.data]
}

# ── 관측 ─────────────────────────────────────────────────────────────────────
# 지표 6종 · 알림 6종 · 업타임 체크 · Pub/Sub.
#
# 🔴 계획서는 5·5 로 적었으나 6·6 이다. 성공 기준이 *"`/tick` 이 멈추면 15분 안에 Issue"* 인데,
#    **멈춘 tick 은 아무 로그도 내지 않으므로** 발생을 세는 지표로는 그것을 잡을 수 없다.
#    그래서 성공 신호(`tick_completed`)와 그 **부재** 알림이 각각 하나씩 늘었다. 범위 확대가
#    아니라 이미 적힌 기준을 만족시키는 것이다.
module "observability" {
  source = "../../modules/observability"

  project_id     = var.project_id
  project_number = data.google_project.this.number

  api_service_name = "${var.service_prefix}-api"
  # ⚠️ 스킴을 벗겨서 넘긴다. 붙은 채로 넘기면 체크가 만들어지고 **항상 실패**하는데, 그
  #    실패는 실제 장애와 구별되지 않는다. 모듈의 validation 이 한 번 더 막는다.
  api_host = replace(module.runtime.service_uris["api"], "https://", "")

  depends_on = [google_project_service.enabled]
}

# ── 운영 자동화 ─────────────────────────────────────────────────────
# 서비스 4종의 넷째. 알림 버스를 소비해 결함 원장에 기록한다.
#
# 🔴 **이미지를 제품과 공유한다.** 계획서 D62-03 에서의 의도적 이탈이다. 그 결정은
#    ops 코드가 제품 트리 밖에 있다고 가정했는데, 구현해 보니 같은 `src/` 다. 그
#    상태에서 "별도 이미지" 는 같은 내용을 다른 태그로 한 번 더 빌드하는 것일 뿐이다.
#    격리는 이미지가 아니라 **신원과 시크릿**이 만든다(아래 시크릿 지도 참조).
module "ops" {
  source = "../../modules/ops"

  project_id     = var.project_id
  region         = var.region
  service_prefix = var.service_prefix

  image = "${module.registry.repository_url}/store-os-api:bootstrap"

  # 🔴 ops 전용 신원이다. 제품 SA 를 넘기면 D-003 의 격리가 사라진다.
  service_account = module.identity.service_account_emails["ops"]
  # push 는 스케줄러 신원을 그대로 쓴다. 외부 호출자를 늘리지 않기 위해서다.
  push_service_account = module.identity.service_account_emails["tick"]

  alert_topic_id       = module.observability.alert_topic_id
  alert_topic_name     = module.observability.alert_topic_name
  dead_letter_topic_id = module.observability.dead_letter_topic_id

  relay_env = {
    APP_ENV                = "prod"
    LOG_LEVEL              = "INFO"
    OPS_ISSUE_TRACKER_REPO = var.github_repository
  }

  # 🔒 **ops 전용 시크릿만** 담는다. 제품 런타임 시크릿을 여기 넣으면 ops SA 가
  #    그것을 읽어야 하고, 그 순간 경계가 한 방향으로 무너진다.
  relay_secret_refs = {
    OPS_ISSUE_TRACKER_TOKEN = local.ops_only_secret_ids[0]
  }

  depends_on = [module.secrets]
}
