"""Lambda handler: enriches findings with Bedrock plain-English explanations."""
import json
import os

import boto3

from src.prompts import (
    EXPLAIN_SYSTEM_PROMPT,
    RISK_LEVELS,
    build_explain_user_prompt,
    fallback_explanation,
)


def _invoke_bedrock(bedrock_runtime, model_id: str, finding: dict) -> dict[str, str]:
    body = json.dumps(
        {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 256,
            "temperature": 0.2,
            "system": EXPLAIN_SYSTEM_PROMPT,
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": build_explain_user_prompt(finding)}],
                }
            ],
        }
    )
    resp = bedrock_runtime.invoke_model(
        modelId=model_id,
        contentType="application/json",
        accept="application/json",
        body=body,
    )
    raw = json.loads(resp["body"].read().decode("utf-8"))
    text = raw["content"][0]["text"].strip()
    parsed = json.loads(text)
    explanation = str(parsed["explanation"]).strip()
    risk = str(parsed["riskLevel"]).lower().strip()
    if risk not in RISK_LEVELS or not explanation:
        raise ValueError("Invalid Bedrock JSON payload")
    return {"explanation": explanation, "riskLevel": risk}


def explain_findings(
    event: dict,
    bedrock_runtime=None,
    dynamodb=None,
    model_id: str | None = None,
    findings_table_name: str | None = None,
) -> dict:
    """Attach explanation and riskLevel to each finding, falling back safely on error."""
    model_id = model_id if model_id is not None else os.environ.get("MODEL_ID", "")
    findings = event.get("findings", [])

    if model_id and bedrock_runtime is None:
        bedrock_runtime = boto3.client("bedrock-runtime")

    table_name = findings_table_name or os.environ.get("FINDINGS_TABLE")
    findings_table = None
    if table_name:
        dynamodb = dynamodb or boto3.resource("dynamodb")
        findings_table = dynamodb.Table(table_name)

    enriched: list[dict] = []
    for finding in findings:
        if model_id and bedrock_runtime is not None:
            try:
                ai_out = _invoke_bedrock(bedrock_runtime, model_id, finding)
            except Exception:
                ai_out = fallback_explanation(finding)
        else:
            ai_out = fallback_explanation(finding)

        updated = {**finding, **ai_out}
        enriched.append(updated)

        if findings_table is not None and "pk" in finding and "sk" in finding:
            findings_table.update_item(
                Key={"pk": finding["pk"], "sk": finding["sk"]},
                UpdateExpression="SET explanation = :e, riskLevel = :r",
                ExpressionAttributeValues={
                    ":e": ai_out["explanation"],
                    ":r": ai_out["riskLevel"],
                },
            )

    return {
        **event,
        "findings": enriched,
    }


def handler(event: dict, context=None) -> dict:
    """Lambda entry point."""
    return explain_findings(event)
