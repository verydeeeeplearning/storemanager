locals {
  common_env = merge(var.runtime.env, {
    APP_ENV                      = "prod"
    GOOGLE_CLOUD_PROJECT         = var.project_id
    IDENTITY_PLATFORM_PROJECT_ID = var.project_id
    GCS_STORAGE_BUCKET           = "${var.project_id}-${local.prefix}-objects"
    SERVICE_VERSION              = var.runtime.service_version
    AGENT_SERVER_URL             = var.runtime.agent_server_url
    AGENT_REMOTE_EXECUTION       = tostring(local.execution_enabled)
    AGENT_REMOTE_PORTS           = tostring(local.execution_enabled)
    AGENT_REMOTE_STORE           = tostring(local.execution_enabled)
    LANGSMITH_TRACING            = "false"
    LANGSMITH_TRACING_V2         = "false"
    LANGCHAIN_TRACING            = "false"
    LANGCHAIN_TRACING_V2         = "false"
    STOREOS_TRACE_SINK           = "none"
  })
  api_env = merge(local.common_env, {
    AGENT_REMOTE_DISPATCH            = "false"
    DEEPSEEK_MODEL                   = local.plan.gcp.model_name
    DEEPSEEK_ALLOWED_MODELS          = local.plan.gcp.model_name
    DEEPSEEK_MAX_RETRIES             = "0"
    STOREOS_AGENT_MODEL_SCHEMAS_FILE = "/var/run/storeos/model-schemas.json"
  })
  dispatcher_env = merge(local.common_env, { AGENT_REMOTE_DISPATCH = tostring(local.execution_enabled) })
  jobs = merge(local.runtime_enabled && !local.component_trial ? {
    dispatcher = {
      args    = ["scripts/workers/run_agent_dispatcher.py"]
      env     = local.dispatcher_env
      secrets = local.dispatcher_secret_names
      timeout = "${local.plan.gcp.dispatcher_timeout_seconds}s"
      cpu     = tostring(local.plan.gcp.dispatcher_cpu)
      memory  = "${local.plan.gcp.dispatcher_memory_gib}Gi"
      account = "dispatcher"
    }
    } : {}, var.provision && var.runtime.migration_enabled ? {
    migrate = {
      args = ["scripts/db/migrate_storeos.py"]
      env = merge({ APP_ENV = "prod", STOREOS_PRODUCTION_MIGRATIONS = "1" }, local.component_trial ? {
        STOREOS_DEPLOYMENT_SCOPE = "nonlabor-cloud-trial"
        STOREOS_TRIAL_EXPIRES_AT = var.approval.expires_at
      } : {})
      secrets = local.migrate_secret_names
      timeout = "1200s"
      cpu     = "1"
      memory  = "1Gi"
      account = "migrate"
    }
  } : {})
}

resource "google_cloud_run_v2_service" "api" {
  count               = local.runtime_enabled ? 1 : 0
  project             = var.project_id
  name                = "${local.prefix}-api"
  location            = local.plan.gcp.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = !var.allow_cleanup
  labels              = local.labels
  template {
    service_account                  = local.account_emails.api
    timeout                          = "900s"
    max_instance_request_concurrency = 20
    scaling {
      min_instance_count = local.plan.gcp.api_min_instances
      max_instance_count = local.plan.gcp.api_max_instances
    }
    containers {
      image = var.runtime.image
      resources {
        limits   = { cpu = tostring(local.plan.gcp.api_cpu), memory = "${local.plan.gcp.api_memory_gib}Gi" }
        cpu_idle = true
      }
      dynamic "env" {
        for_each = local.api_env
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = local.api_secret_names
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.runtime[env.key].secret_id
              version = lookup(var.runtime.secret_versions, env.key, "1")
            }
          }
        }
      }
      dynamic "volume_mounts" {
        for_each = local.component_trial ? [] : [true]
        content {
          name       = "model-schemas"
          mount_path = "/var/run/storeos"
        }
      }
      startup_probe {
        initial_delay_seconds = 5
        period_seconds        = 10
        timeout_seconds       = 5
        failure_threshold     = 12
        http_get {
          path = "/healthz"
          port = 8080
        }
      }
    }
    dynamic "volumes" {
      for_each = local.component_trial ? [] : [true]
      content {
        name = "model-schemas"
        secret {
          secret = google_secret_manager_secret.runtime["MODEL_SCHEMAS_JSON"].secret_id
          items {
            version = lookup(var.runtime.secret_versions, "MODEL_SCHEMAS_JSON", "1")
            path    = "model-schemas.json"
          }
        }
      }
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.trial["trial"].name
        subnetwork = google_compute_subnetwork.trial["trial"].name
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.runtime, google_sql_database.trial]
}

# Cloud Run accepts transport; the application still verifies user JWT/internal tickets.
resource "google_cloud_run_v2_service_iam_member" "api_transport" {
  count    = local.runtime_enabled ? 1 : 0
  project  = var.project_id
  location = local.plan.gcp.region
  name     = google_cloud_run_v2_service.api[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_job" "trial" {
  for_each            = local.jobs
  project             = var.project_id
  name                = "${local.prefix}-${each.key}"
  location            = local.plan.gcp.region
  deletion_protection = !var.allow_cleanup
  labels              = local.labels
  template {
    task_count  = 1
    parallelism = 1
    template {
      service_account = local.account_emails[each.value.account]
      timeout         = each.value.timeout
      max_retries     = 0
      containers {
        image   = var.runtime.image
        command = ["python"]
        args    = each.value.args
        resources { limits = { cpu = each.value.cpu, memory = each.value.memory } }
        dynamic "env" {
          for_each = each.value.env
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = each.value.secrets
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = google_secret_manager_secret.runtime[env.key].secret_id
                version = lookup(var.runtime.secret_versions, env.key, "1")
              }
            }
          }
        }
      }
      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"
        network_interfaces {
          network    = google_compute_network.trial["trial"].name
          subnetwork = google_compute_subnetwork.trial["trial"].name
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.runtime, google_sql_database.trial]
}
