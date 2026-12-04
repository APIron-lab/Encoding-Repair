# tests/test_nondestructive_v2.py
# 正常な UTF-8 テキストを auto モードが変更しないこと（非破壊性）の検証。
from __future__ import annotations

import base64

from core.encoding_repair_v2 import EncodingRepairRequestV2, repair_encoding_v2

NORMAL_UTF8_TEXTS = [
    "これはテストです。",
    "請求書の金額を確認してください。",
    "Café résumé naïve, déjà vu",
    "Señor López, ¿cómo está usted?",
    "Zürich ist schön.",
    "会議は明日10時からです。資料を添付します。",
    "Hello, world!",
    "新発売 🎉 本日より開始",
    "パスワードを再設定しました。",
]


def _auto(text: str):
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return repair_encoding_v2(EncodingRepairRequestV2(mode="auto", raw_bytes_base64=b64))


def test_normal_utf8_is_not_modified():
    for text in NORMAL_UTF8_TEXTS:
        resp = _auto(text)
        assert resp.result.fixed_text == text, f"modified: {text!r} -> {resp.result.fixed_text!r}"
        assert resp.result.changed is False
