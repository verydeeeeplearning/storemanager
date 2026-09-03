variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "github_repository" {
  description = "WIF 가 신뢰할 저장소. owner/repo 형식."
  type        = string
}

variable "github_environment" {
  description = "신뢰할 GitHub environment 이름."
  type        = string
}

variable "wif_pool_id" {
  description = "Workload Identity 풀 ID."
  type        = string
}

variable "wif_provider_id" {
  description = "Workload Identity 공급자 ID."
  type        = string
}

# ── Identity Platform (PLAN_63) ──────────────────────────────────────────────
# ⚠️ 여기에 client_secret 변수를 만들지 않는다. 변수로 받아도 리소스 속성에 들어가는 순간
#    state 와 `terraform plan` 출력에 평문으로 남는다. 시크릿은 사람이 콘솔로 넣는다.

variable "kakao_client_id" {
  description = "카카오 REST API 키. 인가 요청 URL 에 실려 나가는 식별자이고 비밀이 아니다."
  type        = string
}

variable "naver_client_id" {
  description = "네이버 Client ID. 인가 요청 URL 에 실려 나가는 식별자이고 비밀이 아니다."
  type        = string
}

variable "auth_authorized_domains" {
  description = "Identity Platform 이 로그인 리디렉트를 허용할 도메인 목록."
  type        = list(string)
}
