"""Lambda handler: performs approval-gated, dry-run-safe resource cleanup."""
import os
from datetime import UTC, datetime

import boto3

from src.detectors.common import is_ignored


def _is_dry_run(event: dict) -> bool:
    if "dryRun" in event:
        return bool(event["dryRun"])
    return os.environ.get("DRY_RUN", "true").lower() != "false"


def _cleanup_ebs(ec2, resource_id: str, dry_run: bool) -> dict:
    vols = ec2.describe_volumes(VolumeIds=[resource_id]).get("Volumes", [])
    if not vols:
        return {"action": "skip", "reason": "volume not found"}
    if is_ignored(vols[0].get("Tags")):
        return {"action": "skip", "reason": "wastelens:ignore=true"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["create_snapshot", "delete_volume"]}

    snap = ec2.create_snapshot(
        VolumeId=resource_id,
        Description=f"WasteLens safety snapshot before deleting {resource_id}",
    )
    ec2.delete_volume(VolumeId=resource_id)
    return {
        "action": "cleaned",
        "snapshotId": snap["SnapshotId"],
        "deletedVolumeId": resource_id,
    }


def _cleanup_eip(ec2, resource_id: str, dry_run: bool) -> dict:
    addrs = ec2.describe_addresses(AllocationIds=[resource_id]).get("Addresses", [])
    if not addrs:
        return {"action": "skip", "reason": "address not found"}
    if is_ignored(addrs[0].get("Tags")):
        return {"action": "skip", "reason": "wastelens:ignore=true"}
    if addrs[0].get("AssociationId"):
        return {"action": "skip", "reason": "address is now associated"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["release_address"]}

    ec2.release_address(AllocationId=resource_id)
    return {"action": "cleaned", "releasedAllocationId": resource_id}


def _cleanup_snapshot(ec2, resource_id: str, dry_run: bool) -> dict:
    snaps = ec2.describe_snapshots(SnapshotIds=[resource_id]).get("Snapshots", [])
    if not snaps:
        return {"action": "skip", "reason": "snapshot not found"}
    if is_ignored(snaps[0].get("Tags")):
        return {"action": "skip", "reason": "wastelens:ignore=true"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["delete_snapshot"]}

    ec2.delete_snapshot(SnapshotId=resource_id)
    return {"action": "cleaned", "deletedSnapshotId": resource_id}


def _cleanup_ec2(ec2, resource_id: str, dry_run: bool) -> dict:
    res = ec2.describe_instances(InstanceIds=[resource_id]).get("Reservations", [])
    instances = res[0].get("Instances", []) if res else []
    if not instances:
        return {"action": "skip", "reason": "instance not found"}
    if is_ignored(instances[0].get("Tags")):
        return {"action": "skip", "reason": "wastelens:ignore=true"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["create_tags", "stop_instances"]}

    ec2.create_tags(
        Resources=[resource_id],
        Tags=[{"Key": "wastelens:stopped-at", "Value": datetime.now(UTC).isoformat()}],
    )
    ec2.stop_instances(InstanceIds=[resource_id])
    return {"action": "cleaned", "stoppedInstanceId": resource_id}


def _cleanup_elb(elbv2, resource_id: str, dry_run: bool, details: dict | None = None) -> dict:
    lb_arn = (details or {}).get("loadBalancerArn")
    if lb_arn:
        lbs = elbv2.describe_load_balancers(LoadBalancerArns=[lb_arn]).get("LoadBalancers", [])
    else:
        lbs = elbv2.describe_load_balancers(Names=[resource_id]).get("LoadBalancers", [])
    if not lbs:
        return {"action": "skip", "reason": "load balancer not found"}
    arn = lbs[0]["LoadBalancerArn"]
    tag_descs = elbv2.describe_tags(ResourceArns=[arn]).get("TagDescriptions", [])
    tags = tag_descs[0].get("Tags", []) if tag_descs else []
    if is_ignored(tags):
        return {"action": "skip", "reason": "wastelens:ignore=true"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["delete_load_balancer"]}

    elbv2.delete_load_balancer(LoadBalancerArn=arn)
    return {"action": "cleaned", "deletedLoadBalancerArn": arn}


def _cleanup_rds(rds, resource_id: str, dry_run: bool) -> dict:
    dbs = rds.describe_db_instances(DBInstanceIdentifier=resource_id).get("DBInstances", [])
    if not dbs:
        return {"action": "skip", "reason": "db instance not found"}
    arn = dbs[0].get("DBInstanceArn", "")
    if arn:
        tags = rds.list_tags_for_resource(ResourceName=arn).get("TagList", [])
        if is_ignored(tags):
            return {"action": "skip", "reason": "wastelens:ignore=true"}
    if dry_run:
        return {"action": "dry_run", "wouldDo": ["stop_db_instance"]}

    rds.stop_db_instance(DBInstanceIdentifier=resource_id)
    return {"action": "cleaned", "stoppedDbInstanceId": resource_id}


_CLEANUP_HANDLERS = {
    "ebs_unattached": _cleanup_ebs,
    "eip_unassociated": _cleanup_eip,
    "snapshot_orphaned": _cleanup_snapshot,
    "ec2_idle": _cleanup_ec2,
    "elb_idle": _cleanup_elb,
    "rds_idle": _cleanup_rds,
}


def cleanup_finding(
    event: dict,
    ec2=None,
    elbv2=None,
    rds=None,
    dynamodb=None,
    findings_table_name: str | None = None,
) -> dict:
    """Execute cleanup for an approved finding, honoring DRY_RUN and ignore tags."""
    if event.get("status") != "approved":
        raise ValueError("Cleanup requires finding status == 'approved'")

    ftype = event.get("type")
    resource_id = event.get("resourceId")
    if ftype not in _CLEANUP_HANDLERS or not resource_id:
        raise ValueError(f"Unsupported finding type or missing resourceId: {ftype!r}")

    dry_run = _is_dry_run(event)
    region = event.get("region")
    if ftype == "elb_idle":
        elbv2 = elbv2 or boto3.client("elbv2", region_name=region)
        result = _cleanup_elb(elbv2, resource_id, dry_run, details=event.get("details"))
    elif ftype == "rds_idle":
        rds = rds or boto3.client("rds", region_name=region)
        result = _cleanup_rds(rds, resource_id, dry_run)
    else:
        ec2 = ec2 or boto3.client("ec2", region_name=region)
        result = _CLEANUP_HANDLERS[ftype](ec2, resource_id, dry_run)

    table_name = findings_table_name or os.environ.get("FINDINGS_TABLE")
    if table_name and "pk" in event and "sk" in event and result.get("action") == "cleaned":
        dynamodb = dynamodb or boto3.resource("dynamodb")
        dynamodb.Table(table_name).update_item(
            Key={"pk": event["pk"], "sk": event["sk"]},
            UpdateExpression="SET #s = :s, cleanedAt = :c",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":s": "cleaned",
                ":c": datetime.now(UTC).isoformat(),
            },
        )

    return {
        "resourceId": resource_id,
        "type": ftype,
        "dryRun": dry_run,
        **result,
    }


def handler(event: dict, context=None) -> dict:
    """Lambda entry point."""
    return cleanup_finding(event)
