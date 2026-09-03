output "repository_url" {
  description = "이미지 참조의 접두사."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}
