# secrets: Secret Manager 항목과 접근 바인딩.
#
# 🔴 **값을 여기에 두지 않는다.** Terraform state 는 리소스의 현재 값을 평문으로 담으므로
#    `google_secret_manager_secret_version` 을 선언하면 시크릿이 state 로 들어간다.
#    이 모듈은 **그릇만** 만들고, 값은 사람이 콘솔이나 gcloud 로 넣는다.
#    test/unit/deploy/test_terraform_layout.py 가 값의 모양을 금지 패턴으로 잡는다.
#
# 복제 정책은 부트스트랩과 같다. 서울 단일 리전 user-managed 복제여야 데이터 주권이 선다.
# Cloud Run 은 리전 전용 시크릿 API 를 마운트하지 못하므로, 전역 시크릿에 서울 복제본
# 하나를 두는 형태가 거주성과 연동을 동시에 만족시키는 유일한 조합이다.

resource "google_secret_manager_secret" "entries" {
  for_each = toset(var.secret_ids)

  project   = var.project_id
  secret_id = each.value

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }

  labels = {
    environment = "production"
    managed-by  = "terraform"
  }
}

# 시크릿별 접근 주체. 목록에 없는 계정은 읽지 못한다.
#
# ⚠️ 넓게 주고 싶어지는 자리다. 그러나 런타임 시크릿 전부를 한 계정에 몰아 주면
#    마이그레이션 Job 이 결제 키를 읽을 수 있게 되는 식으로 경계가 조용히 사라진다.
locals {
  accessor_pairs = flatten([
    for secret_id, accounts in var.accessor_by_secret : [
      for account in accounts : {
        key       = "${secret_id}:${account}"
        secret_id = secret_id
        account   = account
      }
    ]
  ])
}

resource "google_secret_manager_secret_iam_member" "accessors" {
  for_each = { for pair in local.accessor_pairs : pair.key => pair }

  project   = var.project_id
  secret_id = google_secret_manager_secret.entries[each.value.secret_id].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.account}"
}
