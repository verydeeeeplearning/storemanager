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
  }

  # 배포 주체가 프로젝트 수준에서 필요한 역할. 부트스트랩과 같은 집합이다.
  deployer_project_roles = [
    "roles/run.admin",
    "roles/cloudscheduler.admin",
    "roles/serviceusage.serviceUsageConsumer",
  ]

  # 배포 주체가 대신 행세할 수 있어야 하는 런타임 계정.
  impersonated = ["api", "worker", "ops", "web", "migrate", "tick"]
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
