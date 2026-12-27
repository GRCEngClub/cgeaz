#!/usr/bin/env python3
"""Seed the 800-53 Rev 5 catalog subset and the FedRAMP Moderate crosswalk.

Run after seed_frameworks.py:

    COSMOS_ENDPOINT=$(cd ../../stages/03-evidence-store && terraform output -raw cosmos_endpoint) \
        python3 seed_federal.py

The catalog is the evidence-producing subset this pipeline can actually observe.
The SSP imports the official FedRAMP Moderate profile; these rows are the local
crosswalk from collected findings to Rev 5 control IDs.
"""

import os
import sys

from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential

CONTROLS = [
    ("ac-2", "Account Management"),
    ("ac-3", "Access Enforcement"),
    ("ac-6", "Least Privilege"),
    ("au-2", "Event Logging"),
    ("au-6", "Audit Record Review, Analysis, and Reporting"),
    ("au-12", "Audit Record Generation"),
    ("cm-6", "Configuration Settings"),
    ("cm-7", "Least Functionality"),
    ("cp-9", "System Backup"),
    ("ia-2", "Identification and Authentication (Organizational Users)"),
    ("ra-5", "Vulnerability Monitoring and Scanning"),
    ("sc-7", "Boundary Protection"),
    ("sc-8", "Transmission Confidentiality and Integrity"),
    ("sc-12", "Cryptographic Key Establishment and Management"),
    ("sc-13", "Cryptographic Protection"),
    ("sc-28", "Protection of Information at Rest"),
    ("si-4", "System Monitoring"),
]

MAPPINGS = [
    {
        "id": "map-kv-purge",
        "findingType": "purge-protection-disabled",
        "controlIds": ["cp-9", "sc-12"],
        "source": "keyvault-collector",
    },
    {
        "id": "map-kv-rbac",
        "findingType": "rbac-authorization-disabled",
        "controlIds": ["ac-3", "ac-6"],
        "source": "keyvault-collector",
    },
    {
        "id": "map-kv-public",
        "findingType": "public-network-enabled",
        "controlIds": ["sc-7"],
        "source": "keyvault-collector",
    },
    {
        "id": "map-https",
        "displayNameContains": "https",
        "controlIds": ["sc-8"],
        "source": "defender-assessments",
    },
    {
        "id": "map-tls",
        "displayNameContains": "tls",
        "controlIds": ["sc-8", "sc-13"],
        "source": "defender-assessments",
    },
    {
        "id": "map-public-blob",
        "displayNameContains": "public",
        "controlIds": ["ac-3", "sc-7"],
        "source": "defender-assessments",
    },
    {
        "id": "map-nsg",
        "displayNameContains": "management port",
        "controlIds": ["sc-7", "cm-7"],
        "source": "defender-assessments",
    },
    {
        "id": "map-owner",
        "displayNameContains": "owner",
        "controlIds": ["ac-2", "ac-6"],
        "source": "defender-assessments",
    },
    {
        "id": "map-diagnostics",
        "displayNameContains": "diagnostic",
        "controlIds": ["au-2", "au-12"],
        "source": "defender-assessments",
    },
    {
        "id": "map-defender",
        "displayNameContains": "defender",
        "controlIds": ["ra-5", "si-4"],
        "source": "defender-assessments",
    },
]


def main() -> int:
    endpoint = os.environ.get("COSMOS_ENDPOINT")
    if not endpoint:
        print("Set COSMOS_ENDPOINT (see docstring).", file=sys.stderr)
        return 1

    db = CosmosClient(endpoint, DefaultAzureCredential()).get_database_client(
        os.environ.get("COSMOS_DATABASE", "grc")
    )
    frameworks = db.get_container_client("frameworks")
    mappings = db.get_container_client("mappings")

    frameworks.upsert_item(
        {
            "id": "nist-800-53-r5",
            "frameworkId": "nist-800-53-r5",
            "type": "framework",
            "name": "NIST SP 800-53 Rev 5",
            "profile": "fedramp-moderate",
        }
    )
    frameworks.upsert_item(
        {
            "id": "fedramp-moderate",
            "frameworkId": "nist-800-53-r5",
            "type": "profile",
            "name": "FedRAMP Moderate",
            "oscalProfile": (
                "https://raw.githubusercontent.com/GSA/fedramp-automation/"
                "master/dist/content/rev5/baselines/json/"
                "FedRAMP_rev5_MODERATE-baseline_profile.json"
            ),
        }
    )
    for control_id, title in CONTROLS:
        frameworks.upsert_item(
            {
                "id": f"80053-{control_id}",
                "frameworkId": "nist-800-53-r5",
                "type": "control",
                "controlId": control_id,
                "title": title,
            }
        )

    for row in MAPPINGS:
        mappings.upsert_item({**row, "frameworkId": "nist-800-53-r5"})

    print(
        f"seeded {2 + len(CONTROLS)} framework documents and "
        f"{len(MAPPINGS)} mappings into {endpoint}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
