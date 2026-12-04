# デプロイパッケージの再現性確認

## ビルド方法

`tools/build_lambda_package.py`：

- 依存は版を固定して取得する（pydantic 2.14.4、pydantic_core 2.50.5、annotated-types 0.8.0、typing-extensions 4.16.0、typing-inspection 0.4.5。manylinux2014 x86_64、CPython 3.12、バイナリのみ）
- zip はエントリ名のソート、固定タイムスタンプ（2026-01-01）、固定パーミッションで書き出す

## 確認結果（2026-12-04）

- 2回ビルドしてバイト単位で一致（`cmp` で差分なし）
- パッケージ SHA256：`8a7606c8d6181db159c36656063d3a087398b64f6e5e1983e60ad27622c5484c`（2,778,742 バイト）

## 対応表（検証済みコードと成果物）

| 対象 | SHA256 |
|---|---|
| core/encoding_repair_v2.py | `795546a2ae8d4020e30bc608c6c3ead4afbea017b5ed2eba34028113fb2e3334` |
| core/encoding_repair.py | `8c238616efc5aecaa90d68006f469ad0f1d304777c45393e8a0d944f4a169f1a` |
| lambda_dev/handler.py | `d539ddc7db9d197a2522bffdc5e35adda07fb7f1bd202f14b12d6803e1d9a3e1` |
| デプロイパッケージ | `8a7606c8d6181db159c36656063d3a087398b64f6e5e1983e60ad27622c5484c` |

開発 Lambda へデプロイした際は、発行バージョン番号と dev エイリアスをこの表へ追記して対応付けを完成させる。
