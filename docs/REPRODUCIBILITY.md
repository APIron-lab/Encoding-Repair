# デプロイパッケージの再現性確認

## ビルド方法

`tools/build_lambda_package.py`：

- 依存は版を固定して取得する（pydantic 2.14.4、pydantic_core 2.50.5、annotated-types 0.8.0、typing-extensions 4.16.0、typing-inspection 0.4.5。manylinux2014 x86_64、CPython 3.12、バイナリのみ）
- zip はエントリ名のソート、固定タイムスタンプ（2026-01-01）、固定パーミッションで書き出す

## 確認結果（2026-12-04）

- 2回ビルドしてバイト単位で一致（`cmp` で差分なし）
- パッケージ SHA256：`37ca1859d99ef5f5c09ce09b3814ff1ed3aa4d2b77e42dec25eb087b03`（2,774,642 バイト）

## 対応表（検証済みコードと成果物）

| 対象 | SHA256 |
|---|---|
| core/encoding_repair_v2.py | `555f2fd3d68e54f89a96cc941e811ced1819ab2dbf59f0a939cb6710152c5773` |
| core/encoding_repair.py | `8c238616efc5aecaa90d68006f469ad0f1d304777c45393e8a0d944f4a169f1a` |
| lambda_dev/handler.py | `e9fe738415857963aed1f161da679fee4a13659fc45ce88318460be74bb5f415` |
| デプロイパッケージ | `37ca1859d99ef5f5c09ce09b3814ff1fe8bf1ed3aa4d2b77e42dec25eb087b03` |

開発 Lambda へデプロイした際は、発行バージョン番号と dev エイリアスをこの表へ追記して対応付けを完成させる。
