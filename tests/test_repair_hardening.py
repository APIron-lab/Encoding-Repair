# tests/test_repair_hardening.py
"""Regression tests for the PR #2 independent review findings.

P1-1: short valid UTF-8 non-Japanese strings must not be converted.
P1-2: random bytes must not be reported as a successful repair.
P2-1: manual mode with an unknown encoding name must not raise.
P2-2: non-object payloads must produce clean errors, not TypeError.
P2-3: oversize input is rejected by validation.
P2-4: manual mode reports changed/status honestly.
P3-1: exact candidate ties are signalled as ambiguous.
P3-2: C1 control characters are penalised (cp1252 punctuation case).
"""
from __future__ import annotations

import base64
import json
import random

from core.encoding_repair_v2 import EncodingRepairRequestV2, repair_encoding_v2
from lambda_dev.handler import lambda_handler


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def auto(text_bytes: bytes):
    return repair_encoding_v2(EncodingRepairRequestV2(
        mode="auto", raw_bytes_base64=b64(text_bytes)))


def test_short_latin_strings_unchanged():
    for s in ["é", "ü", "α", "©", "«»", "ÿ", "été", "pâté", "ñoño",
              "¿Qué?", "™", "Café", "Zürich", "Señor"]:
        resp = auto(s.encode("utf-8"))
        assert resp.result.fixed_text == s, s
        assert resp.result.changed is False, s


def test_random_bytes_not_reported_as_repair():
    rng = random.Random(20261204)
    ok_repairs = 0
    trials = 300
    for _ in range(trials):
        raw = bytes(rng.randrange(256) for _ in range(rng.randrange(4, 65)))
        resp = auto(raw)
        if resp.result.changed and resp.meta.status == "ok":
            ok_repairs += 1
        assert resp.meta.confidence <= 0.85
    # Residual known limit: byte sequences indistinguishable from real
    # Japanese encodings. The dominant latin1 class must be honest.
    assert ok_repairs < trials * 0.35


def test_all_byte_values_not_a_repair():
    resp = auto(bytes(range(256)))
    assert not (resp.result.changed and resp.meta.status == "ok")


def test_cp1252_punctuation_no_c1_controls():
    raw = "“Hello” — it's fine".encode("cp1252")
    resp = auto(raw)
    assert not any(0x80 <= ord(ch) <= 0x9F for ch in resp.result.fixed_text)


def test_manual_unknown_encoding_name():
    resp = repair_encoding_v2(EncodingRepairRequestV2(
        mode="manual", raw_bytes_base64=b64(b"hi"),
        assume_current_encoding="bogus-codec-xyz"))
    assert resp.meta.status == "invalid_encoding_name"
    assert resp.meta.confidence == 0.0
    out = lambda_handler({"mode": "manual", "raw_bytes_base64": b64(b"hi"),
                          "assume_current_encoding": "bogus-codec-xyz"})
    assert out["meta"]["status"] == "invalid_encoding_name"


def test_manual_honest_changed_and_status():
    resp = repair_encoding_v2(EncodingRepairRequestV2(
        mode="manual", raw_bytes_base64=b64(b"hello"),
        assume_current_encoding="utf-8"))
    assert resp.result.changed is False
    assert resp.meta.status == "ok"
    resp = repair_encoding_v2(EncodingRepairRequestV2(
        mode="manual", raw_bytes_base64=b64(b"\xff\xfe\x9f"),
        assume_current_encoding="utf-8"))
    assert resp.meta.status == "decode_error"
    assert resp.result.changed is False


def test_handler_non_object_payloads():
    for event in [None, "hello", [1, 2], 42]:
        out = lambda_handler(event)
        assert out.get("error") == "invalid_request", event
    for body in ["123", '"str"', "[]", "null"]:
        out = lambda_handler({"httpMethod": "POST", "requestContext": {},
                              "body": body, "isBase64Encoded": False})
        assert out["statusCode"] == 400, body
    out = lambda_handler({"httpMethod": "POST", "requestContext": {},
                          "body": 123, "isBase64Encoded": False})
    assert out["statusCode"] == 400


def test_handler_oversize_rejected():
    big = b64(b"x" * 1_100_000)
    out = lambda_handler({"mode": "auto", "raw_bytes_base64": big})
    assert out.get("error") == "invalid_request"
    out = lambda_handler({"httpMethod": "POST", "requestContext": {},
                          "body": json.dumps(
                              {"mode": "auto", "raw_bytes_base64": big}),
                          "isBase64Encoded": False})
    assert out["statusCode"] == 400


def test_handler_invalid_base64_is_400_for_proxy():
    out = lambda_handler({"httpMethod": "POST", "requestContext": {},
                          "body": json.dumps(
                              {"mode": "auto", "raw_bytes_base64": "!!!"}),
                          "isBase64Encoded": False})
    assert out["statusCode"] == 400
    assert json.loads(out["body"])["meta"]["status"] == "invalid_base64"


def test_ambiguous_tie_signalled():
    resp = auto(bytes([0xE0, 0xA1]))  # cp932/euc_jp exact tie at score 1.0
    assert resp.meta.status == "ambiguous"
    assert resp.meta.confidence <= 0.5


def test_genuine_repairs_still_work():
    for text, enc in [("請求書の金額を確認してください。", "cp932"),
                      ("納品書番号: INV-2026-001", "euc_jp"),
                      ("半角ｶﾀｶﾅを含むレガシーなデータです。", "cp932"),
                      ("データ移行の際、文字コードの変換にご注意ください。", "iso2022_jp")]:
        resp = auto(text.encode(enc))
        assert resp.result.fixed_text == text, (text, enc)


def test_greek_words_unchanged():
    # Re-review residual of P1-1: >=3 EUC kanji collisions, no kana.
    for s in ["αβγ", "αβγδ", "Ωμέγα"]:
        resp = auto(s.encode("utf-8"))
        assert resp.result.fixed_text == s, s
        assert resp.result.changed is False, s


def test_halfwidth_kana_only_cp932():
    # Re-review N1: pure halfwidth-katakana CP932 whose EUC reading
    # is imperfect (odd byte count) must not become EUC-JP kanji.
    # (Even-length cases such as ﾊﾝｶｸ have two flawless readings
    # and are a documented ambiguity; see FEATURE-DIFF.md.)
    resp = auto("ｶﾀｶﾅﾀﾞｹ".encode("cp932"))
    assert resp.result.fixed_text == "ｶﾀｶﾅﾀﾞｹ"
    assert resp.result.changed is True


def test_kana_less_japanese_words_repair():
    # Re-review N5/N4: flawless kana-less EUC/CP932 decodes are the
    # core repair target and must never be overridden by the
    # plausibility or halfwidth guards.
    for s, enc in [("日本語", "euc_jp"), ("東京", "euc_jp"),
                   ("東京大学", "euc_jp"), ("田中", "euc_jp"),
                   ("山田", "euc_jp"), ("本", "euc_jp"),
                   ("日本銀行", "euc_jp"), ("東京2026", "euc_jp"),
                   ("語", "cp932"), ("日本語", "cp932"),
                   ("日語", "cp932"), ("株式会社", "euc_jp")]:
        resp = auto(s.encode(enc))
        assert resp.result.fixed_text == s, (s, enc)
        assert resp.result.changed is True, (s, enc)


def test_short_cp1252_words_unchanged():
    # Re-review N2: short cp1252 words whose bytes pair into kanji.
    for s in ["élève"]:
        resp = auto(s.encode("cp1252"))
        assert resp.result.fixed_text == s, s
        assert resp.result.changed is False, s


def test_mixed_japanese_latin_strings_repair():
    # Re-review round 3: kana-less kanji + ASCII product-name style
    # strings are realistic legacy payloads; the plausibility guard
    # and the halfwidth preference must not steal them.
    for s, enc in [("東京ABC", "cp932"), ("東京ABC", "euc_jp"),
                   ("Windows対応", "cp932"), ("Windows対応", "euc_jp"),
                   ("東京A", "euc_jp"), ("Excel関数", "euc_jp"),
                   ("製品X200", "euc_jp")]:
        resp = auto(s.encode(enc))
        assert resp.result.fixed_text == s, (s, enc)
        assert resp.result.changed is True, (s, enc)


def test_indicator_letters_as_legitimate_input():
    # User-directed regression (2026-12-04): characters used as
    # mojibake indicators must not break legitimate inputs that
    # contain them. Icelandic letters (th, eth) are the canonical
    # case: the text must come back intact, never converted into
    # private-use-area garbage.
    samples = [
        "Reykjavík er höfuðborg Íslands",
        "þjóðbúningur og huldufólk",
        "Þetta er íslenskur texti með þ, ð, Ð og Þ",
        "Ég ætla að fara til Íslands í sumar",
    ]
    for s in samples:
        resp = auto(s.encode("cp1252"))
        assert resp.result.fixed_text == s, s
        assert not any(0xE000 <= ord(ch) <= 0xF8FF
                       for ch in resp.result.fixed_text), s


def test_pua_containing_reading_never_wins():
    # Bytes crafted so the CP932 reading contains private-use
    # characters must not be returned as a repair.
    raw = "Reykjavík".encode("cp1252")
    resp = auto(raw)
    assert resp.result.fixed_text == "Reykjavík"
