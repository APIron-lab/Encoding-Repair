#!/usr/bin/env python3
"""Synthetic mojibake benchmark corpus for the Encoding Repair API (P0).
Standard library only. Emits JSONL: {case_id, path, original, raw_bytes_base64}.
Paths: A-cp932 / A-eucjp / A-iso2022jp (legacy bytes), B-utf8 (identity),
C-ascii (must stay unchanged), D-latin1 (Latin-1 subset texts).
"""
from __future__ import annotations

import base64
import json
import sys
from collections import Counter

ORIGINALS_JA = [
    "請求書の金額を確認してください。",
    "株式会社サンプル商事 御中",
    "納品書番号: INV-2026-001、合計金額は128,000円です。",
    "データ移行の際、文字コードの変換にご注意ください。",
    "顧客マスタを取り込みました。件数は3,452件です。",
    "東京は日本の首都であり、最大の都市である。",
    "高橋さんと斉藤さんが会議に出席します。",
    "①②③の手順に従って、ファイルを保存してください。",
    "カタカナとひらがなと漢字が混在する文章です。",
    "メールアドレスと電話番号は個人情報に該当します。",
    "在庫が不足しています。発注をお願いします。",
    "令和八年十一月二十九日 締切厳守",
    "半角ｶﾀｶﾅを含むレガシーなデータです。",
    "「引用符」と【括弧】を含むテキスト。",
    "パスワードを変更しました。次回ログイン時に入力してください。",
    "売上レポート（月次）を作成しました。",
    "エラーが発生しました。管理者にお問い合わせください。",
    "日本語のテキストを正しく処理することは重要です。",
    "旧システムからの移行データを検証しています。",
    "※注意事項：このファイルはShift_JISで保存されています。",
]

ORIGINALS_LATIN = [
    "Café résumé naïve, déjà vu",
    "Zürich Hauptbahnhof, Gleis 7",
    "Señor López, ¿cómo está usted?",
]

ORIGINALS_ASCII = [
    "Invoice total: 128000 JPY, due 2026-12-15.",
    "user_id,name,email,signup_date",
    "The quick brown fox jumps over the lazy dog.",
]

JA_PATHS = [("A-cp932", "cp932"), ("A-eucjp", "euc_jp"),
            ("A-iso2022jp", "iso2022_jp"), ("B-utf8", "utf-8")]


def make_case(idx, path, original, raw):
    return {
        "case_id": f"{path}-{idx:03d}",
        "path": path,
        "original": original,
        "raw_bytes_base64": base64.b64encode(raw).decode("ascii"),
    }


def build_cases():
    cases = []
    for t in ORIGINALS_JA:
        for path, enc in JA_PATHS:
            try:
                raw = t.encode(enc)
            except UnicodeEncodeError:
                continue  # char outside this encoding's repertoire (e.g. ① in EUC-JP)
            cases.append(make_case(len(cases), path, t, raw))
    for t in ORIGINALS_LATIN:
        cases.append(make_case(len(cases), "D-latin1", t, t.encode("latin1")))
        cases.append(make_case(len(cases), "B-utf8", t, t.encode("utf-8")))
    for t in ORIGINALS_ASCII:
        cases.append(make_case(len(cases), "C-ascii", t, t.encode("ascii")))
    return cases


def main():
    cases = build_cases()
    out = sys.argv[1] if len(sys.argv) > 1 else "corpus.jsonl"
    with open(out, "w", encoding="utf-8") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"wrote {len(cases)} cases to {out}: {dict(Counter(c['path'] for c in cases))}")


if __name__ == "__main__":
    main()
