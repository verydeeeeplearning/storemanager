variable "project_id" {
  description = "GCP 프로젝트 ID."
  type        = string
}

variable "region" {
  description = "버킷 위치. Cloud Run 과 같은 지역이어야 송신 요금과 지연이 줄어든다."
  type        = string
}

variable "bucket_name" {
  description = <<-EOT
    업로드 버킷 이름.

    ⚠️ 버킷 이름은 **전역으로 유일**하다. 프로젝트 접두사를 붙여 충돌을 피한다.
  EOT
  type        = string
}

variable "object_admin_members" {
  description = <<-EOT
    오브젝트를 읽고 쓸 서비스 계정 이메일.

    🔒 `objectAdmin` 이지 `admin` 이 아니다. 버킷 자체의 설정(공개 방지·수명주기)을 런타임이
    바꿀 수 있으면 그 방어가 런타임 결함 하나로 사라진다.
  EOT
  type        = list(string)
  default     = []
}

variable "signing_service_accounts" {
  description = <<-EOT
    서명 URL 을 만들어야 하는 서비스 계정 이메일.

    🔴 이 목록에 없으면 **업로드는 되는데 서명 URL 만 실패한다.** 부분 실패라 배포 직후에는
    정상으로 보이고, 사용자가 공유 링크를 열 때 처음 드러난다.
  EOT
  type        = list(string)
  default     = []
}
