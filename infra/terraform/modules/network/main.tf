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
# Cloud Run 이 private-ranges-only 로 나가더라도 외부 API(DeepSeek·OpenAI·공공데이터)를
# 불러야 한다. NAT 가 없으면 그 호출이 조용히 타임아웃된다.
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
