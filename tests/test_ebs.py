import boto3
from moto import mock_aws

from src.detectors.ebs import find_unattached_volumes


@mock_aws
def test_finds_unattached_volume():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    ec2.create_volume(AvailabilityZone="us-east-1a", Size=100, VolumeType="gp3")
    result = find_unattached_volumes(ec2)
    assert len(result) == 1
    assert result[0]["type"] == "ebs_unattached"
    assert result[0]["region"] == "us-east-1"
    assert result[0]["monthlyCost"] == 8.0
    assert result[0]["details"]["sizeGb"] == 100


@mock_aws
def test_skips_ignored_volume():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    ec2.create_volume(
        AvailabilityZone="us-east-1a",
        Size=50,
        TagSpecifications=[
            {"ResourceType": "volume", "Tags": [{"Key": "wastelens:ignore", "Value": "true"}]}
        ],
    )
    assert find_unattached_volumes(ec2) == []
