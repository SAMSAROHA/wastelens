import boto3
from moto import mock_aws

from src.detectors.rds_idle import find_idle_rds_instances


@mock_aws
def test_finds_idle_rds_instance():
    rds = boto3.client("rds", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")

    rds.create_db_instance(
        DBInstanceIdentifier="staging-orders-db",
        DBInstanceClass="db.t3.medium",
        Engine="postgres",
        MasterUsername="admin",
        MasterUserPassword="password123",
    )
    result = find_idle_rds_instances(rds=rds, cloudwatch=cw)
    assert len(result) == 1
    assert result[0]["type"] == "rds_idle"
    assert result[0]["resourceId"] == "staging-orders-db"
    assert result[0]["monthlyCost"] > 0


@mock_aws
def test_skips_ignored_rds_instance():
    rds = boto3.client("rds", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")

    rds.create_db_instance(
        DBInstanceIdentifier="prod-core-db",
        DBInstanceClass="db.t3.medium",
        Engine="postgres",
        MasterUsername="admin",
        MasterUserPassword="password123",
        Tags=[{"Key": "wastelens:ignore", "Value": "true"}],
    )
    assert find_idle_rds_instances(rds=rds, cloudwatch=cw) == []
