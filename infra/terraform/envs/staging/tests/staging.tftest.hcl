# All runs plan with a mocked provider; no credentials, API contact or apply.
mock_provider "google" {
  override_during = plan
}

run "nonlabor_component_trial_has_no_business_execution_or_model_credentials" {
  command = plan
  override_resource {
    target          = google_service_account.runtime["api"]
    override_during = plan
    values = {
      email = "synthetic-api@storeos-synthetic-0001.iam.gserviceaccount.com"
      name  = "projects/storeos-synthetic-0001/serviceAccounts/synthetic-api@storeos-synthetic-0001.iam.gserviceaccount.com"
    }
  }
  variables {
    provision = true
    runtime = {
      enabled              = true, migration_enabled = true,
      image                = "asia-northeast3-docker.pkg.dev/storeos-synthetic-0001/storeos-stg/api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      service_version      = "synthetic-version", auth_review_ref = "synthetic-auth",
      migration_review_ref = "synthetic-migration", adapters_review_ref = "synthetic-component-ports"
      env = {
        STOREOS_DEPLOYMENT_SCOPE = "nonlabor-cloud-trial"
        STOREOS_TRIAL_EXPIRES_AT = var.approval.expires_at
      }
      secret_versions = {
        DATABASE_URL                 = "1", STOREOS_WORKSPACE_PROVISIONING_DSN = "1",
        STOREOS_AGENT_INTERNAL_TOKEN = "1", STOREOS_PHONE_HASH_PEPPER = "1",
        STOREOS_MIGRATION_DSN        = "1", STOREOS_APP_DSN = "1"
      }
    }
  }
  assert {
    condition     = !contains(keys(google_cloud_run_v2_job.trial), "dispatcher") && !output.trial_contract.execution_enabled && !contains(output.trial_contract.api_secret_names, "DEEPSEEK_API_KEY") && !contains(output.trial_contract.api_secret_names, "RUNTIME_ARTIFACT_MANIFEST_JSON") && contains(output.trial_contract.api_secret_names, "STOREOS_PHONE_HASH_PEPPER")
    error_message = "Component trial cannot create a dispatcher, open execution or masquerade as an Agent/model deployment."
  }
  assert {
    condition     = length(google_cloud_run_v2_service.api[0].template[0].volumes) == 0 && [for e in google_cloud_run_v2_job.trial["migrate"].template[0].template[0].containers[0].env : e.value if e.name == "STOREOS_DEPLOYMENT_SCOPE"] == ["nonlabor-cloud-trial"]
    error_message = "The API/migration scope must agree; missing model configuration is not replaced by a fake manifest."
  }
}

variables {
  project_id     = "storeos-synthetic-0001"
  project_number = "123456789012"
  approval = {
    gcp_contact     = true
    resource_create = true
    budget_ref      = "synthetic-budget-not-real-approval"
    trial_ref       = "synthetic-trial"
    expires_at      = timeadd(timestamp(), "90m")
  }
}

run "default_is_off" {
  command = plan
  assert {
    condition     = length(google_project_service.enabled) == 0 && length(google_sql_database_instance.trial) == 0 && length(google_cloud_run_v2_service.api) == 0 && length(google_cloud_run_v2_job.trial) == 0
    error_message = "Default configuration must not provision Cloud resources or start runtime."
  }
  assert {
    condition     = !output.trial_contract.execution_enabled && length(output.trial_contract.graph_scope) == 5
    error_message = "Remote execution stays off without reducing the product graph scope."
  }
  assert {
    condition     = length(google_project_iam_custom_role.signup_claims) == 0 && length(google_project_iam_member.signup_claims) == 0
    error_message = "Authentication write privileges are absent before reviewed runtime setup."
  }
}

run "missing_approvals" {
  command = plan
  variables {
    provision = true
    approval  = {}
  }
  expect_failures = [terraform_data.review]
}

run "missing_project" {
  command = plan
  variables {
    provision      = true
    project_id     = ""
    project_number = ""
  }
  expect_failures = [terraform_data.review]
}

run "expired_approval" {
  command = plan
  variables {
    provision = true
    approval = {
      gcp_contact = true, resource_create = true, budget_ref = "synthetic",
      trial_ref   = "synthetic-trial", expires_at = "2000-01-01T00:00:00Z"
    }
  }
  expect_failures = [terraform_data.review]
}

run "foundation_is_private_bounded_and_protected" {
  command = plan
  variables { provision = true }
  assert {
    condition     = google_sql_database_instance.trial["trial"].region == "asia-northeast3" && google_sql_database_instance.trial["trial"].settings[0].edition == "ENTERPRISE" && google_sql_database_instance.trial["trial"].settings[0].tier == "db-custom-1-3840" && !google_sql_database_instance.trial["trial"].settings[0].ip_configuration[0].ipv4_enabled && google_sql_database_instance.trial["trial"].settings[0].ip_configuration[0].ssl_mode == "ENCRYPTED_ONLY" && !google_sql_database_instance.trial["trial"].settings[0].disk_autoresize && google_sql_database_instance.trial["trial"].settings[0].disk_size == 20
    error_message = "State DB placement, TLS and cost envelope differ from the trial."
  }
  assert {
    condition     = google_sql_database_instance.trial["trial"].deletion_protection && google_sql_database_instance.trial["trial"].settings[0].deletion_protection_enabled && !google_storage_bucket.objects["trial"].force_destroy
    error_message = "Deletion and bucket content protections must default on."
  }
  assert {
    condition     = upper(google_storage_bucket.objects["trial"].location) == "ASIA-NORTHEAST3" && google_storage_bucket.objects["trial"].public_access_prevention == "enforced" && google_storage_bucket.objects["trial"].uniform_bucket_level_access
    error_message = "Result storage must be Seoul, private and managed through bucket IAM."
  }
  assert {
    condition     = !contains(output.trial_contract.api_secret_names, "STOREOS_SERVICE_DSN") && !contains(output.trial_contract.dispatcher_secret_names, "DEEPSEEK_API_KEY")
    error_message = "Public API must not enumerate tenants; dispatcher must not hold the model key."
  }
  assert {
    condition     = length(google_cloud_run_v2_service.api) == 0 && length(google_cloud_run_v2_job.trial) == 0 && length(google_service_account.runtime) == 3
    error_message = "Foundation setup must not deploy unqualified runtime or extra services."
  }
}

run "cleanup_needs_its_own_reference" {
  command = plan
  variables {
    provision     = true
    allow_cleanup = true
  }
  expect_failures = [terraform_data.review]
}

run "plain_secret_env_is_rejected" {
  command = plan
  variables {
    runtime = { env = { DATABASE_URL = "synthetic-non-credential-value" } }
  }
  expect_failures = [var.runtime]
}

run "unqualified_runtime_is_rejected" {
  command = plan
  variables {
    provision = true
    runtime = {
      enabled         = true
      image           = "asia-northeast3-docker.pkg.dev/storeos-synthetic-0001/storeos-stg/api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      service_version = "synthetic-version"
    }
  }
  expect_failures = [terraform_data.review]
}

run "reviewed_runtime_uses_the_same_image_and_separate_roles" {
  override_resource {
    target          = google_service_account.runtime["api"]
    override_during = plan
    values = {
      email = "synthetic-api@storeos-synthetic-0001.iam.gserviceaccount.com"
      name  = "projects/storeos-synthetic-0001/serviceAccounts/synthetic-api@storeos-synthetic-0001.iam.gserviceaccount.com"
    }
  }
  command = plan
  variables {
    provision = true
    runtime = {
      enabled              = true
      migration_enabled    = true
      image                = "asia-northeast3-docker.pkg.dev/storeos-synthetic-0001/storeos-stg/api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      service_version      = "synthetic-version"
      auth_review_ref      = "synthetic-auth"
      migration_review_ref = "synthetic-migration"
      adapters_review_ref  = "synthetic-adapters"
      env                  = { APP_ENV = "dev", AGENT_REMOTE_DISPATCH = "true", LANGSMITH_TRACING = "true" }
      secret_versions = {
        DATABASE_URL                 = "1", DEEPSEEK_API_KEY = "1", STOREOS_AGENT_EXECUTION_SIGNING_KEY = "1",
        STOREOS_AGENT_INTERNAL_TOKEN = "1", STOREOS_SERVICE_DSN = "1", RUNTIME_ARTIFACT_MANIFEST_JSON = "1",
        STOREOS_MIGRATION_DSN        = "1", STOREOS_APP_DSN = "1", STOREOS_WORKSPACE_PROVISIONING_DSN = "1", LAB01_TRUSTED_REVIEWER_KEYS_JSON = "1", MODEL_SCHEMAS_JSON = "1"
      }
    }
  }
  assert {
    condition     = google_cloud_run_v2_service.api[0].template[0].containers[0].image == google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].containers[0].image && google_cloud_run_v2_service.api[0].template[0].containers[0].image == google_cloud_run_v2_job.trial["migrate"].template[0].template[0].containers[0].image
    error_message = "API/dispatcher/migration must share one immutable image."
  }
  assert {
    condition     = google_cloud_run_v2_service.api[0].template[0].scaling[0].min_instance_count == 0 && google_cloud_run_v2_service.api[0].template[0].scaling[0].max_instance_count == 1
    error_message = "API instance limits must match the reviewed trial price scenario."
  }
  assert {
    condition     = google_cloud_run_v2_job.trial["dispatcher"].template[0].parallelism == 1 && google_cloud_run_v2_job.trial["dispatcher"].template[0].task_count == 1 && google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].max_retries == 0 && google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].timeout == "30s" && join("|", google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].containers[0].args) == "scripts/workers/run_agent_dispatcher.py"
    error_message = "Dispatcher must perform one bounded manual pass without retries."
  }
  assert {
    condition     = !contains([for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.name], "STOREOS_SERVICE_DSN") && !contains([for env in google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].containers[0].env : env.name], "DEEPSEEK_API_KEY") && [for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.value if env.name == "AGENT_REMOTE_DISPATCH"] == ["false"] && !output.trial_contract.execution_enabled
    error_message = "Runtime deployment does not grant execution or cross-process privileges."
  }
  assert {
    condition     = contains([for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.name], "STOREOS_WORKSPACE_PROVISIONING_DSN") && contains([for env in google_cloud_run_v2_job.trial["migrate"].template[0].template[0].containers[0].env : env.name], "STOREOS_WORKSPACE_PROVISIONING_DSN") && !contains([for env in google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].containers[0].env : env.name], "STOREOS_WORKSPACE_PROVISIONING_DSN")
    error_message = "Signup credential reaches the API and migration job only."
  }
  assert {
    condition     = toset(google_project_iam_custom_role.signup_claims["trial"].permissions) == toset(["firebaseauth.users.update"]) && google_project_iam_member.signup_claims["trial"].member == "serviceAccount:${google_service_account.runtime["api"].email}"
    error_message = "Only the API may write account claims, with the single required IAM permission."
  }
  assert {
    condition     = [for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.value if env.name == "APP_ENV"][0] == "prod" && [for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.value if env.name == "LANGSMITH_TRACING"][0] == "false"
    error_message = "Caller env must not weaken production guards or enable external tracing."
  }
}

run "migration_can_precede_api_qualification" {
  command = plan
  variables {
    provision = true
    runtime = {
      migration_enabled = true
      image             = "asia-northeast3-docker.pkg.dev/storeos-synthetic-0001/storeos-stg/api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      secret_versions   = { STOREOS_MIGRATION_DSN = "1", STOREOS_APP_DSN = "1", STOREOS_WORKSPACE_PROVISIONING_DSN = "1", LAB01_TRUSTED_REVIEWER_KEYS_JSON = "1" }
    }
  }
  assert {
    condition     = length(google_cloud_run_v2_service.api) == 0 && length(google_cloud_run_v2_job.trial) == 1 && google_cloud_run_v2_job.trial["migrate"].template[0].template[0].containers[0].args[0] == "scripts/db/migrate_storeos.py"
    error_message = "A reviewed image/DB credential must permit schema preparation before API/auth acceptance."
  }
}

run "public_subnet_is_rejected" {
  command = plan
  variables { subnet_cidr = "8.8.8.0/24" }
  expect_failures = [var.subnet_cidr]
}

run "storage_grants_follow_created_service_accounts" {
  command = plan
  variables { provision = true }
  override_resource {
    target          = google_service_account.runtime["api"]
    override_during = plan
    values = {
      email = "created-api@storeos-synthetic-0001.iam.gserviceaccount.com"
      name  = "projects/storeos-synthetic-0001/serviceAccounts/created-api@storeos-synthetic-0001.iam.gserviceaccount.com"
    }
  }
  override_resource {
    target          = google_service_account.runtime["dispatcher"]
    override_during = plan
    values = {
      email = "created-dispatcher@storeos-synthetic-0001.iam.gserviceaccount.com"
      name  = "projects/storeos-synthetic-0001/serviceAccounts/created-dispatcher@storeos-synthetic-0001.iam.gserviceaccount.com"
    }
  }
  assert {
    condition = alltrue([
      for role in ["api", "dispatcher"] :
      google_storage_bucket_iam_member.objects[role].member == "serviceAccount:${google_service_account.runtime[role].email}"
    ])
    error_message = "Object IAM must reference each created service account; a guessed email loses the creation dependency."
  }
}

run "cloud_sql_catalog_verification_is_admin_only" {
  command = plan
  variables { provision = true }
  assert {
    condition = lookup({
      for flag in google_sql_database_instance.trial["trial"].settings[0].database_flags : flag.name => flag.value
      }, "cloudsql.pg_authid_select_role", "") == "postgres" && lookup({
      for flag in google_sql_database_instance.trial["trial"].settings[0].database_flags : flag.name => flag.value
    }, "password_encryption", "") == "scram-sha-256"
    error_message = "The managed migration administrator must verify SCRAM without exposing password catalogs to app or dispatcher roles."
  }
}

run "secret_values_cannot_be_versions" {
  command = plan
  variables { runtime = { secret_versions = { DATABASE_URL = "not-a-numeric-version" } } }
  expect_failures = [var.runtime]
}

run "execution_needs_its_own_qualification" {
  command = plan
  variables { runtime = { execution_enabled = true } }
  expect_failures = [terraform_data.review]
}

run "approval_is_not_an_unlimited_window" {
  command = plan
  variables {
    provision = true
    approval = {
      gcp_contact = true, resource_create = true, budget_ref = "synthetic",
      trial_ref   = "synthetic-trial", expires_at = timeadd(timestamp(), "3h")
    }
  }
  expect_failures = [terraform_data.review]
}

run "approved_cleanup_unlocks_only_trial_protections" {
  command = plan
  variables {
    provision     = true
    allow_cleanup = true
    approval = {
      gcp_contact = true, resource_create = true, budget_ref = "synthetic",
      trial_ref   = "synthetic-trial", expires_at = timeadd(timestamp(), "90m"), cleanup_ref = "synthetic-cleanup"
    }
  }
  assert {
    condition     = !google_sql_database_instance.trial["trial"].deletion_protection && !google_sql_database_instance.trial["trial"].settings[0].deletion_protection_enabled && !google_storage_bucket.objects["trial"].force_destroy
    error_message = "Cleanup needs separate approval and must not force-delete object contents."
  }
}

run "qualified_execution_keeps_public_dispatch_off" {
  command = plan
  variables {
    provision = true
    runtime = {
      enabled                 = true
      execution_enabled       = true
      image                   = "asia-northeast3-docker.pkg.dev/storeos-synthetic-0001/storeos-stg/api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      service_version         = "synthetic-version"
      auth_review_ref         = "synthetic-auth"
      migration_review_ref    = "synthetic-migration"
      adapters_review_ref     = "synthetic-adapters"
      execution_review_ref    = "synthetic-execution"
      model_budget_review_ref = "synthetic-model-budget"
      agent_server_url        = "https://synthetic-plan76.apac.langgraph.app"
      secret_versions = {
        DATABASE_URL                 = "1", DEEPSEEK_API_KEY = "1", STOREOS_AGENT_EXECUTION_SIGNING_KEY = "1",
        STOREOS_AGENT_INTERNAL_TOKEN = "1", STOREOS_SERVICE_DSN = "1", RUNTIME_ARTIFACT_MANIFEST_JSON = "1",
        STOREOS_MIGRATION_DSN        = "1", STOREOS_APP_DSN = "1", STOREOS_WORKSPACE_PROVISIONING_DSN = "1", LAB01_TRUSTED_REVIEWER_KEYS_JSON = "1", MODEL_SCHEMAS_JSON = "1"
      }
    }
  }
  assert {
    condition     = output.trial_contract.execution_enabled && [for env in google_cloud_run_v2_service.api[0].template[0].containers[0].env : env.value if env.name == "AGENT_REMOTE_DISPATCH"][0] == "false" && [for env in google_cloud_run_v2_job.trial["dispatcher"].template[0].template[0].containers[0].env : env.value if env.name == "AGENT_REMOTE_DISPATCH"][0] == "true"
    error_message = "Only the dispatcher may enumerate and dispatch even when remote execution is qualified."
  }
}
