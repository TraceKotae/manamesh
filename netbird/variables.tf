variable "netbird_token" {
  type        = string
  sensitive   = true
  description = <<-EOT
    NetBird service-user API token. Must be the ADMIN role: Terraform creates
    netbird_setup_key resources, and Network Admin has NO setup-key write
    (ADR-0013). Supplied via TF_VAR_netbird_token in the environment — never
    committed (interim per ADR-0009; sops in Phase 3).
  EOT
}

variable "netbird_management_url" {
  type        = string
  default     = "https://api.netbird.io"
  description = "Hosted NetBird API endpoint. Override only for a custom tenant domain."
}
