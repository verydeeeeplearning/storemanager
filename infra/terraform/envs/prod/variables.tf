variable "project_id" {
  description = "GCP 프로젝트 ID. 환경 식별자의 정본은 terraform.tfvars 하나다."
  type        = string
}

variable "region" {
  description = "기본 리전. 데이터 주권 요건상 서울 고정이다(PLAN_62 §4)."
  type        = string
  default     = "asia-northeast3"
}

variable "zone" {
  description = "영역 자원(지식 플레인 DB)을 둘 영역."
  type        = string
  default     = "asia-northeast3-a"
}

# ── 아이덴티티 ───────────────────────────────────────────────────────────────
variable "github_repository" {
  description = "Workload Identity 연합이 신뢰할 저장소. owner/repo 형식."
  type        = string
}

variable "github_environment" {
  description = "신뢰할 GitHub environment 이름. 조건을 좁게 유지하는 세 축 중 하나다."
  type        = string
  default     = "production"
}

variable "wif_pool_id" {
  description = "Workload Identity 풀 ID."
  type        = string
  default     = "github-actions"
}

variable "wif_provider_id" {
  description = "Workload Identity 공급자 ID."
  type        = string
  default     = "storemanager-main"
}

# ── 네트워크 ─────────────────────────────────────────────────────────────────
variable "network_name" {
  description = "VPC 이름. 부트스트랩과 같아야 한다."
  type        = string
  default     = "store-os-prod"
}

variable "subnet_name" {
  description = "Cloud Run 직접 VPC 접속용 서브넷 이름."
  type        = string
  default     = "store-os-prod-run"
}

variable "subnet_cidr" {
  description = "서브넷 대역. 사설 IPv4 /26 이상이어야 한다."
  type        = string

  validation {
    condition     = can(cidrhost(var.subnet_cidr, 0)) && tonumber(split("/", var.subnet_cidr)[1]) <= 26
    error_message = "subnet_cidr 은 /26 이상 크기의 유효한 CIDR 이어야 한다."
  }
}

# ── 이미지 저장소 ────────────────────────────────────────────────────────────
variable "repository_id" {
  description = "Artifact Registry 저장소 ID."
  type        = string
  default     = "store-os"
}

# ── 데이터 평면 ──────────────────────────────────────────────────────────────
variable "sql_instance_name" {
  description = "Cloud SQL 인스턴스 이름."
  type        = string
  default     = "store-os-primary"
}

variable "sql_database_name" {
  description = "주 데이터베이스 이름."
  type        = string
  default     = "storeos"
}

variable "sql_tier" {
  description = "Cloud SQL 머신 티어. 파일럿 규모에서 시작해 관측 후 올린다."
  type        = string
  default     = "db-custom-1-3840"
}

variable "knowledge_plane_name" {
  description = "지식 플레인 DB 인스턴스 이름."
  type        = string
  default     = "storeos-kp-db"
}

variable "knowledge_plane_machine_type" {
  description = "지식 플레인 DB GCE 머신 타입."
  type        = string
  default     = "e2-standard-2"
}

variable "knowledge_plane_disk_gb" {
  description = "지식 플레인 데이터 디스크 크기(GB)."
  type        = number
  default     = 50
}

# ── 런타임 ───────────────────────────────────────────────────────────────────
variable "service_prefix" {
  description = "Cloud Run 서비스·Job·Scheduler 이름 접두사. 기존 배포와 같아야 한다."
  type        = string
  default     = "store-os"
}

variable "tick_audience" {
  description = <<-EOT
    자율 루프 OIDC 대상 청중.

    ⚠️ 이 값은 worker 서비스의 custom_audiences 에도 등록된다. 둘이 어긋나면 Scheduler 의
    토큰이 401 로 거절되는데, 그 실패는 재시도 뒤 조용히 사라진다.
  EOT
  type        = string

  validation {
    condition     = startswith(var.tick_audience, "https://") && !strcontains(var.tick_audience, ",")
    error_message = "tick_audience 는 https 로 시작하고 쉼표를 포함하지 않아야 한다."
  }
}

variable "runtime_env" {
  description = <<-EOT
    런타임 평문 환경변수.

    🔒 시크릿을 여기 두지 않는다. 이 값은 Terraform state 에 평문으로 남는다.
  EOT
  type        = map(string)
  default = {
    APP_ENV                        = "prod"
    STOREOS_REQUIRE_DURABLE        = "1"
    STOREOS_RUN_CHECKPOINTER_SETUP = "0"
    MCP_ENABLED                    = "true"
    SANDBOX_ENABLED                = "true"
    TICK_AUTH_MODE                 = "google_oidc"

    # 🔴 **커넥션 상한을 넘지 않게 하는 값이다.** 기본값 10 으로 두면 최악의 경우
    #    Cloud SQL 상한을 2.4배 초과한다(감사 2026-09-03).
    #
    #        api    10 인스턴스 × 10 = 100
    #        worker  5 인스턴스 × 10 =  50
    #        Job    9종 × 1 × 10     =  90
    #                                ─────
    #                                  240   대  max_connections 100
    #
    #    등급 `db-custom-1-3840`(3.75GB)의 `max_connections` 기본값이 100 이고
    #    (공식 문서: 3.75GB 이상 6GB 미만 구간), 라이브 `databaseFlags` 에 이 값을
    #    명시한 것이 없어 기본값이 그대로 적용된다.
    #
    # ⚠️ **api 하나만 상한까지 확장해도 100 을 정확히 채운다.** 그 순간부터 worker 와 배치
    #    Job 이 *"FATAL: remaining connection slots are reserved"* 로 붙지 못한다. 즉 사용자
    #    요청이 몰리는 바로 그때 자율 루프와 배치가 함께 죽는다.
    #
    # 🔒 3 으로 두면 최악이 `10×3 + 5×3 + 9×3 = 72` 다. 여유 28 은 운영자 세션과 Postgres 가
    #    예약하는 superuser 슬롯을 위한 것이다. 등급을 올리기 전까지 이 값을 키우지 않는다.
    #
    # ⚠️ **이 값은 런타임에 닿지 않는다.** 컨테이너 안쪽은 배포 워크플로가 소유하므로
    #    (`modules/runtime/main.tf` 의 `lifecycle`), 정본은 `backend-deploy.yml` 의
    #    `runtime_env` 줄이고 그것을 재는 센서는 `test_connection_budget.py` 다. 여기는
    #    부트스트랩 씨앗이다. 한 번 여기에만 넣었다가 죽은 값이 된 적이 있다.
    STOREOS_DB_POOL_MAX = "3"
  }
}

# ── Identity Platform (PLAN_63) ──────────────────────────────────────────────
# ⚠️ client_secret 변수를 만들지 않는다. 이유는 `modules/identity/main.tf` 머리말에 있다.

variable "kakao_client_id" {
  description = "카카오 REST API 키. 인가 요청 URL 에 실려 나가는 식별자이고 비밀이 아니다."
  type        = string
}

variable "naver_client_id" {
  description = "네이버 Client ID. 인가 요청 URL 에 실려 나가는 식별자이고 비밀이 아니다."
  type        = string
}

variable "auth_authorized_domains" {
  description = "Identity Platform 이 로그인 리디렉트를 허용할 도메인."
  type        = list(string)
}
