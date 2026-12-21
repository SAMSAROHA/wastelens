import json
from unittest.mock import MagicMock

import boto3
import pytest
from moto import mock_aws

from src.handlers.api_handler import handle_api
from src.handlers.cleanup_handler import cleanup_finding
from src.handlers.store_handler import store_scan
from tests.test_handlers import _create_tables


@mock_aws
def test_cleanup_requires_approved():
    with pytest.raises(ValueError, match="approved"):
        cleanup_finding({"status": "open", "type": "ebs_unattached", "resourceId": "vol-1"})


@mock_aws
def test_cleanup_ebs_dry_run_and_real():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    vol_id = ec2.create_volume(AvailabilityZone="us-east-1a", Size=10)["VolumeId"]

    dry_res = cleanup_finding(
        {
            "status": "approved",
            "type": "ebs_unattached",
            "resourceId": vol_id,
            "region": "us-east-1",
            "dryRun": True,
        },
        ec2=ec2,
    )
    assert dry_res["action"] == "dry_run"
    assert len(ec2.describe_volumes(VolumeIds=[vol_id])["Volumes"]) == 1

    real_res = cleanup_finding(
        {
            "status": "approved",
            "type": "ebs_unattached",
            "resourceId": vol_id,
            "region": "us-east-1",
            "dryRun": False,
        },
        ec2=ec2,
    )
    assert real_res["action"] == "cleaned"
    assert real_res["snapshotId"].startswith("snap-")
    assert ec2.describe_volumes()["Volumes"] == []


@mock_aws
def test_cleanup_eip_real():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    alloc_id = ec2.allocate_address(Domain="vpc")["AllocationId"]

    res = cleanup_finding(
        {
            "status": "approved",
            "type": "eip_unassociated",
            "resourceId": alloc_id,
            "region": "us-east-1",
            "dryRun": False,
        },
        ec2=ec2,
    )
    assert res["action"] == "cleaned"
    assert ec2.describe_addresses()["Addresses"] == []


@mock_aws
def test_api_handler_routes():
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)
    stored = store_scan(
        findings=[
            {
                "type": "eip_unassociated",
                "resourceId": "eipalloc-abc",
                "region": "us-east-1",
                "monthlyCost": 3.65,
                "details": {},
            }
        ],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="111122223333",
        scan_id="2026-12-16T00:00:00Z",
    )
    finding_id = stored["findings"][0]["findingId"]

    latest_resp = handle_api(
        {"httpMethod": "GET", "path": "/scans/latest"},
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
    )
    assert latest_resp["statusCode"] == 200
    assert json.loads(latest_resp["body"])["findingCount"] == 1

    list_resp = handle_api(
        {"httpMethod": "GET", "path": "/findings"},
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
    )
    assert list_resp["statusCode"] == 200
    assert len(json.loads(list_resp["body"])["findings"]) == 1

    ignore_resp = handle_api(
        {"httpMethod": "POST", "path": f"/findings/{finding_id}/ignore"},
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
    )
    assert ignore_resp["statusCode"] == 200
    assert json.loads(ignore_resp["body"])["finding"]["status"] == "ignored"


@mock_aws
def test_api_handler_run_scan_and_cors_origin(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGIN", "https://d12345.cloudfront.net")
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)
    mock_sfn = MagicMock()
    mock_sfn.start_execution.return_value = {"executionArn": "arn:aws:states:us-east-1:123:exec:1"}

    resp = handle_api(
        {"httpMethod": "POST", "path": "/scans/run"},
        dynamodb=dynamodb,
        sfn_client=mock_sfn,
        findings_table_name="Findings",
        scans_table_name="Scans",
        state_machine_arn="arn:aws:states:us-east-1:123:stateMachine:wl",
    )
    assert resp["statusCode"] == 202
    assert resp["headers"]["Access-Control-Allow-Origin"] == "https://d12345.cloudfront.net"
    assert json.loads(resp["body"])["status"] == "started"
    mock_sfn.start_execution.assert_called_once()


@mock_aws
def test_api_scans_list_and_bulk_ignore():
    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)
    stored = store_scan(
        findings=[
            {
                "type": "eip_unassociated",
                "resourceId": "eipalloc-1",
                "region": "us-east-1",
                "monthlyCost": 3.65,
                "details": {},
            },
            {
                "type": "ebs_unattached",
                "resourceId": "vol-1",
                "region": "us-east-1",
                "monthlyCost": 8.0,
                "details": {"sizeGb": 100},
            },
        ],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="111122223333",
        scan_id="scan-bulk",
    )
    fids = [f["findingId"] for f in stored["findings"]]

    scans_resp = handle_api(
        {"httpMethod": "GET", "path": "/scans"},
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
    )
    assert scans_resp["statusCode"] == 200
    assert len(json.loads(scans_resp["body"])["scans"]) == 1

    bulk_resp = handle_api(
        {
            "httpMethod": "POST",
            "path": "/findings/bulk",
            "body": json.dumps({"findingIds": fids, "action": "ignore"}),
        },
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
    )
    assert bulk_resp["statusCode"] == 200
    assert json.loads(bulk_resp["body"])["processed"] == 2
