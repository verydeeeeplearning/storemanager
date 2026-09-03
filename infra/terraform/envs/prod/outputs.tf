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
