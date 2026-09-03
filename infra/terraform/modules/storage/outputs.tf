output "bucket_name" {
  description = "업로드 버킷 이름. 런타임이 `GCS_STORAGE_BUCKET` 으로 받는다."
  value       = google_storage_bucket.uploads.name
}

output "bucket_url" {
  description = "버킷 gs:// URL. 운영 도구가 쓴다."
  value       = google_storage_bucket.uploads.url
}
