output "project_id" {
  description = "이 환경이 관리하는 프로젝트."
  value       = var.project_id
}

output "enabled_services" {
  description = "활성화된 API 목록. 배포 전 점검에서 실제 상태와 대조한다."
  value       = sort([for service in google_project_service.enabled : service.service])
}

output "service_account_emails" {
  description = "역할 키에서 서비스 계정 주소로의 지도. 배포 워크플로가 이 값을 쓴다."
  value       = module.identity.service_account_emails
}

output "workload_identity_provider" {
  description = "GitHub Actions 가 쓸 공급자 전체 이름. 저장소 변수 GCP_WORKLOAD_IDENTITY_PROVIDER 에 넣는다."
  value       = module.identity.workload_identity_provider
}

output "image_repository_url" {
  description = "이미지 참조의 접두사."
  value       = module.registry.repository_url
}

output "secret_ids" {
  description = "만들어진 시크릿 항목 ID 목록. 값은 여기에 없다."
  value       = module.secrets.secret_ids
}

output "sql_connection_name" {
  description = "Cloud SQL 연결 이름."
  value       = module.data.primary_connection_name
}

# 🔒 DSN 은 출력하지 않는다. 출력하면 state 와 CI 로그 양쪽에 남는다.
#    런타임은 Secret Manager 에서 읽는다.
output "knowledge_plane_internal_ip" {
  description = "지식 플레인 DB 내부 IP. 접속 문자열 자체는 시크릿에 있다."
  value       = module.data.knowledge_plane_internal_ip
}

output "runtime_service_uris" {
  description = "Cloud Run 서비스 URL. worker 는 내부 전용이라 외부에서 도달하지 않는다."
  value       = module.runtime.service_uris
}

output "runtime_job_names" {
  description = "Cloud Run Job 이름 9종."
  value       = module.runtime.job_names
}

output "runtime_scheduler_names" {
  description = "Cloud Scheduler Job 이름 7종."
  value       = sort(module.runtime.scheduler_names)
}

output "alert_topic_id" {
  description = "알림이 나가는 Pub/Sub 토픽. Phase 5 의 ops-relay 가 구독한다."
  value       = module.observability.alert_topic_id
}

output "observability_metric_names" {
  description = "만든 로그 기반 지표 이름."
  value       = module.observability.metric_names
}

output "observability_alert_policies" {
  description = "만든 알림 정책 표시 이름."
  value       = module.observability.alert_policy_names
}

# ── 배포 워크플로가 읽는 GitHub 변수의 원본 ─────────────────────────────────
# 🔴 실측(2026-09-03): 워크플로가 읽는 변수 27개 중 25개가 비어 있었다. 그 상태에서는
#    배포가 첫 단계에서 죽으므로, 인프라를 아무리 고쳐도 프로덕션에 도달하지 못한다.
# 🔒 값을 손으로 옮기지 않는다. `scripts/ops/emit_github_variables.py` 가 여기서 읽어
#    `gh variable set` 명령을 만든다.

output "runtime_job_schedules" {
  description = "Job 이름에서 cron 표현으로의 지도."
  value       = module.runtime.job_schedules
}

output "tick_schedule" {
  description = "자율 루프 tick 의 cron 표현."
  value       = module.runtime.tick_schedule
}

output "runtime_secret_map" {
  description = "`--set-secrets` 가 그대로 받는 `ENV=시크릿:latest` 목록."
  value       = module.runtime.runtime_secret_map
}

output "network_name" {
  description = "Cloud Run 직접 VPC 접속이 붙을 VPC 이름."
  value       = var.network_name
}

output "subnet_name" {
  description = "Cloud Run 직접 VPC 접속이 붙을 서브넷 이름."
  value       = var.subnet_name
}

output "tick_audience" {
  description = "자율 루프 OIDC 대상 청중. worker 의 custom_audiences 와 같아야 한다."
  value       = var.tick_audience
}

output "artifact_repository_id" {
  description = "Artifact Registry 저장소 ID."
  value       = var.repository_id
}

output "region" {
  description = "기본 리전. 배포 워크플로가 같은 값을 써야 리소스를 찾는다."
  value       = var.region
}

output "sandbox_output_bucket_name" {
  description = <<-EOT
    샌드박스 러너가 출력을 쓰는 버킷.

    🔴 제품 업로드 버킷(`storage_bucket_name`)과 **다른 값**이어야 한다. 같으면 신뢰할 수
    없는 코드를 돌리는 Job 의 신원이 제품 산출물을 쓸 수 있게 된다.
  EOT
  value       = module.sandbox_storage.bucket_name
}

output "runtime_service_names" {
  description = "Cloud Run 서비스 이름 3종."
  value       = module.runtime.service_names
}

# 🔴 컨테이너 안쪽의 env 는 **워크플로가 소유한다**(`modules/runtime/main.tf` 의
#    `ignore_changes` 참조). 따라서 Terraform 이 계산한 런타임 값은 env 로 직접 넘기면
#    선언만 되고 적용되지 않는다 — 실측에서 `GCS_STORAGE_BUCKET` 이 그랬다.
#    값을 output 으로 내보내고, `scripts/ops/emit_github_variables.py` 가 GitHub 변수로
#    옮기고, `backend-deploy.yml` 이 `runtime_env` 에 싣는 경로만 컨테이너에 닿는다.
output "storage_bucket_name" {
  description = "업로드 버킷 이름. 런타임이 `GCS_STORAGE_BUCKET` 으로 받는다."
  value       = module.storage.bucket_name
}
