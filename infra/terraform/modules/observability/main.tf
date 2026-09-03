# observability: 로그 기반 지표, 알림 정책, 업타임 체크, 그리고 알림이 나가는 Pub/Sub.
#
# ## 🔴 발생을 세는 것만으로는 "멈춤" 을 못 잡는다
#
# 계획서의 성공 기준은 *"`/tick` 이 멈추면 15분 안에 Issue"* 인데, **멈춘 tick 은 아무 로그도
# 내지 않는다.** 실패를 세는 지표는 정의상 그것을 못 본다: 발화 0건과 한가함이 같은 그림이다
# ([[zero-firings-looks-like-idle]]).
#
# 그래서 지표가 둘로 나뉜다.
#
#   · **세는 것**: api_5xx · tick_failed · outbox_dead_letter · unhandled_exception · job_failed
#   · **감시하는 것**: tick_completed. 알림은 이 지표의 **부재**(`condition_absent`)에 건다.
#
# ## 🔒 필터 문자열은 파이썬이 정본이다
#
# `src/infrastructure/observability/failure_signals.py` 의 상수가 이벤트 이름을 정한다.
# 여기 적힌 문자열이 그것과 갈라지면 지표가 **0을 보고하고**, 0은 정상값이라 아무 신호도
# 나지 않는다. `test/unit/deploy/test_observability_filters_match_emitters.py` 가 양방향으로
# 대조한다.

locals {
  # 발생을 세는 지표. 각 값이 필터 하나와 알림 하나를 만든다.
  counting_metrics = {
    api_5xx = {
      description = "api 서비스의 5xx 응답"
      filter      = <<-EOT
        resource.type="cloud_run_revision"
        resource.labels.service_name="${var.api_service_name}"
        severity>=ERROR
      EOT
      # 5분 창에서 5건. 한 건마다 깨우면 배포 직후의 일시 오류에 매번 반응한다.
      threshold = 5
      window    = "300s"
    }
    tick_failed = {
      description = "자율 실행 루프 회차가 오류를 안고 끝났다"
      filter      = <<-EOT
        resource.type="cloud_run_revision"
        jsonPayload.event="tick_failed"
      EOT
      # 🔒 임계가 낮다. tick 실패는 자율 루프가 일을 못 한다는 뜻이고, 그 상태는
      #    사용자에게 **오류가 아니라 침묵**으로 보인다.
      threshold = 2
      window    = "600s"
    }
    outbox_dead_letter = {
      description = "outbox 항목이 최종 실패로 넘어갔다"
      filter      = <<-EOT
        resource.type="cloud_run_revision"
        jsonPayload.event="outbox_dead_letter"
      EOT
      # 🔴 한 건도 그냥 넘기지 않는다. 이것은 승인된 집행이 끝내 이뤄지지 않았다는 뜻이다.
      threshold = 0
      window    = "300s"
    }
    unhandled_exception = {
      description = "처리되지 않은 예외. Error Reporting 의 그룹 키다"
      filter      = <<-EOT
        resource.type="cloud_run_revision"
        jsonPayload."@type"="type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"
      EOT
      # ⚠️ 알림을 걸지 않는다. 같은 사건이 api_5xx 로 이미 깨우므로 두 번 깨우게 된다.
      #    이 지표의 쓸모는 Phase 5 의 결함 지문과 Error Reporting 묶음이다.
      threshold = -1
      window    = "300s"
    }
    job_failed = {
      description = "Cloud Run Job 실행 실패"
      filter      = <<-EOT
        resource.type="cloud_run_job"
        severity>=ERROR
      EOT
      threshold   = 0
      window      = "900s"
    }
  }

  # 🔒 알림을 거는 것만 고른다. `threshold = -1` 은 "지표는 만들되 깨우지 않는다" 는 뜻이다.
  alerting_metrics = {
    for key, metric in local.counting_metrics : key => metric if metric.threshold >= 0
  }

  # 부재를 감시하는 지표.
  heartbeat_metrics = {
    tick_completed = {
      description = "자율 실행 루프 회차 성공. 이 신호의 **부재**가 곧 장애다"
      filter      = <<-EOT
        resource.type="cloud_run_revision"
        jsonPayload.event="tick_completed"
      EOT
      # 🔴 매분 도는 루프다. 15분 침묵이면 성공 기준의 시한을 이미 쓴 것이다.
      absence_duration = "900s"
    }
  }
}

# ── 로그 기반 지표 ───────────────────────────────────────────────────────────
resource "google_logging_metric" "counting" {
  for_each = local.counting_metrics

  project     = var.project_id
  name        = "${var.metric_prefix}/${each.key}"
  description = each.value.description
  filter      = each.value.filter

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

resource "google_logging_metric" "heartbeat" {
  for_each = local.heartbeat_metrics

  project     = var.project_id
  name        = "${var.metric_prefix}/${each.key}"
  description = each.value.description
  filter      = each.value.filter

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

# ── 알림이 나가는 곳 ─────────────────────────────────────────────────────────
# 🔒 알림은 Pub/Sub 로 나가고 Phase 5 의 ops-relay 가 그것을 읽어 결함 원장에 적는다.
#    이메일로 바로 보내지 않는 이유는 사람이 읽고 손으로 옮기는 단계를 없애기 위해서다.
resource "google_pubsub_topic" "alerts" {
  project = var.project_id
  name    = var.alert_topic_name
}

# 🔴 구독은 여기 없다 — **소비자가 소유한다**(`modules/ops`). 구독이 생산자 쪽에 있으면
#    소비자의 URL 을 생산자가 알아야 하고, 그러면 관측 모듈이 서비스 하나에 묶인다.
#
# 🔒 그리고 pull 이 아니라 **push** 다. scale-to-zero 서비스는 폴링할 수 없다 —
#    인스턴스가 0일 때 아무도 큐를 보지 않으므로 알림이 도착해도 아무 일도 일어나지 않는다.

# 🔴 죽은 편지 토픽. 계속 실패하는 메시지가 영원히 재시도되는 것을 막는다.
resource "google_pubsub_topic" "alerts_dead_letter" {
  project = var.project_id
  name    = "${var.alert_topic_name}-dead-letter"
}

# 죽은 편지도 보관되어야 사람이 볼 수 있다. 구독이 없으면 토픽은 메시지를 버린다.
resource "google_pubsub_subscription" "alerts_dead_letter" {
  project = var.project_id
  name    = "${var.alert_topic_name}-dead-letter-hold"
  topic   = google_pubsub_topic.alerts_dead_letter.id

  message_retention_duration = "604800s"
  ack_deadline_seconds       = 60
}

# 🔴 모니터링 서비스 에이전트가 이 토픽에 publish 할 수 있어야 한다. 이것이 없으면
#    알림 채널이 **만들어지고 나서 조용히 아무것도 보내지 않는다.**
resource "google_pubsub_topic_iam_member" "monitoring_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.alerts.name
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:service-${var.project_number}@gcp-sa-monitoring-notification.iam.gserviceaccount.com"
}

resource "google_monitoring_notification_channel" "pubsub" {
  project      = var.project_id
  display_name = "Store OS 운영 알림"
  type         = "pubsub"

  labels = {
    topic = google_pubsub_topic.alerts.id
  }

  depends_on = [google_pubsub_topic_iam_member.monitoring_publisher]
}

# ── 알림 정책 ────────────────────────────────────────────────────────────────
resource "google_monitoring_alert_policy" "counting" {
  for_each = local.alerting_metrics

  project      = var.project_id
  display_name = "[Store OS] ${each.key}"
  combiner     = "OR"

  conditions {
    display_name = each.value.description

    condition_threshold {
      filter = join(" AND ", [
        "metric.type=\"logging.googleapis.com/user/${var.metric_prefix}/${each.key}\"",
        "resource.type=\"${each.key == "job_failed" ? "cloud_run_job" : "cloud_run_revision"}\"",
      ])
      comparison      = "COMPARISON_GT"
      threshold_value = each.value.threshold
      duration        = "0s"

      aggregations {
        alignment_period     = each.value.window
        per_series_aligner   = "ALIGN_DELTA"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.pubsub.id]

  alert_strategy {
    # ⚠️ 같은 사건으로 계속 깨우지 않는다. 중복 억제는 Phase 5 의 결함 지문이 한 번 더 한다.
    auto_close = "3600s"
  }

  documentation {
    content   = "지표 `${each.key}` 가 ${each.value.window} 창에서 ${each.value.threshold} 를 넘었다. 원장은 GitHub Issue 에 있다."
    mime_type = "text/markdown"
  }
}

# 🔴 **부재** 알림. 세는 알림과 조건 종류가 다르다.
resource "google_monitoring_alert_policy" "heartbeat_absent" {
  for_each = local.heartbeat_metrics

  project      = var.project_id
  display_name = "[Store OS] ${each.key} 신호 없음"
  combiner     = "OR"

  conditions {
    display_name = each.value.description

    condition_absent {
      filter   = "metric.type=\"logging.googleapis.com/user/${var.metric_prefix}/${each.key}\" AND resource.type=\"cloud_run_revision\""
      duration = each.value.absence_duration

      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_DELTA"
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.pubsub.id]

  documentation {
    content   = "자율 실행 루프가 ${each.value.absence_duration} 동안 성공 신호를 내지 않았다. 오류가 아니라 **침묵**이므로 로그에는 아무것도 없다."
    mime_type = "text/markdown"
  }
}

# ── 업타임 ───────────────────────────────────────────────────────────────────
# 🔒 `/healthz` 를 친다. `/readyz` 가 아니다. 준비 확인은 인증을 요구하고, 의존성이 하나
#    흔들릴 때마다 외부에서 실패로 보인다.
resource "google_monitoring_uptime_check_config" "api" {
  project      = var.project_id
  display_name = "[Store OS] api 생존"
  timeout      = "10s"
  period       = "300s"

  http_check {
    path         = "/healthz"
    port         = 443
    use_ssl      = true
    validate_ssl = true
  }

  monitored_resource {
    type = "uptime_url"
    labels = {
      project_id = var.project_id
      host       = var.api_host
    }
  }
}

resource "google_monitoring_alert_policy" "uptime" {
  project      = var.project_id
  display_name = "[Store OS] api 도달 불가"
  combiner     = "OR"

  conditions {
    display_name = "업타임 체크 실패"

    condition_threshold {
      filter = join(" AND ", [
        "metric.type=\"monitoring.googleapis.com/uptime_check/check_passed\"",
        "resource.type=\"uptime_url\"",
        "metric.label.check_id=\"${google_monitoring_uptime_check_config.api.uptime_check_id}\"",
      ])
      comparison      = "COMPARISON_GT"
      threshold_value = 1
      duration        = "600s"

      aggregations {
        alignment_period     = "1200s"
        per_series_aligner   = "ALIGN_NEXT_OLDER"
        cross_series_reducer = "REDUCE_COUNT_FALSE"
        group_by_fields      = ["resource.label.host"]
      }
    }
  }

  notification_channels = [google_monitoring_notification_channel.pubsub.id]
}
