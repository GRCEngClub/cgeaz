variable "baseline_plans" {
  description = "Defender plans the course baseline requires at Standard, mapped to their subplan (Azure stamps a default subplan on enablement; omitting it in config forces replacement on every run — we validated that churn so you don't have to). Empty string = no subplan. Each plan has a 30-day free trial; teardown flips them back to Free."
  type        = map(string)
  # This fork: StorageAccounts (DefenderForStorageV2) removed on purpose, below the course
  # baseline. It bills per storage account after the 30-day trial, several times this
  # sandbox's $10/month budget. Removing the key destroys the pricing resource, which sets
  # the plan back to Free. Accepted as RA-004 (docs/RISK-ACCEPTANCES.md) with compensating
  # controls. Re-add the line to turn it back on.
  default = {
    KeyVaults = "PerKeyVault"
  }
}
