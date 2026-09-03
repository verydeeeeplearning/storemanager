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

# ── Identity Platform (PLAN_63) ──────────────────────────────────────────────
# 아래 둘은 **식별자이지 비밀이 아니다.** 인가 요청 URL 에 그대로 실려 나가므로 추적한다.
# 짝이 되는 client_secret 은 콘솔이 소유하며 이 레포에 들어오지 않는다.
kakao_client_id = "6ca79b56258c0d11a83a604211d7fb17"
naver_client_id = "ZlIAiEfpH4alQcKSSSVK"

# 로그인 리디렉트를 허용할 도메인. 배포 도메인이 정해지면 여기에 더한다.
# `firebaseapp.com` 콜백은 Identity Platform 이 스스로 허용하므로 적지 않는다.
auth_authorized_domains = ["localhost"]
