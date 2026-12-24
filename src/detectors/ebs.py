"""Detect unattached EBS volumes."""
import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import ebs_monthly_cost


def find_unattached_volumes(ec2=None) -> list[dict]:
    """Return findings for EBS volumes in 'available' (unattached) state."""
    ec2 = ec2 or boto3.client("ec2")
    region = get_region(ec2)
    findings = []
    paginator = ec2.get_paginator("describe_volumes")
    for page in paginator.paginate(
        Filters=[{"Name": "status", "Values": ["available"]}]
    ):
        for vol in page.get("Volumes", []):
            if is_ignored(vol.get("Tags")):
                continue
            size_gb = vol["Size"]
            vol_type = vol.get("VolumeType", "gp3")
            tag_map = tags_to_dict(vol.get("Tags"))
            finding = {
                "type": "ebs_unattached",
                "resourceId": vol["VolumeId"],
                "region": region,
                "monthlyCost": ebs_monthly_cost(size_gb, vol_type),
                "details": {
                    "name": tag_map.get("Name", ""),
                    "sizeGb": size_gb,
                    "volumeType": vol_type,
                    "availabilityZone": vol.get("AvailabilityZone", ""),
                },
            }
            finding["preflight"] = analyze_preflight(finding, tags=tag_map, ec2=ec2)
            findings.append(finding)
    return findings
