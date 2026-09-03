variable "project_id" {
  description = "GCP 프로젝트 ID. 환경에서 주입한다."
  type        = string
}

variable "region" {
  description = "시크릿 복제본을 둘 리전. 데이터 주권상 단일 리전이어야 한다."
  type        = string
}

variable "secret_ids" {
  description = "만들 시크릿 항목 ID 목록. 값은 여기 두지 않는다."
  type        = list(string)
}

variable "accessor_by_secret" {
  description = "시크릿 ID 에서 접근을 허용할 서비스 계정 주소 목록으로의 지도."
  type        = map(list(string))

  validation {
    condition     = alltrue([for accounts in values(var.accessor_by_secret) : length(accounts) > 0])
    error_message = "접근 주체가 빈 목록이면 아무도 읽지 못한다. 항목을 지우려면 키를 지워라."
  }
}
