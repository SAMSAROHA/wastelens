"""Detect unassociated Elastic IPs."""
import boto3

from src.detectors.common import get_region, is_ignored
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
        findings.append(
            {
                "type": "eip_unassociated",
                "resourceId": alloc_id,
                "region": region,
                "monthlyCost": eip_monthly_cost(),
                "details": {
                    "publicIp": addr.get("PublicIp", ""),
                    "domain": addr.get("Domain", "vpc"),
                },
            }
        )
    return findings
