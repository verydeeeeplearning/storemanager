output "service_names" {
  description = "만든 Cloud Run 서비스 이름."
  value = merge(
    { for key, svc in google_cloud_run_v2_service.shared_image : key => svc.name },
    { web = google_cloud_run_v2_service.web.name },
  )
}

output "service_uris" {
  description = "서비스 URL. worker 는 내부 전용이라 외부에서 도달하지 않는다."
  value = merge(
    { for key, svc in google_cloud_run_v2_service.shared_image : key => svc.uri },
    { web = google_cloud_run_v2_service.web.uri },
  )
}

output "job_names" {
  description = "만든 Cloud Run Job 이름."
  value       = { for key, job in google_cloud_run_v2_job.this : key => job.name }
}

output "scheduler_names" {
  description = "만든 Cloud Scheduler Job 이름."
  value = concat(
    [google_cloud_scheduler_job.tick.name],
    [for key, job in google_cloud_scheduler_job.job_trigger : job.name],
  )
}
