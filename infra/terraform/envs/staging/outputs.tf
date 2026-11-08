output "trial_contract" {
  value = {
    environment             = "staging"
    project_id              = var.project_id
    region                  = local.plan.gcp.region
    expires_at              = var.approval.expires_at
    provisioning_enabled    = var.provision
    runtime_enabled         = local.runtime_enabled
    execution_enabled       = local.execution_enabled
    api_secret_names        = local.api_secret_names
    dispatcher_secret_names = local.dispatcher_secret_names
    manual_jobs             = keys(local.jobs)
    graph_scope             = local.plan.langsmith.graphs_declared
    boundary                = "Terraform definition/mock qualification only. No Cloud acceptance, automatic expiry deletion, or hard billing cap."
  }
}

output "api_origin" {
  value = try(google_cloud_run_v2_service.api[0].uri, null)
}

output "sql_private_ip" {
  value = try(google_sql_database_instance.trial["trial"].private_ip_address, null)
}

output "object_bucket" {
  value = try(google_storage_bucket.objects["trial"].name, null)
}
