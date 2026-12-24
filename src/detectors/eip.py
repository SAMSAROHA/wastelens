"""Detect unassociated Elastic IPs."""
import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import eip_monthly_cost


def find_unassociated_eips(ec2=None) -> list[dict]:
    """Return findings for Elastic IPs not associated with any instance or ENI."""
    ec2 = ec2 or boto3.client("ec2")
    region = get_region(ec2)
    findings = []
    resp = ec2.describe_addresses()
    for addr in resp.get("Addresses", []):
        if addr.get("AssociationId"):
            continue
        if is_ignored(addr.get("Tags")):
            continue
        alloc_id = addr.get("AllocationId") or addr.get("PublicIp", "unknown")
        tag_map = tags_to_dict(addr.get("Tags"))
        finding = {
            "type": "eip_unassociated",
            "resourceId": alloc_id,
            "region": region,
            "monthlyCost": eip_monthly_cost(),
            "details": {
                "name": tag_map.get("Name", ""),
                "publicIp": addr.get("PublicIp", ""),
                "domain": addr.get("Domain", "vpc"),
            },
        }
        finding["preflight"] = analyze_preflight(finding, tags=tag_map, ec2=ec2)
        findings.append(finding)
    return findings
