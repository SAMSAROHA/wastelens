from datetime import UTC, datetime, timedelta

import boto3
from moto import mock_aws

from src.detectors.ec2_idle import find_idle_instances


@mock_aws
def test_finds_idle_ec2_instance():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")

    res = ec2.run_instances(ImageId="ami-12345678", MinCount=1, MaxCount=1, InstanceType="t3.nano")
    instance_id = res["Instances"][0]["InstanceId"]

    now = datetime.now(UTC)
    cw.put_metric_data(
        Namespace="AWS/EC2",
        MetricData=[
            {
                "MetricName": "CPUUtilization",
                "Dimensions": [{"Name": "InstanceId", "Value": instance_id}],
                "Timestamp": now - timedelta(days=1),
                "Value": 1.2,
                "Unit": "Percent",
            }
        ],
    )

    result = find_idle_instances(ec2=ec2, cloudwatch=cw, now=now)
    assert len(result) == 1
    assert result[0]["type"] == "ec2_idle"
    assert result[0]["resourceId"] == instance_id
    assert result[0]["details"]["avgCpuPct"] == 1.2
    assert result[0]["monthlyCost"] > 0


@mock_aws
def test_skips_busy_ec2_instance():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")

    res = ec2.run_instances(ImageId="ami-12345678", MinCount=1, MaxCount=1, InstanceType="t3.nano")
    instance_id = res["Instances"][0]["InstanceId"]

    now = datetime.now(UTC)
    cw.put_metric_data(
        Namespace="AWS/EC2",
        MetricData=[
            {
                "MetricName": "CPUUtilization",
                "Dimensions": [{"Name": "InstanceId", "Value": instance_id}],
                "Timestamp": now - timedelta(days=1),
                "Value": 45.0,
                "Unit": "Percent",
            }
        ],
    )

    assert find_idle_instances(ec2=ec2, cloudwatch=cw, now=now) == []
