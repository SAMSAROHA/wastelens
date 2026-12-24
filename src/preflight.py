"""Blast-radius pre-flight checks, IaC drift detection, confidence scoring, and parking math.

All calculations are 100% deterministic Python (no LLM involvement).
"""
from typing import Any

from src.detectors.common import tags_to_dict

# Off-hours parking presets (hours stopped per 168-hour week)
PARKING_PRESETS: dict[str, dict[str, Any]] = {
    "business_9_to_6": {
        "label": "Business Hours (Mon–Fri 9am–6pm)",
        "stoppedHoursPerWeek": 123,
        "savingsPct": 73,
        "cronStop": "cron(0 18 ? * MON-FRI *)",
        "cronStart": "cron(0 9 ? * MON-FRI *)",
    },
    "extended_8_to_8": {
        "label": "Extended Workday (Mon–Fri 8am–8pm)",
        "stoppedHoursPerWeek": 108,
        "savingsPct": 64,
        "cronStop": "cron(0 20 ? * MON-FRI *)",
        "cronStart": "cron(0 8 ? * MON-FRI *)",
    },
    "weekends_only": {
        "label": "Weekends Only (Fri 8pm–Mon 8am)",
        "stoppedHoursPerWeek": 60,
        "savingsPct": 36,
        "cronStop": "cron(0 20 ? * FRI *)",
        "cronStart": "cron(0 8 ? * MON *)",
    },
}


def detect_iac_origin(tag_map: dict[str, str]) -> dict[str, Any]:
    """Identify whether a resource is ClickOps or managed by Terraform/CDK/CloudFormation."""
    lower = {k.lower(): v for k, v in tag_map.items()}

    if "aws:cdk:path" in lower or "cdk:stack" in lower:
        stack = tag_map.get("aws:cloudformation:stack-name") or tag_map.get("aws:cdk:path", "CDK")
        return {"iacManaged": True, "iacTool": "cdk", "iacStack": stack}
    if "aws:cloudformation:stack-name" in lower:
        return {
            "iacManaged": True,
            "iacTool": "cloudformation",
            "iacStack": tag_map["aws:cloudformation:stack-name"],
        }
    managed_by = lower.get("managedby", "") or lower.get("managed_by", "") or lower.get("iac", "")
    if "terraform" in managed_by.lower() or "terraformworkspace" in lower or "terraform" in lower:
        ws = (
            tag_map.get("TerraformWorkspace")
            or tag_map.get("terraform:workspace")
            or tag_map.get("Workspace")
            or "default"
        )
        return {"iacManaged": True, "iacTool": "terraform", "iacStack": ws}

    return {"iacManaged": False, "iacTool": "clickops", "iacStack": ""}


def build_iac_snippet(finding: dict, iac_tool: str, iac_stack: str) -> str:
    """Return safe IaC removal guidance to avoid drift on managed resources."""
    rid = finding.get("resourceId", "resource")
    ftype = finding.get("type", "")
    if iac_tool == "terraform":
        tf_type = {
            "ebs_unattached": "aws_ebs_volume",
            "eip_unassociated": "aws_eip",
            "snapshot_orphaned": "aws_ebs_snapshot",
            "ec2_idle": "aws_instance",
            "elb_idle": "aws_lb",
            "rds_idle": "aws_db_instance",
        }.get(ftype, "aws_resource")
        return (
            f"# Managed by Terraform (workspace: {iac_stack})\n"
            f"# Remove the {tf_type} block in code first, then apply:\n"
            f"terraform workspace select {iac_stack}\n"
            f"terraform plan -target={tf_type}.{rid.replace('-', '_')}\n"
            f"terraform apply"
        )
    if iac_tool in ("cdk", "cloudformation"):
        return (
            f"# Managed by {iac_tool.upper()} (stack: {iac_stack})\n"
            f"# Remove the construct/resource for {rid} in your stack code, then deploy:\n"
            f"cdk diff {iac_stack}\n"
            f"cdk deploy {iac_stack}"
        )
    return ""


REVERSIBLE_TYPES = {"ebs_unattached", "ec2_idle", "rds_idle"}


def is_reversible(finding_type: str) -> bool:
    """Return True if remediation can be undone (safety snapshot or start instance)."""
    return finding_type in REVERSIBLE_TYPES


def confidence_band(score: int) -> str:
    """Classify numeric confidence score into high/medium/low band."""
    if score >= 75:
        return "high"
    if score >= 45:
        return "medium"
    return "low"


def check_dependencies(
    finding: dict,
    ec2=None,
    elbv2=None,
) -> list[dict[str, str]]:
    """Run read-only reverse-dependency checks for blast-radius assessment."""
    deps: list[dict[str, str]] = []
    ftype = finding.get("type")
    rid = finding.get("resourceId", "")
    details = finding.get("details") or {}

    if ftype == "snapshot_orphaned" and ec2 is not None:
        try:
            images = ec2.describe_images(Owners=["self"]).get("Images", [])
            for img in images:
                for bdm in img.get("BlockDeviceMappings", []):
                    snap_id = bdm.get("Ebs", {}).get("SnapshotId")
                    if snap_id == rid:
                        deps.append(
                            {
                                "kind": "ami_reference",
                                "target": img["ImageId"],
                                "severity": "blocker",
                                "message": (
                                    f"Snapshot is backing AMI {img['ImageId']} "
                                    f"({img.get('Name', '')})"
                                ),
                            }
                        )
        except Exception:
            pass

    if ftype == "elb_idle" and elbv2 is not None:
        lb_arn = details.get("loadBalancerArn")
        if lb_arn:
            try:
                tgs = elbv2.describe_target_groups(LoadBalancerArn=lb_arn).get("TargetGroups", [])
                for tg in tgs:
                    deps.append(
                        {
                            "kind": "target_group",
                            "target": tg["TargetGroupName"],
                            "severity": "warning",
                            "message": f"Attached to Target Group {tg['TargetGroupName']}",
                        }
                    )
            except Exception:
                pass

    if ftype == "eip_unassociated" and ec2 is not None:
        public_ip = details.get("publicIp")
        if public_ip:
            cidr = f"{public_ip}/32"
            try:
                sgs = ec2.describe_security_groups().get("SecurityGroups", [])
                for sg in sgs:
                    matched = any(
                        ip_range.get("CidrIp") == cidr
                        for perm in sg.get("IpPermissions", [])
                        for ip_range in perm.get("IpRanges", [])
                    )
                    if matched:
                        deps.append(
                            {
                                "kind": "security_group_cidr",
                                "target": sg["GroupId"],
                                "severity": "warning",
                                "message": (
                                    f"IP {cidr} is allowlisted in Security Group {sg['GroupId']}"
                                ),
                            }
                        )
            except Exception:
                pass

    return deps


def build_parking_estimate(finding: dict) -> dict[str, Any] | None:
    """Compute off-hours parking savings for EC2/RDS resources."""
    ftype = finding.get("type")
    if ftype not in ("ec2_idle", "rds_idle"):
        return None
    monthly = float(finding.get("monthlyCost", 0))
    options = []
    for key, preset in PARKING_PRESETS.items():
        saved = round(monthly * (preset["savingsPct"] / 100.0), 2)
        options.append(
            {
                "id": key,
                "label": preset["label"],
                "savingsPct": preset["savingsPct"],
                "monthlySavings": saved,
                "annualSavings": round(saved * 12, 2),
                "cronStop": preset["cronStop"],
                "cronStart": preset["cronStart"],
            }
        )
    return {
        "recommendedId": "business_9_to_6",
        "options": options,
    }


def analyze_preflight(
    finding: dict,
    tags: list[dict[str, str]] | dict[str, str] | None = None,
    ec2=None,
    elbv2=None,
) -> dict[str, Any]:
    """Produce blast-radius, IaC drift, owner attribution, confidence score, and parking plan."""
    tag_map = tags if isinstance(tags, dict) else tags_to_dict(tags)
    lower = {k.lower(): v for k, v in tag_map.items()}

    iac = detect_iac_origin(tag_map)
    deps = check_dependencies(finding, ec2=ec2, elbv2=elbv2)
    env = lower.get("env") or lower.get("environment") or "untagged"
    owner = (
        tag_map.get("Owner")
        or tag_map.get("owner")
        or tag_map.get("Team")
        or tag_map.get("team")
        or "unassigned"
    )

    # Multi-signal Confidence Score (0-100)
    score = 55
    signals: list[dict[str, Any]] = []

    ftype = finding.get("type", "")
    if ftype in ("ebs_unattached", "eip_unassociated"):
        score += 20
        signals.append(
            {"label": "Detached resource", "impact": +20, "detail": "Not attached to compute"}
        )
    elif ftype in ("elb_idle", "rds_idle"):
        score += 15
        signals.append(
            {"label": "Zero 7d traffic", "impact": +15, "detail": "0 requests/connections in 7d"}
        )
    elif ftype == "snapshot_orphaned":
        score += 15
        signals.append(
            {"label": "Orphaned backup", "impact": +15, "detail": "Source volume deleted (>90d)"}
        )
    elif ftype == "ec2_idle":
        score += 10
        signals.append(
            {"label": "Low 7d CPU", "impact": +10, "detail": "Average CPU below threshold"}
        )

    if env in ("dev", "staging", "qa", "sandbox", "test"):
        score += 15
        signals.append(
            {"label": f"Non-prod ({env})", "impact": +15, "detail": "Lower blast radius"}
        )
    elif env in ("prod", "production"):
        score -= 30
        signals.append(
            {"label": "Production tag", "impact": -30, "detail": "Requires manual owner sign-off"}
        )
    else:
        score += 5
        signals.append({"label": "Untagged env", "impact": +5, "detail": "No Env/Environment tag"})

    if iac["iacManaged"]:
        score -= 20
        signals.append(
            {
                "label": f"{iac['iacTool'].upper()} managed",
                "impact": -20,
                "detail": f"Console deletion causes drift in {iac['iacStack']}",
            }
        )
    else:
        score += 10
        signals.append(
            {"label": "ClickOps origin", "impact": +10, "detail": "No IaC stack tags found"}
        )

    blockers = [d for d in deps if d.get("severity") == "blocker"]
    if blockers:
        score -= 40
        signals.append(
            {
                "label": "Active blocker dependency",
                "impact": -40,
                "detail": blockers[0]["message"],
            }
        )
    elif deps:
        score -= 15
        signals.append(
            {
                "label": f"{len(deps)} soft reference(s)",
                "impact": -15,
                "detail": deps[0]["message"],
            }
        )
    else:
        score += 10
        signals.append(
            {"label": "0 dependencies", "impact": +10, "detail": "Clean blast-radius check"}
        )

    score = max(5, min(99, score))
    if blockers:
        score = min(score, 30)

    drift_risk = "none"
    if blockers:
        drift_risk = "blocked"
    elif iac["iacManaged"] or deps:
        drift_risk = "warning"

    return {
        "iacManaged": iac["iacManaged"],
        "iacTool": iac["iacTool"],
        "iacStack": iac["iacStack"],
        "iacSnippet": build_iac_snippet(finding, iac["iacTool"], iac["iacStack"]),
        "dependencies": deps,
        "driftRisk": drift_risk,
        "environment": env,
        "owner": owner,
        "reversible": is_reversible(ftype),
        "confidenceScore": score,
        "confidenceBand": confidence_band(score),
        "confidenceSignals": signals,
        "parkingEstimate": build_parking_estimate(finding),
    }
