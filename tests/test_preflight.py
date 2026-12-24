import boto3
from moto import mock_aws

from src.preflight import analyze_preflight, build_parking_estimate, detect_iac_origin


def test_detect_iac_origin_variants():
    assert detect_iac_origin({})["iacTool"] == "clickops"
    assert detect_iac_origin({"ManagedBy": "terraform", "TerraformWorkspace": "edge"}) == {
        "iacManaged": True,
        "iacTool": "terraform",
        "iacStack": "edge",
    }
    cdk_res = detect_iac_origin(
        {"aws:cloudformation:stack-name": "OrdersStack", "aws:cdk:path": "OrdersStack/Db"}
    )
    assert cdk_res["iacManaged"] is True
    assert cdk_res["iacTool"] == "cdk"
    assert cdk_res["iacStack"] == "OrdersStack"


def test_parking_estimate_for_ec2_and_rds():
    est = build_parking_estimate({"type": "ec2_idle", "monthlyCost": 100.0})
    assert est is not None
    assert est["options"][0]["monthlySavings"] == 73.0
    assert build_parking_estimate({"type": "ebs_unattached", "monthlyCost": 8.0}) is None


@mock_aws
def test_preflight_detects_ami_blocker_and_sg_warning():
    ec2 = boto3.client("ec2", region_name="us-east-1")
    img_id = ec2.register_image(Name="test-ami", RootDeviceName="/dev/sda1")["ImageId"]
    img = ec2.describe_images(ImageIds=[img_id])["Images"][0]
    snap_id = img["BlockDeviceMappings"][0]["Ebs"]["SnapshotId"]

    pf = analyze_preflight(
        {"type": "snapshot_orphaned", "resourceId": snap_id, "monthlyCost": 1.0},
        tags={"Env": "staging"},
        ec2=ec2,
    )
    assert pf["driftRisk"] == "blocked"
    assert pf["dependencies"][0]["kind"] == "ami_reference"
    assert pf["confidenceScore"] < 55

    vpc_id = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    eip = ec2.allocate_address(Domain="vpc")
    sg = ec2.create_security_group(GroupName="bastion-sg", Description="test", VpcId=vpc_id)
    ec2.authorize_security_group_ingress(
        GroupId=sg["GroupId"],
        IpPermissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 22,
                "ToPort": 22,
                "IpRanges": [{"CidrIp": f"{eip['PublicIp']}/32"}],
            }
        ],
    )
    eip_pf = analyze_preflight(
        {
            "type": "eip_unassociated",
            "resourceId": eip["AllocationId"],
            "monthlyCost": 3.65,
            "details": {"publicIp": eip["PublicIp"]},
        },
        tags={"Env": "dev"},
        ec2=ec2,
    )
    assert eip_pf["driftRisk"] == "warning"
    assert eip_pf["dependencies"][0]["kind"] == "security_group_cidr"
