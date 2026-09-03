variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "project_number" {
  description = "프로젝트 번호. Cloud Run 서비스 에이전트 주체를 만드는 데 쓴다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "network_name" {
  description = "VPC 이름."
  type        = string
}

variable "subnet_name" {
  description = "Cloud Run 직접 VPC 접속용 서브넷 이름."
  type        = string
}

variable "subnet_cidr" {
  description = "서브넷 대역. 사설 IPv4 /26 이상이어야 한다."
  type        = string
}
