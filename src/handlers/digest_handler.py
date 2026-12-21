"""Lambda handler: builds a scan summary and publishes it to SNS."""
import os

import boto3


def build_digest_message(event: dict) -> tuple[str, str]:
    """Return (subject, body) for the SNS digest notification."""
    findings = event.get("findings", [])
    total = round(sum(float(f.get("monthlyCost", 0)) for f in findings), 2)
    count = len(findings)

    subject = f"WasteLens Scan: {count} findings (${total:.2f}/mo potential savings)"

    if count == 0:
        return subject, "WasteLens scan completed. No idle resources were found."

    top5 = sorted(findings, key=lambda f: float(f.get("monthlyCost", 0)), reverse=True)[:5]
    lines = [
        f"WasteLens found {count} idle resource(s) costing ~${total:.2f}/month.",
        "",
        "Top findings:",
    ]
    for idx, f in enumerate(top5, start=1):
        cost = float(f.get("monthlyCost", 0))
        risk = f.get("riskLevel", "unknown")
        lines.append(
            f"{idx}. [{f.get('type')}] {f.get('resourceId')} (${cost:.2f}/mo, risk: {risk})"
        )
        if f.get("explanation"):
            lines.append(f"   {f['explanation']}")

    lines.append("")
    lines.append("Review and approve cleanups in the WasteLens dashboard.")
    return subject, "\n".join(lines)


def publish_digest(event: dict, sns=None, topic_arn: str | None = None) -> dict:
    """Publish the scan summary to the configured SNS topic."""
    topic_arn = topic_arn or os.environ.get("SNS_TOPIC_ARN", "")
    subject, message = build_digest_message(event)
    if topic_arn:
        sns = sns or boto3.client("sns")
        sns.publish(TopicArn=topic_arn, Subject=subject[:100], Message=message)
    return {
        "published": bool(topic_arn),
        "subject": subject,
        "findingCount": len(event.get("findings", [])),
    }


def handler(event: dict, context=None) -> dict:
    """Lambda entry point."""
    return publish_digest(event)
