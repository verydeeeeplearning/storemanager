locals {
  # One reviewed size/placement contract, shared with the offline cost checker.
  plan    = jsondecode(file("${path.module}/../../../../deploy/langsmith/staging-plan.json"))
  prefix  = local.plan.gcp.service_prefix
  labels  = { environment = "staging", managed-by = "terraform", trial = var.approval.trial_ref }
  enabled = var.provision ? { trial = true } : {}
  services = var.provision ? toset([
    "artifactregistry.googleapis.com", "compute.googleapis.com", "iam.googleapis.com",
    "iamcredentials.googleapis.com", "run.googleapis.com", "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com", "sqladmin.googleapis.com", "storage.googleapis.com",
  ]) : toset([])
  accounts = var.provision ? toset(["api", "dispatcher", "migrate"]) : toset([])
  account_emails = {
    for role in ["api", "dispatcher", "migrate"] :
    role => "${local.prefix}-${role}@${var.project_id}.iam.gserviceaccount.com"
  }
  component_trial = lookup(var.runtime.env, "STOREOS_DEPLOYMENT_SCOPE", "full") == "nonlabor-cloud-trial"
  api_secret_names = local.component_trial ? toset([
    "DATABASE_URL", "STOREOS_WORKSPACE_PROVISIONING_DSN", "STOREOS_AGENT_INTERNAL_TOKEN", "STOREOS_PHONE_HASH_PEPPER"
  ]) : toset(concat(local.plan.secret_env_names.api, ["RUNTIME_ARTIFACT_MANIFEST_JSON"]))
  dispatcher_secret_names = toset(concat(local.plan.secret_env_names.dispatcher, ["RUNTIME_ARTIFACT_MANIFEST_JSON"]))
  migrate_secret_names = local.component_trial ? toset([
    "STOREOS_MIGRATION_DSN", "STOREOS_APP_DSN", "STOREOS_WORKSPACE_PROVISIONING_DSN"
  ]) : toset(["STOREOS_MIGRATION_DSN", "STOREOS_APP_DSN", "STOREOS_WORKSPACE_PROVISIONING_DSN", "LAB01_TRUSTED_REVIEWER_KEYS_JSON"])
  secret_names = setunion(local.api_secret_names, local.dispatcher_secret_names, local.migrate_secret_names, toset(["MODEL_SCHEMAS_JSON"]))
  secret_access = merge(
    { for name in local.api_secret_names : "api:${name}" => { role = "api", secret = name } },
    { for name in local.dispatcher_secret_names : "dispatcher:${name}" => { role = "dispatcher", secret = name } },
    { for name in local.migrate_secret_names : "migrate:${name}" => { role = "migrate", secret = name } },
    local.component_trial ? {} : { "api:MODEL_SCHEMAS_JSON" = { role = "api", secret = "MODEL_SCHEMAS_JSON" } },
  )
  required_runtime_secrets = local.component_trial ? setunion(local.api_secret_names, local.migrate_secret_names) : local.secret_names
  runtime_enabled          = var.provision && var.runtime.enabled
  execution_enabled        = local.runtime_enabled && var.runtime.execution_enabled
  runtime_image_valid      = can(regex("^asia-northeast3-docker\\.pkg\\.dev/${var.project_id}/${local.prefix}/[^@]+@sha256:[a-f0-9]{64}$", var.runtime.image))
}

# Preconditions stop apply, but are NOT a network sandbox for real provider plan.
# Before contact approval use only init -backend=false, validate and mocked tests.
resource "terraform_data" "review" {
  input = { project = var.project_id, project_number = var.project_number, trial = var.approval.trial_ref, expires_at = var.approval.expires_at }
  lifecycle {
    precondition {
      condition = !local.component_trial || (
        !var.runtime.execution_enabled &&
        lookup(var.runtime.env, "STOREOS_TRIAL_EXPIRES_AT", "") == var.approval.expires_at &&
        alltrue([for flag in ["F03_SCHEDULE_CYCLES", "F03_VACANCY_COORDINATION", "F04_ATTENDANCE_CORRECTIONS", "F04_PAYROLL_CLOSE_READ", "AGENT_MANAGER_CONVERSATION"] : contains(["", "false", "off", "0"], lower(lookup(var.runtime.env, flag, "")))])
      )
      error_message = "The nonlabor component trial shares the approved deadline and cannot enable labor or Agent execution."
    }
    precondition {
      condition = !var.provision || (
        var.project_id != "" && var.project_number != "" && var.approval.gcp_contact &&
        var.approval.resource_create && trimspace(var.approval.budget_ref) != "" &&
        can(regex("^[a-z0-9][a-z0-9-]{0,40}$", var.approval.trial_ref)) &&
        try(timecmp(var.approval.expires_at, plantimestamp()) > 0 &&
        timecmp(var.approval.expires_at, timeadd(plantimestamp(), "2h")) <= 0, false)
      )
      error_message = "New project, contact/resource/budget approvals and a future trial expiry within two hours are required."
    }
    precondition {
      condition     = !var.allow_cleanup || (var.provision && trimspace(var.approval.cleanup_ref) != "")
      error_message = "Unlock deletion only for this approved trial with its cleanup approval reference."
    }
    precondition {
      condition = !var.runtime.migration_enabled || (var.provision && local.runtime_image_valid &&
        alltrue([for name in local.migrate_secret_names : can(regex("^[1-9][0-9]*$", lookup(var.runtime.secret_versions, name, "")))])
      )
      error_message = "Migration can precede API deployment but still requires the pinned image and its own numeric secret versions."
    }
    precondition {
      condition = !var.runtime.enabled || (var.provision &&
        local.runtime_image_valid &&
        trimspace(var.runtime.service_version) != "" && trimspace(var.runtime.auth_review_ref) != "" &&
        trimspace(var.runtime.migration_review_ref) != "" && trimspace(var.runtime.adapters_review_ref) != "" &&
        alltrue([for name in local.required_runtime_secrets : can(regex("^[1-9][0-9]*$", lookup(var.runtime.secret_versions, name, "")))])
      )
      error_message = "Runtime needs one digest-pinned image, reviewed auth/migrations/adapters and every numeric secret version."
    }
    precondition {
      condition = !var.runtime.execution_enabled || (local.runtime_enabled &&
        can(regex("^https://[a-z0-9-]+\\.apac\\.langgraph\\.app$", var.runtime.agent_server_url)) &&
        trimspace(var.runtime.execution_review_ref) != "" && trimspace(var.runtime.model_budget_review_ref) != ""
      )
      error_message = "Remote execution needs its real APAC deployment and separate execution/model-budget qualification references."
    }
    precondition {
      condition = (local.plan.environment == "staging" && local.plan.gcp.region == "asia-northeast3" &&
        !local.plan.gcp.knowledge_plane_vm_in_first_trial && !local.plan.gcp.legacy_cloud_run_web_included &&
        local.plan.controls.synthetic_only && !local.plan.controls.external_payments_and_messages &&
      local.plan.gcp.api_min_instances == 0 && local.plan.gcp.api_max_instances == 1)
      error_message = "Only the reviewed synthetic Seoul trial without legacy web/KP VM is supported."
    }
  }
}

resource "google_project_service" "enabled" {
  for_each                   = local.services
  project                    = var.project_id
  service                    = each.key
  disable_on_destroy         = false
  disable_dependent_services = false
  depends_on                 = [terraform_data.review]
}

resource "google_service_account" "runtime" {
  for_each     = local.accounts
  project      = var.project_id
  account_id   = "${local.prefix}-${each.key}"
  display_name = "Store OS staging ${each.key}"
  depends_on   = [google_project_service.enabled]
}

resource "google_compute_network" "trial" {
  for_each                = local.enabled
  project                 = var.project_id
  name                    = local.prefix
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
  depends_on              = [google_project_service.enabled]
}

resource "google_compute_subnetwork" "trial" {
  for_each                 = local.enabled
  project                  = var.project_id
  name                     = local.prefix
  region                   = local.plan.gcp.region
  network                  = google_compute_network.trial[each.key].id
  ip_cidr_range            = var.subnet_cidr
  private_ip_google_access = true
}

resource "google_compute_global_address" "sql_range" {
  for_each      = local.enabled
  project       = var.project_id
  name          = "${local.prefix}-sql"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.trial[each.key].id
}

resource "google_service_networking_connection" "sql" {
  for_each                = local.enabled
  network                 = google_compute_network.trial[each.key].id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.sql_range[each.key].name]
}

resource "google_sql_database_instance" "trial" {
  for_each            = local.enabled
  project             = var.project_id
  name                = "${local.prefix}-state"
  region              = local.plan.gcp.region
  database_version    = "POSTGRES_16"
  deletion_protection = !var.allow_cleanup
  settings {
    edition                     = "ENTERPRISE"
    tier                        = local.plan.gcp.sql_tier
    availability_type           = "ZONAL"
    disk_type                   = "PD_SSD"
    disk_size                   = local.plan.gcp.sql_disk_gib
    disk_autoresize             = false
    deletion_protection_enabled = !var.allow_cleanup
    user_labels                 = local.labels
    # Cloud SQL's postgres administrator is not a PostgreSQL superuser. The
    # migration job verifies the SCRAM hash; app never receives catalog access.
    database_flags {
      name  = "cloudsql.pg_authid_select_role"
      value = "postgres"
    }
    database_flags {
      name  = "password_encryption"
      value = "scram-sha-256"
    }
    ip_configuration {
      ipv4_enabled    = false
      private_network = google_compute_network.trial[each.key].id
      ssl_mode        = "ENCRYPTED_ONLY"
    }
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 1
      start_time                     = "17:00"
      backup_retention_settings { retained_backups = 1 }
    }
  }
  depends_on = [google_service_networking_connection.sql]
}

resource "google_sql_database" "trial" {
  for_each = local.enabled
  project  = var.project_id
  instance = google_sql_database_instance.trial[each.key].name
  name     = "storeos"
}

resource "google_storage_bucket" "objects" {
  for_each                    = local.enabled
  project                     = var.project_id
  name                        = "${var.project_id}-${local.prefix}-objects"
  location                    = local.plan.gcp.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels
  versioning { enabled = true }
}

resource "google_storage_bucket_iam_member" "objects" {
  for_each = var.provision ? toset(["api", "dispatcher"]) : toset([])
  bucket   = google_storage_bucket.objects["trial"].name
  role     = "roles/storage.objectAdmin"
  member   = "serviceAccount:${google_service_account.runtime[each.key].email}"
}

resource "google_service_account_iam_member" "api_signer" {
  for_each           = local.enabled
  service_account_id = google_service_account.runtime["api"].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${local.account_emails.api}"
}

# Enabled only after the runtime's explicit authentication review. No user list,
# creation, deletion, or broad Firebase admin role is granted to either worker.
resource "google_project_iam_custom_role" "signup_claims" {
  for_each    = local.runtime_enabled ? local.enabled : {}
  project     = var.project_id
  role_id     = "${replace(local.prefix, "-", "_")}_workspace_claims"
  title       = "Store OS workspace claims"
  description = "Write the verified signup subject's tenant claims."
  permissions = ["firebaseauth.users.update"]
}

resource "google_project_iam_member" "signup_claims" {
  for_each = local.runtime_enabled ? local.enabled : {}
  project  = var.project_id
  role     = google_project_iam_custom_role.signup_claims[each.key].name
  member   = "serviceAccount:${google_service_account.runtime["api"].email}"
}

resource "google_artifact_registry_repository" "images" {
  for_each      = local.enabled
  project       = var.project_id
  location      = local.plan.gcp.region
  repository_id = local.prefix
  format        = "DOCKER"
  labels        = local.labels
  depends_on    = [google_project_service.enabled]
}

resource "google_secret_manager_secret" "runtime" {
  for_each  = var.provision ? local.secret_names : toset([])
  project   = var.project_id
  secret_id = "${local.prefix}-${lower(replace(each.key, "_", "-"))}"
  replication {
    user_managed {
      replicas { location = local.plan.gcp.region }
    }
  }
  labels     = local.labels
  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each   = var.provision ? local.secret_access : {}
  project    = var.project_id
  secret_id  = google_secret_manager_secret.runtime[each.value.secret].secret_id
  role       = "roles/secretmanager.secretAccessor"
  member     = "serviceAccount:${local.account_emails[each.value.role]}"
  depends_on = [google_service_account.runtime]
}
