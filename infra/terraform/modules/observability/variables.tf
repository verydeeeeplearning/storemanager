variable "project_id" {
  description = "GCP 프로젝트 ID."
  type        = string
}

variable "project_number" {
  description = <<-EOT
    프로젝트 번호. 모니터링 서비스 에이전트 주소를 만드는 데 쓴다.

    🔴 이 바인딩이 없으면 알림 채널이 **만들어지고 나서 조용히 아무것도 보내지 않는다.**
  EOT
  type        = string
}

variable "metric_prefix" {
  description = "로그 기반 지표 이름 접두사."
  type        = string
  default     = "storeos"
}

variable "api_service_name" {
  description = "5xx 를 세는 Cloud Run 서비스 이름."
  type        = string
}

variable "api_host" {
  description = <<-EOT
    업타임 체크가 칠 호스트. 스킴 없이 호스트만이다.

    ⚠️ `https://` 를 붙인 채 넘기면 체크가 만들어지고 **항상 실패**한다. 그 실패는 실제
    장애와 글자 하나 다르지 않다.
  EOT
  type        = string

  validation {
    condition     = !strcontains(var.api_host, "://") && !strcontains(var.api_host, "/")
    error_message = "api_host 는 스킴과 경로 없이 호스트만이어야 한다."
  }
}

variable "alert_topic_name" {
  description = "알림이 나가는 Pub/Sub 토픽 이름. Phase 5 의 ops-relay 가 구독한다."
  type        = string
  default     = "storeos-ops-alerts"
}
