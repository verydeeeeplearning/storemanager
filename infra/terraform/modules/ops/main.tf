# ops 모듈: ops-relay 서비스와 그것이 소비하는 push 구독.
#
# ## 🔴 왜 제품 런타임과 분리하는가 (`.infra/spec.md` D-003)
#
# 두 가지다. 첫째, `api` 는 테넌트 RLS 컨텍스트 위에서만 도는 표면이라 운영 자동화를 얹으면
# 경계가 오염된다. 둘째가 결정적인데, **이슈 트래커 자격증명을 제품 서비스 계정에 주는
# 순간** 런타임 시크릿 정합성 검증이 깨지고 프로덕션 배포가 실패한다.
#
# 🔒 그 격리는 시크릿 접근자 지도가 강제한다. ops 전용 시크릿은 ops SA 에만 바인딩되고
#    제품 SA 는 그것을 읽지 못한다. `test_service_account_separation.py` 가 양방향으로 본다.
#
# ## 🔴 구독을 여기 두는 이유
#
# 토픽은 관측 모듈이 소유한다(알림 정책이 거기서 발화한다). 구독은 **소비자**가 소유한다.
# 구독이 생산자 쪽에 있으면 소비자의 URL 을 생산자가 알아야 하고, 그러면 관측 모듈이
# 서비스 하나에 묶인다.
#
# ## 🔒 push 이지 pull 이 아니다
#
# scale-to-zero 서비스는 폴링할 수 없다. 인스턴스가 0일 때 아무도 큐를 보지 않으므로
# pull 구독이면 알림이 도착해도 **아무 일도 일어나지 않는다.** push 는 Pub/Sub 이 HTTP 로
# 깨우므로 min=0 과 함께 성립한다.

resource "google_cloud_run_v2_service" "relay" {
  # 🔒 Cloud Run 서비스에는 이 보호를 걸지 않는다. 이유가 둘이다.
  #
  #   첫째, **이 자원은 무상태다.** 데이터베이스와 달리 다시 만들어도 잃는 것이 없다.
  #   선언이 정본이고 이미지는 레지스트리에 있으므로, 재생성은 복구이지 손실이 아니다.
  #
  #   둘째, 켜 두면 **복구를 막는다.** 실측(2026-09-03): 시크릿이 늦게 채워져 revision 이
  #   실패로 굳은 서비스를 되살리려 했는데, 이 보호가 교체를 거부해 `terraform apply` 가
  #   *"cannot destroy service without setting deletion_protection=false"* 로 멈췄다.
  #   보호가 지키는 것은 없고 막는 것만 있었다.
  #
  # ⚠️ Cloud SQL 은 반대다. 거기서는 두 겹으로 켜 둔다(`modules/data/main.tf`).
  deletion_protection = false

  project  = var.project_id
  name     = "${var.service_prefix}-ops-relay"
  location = var.region
  # 🔒 Pub/Sub push 는 Google 인프라에서 오지만 공개 인터넷 경로를 탄다. 내부 전용으로
  #    닫으면 push 가 도달하지 못한다. 대신 인증을 요구한다(아래 invoker 바인딩).
  ingress = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = var.service_account
    timeout         = "60s"

    scaling {
      # 월 수백 요청이다. 상시 인스턴스는 비용만 든다.
      min_instance_count = 0
      max_instance_count = var.max_instances
    }

    containers {
      image   = var.image
      command = ["uvicorn"]
      args = [
        "src.infrastructure.api.ops_relay_main:app",
        "--host", "0.0.0.0",
        "--port", "8080",
      ]

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }

      dynamic "env" {
        for_each = var.relay_env
        content {
          name  = env.key
          value = env.value
        }
      }

      # 값이 아니라 참조다. 🔒 이 목록은 **ops 전용 시크릿만** 담는다.
      dynamic "env" {
        for_each = var.relay_secret_refs
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image]
  }
}

# 🔴 **공개하지 않는다.** Pub/Sub 의 push 신원만 부를 수 있다. 공개하면 누구나 결함 원장에
#    항목을 만들 수 있고, 그 항목은 Phase 6 의 자동 대응이 손대는 입력이 된다.
resource "google_cloud_run_v2_service_iam_member" "push_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.relay.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.push_service_account}"
}

resource "google_pubsub_subscription" "alerts" {
  project = var.project_id
  name    = "${var.alert_topic_name}-ops-relay"
  topic   = var.alert_topic_id

  # ⚠️ ops-relay 가 죽어 있는 동안의 알림을 잃지 않는다.
  message_retention_duration = "604800s"
  ack_deadline_seconds       = 60

  push_config {
    push_endpoint = "${google_cloud_run_v2_service.relay.uri}/pubsub"

    oidc_token {
      service_account_email = var.push_service_account
      audience              = google_cloud_run_v2_service.relay.uri
    }
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  # 🔴 죽은 편지 큐가 없으면 계속 실패하는 메시지가 **영원히 재시도된다.** 그 재시도는
  #    비용이면서 아무것도 고치지 못하고, 백로그가 쌓이는 것을 아무도 보지 않는다.
  dead_letter_policy {
    dead_letter_topic     = var.dead_letter_topic_id
    max_delivery_attempts = 10
  }
}
