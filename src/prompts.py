"""Prompt templates and deterministic fallback explanations for WasteLens."""
import json

RISK_LEVELS = ("low", "medium", "high")

EXPLAIN_SYSTEM_PROMPT = (
    "You are a cloud FinOps assistant. Given one AWS idle-resource finding, "
    "return ONLY a valid JSON object with two keys: "
    '"explanation" (1-2 concise plain-English sentences explaining why it wastes money '
    "and how to verify it is safe to clean up) and "
    '"riskLevel" (one of "low", "medium", "high"). '
    "Do not include markdown fences, extra keys, or dollar amounts."
)


def build_explain_user_prompt(finding: dict) -> str:
    """Format a finding into a prompt payload for Bedrock."""
    payload = {
        "type": finding.get("type"),
        "resourceId": finding.get("resourceId"),
        "region": finding.get("region"),
        "monthlyCostUsd": finding.get("monthlyCost"),
        "details": finding.get("details", {}),
    }
    return f"Analyze this AWS waste finding and return JSON:\n{json.dumps(payload)}"


def fallback_explanation(finding: dict) -> dict[str, str]:
    """Return a deterministic explanation when Bedrock is unavailable or fails."""
    ftype = finding.get("type", "unknown")
    rid = finding.get("resourceId", "resource")
    details = finding.get("details", {})

    if ftype == "ebs_unattached":
        size = details.get("sizeGb", "unknown")
        return {
            "explanation": (
                f"EBS volume {rid} ({size} GB) is unattached ('available' state). "
                "Verify no team needs it, then snapshot and delete it."
            ),
            "riskLevel": "low",
        }
    if ftype == "eip_unassociated":
        return {
            "explanation": (
                f"Elastic IP {rid} is allocated but not attached to any instance or ENI. "
                "Release it if no DNS record or allowlist depends on this static IP."
            ),
            "riskLevel": "low",
        }
    if ftype == "snapshot_orphaned":
        age = details.get("ageDays", "90+")
        return {
            "explanation": (
                f"Snapshot {rid} is {age} days old and its source volume no longer exists. "
                "Confirm it is not required for compliance before deleting."
            ),
            "riskLevel": "medium",
        }
    if ftype == "ec2_idle":
        cpu = details.get("avgCpuPct", "<5")
        itype = details.get("instanceType", "EC2")
        return {
            "explanation": (
                f"Running {itype} instance {rid} averaged {cpu}% CPU over the last week. "
                "Check if it is a forgotten dev/test box before stopping it."
            ),
            "riskLevel": "high",
        }
    if ftype == "elb_idle":
        lb_type = details.get("lbType", "application")
        return {
            "explanation": (
                f"{lb_type.title()} Load Balancer {rid} served 0 requests over the last 7 days. "
                "Verify no DNS records point to it before deleting."
            ),
            "riskLevel": "medium",
        }
    if ftype == "rds_idle":
        db_cls = details.get("instanceClass", "RDS")
        engine = details.get("engine", "database")
        return {
            "explanation": (
                f"RDS {engine} instance {rid} ({db_cls}) had 0 database connections over 7 days. "
                "Confirm no scheduled jobs depend on it before stopping."
            ),
            "riskLevel": "high",
        }
    return {
        "explanation": f"Resource {rid} ({ftype}) appears idle. Review before cleanup.",
        "riskLevel": "medium",
    }
