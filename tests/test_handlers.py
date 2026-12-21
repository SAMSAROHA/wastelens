import io
import json
from unittest.mock import MagicMock

import boto3
from moto import mock_aws

from src.handlers.digest_handler import publish_digest
from src.handlers.explain_handler import explain_findings
from src.handlers.scan_handler import handler as scan_handler
from src.handlers.store_handler import store_scan


def _create_tables(dynamodb):
    dynamodb.create_table(
        TableName="Findings",
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
            {"AttributeName": "findingId", "AttributeType": "S"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "findingId-index",
                "KeySchema": [{"AttributeName": "findingId", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.create_table(
        TableName="Scans",
        KeySchema=[
            {"AttributeName": "accountId", "KeyType": "HASH"},
            {"AttributeName": "scanId", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "accountId", "AttributeType": "S"},
            {"AttributeName": "scanId", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@mock_aws
def test_scan_and_store_flow(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    ec2 = boto3.client("ec2", region_name="us-east-1")
    ec2.create_volume(AvailabilityZone="us-east-1a", Size=10, VolumeType="gp3")

    scan_out = scan_handler({"detector": "ebs_unattached"})
    assert len(scan_out["findings"]) == 1

    dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
    _create_tables(dynamodb)
    stored = store_scan(
        findings=scan_out["findings"],
        dynamodb=dynamodb,
        findings_table_name="Findings",
        scans_table_name="Scans",
        account_id="111122223333",
        scan_id="scan-1",
    )
    assert stored["findingCount"] == 1
    assert stored["totalMonthlySavings"] == 0.8


def test_explain_fallback_when_no_model():
    out = explain_findings(
        {
            "findings": [
                {
                    "type": "ebs_unattached",
                    "resourceId": "vol-123",
                    "monthlyCost": 4.0,
                    "details": {"sizeGb": 50},
                }
            ]
        },
        model_id="",
    )
    assert out["findings"][0]["riskLevel"] == "low"
    assert "vol-123" in out["findings"][0]["explanation"]


def test_explain_uses_bedrock_json():
    mock_bedrock = MagicMock()
    payload = json.dumps(
        {
            "content": [
                {
                    "text": json.dumps(
                        {
                            "explanation": "Unused volume from old build.",
                            "riskLevel": "medium",
                        }
                    )
                }
            ]
        }
    ).encode("utf-8")
    mock_bedrock.invoke_model.return_value = {"body": io.BytesIO(payload)}

    out = explain_findings(
        {"findings": [{"type": "ebs_unattached", "resourceId": "vol-999", "monthlyCost": 8.0}]},
        bedrock_runtime=mock_bedrock,
        model_id="anthropic.claude-3-haiku-20240307-v1:0",
    )
    assert out["findings"][0]["explanation"] == "Unused volume from old build."
    assert out["findings"][0]["riskLevel"] == "medium"


@mock_aws
def test_digest_publishes_to_sns():
    sns = boto3.client("sns", region_name="us-east-1")
    topic_arn = sns.create_topic(Name="wastelens-alerts")["TopicArn"]
    res = publish_digest(
        {
            "findings": [
                {"type": "eip_unassociated", "resourceId": "eipalloc-1", "monthlyCost": 3.65}
            ]
        },
        sns=sns,
        topic_arn=topic_arn,
    )
    assert res["published"] is True
    assert "$3.65/mo" in res["subject"]
