variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "service_prefix" {
  description = "서비스 이름 접두사."
  type        = string
  default     = "store-os"
}

variable "image" {
  description = <<-EOT
    ops-relay 이미지.

    🔴 **계획서의 D62-03 은 "ops 는 별도 이미지" 라고 적었으나 공유 이미지를 쓴다.**
    그 결정의 전제는 ops 코드가 제품 트리 밖에 있다는 것이었는데, 구현해 보니
    `src/infrastructure/api/ops_relay_main.py` 이므로 같은 트리다. 그 상태에서 "별도
    이미지" 는 같은 내용을 다른 태그로 한 번 더 빌드하는 것일 뿐이고, 격리를 만들지 않는다.

    🔒 **격리는 이미지가 아니라 신원과 시크릿이 만든다.** ops SA 는 제품 시크릿을 읽지
    못하고 제품 SA 는 ops 시크릿을 읽지 못한다. 이미지에 쓰이지 않는 코드가 들어 있는 것은
    경계가 아니다.

    ⚠️ 진짜 슬림 ops 이미지가 필요해지는 조건은 따로 있다: ops 컨테이너가 제품 의존성을
    아예 갖지 않아야 할 때(예: 공급망 감사 범위 축소). 그때는 이 변수만 갈아 끼우면 된다.
  EOT
  type        = string
}

variable "service_account" {
  description = <<-EOT
    ops-relay 실행 신원.

    🔴 제품 SA 를 넘기면 안 된다. 넘기는 순간 제품 런타임이 결함 원장을 쓸 수 있게 되고
    D-003 의 격리가 사라진다.
  EOT
  type        = string
}

variable "push_service_account" {
  description = <<-EOT
    Pub/Sub 이 push 할 때 쓸 신원. 이 신원만 ops-relay 를 부를 수 있다.

    🔒 서비스를 공개하지 않는 것이 계약이다. 공개하면 누구나 결함 원장에 항목을 만들 수
    있고, 그 항목은 Phase 6 의 자동 대응이 손대는 입력이 된다.
  EOT
  type        = string
}

variable "alert_topic_id" {
  description = "관측 모듈이 만든 알림 토픽. 구독은 소비자인 이 모듈이 소유한다."
  type        = string
}

variable "alert_topic_name" {
  description = "구독 이름을 만들 때 쓰는 토픽 이름."
  type        = string
}

variable "dead_letter_topic_id" {
  description = <<-EOT
    죽은 편지 토픽.

    🔴 없으면 계속 실패하는 메시지가 **영원히 재시도된다.** 그 재시도는 비용이면서 아무것도
    고치지 못하고, 백로그가 쌓이는 것을 아무도 보지 않는다.
  EOT
  type        = string
}

variable "relay_env" {
  description = "ops-relay 평문 환경변수. 시크릿은 여기 두지 않는다."
  type        = map(string)
  default     = {}
}

variable "relay_secret_refs" {
  description = <<-EOT
    환경변수 이름에서 Secret Manager 항목 ID 로의 지도.

    🔒 **ops 전용 시크릿만** 담는다. 제품 런타임 시크릿을 여기 넣으면 ops SA 가 그것을
    읽어야 하고, 그 순간 경계가 한 방향으로 무너진다.
  EOT
  type        = map(string)
  default     = {}
}

variable "max_instances" {
  description = "최대 인스턴스. 월 수백 요청이라 작게 잡는다."
  type        = number
  default     = 3
}
