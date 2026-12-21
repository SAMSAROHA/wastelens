import boto3
from moto import mock_aws

from src.detectors.elb_idle import find_idle_load_balancers


def _create_subnets(ec2):
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    s1 = ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.1.0/24", AvailabilityZone="us-east-1a")[
        "Subnet"
    ]["SubnetId"]
    s2 = ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.2.0/24", AvailabilityZone="us-east-1b")[
        "Subnet"
    ]["SubnetId"]
    return [s1, s2]


@mock_aws
def test_finds_idle_alb():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    elbv2 = boto3.client("elbv2", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    subnets = _create_subnets(ec2)

    elbv2.create_load_balancer(Name="idle-staging-alb", Subnets=subnets, Type="application")
    result = find_idle_load_balancers(elbv2=elbv2, cloudwatch=cw)
    assert len(result) == 1
    assert result[0]["type"] == "elb_idle"
    assert result[0]["resourceId"] == "idle-staging-alb"
    assert result[0]["monthlyCost"] > 0


@mock_aws
def test_skips_ignored_alb():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    elbv2 = boto3.client("elbv2", region_name="us-east-1")
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    subnets = _create_subnets(ec2)

    elbv2.create_load_balancer(
        Name="protected-alb",
        Subnets=subnets,
        Type="application",
        Tags=[{"Key": "wastelens:ignore", "Value": "true"}],
    )
    assert find_idle_load_balancers(elbv2=elbv2, cloudwatch=cw) == []
