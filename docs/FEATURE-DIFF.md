# 現行実装（v1）と開発版（v2）の機能差分

対象：現行 `core/encoding_repair.py`（version 0.2.0）／開発版 `core/encoding_repair_v2.py`（version 2.0.0、SHA256 `795546a2ae8d4020e30bc608c6c3ead4afbea017b5ed2eba34028113fb2e3334`）

## 契約の差分

| 項目 | v1（現行） | v2（開発版） |
|---|---|---|
| 入力 | 文字化けした**文字列**（text）＋利用者が指定する assume_current_encoding / target_encoding | **Base64 のバイト列**（raw_bytes_base64）＋ mode（auto/manual） |
| 符号化の決定 | 利用者が正しい符号化を知っている前提 | auto では候補（utf-8 / cp932 / euc_jp / iso2022_jp / cp1252）をスコアリングして自動判定 |
| 出力 | result{original_text, fixed_text, assume_current_encoding, target_encoding, changed}、meta{version, execution_ms, strategy, status} | result{fixed_text, target_encoding, changed}、meta{version, mode_used, detected_path, confidence, status, execution_ms, input_bytes_length} |
| 失敗時 | 空・空白のみの出力は原文へフォールバック（非破壊） | 候補が成立しない場合は原文相当を返し status で区別。根拠が薄い入力は status `low_confidence` で変更なしとして返す。候補が僅差で競合する場合は status `ambiguous` で信頼度を抑える。日本語らしく見えるバイト列を化けたまま返す残存の限界は公開時に明示が必要 |

## ロジックの差分（v2 で追加・変更）

- スコアリング：日本語文字比率から不正バイト比率のペナルティを引く方式に、**半角カナ比率のペナルティ**を追加（UTF-8 のラテン文字を cp932 で誤読すると半角カナが大量に現れる兆候を抑制）
- 制御文字（タブ・改行以外）の比率を bad_ratio として算入
- 候補に **iso2022_jp** を追加（メール由来テキスト用。8ビットバイトを含む入力では strict デコード失敗とペナルティで自然に排除される）
- detected_path（例：`cp932->utf-8`）と confidence を返す

## 振る舞いの差分（コーパス86件での実測、TEST-RESULTS.md）

- v1 は正しい target を与えた場合のみ 86/86、デフォルト設定（target=utf-8）では 26/86
- v2 は auto で 86/86。利用者が符号化を知らなくてもよい点が製品価値の中心

## レビュー修正（PR #2、2026-12-04）

- 正常な UTF-8 の短いラテン文字文字列が EUC-JP の漢字へ誤変換される欠陥を修正（クリーンな UTF-8 の上書きには日本語の証拠3文字以上を必須化、少量の証拠では信頼度を抑制）
- ランダムバイト列が常に「修復成功」になる問題を修正（勝者の健全性チェックと証拠の下限を導入し、`low_confidence` を返す）
- 候補の latin1 を cp1252 へ置き換え（0x80–0x9F を C1 制御文字ではなく約物として読む）
- 入力上限を生バイト 1MiB 相当に設定（Base64 で 1,398,104 文字）。実行時間は入力サイズに対して線形（1MiB で約 0.75 秒）であることを実測
- manual モードの未知の符号化名は `invalid_encoding_name`、デコード失敗は `decode_error` を返し、changed は実際の変化で判定する

## 既知の曖昧性（第3ラウンド、2026-12-04）

偶数バイトの半角カナ列（例：ﾊﾝｶｸ）には CP932 の半角カナ読みと EUC-JP の漢字読みの双方が誤りなく成立し、バイト列だけでは判別できない。この場合は EUC-JP の読みを返し、誤りのない EUC デコードを半角カナ優先で上書きしない（過去に完全な EUC テキストを壊したための判断）。奇数バイトで EUC 読みが不完全になる場合は CP932 の半角カナ読みを優先する。
単一文字の入力では、バイト列が UTF-8 とレガシー符号化の双方で誤りなく読める場合に判別できない（例：EUC の「年」は UTF-8 の「ǯ」と同じバイト列）。この場合は UTF-8 の読みを正とし、レガシー側へは変換しない。
