"""Lambda handler: approval-gated cleanup, 7-day quarantine, and 1-click restore."""
import os
from datetime import UTC, datetime, timedelta

import boto3

from src.detectors.common import is_ignored
from src.preflight import analyze_preflight, is_reversible

QUARANTINE_TAG_KEY = "wastelens:quarantined-until"
DEFAULT_QUARANTINE_DAYS = 7


def _is_dry_run(event: dict) -> bool:
    if "dryRun" in event:
        return bool(event["dryRun"])
    return os.environ.get("DRY_RUN", "true").lower() != "false"


def _fetch_resource_tags(
    ftype: str,
    resource_id: str,
    details: dict,
    ec2=None,
    elbv2=None,
    rds=None,
) -> tuple[list[dict] | None, str | None]:
    """Return (tags, arn_or_none). Returns (None, None) when resource no longer exists."""
    if ftype == "ebs_unattached":
        vols = ec2.describe_volumes(VolumeIds=[resource_id]).get("Volumes", [])
        return (vols[0].get("Tags", []), None) if vols else (None, None)
    if ftype == "eip_unassociated":
        addrs = ec2.describe_addresses(AllocationIds=[resource_id]).get("Addresses", [])
        return (addrs[0].get("Tags", []), None) if addrs else (None, None)
    if ftype == "snapshot_orphaned":
        snaps = ec2.describe_snapshots(SnapshotIds=[resource_id]).get("Snapshots", [])
        return (snaps[0].get("Tags", []), None) if snaps else (None, None)
    if ftype == "ec2_idle":
        res = ec2.describe_instances(InstanceIds=[resource_id]).get("Reservations", [])
        insts = res[0].get("Instances", []) if res else []
        return (insts[0].get("Tags", []), None) if insts else (None, None)
    if ftype == "elb_idle":
        lb_arn = details.get("loadBalancerArn")
        if lb_arn:
            lbs = elbv2.describe_load_balancers(LoadBalancerArns=[lb_arn]).get("LoadBalancers", [])
        else:
            lbs = elbv2.describe_load_balancers(Names=[resource_id]).get("LoadBalancers", [])
        if not lbs:
            return None, None
        arn = lbs[0]["LoadBalancerArn"]
        td = elbv2.describe_tags(ResourceArns=[arn]).get("TagDescriptions", [])
        return (td[0].get("Tags", []) if td else []), arn
    if ftype == "rds_idle":
        dbs = rds.describe_db_instances(DBInstanceIdentifier=resource_id).get("DBInstances", [])
        if not dbs:
            return None, None
        arn = dbs[0].get("DBInstanceArn", "")
        tags = rds.list_tags_for_resource(ResourceName=arn).get("TagList", []) if arn else []
        return tags, arn
    return None, None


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
    """Execute cleanup with two-phase pre-flight re-check, honoring DRY_RUN and guardrails."""
    if event.get("status") not in ("approved", "quarantined"):
        raise ValueError("Cleanup requires finding status == 'approved'")

    ftype = event.get("type")
    resource_id = event.get("resourceId")
    if ftype not in _CLEANUP_HANDLERS or not resource_id:
        raise ValueError(f"Unsupported finding type or missing resourceId: {ftype!r}")

    dry_run = _is_dry_run(event)
    region = event.get("region")
    details = event.get("details") or {}

    if ftype == "elb_idle":
        elbv2 = elbv2 or boto3.client("elbv2", region_name=region)
    elif ftype == "rds_idle":
        rds = rds or boto3.client("rds", region_name=region)
    else:
        ec2 = ec2 or boto3.client("ec2", region_name=region)

    # Two-phase pre-flight guard before ANY live destructive call
    if not dry_run:
        tags, _ = _fetch_resource_tags(ftype, resource_id, details, ec2=ec2, elbv2=elbv2, rds=rds)
        if tags is not None:
            pf = analyze_preflight(event, tags=tags, ec2=ec2, elbv2=elbv2)
            if pf["driftRisk"] == "blocked":
                msg = pf["dependencies"][0]["message"] if pf["dependencies"] else "Blocker found"
                return {
                    "resourceId": resource_id,
                    "type": ftype,
                    "dryRun": False,
                    "action": "blocked",
                    "reason": f"Pre-flight blocked: {msg}",
                    "preflight": pf,
                }
            if pf["iacManaged"] and not event.get("force", False):
                return {
                    "resourceId": resource_id,
                    "type": ftype,
                    "dryRun": False,
                    "action": "blocked",
                    "reason": (
                        f"Refused live deletion: managed by {pf['iacTool'].upper()} "
                        f"({pf['iacStack']}). Remove via IaC code to prevent drift."
                    ),
                    "iacSnippet": pf["iacSnippet"],
                    "preflight": pf,
                }

    if ftype == "elb_idle":
        result = _cleanup_elb(elbv2, resource_id, dry_run, details=details)
    elif ftype == "rds_idle":
        result = _cleanup_rds(rds, resource_id, dry_run)
    else:
        result = _CLEANUP_HANDLERS[ftype](ec2, resource_id, dry_run)

    table_name = findings_table_name or os.environ.get("FINDINGS_TABLE")
    if table_name and "pk" in event and "sk" in event and result.get("action") == "cleaned":
        dynamodb = dynamodb or boto3.resource("dynamodb")
        expr = "SET #s = :s, cleanedAt = :c"
        vals = {":s": "cleaned", ":c": datetime.now(UTC).isoformat()}
        if result.get("snapshotId"):
            expr += ", snapshotId = :snap"
            vals[":snap"] = result["snapshotId"]
        dynamodb.Table(table_name).update_item(
            Key={"pk": event["pk"], "sk": event["sk"]},
            UpdateExpression=expr,
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues=vals,
        )

    return {
        "resourceId": resource_id,
        "type": ftype,
        "dryRun": dry_run,
        "reversible": is_reversible(ftype),
        **result,
    }


def quarantine_finding(
    event: dict,
    ec2=None,
    elbv2=None,
    rds=None,
    dynamodb=None,
    findings_table_name: str | None = None,
    days: int = DEFAULT_QUARANTINE_DAYS,
    now: datetime | None = None,
) -> dict:
    """Place a resource into a 7-day quarantine grace period without deleting it."""
    ftype = event.get("type")
    resource_id = event.get("resourceId")
    if ftype not in _CLEANUP_HANDLERS or not resource_id:
        raise ValueError(f"Unsupported finding type or missing resourceId: {ftype!r}")

    region = event.get("region")
    details = event.get("details") or {}
    now_dt = now or datetime.now(UTC)
    until_iso = (now_dt + timedelta(days=days)).isoformat()

    if ftype == "elb_idle":
        elbv2 = elbv2 or boto3.client("elbv2", region_name=region)
    elif ftype == "rds_idle":
        rds = rds or boto3.client("rds", region_name=region)
    else:
        ec2 = ec2 or boto3.client("ec2", region_name=region)

    tags, arn = _fetch_resource_tags(ftype, resource_id, details, ec2=ec2, elbv2=elbv2, rds=rds)
    if tags is None:
        return {"resourceId": resource_id, "type": ftype, "action": "skip", "reason": "not found"}
    if is_ignored(tags):
        return {
            "resourceId": resource_id,
            "type": ftype,
            "action": "skip",
            "reason": "wastelens:ignore=true",
        }

    extra: dict = {}
    if ftype == "ebs_unattached":
        snap = ec2.create_snapshot(
            VolumeId=resource_id,
            Description=f"WasteLens quarantine safety snapshot for {resource_id}",
        )
        ec2.create_tags(
            Resources=[resource_id],
            Tags=[{"Key": QUARANTINE_TAG_KEY, "Value": until_iso}],
        )
        extra["snapshotId"] = snap["SnapshotId"]
    elif ftype == "ec2_idle":
        ec2.create_tags(
            Resources=[resource_id],
            Tags=[{"Key": QUARANTINE_TAG_KEY, "Value": until_iso}],
        )
        ec2.stop_instances(InstanceIds=[resource_id])
        extra["stopped"] = True
    elif ftype == "rds_idle":
        if arn:
            rds.add_tags_to_resource(
                ResourceName=arn,
                Tags=[{"Key": QUARANTINE_TAG_KEY, "Value": until_iso}],
            )
        rds.stop_db_instance(DBInstanceIdentifier=resource_id)
        extra["stopped"] = True
        extra["note"] = "AWS automatically restarts stopped RDS instances after 7 days."
    elif ftype == "elb_idle":
        if arn:
            elbv2.add_tags(
                ResourceArns=[arn],
                Tags=[{"Key": QUARANTINE_TAG_KEY, "Value": until_iso}],
            )
    else:
        ec2.create_tags(
            Resources=[resource_id],
            Tags=[{"Key": QUARANTINE_TAG_KEY, "Value": until_iso}],
        )

    table_name = findings_table_name or os.environ.get("FINDINGS_TABLE")
    if table_name and "pk" in event and "sk" in event:
        dynamodb = dynamodb or boto3.resource("dynamodb")
        expr = "SET #s = :s, quarantineUntil = :u, quarantinedAt = :q"
        vals = {":s": "quarantined", ":u": until_iso, ":q": now_dt.isoformat()}
        if extra.get("snapshotId"):
            expr += ", snapshotId = :snap"
            vals[":snap"] = extra["snapshotId"]
        dynamodb.Table(table_name).update_item(
            Key={"pk": event["pk"], "sk": event["sk"]},
            UpdateExpression=expr,
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues=vals,
        )

    return {
        "resourceId": resource_id,
        "type": ftype,
        "action": "quarantined",
        "quarantineUntil": until_iso,
        **extra,
    }


def restore_finding(
    event: dict,
    ec2=None,
    elbv2=None,
    rds=None,
    dynamodb=None,
    findings_table_name: str | None = None,
) -> dict:
    """Restore a quarantined, cleaned (where reversible), or ignored finding."""
    ftype = event.get("type")
    resource_id = event.get("resourceId")
    status = event.get("status", "")
    details = event.get("details") or {}
    region = event.get("region")
    table_name = findings_table_name or os.environ.get("FINDINGS_TABLE")

    def _update_status(new_status: str, extra_expr: str = "", extra_vals: dict | None = None):
        if table_name and "pk" in event and "sk" in event:
            ddb = dynamodb or boto3.resource("dynamodb")
            expr = f"SET #s = :s{extra_expr}"
            vals = {":s": new_status, **(extra_vals or {})}
            ddb.Table(table_name).update_item(
                Key={"pk": event["pk"], "sk": event["sk"]},
                UpdateExpression=expr,
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues=vals,
            )

    if status == "ignored":
        _update_status("open")
        return {"resourceId": resource_id, "type": ftype, "action": "restored", "newStatus": "open"}

    if status == "cleaned" and not is_reversible(ftype):
        return {
            "resourceId": resource_id,
            "type": ftype,
            "action": "irreversible",
            "reason": f"Remediation of {ftype} is permanent in AWS and cannot be undone.",
        }

    if ftype == "elb_idle":
        elbv2 = elbv2 or boto3.client("elbv2", region_name=region)
    elif ftype == "rds_idle":
        rds = rds or boto3.client("rds", region_name=region)
    else:
        ec2 = ec2 or boto3.client("ec2", region_name=region)

    if ftype == "ebs_unattached":
        if status == "cleaned":
            snap_id = event.get("snapshotId")
            if not snap_id:
                return {
                    "resourceId": resource_id,
                    "type": ftype,
                    "action": "irreversible",
                    "reason": "No safety snapshot ID recorded for this volume.",
                }
            az = details.get("availabilityZone") or f"{region or 'us-east-1'}a"
            vol_type = details.get("volumeType", "gp3")
            new_vol = ec2.create_volume(
                SnapshotId=snap_id,
                AvailabilityZone=az,
                VolumeType=vol_type,
                TagSpecifications=[
                    {
                        "ResourceType": "volume",
                        "Tags": [
                            {"Key": "wastelens:restored-from", "Value": resource_id},
                            {"Key": "Name", "Value": f"restored-{resource_id}"},
                        ],
                    }
                ],
            )
            new_id = new_vol["VolumeId"]
            _update_status(
                "restored",
                extra_expr=", restoredVolumeId = :rv, restoredAt = :ra",
                extra_vals={":rv": new_id, ":ra": datetime.now(UTC).isoformat()},
            )
            return {
                "resourceId": resource_id,
                "type": ftype,
                "action": "restored",
                "newStatus": "restored",
                "restoredVolumeId": new_id,
                "fromSnapshotId": snap_id,
            }
        # Quarantined EBS: remove tag
        ec2.delete_tags(Resources=[resource_id], Tags=[{"Key": QUARANTINE_TAG_KEY}])
        _update_status("open")
        return {"resourceId": resource_id, "type": ftype, "action": "restored", "newStatus": "open"}

    if ftype == "ec2_idle":
        ec2.delete_tags(Resources=[resource_id], Tags=[{"Key": QUARANTINE_TAG_KEY}])
        ec2.start_instances(InstanceIds=[resource_id])
        _update_status("open")
        return {
            "resourceId": resource_id,
            "type": ftype,
            "action": "restored",
            "newStatus": "open",
            "startedInstanceId": resource_id,
        }

    if ftype == "rds_idle":
        _, arn = _fetch_resource_tags(ftype, resource_id, details, rds=rds)
        if arn:
            rds.remove_tags_from_resource(ResourceName=arn, TagKeys=[QUARANTINE_TAG_KEY])
        rds.start_db_instance(DBInstanceIdentifier=resource_id)
        _update_status("open")
        return {
            "resourceId": resource_id,
            "type": ftype,
            "action": "restored",
            "newStatus": "open",
            "startedDbInstanceId": resource_id,
        }

    # Quarantined EIP / Snapshot / ELB -> remove quarantine tag
    if ftype == "elb_idle":
        _, arn = _fetch_resource_tags(ftype, resource_id, details, elbv2=elbv2)
        if arn:
            elbv2.remove_tags(ResourceArns=[arn], TagKeys=[QUARANTINE_TAG_KEY])
    else:
        ec2.delete_tags(Resources=[resource_id], Tags=[{"Key": QUARANTINE_TAG_KEY}])
    _update_status("open")
    return {"resourceId": resource_id, "type": ftype, "action": "restored", "newStatus": "open"}


def handler(event: dict, context=None) -> dict:
    """Lambda entry point supporting cleanup, quarantine, and restore operations."""
    op = event.get("operation", "cleanup")
    if op == "quarantine":
        return quarantine_finding(event)
    if op == "restore":
        return restore_finding(event)
    return cleanup_finding(event)
