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
      # 🔴 **항목마다 따로 적는다.** 예전에는 모든 서비스가 `var.runtime_secret_refs` 를
      #    통째로 받았는데, 그러면 제어 서비스를 더하는 순간 그것도 제품 시크릿 18개를
      #    전부 마운트하게 된다. 프로세스를 나눈 이유가 사라지는 자리다.
      env         = var.runtime_env
      secret_refs = var.runtime_secret_refs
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
      env              = var.runtime_env
      secret_refs      = var.runtime_secret_refs
    }
    # 🔴 **샌드박스 제어 서비스는 제품 시크릿을 하나도 받지 않는다** (PLAN_65 Phase 4).
    #    이 서비스는 신뢰할 수 없는 코드의 실행을 지휘한다. 제품 자격증명이 같은 프로세스에
    #    있으면, 그 코드가 무언가를 얻었을 때 테넌트 데이터가 같은 자리에 있다. 원장 DSN 도
    #    제품 `app` 역할이 아니라 전용 역할 `sandbox_control` 의 것이다(마이그레이션 0107).
    "sandbox-control" = {
      command = ["uvicorn"]
      args = [
        "src.infrastructure.api.sandbox_control_main:app",
        "--host", "0.0.0.0",
        "--port", "8080",
      ]
      # 🔒 외부에서 도달할 수 없다. 부르는 쪽은 api 와 worker 뿐이다.
      ingress          = "INGRESS_TRAFFIC_INTERNAL_ONLY"
      max_instances    = var.sandbox_control_max_instances
      concurrency      = 8
      service_account  = var.service_accounts["sandbox_control"]
      cpu              = "1"
      memory           = "1Gi"
      timeout_seconds  = 900
      custom_audiences = []
      env              = var.sandbox_control_env
      secret_refs = {
        SANDBOX_CONTROL_SHARED_SECRET = var.named_secret_ids["sandbox_control_secret"]
        SANDBOX_CONTROL_DATABASE_URL  = var.named_secret_ids["sandbox_control_dsn"]
      }
    }
  }

  # ── Job ───────────────────────────────────────────────────────────────────
  # 🔒 `max_retries = 0` 인 셋(migrate·checkpointer-setup·runtime-bootstrap)은 스키마를
  #    바꾼다. 실패한 마이그레이션을 자동 재시도하면 부분 적용 위에 다시 적용하게 된다.
  jobs = {
    "migrate" = {
      image           = var.image
      command         = ["python"]
      service_account = var.service_accounts["migrate"]
      args            = ["scripts/db/migrate_storeos.py"]
      cpu             = "1"
      memory          = "1Gi"
      max_retries     = 0
      timeout_seconds = 1200
      env             = var.migration_env
      secret_refs = {
        STOREOS_MIGRATION_DSN              = var.named_secret_ids["migration_dsn"]
        STOREOS_APP_DSN                    = var.named_secret_ids["app_dsn"]
        STOREOS_WORKSPACE_PROVISIONING_DSN = var.named_secret_ids["workspace_dsn"]
        LAB01_TRUSTED_REVIEWER_KEYS_JSON   = var.named_secret_ids["lab_review_keys"]
      }
    }
    "checkpointer-setup" = {
      image           = var.image
      command         = ["python"]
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
      command         = ["python"]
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
      command         = ["python"]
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
      command         = ["python"]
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
      command         = ["python"]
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
      command         = ["python"]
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
      command         = ["python"]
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
    # 🔴 **샌드박스 러너 — 이 Job 안에서 신뢰할 수 없는 코드가 돈다** (PLAN_65 Phase 4).
    #
    #    제어 서비스가 `overrides.args` 로 argv 를 실행마다 넘기므로, 러너 진입점은
    #    `command` 에 고정된다. Job 정의 자체를 고치는 방식이었다면 동시에 도는 다른
    #    실행이 남의 인자를 물려받는다.
    #
    # 🔒 **시크릿을 하나도 주지 않고, 신원도 따로 쓴다.** Cloud Run 태스크 안에서는
    #    메타데이터 서버가 도달 가능하므로 실행된 코드가 이 Job 의 서비스 계정 토큰을
    #    얻을 수 있다. 그 계정이 가진 것은 샌드박스 출력 버킷 쓰기 하나뿐이며, 그 버킷에는
    #    이 실행이 만든 것 외에 아무것도 없다.
    #
    # 🔴 **재시도 0.** 재시도는 같은 요청을 두 번 실행하는데 원장은 그것을 한 번으로 본다.
    "sandbox-runner" = {
      image           = var.image
      service_account = var.service_accounts["sandbox_runner"]
      command         = ["python", "/app/scripts/workers/run_sandbox_task.py"]
      args            = []
      cpu             = "1"
      memory          = "2Gi"
      max_retries     = 0
      timeout_seconds = 900
      env = {
        APP_ENV = "prod"
        # ⚠️ Job 시한(900s)보다 짧아야 한다. 같거나 길면 Cloud Run 이 먼저 태스크를 끊고,
        #    러너는 매니페스트를 남기지 못한다 - 그러면 시한 초과가 **판정 없음**이 된다.
        SANDBOX_TASK_TIMEOUT_SECONDS = "870"
        SANDBOX_OUTPUT_BUCKET        = var.sandbox_output_bucket
        GOOGLE_CLOUD_PROJECT         = var.project_id
      }
      secret_refs = {}
    }
    "okf-purge" = {
      image           = var.okf_image
      command         = ["python"]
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
        for_each = each.value.env
        content {
          name  = env.key
          value = env.value
        }
      }

      # 값이 아니라 참조다. 시크릿 본문은 Terraform state 에 들어가지 않는다.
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

  lifecycle {
    # 🔴 **컨테이너 안쪽은 배포 워크플로가 소유한다.** 이미지만 그런 것이 아니라 env 도
    #    같다. 근거는 취향이 아니라 측정이다(2026-09-03).
    #
    #    `RUNTIME_ARTIFACT_MANIFEST_JSON` 은 `src/` 트리와 Dockerfile 을 해시해 **빌드
    #    시점에** 만들어진다(`backend-deploy.yml:225`). Terraform 은 그 값을 계산할 수
    #    없고, 그 값이 없으면 `APP_ENV=prod` 조립이 거부된다(`composition.py:101`).
    #    따라서 **Terraform 만으로는 부팅 가능한 리비전이 원리적으로 나올 수 없다.**
    #    같은 이유로 `SERVICE_VERSION`·`RUNTIME_CANARY_SALT_VERSION`(둘 다 `${GITHUB_SHA}`)
    #    과 `OUTBOX_DISPATCH_ENDPOINT`(배포된 서비스 URL 에서 파생)도 선언으로 잡지 못한다.
    #
    # ⚠️ **이것이 없으면 Terraform 이 파괴적이다.** Cloud Run 은 `--set-env-vars` 도 이
    #    리소스도 **집합 전체를 치환**한다. 워크플로가 한 줄에 싣는 것이 41개
    #    (`backend-deploy.yml:642`)인데 여기 선언은 28개라, 적용하는 순간 나머지가
    #    사라지고 서비스가 부팅을 멈춘다. 나중에 돈 쪽이 이긴다.
    #
    # 🔒 그래서 아래 `env` 블록은 **부트스트랩 씨앗**이지 런타임 정본이 아니다. 런타임
    #    정본은 워크플로이고, 그것을 지키는 센서는
    #    `test/unit/deploy/test_deploy_covers_prod_requirements.py` 다.
    #
    # 🔴 **D62-12 가 예정한 방향과 반대다.** 그 결정은 *"워크플로는 빌드·push 까지만 하고
    #    리소스 수렴은 terraform apply 가 맡는다"* 였는데, 그 전제는 manifest 가 빌드
    #    산물이라는 것을 재기 전에 쓴 것이다. 측정이 그 전제를 반증했으므로 경계는
    #    **리소스는 Terraform, 컨테이너 안쪽은 워크플로**로 갈라진다.
    ignore_changes = [
      template[0].containers[0].image,
      template[0].containers[0].env,
    ]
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
    # ⚠️ 이미지 태그는 배포 워크플로가 밀어 넣는다. 소유권 충돌이 해소되기 전까지
    #    Terraform 이 그것을 되돌리지 않게 한다. 해소 시 이 무시를 걷어낸다.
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
  role     = "roles/run.invoker"
  member   = "allUsers"

  # 🔴 **서비스 리소스를 참조하지 않고 이름을 짓는다.** 참조하면 암묵적 의존이 생기고,
  #    서비스 수렴이 실패하는 동안 이 바인딩도 **함께 건너뛰어진다.**
  #
  #    실측(2026-09-03): 시크릿 5개가 비어 revision 이 healthy 가 되지 못하자
  #    `terraform apply` 가 서비스에서 멈췄고, 그 바람에 api 의 IAM 정책이 계속 비어
  #    있었다(`get-iam-policy` 가 `{"etag"}` 뿐). 즉 **앱이 떠도 아무도 호출할 수 없는
  #    상태**가 컨테이너 문제 뒤에 가려져 있었다.
  #
  # 🔒 경계로 보면 이쪽이 옳다. 위 `lifecycle` 주석이 갈라 둔 대로 **IAM 은 리소스
  #    경계(Terraform), 컨테이너 건강은 워크플로**다. 호출 권한이 컨테이너의 부팅
  #    여부에 인질로 잡힐 이유가 없다.
  #
  # ⚠️ 대가는 오타를 늦게 안다는 것이다. 서비스가 없으면 이 바인딩은 적용 시점에
  #    *"resource not found"* 로 실패한다 — 조용히 넘어가지는 않는다.
  name = "${var.service_prefix}-${each.value}"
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
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.service_accounts["tick"]}"

  # 🔒 위 `public` 과 같은 이유로 서비스 리소스를 참조하지 않는다. 호출 권한이 컨테이너의
  #    부팅 여부에 인질로 잡히면, 컨테이너가 나은 뒤에도 권한이 없어 자율 루프가 401 로
  #    멈춘다 — 그리고 그 401 은 재시도 뒤 조용히 사라진다.
  name = "${var.service_prefix}-worker"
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
        image = each.value.image
        # 🔴 진입점을 **항목이 정한다.** 샌드박스 러너는 `args` 를 실행마다 재정의로 받으므로
        #    (신뢰할 수 없는 argv 가 거기 온다), 러너 스크립트는 `command` 에 고정돼야 한다.
        #    여기 `["python"]` 을 박아 두면 러너의 진입점이 argv 첫 칸에 밀려 사라진다.
        command = each.value.command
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
  role     = "roles/run.invoker"

  # 🔒 Job 리소스를 참조하지 않는다. 위 두 바인딩과 같은 이유다 — Job 하나가 시크릿
  #    부재로 수렴하지 못하면, 참조가 있는 한 **다른 Job 들의 호출 권한까지 함께**
  #    건너뛰어진다. Job 이름은 전부 `${var.service_prefix}-${each.key}` 로 파생된다.
  name   = "${var.service_prefix}-${each.key}"
  member = "serviceAccount:${var.service_accounts["tick"]}"
}

# 🔒 러너 Job 을 부를 수 있는 신원은 **제어 서비스 하나뿐**이다. Scheduler 는 이 Job 을
#    치지 않는다 - 주기 실행이 아니라 요청에 따라 도는 Job 이기 때문이다.
resource "google_cloud_run_v2_job_iam_member" "sandbox_control_invoker" {
  project  = var.project_id
  location = var.region
  role     = "roles/run.invoker"

  name   = "${var.service_prefix}-sandbox-runner"
  member = "serviceAccount:${var.service_accounts["sandbox_control"]}"
}

# 🔒 제어 서비스는 내부 전용이며, 부르는 쪽은 api 와 worker 뿐이다. 공개로 열면 이 서비스가
#    인터넷에서 도달 가능한 **임의 코드 실행 요청 표면**이 된다.
resource "google_cloud_run_v2_service_iam_member" "sandbox_control_callers" {
  for_each = toset(["api", "worker"])

  project  = var.project_id
  location = var.region
  role     = "roles/run.invoker"

  name   = "${var.service_prefix}-sandbox-control"
  member = "serviceAccount:${var.service_accounts[each.value]}"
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
