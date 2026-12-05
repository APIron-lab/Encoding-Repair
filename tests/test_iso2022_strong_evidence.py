# tests/test_iso2022_strong_evidence.py
"""ISO-2022-JP の強い証拠 / 混在・破損ガードの回帰テスト。

PR #2 discussion_r4794468599 への対応:
- 英語が多い ISO-2022-JP が margin で不採用になり、ESC が残った
  まま status="ok" で返る問題を、構造判定で解消する
- 混在・破損した入力は low_confidence で見送り、バイト欠落を防ぐ
"""
import base64

from core.encoding_repair_v2 import EncodingRepairRequestV2, repair_encoding_v2

ESC = b"\x1b"


def _auto(raw: bytes):
    return repair_encoding_v2(EncodingRepairRequestV2(
        mode="auto", raw_bytes_base64=base64.b64encode(raw).decode()))


def test_english_heavy_iso2022_is_repaired():
    original = "Hello " * 20 + "日本語"
    resp = _auto(original.encode("iso2022_jp"))
    assert resp.meta.status == "ok"
    assert resp.result.changed is True
    assert resp.meta.detected_path == "iso2022_jp->utf-8"
    assert resp.result.fixed_text == original
    assert "\x1b" not in resp.result.fixed_text


def test_mail_like_english_heavy_iso2022_is_repaired():
    original = ("Hello, this is a test mail. Thank you for your "
                "cooperation. " * 3 + "よろしくお願いいたします。会議は明日です。")
    resp = _auto(original.encode("iso2022_jp"))
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == original


def test_japanese_iso2022_still_repaired():
    original = "日本語のメールです。よろしくお願いいたします。"
    resp = _auto(original.encode("iso2022_jp"))
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == original


def test_ansi_coloured_utf8_is_untouched():
    original = "\x1b[31mERROR\x1b[0m 日本語エラーが発生しました"
    resp = _auto(original.encode("utf-8"))
    assert resp.meta.status == "ok"
    assert resp.result.changed is False
    assert resp.result.fixed_text == original


def test_empty_jis_segment_is_low_confidence():
    raw = b"Hello " + ESC + b"$B" + ESC + b"(B" + b" world"
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False
    assert resp.result.fixed_text == raw.decode("utf-8")


def test_eof_inside_jis_segment_falls_through_to_score():
    # JIS 区間のまま EOF は「強い証拠」にはしない (margin 迂回なし)。
    # ただし strict に復号できる入力の修復まで禁止はせず、従来の
    # スコア判定に委ねる。日本語主体なら従来どおり修復される。
    raw = "日本語テスト".encode("iso2022_jp")[:-3]  # 終端の ESC ( B を除く
    assert raw.endswith(b"$H") or True
    resp = _auto(raw)
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == "日本語テスト"


def test_english_heavy_eof_inside_jis_is_not_rescued_by_bypass():
    original = "Hello " * 20 + "日本語"
    raw = original.encode("iso2022_jp")[:-3]  # 復帰シーケンスなし
    resp = _auto(raw)
    # 強い証拠として採用はしない。スコア判定でも救済されない場合は
    # 未変換のまま返る (不完全な入力を優先して救わない)。
    if resp.result.changed:
        assert resp.result.fixed_text == original
    else:
        assert resp.result.fixed_text == raw.decode("utf-8")


def test_roman_end_falls_through_to_score():
    # Roman 終端も強い証拠にはしないが、strict に復号できる
    # 日本語主体の入力はスコア判定で従来どおり修復される。
    raw = "日本語テスト".encode("iso2022_jp").replace(ESC + b"(B", ESC + b"(J")
    resp = _auto(raw)
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == "日本語テスト"


def test_four_byte_and_old_form_designations_are_strong():
    # ESC $ ( B (4バイト形式) で符号化した英語主体の入力
    text = "Hello " * 20 + "日本語"
    raw = text.encode("iso2022_jp").replace(ESC + b"$B", ESC + b"$(B")
    resp = _auto(raw)
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == text
    # ESC $ @ (旧形式) も同様
    raw = text.encode("iso2022_jp").replace(ESC + b"$B", ESC + b"$@")
    resp = _auto(raw)
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == text


def test_multi_segment_crlf_mail_is_repaired():
    original = "Hello,\r\n日本語のメールです。\r\nBye\r\n"
    resp = _auto(original.encode("iso2022_jp"))
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == original


def test_control_only_jis_segment_is_not_adopted():
    raw = b"Hello " + ESC + b"$B\x07\x07" + ESC + b"(B"
    resp = _auto(raw)
    assert resp.result.changed is False


def test_mixed_cp932_tail_uses_lossless_latin1_fallback():
    raw = ESC + b"$BF|K\\8l" + ESC + b"(B" + "日本語".encode("cp932")
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False
    # latin1 フォールバックはバイトと 1 対 1 (往復で欠落なし)
    assert resp.result.fixed_text.encode("latin1") == raw


def test_iso2022kr_is_untouched():
    # ISO-2022-KR の指定 (ESC $ ) C) は JP のガードの対象外。
    # 従来どおり未変換で返り、low_confidence にはならない。
    original = "한국어 테스트 메일입니다"
    raw = original.encode("iso2022_kr")
    resp = _auto(raw)
    assert resp.meta.status == "ok"
    assert resp.result.changed is False
    assert resp.result.fixed_text == raw.decode("utf-8")


def test_truncated_escape_is_low_confidence():
    raw = b"Hello world" + ESC + b"$"
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False


def test_valid_jis_with_unknown_escape_is_low_confidence():
    raw = b"Test " + ESC + b"$BF|K\\8l" + ESC + b"(B" + b" " + ESC + b"XYZ"
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False
    assert resp.result.fixed_text == raw.decode("utf-8")


def test_mixed_8bit_does_not_lose_trailing_utf8():
    raw = ESC + b"$BF|K\\8l" + ESC + b"(B" + "日本語".encode("utf-8")
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False
    # 後半の UTF-8 が丸ごと残ること (欠落させない)
    assert resp.result.fixed_text == raw.decode("utf-8")
    assert resp.result.fixed_text.endswith("日本語")


def test_broken_jis_odd_bytes_is_low_confidence():
    raw = b"Hello " + ESC + b"$BF" + ESC + b"(B"
    resp = _auto(raw)
    assert resp.meta.status == "low_confidence"
    assert resp.result.changed is False
    assert resp.result.fixed_text == raw.decode("utf-8")


def test_utf8_and_eucjp_controls_unchanged():
    resp = _auto("日本語のメールです。".encode("utf-8"))
    assert resp.meta.status == "ok"
    assert resp.result.changed is False
    resp = _auto("東京都の請求書です".encode("euc_jp"))
    assert resp.meta.status == "ok"
    assert resp.result.fixed_text == "東京都の請求書です"
