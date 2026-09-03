variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "repository_id" {
  description = "컨테이너 이미지 저장소 ID."
  type        = string
}

variable "deployer_email" {
  description = "이미지를 push 하는 배포 서비스 계정."
  type        = string
}
