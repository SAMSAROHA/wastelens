"""Shared DynamoDB and JSON serialization helpers for Lambda handlers."""
from decimal import Decimal
from typing import Any


def to_dynamodb(value: Any) -> Any:
    """Recursively convert floats to Decimal for boto3 DynamoDB."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_dynamodb(v) for v in value]
    return value


def from_dynamodb(value: Any) -> Any:
    """Recursively convert Decimals back to int/float for JSON serialization."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: from_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamodb(v) for v in value]
    return value
