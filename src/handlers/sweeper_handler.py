"""Lambda handler: sweeps expired quarantined resources past their 7-day grace period."""
import os
from datetime import UTC, datetime

import boto3
from boto3.dynamodb.conditions import Key

from src.handlers.cleanup_handler import cleanup_finding
from src.handlers.db import from_dynamodb


def sweep_expired_quarantine(
    dynamodb=None,
    ec2=None,
    elbv2=None,
    rds=None,
    findings_table_name: str | None = None,
    scans_table_name: str | None = None,
    dry_run: bool | None = None,
    now: datetime | None = None,
) -> dict:
    """Execute final cleanup on quarantined findings whose quarantineUntil <= now."""
    dynamodb = dynamodb or boto3.resource("dynamodb")
    findings_table = dynamodb.Table(findings_table_name or os.environ["FINDINGS_TABLE"])
    scans_table = dynamodb.Table(scans_table_name or os.environ["SCANS_TABLE"])

    scans = scans_table.scan().get("Items", [])
    if not scans:
        return {"expiredCount": 0, "processed": 0, "results": []}

    latest = max(scans, key=lambda s: s.get("startedAt", ""))
    pk = f"{latest['accountId']}#{latest['scanId']}"
    items = findings_table.query(KeyConditionExpression=Key("pk").eq(pk)).get("Items", [])

    now_dt = now or datetime.now(UTC)
    effective_dry_run = (
        dry_run
        if dry_run is not None
        else os.environ.get("DRY_RUN", "true").lower() != "false"
    )

    results = []
    for raw in items:
        item = from_dynamodb(raw)
        if item.get("status") != "quarantined":
            continue
        until_raw = item.get("quarantineUntil")
        if not until_raw:
            continue
        until_dt = datetime.fromisoformat(until_raw)
        if until_dt.tzinfo is None:
            until_dt = until_dt.replace(tzinfo=UTC)
        if until_dt > now_dt:
            continue

        res = cleanup_finding(
            {**item, "dryRun": effective_dry_run},
            ec2=ec2,
            elbv2=elbv2,
            rds=rds,
            dynamodb=dynamodb,
            findings_table_name=findings_table.name,
        )
        results.append(res)

    return {
        "expiredCount": len(results),
        "processed": len(results),
        "dryRun": effective_dry_run,
        "results": results,
    }


def handler(event: dict, context=None) -> dict:
    """Lambda entry point for scheduled quarantine expiry sweeps."""
    return sweep_expired_quarantine()
