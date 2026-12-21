import boto3
from moto import mock_aws

from src.detectors.eip import find_unassociated_eips


@mock_aws
def test_finds_unassociated_eip():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    alloc = ec2.allocate_address(Domain="vpc")
    result = find_unassociated_eips(ec2)
    assert len(result) == 1
    assert result[0]["type"] == "eip_unassociated"
    assert result[0]["resourceId"] == alloc["AllocationId"]
    assert result[0]["region"] == "us-east-1"
    assert result[0]["monthlyCost"] == 3.65


@mock_aws
def test_skips_ignored_eip():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    ec2.allocate_address(
        Domain="vpc",
        TagSpecifications=[
            {
                "ResourceType": "elastic-ip",
                "Tags": [{"Key": "wastelens:ignore", "Value": "true"}],
            }
        ],
    )
    assert find_unassociated_eips(ec2) == []
