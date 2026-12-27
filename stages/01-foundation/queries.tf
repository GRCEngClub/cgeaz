# Saved KQL for the two FAFO tripwires. Queries live as files so the repo is the
# source of truth; Log Analytics holds the runnable copy an assessor can open.

resource "azurerm_log_analytics_saved_search" "kv_secret_reads" {
  name                       = "cge-kv-secret-reads"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.grc.id
  category                   = "GRC"
  display_name               = "Key Vault secret reads by non-pipeline identities"
  query                      = file("${path.module}/../../queries/kv-secret-reads.kql")
}

resource "azurerm_log_analytics_saved_search" "failed_remediations" {
  name                       = "cge-failed-remediation-tasks"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.grc.id
  category                   = "GRC"
  display_name               = "Failed policy remediation tasks"
  query                      = file("${path.module}/../../queries/failed-remediation-tasks.kql")
}
