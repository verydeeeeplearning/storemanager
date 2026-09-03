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
    # 🔴 에디션을 명시한다. 선언하지 않으면 API 가 기본값을 잡는데, 2026-09-03 실측에서
    #    그 기본값이 ENTERPRISE_PLUS 였고 `db-custom-*` 등급을 거부했다
    #    (`Invalid Tier (db-custom-1-3840) for (ENTERPRISE_PLUS) Edition`).
    #
    #    ⚠️ 이것은 오류로 끝나서 다행인 경우다. 만약 등급이 두 에디션 모두에서 유효했다면
    #    **더 비싼 에디션으로 조용히 만들어졌을 것이다.** 기본값에 비용이 달려 있으면
    #    명시한다.
    edition           = "ENTERPRISE"
    tier              = var.sql_tier
    availability_type = var.sql_availability_type
    disk_type         = "PD_SSD"
    disk_autoresize   = true

    # 🔴 **위쪽의 `deletion_protection` 과 다른 장치다.** 그것은 Terraform 이 이 자원을
    #    지우는 것만 막고, 콘솔·`gcloud`·API 로 지우는 것은 막지 못한다. 이것이 API 쪽
    #    잠금이며, 켜져 있으면 어느 경로로도 먼저 풀지 않고는 지울 수 없다.
    #
    # ⚠️ 이름이 비슷해서 하나만 켜 두고 보호된다고 읽기 쉽다. 실측(2026-09-03)에서 API 쪽이
    #    `False` 였다 — 즉 리뷰를 거치지 않는 경로가 열려 있었다.
    deletion_protection_enabled = true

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

    # 🔒 IAM 데이터베이스 인증을 켠다. 이것이 없으면 아래 `google_sql_user` 의
    #    `CLOUD_IAM_SERVICE_ACCOUNT` 계정으로 붙을 수 없다.
    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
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

  # 🔴 **이것이 없으면 VM 은 빈 Debian 이다.** 실측(2026-09-03): Postgres 도, 포맷된 데이터
  #    디스크도 없었다. 스크립트가 Docker 를 깔고, 디스크를 마운트하고, 로컬 개발과 같은
  #    Dockerfile 로 이미지를 빌드해 띄운다. 레시피 파일의 해시가 이미지 태그가 되므로
  #    레시피가 바뀌면 다음 부팅에서 다시 빌드하고, 바뀌지 않으면 건너뛴다.
  #
  # ⚠️ 레시피는 `deploy/local/kp-db/` **하나**다. 여기서 복사본을 두면 로컬과 운영의 AGE
  #    버전이 조용히 갈라진다. `file()` 로 그 파일을 그대로 읽어 넣는다.
  # 🔴 **`metadata_startup_script` 인자를 쓰지 않는다.** 그 인자는 provider 가 ForceNew 로
  #    선언해서 스크립트 한 글자만 바꿔도 **인스턴스를 지우고 다시 만든다.** 실측(2026-09-04):
  #    스크립트 수정 두 번에 재생성이 두 번 일어났다. 데이터 디스크는 별도 리소스라 남지만
  #    사설 IP 가 바뀌고(10.20.0.2 → 10.20.0.3), 그 IP 를 담은 DSN 이 있었다면 전부 낡는다.
  #    `metadata` 지도의 `startup-script` 키는 같은 일을 하면서 제자리에서 갱신된다.
  metadata = {
    startup-script = templatefile("${path.module}/kp_startup.sh.tftpl", {
      dockerfile  = local.kp_dockerfile
      initdb_sql  = local.kp_initdb_sql
      recipe_hash = local.kp_recipe_hash
    })
  }

  # 🔒 태그로 방화벽 대상을 좁힌다. 대상을 넓히면 같은 VPC 의 모든 워크로드가 붙을 수 있다.
  tags = ["kp-db"]

  # ⚠️ **이 허용은 상시로 남는다.** `service_account`·`machine_type`·`min_cpu_platform` 등은
  #    켜진 인스턴스에서 바꿀 수 없어서, 이 값 없이는 신원 교체 자체가 불가능하다. 그러나
  #    켜 두면 **plan 이 *"updated in-place"* 로 보이는 변경이 실제로는 DB 를 멈춘다.**
  #
  # 🔒 그래서 `machine_type` 같은 값을 고칠 때는 plan 문구를 믿지 말고 이 목록에 든
  #    속성인지 먼저 확인한다. 적용 중 재기동을 견디지 못하는 작업이 돌고 있으면 기다린다.
  #
  #    지금 이것을 켜는 이유는 신원 교체다. 이 VM 이 주 DB 의 소유자 롤 DSN 을 읽는
  #    계정으로 돌고 있었고(감사 2026-09-03), 그것을 두는 쪽이 재기동보다 훨씬 나쁘다.
  allow_stopping_for_update = true

  labels = {
    environment = "production"
    managed-by  = "terraform"
  }
}

# ── 지식 플레인 백업 ─────────────────────────────────────────────────────────
# 🔴 **자체 호스팅의 대가를 여기서 지불한다.** 위 주석이 *"백업과 패치가 우리 몫이다"* 라고
#    적어 두었는데, 실측(2026-09-03) 결과 그 디스크에 **어떤 백업 정책도 없었다.** 관리형을
#    포기했으면 그 자리를 우리가 채워야 하고, 채우지 않으면 포기만 남는다.
#
# ⚠️ Cloud SQL 과 달리 여기에는 시점 복구가 없다. 스냅숏 사이에 쓴 것은 사라진다. OKF 는
#    외부 공개 자료를 색인한 것이라 재색인으로 복구할 수 있지만, 재색인에는 임베딩 비용이
#    다시 든다. 그 비용이 스냅숏 보관 비용보다 크다.
resource "google_compute_resource_policy" "knowledge_plane_snapshots" {
  project = var.project_id
  name    = "${var.knowledge_plane_name}-snapshots"
  region  = var.region

  snapshot_schedule_policy {
    schedule {
      daily_schedule {
        days_in_cycle = 1
        # UTC 다. 17:00 UTC = 한국 새벽 2시로, Cloud SQL 백업 창과 같은 시각이다.
        start_time = "17:00"
      }
    }

    retention_policy {
      max_retention_days = 14
      # 🔒 정책을 지워도 스냅숏은 남긴다. `DELETE` 로 두면 정책을 실수로 지우는 순간
      #    과거 백업이 **함께** 사라진다 — 되돌릴 수 없는 실수가 한 번의 조작이 된다.
      on_source_disk_delete = "KEEP_AUTO_SNAPSHOTS"
    }

    snapshot_properties {
      storage_locations = [var.region]
      labels = {
        environment = "production"
        managed-by  = "terraform"
      }
    }
  }
}

resource "google_compute_disk_resource_policy_attachment" "knowledge_plane_snapshots" {
  project = var.project_id
  zone    = var.zone
  name    = google_compute_resource_policy.knowledge_plane_snapshots.name
  disk    = google_compute_disk.knowledge_plane.name
}

locals {
  # 🔒 레시피는 로컬 개발의 것 하나다. 내용 해시가 이미지 태그가 된다.
  kp_dockerfile  = file("${path.module}/../../../../deploy/local/kp-db/Dockerfile")
  kp_initdb_sql  = file("${path.module}/../../../../deploy/local/kp-db/initdb/01-init-extensions.sql")
  kp_recipe_hash = substr(sha256("${local.kp_dockerfile}\n${local.kp_initdb_sql}"), 0, 12)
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

# 🔒 운영자 SSH 는 IAP 터널로만 들어온다. VM 에 공인 IP 가 없으므로 이것이 유일한 경로이고,
#    출처 대역은 Google 이 문서화한 IAP 전달 대역 하나뿐이다. 자격증명 발급
#    (`scripts/ops/provision_db_credentials.py kp`)과 `migrate_kp.py` 가 이 경로를 쓴다.
#
# ⚠️ 이 규칙이 열어 주는 것은 **IAP 를 통과한 뒤**의 22번 포트다. 누가 통과할 수 있는지는
#    IAM(`roles/iap.tunnelResourceAccessor`)이 정하고, 그 안에서 sudo 는 OS Login
#    (`roles/compute.osAdminLogin`)이 정한다. 방화벽은 세 겹 중 바깥 겹이다.
resource "google_compute_firewall" "knowledge_plane_iap_ssh" {
  project = var.project_id
  name    = "${var.knowledge_plane_name}-iap-ssh"
  network = var.network_self_link

  allow {
    protocol = "tcp"
    # 🔴 5432 도 연다. 자격증명 발급이 `start-iap-tunnel … 5432` 로 Postgres 를 로컬로 끌어오는데,
    #    IAP 는 터널을 열기 전에 대상 포트로 시험 접속을 하고 그것이 이 규칙을 지난다.
    #    실측(2026-09-04): 22 만 열었을 때 *"4003: failed to connect to backend (port 5432)"*.
    #    여전히 IAP 를 통과한 주체만 닿는다 — 이 대역은 인터넷이 아니라 IAP 전달 대역이다.
    ports = ["22", "5432"]
  }

  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["kp-db"]
}

# ── IAM 데이터베이스 사용자 ───────────────────────────────────────────────────
#
# 🔒 **암호를 만들지 않는다.** 암호를 두면 그 값이 Terraform state 와 Secret Manager 양쪽에
#    살고, 회전해야 할 자격증명이 하나 늘어난다. IAM 인증은 단명 토큰을 쓰므로 저장할 값이
#    아예 없다. 이 레포는 자격증명 노출 사고를 이미 한 번 겪었다(`.env.bak.20260815`).
#
# ⚠️ 사용자 이름에서 `.gserviceaccount.com` 을 뗀다. Postgres 사용자명 길이 제한 때문이며
#    공식 문서가 그렇게 요구한다(2026-09-03 확인). 붙인 채로 만들면 계정은 생기지만 인증이
#    맞지 않아 **연결이 조용히 거부된다.**
resource "google_sql_user" "iam_service_accounts" {
  for_each = toset(var.iam_database_accounts)

  project  = var.project_id
  instance = google_sql_database_instance.primary.name
  name     = trimsuffix(each.value, ".gserviceaccount.com")
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}
