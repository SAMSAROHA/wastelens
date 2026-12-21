"""Delete all demo AWS resources tagged `wastelens:demo=true`."""
import argparse

import boto3

DEMO_FILTER = [{"Name": "tag:wastelens:demo", "Values": ["true"]}]


def teardown_demo(region: str | None = None) -> dict:
    ec2 = boto3.client("ec2", region_name=region)
    deleted = {"instances": [], "volumes": [], "eips": [], "snapshots": []}

    # 1. Terminate demo instances
    res = ec2.describe_instances(Filters=DEMO_FILTER)
    instance_ids = [
        inst["InstanceId"]
        for r in res.get("Reservations", [])
        for inst in r.get("Instances", [])
        if inst["State"]["Name"] != "terminated"
    ]
    if instance_ids:
        ec2.terminate_instances(InstanceIds=instance_ids)
        ec2.get_waiter("instance_terminated").wait(InstanceIds=instance_ids)
        deleted["instances"] = instance_ids

    # 2. Delete demo unattached volumes
    vols = ec2.describe_volumes(Filters=DEMO_FILTER).get("Volumes", [])
    for vol in vols:
        ec2.delete_volume(VolumeId=vol["VolumeId"])
        deleted["volumes"].append(vol["VolumeId"])

    # 3. Release demo Elastic IPs
    addrs = ec2.describe_addresses(Filters=DEMO_FILTER).get("Addresses", [])
    for addr in addrs:
        if addr.get("AllocationId"):
            ec2.release_address(AllocationId=addr["AllocationId"])
            deleted["eips"].append(addr["AllocationId"])

    # 4. Delete demo snapshots
    snaps = ec2.describe_snapshots(OwnerIds=["self"], Filters=DEMO_FILTER).get("Snapshots", [])
    for snap in snaps:
        ec2.delete_snapshot(SnapshotId=snap["SnapshotId"])
        deleted["snapshots"].append(snap["SnapshotId"])

    return deleted


def main() -> None:
    parser = argparse.ArgumentParser(description="Tear down WasteLens demo resources.")
    parser.add_argument("--region", default=None, help="AWS region (defaults to profile region)")
    args = parser.parse_args()
    result = teardown_demo(region=args.region)
    print("Deleted demo resources:", result)


if __name__ == "__main__":
    main()
