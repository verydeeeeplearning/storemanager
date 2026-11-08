terraform {
  required_version = ">= 1.15.8, < 2.0.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "6.50.0"
    }
  }
}

provider "google" {
  project               = var.project_id
  region                = local.plan.gcp.region
  user_project_override = true
  billing_project       = var.project_id
}
