# 버전 고정. 고정하지 않으면 같은 코드가 기계마다 다른 plan 을 내고,
# 그 차이는 apply 하기 전까지 보이지 않는다.
terraform {
  required_version = ">= 1.9.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.20"
    }
  }
}
