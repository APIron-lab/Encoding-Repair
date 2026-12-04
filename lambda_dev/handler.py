"""Thin Lambda handler for the Encoding Repair v2 dev function.

Accepts both event shapes and normalizes them to the v2 request:
- API Gateway proxy events (body + isBase64Encoded), returning a
  proxy response {statusCode, headers, body}.
- Direct Invoke payloads (the request JSON itself), returning the
  response dict itself.
The response body is the v2 result/meta structure, identical to the
/core function's EncodingRepairResponse.
"""
from __future__ import annotations

import base64
import json

from pydantic import ValidationError

from core.encoding_repair_v2 import EncodingRepairRequestV2, repair_encoding_v2


def _extract_payload(event):
    if isinstance(event, dict) and "body" in event:
        body = event.get("body") or ""
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8")
        if isinstance(body, bytes):
            body = body.decode("utf-8")
        if not isinstance(body, str):
            raise ValueError("request body must be a JSON string")
        payload = json.loads(body) if body else {}
    else:
        payload = event
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    return payload


def _is_proxy_event(event):
    return isinstance(event, dict) and (
        "httpMethod" in event or "requestContext" in event)


# コアが返すリクエスト誤りの status。これらは API Gateway 形式では
# 400 として返す（直接 Invoke 形式では result/meta をそのまま返し、
# status で判別する）。処理結果を表す status（ok / low_confidence /
# ambiguous / decode_error / no_meaningful_output）は 200。
CORE_ERROR_STATUSES = {"invalid_base64", "invalid_manual_mode_params",
                       "invalid_encoding_name"}


def lambda_handler(event, context=None):
    is_proxy = _is_proxy_event(event)
    try:
        payload = _extract_payload(event)
        request = EncodingRepairRequestV2(**payload)
    except (ValueError, TypeError, ValidationError) as exc:
        error = {"error": "invalid_request", "detail": str(exc)[:500]}
        if is_proxy:
            return {"statusCode": 400,
                    "headers": {"Content-Type": "application/json"},
                    "body": json.dumps(error)}
        return error
    try:
        response = repair_encoding_v2(request)
    except Exception:
        error = {"error": "internal_error"}
        if is_proxy:
            return {"statusCode": 500,
                    "headers": {"Content-Type": "application/json"},
                    "body": json.dumps(error)}
        return error
    body = response.model_dump()
    if is_proxy:
        status_code = 400 if body["meta"]["status"] in CORE_ERROR_STATUSES \
            else 200
        return {"statusCode": status_code,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(body, ensure_ascii=False)}
    return body
