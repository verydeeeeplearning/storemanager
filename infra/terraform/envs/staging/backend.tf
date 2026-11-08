terraform {
  backend "gcs" {
    # Bucket is supplied only after a new project/state bucket is approved.
    prefix = "plan76/staging"
  }
}
