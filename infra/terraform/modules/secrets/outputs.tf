output "secret_ids" {
  description = "만들어진 시크릿 항목 ID 목록."
  value       = sort([for secret in google_secret_manager_secret.entries : secret.secret_id])
}
