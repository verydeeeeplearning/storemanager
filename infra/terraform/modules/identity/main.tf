# identity: Workload Identity 연합과 서비스 계정, 최소권한 IAM.
#
# 🔒 D62-03 의 핵심이 여기 있다. ops 는 제품 런타임과 **다른 서비스 계정**을 쓴다.
#    이슈 트래커 자격증명을 제품 SA 에 주는 순간, 제품 런타임이 결함 원장을 쓸 수 있게 되고
#    경계가 사라진다. 계정을 나누는 것이 그 경계의 실체다.

locals {
  # 서비스 계정 7종. 부트스트랩이 만들던 4종에 셋을 더한다.
  #   web-runtime  : web-deploy.yml 이 참조하지만 부트스트랩이 만들지 않았다(실측).
  #   worker-runtime: PLAN_62 D62-04. /tick 이 api 에서 worker 로 옮겨 간다.
  #   ops-runtime  : PLAN_62 D62-03. 제품과 격리된 운영 자동화.
  service_accounts = {
    deploy  = { id = "store-os-deploy", display = "Store OS production deployer" }
    api     = { id = "store-os-api-runtime", display = "Store OS API runtime" }
    worker  = { id = "store-os-worker-runtime", display = "Store OS worker runtime" }
    ops     = { id = "store-os-ops-runtime", display = "Store OS ops relay runtime" }
    web     = { id = "store-os-web-runtime", display = "Store OS web runtime" }
    migrate = { id = "store-os-migration", display = "Store OS migration jobs" }
    tick    = { id = "store-os-scheduler", display = "Store OS tick scheduler" }
    # 🔴 **지식 플레인 VM 전용 신원** (감사 2026-09-03). 이전에는 그 VM 이 `migrate`
    #    신원으로 돌았고, 그 계정은 주 데이터베이스의 **소유자 롤 DSN**
    #    (`storeos-migration-dsn`)을 읽는다. 즉 지식 플레인 Postgres 가 한 번 뚫리면
    #    전혀 다른 데이터 평면의 소유자 권한까지 함께 넘어갔다.
    #
    # ⚠️ 두 평면이 **왜 나뉘어 있는지**를 생각하면 그 배선이 분리를 무효로 만든다.
    #    Cloud SQL 이 AGE 를 지원하지 않아 지식 플레인만 자체 호스팅으로 남긴 것인데
    #    (`modules/data/main.tf` 머리말), 자체 호스팅은 관리형보다 침해 표면이 넓다.
    #    넓은 쪽에 좁은 쪽의 열쇠를 둔 셈이었다.
    #
    # 🔒 이 계정에는 **역할을 하나도 주지 않는다.** VM 이 하는 일은 Postgres 를 돌리는
    #    것뿐이고 GCP API 를 부를 이유가 없다. 나중에 로그 전송이 필요해지면
    #    `roles/logging.logWriter` 하나만 더한다.
    kp = { id = "store-os-kp-db", display = "Store OS knowledge-plane database host" }

    # 🔴 **샌드박스 두 신원** (PLAN_65 Phase 4). 제어 평면과 실행 평면을 나눈다.
    #
    #    `sandbox_control` 은 원장을 적고 Job 을 치는 쪽이고, `sandbox_runner` 는 신뢰할 수
    #    없는 코드가 실제로 도는 쪽이다. 하나로 합치면 실행된 코드가 얻은 토큰이 원장
    #    데이터베이스와 Job 실행 권한까지 함께 들고 있게 된다.
    #
    # 🔒 `sandbox_runner` 에는 프로젝트 역할을 하나도 주지 않는다. 필요한 것은 샌드박스
    #    출력 버킷 쓰기 하나뿐이고, 그것은 버킷 수준 바인딩으로 준다(`envs/prod/main.tf`).
    sandbox_control = {
      id      = "store-os-sandbox-control"
      display = "Store OS sandbox control plane"
    }
    sandbox_runner = {
      id      = "store-os-sandbox-runner"
      display = "Store OS sandbox task runner (runs untrusted code)"
    }
  }

  # 배포 주체가 프로젝트 수준에서 필요한 역할. 부트스트랩과 같은 집합이다.
  deployer_project_roles = [
    "roles/run.admin",
    "roles/cloudscheduler.admin",
    "roles/serviceusage.serviceUsageConsumer",
  ]

  # 배포 주체가 대신 행세할 수 있어야 하는 런타임 계정.
  impersonated = [
    "api", "worker", "ops", "web", "migrate", "tick",
    "sandbox_control", "sandbox_runner",
  ]
}

resource "google_service_account" "accounts" {
  for_each = local.service_accounts

  project      = var.project_id
  account_id   = each.value.id
  display_name = each.value.display
}

resource "google_project_iam_member" "deployer" {
  for_each = toset(local.deployer_project_roles)

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.accounts["deploy"].email}"
}

resource "google_service_account_iam_member" "deployer_acts_as" {
  for_each = toset(local.impersonated)

  service_account_id = google_service_account.accounts[each.value].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.accounts["deploy"].email}"
}

# Scheduler 가 OIDC 토큰을 발급받으려면 배포 주체가 토큰 생성자여야 한다.
resource "google_service_account_iam_member" "deployer_mints_scheduler_tokens" {
  service_account_id = google_service_account.accounts["tick"].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${google_service_account.accounts["deploy"].email}"
}

# ── Workload Identity 연합 ───────────────────────────────────────────────────
# keyless 다. 서비스 계정 키 파일을 만들지 않으므로 유출될 장기 자격증명이 없다.
resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project_id
  workload_identity_pool_id = var.wif_pool_id
  display_name              = "GitHub Actions"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = var.wif_provider_id

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }

  # 🔒 조건을 좁게 유지한다. 저장소·브랜치·환경 셋을 모두 확인하지 않으면 같은 조직의
  #    다른 저장소나 다른 브랜치의 워크플로가 운영 자격을 얻는다.
  attribute_condition = join(" && ", [
    "assertion.repository=='${var.github_repository}'",
    "assertion.ref=='refs/heads/main'",
    "assertion.sub=='repo:${var.github_repository}:environment:${var.github_environment}'",
  ])

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_impersonates_deployer" {
  service_account_id = google_service_account.accounts["deploy"].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

# ── Identity Platform · 로그인 (PLAN_63 Phase A) ─────────────────────────────
#
# 🔒 **클라이언트 시크릿은 이 파일에 없다.** 설치본 `hashicorp/google v6.50.0` 의 스키마를
#    덤프해 확인한 결과 `client_secret` 은 sensitive 로 표시돼 있지 않다. 따라서 적으면
#    Terraform state 와 `terraform plan` 출력 양쪽에 평문으로 남고, 후자는 개발자 터미널과
#    `.github/workflows/infra-drift.yml` 의 로그로 함께 간다. 노출 지점이 셋이다.
#    시크릿은 콘솔이나 Identity Toolkit Admin API 로 사람이 직접 넣는다.
#    `test/unit/deploy/test_identity_platform_layout.py` 가 이 금지를 강제한다.
#
# ⚠️ **구글·애플은 여기에 없다.** 그 둘이 쓰는 `default_supported_idp_config` 는
#    `client_secret` 이 **required** 라서, 시크릿 없이는 리소스가 성립하지 않는다. 즉
#    Terraform 으로 만들려면 반드시 유출된다. 그래서 그 둘은 콘솔이 소유한다. 반면
#    `oauth_idp_config` 는 `client_secret` 이 optional 이므로 아래처럼 껍데기를 만들 수 있다.

resource "google_identity_platform_config" "this" {
  project = var.project_id

  # 로그인 리디렉트를 허용할 도메인. 여기 없는 도메인에서 온 요청은 거부된다.
  authorized_domains = var.auth_authorized_domains

  sign_in {
    # 🔒 한 사람이 이메일 하나로 하나의 계정만 갖는다. 허용하면 같은 사람이 매직링크와
    #    카카오로 각각 다른 계정을 만들고, 초대 기반 프로비저닝이 어긋난다.
    allow_duplicate_emails = false

    email {
      enabled = true

      # 🔴 매직링크가 이 제품의 주 로그인 수단이다(`web/components/LoginForm.tsx`).
      #    true 로 두면 이메일 로그인이 비밀번호를 요구하게 되고 그 흐름이 통째로 죽는다.
      password_required = false
    }
  }

}

# 🥇 issuer 는 2026-09-03 에 두 공급자의 discovery 문서를 직접 조회해 확인했다.
#    둘 다 `response_types_supported: ["code"]` 이고 RS256 으로 서명한다.
#
# ⚠️ `response_type` 을 선언하지 않는다. code flow 는 클라이언트 시크릿을 요구하므로
#    흐름과 시크릿이 한 쌍이고, 시크릿을 콘솔이 소유하는 이상 흐름도 함께 콘솔이 소유해야
#    한다. 둘을 갈라 놓으면 Terraform 이 매번 흐름을 되돌린다.

resource "google_identity_platform_oauth_idp_config" "kakao" {
  project      = var.project_id
  name         = "oidc.kakao"
  display_name = "카카오"
  issuer       = "https://kauth.kakao.com"
  client_id    = var.kakao_client_id
  enabled      = true

  lifecycle {
    ignore_changes = [client_secret, response_type]
  }

  depends_on = [google_identity_platform_config.this]
}

resource "google_identity_platform_oauth_idp_config" "naver" {
  project      = var.project_id
  name         = "oidc.naver"
  display_name = "네이버"
  issuer       = "https://nid.naver.com"
  client_id    = var.naver_client_id
  enabled      = true

  lifecycle {
    ignore_changes = [client_secret, response_type]
  }

  depends_on = [google_identity_platform_config.this]
}
