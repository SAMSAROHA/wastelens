"""Create small, tagged wasteful AWS resources for WasteLens demos.

All resources are tagged `wastelens:demo=true` so `scripts/teardown.py`
can clean them up cleanly.
"""
import argparse

import boto3

DEMO_TAG = {"Key": "wastelens:demo", "Value": "true"}


def seed_waste(region: str | None = None) -> dict:
    ec2 = boto3.client("ec2", region_name=region)
    ssm = boto3.client("ssm", region_name=region)

    azs = ec2.describe_availability_zones(Filters=[{"Name": "state", "Values": ["available"]}])
    az = azs["AvailabilityZones"][0]["ZoneName"]

    created = {"volumes": [], "eips": [], "snapshots": [], "instances": []}

    # 1. Four small unattached EBS volumes (1-8 GB)
    for idx, size in enumerate((1, 2, 4, 8), start=1):
        vol = ec2.create_volume(
            AvailabilityZone=az,
            Size=size,
            VolumeType="gp3",
            TagSpecifications=[
                {
                    "ResourceType": "volume",
                    "Tags": [DEMO_TAG, {"Key": "Name", "Value": f"wastelens-demo-vol-{idx}"}],
                }
            ],
        )
        created["volumes"].append(vol["VolumeId"])

    # 2. Two unassociated Elastic IPs
    for idx in range(1, 3):
        eip = ec2.allocate_address(
            Domain="vpc",
            TagSpecifications=[
                {
                    "ResourceType": "elastic-ip",
                    "Tags": [DEMO_TAG, {"Key": "Name", "Value": f"wastelens-demo-eip-{idx}"}],
                }
            ],
        )
        created["eips"].append(eip["AllocationId"])

    # 3. One orphaned snapshot (create temp volume -> snapshot -> delete volume)
    temp_vol = ec2.create_volume(AvailabilityZone=az, Size=1, VolumeType="gp3")
    ec2.get_waiter("volume_available").wait(VolumeIds=[temp_vol["VolumeId"]])
    snap = ec2.create_snapshot(
        VolumeId=temp_vol["VolumeId"],
        Description="WasteLens demo orphaned snapshot",
        TagSpecifications=[
            {
                "ResourceType": "snapshot",
                "Tags": [DEMO_TAG, {"Key": "Name", "Value": "wastelens-demo-snap"}],
            }
        ],
    )
    created["snapshots"].append(snap["SnapshotId"])
    ec2.delete_volume(VolumeId=temp_vol["VolumeId"])

    # 4. One tiny idle t3.nano EC2 instance
    ami_param = ssm.get_parameter(
        Name="/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
    )
    ami_id = ami_param["Parameter"]["Value"]
    inst = ec2.run_instances(
        ImageId=ami_id,
        InstanceType="t3.nano",
        MinCount=1,
        MaxCount=1,
        TagSpecifications=[
            {
                "ResourceType": "instance",
                "Tags": [DEMO_TAG, {"Key": "Name", "Value": "wastelens-demo-idle-ec2"}],
            }
        ],
    )
    created["instances"].append(inst["Instances"][0]["InstanceId"])
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed demo wasteful AWS resources.")
    parser.add_argument("--region", default=None, help="AWS region (defaults to profile region)")
    args = parser.parse_args()
    result = seed_waste(region=args.region)
    print("Seeded demo resources:", result)


if __name__ == "__main__":
    main()
