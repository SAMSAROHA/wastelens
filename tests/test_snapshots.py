from datetime import UTC, datetime, timedelta

import boto3
from moto import mock_aws

from src.detectors.snapshots import find_old_snapshots


@mock_aws
def test_finds_orphaned_old_snapshot():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    vol = ec2.create_volume(AvailabilityZone="us-east-1a", Size=40)
    snap = ec2.create_snapshot(VolumeId=vol["VolumeId"], Description="old backup")
    ec2.delete_volume(VolumeId=vol["VolumeId"])

    future_now = datetime.now(UTC) + timedelta(days=95)
    result = find_old_snapshots(ec2, min_age_days=90, now=future_now)
    assert len(result) == 1
    assert result[0]["type"] == "snapshot_orphaned"
    assert result[0]["resourceId"] == snap["SnapshotId"]
    assert result[0]["monthlyCost"] == 2.0


@mock_aws
def test_skips_snapshot_when_volume_exists():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    vol = ec2.create_volume(AvailabilityZone="us-east-1a", Size=40)
    ec2.create_snapshot(VolumeId=vol["VolumeId"], Description="active backup")

    future_now = datetime.now(UTC) + timedelta(days=95)
    assert find_old_snapshots(ec2, min_age_days=90, now=future_now) == []
