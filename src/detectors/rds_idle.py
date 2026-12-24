"""Detect idle RDS database instances with zero connections over 7 days."""
from datetime import UTC, datetime, timedelta

import boto3

from src.detectors.common import get_region, is_ignored, tags_to_dict
from src.preflight import analyze_preflight
from src.pricing import rds_monthly_cost

DEFAULT_LOOKBACK_DAYS = 7


def _max_connections(cloudwatch, db_id: str, start: datetime, end: datetime) -> float:
    resp = cloudwatch.get_metric_statistics(
        Namespace="AWS/RDS",
        MetricName="DatabaseConnections",
        Dimensions=[{"Name": "DBInstanceIdentifier", "Value": db_id}],
        StartTime=start,
        EndTime=end,
        Period=86400,
        Statistics=["Maximum"],
    )
    datapoints = resp.get("Datapoints", [])
    if not datapoints:
        return 0.0
    return max(float(dp.get("Maximum", 0)) for dp in datapoints)


def find_idle_rds_instances(
    rds=None,
    cloudwatch=None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    now: datetime | None = None,
) -> list[dict]:
    """Return findings for available RDS instances with zero DatabaseConnections."""
    rds = rds or boto3.client("rds")
    cloudwatch = cloudwatch or boto3.client("cloudwatch")
    region = get_region(rds)
    end = now or datetime.now(UTC)
    start = end - timedelta(days=lookback_days)

    findings = []
    paginator = rds.get_paginator("describe_db_instances")
    for page in paginator.paginate():
        for db in page.get("DBInstances", []):
            if db.get("DBInstanceStatus") != "available":
                continue
            db_arn = db.get("DBInstanceArn", "")
            tags = []
            if db_arn:
                tags = rds.list_tags_for_resource(ResourceName=db_arn).get("TagList", [])
                if is_ignored(tags):
                    continue

            db_id = db["DBInstanceIdentifier"]
            max_conn = _max_connections(cloudwatch, db_id, start, end)
            if max_conn > 0:
                continue

            instance_class = db.get("DBInstanceClass", "db.t3.medium")
            multi_az = bool(db.get("MultiAZ", False))
            tag_map = tags_to_dict(tags)
            finding = {
                "type": "rds_idle",
                "resourceId": db_id,
                "region": region,
                "monthlyCost": rds_monthly_cost(instance_class, multi_az=multi_az),
                "details": {
                    "instanceClass": instance_class,
                    "engine": db.get("Engine", "postgres"),
                    "multiAz": multi_az,
                    "maxConnections7d": int(max_conn),
                },
            }
            finding["preflight"] = analyze_preflight(finding, tags=tag_map)
            findings.append(finding)
    return findings
