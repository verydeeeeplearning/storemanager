# network: VPC, 서브넷, Cloud NAT.
#
# 기존 `deploy/gcp/bootstrap-production.sh` 의 ensure_network 와 같은 자원을 선언한다.
# 이름과 성질을 바꾸지 않는다. 바꾸면 부트스트랩과 Terraform 이 서로 다른 것을 만든다.

resource "google_compute_network" "main" {
  project = var.project_id
  name    = var.network_name

  # 자동 서브넷을 끄면 리전마다 대역이 저절로 생기지 않는다. 데이터 주권 요건상
  # 서울 밖에 자원이 서는 경로를 열어 두지 않는다.
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

resource "google_compute_subnetwork" "run" {
  project       = var.project_id
  name          = var.subnet_name
  region        = var.region
  network       = google_compute_network.main.id
  ip_cidr_range = var.subnet_cidr

  # Google API 로 나가는 트래픽이 공인 IP 없이 사설 경로를 타게 한다.
  private_ip_google_access = true
}

# Cloud Run 서비스 에이전트가 이 서브넷을 쓸 수 있어야 직접 VPC 접속이 성립한다.
# 이 바인딩이 없으면 서비스 배포가 네트워크 단계에서 거부된다.
resource "google_compute_subnetwork_iam_member" "run_agent" {
  project    = var.project_id
  region     = var.region
  subnetwork = google_compute_subnetwork.run.name
  role       = "roles/compute.networkUser"
  member     = "serviceAccount:service-${var.project_number}@serverless-robot-prod.iam.gserviceaccount.com"
}

# ── 외부 송신 ────────────────────────────────────────────────────────────────
# 🔴 **지금 이 NAT 를 지나는 트래픽은 없다.** 종전 주석은 *"NAT 가 없으면 외부 API 호출이
#    조용히 타임아웃된다"* 고 적었는데 사실과 다르다. runtime 모듈이 Cloud Run 을
#    `egress = "PRIVATE_RANGES_ONLY"` 로 설정하고, 공식 문서가 그 설정을 이렇게 규정한다.
#
#        "Sends only traffic to internal addresses through the VPC network."
#
#    따라서 DeepSeek·OpenAI·공공데이터 호출은 VPC 를 아예 거치지 않고 Cloud Run 기본
#    인터넷 경로로 나간다. NAT 가 없어도 그 호출들은 성공한다.
#
# ⚠️ 그러면 왜 남겨 두는가. 두 가지 때문이다. 첫째, 발신 IP 를 고정해야 하는 외부 서비스가
#    생기면(기업마당·공공데이터포털의 IP 등록, 결제 대행사) NAT 가 그 전제다. 둘째,
#    삭제했다가 다시 만들면 자동 할당 IP 가 달라지므로 등록을 다시 해야 한다.
#
# 🔒 고정 IP 가 실제로 필요해지면 **두 곳을 함께** 바꿔야 한다. 하나만 바꾸면 효과가 없다.
#    (1) 아래 `nat_ip_allocate_option` 을 `MANUAL_ONLY` 로 바꾸고 `google_compute_address`
#        를 예약해 `nat_ips` 에 넘긴다.
#    (2) runtime 모듈의 Cloud Run `egress` 를 `ALL_TRAFFIC` 으로 바꾼다.
#    대가는 모든 외부 호출이 NAT 를 지나면서 붙는 데이터 처리 요금과 콜드 스타트 지연이다.
resource "google_compute_router" "egress" {
  project = var.project_id
  name    = "${var.network_name}-egress"
  region  = var.region
  network = google_compute_network.main.id
}

resource "google_compute_router_nat" "egress" {
  project = var.project_id
  name    = "${var.network_name}-nat"
  region  = var.region
  router  = google_compute_router.egress.name

  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"

  subnetwork {
    name                    = google_compute_subnetwork.run.id
    source_ip_ranges_to_nat = ["ALL_IP_RANGES"]
  }

  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}
