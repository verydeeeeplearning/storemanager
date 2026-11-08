variable "provision" {
  type        = bool
  default     = false
  description = "Opt in to new trial resources only after the separate Cloud approvals."
}

variable "project_id" {
  type    = string
  default = ""
  validation {
    condition     = var.project_id == "" || can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "Use a newly approved GCP project ID; no retired project is a default."
  }
}

variable "project_number" {
  type    = string
  default = ""
  validation {
    condition     = var.project_number == "" || can(regex("^[0-9]{6,20}$", var.project_number))
    error_message = "Supply the new project's numeric ID without a project API data source."
  }
}

variable "approval" {
  type = object({
    gcp_contact     = optional(bool, false)
    resource_create = optional(bool, false)
    budget_ref      = optional(string, "")
    trial_ref       = optional(string, "")
    expires_at      = optional(string, "")
    cleanup_ref     = optional(string, "")
  })
  default = {}
}

variable "allow_cleanup" {
  type        = bool
  default     = false
  description = "Explicitly unlock only this new trial's deletion protections. No destroy is executed here."
}

variable "subnet_cidr" {
  type    = string
  default = "10.46.0.0/24"
  validation {
    condition = (can(cidrnetmask(var.subnet_cidr)) &&
      can(regex("^(10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.)", var.subnet_cidr)) &&
    try(tonumber(split("/", var.subnet_cidr)[1]) >= 16 && tonumber(split("/", var.subnet_cidr)[1]) <= 26, false))
    error_message = "The reviewed Direct VPC trial uses an RFC1918 IPv4 subnet between /16 and /26."
  }
}

variable "runtime" {
  type = object({
    enabled                 = optional(bool, false)
    migration_enabled       = optional(bool, false)
    execution_enabled       = optional(bool, false)
    image                   = optional(string, "")
    service_version         = optional(string, "")
    agent_server_url        = optional(string, "")
    auth_review_ref         = optional(string, "")
    migration_review_ref    = optional(string, "")
    adapters_review_ref     = optional(string, "")
    execution_review_ref    = optional(string, "")
    model_budget_review_ref = optional(string, "")
    env                     = optional(map(string), {})
    secret_versions         = optional(map(string), {})
  })
  default = {}
  validation {
    condition = alltrue([
      for key in keys(var.runtime.env) :
      !can(regex("(?i)(secret|password|token|api_key|_dsn$|database_url|private_key)", key))
    ])
    error_message = "runtime.env contains non-secret configuration only; mount secret versions instead."
  }
  validation {
    condition     = alltrue([for version in values(var.runtime.secret_versions) : can(regex("^[1-9][0-9]*$", version))])
    error_message = "Secret version inputs contain numeric version identifiers, never secret values or latest."
  }
}
