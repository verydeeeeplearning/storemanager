output "service_account_emails" {
  description = "역할 키에서 서비스 계정 주소로의 지도. 다른 모듈이 이것으로 바인딩한다."
  value       = { for key, account in google_service_account.accounts : key => account.email }
}

output "workload_identity_provider" {
  description = "GitHub Actions 가 쓸 공급자 전체 이름."
  value       = google_iam_workload_identity_pool_provider.github.name
}
