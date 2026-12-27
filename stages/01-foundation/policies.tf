# Three policies, one initiative, assigned once at mg-grc-sandbox.
# Every subscription that ever joins the sandbox group inherits all of it. (CSF: GV.PO, PR.DS, PR.PS)

# --- 1. Require the `env` tag on resource groups (inventory hygiene; POA&M owner resolution) ---

resource "azurerm_policy_definition" "require_env_tag" {
  name                = "cge-require-env-tag-rg"
  display_name        = "Resource groups must carry an env tag"
  policy_type         = "Custom"
  mode                = "All"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Audit"
    }
  })

  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.Resources/subscriptions/resourceGroups" },
        { field = "tags['env']", exists = "false" }
      ]
    }
    then = { effect = "[parameters('effect')]" }
  })
}

# --- 2. Deny public blob access on storage accounts (clear-cut, framework-mandated: earned Deny) ---

resource "azurerm_policy_definition" "deny_public_blob" {
  name                = "cge-deny-public-blob"
  display_name        = "Storage accounts must not allow public blob access"
  policy_type         = "Custom"
  mode                = "Indexed"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Deny"
    }
  })

  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.Storage/storageAccounts" },
        { field = "Microsoft.Storage/storageAccounts/allowBlobPublicAccess", equals = "true" }
      ]
    }
    then = { effect = "[parameters('effect')]" }
  })
}

# --- 3. deployIfNotExists: storage accounts missing diagnostic settings get them, routed to the GRC workspace ---
# Logging that enforces its own coverage. Remediation runs AS the identity in identity.tf.

resource "azurerm_policy_definition" "storage_diagnostics" {
  name                = "cge-dine-storage-diagnostics"
  display_name        = "Storage accounts must route diagnostics to the GRC workspace"
  policy_type         = "Custom"
  mode                = "Indexed"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    workspaceId = {
      type     = "String"
      metadata = { displayName = "Log Analytics workspace resource ID" }
    }
  })

  policy_rule = jsonencode({
    if = {
      field  = "type"
      equals = "Microsoft.Storage/storageAccounts"
    }
    then = {
      effect = "DeployIfNotExists"
      details = {
        type = "Microsoft.Insights/diagnosticSettings"
        roleDefinitionIds = [
          # Monitoring Contributor
          "/providers/Microsoft.Authorization/roleDefinitions/749f88d5-cbae-40b8-bcfc-e573ddc772fa"
        ]
        existenceCondition = {
          allOf = [
            { field = "Microsoft.Insights/diagnosticSettings/workspaceId", equals = "[parameters('workspaceId')]" }
          ]
        }
        deployment = {
          properties = {
            mode = "incremental"
            parameters = {
              resourceName = { value = "[field('name')]" }
              workspaceId  = { value = "[parameters('workspaceId')]" }
              location     = { value = "[field('location')]" }
            }
            template = {
              "$schema"      = "https://schema.management.azure.com/schemas/2015-01-01/deploymentTemplate.json#"
              contentVersion = "1.0.0.0"
              parameters = {
                resourceName = { type = "string" }
                workspaceId  = { type = "string" }
                location     = { type = "string" }
              }
              resources = [
                {
                  type       = "Microsoft.Storage/storageAccounts/providers/diagnosticSettings"
                  apiVersion = "2021-05-01-preview"
                  name       = "[concat(parameters('resourceName'), '/Microsoft.Insights/ds-to-grc-workspace')]"
                  properties = {
                    workspaceId = "[parameters('workspaceId')]"
                    metrics = [
                      { category = "Transaction", enabled = true }
                    ]
                  }
                }
              ]
            }
          }
        }
      }
    }
  })
}

# --- 4. Key Vaults must have purge protection (FedRAMP Moderate CP-9 / SC-12) ---
# blast radius: Audit lists vaults whose keys and secrets can be permanently purged.
# Deny would block vault updates until purge protection is on; that is irreversible
# on the vault, so this stays Audit until every vault is inventoried.
# rollback: set kv_purge_policy_effect to Disabled and apply.
resource "azurerm_policy_definition" "kv_purge_protection" {
  name                = "cge-audit-kv-purge-protection"
  display_name        = "Key Vaults must have purge protection enabled"
  policy_type         = "Custom"
  mode                = "Indexed"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Audit"
    }
  })

  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.KeyVault/vaults" },
        {
          anyOf = [
            { field = "Microsoft.KeyVault/vaults/enablePurgeProtection", exists = "false" },
            { field = "Microsoft.KeyVault/vaults/enablePurgeProtection", equals = "false" }
          ]
        }
      ]
    }
    then = { effect = "[parameters('effect')]" }
  })
}

# --- 5. App Service minimum TLS 1.2 (FedRAMP Moderate SC-8) ---
# blast radius: Audit flags apps whose HTTPS floor is TLS 1.0/1.1. Deny would
# reject config writes on those apps, including the FAFO seed web app.
# rollback: set app_tls_policy_effect to Disabled and apply.
resource "azurerm_policy_definition" "app_min_tls" {
  name                = "cge-audit-app-min-tls"
  display_name        = "App Service apps must use TLS 1.2 or higher"
  policy_type         = "Custom"
  mode                = "Indexed"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Audit"
    }
  })

  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.Web/sites" },
        {
          anyOf = [
            { field = "Microsoft.Web/sites/siteConfig.minTlsVersion", exists = "false" },
            { field = "Microsoft.Web/sites/siteConfig.minTlsVersion", in = ["1.0", "1.1"] }
          ]
        }
      ]
    }
    then = { effect = "[parameters('effect')]" }
  })
}

# --- 6. NSGs must not expose SSH/RDP to the internet (FedRAMP Moderate SC-7) ---
# Alias paths cover both destinationPortRange and destinationPortRanges because
# the seed rule uses the plural form. Source covers *, Internet, and 0.0.0.0/0.
# blast radius: Audit records open management ports. Deny would block NSG writes
# that keep those rules. No packets are dropped until the effect is Deny.
# rollback: set nsg_mgmt_policy_effect to Disabled and apply.
resource "azurerm_policy_definition" "nsg_mgmt_ports" {
  name                = "cge-audit-nsg-mgmt-ports"
  display_name        = "NSGs must not allow SSH or RDP from the internet"
  policy_type         = "Custom"
  mode                = "All"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Audit"
    }
  })

  policy_rule = jsonencode({
    if = {
      allOf = [
        { field = "type", equals = "Microsoft.Network/networkSecurityGroups" },
        {
          count = {
            field = "Microsoft.Network/networkSecurityGroups/securityRules[*]"
            where = {
              allOf = [
                {
                  field  = "Microsoft.Network/networkSecurityGroups/securityRules[*].access"
                  equals = "Allow"
                },
                {
                  field  = "Microsoft.Network/networkSecurityGroups/securityRules[*].direction"
                  equals = "Inbound"
                },
                {
                  anyOf = [
                    {
                      field = "Microsoft.Network/networkSecurityGroups/securityRules[*].sourceAddressPrefix"
                      in    = ["*", "Internet", "0.0.0.0/0", "/0"]
                    },
                    {
                      field = "Microsoft.Network/networkSecurityGroups/securityRules[*].sourceAddressPrefixes[*]"
                      in    = ["*", "Internet", "0.0.0.0/0"]
                    }
                  ]
                },
                {
                  anyOf = [
                    {
                      field = "Microsoft.Network/networkSecurityGroups/securityRules[*].destinationPortRange"
                      in    = ["*", "22", "3389"]
                    },
                    {
                      field  = "Microsoft.Network/networkSecurityGroups/securityRules[*].destinationPortRanges[*]"
                      equals = "22"
                    },
                    {
                      field  = "Microsoft.Network/networkSecurityGroups/securityRules[*].destinationPortRanges[*]"
                      equals = "3389"
                    }
                  ]
                }
              ]
            }
          }
          greater = 0
        }
      ]
    }
    then = { effect = "[parameters('effect')]" }
  })
}

# --- The initiative: one assignment, whole-sandbox inheritance ---

resource "azurerm_management_group_policy_set_definition" "grc_baseline" {
  name                = "cge-grc-baseline"
  display_name        = "CGE-AZ GRC Baseline"
  policy_type         = "Custom"
  management_group_id = azurerm_management_group.sandbox.id

  parameters = jsonencode({
    tagEffect        = { type = "String", defaultValue = "Audit" }
    publicBlobEffect = { type = "String", defaultValue = "Deny" }
    kvPurgeEffect    = { type = "String", defaultValue = "Audit" }
    appTlsEffect     = { type = "String", defaultValue = "Audit" }
    nsgMgmtEffect    = { type = "String", defaultValue = "Audit" }
    workspaceId      = { type = "String" }
  })

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.require_env_tag.id
    parameter_values = jsonencode({
      effect = { value = "[parameters('tagEffect')]" }
    })
  }

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.deny_public_blob.id
    parameter_values = jsonencode({
      effect = { value = "[parameters('publicBlobEffect')]" }
    })
  }

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.storage_diagnostics.id
    parameter_values = jsonencode({
      workspaceId = { value = "[parameters('workspaceId')]" }
    })
  }

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.kv_purge_protection.id
    parameter_values = jsonencode({
      effect = { value = "[parameters('kvPurgeEffect')]" }
    })
  }

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.app_min_tls.id
    parameter_values = jsonencode({
      effect = { value = "[parameters('appTlsEffect')]" }
    })
  }

  policy_definition_reference {
    policy_definition_id = azurerm_policy_definition.nsg_mgmt_ports.id
    parameter_values = jsonencode({
      effect = { value = "[parameters('nsgMgmtEffect')]" }
    })
  }
}

resource "azurerm_management_group_policy_assignment" "grc_baseline" {
  name                 = "cge-grc-baseline"
  display_name         = "CGE-AZ GRC Baseline"
  policy_definition_id = azurerm_management_group_policy_set_definition.grc_baseline.id
  management_group_id  = azurerm_management_group.sandbox.id
  location             = var.location

  parameters = jsonencode({
    tagEffect        = { value = var.tag_policy_effect }
    publicBlobEffect = { value = var.public_blob_policy_effect }
    kvPurgeEffect    = { value = var.kv_purge_policy_effect }
    appTlsEffect     = { value = var.app_tls_policy_effect }
    nsgMgmtEffect    = { value = var.nsg_mgmt_policy_effect }
    workspaceId      = { value = azurerm_log_analytics_workspace.grc.id }
  })

  # Remediation effects (deployIfNotExists) execute AS this identity.
  # Without this block, Terraform applies cleanly and remediation silently never runs.
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.remediation.id]
  }
}
