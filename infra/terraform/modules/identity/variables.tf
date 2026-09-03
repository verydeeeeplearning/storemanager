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
