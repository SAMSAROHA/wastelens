"""Lambda handler: API Gateway routes for WasteLens dashboard."""
import json
import os
from urllib.parse import unquote

import boto3
from boto3.dynamodb.conditions import Key

from src.detectors import ALL_DETECTORS
from src.handlers.db import from_dynamodb


def _response(status_code: int, body: dict | list) -> dict:
    allowed_origin = os.environ.get("ALLOWED_ORIGIN", "*")
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": allowed_origin,
            "Access-Control-Allow-Headers": "Authorization,Content-Type",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
        "body": json.dumps(from_dynamodb(body)),
    }


def _get_latest_scan(scans_table, account_id: str | None = None) -> dict | None:
    if account_id:
        resp = scans_table.query(
            KeyConditionExpression=Key("accountId").eq(account_id),
            ScanIndexForward=False,
            Limit=1,
        )
        items = resp.get("Items", [])
        return items[0] if items else None

    resp = scans_table.scan()
    items = resp.get("Items", [])
    if not items:
        return None
    return max(items, key=lambda item: item.get("startedAt", ""))


def _find_by_finding_id(findings_table, finding_id: str) -> dict | None:
    resp = findings_table.query(
        IndexName="findingId-index",
        KeyConditionExpression=Key("findingId").eq(finding_id),
        Limit=1,
    )
    items = resp.get("Items", [])
    return items[0] if items else None


def handle_api(
    event: dict,
    dynamodb=None,
    lambda_client=None,
    sfn_client=None,
    findings_table_name: str | None = None,
    scans_table_name: str | None = None,
    cleanup_function_name: str | None = None,
    state_machine_arn: str | None = None,
) -> dict:
    """Route API Gateway HTTP/REST requests to DynamoDB and cleanup Lambda."""
    method = (
        event.get("httpMethod")
        or event.get("requestContext", {}).get("http", {}).get("method", "GET")
    ).upper()
    path = event.get("rawPath") or event.get("path") or "/"

    if method == "OPTIONS":
        return _response(200, {"ok": True})

    dynamodb = dynamodb or boto3.resource("dynamodb")
    findings_table = dynamodb.Table(findings_table_name or os.environ["FINDINGS_TABLE"])
    scans_table = dynamodb.Table(scans_table_name or os.environ["SCANS_TABLE"])

    if method == "GET" and path.rstrip("/") == "/scans":
        items = scans_table.scan().get("Items", [])
        items.sort(key=lambda item: item.get("startedAt", ""))
        return _response(200, {"scans": items})

    if method == "GET" and path.rstrip("/") == "/scans/latest":
        latest = _get_latest_scan(scans_table)
        if not latest:
            return _response(404, {"error": "No scans found"})
        return _response(200, latest)

    if method == "POST" and path.rstrip("/") == "/scans/run":
        sm_arn = state_machine_arn or os.environ.get("STATE_MACHINE_ARN")
        if not sm_arn:
            return _response(503, {"error": "STATE_MACHINE_ARN is not configured"})
        sfn_client = sfn_client or boto3.client("stepfunctions")
        exec_resp = sfn_client.start_execution(
            stateMachineArn=sm_arn,
            input=json.dumps({"detectors": ALL_DETECTORS}),
        )
        return _response(
            202,
            {"status": "started", "executionArn": exec_resp["executionArn"]},
        )

    if method == "GET" and path.rstrip("/") == "/findings":
        latest = _get_latest_scan(scans_table)
        if not latest:
            return _response(200, {"findings": [], "scan": None})
        pk = f"{latest['accountId']}#{latest['scanId']}"
        resp = findings_table.query(KeyConditionExpression=Key("pk").eq(pk))
        return _response(200, {"findings": resp.get("Items", []), "scan": latest})

    if method == "POST" and path.rstrip("/") == "/findings/bulk":
        raw_body = event.get("body") or "{}"
        payload = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
        finding_ids = payload.get("findingIds") or []
        action = payload.get("action")
        if action not in ("approve", "ignore") or not isinstance(finding_ids, list):
            return _response(400, {"error": "Expected findingIds list and action approve|ignore"})

        results = []
        fn_name = cleanup_function_name or os.environ.get("CLEANUP_FUNCTION_NAME")
        for fid in finding_ids:
            item = _find_by_finding_id(findings_table, str(fid))
            if not item:
                results.append({"findingId": fid, "error": "not found"})
                continue
            new_status = "approved" if action == "approve" else "ignored"
            findings_table.update_item(
                Key={"pk": item["pk"], "sk": item["sk"]},
                UpdateExpression="SET #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": new_status},
            )
            updated = {**from_dynamodb(item), "status": new_status}
            cleanup_res = None
            if action == "approve" and fn_name:
                lambda_client = lambda_client or boto3.client("lambda")
                resp = lambda_client.invoke(
                    FunctionName=fn_name,
                    InvocationType="RequestResponse",
                    Payload=json.dumps(updated).encode("utf-8"),
                )
                cleanup_res = json.loads(resp["Payload"].read().decode("utf-8"))
                if cleanup_res and cleanup_res.get("action") == "cleaned":
                    updated["status"] = "cleaned"
            results.append({"finding": updated, "cleanup": cleanup_res})
        return _response(200, {"results": results, "processed": len(results)})

    parts = [p for p in path.split("/") if p]
    if method == "POST" and len(parts) == 3 and parts[0] == "findings":
        finding_id = unquote(parts[1])
        action = parts[2]
        if action not in ("approve", "ignore", "quarantine", "restore"):
            return _response(404, {"error": "Unknown action"})

        item = _find_by_finding_id(findings_table, finding_id)
        if not item:
            return _response(404, {"error": f"Finding {finding_id} not found"})

        item_dict = from_dynamodb(item)
        fn_name = cleanup_function_name or os.environ.get("CLEANUP_FUNCTION_NAME")

        if action in ("quarantine", "restore"):
            if not fn_name:
                return _response(503, {"error": "CLEANUP_FUNCTION_NAME is not configured"})
            lambda_client = lambda_client or boto3.client("lambda")
            resp = lambda_client.invoke(
                FunctionName=fn_name,
                InvocationType="RequestResponse",
                Payload=json.dumps({**item_dict, "operation": action}).encode("utf-8"),
            )
            op_result = json.loads(resp["Payload"].read().decode("utf-8"))
            new_status = item_dict.get("status")
            if op_result.get("action") == "quarantined":
                new_status = "quarantined"
            elif op_result.get("action") == "restored":
                new_status = op_result.get("newStatus", "open")
            updated = {**item_dict, "status": new_status}
            return _response(200, {"finding": updated, "result": op_result})

        new_status = "approved" if action == "approve" else "ignored"
        findings_table.update_item(
            Key={"pk": item["pk"], "sk": item["sk"]},
            UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": new_status},
        )
        updated = {**item_dict, "status": new_status}

        cleanup_result = None
        if action == "approve" and fn_name:
            lambda_client = lambda_client or boto3.client("lambda")
            resp = lambda_client.invoke(
                FunctionName=fn_name,
                InvocationType="RequestResponse",
                Payload=json.dumps({**updated, "operation": "cleanup"}).encode("utf-8"),
            )
            cleanup_result = json.loads(resp["Payload"].read().decode("utf-8"))
            if cleanup_result and cleanup_result.get("action") == "cleaned":
                updated["status"] = "cleaned"
            elif cleanup_result and cleanup_result.get("action") == "blocked":
                findings_table.update_item(
                    Key={"pk": item["pk"], "sk": item["sk"]},
                    UpdateExpression="SET #s = :s",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":s": "open"},
                )
                updated["status"] = "open"

        return _response(200, {"finding": updated, "cleanup": cleanup_result})

    return _response(404, {"error": f"Route not found: {method} {path}"})


def handler(event: dict, context=None) -> dict:
    """Lambda entry point."""
    return handle_api(event)
