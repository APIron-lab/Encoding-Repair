# tests/test_lambda_handler.py
"""Handler-level tests: both event formats, the plan's 6 synthetic
cases, and the full 86-case corpus through the handler."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from lambda_dev.handler import lambda_handler

CORPUS = Path(__file__).parent / "data" / "corpus.jsonl"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def direct(payload):
    return lambda_handler(payload)


def proxy(payload, raw_body=False):
    body = payload if raw_body else json.dumps(payload)
    event = {"httpMethod": "POST", "requestContext": {},
             "body": body, "isBase64Encoded": False}
    out = lambda_handler(event)
    assert out["statusCode"] == 200
    return json.loads(out["body"])


def payload_for(text: str, encoding: str):
    return {"mode": "auto", "raw_bytes_base64": b64(text.encode(encoding))}


SIX_CASES = [
    ("請求書の金額を確認してください。", "cp932", "cp932"),
    ("データ移行の際、文字コードの変換にご注意ください。" * 8, "euc_jp", "euc_jp"),
    ("納品書番号: INV-2026-001、合計金額は128,000円です。", "iso2022_jp", "iso2022_jp"),
    ("株式会社サンプル商事 御中", "cp932", "cp932"),
]


def test_six_cases_both_formats():
    for text, enc, _ in SIX_CASES:
        for run in (direct, proxy):
            out = run(payload_for(text, enc))
            assert out["result"]["fixed_text"] == text
    # Valid UTF-8 stays unchanged
    text = "正常なテキストです。Café 😀"
    for run in (direct, proxy):
        out = run(payload_for(text, "utf-8"))
        assert out["result"]["fixed_text"] == text
        assert out["result"]["changed"] is False
    # Halfwidth-kana-heavy CP932
    text = "半角ｶﾀｶﾅを含むレガシーなデータです。"
    for run in (direct, proxy):
        out = run(payload_for(text, "cp932"))
        assert out["result"]["fixed_text"] == text
    # Invalid bytes: responds, does not fabricate
    payload = {"mode": "auto", "raw_bytes_base64": b64(b"\xff\xfe\x00\x9f\x82")}
    for run in (direct, proxy):
        out = run(payload)
        assert out["meta"]["status"] in ("ok", "unrepairable", "low_confidence",
                                         "no_candidate")
        assert isinstance(out["result"]["fixed_text"], str)


def test_detected_path_cp932():
    out = direct(payload_for("請求書の金額を確認してください。", "cp932"))
    assert out["meta"]["detected_path"].startswith("cp932")


def test_proxy_base64_body():
    payload = payload_for("請求書の金額を確認してください。", "cp932")
    event = {"httpMethod": "POST", "requestContext": {},
             "body": b64(json.dumps(payload).encode("utf-8")),
             "isBase64Encoded": True}
    out = lambda_handler(event)
    assert out["statusCode"] == 200
    assert json.loads(out["body"])["result"]["fixed_text"] == \
        "請求書の金額を確認してください。"


def test_invalid_payload():
    out = lambda_handler({"httpMethod": "POST", "requestContext": {},
                          "body": "{}", "isBase64Encoded": False})
    assert out["statusCode"] == 400
    out = lambda_handler({"mode": "auto"})
    assert "error" in out


def test_corpus_through_handler_both_formats():
    cases = [json.loads(l) for l in CORPUS.read_text().splitlines() if l.strip()]
    assert len(cases) == 86
    for case in cases:
        payload = {"mode": "auto",
                   "raw_bytes_base64": case["raw_bytes_base64"]}
        for run in (direct, proxy):
            out = run(payload)
            assert out["result"]["fixed_text"] == case["original"], case["case_id"]
