output "primary_connection_name" {
  description = "Cloud SQL 연결 이름. 런타임이 사설 경로로 붙을 때 쓴다."
  value       = google_sql_database_instance.primary.connection_name
}

output "primary_private_ip" {
  description = "Cloud SQL 사설 IP."
  value       = google_sql_database_instance.primary.private_ip_address
}

output "knowledge_plane_internal_ip" {
  description = "지식 플레인 DB 내부 IP."
  value       = google_compute_instance.knowledge_plane.network_interface[0].network_ip
}
