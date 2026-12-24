"""Lambda handler: stores scan findings and summary in DynamoDB with lifecycle carry-forward."""
import os
import uuid
from datetime import UTC, datetime

import boto3
from boto3.dynamodb.conditions import Key

from src.handlers.db import from_dynamodb, to_dynamodb

CARRY_FORWARD_STATUSES = {"ignored", "quarantined"}
PRESERVE_ABSENT_STATUSES = {"cleaned", "restored"}


def _flatten_findings(event: dict) -> list[dict]:
    """Extract findings from either a flat list or Step Functions Map results."""
    if "findings" in event:
        return list(event["findings"])
    results = event.get("results", [])
    flat: list[dict] = []
    for item in results:
        if isinstance(item, dict) and "findings" in item:
            flat.extend(item["findings"])
    return flat


def _load_previous_findings(scans_table, findings_table, account_id: str) -> dict[str, dict]:
    """Fetch findings from the most recent prior scan for lifecycle carry-forward."""
    try:
        prev_scans = scans_table.query(
            KeyConditionExpression=Key("accountId").eq(account_id),
            ScanIndexForward=False,
            Limit=1,
        ).get("Items", [])
    except Exception:
        return {}
    if not prev_scans:
        return {}
    prev_pk = f"{account_id}#{prev_scans[0]['scanId']}"
    items = findings_table.query(KeyConditionExpression=Key("pk").eq(prev_pk)).get("Items", [])
    return {item["resourceId"]: from_dynamodb(item) for item in items if "resourceId" in item}


def store_scan(
    findings: list[dict],
    dynamodb=None,
    sts=None,
    findings_table_name: str | None = None,
    scans_table_name: str | None = None,
    scan_id: str | None = None,
    account_id: str | None = None,
) -> dict:
    """Persist findings and scan summary, carrying forward ignored/quarantined/restorable state."""
    dynamodb = dynamodb or boto3.resource("dynamodb")
    findings_table = dynamodb.Table(findings_table_name or os.environ["FINDINGS_TABLE"])
    scans_table = dynamodb.Table(scans_table_name or os.environ["SCANS_TABLE"])

    if not account_id:
        sts = sts or boto3.client("sts")
        account_id = sts.get_caller_identity()["Account"]

    prev_by_resource = _load_previous_findings(scans_table, findings_table, account_id)

    now_iso = datetime.now(UTC).isoformat()
    scan_id = scan_id or f"{now_iso}#{uuid.uuid4().hex[:8]}"
    pk = f"{account_id}#{scan_id}"

    seen_resources: set[str] = set()
    stored_findings: list[dict] = []

    with findings_table.batch_writer() as batch:
        for finding in findings:
            resource_id = finding["resourceId"]
            seen_resources.add(resource_id)
            finding_id = f"{scan_id}__{resource_id}".replace("#", "_")
            prev = prev_by_resource.get(resource_id)

            status = "open"
            extra: dict = {}
            if prev and prev.get("status") in CARRY_FORWARD_STATUSES:
                status = prev["status"]
                for field in ("quarantineUntil", "quarantinedAt", "snapshotId"):
                    if field in prev:
                        extra[field] = prev[field]

            item = {
                "pk": pk,
                "sk": resource_id,
                "findingId": finding_id,
                "accountId": account_id,
                "scanId": scan_id,
                "type": finding["type"],
                "resourceId": resource_id,
                "region": finding.get("region", "unknown"),
                "monthlyCost": float(finding.get("monthlyCost", 0)),
                "details": finding.get("details", {}),
                "preflight": finding.get("preflight", {}),
                "status": status,
                "createdAt": now_iso,
                **extra,
            }
            batch.put_item(Item=to_dynamodb(item))
            stored_findings.append(item)

        # Preserve recently cleaned (with safety snapshot or stopped compute) & quarantined items
        # that are no longer returned by running/available detectors so Restore still works.
        for resource_id, prev in prev_by_resource.items():
            if resource_id in seen_resources:
                continue
            prev_status = prev.get("status", "")
            keep_quarantined = prev_status == "quarantined"
            keep_restorable_cleaned = prev_status in PRESERVE_ABSENT_STATUSES and (
                bool(prev.get("snapshotId"))
                or prev.get("type") in ("ec2_idle", "rds_idle")
                or prev_status == "restored"
            )
            if not (keep_quarantined or keep_restorable_cleaned):
                continue

            finding_id = f"{scan_id}__{resource_id}".replace("#", "_")
            carried = {
                **prev,
                "pk": pk,
                "sk": resource_id,
                "findingId": finding_id,
                "scanId": scan_id,
            }
            batch.put_item(Item=to_dynamodb(carried))
            stored_findings.append(carried)

    open_findings = [f for f in stored_findings if f.get("status") == "open"]
    total_monthly_savings = round(
        sum(float(f.get("monthlyCost", 0)) for f in open_findings), 2
    )

    scans_table.put_item(
        Item=to_dynamodb(
            {
                "accountId": account_id,
                "scanId": scan_id,
                "startedAt": now_iso,
                "totalMonthlySavings": total_monthly_savings,
                "findingCount": len(open_findings),
            }
        )
    )

    return {
        "accountId": account_id,
        "scanId": scan_id,
        "pk": pk,
        "findingCount": len(open_findings),
        "totalMonthlySavings": total_monthly_savings,
        "findings": stored_findings,
    }


def handler(event: dict, context=None) -> dict:
    """Lambda entry point for storing scan results."""
    findings = _flatten_findings(event)
    return store_scan(
        findings=findings,
        scan_id=event.get("scanId"),
        account_id=event.get("accountId"),
    )
