"""Detect old EBS snapshots whose source volume no longer exists."""
from datetime import UTC, datetime, timedelta

import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import snapshot_monthly_cost

DEFAULT_MIN_AGE_DAYS = 90


def _existing_volume_ids(ec2) -> set[str]:
    vol_ids: set[str] = set()
    paginator = ec2.get_paginator("describe_volumes")
    for page in paginator.paginate():
        for vol in page.get("Volumes", []):
            vol_ids.add(vol["VolumeId"])
    return vol_ids


def find_old_snapshots(
    ec2=None,
    min_age_days: int = DEFAULT_MIN_AGE_DAYS,
    now: datetime | None = None,
    sts=None,
) -> list[dict]:
    """Return findings for self-owned snapshots > min_age_days with missing source volumes."""
    ec2 = ec2 or boto3.client("ec2")
    region = get_region(ec2)
    sts = sts or boto3.client("sts", region_name=region if region != "unknown" else None)
    account_id = sts.get_caller_identity()["Account"]
    cutoff = (now or datetime.now(UTC)) - timedelta(days=min_age_days)
    existing_vols = _existing_volume_ids(ec2)

    findings = []
    paginator = ec2.get_paginator("describe_snapshots")
    for page in paginator.paginate(OwnerIds=[account_id]):
        for snap in page.get("Snapshots", []):
            if snap.get("OwnerId") and snap["OwnerId"] != account_id:
                continue
            if is_ignored(snap.get("Tags")):
                continue
            start_time = snap["StartTime"]
            if start_time.tzinfo is None:
                start_time = start_time.replace(tzinfo=UTC)
            if start_time >= cutoff:
                continue
            vol_id = snap.get("VolumeId", "")
            if vol_id and vol_id in existing_vols:
                continue
            size_gb = snap.get("VolumeSize", 0)
            age_days = ((now or datetime.now(UTC)) - start_time).days
            tag_map = tags_to_dict(snap.get("Tags"))
            finding = {
                "type": "snapshot_orphaned",
                "resourceId": snap["SnapshotId"],
                "region": region,
                "monthlyCost": snapshot_monthly_cost(size_gb),
                "details": {
                    "name": tag_map.get("Name", ""),
                    "volumeSizeGb": size_gb,
                    "sourceVolumeId": vol_id,
                    "ageDays": age_days,
                },
            }
            finding["preflight"] = analyze_preflight(finding, tags=tag_map, ec2=ec2)
            findings.append(finding)
    return findings
