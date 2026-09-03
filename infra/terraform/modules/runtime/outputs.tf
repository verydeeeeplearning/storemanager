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

# 🔴 아래 셋은 **배포 워크플로가 읽는 GitHub 변수의 원본**이다 (2026-09-03).
#
#    실측에서 그 변수 27개 중 25개가 비어 있었고, 그 때문에 배포 워크플로는 첫 단계에서
#    죽는다. 값을 손으로 옮겨 적으면 두 번째 목록이 생기고 언젠가 갈라지므로, 여기서
#    파생시켜 `scripts/ops/emit_github_variables.py` 가 그대로 내보내게 한다.
#
# ⚠️ 손으로 적은 값과 여기 선언이 어긋나면 증상이 원인을 닮지 않는다. 예를 들어
#    스케줄 하나가 틀리면 배포는 성공하고 그 Job 만 다른 시각에 돌며, 그 차이는 며칠 뒤
#    데이터에서만 보인다.

output "job_schedules" {
  description = "Job 이름에서 cron 표현으로의 지도. Scheduler 선언과 같은 출처를 쓴다."
  value       = { for key, cfg in local.job_schedules : key => cfg.schedule }
}

output "tick_schedule" {
  description = "자율 루프 tick 의 cron 표현."
  value       = var.tick_schedule
}

output "runtime_secret_map" {
  description = <<-EOT
    `gcloud run deploy --set-secrets` 가 그대로 받는 문자열.

    🔒 `ENV=시크릿ID:latest` 를 쉼표로 잇는다. 이 형식은 gcloud 계약이므로 여기서 만들어
    내보내야 워크플로가 다시 조립하지 않는다.
  EOT
  value = join(",", [
    for env_name in sort(keys(var.runtime_secret_refs)) :
    "${env_name}=${var.runtime_secret_refs[env_name]}:latest"
  ])
}
