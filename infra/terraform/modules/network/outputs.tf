output "network_id" {
  description = "VPC 식별자."
  value       = google_compute_network.main.id
}

output "network_self_link" {
  description = "Cloud SQL 사설 접속 등 다른 모듈이 참조하는 self link."
  value       = google_compute_network.main.self_link
}

output "subnet_id" {
  description = "Cloud Run 이 붙을 서브넷 식별자."
  value       = google_compute_subnetwork.run.id
}
