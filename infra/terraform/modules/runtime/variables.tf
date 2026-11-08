variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "service_prefix" {
  description = "서비스·Job·Scheduler 이름 접두사. 기존 배포와 같은 이름이 나와야 한다."
  type        = string
}

variable "image" {
  description = <<-EOT
    api·worker 와 Job 7종이 **함께** 쓰는 이미지 참조.

    🔒 값이 하나인 것이 계약이다. 둘로 나누면 실행 digest 가 갈라지고 run 생성이 거부된다
    (`compute_executable_digest` 가 `src/` 트리와 Dockerfile 을 해시한다).
  EOT
  type        = string
}

variable "okf_image" {
  description = <<-EOT
    OKF 인입·파기 Job 전용 이미지. 임베딩 모델을 구워 넣어 크기가 다르다.

    ⚠️ 이미지는 다르지만 **digest 번들은 같다.** `deploy/local/ingest-worker/Dockerfile` 이
    `EXECUTABLE_BUNDLE_FILES` 9개를 전부 복사한다. 그 복사 목록이 하나라도 빠지면 두
    이미지의 실행 digest 가 갈라진다.
  EOT
  type        = string
}

variable "web_image" {
  description = "web 서비스 이미지. 실행 digest 계약에 참여하지 않으므로 공유하지 않는다."
  type        = string
}

variable "service_accounts" {
  description = "역할 키에서 서비스 계정 주소로의 지도. identity 모듈의 출력을 그대로 받는다."
  type        = map(string)

  validation {
    condition = alltrue([
      for key in ["api", "worker", "web", "tick", "migrate"] :
      contains(keys(var.service_accounts), key)
    ])
    error_message = "api·worker·web·tick·migrate 서비스 계정이 모두 필요하다."
  }
}

variable "network_id" {
  description = "서비스가 붙을 VPC."
  type        = string
}

variable "subnet_id" {
  description = "서비스가 붙을 서브넷."
  type        = string
}

variable "runtime_env" {
  description = "런타임 평문 환경변수. 시크릿은 여기 두지 않는다."
  type        = map(string)
  default     = {}
}

variable "runtime_secret_refs" {
  description = <<-EOT
    환경변수 이름에서 Secret Manager 항목 ID 로의 지도. 값이 아니라 참조다.

    🔒 여기에 service-role DSN 을 넣지 않는다. 이 목록은 **공개 API 서비스**가 받는 것이고,
    앱이 사람이 아닌 주체를 스스로 발급할 수 있게 되면 승인 직무분리가 우회된다.
  EOT
  type        = map(string)
  default     = {}
}

variable "migration_env" {
  description = "마이그레이션 계열 Job 의 평문 환경변수."
  type        = map(string)
  default = {
    APP_ENV                       = "prod"
    STOREOS_PRODUCTION_MIGRATIONS = "1"
  }
}

variable "bootstrap_env" {
  description = "런타임 baseline 프로비저닝 Job 의 평문 환경변수."
  type        = map(string)
  default     = {}
}

variable "named_secret_ids" {
  description = <<-EOT
    Job 이 개별로 요구하는 Secret Manager 항목 ID.

    키: migration_dsn · app_dsn · workspace_dsn · lab_review_keys · mcp_manifest · bizinfo_key · kp_ingest ·
    sandbox_control_secret · sandbox_control_dsn

    🔒 뒤의 둘은 **샌드박스 제어 서비스만** 읽는다. 런타임 목록에 얹으면 공개 API 서비스가
    제어 자격증명을 함께 마운트하게 되고, 그 순간 프로세스를 나눈 의미가 사라진다.
  EOT
  type        = map(string)

  validation {
    condition = alltrue([
      for key in [
        "migration_dsn", "app_dsn", "workspace_dsn", "lab_review_keys",
        "mcp_manifest", "bizinfo_key", "kp_ingest",
        "sandbox_control_secret", "sandbox_control_dsn",
      ] : contains(keys(var.named_secret_ids), key)
    ])
    error_message = "Job·서비스가 요구하는 시크릿 항목 9종이 모두 필요하다."
  }
}

variable "api_max_instances" {
  description = <<-EOT
    api 최대 인스턴스.

    🔴 직접 VPC 접속(`network_interfaces`)을 쓰면 상한이 10 이다. 20 으로 두면
    apply 가 `maxScale annotation must be less than or equal to 10` 로 거부한다.
    더 필요하면 Serverless VPC 커넥터로 바꾸거나 서브넷을 넓히는 판단이 선행된다.
  EOT
  type        = number
  default     = 10
}

variable "worker_max_instances" {
  description = <<-EOT
    worker 최대 인스턴스.

    api 보다 작게 잡는다. 자율 루프는 사용자 대기 시간에 묶여 있지 않고, 동시에 도는 tick 이
    많아지면 모델 예산과 DB 커넥션을 그만큼 함께 쓴다.
  EOT
  type        = number
  default     = 5
}

variable "sandbox_control_max_instances" {
  description = <<-EOT
    샌드박스 제어 서비스 최대 인스턴스.

    🔒 작게 잡는다. 이 서비스가 하는 일은 Job 을 치고 원장을 적는 것이며, 실제 계산은
    러너 Job 이 한다. 여기를 넓혀도 처리량이 늘지 않고 동시 실행만 늘어난다.
  EOT
  type        = number
  default     = 3
}

variable "sandbox_control_env" {
  description = <<-EOT
    샌드박스 제어 서비스의 부트스트랩 env.

    ⚠️ **런타임 정본이 아니다.** 컨테이너 안쪽은 배포 워크플로가 소유한다
    (`main.tf` 의 `ignore_changes`). 여기 값은 첫 리비전이 뜨기 위한 씨앗이다.
  EOT
  type        = map(string)
  default     = {}
}

variable "sandbox_output_bucket" {
  description = <<-EOT
    샌드박스 러너가 출력을 쓰는 버킷 이름.

    🔴 제품 업로드 버킷과 **달라야 한다.** 러너 안에서 도는 코드는 그 Job 의 서비스 계정
    토큰을 얻을 수 있으므로, 그 계정에 제품 버킷 쓰기가 있으면 샌드박스 하나가 남의
    산출물을 덮어쓸 수 있다.
  EOT
  type        = string
}

variable "web_max_instances" {
  description = "web 최대 인스턴스."
  type        = number
  default     = 10
}

variable "tick_schedule" {
  description = "자율 루프 구동 주기. 기존 배포와 같은 분 단위."
  type        = string
  default     = "* * * * *"
}

variable "tick_audience" {
  description = "OIDC 대상 청중. HTTPS 이고 쉼표가 없어야 한다."
  type        = string
}

variable "grants_ingest_schedule" {
  description = "공고 인입 주기. 공고는 하루 단위로 뜬다."
  type        = string
  default     = "30 4 * * *"
}

variable "dossier_worker_schedule" {
  description = "MON-03 조사 워커 주기. 큐가 비면 즉시 끝나므로 자주 쳐도 비용이 거의 없다."
  type        = string
  default     = "*/10 * * * *"
}

variable "observation_schedule" {
  description = "관측 투영 주기."
  type        = string
  default     = "*/15 * * * *"
}

variable "automation_schedule" {
  description = <<-EOT
    자율 자동화 주기.

    🔒 **매분**이다. `event_id` 가 분에 결속돼 있어 같은 분의 재실행은 run 을 복제하지
    않는다. 드물게 치면 그 사이의 cron 이 통째로 누락된다.
  EOT
  type        = string
  default     = "* * * * *"
}

variable "okf_ingest_schedule" {
  description = "지식 인입 주기. 인스턴스가 매번 새로 뜨므로 10분이 비용과 체감의 타협점이다."
  type        = string
  default     = "*/10 * * * *"
}

variable "okf_purge_schedule" {
  description = "지식 파기 주기. 비용이 0이고 늦으면 법적 의무가 밀리므로 더 자주 친다."
  type        = string
  default     = "*/5 * * * *"
}
