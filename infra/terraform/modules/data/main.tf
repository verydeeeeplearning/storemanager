# data: 주 DB 와 지식 플레인 DB.
#
# 🔴 **왜 둘로 나뉘는가** (PLAN_62 D62-09). Cloud SQL 은 Apache AGE 를 지원하지 않는다
#    (공식 문서 2026-09-03 조회. pgvector 는 지원한다). 지식 플레인은 `CREATE EXTENSION age`
#    를 요구하므로 관리형으로 갈 수 없고 GCE 자체 호스팅으로 남는다.
#    새로 생긴 제약이 아니라 PLAN_32 Q4 가 2026-06-25 에 같은 이유로 내린 결정이다.

# ── 주 DB: Cloud SQL for PostgreSQL ─────────────────────────────────────────
# 사설 접속만 연다. 공인 IP 를 켜면 인터넷에서 도달 가능한 표면이 생기고, 그 표면은
# 방화벽 규칙 하나가 잘못되는 것으로 열린다.
resource "google_compute_global_address" "private_service_range" {
  project       = var.project_id
  name          = "${var.instance_name}-psa"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = var.network_self_link
}

resource "google_service_networking_connection" "private_service_access" {
  network                 = var.network_self_link
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_service_range.name]
}

resource "google_sql_database_instance" "primary" {
  project          = var.project_id
  name             = var.instance_name
  region           = var.region
  database_version = "POSTGRES_16"

  # 🔒 운영 인스턴스를 실수로 지우는 것을 막는다. 지울 때는 이 값을 먼저 바꿔야 하고,
  #    그 변경이 리뷰에 남는다.
  deletion_protection = true

  depends_on = [google_service_networking_connection.private_service_access]

  settings {
    tier              = var.sql_tier
    availability_type = var.sql_availability_type
    disk_type         = "PD_SSD"
    disk_autoresize   = true

    ip_configuration {
      ipv4_enabled    = false
      private_network = var.network_self_link
      ssl_mode        = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      start_time                     = "17:00"
      transaction_log_retention_days = 7

      backup_retention_settings {
        retained_backups = 14
      }
    }

    maintenance_window {
      day          = 2
      hour         = 18
      update_track = "stable"
    }
  }
}

resource "google_sql_database" "storeos" {
  project  = var.project_id
  instance = google_sql_database_instance.primary.name
  name     = var.database_name
}

# ── 지식 플레인 DB: GCE 자체 호스팅 ─────────────────────────────────────────
# ⚠️ 관리형이 아니므로 백업과 패치가 우리 몫이다. 그 부담은 AGE 때문에 불가피하다.
resource "google_compute_disk" "knowledge_plane" {
  project = var.project_id
  name    = "${var.knowledge_plane_name}-data"
  type    = "pd-ssd"
  zone    = var.zone
  size    = var.knowledge_plane_disk_gb
}

resource "google_compute_instance" "knowledge_plane" {
  project      = var.project_id
  name         = var.knowledge_plane_name
  zone         = var.zone
  machine_type = var.knowledge_plane_machine_type

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-12"
      size  = 20
    }
  }

  # 데이터를 부팅 디스크와 분리한다. 인스턴스를 다시 만들어도 데이터가 남는다.
  attached_disk {
    source      = google_compute_disk.knowledge_plane.id
    device_name = "kp-data"
  }

  network_interface {
    network    = var.network_self_link
    subnetwork = var.subnet_id
    # 공인 IP 를 주지 않는다. 외부 송신은 Cloud NAT 를 탄다.
  }

  service_account {
    email  = var.runtime_service_account
    scopes = ["cloud-platform"]
  }

  # 🔒 태그로 방화벽 대상을 좁힌다. 대상을 넓히면 같은 VPC 의 모든 워크로드가 붙을 수 있다.
  tags = ["kp-db"]

  labels = {
    environment = "production"
    managed-by  = "terraform"
  }
}

resource "google_compute_firewall" "knowledge_plane_ingress" {
  project = var.project_id
  name    = "${var.knowledge_plane_name}-ingress"
  network = var.network_self_link

  allow {
    protocol = "tcp"
    ports    = ["5432"]
  }

  # Cloud Run 이 서는 서브넷 대역만 연다.
  source_ranges = [var.subnet_cidr]
  target_tags   = ["kp-db"]
}
