variable "location" {
  description = "Azure region for foundation resources."
  type        = string
  default     = "eastus"
}

variable "owner_email" {
  description = "Owner tag applied to governed resource groups; the POA&M generator resolves finding owners from it."
  type        = string
}

variable "environment" {
  description = "Environment name used in tags and resource names."
  type        = string
  default     = "dev"
}

variable "tag_policy_effect" {
  description = "Effect for the require-env-tag policy (Audit while onboarding, Deny once clean)."
  type        = string
  default     = "Audit"
  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.tag_policy_effect)
    error_message = "tag_policy_effect must be Audit, Deny, or Disabled."
  }
}

variable "public_blob_policy_effect" {
  description = "Effect for the deny-public-blob-access policy. This one has earned Deny."
  type        = string
  default     = "Deny"
  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.public_blob_policy_effect)
    error_message = "public_blob_policy_effect must be Audit, Deny, or Disabled."
  }
}

variable "kv_purge_policy_effect" {
  description = "Effect for Key Vault purge protection. Audit until every vault is recoverable."
  type        = string
  default     = "Audit"
  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.kv_purge_policy_effect)
    error_message = "kv_purge_policy_effect must be Audit, Deny, or Disabled."
  }
}

variable "app_tls_policy_effect" {
  description = "Effect for App Service minimum TLS 1.2. Audit while legacy apps are inventoried."
  type        = string
  default     = "Audit"
  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.app_tls_policy_effect)
    error_message = "app_tls_policy_effect must be Audit, Deny, or Disabled."
  }
}

variable "nsg_mgmt_policy_effect" {
  description = "Effect for NSG rules that open SSH/RDP to the internet. Audit first; Deny after owners close the holes."
  type        = string
  default     = "Audit"
  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.nsg_mgmt_policy_effect)
    error_message = "nsg_mgmt_policy_effect must be Audit, Deny, or Disabled."
  }
}
