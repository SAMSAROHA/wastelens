"""Lambda handler: stores scan findings and summary in DynamoDB."""
import os
import uuid
from datetime import UTC, datetime

import boto3

from src.handlers.db import to_dynamodb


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


def store_scan(
    findings: list[dict],
    dynamodb=None,
    sts=None,
    findings_table_name: str | None = None,
    scans_table_name: str | None = None,
    scan_id: str | None = None,
    account_id: str | None = None,
) -> dict:
    """Persist findings and scan summary to DynamoDB and return scan metadata."""
    dynamodb = dynamodb or boto3.resource("dynamodb")
    findings_table = dynamodb.Table(findings_table_name or os.environ["FINDINGS_TABLE"])
    scans_table = dynamodb.Table(scans_table_name or os.environ["SCANS_TABLE"])

    if not account_id:
        sts = sts or boto3.client("sts")
        account_id = sts.get_caller_identity()["Account"]

    now_iso = datetime.now(UTC).isoformat()
    scan_id = scan_id or f"{now_iso}#{uuid.uuid4().hex[:8]}"
    pk = f"{account_id}#{scan_id}"

    total_monthly_savings = round(sum(float(f.get("monthlyCost", 0)) for f in findings), 2)

    stored_findings: list[dict] = []
    with findings_table.batch_writer() as batch:
        for finding in findings:
            resource_id = finding["resourceId"]
            finding_id = f"{scan_id}__{resource_id}".replace("#", "_")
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
                "status": "open",
                "createdAt": now_iso,
            }
            batch.put_item(Item=to_dynamodb(item))
            stored_findings.append(item)

    scans_table.put_item(
        Item=to_dynamodb(
            {
                "accountId": account_id,
                "scanId": scan_id,
                "startedAt": now_iso,
                "totalMonthlySavings": total_monthly_savings,
                "findingCount": len(stored_findings),
            }
        )
    )

    return {
        "accountId": account_id,
        "scanId": scan_id,
        "pk": pk,
        "findingCount": len(stored_findings),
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
