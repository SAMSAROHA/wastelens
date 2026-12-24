"""Detect idle Application and Network Load Balancers (ALB/NLB)."""
from datetime import UTC, datetime, timedelta

import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import elb_monthly_cost

DEFAULT_LOOKBACK_DAYS = 7


def _lb_dimension_value(arn: str) -> str:
    """Extract CloudWatch LoadBalancer dimension suffix from an ELBv2 ARN."""
    marker = ":loadbalancer/"
    return arn.split(marker, 1)[1] if marker in arn else arn


def _total_traffic(
    cloudwatch,
    lb_arn: str,
    lb_type: str,
    start: datetime,
    end: datetime,
) -> float:
    namespace = "AWS/NetworkELB" if lb_type == "network" else "AWS/ApplicationELB"
    metric = "ActiveFlowCount" if lb_type == "network" else "RequestCount"
    resp = cloudwatch.get_metric_statistics(
        Namespace=namespace,
        MetricName=metric,
        Dimensions=[{"Name": "LoadBalancer", "Value": _lb_dimension_value(lb_arn)}],
        StartTime=start,
        EndTime=end,
        Period=86400,
        Statistics=["Sum"],
    )
    datapoints = resp.get("Datapoints", [])
    return sum(float(dp.get("Sum", 0)) for dp in datapoints)


def find_idle_load_balancers(
    elbv2=None,
    cloudwatch=None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    now: datetime | None = None,
) -> list[dict]:
    """Return findings for ALBs/NLBs with zero requests/flows over lookback_days."""
    elbv2 = elbv2 or boto3.client("elbv2")
    cloudwatch = cloudwatch or boto3.client("cloudwatch")
    region = get_region(elbv2)
    end = now or datetime.now(UTC)
    start = end - timedelta(days=lookback_days)

    findings = []
    paginator = elbv2.get_paginator("describe_load_balancers")
    for page in paginator.paginate():
        for lb in page.get("LoadBalancers", []):
            arn = lb["LoadBalancerArn"]
            lb_type = lb.get("Type", "application")
            tags_resp = elbv2.describe_tags(ResourceArns=[arn])
            tag_descs = tags_resp.get("TagDescriptions", [])
            tags = tag_descs[0].get("Tags", []) if tag_descs else []
            if is_ignored(tags):
                continue

            traffic = _total_traffic(cloudwatch, arn, lb_type, start, end)
            if traffic > 0:
                continue

            tag_map = tags_to_dict(tags)
            finding = {
                "type": "elb_idle",
                "resourceId": lb["LoadBalancerName"],
                "region": region,
                "monthlyCost": elb_monthly_cost(lb_type),
                "details": {
                    "loadBalancerArn": arn,
                    "lbType": lb_type,
                    "scheme": lb.get("Scheme", "internet-facing"),
                    "requests7d": int(traffic),
                },
            }
            finding["preflight"] = analyze_preflight(finding, tags=tag_map, elbv2=elbv2)
            findings.append(finding)
    return findings
