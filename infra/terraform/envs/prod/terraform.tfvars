# 환경 식별자의 정본.
#
# 이 값이 `.infra/ledger.yaml` 의 verified_facts.gcp.project_id 와 같아야 한다.
# test_the_environment_pins_the_project_the_ledger_records 가 그 일치를 지킨다.
#
# 결제 계정 연결은 Terraform 이 하지 않는다. 프로젝트 생성과 함께 gcloud 로 한 번 하고,
# 그 계정 ID 는 원장이 기록한다.
project_id        = "store-os-prod"
region            = "asia-northeast3"
zone              = "asia-northeast3-a"
github_repository = "verydeeeeplearning/storemanager"

# Cloud Run 직접 VPC 접속용 대역. 사설 IPv4 이고 /26 이상이어야 한다.
# ⚠️ 만든 뒤에는 바꿀 수 없다. 대역을 좁게 잡으면 서비스 인스턴스 수가 그것에 묶인다.
subnet_cidr = "10.20.0.0/24"

# 자율 루프 OIDC 청중. 배포 워크플로의 TICK_AUDIENCE 와 같은 값이어야 한다.
tick_audience = "https://store-os-tick.storeos.internal"
