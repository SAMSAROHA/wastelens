"""Detect idle running EC2 instances based on CloudWatch CPUUtilization."""
from datetime import UTC, datetime, timedelta

import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import ec2_monthly_cost

DEFAULT_LOOKBACK_DAYS = 7
DEFAULT_CPU_THRESHOLD_PCT = 5.0


def _average_cpu(cloudwatch, instance_id: str, start: datetime, end: datetime) -> float | None:
    resp = cloudwatch.get_metric_statistics(
        Namespace="AWS/EC2",
        MetricName="CPUUtilization",
        Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
        StartTime=start,
        EndTime=end,
        Period=86400,
        Statistics=["Average"],
    )
    datapoints = resp.get("Datapoints", [])
    if not datapoints:
        return None
    return sum(dp["Average"] for dp in datapoints) / len(datapoints)


def find_idle_instances(
    ec2=None,
    cloudwatch=None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    cpu_threshold: float = DEFAULT_CPU_THRESHOLD_PCT,
    now: datetime | None = None,
) -> list[dict]:
    """Return findings for running EC2 instances with avg CPU < cpu_threshold over lookback_days."""
    ec2 = ec2 or boto3.client("ec2")
    cloudwatch = cloudwatch or boto3.client("cloudwatch")
    region = get_region(ec2)
    end = now or datetime.now(UTC)
    start = end - timedelta(days=lookback_days)

    findings = []
    paginator = ec2.get_paginator("describe_instances")
    for page in paginator.paginate(
        Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
    ):
        for reservation in page.get("Reservations", []):
            for inst in reservation.get("Instances", []):
                tags = inst.get("Tags")
                if is_ignored(tags):
                    continue
                instance_id = inst["InstanceId"]
                avg_cpu = _average_cpu(cloudwatch, instance_id, start, end)
                if avg_cpu is None or avg_cpu >= cpu_threshold:
                    continue
                instance_type = inst.get("InstanceType", "t3.medium")
                tag_map = tags_to_dict(tags)
                finding = {
                    "type": "ec2_idle",
                    "resourceId": instance_id,
                    "region": region,
                    "monthlyCost": ec2_monthly_cost(instance_type),
                    "details": {
                        "instanceType": instance_type,
                        "avgCpuPct": round(avg_cpu, 2),
                        "lookbackDays": lookback_days,
                        "name": tag_map.get("Name", ""),
                    },
                }
                finding["preflight"] = analyze_preflight(finding, tags=tag_map, ec2=ec2)
                findings.append(finding)
    return findings
