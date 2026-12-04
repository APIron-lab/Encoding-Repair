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
        return json.loads(body) if body else {}
    return event


def _is_proxy_event(event):
    return isinstance(event, dict) and (
        "httpMethod" in event or "requestContext" in event)


def lambda_handler(event, context=None):
    is_proxy = _is_proxy_event(event)
    try:
        payload = _extract_payload(event)
        request = EncodingRepairRequestV2(**payload)
    except (ValueError, ValidationError) as exc:
        error = {"error": "invalid_request", "detail": str(exc)[:500]}
        if is_proxy:
            return {"statusCode": 400,
                    "headers": {"Content-Type": "application/json"},
                    "body": json.dumps(error)}
        return error
    response = repair_encoding_v2(request)
    body = response.model_dump()
    if is_proxy:
        return {"statusCode": 200,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(body, ensure_ascii=False)}
    return body
