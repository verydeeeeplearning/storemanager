# storage: 사용자 업로드 오브젝트 버킷 (PLAN_63 Phase D).
#
# Supabase Storage 를 대체한다. 소비자는 `StoragePort` 만 알고 어느 구현인지 모른다
# (`src/infrastructure/storage/gcs_storage.py`).

resource "google_storage_bucket" "uploads" {
  project  = var.project_id
  name     = var.bucket_name
  location = var.region

  # 🔒 **균일 접근을 켠다.** 끄면 오브젝트마다 ACL 이 붙을 수 있고, 그 ACL 은 IAM 정책에
  #    나타나지 않는다. 즉 "누가 이 파일을 볼 수 있는가" 를 한 곳에서 답할 수 없게 된다.
  uniform_bucket_level_access = true

  # 🔒 사용자 업로드다(직원 사진 인증 등). 공개 노출은 사고이지 설정이 아니므로 막아 둔다.
  public_access_prevention = "enforced"

  versioning {
    enabled = true
  }

  # ⚠️ 버전을 켜면 삭제해도 용량이 줄지 않는다. 그래서 옛 버전을 정리한다. 30일은 실수로
  #    덮어쓴 것을 되찾기에 충분하고, 개인정보 보존 최소화 원칙과도 부딪히지 않는다.
  lifecycle_rule {
    condition {
      num_newer_versions         = 3
      days_since_noncurrent_time = 30
      with_state                 = "ARCHIVED"
    }
    action {
      type = "Delete"
    }
  }

  # 🔴 중단된 업로드는 요금을 내면서 아무 데도 나타나지 않는다. 목록에도 안 잡히므로
  #    사람이 발견할 방법이 사실상 없다.
  #
  # ⚠️ 이 동작의 조건은 **`age` 뿐이다.** 처음에 `days_since_noncurrent_time` 과
  #    `matches_prefix` 를 썼더니 `terraform validate` 는 통과하고 API 가 거부했다
  #    (*"Lifecycle rules must have a condition"*). validate 는 문법을 보지 의미를 보지
  #    않는다 — 초록이 옳음의 증거가 아닌 자리다.
  lifecycle_rule {
    condition {
      age = 7
    }
    action {
      type = "AbortIncompleteMultipartUpload"
    }
  }

  labels = {
    environment = "production"
    managed-by  = "terraform"
  }
}

# ── 오브젝트 접근 ────────────────────────────────────────────────────────────
# `objectAdmin` 이다. `objectCreator` 로는 되읽기가 안 되고, 되읽기는 포트 계약이다
# (`StoragePort.get` — 인입 워커가 `storage_key` 로 원본을 되읽는다).
resource "google_storage_bucket_iam_member" "object_access" {
  for_each = toset(var.object_admin_members)

  bucket = google_storage_bucket.uploads.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${each.value}"
}

# ── 서명 URL ─────────────────────────────────────────────────────────────────
# 🔴 **이것이 없으면 부분 실패한다.** Cloud Run 서비스 계정에는 개인키가 없어서 서명 URL 을
#    로컬에서 만들 수 없고 IAM `signBlob` 을 거쳐야 하는데, 그러려면 그 계정이 **자기
#    자신에 대해** 토큰 생성자여야 한다.
#
# ⚠️ 없을 때의 증상이 고약하다: 업로드도 되고 다운로드도 되는데 **서명 URL 만** 실패한다.
#    배포 직후 헬스체크는 전부 초록이고, 사용자가 사진 공유 링크를 열 때 처음 드러난다.
resource "google_service_account_iam_member" "self_token_creator" {
  for_each = toset(var.signing_service_accounts)

  service_account_id = "projects/${var.project_id}/serviceAccounts/${each.value}"
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${each.value}"
}
