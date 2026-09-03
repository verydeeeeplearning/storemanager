variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "리소스를 만들 리전."
  type        = string
}

variable "zone" {
  description = "지식 플레인 DB 를 올릴 영역."
  type        = string
}

variable "network_self_link" {
  description = "붙을 VPC 의 self link."
  type        = string
}

variable "subnet_id" {
  description = "지식 플레인 DB 가 붙을 서브넷."
  type        = string
}

variable "subnet_cidr" {
  description = "방화벽이 허용할 출발지 대역. Cloud Run 서브넷과 같다."
  type        = string
}

variable "instance_name" {
  description = "Cloud SQL 인스턴스 이름."
  type        = string
}

variable "database_name" {
  description = "주 데이터베이스 이름."
  type        = string
}

variable "sql_tier" {
  description = "Cloud SQL 머신 티어."
  type        = string
}

variable "sql_availability_type" {
  description = "ZONAL 또는 REGIONAL. 파일럿은 ZONAL 로 시작한다."
  type        = string
  default     = "ZONAL"
}

variable "knowledge_plane_name" {
  description = "지식 플레인 DB 인스턴스 이름."
  type        = string
}

variable "knowledge_plane_machine_type" {
  description = "지식 플레인 DB GCE 머신 타입."
  type        = string
}

variable "knowledge_plane_disk_gb" {
  description = "지식 플레인 데이터 디스크 크기(GB)."
  type        = number
}

variable "runtime_service_account" {
  description = <<-EOT
    지식 플레인 인스턴스가 쓸 서비스 계정.

    🔒 **역할이 붙지 않은 전용 계정이어야 한다.** 이 VM 은 Postgres 만 돌리므로 GCP API 를
    부를 이유가 없다. 시크릿을 읽는 계정을 여기 넣으면, 자체 호스팅 VM 의 넓은 침해 표면이
    그 시크릿까지 덮는다.
  EOT
  type        = string
}

variable "iam_database_accounts" {
  description = "Cloud SQL 에 IAM 사용자로 등록할 서비스 계정 주소. 암호는 쓰지 않는다."
  type        = list(string)
}
