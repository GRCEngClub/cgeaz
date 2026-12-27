"""CGE-AZ pipeline — Stage 4 report generators.

Reports read from Cosmos ONLY — never from live services. Every number in every
artifact resolves to a stored, timestamped document. A report that reads live data
is a report whose numbers can't be reproduced tomorrow; a report that reads the
store is a fact with a receipt.

Generators here: POA&M (xlsx + json, daily), SAR (markdown, weekly), and an
OSCAL 1.1.2 SSP in FedRAMP Moderate shape (weekly), all with HTTP triggers.
"""

import datetime
import io
import json
import logging
import os
import uuid
from collections import Counter

import azure.functions as func
from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient
from openpyxl import Workbook

app = func.FunctionApp()

# Severity-based SLAs: a POA&M is a plan, not a list.
SLA_DAYS = {"High": 30, "Medium": 90, "Low": 180}

FEDRAMP_MODERATE_PROFILE = (
    "https://raw.githubusercontent.com/GSA/fedramp-automation/"
    "master/dist/content/rev5/baselines/json/FedRAMP_rev5_MODERATE-baseline_profile.json"
)


def _db():
    credential = DefaultAzureCredential()
    return (
        CosmosClient(os.environ["COSMOS_ENDPOINT"], credential).get_database_client(
            os.environ["COSMOS_DATABASE"]
        ),
        BlobServiceClient(
            account_url=os.environ["REPORTS_ACCOUNT_URL"], credential=credential
        ).get_container_client(os.environ["REPORTS_CONTAINER"]),
    )


def _clients():
    db, blobs = _db()
    return db.get_container_client("assessments"), blobs


def _query(container, sql, parameters=None):
    return list(
        container.query_items(
            sql,
            parameters=parameters or [],
            enable_cross_partition_query=True,
        )
    )


def _latest_run(cosmos):
    """Pin the report to a specific collection sweep — a statement about a known moment."""
    rows = _query(
        cosmos,
        "SELECT TOP 1 c.runId, c.collectedAt FROM c ORDER BY c.collectedAt DESC",
    )
    return (rows[0]["runId"], rows[0]["collectedAt"]) if rows else (None, None)


def _unhealthy(cosmos, run_id):
    return _query(
        cosmos,
        "SELECT * FROM c WHERE c.runId = @run AND c.status = 'Unhealthy'",
        [{"name": "@run", "value": run_id}],
    )


def _dated_path(prefix: str, ext: str) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    return f"{prefix}/{now:%Y/%m}/{prefix}-{now:%Y-%m-%d}.{ext}"


def generate_poam() -> dict:
    cosmos, blobs = _clients()
    run_id, collected_at = _latest_run(cosmos)
    findings = _unhealthy(cosmos, run_id) if run_id else []
    today = datetime.date.today()

    wb = Workbook()
    ws = wb.active
    ws.title = "POA&M"
    ws.append(
        ["POA&M ID", "Weakness", "Affected Resource", "Severity",
         "Detected (run)", "Scheduled Completion", "Owner", "Status"]
    )
    rows = []
    for i, f in enumerate(sorted(findings, key=lambda x: x.get("severity") or ""), 1):
        severity = f.get("severity") or "Medium"
        due = today + datetime.timedelta(days=SLA_DAYS.get(severity, 90))
        row = {
            "poamId": f"POAM-{today:%Y%m%d}-{i:03d}",
            "weakness": f.get("displayName"),
            "resourceId": f.get("resourceId"),
            "severity": severity,
            "detectedRun": run_id,
            "scheduledCompletion": due.isoformat(),
            "owner": "resource-group owner tag",
            "status": "Open",
        }
        rows.append(row)
        ws.append(list(row.values()))

    xlsx = io.BytesIO()
    wb.save(xlsx)
    xlsx_path = _dated_path("poam", "xlsx")
    json_path = _dated_path("poam", "json")
    blobs.upload_blob(xlsx_path, xlsx.getvalue(), overwrite=False)
    blobs.upload_blob(
        json_path,
        json.dumps({"runId": run_id, "collectedAt": collected_at, "items": rows}, indent=2),
        overwrite=False,
    )
    logging.info("POA&M: %d items -> %s", len(rows), xlsx_path)
    return {"items": len(rows), "runId": run_id, "xlsx": xlsx_path, "json": json_path}


def generate_sar() -> dict:
    cosmos, blobs = _clients()
    run_id, collected_at = _latest_run(cosmos)
    findings = _unhealthy(cosmos, run_id) if run_id else []
    by_severity = Counter(f.get("severity") or "Unknown" for f in findings)

    lines = [
        "# Security Assessment Report (SAR)",
        "",
        f"- **Collection run:** `{run_id}`",
        f"- **Collected at:** {collected_at}",
        f"- **Open findings:** {len(findings)}",
        f"- **By severity:** " + (", ".join(f"{k}: {v}" for k, v in sorted(by_severity.items())) or "none"),
        "",
        "## Findings",
        "",
    ]
    for f in sorted(findings, key=lambda x: x.get("severity") or ""):
        lines += [
            f"### {f.get('displayName')}",
            f"- Severity: {f.get('severity')}",
            f"- Resource: `{f.get('resourceId')}`",
            f"- Assessment ID: `{f.get('assessmentId')}` (trace: query the assessments container)",
            "",
        ]

    path = _dated_path("sar", "md")
    blobs.upload_blob(path, "\n".join(lines), overwrite=False)
    logging.info("SAR: %d findings -> %s", len(findings), path)
    return {"findings": len(findings), "runId": run_id, "path": path}


def _control_index(mappings):
    by_finding = {}
    by_keyword = []
    for row in mappings:
        controls = row.get("controlIds") or []
        if row.get("findingType"):
            by_finding[row["findingType"]] = controls
        if row.get("displayNameContains"):
            by_keyword.append((row["displayNameContains"].lower(), controls))
    return by_finding, by_keyword


def _controls_for_assessment(finding, by_keyword):
    name = (finding.get("displayName") or "").lower()
    hits = []
    for needle, controls in by_keyword:
        if needle in name:
            hits.extend(controls)
    return sorted(set(hits))


def generate_ssp() -> dict:
    """OSCAL 1.1.2 SSP. Reads Cosmos only; pins both collector run IDs."""
    db, blobs = _db()
    assessments = db.get_container_client("assessments")
    vaults = db.get_container_client("keyvaults")
    mappings = db.get_container_client("mappings")
    frameworks = db.get_container_client("frameworks")

    assess_run, assess_at = _latest_run(assessments)
    vault_run, vault_at = _latest_run(vaults)
    unhealthy = _unhealthy(assessments, assess_run) if assess_run else []
    vault_docs = (
        _query(
            vaults,
            "SELECT * FROM c WHERE c.runId = @run",
            [{"name": "@run", "value": vault_run}],
        )
        if vault_run
        else []
    )
    mapping_rows = _query(
        mappings,
        "SELECT * FROM c WHERE c.frameworkId = 'nist-800-53-r5'",
    )
    catalog = _query(
        frameworks,
        "SELECT * FROM c WHERE c.frameworkId = 'nist-800-53-r5' AND c.type = 'control'",
    )
    by_finding, by_keyword = _control_index(mapping_rows)

    observations = []
    control_evidence = {c["controlId"]: [] for c in catalog}

    for finding in unhealthy:
        controls = _controls_for_assessment(finding, by_keyword)
        obs_id = str(uuid.uuid5(uuid.NAMESPACE_URL, finding["id"]))
        observations.append(
            {
                "uuid": obs_id,
                "description": finding.get("displayName"),
                "methods": ["TEST"],
                "collected": assess_at,
                "relevant-evidence": [
                    {
                        "href": f"cosmos://assessments/{finding['id']}",
                        "description": (
                            f"runId={assess_run}; assessmentId={finding.get('assessmentId')}; "
                            f"resourceId={finding.get('resourceId')}"
                        ),
                    }
                ],
            }
        )
        for control_id in controls:
            control_evidence.setdefault(control_id, []).append(obs_id)

    for vault in vault_docs:
        for finding_type in vault.get("findings") or []:
            controls = by_finding.get(finding_type, [])
            obs_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{vault['id']}|{finding_type}"))
            observations.append(
                {
                    "uuid": obs_id,
                    "description": f"{vault.get('name')}: {finding_type}",
                    "methods": ["TEST"],
                    "collected": vault_at,
                    "relevant-evidence": [
                        {
                            "href": f"cosmos://keyvaults/{vault['id']}",
                            "description": (
                                f"runId={vault_run}; resourceId={vault.get('resourceId')}"
                            ),
                        }
                    ],
                }
            )
            for control_id in controls:
                control_evidence.setdefault(control_id, []).append(obs_id)

    implemented = []
    for control in sorted(catalog, key=lambda c: c["controlId"]):
        evidence = control_evidence.get(control["controlId"], [])
        implemented.append(
            {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, control["controlId"])),
                "control-id": control["controlId"],
                "props": [
                    {
                        "name": "implementation-status",
                        "ns": "https://fedramp.gov/ns/oscal",
                        "value": "partial" if evidence else "planned",
                    }
                ],
                "statements": [
                    {
                        "statement-id": f"{control['controlId']}_stmt",
                        "uuid": str(
                            uuid.uuid5(uuid.NAMESPACE_URL, f"{control['controlId']}|stmt")
                        ),
                        "remarks": (
                            f"{len(evidence)} stored observation(s) currently map to this control."
                            if evidence
                            else "No mapped observation in the pinned collection runs."
                        ),
                    }
                ],
                "links": [{"href": f"#{obs}", "rel": "evidence"} for obs in evidence],
            }
        )

    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    ssp = {
        "system-security-plan": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"cgeaz-ssp|{assess_run}|{vault_run}")),
            "metadata": {
                "title": "FAFO Azure sandbox — FedRAMP Moderate shape SSP",
                "last-modified": now,
                "version": "1.0.0",
                "oscal-version": "1.1.2",
                "roles": [{"id": "grc-engineer", "title": "GRC Engineer"}],
                "remarks": (
                    "Generated from the evidence store only. "
                    f"assessments runId={assess_run}; keyvaults runId={vault_run}."
                ),
            },
            "import-profile": {"href": FEDRAMP_MODERATE_PROFILE},
            "system-characteristics": {
                "system-ids": [{"id": "fafo-azure-sandbox"}],
                "system-name": "FAFO Azure sandbox",
                "description": (
                    "Single-subscription sandbox standing in for FAFO's Azure estate. "
                    "Evidence is collected once and crosswalked to NIST SP 800-53 Rev 5."
                ),
                "security-sensitivity-level": "moderate",
                "system-information": {
                    "information-types": [
                        {
                            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, "fafo-info-type")),
                            "title": "Sandbox operational telemetry",
                            "description": "Configuration and assessment evidence for the sandbox.",
                        }
                    ]
                },
                "status": {"state": "operational"},
                "authorization-boundary": {
                    "description": "Azure subscription governed under mg-grc-sandbox."
                },
            },
            "system-implementation": {
                "users": [
                    {
                        "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, "fafo-deployer")),
                        "role-ids": ["grc-engineer"],
                    }
                ]
            },
            "control-implementation": {
                "description": (
                    "Implementation statements are derived from stored assessments, "
                    "Key Vault configuration documents, and the 800-53 crosswalk."
                ),
                "implemented-requirements": implemented,
            },
            "back-matter": {"resources": observations},
        }
    }

    path = _dated_path("ssp", "json")
    blobs.upload_blob(path, json.dumps(ssp, indent=2), overwrite=False)
    logging.info(
        "SSP: %d controls, %d observations -> %s",
        len(implemented),
        len(observations),
        path,
    )
    return {
        "controls": len(implemented),
        "observations": len(observations),
        "assessmentsRunId": assess_run,
        "keyvaultsRunId": vault_run,
        "path": path,
    }


@app.timer_trigger(schedule="0 0 6 * * *", arg_name="timer", run_on_startup=False)
def poam_daily(timer: func.TimerRequest) -> None:
    generate_poam()


@app.timer_trigger(schedule="0 0 7 * * 1", arg_name="timer", run_on_startup=False)
def sar_weekly(timer: func.TimerRequest) -> None:
    generate_sar()


@app.timer_trigger(schedule="0 30 7 * * 1", arg_name="timer", run_on_startup=False)
def ssp_weekly(timer: func.TimerRequest) -> None:
    generate_ssp()


@app.route(route="poam", auth_level=func.AuthLevel.FUNCTION)
def poam_now(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(generate_poam()) + "\n", status_code=200)


@app.route(route="sar", auth_level=func.AuthLevel.FUNCTION)
def sar_now(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(generate_sar()) + "\n", status_code=200)


@app.route(route="ssp", auth_level=func.AuthLevel.FUNCTION)
def ssp_now(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(generate_ssp()) + "\n", status_code=200)
