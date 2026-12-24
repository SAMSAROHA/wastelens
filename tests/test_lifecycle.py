from datetime import UTC, datetime, timedelta

import boto3
from moto import mock_aws

from src.handlers.cleanup_handler import cleanup_finding, quarantine_finding, restore_finding
from src.handlers.store_handler import store_scan
from src.handlers.sweeper_handler import sweep_expired_quarantine
from tests.test_handlers import _create_tables


@mock_aws
def test_lifecycle_carry_forward_across_rescans():
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)
    finding = {
        "type": "ebs_unattached",
        "resourceId": "vol-carry-1",
        "region": "us-east-1",
        "monthlyCost": 8.0,
        "details": {"sizeGb": 100},
    }
    first = store_scan(
        [finding],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="123456789012",
        scan_id="2026-12-20T00:00:00+00:00#s1",
    )
    item = first["findings"][0]
    dynamodb.Table("Findings").update_item(
        Key={"pk": item["pk"], "sk": item["sk"]},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": "ignored"},
    )

    second = store_scan(
        [finding],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="123456789012",
        scan_id="2026-12-21T00:00:00+00:00#s2",
    )
    assert second["findings"][0]["status"] == "ignored"
    assert second["findingCount"] == 0


@mock_aws
def test_cleanup_blocks_iac_managed_and_allows_ebs_restore():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)

    # 1. Terraform-managed volume is blocked on live cleanup
    tf_vol = ec2.create_volume(
        AvailabilityZone="us-east-1a",
        Size=20,
        TagSpecifications=[
            {"ResourceType": "volume", "Tags": [{"Key": "ManagedBy", "Value": "terraform"}]}
        ],
    )["VolumeId"]
    blocked = cleanup_finding(
        {
            "status": "approved",
            "type": "ebs_unattached",
            "resourceId": tf_vol,
            "region": "us-east-1",
            "dryRun": False,
        },
        ec2=ec2,
    )
    assert blocked["action"] == "blocked"
    assert "TERRAFORM" in blocked["reason"]

    # 2. ClickOps volume cleans with safety snapshot and restores to a new volume
    dev_vol = ec2.create_volume(AvailabilityZone="us-east-1a", Size=10)["VolumeId"]
    cleaned = cleanup_finding(
        {
            "status": "approved",
            "type": "ebs_unattached",
            "resourceId": dev_vol,
            "region": "us-east-1",
            "dryRun": False,
            "details": {"availabilityZone": "us-east-1a", "volumeType": "gp3"},
        },
        ec2=ec2,
    )
    assert cleaned["action"] == "cleaned"
    restored = restore_finding(
        {
            "status": "cleaned",
            "type": "ebs_unattached",
            "resourceId": dev_vol,
            "region": "us-east-1",
            "snapshotId": cleaned["snapshotId"],
            "details": {"availabilityZone": "us-east-1a", "volumeType": "gp3"},
        },
        ec2=ec2,
    )
    assert restored["action"] == "restored"
    assert restored["restoredVolumeId"].startswith("vol-")
    assert restored["restoredVolumeId"] != dev_vol


@mock_aws
def test_quarantine_restore_and_expiry_sweeper():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)

    vol_id = ec2.create_volume(AvailabilityZone="us-east-1a", Size=15)["VolumeId"]
    stored = store_scan(
        [
            {
                "type": "ebs_unattached",
                "resourceId": vol_id,
                "region": "us-east-1",
                "monthlyCost": 1.2,
                "details": {"availabilityZone": "us-east-1a"},
            }
        ],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="123456789012",
        scan_id="2026-12-21T00:00:00+00:00#q1",
    )
    item = stored["findings"][0]

    q_res = quarantine_finding(
        item, ec2=ec2, dynamodb=dynamodb, findings_table_name="Findings", days=7
    )
    assert q_res["action"] == "quarantined"
    assert q_res["snapshotId"].startswith("snap-")

    # Not expired yet today
    early = sweep_expired_quarantine(
        dynamodb=dynamodb,
        ec2=ec2,
        findings_table_name="Findings",
        scans_table_name="Scans",
        dry_run=False,
    )
    assert early["expiredCount"] == 0

    # Fast-forward +8 days -> sweeper cleans it
    expired = sweep_expired_quarantine(
        dynamodb=dynamodb,
        ec2=ec2,
        findings_table_name="Findings",
        scans_table_name="Scans",
        dry_run=False,
        now=datetime.now(UTC) + timedelta(days=8),
    )
    assert expired["expiredCount"] == 1
    assert expired["results"][0]["action"] == "cleaned"
