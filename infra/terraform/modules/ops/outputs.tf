output "service_name" {
  description = "ops-relay 서비스 이름."
  value       = google_cloud_run_v2_service.relay.name
}

output "service_uri" {
  description = "ops-relay URL. push 구독의 목적지이자 감사 대상이다."
  value       = google_cloud_run_v2_service.relay.uri
}

output "subscription_name" {
  description = "알림 push 구독 이름."
  value       = google_pubsub_subscription.alerts.name
}
