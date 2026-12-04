# 現行実装（v1）と開発版（v2）の機能差分

対象：現行 `core/encoding_repair.py`（version 0.2.0）／開発版 `core/encoding_repair_v2.py`（version 2.0.0、SHA256 `555f2fd3d68e54f89a96cc941e811ced1819ab2dbf59f0a939cb6710152c5773`）

## 契約の差分

| 項目 | v1（現行） | v2（開発版） |
|---|---|---|
| 入力 | 文字化けした**文字列**（text）＋利用者が指定する assume_current_encoding / target_encoding | **Base64 のバイト列**（raw_bytes_base64）＋ mode（auto/manual） |
| 符号化の決定 | 利用者が正しい符号化を知っている前提 | auto では候補（utf-8 / cp932 / euc_jp / iso2022_jp 等）をスコアリングして自動判定 |
| 出力 | result{original_text, fixed_text, assume_current_encoding, target_encoding, changed}、meta{version, execution_ms, strategy, status} | result{fixed_text, target_encoding, changed}、meta{version, mode_used, detected_path, confidence, status, execution_ms, input_bytes_length} |
| 失敗時 | 空・空白のみの出力は原文へフォールバック（非破壊） | 候補が成立しない場合は原文相当を返し status で区別。ランダムバイトには尤もらしい出力を返す既知の限界あり（confidence 約 0.75、公開時に明示が必要） |

## ロジックの差分（v2 で追加・変更）

- スコアリング：日本語文字比率から不正バイト比率のペナルティを引く方式に、**半角カナ比率のペナルティ**を追加（UTF-8 のラテン文字を cp932 で誤読すると半角カナが大量に現れる兆候を抑制）
- 制御文字（タブ・改行以外）の比率を bad_ratio として算入
- 候補に **iso2022_jp** を追加（メール由来テキスト用。8ビットバイトを含む入力では strict デコード失敗とペナルティで自然に排除される）
- detected_path（例：`cp932->utf-8`）と confidence を返す

## 振る舞いの差分（コーパス86件での実測、TEST-RESULTS.md）

- v1 は正しい target を与えた場合のみ 86/86、デフォルト設定（target=utf-8）では 26/86
- v2 は auto で 86/86。利用者が符号化を知らなくてもよい点が製品価値の中心
