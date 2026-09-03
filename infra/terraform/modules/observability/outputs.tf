output "alert_topic_id" {
  description = "알림이 나가는 Pub/Sub 토픽. Phase 5 의 ops-relay 가 이것을 구독한다."
  value       = google_pubsub_topic.alerts.id
}

output "alert_topic_name" {
  description = "토픽 이름. 구독 이름을 만드는 소비자가 쓴다."
  value       = google_pubsub_topic.alerts.name
}

output "dead_letter_topic_id" {
  description = "죽은 편지 토픽. 구독이 재시도 상한을 넘긴 메시지를 여기로 보낸다."
  value       = google_pubsub_topic.alerts_dead_letter.id
}

output "metric_names" {
  description = "만든 로그 기반 지표 이름."
  value = sort(concat(
    [for metric in google_logging_metric.counting : metric.name],
    [for metric in google_logging_metric.heartbeat : metric.name],
  ))
}

output "alert_policy_names" {
  description = "만든 알림 정책 표시 이름."
  value = sort(concat(
    [for policy in google_monitoring_alert_policy.counting : policy.display_name],
    [for policy in google_monitoring_alert_policy.heartbeat_absent : policy.display_name],
    [google_monitoring_alert_policy.uptime.display_name],
  ))
}
