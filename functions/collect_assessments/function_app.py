"""CGE-AZ pipeline — Stage 3 collectors.

Timer fires nightly -> managed identity -> Defender assessments API and Key Vault
ARM reads -> Cosmos. One document per finding or vault per run, upserted on a
deterministic ID so re-runs refresh instead of duplicate. Every document carries
runId and collectedAt.
"""

import datetime
import hashlib
import logging
import os
import uuid

import azure.functions as func
import requests
from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential

app = func.FunctionApp()

ARM = "https://management.azure.com"
ASSESSMENTS_API = "2021-06-01"
KEYVAULT_API = "2022-07-01"


def _credential_and_token():
    credential = DefaultAzureCredential()
    token = credential.get_token(f"{ARM}/.default").token
    return credential, token


def _cosmos(credential, container_name):
    return (
        CosmosClient(os.environ["COSMOS_ENDPOINT"], credential)
        .get_database_client(os.environ["COSMOS_DATABASE"])
        .get_container_client(container_name)
    )


def _paged_get(url, token):
    while url:
        resp = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        yield from payload.get("value", [])
        url = payload.get("nextLink")


def _collect_assessments() -> dict:
    subscription_id = os.environ["SUBSCRIPTION_ID"]
    credential, token = _credential_and_token()
    run_id = str(uuid.uuid4())
    collected_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    container = _cosmos(credential, "assessments")

    url = (
        f"{ARM}/subscriptions/{subscription_id}"
        f"/providers/Microsoft.Security/assessments?api-version={ASSESSMENTS_API}"
    )
    written = 0
    for assessment in _paged_get(url, token):
        props = assessment.get("properties", {})
        resource_id = (
            props.get("resourceDetails", {}).get("Id")
            or props.get("resourceDetails", {}).get("id", "")
        )
        doc_id = hashlib.sha256(
            f"{assessment['name']}|{resource_id}".encode()
        ).hexdigest()[:32]
        container.upsert_item(
            {
                "id": doc_id,
                "subscriptionId": subscription_id,
                "assessmentId": assessment["name"],
                "displayName": props.get("displayName"),
                "status": props.get("status", {}).get("code"),
                "statusCause": props.get("status", {}).get("cause"),
                "severity": props.get("metadata", {}).get("severity"),
                "categories": props.get("metadata", {}).get("categories"),
                "resourceId": resource_id,
                "collectedAt": collected_at,
                "runId": run_id,
            }
        )
        written += 1

    logging.info("assessment run %s complete: %d documents", run_id, written)
    return {"runId": run_id, "written": written, "collectedAt": collected_at}


def _vault_findings(props: dict) -> list[str]:
    findings = []
    if not props.get("enablePurgeProtection"):
        findings.append("purge-protection-disabled")
    if not props.get("enableRbacAuthorization"):
        findings.append("rbac-authorization-disabled")
    public = (props.get("publicNetworkAccess") or "Enabled").lower()
    if public != "disabled":
        findings.append("public-network-enabled")
    return findings


def _collect_keyvaults() -> dict:
    subscription_id = os.environ["SUBSCRIPTION_ID"]
    credential, token = _credential_and_token()
    run_id = str(uuid.uuid4())
    collected_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    container = _cosmos(credential, "keyvaults")

    url = (
        f"{ARM}/subscriptions/{subscription_id}"
        f"/providers/Microsoft.KeyVault/vaults?api-version={KEYVAULT_API}"
    )
    written = 0
    for vault in _paged_get(url, token):
        detail = requests.get(
            f"{ARM}{vault['id']}?api-version={KEYVAULT_API}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        detail.raise_for_status()
        body = detail.json()
        props = body.get("properties", {})
        findings = _vault_findings(props)
        doc_id = hashlib.sha256(vault["id"].lower().encode()).hexdigest()[:32]
        container.upsert_item(
            {
                "id": doc_id,
                "subscriptionId": subscription_id,
                "resourceId": vault["id"],
                "name": vault.get("name"),
                "location": vault.get("location"),
                "enablePurgeProtection": bool(props.get("enablePurgeProtection")),
                "enableRbacAuthorization": bool(props.get("enableRbacAuthorization")),
                "enableSoftDelete": bool(props.get("enableSoftDelete")),
                "publicNetworkAccess": props.get("publicNetworkAccess") or "Enabled",
                "findings": findings,
                "status": "Unhealthy" if findings else "Healthy",
                "collectedAt": collected_at,
                "runId": run_id,
            }
        )
        written += 1

    logging.info("key vault run %s complete: %d documents", run_id, written)
    return {"runId": run_id, "written": written, "collectedAt": collected_at}


@app.timer_trigger(schedule="0 0 5 * * *", arg_name="timer", run_on_startup=False)
def collect_nightly(timer: func.TimerRequest) -> None:
    """Nightly sweep at 05:00 UTC — midnight-ish US Eastern."""
    _collect_assessments()
    _collect_keyvaults()


@app.route(route="collect", auth_level=func.AuthLevel.FUNCTION)
def collect_now(req: func.HttpRequest) -> func.HttpResponse:
    """Manual trigger for labs and demos: hit the endpoint, get the run summary."""
    assessments = _collect_assessments()
    vaults = _collect_keyvaults()
    return func.HttpResponse(
        (
            f"assessments run {assessments['runId']}: {assessments['written']} documents "
            f"at {assessments['collectedAt']}; "
            f"keyvaults run {vaults['runId']}: {vaults['written']} documents "
            f"at {vaults['collectedAt']}\n"
        ),
        status_code=200,
    )
