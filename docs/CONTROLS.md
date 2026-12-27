# Control Mappings

Every policy, collector, report, and gate rule in this repo, mapped to the NIST CSF 2.0
category it serves. Federal-track rows also name the 800-53 Rev 5 control the finding
crosswalks to. This file is what turns the repo from code into a control catalog —
and it's a first-class criterion on the capstone rubric.

800-53 crosswalk for the controls this fork added:

| Component | 800-53 Rev 5 |
|---|---|
| `cge-audit-kv-purge-protection` | CP-9, SC-12 |
| `cge-audit-app-min-tls` | SC-8, SC-13 |
| `cge-audit-nsg-mgmt-ports` | SC-7, CM-7 |
| Key Vault collector | CM-6, SC-12 |
| OSCAL SSP | CA-2, PL-2 |
| Key Vault secret-read query | AU-6, AU-12 |
| Failed remediation query | SI-2, CA-7 |

## Stage 01 — Foundation

| Component | What it does | CSF 2.0 |
|---|---|---|
| Management group hierarchy + initiative assignment | Controls inherit to every current and future subscription — compliance by design | GV.PO, GV.OC |
| `cge-require-env-tag-rg` (Audit) | Inventory hygiene; owner accountability feeds the POA&M | ID.AM |
| `cge-deny-public-blob` (Deny) | Prevents public blob exposure at the API, before the resource exists | PR.DS |
| `cge-dine-storage-diagnostics` (DeployIfNotExists) | Logging that enforces its own coverage | PR.PS, DE.CM |
| `cge-audit-kv-purge-protection` (Audit) | Vault keys and secrets cannot be purged | PR.DS, PR.IR |
| `cge-audit-app-min-tls` (Audit) | App Service TLS floor at 1.2 | PR.DS |
| `cge-audit-nsg-mgmt-ports` (Audit) | SSH/RDP not open to the internet | PR.IR, PR.PS |
| Remediation identity (user-assigned, whitelist roles) | Every automated change has a named, auditable author | PR.AA, GV.RR |
| Log Analytics workspace + Activity Log routing | Central audit trail beyond the 90-day default | DE.CM, PR.PS |

## Stage 03 — Evidence Store

| Component | What it does | CSF 2.0 |
|---|---|---|
| Cosmos DB (assessments / frameworks / mappings) | Owned evidence schema; collect once, crosswalk to every framework | GV.OV, ID.RA |
| WORM immutability policy on `reports` | Artifacts tamper-proof by platform guarantee | PR.DS |
| Shared keys disabled + data-plane RBAC | Identity or nothing; no credentials to steal or rotate | PR.AA |
| Collector Function (Security Reader + Cosmos write only) | Continuous control-test capture with lineage; cannot alter what it observes | DE.CM, ID.RA |
| Key Vault collector (Key Vault Reader + Cosmos write) | Vault configuration snapshots with lineage; cannot read secret values | ID.AM, PR.DS |
| `keyvaults` container (`/subscriptionId`) | Scale-by-scope store for vault evidence | ID.AM |
| Collector/reporter identity split | The recorder of facts cannot author the narrative — SoD by role scopes | PR.AA, GV.RR |

## Stage 04 — Reporting

| Component | What it does | CSF 2.0 |
|---|---|---|
| POA&M generator (daily, SLA-dated) | Weakness management with owners and dates, from the store only | ID.IM, GV.RM |
| SAR generator (weekly) | Assessment reporting where every number traces to a stored document | ID.RA, GV.OV |
| OSCAL SSP generator (weekly) | FedRAMP Moderate shape SSP from the store only | GV.OV, ID.RA |
| 800-53 Rev 5 catalog + mappings | Collect once, crosswalk findings to Rev 5 | GV.OV, ID.RA |

## Stage 06 — Enforcement

| Component | What it does | CSF 2.0 |
|---|---|---|
| `cge-fix-public-blob` (Modify, mode ladder) | Auto-remediation through the dedicated identity; human-approved in dry-run | PR.DS, RS.MI |
| `remediation_mode` variable | Escalation is a reviewed diff — automation acts, humans authorize | GV.PO, GV.RR |

## Repo gates (policy/)

| Rule | Mistake it makes unmergeable | CSF 2.0 |
|---|---|---|
| `storage.rego` | Pipeline storage below the pipeline's own standard | PR.DS |
| `policy_identity.rego` | Remediation that silently never runs | PR.PS |
| `broad_roles.rego` | Owner/Contributor grants in governance code | PR.AA |
| `drift.yml` + KQL tripwire | Out-of-band change going unnoticed | DE.CM, DE.AE |
| `queries/kv-secret-reads.kql` | Human Key Vault secret reads | DE.CM, PR.DS |
| `queries/failed-remediation-tasks.kql` | Enforcement loop failures | RS.MI, DE.AE |
