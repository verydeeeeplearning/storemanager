# runtime: Cloud Run 서비스 3종, Job 9종, 그리고 그것을 치는 Scheduler 7종.
#
# ## 🔴 소유권 충돌이 하나 있다 (PLAN_62 Phase 3 잔여)
#
# `.github/workflows/backend-deploy.yml` 이 지금 같은 서비스와 Job 을 `gcloud run deploy` 로
# 만든다. 두 곳이 같은 리소스를 소유하면 한쪽이 바꾼 것을 다른 쪽이 되돌린다.
#
# **해소는 GCP 작업 재개 시점이다**(D62-12 로 지금은 보류). 그때 워크플로는 이미지 빌드와
# push 까지만 하고, 리소스 수렴은 `terraform apply` 가 맡는다.
#
# 🔒 그때까지 이 모듈은 **선언이지 적용이 아니다.** 그 구별을 흐리면 "Terraform 으로 옮겼다"
#    가 사실이 아닌 채로 문서에 남는다. `test/unit/deploy/test_runtime_definition_parity.py`
#    가 두 곳의 이름 집합이 갈라지는 순간을 잡는다.
#
# ## 🔒 api 와 worker 는 같은 이미지를 쓴다 (D62-03)
#
# `compute_executable_digest` 가 `src/` 트리 전체와 `deploy/api/Dockerfile` 자신을 해시한다.
# 이미지가 갈라지면 digest 가 갈라지고 run 생성이 거부되는데, 그 증상은 원인을 닮지 않는다.
# 아래 `local.shared_image_services` 가 그것을 한 값에서 파생시킨다.
#
# ⚠️ 예외가 **하나** 있고 그것은 우연이 아니다. OKF 인입·파기 Job 둘은 임베딩 모델을 구워
# 넣은 별도 이미지를 쓰는데(`deploy/local/ingest-worker/Dockerfile`), 그 Dockerfile 이
# **digest 번들 9개를 전부 복사한다**: `pyproject.toml`·`uv.lock`·`deploy/api/Dockerfile`·
# 스크립트 5종·`docs/release/lab01`. 즉 이미지는 다르지만 digest 는 같다. 그 복사 목록이
# 하나라도 빠지면 두 이미지의 실행 digest 가 갈라진다.

locals {
  # ── 서비스 ────────────────────────────────────────────────────────────────
  # 진입점만 다르고 이미지는 같다. Cloud Run Job 이 이미 쓰는 방식과 같은 구조다.
  shared_image_services = {
    api = {
      command = []
      args    = []
      # 사용자 요청을 받는 유일한 표면이다.
      ingress          = "INGRESS_TRAFFIC_ALL"
      max_instances    = var.api_max_instances
      concurrency      = 20
      service_account  = var.service_accounts["api"]
      cpu              = "2"
      memory           = "2Gi"
      timeout_seconds  = 900
      custom_audiences = []
    }
    worker = {
      command = ["uvicorn"]
      args = [
        "src.infrastructure.api.worker_main:app",
        "--host", "0.0.0.0",
        "--port", "8080",
      ]
      # 🔒 자율 루프는 외부에서 도달할 수 없어야 한다. Scheduler 만 부른다.
      ingress         = "INGRESS_TRAFFIC_INTERNAL_ONLY"
      max_instances   = var.worker_max_instances
      concurrency     = 4
      service_account = var.service_accounts["worker"]
      cpu             = "2"
      memory          = "2Gi"
      timeout_seconds = 900
      # 🔴 OIDC 대상 청중은 서비스에 등록돼 있어야 검증된다. `/tick` 을 옮기면서 이것을
      #    api 에 남겨 두면 Scheduler 토큰의 청중이 worker 와 맞지 않아 **401** 이 된다.
      custom_audiences = [var.tick_audience]
    }
  }

  # ── Job ───────────────────────────────────────────────────────────────────
  # 🔒 `max_retries = 0` 인 셋(migrate·checkpointer-setup·runtime-bootstrap)은 스키마를
  #    바꾼다. 실패한 마이그레이션을 자동 재시도하면 부분 적용 위에 다시 적용하게 된다.
  jobs = {
    "migrate" = {
      image           = var.image
      service_account = var.service_accounts["migrate"]
      args            = ["scripts/db/migrate_storeos.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 0
      timeout_seconds = 1200
      env             = var.migration_env
      secret_refs = {
        STOREOS_MIGRATION_DSN            = var.named_secret_ids["migration_dsn"]
        STOREOS_APP_DSN                  = var.named_secret_ids["app_dsn"]
        LAB01_TRUSTED_REVIEWER_KEYS_JSON = var.named_secret_ids["lab_review_keys"]
      }
    }
    "checkpointer-setup" = {
      image           = var.image
      service_account = var.service_accounts["migrate"]
      args            = ["scripts/db/setup_storeos_checkpointer.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 0
      timeout_seconds = 1200
      env             = var.migration_env
      secret_refs = {
        STOREOS_MIGRATION_DSN = var.named_secret_ids["migration_dsn"]
      }
    }
    "runtime-bootstrap" = {
      image           = var.image
      service_account = var.service_accounts["migrate"]
      args            = ["scripts/db/bootstrap_storeos_runtime.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 0
      timeout_seconds = 1200
      env             = var.bootstrap_env
      secret_refs = {
        STOREOS_MIGRATION_DSN = var.named_secret_ids["migration_dsn"]
        MCP_MANIFEST_JSON     = var.named_secret_ids["mcp_manifest"]
      }
    }
    # 🔴 공고 인입은 **전역 행**을 쓴다. app 역할로는 못 돌아서 migrate 신원을 쓴다.
    "grants-ingest" = {
      image           = var.image
      service_account = var.service_accounts["migrate"]
      args            = ["scripts/workers/run_grants_ingest.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 1
      timeout_seconds = 1200
      env             = { APP_ENV = "prod" }
      secret_refs = {
        STOREOS_SERVICE_DSN = var.named_secret_ids["migration_dsn"]
        BIZINFO_CRTFC_KEY   = var.named_secret_ids["bizinfo_key"]
      }
    }
    # 🔒 아래 셋은 api 서비스와 **같은 신원·env·시크릿**으로 돈다. 권위와 테넌트 스코프가
    #    갈라지지 않게 하기 위해서다.
    "dossier-worker" = {
      image           = var.image
      service_account = var.service_accounts["api"]
      args            = ["scripts/workers/run_dossier_worker.py"]
      cpu             = "2"
      memory          = "2Gi"
      max_retries     = 1
      timeout_seconds = 3600
      env             = var.runtime_env
      secret_refs     = var.runtime_secret_refs
    }
    "observation-projection" = {
      image           = var.image
      service_account = var.service_accounts["api"]
      args            = ["scripts/workers/refresh_agent_observations.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 1
      timeout_seconds = 1200
      env             = var.runtime_env
      secret_refs     = var.runtime_secret_refs
    }
    # 🔴 자율 run 의 소유자는 **서비스 주체**여야 한다. 제품 경로가 만든 run 은
    #    `actor_id=점주` 라 그 승인 요청이 검토함에서 제외된다(직무분리).
    "automation-scheduler" = {
      image           = var.image
      service_account = var.service_accounts["api"]
      args            = ["scripts/workers/run_automation_scheduler.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 1
      timeout_seconds = 600
      env             = var.runtime_env
      secret_refs = merge(var.runtime_secret_refs, {
        # ⚠️ `runtime_secret_refs` 에는 이것이 **없고 있어서도 안 된다**. 그 목록은 공개
        #    API 서비스가 받는 것이다. 여기만 따로 얹는다.
        STOREOS_SERVICE_DSN = var.named_secret_ids["migration_dsn"]
      })
    }
    # 🔴 인입·파기는 임베딩 모델을 구워 넣은 별도 이미지를 쓴다. 위 머리말 참조 -
    #    digest 번들을 전부 복사하므로 실행 digest 는 같다.
    "okf-ingest" = {
      image           = var.okf_image
      service_account = var.service_accounts["api"]
      args            = ["/app/scripts/workers/run_okf_ingest_worker.py"]
      cpu             = "4"
      memory          = "8Gi"
      max_retries     = 1
      timeout_seconds = 3600
      env             = var.runtime_env
      secret_refs = merge(var.runtime_secret_refs, {
        STOREOS_MIGRATION_DSN = var.named_secret_ids["migration_dsn"]
        KP_DATABASE_URL       = var.named_secret_ids["kp_ingest"]
      })
    }
    "okf-purge" = {
      image           = var.okf_image
      service_account = var.service_accounts["api"]
      args            = ["/app/scripts/workers/run_okf_purge_worker.py"]
      cpu             = "1"
      memory          = "2Gi"
      max_retries     = 1
      timeout_seconds = 900
      env             = var.runtime_env
      secret_refs = merge(var.runtime_secret_refs, {
        STOREOS_MIGRATION_DSN = var.named_secret_ids["migration_dsn"]
        KP_DATABASE_URL       = var.named_secret_ids["kp_ingest"]
      })
    }
  }

  # ── Job 을 치는 Scheduler ─────────────────────────────────────────────────
  # 🔒 Cloud Run **Job** 은 URL 이 없다. Scheduler 는 Admin API 의 `:run` 을 OAuth 로 친다
  #    (서비스를 치는 tick 만 OIDC 다).
  job_schedules = {
    "grants-ingest" = {
      schedule         = var.grants_ingest_schedule
      attempt_deadline = "1800s"
      retry_count      = 2
      min_backoff      = "60s"
      max_backoff      = "600s"
    }
    "dossier-worker" = {
      schedule         = var.dossier_worker_schedule
      attempt_deadline = "1800s"
      retry_count      = 1
      min_backoff      = "60s"
      max_backoff      = "600s"
    }
    "observation-projection" = {
      schedule         = var.observation_schedule
      attempt_deadline = "1800s"
      retry_count      = 1
      min_backoff      = "60s"
      max_backoff      = "600s"
    }
    "automation-scheduler" = {
      schedule         = var.automation_schedule
      attempt_deadline = "600s"
      retry_count      = 1
      min_backoff      = "30s"
      max_backoff      = "300s"
    }
    "okf-ingest" = {
      schedule         = var.okf_ingest_schedule
      attempt_deadline = "1800s"
      retry_count      = 1
      min_backoff      = "60s"
      max_backoff      = "600s"
    }
    "okf-purge" = {
      schedule         = var.okf_purge_schedule
      attempt_deadline = "1800s"
      retry_count      = 1
      min_backoff      = "60s"
      max_backoff      = "600s"
    }
  }

  job_run_uri_prefix = "https://${var.region}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${var.project_id}/jobs"
}

# ── 서비스 ───────────────────────────────────────────────────────────────────
resource "google_cloud_run_v2_service" "shared_image" {
  # 🔒 Cloud Run 서비스에는 이 보호를 걸지 않는다. 이유가 둘이다.
  #
  #   첫째, **이 자원은 무상태다.** 데이터베이스와 달리 다시 만들어도 잃는 것이 없다.
  #   선언이 정본이고 이미지는 레지스트리에 있으므로, 재생성은 복구이지 손실이 아니다.
  #
  #   둘째, 켜 두면 **복구를 막는다.** 실측(2026-09-03): 시크릿이 늦게 채워져 revision 이
  #   실패로 굳은 서비스를 되살리려 했는데, 이 보호가 교체를 거부해 `terraform apply` 가
  #   *"cannot destroy service without setting deletion_protection=false"* 로 멈췄다.
  #   보호가 지키는 것은 없고 막는 것만 있었다.
  #
  # ⚠️ Cloud SQL 은 반대다. 거기서는 두 겹으로 켜 둔다(`modules/data/main.tf`).
  deletion_protection = false

  for_each = local.shared_image_services

  project          = var.project_id
  name             = "${var.service_prefix}-${each.key}"
  location         = var.region
  ingress          = each.value.ingress
  custom_audiences = each.value.custom_audiences

  template {
    service_account                  = each.value.service_account
    timeout                          = "${each.value.timeout_seconds}s"
    max_instance_request_concurrency = each.value.concurrency

    scaling {
      # scale-to-zero 를 유지한다. 파일럿 트래픽에서 상시 인스턴스는 비용만 든다.
      min_instance_count = 0
      max_instance_count = each.value.max_instances
    }

    vpc_access {
      network_interfaces {
        network    = var.network_id
        subnetwork = var.subnet_id
      }
      # 사설 대역만 VPC 로 보낸다. 외부 API 호출은 Cloud NAT 를 탄다.
      egress = "PRIVATE_RANGES_ONLY"
    }

    containers {
      # 🔒 한 값에서 파생된다. api 와 worker 가 다른 이미지를 쓰면 실행 digest 가 갈라진다.
      image   = var.image
      command = length(each.value.command) > 0 ? each.value.command : null
      args    = length(each.value.args) > 0 ? each.value.args : null

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = each.value.cpu
          memory = each.value.memory
        }
      }

      dynamic "env" {
        for_each = var.runtime_env
        content {
          name  = env.key
          value = env.value
        }
      }

      # 값이 아니라 참조다. 시크릿 본문은 Terraform state 에 들어가지 않는다.
      dynamic "env" {
        for_each = var.runtime_secret_refs
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
    }
  }

  lifecycle {
    # ⚠️ 이미지 태그는 배포 워크플로가 밀어 넣는다. 소유권 충돌이 해소되기 전까지
    #    Terraform 이 그것을 되돌리지 않게 한다. 해소 시 이 무시를 걷어낸다.
    ignore_changes = [template[0].containers[0].image]
  }
}

# web 은 별도 이미지를 쓴다. 실행 digest 계약에 참여하지 않으므로 공유할 이유가 없다.
resource "google_cloud_run_v2_service" "web" {
  # 🔒 Cloud Run 서비스에는 이 보호를 걸지 않는다. 이유가 둘이다.
  #
  #   첫째, **이 자원은 무상태다.** 데이터베이스와 달리 다시 만들어도 잃는 것이 없다.
  #   선언이 정본이고 이미지는 레지스트리에 있으므로, 재생성은 복구이지 손실이 아니다.
  #
  #   둘째, 켜 두면 **복구를 막는다.** 실측(2026-09-03): 시크릿이 늦게 채워져 revision 이
  #   실패로 굳은 서비스를 되살리려 했는데, 이 보호가 교체를 거부해 `terraform apply` 가
  #   *"cannot destroy service without setting deletion_protection=false"* 로 멈췄다.
  #   보호가 지키는 것은 없고 막는 것만 있었다.
  #
  # ⚠️ Cloud SQL 은 반대다. 거기서는 두 겹으로 켜 둔다(`modules/data/main.tf`).
  deletion_protection = false

  project  = var.project_id
  name     = "${var.service_prefix}-web"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = var.service_accounts["web"]

    scaling {
      min_instance_count = 0
      max_instance_count = var.web_max_instances
    }

    containers {
      image = var.web_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image]
  }
}

# ── 공개 접근 ────────────────────────────────────────────────────────────────
# 🔒 api 와 web 만 공개다. worker 는 절대 공개하지 않는다. 공개하면 자율 실행 루프를
#    누구나 발화시킬 수 있고, 앱 수준 인증이 뚫리면 그것이 유일한 방어가 된다.
resource "google_cloud_run_v2_service_iam_member" "public" {
  for_each = toset(["api"])

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.shared_image[each.value].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service_iam_member" "web_public" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.web.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# Scheduler 만 worker 를 부를 수 있다.
resource "google_cloud_run_v2_service_iam_member" "worker_scheduler_only" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.shared_image["worker"].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.service_accounts["tick"]}"
}

# ── Job ──────────────────────────────────────────────────────────────────────
resource "google_cloud_run_v2_job" "this" {
  for_each = local.jobs

  project  = var.project_id
  name     = "${var.service_prefix}-${each.key}"
  location = var.region

  template {
    task_count = 1

    template {
      service_account = each.value.service_account
      max_retries     = each.value.max_retries
      timeout         = "${each.value.timeout_seconds}s"

      vpc_access {
        network_interfaces {
          network    = var.network_id
          subnetwork = var.subnet_id
        }
        egress = "PRIVATE_RANGES_ONLY"
      }

      containers {
        image   = each.value.image
        command = ["python"]
        args    = each.value.args

        resources {
          limits = {
            cpu    = each.value.cpu
            memory = each.value.memory
          }
        }

        dynamic "env" {
          for_each = each.value.env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = each.value.secret_refs
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].template[0].containers[0].image]
  }
}

# Scheduler 신원만 Job 을 실행할 수 있다.
resource "google_cloud_run_v2_job_iam_member" "scheduler_invoker" {
  for_each = local.job_schedules

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.this[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.service_accounts["tick"]}"
}

# ── 자율 루프 구동 ───────────────────────────────────────────────────────────
# 🔴 대상이 api 가 아니라 **worker** 다 (D62-04). 이관 때 이 한 줄을 안 바꾸면 Scheduler 가
#    없어진 라우트를 계속 치고, 그 결과는 오류가 아니라 404 다. 404 는 재시도되지 않으므로
#    자율 루프가 **조용히 멈춘다**.
resource "google_cloud_scheduler_job" "tick" {
  project   = var.project_id
  region    = var.region
  name      = "${var.service_prefix}-tick"
  schedule  = var.tick_schedule
  time_zone = "Asia/Seoul"

  retry_config {
    retry_count          = 3
    min_backoff_duration = "10s"
    max_backoff_duration = "300s"
    max_doublings        = 3
  }

  attempt_deadline = "900s"

  http_target {
    uri         = "${google_cloud_run_v2_service.shared_image["worker"].uri}/tick"
    http_method = "POST"

    oidc_token {
      service_account_email = var.service_accounts["tick"]
      audience              = var.tick_audience
    }
  }
}

# ── 배치 구동 ────────────────────────────────────────────────────────────────
resource "google_cloud_scheduler_job" "job_trigger" {
  for_each = local.job_schedules

  project   = var.project_id
  region    = var.region
  name      = "${var.service_prefix}-${each.key}"
  schedule  = each.value.schedule
  time_zone = "Asia/Seoul"

  retry_config {
    retry_count          = each.value.retry_count
    min_backoff_duration = each.value.min_backoff
    max_backoff_duration = each.value.max_backoff
  }

  attempt_deadline = each.value.attempt_deadline

  http_target {
    uri         = "${local.job_run_uri_prefix}/${google_cloud_run_v2_job.this[each.key].name}:run"
    http_method = "POST"

    # 🔒 Job 은 OIDC 가 아니라 OAuth 다. 서비스가 아니라 Admin API 를 치기 때문이다.
    oauth_token {
      service_account_email = var.service_accounts["tick"]
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }
}
