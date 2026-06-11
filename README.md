# 属性比較ツール

設計書 `属性比較ツール_基本設計書.docx` に沿って作成した、CSV ベースの属性比較 CLI です。

## 実行

```powershell
python main.py -c compare_config.yaml
```

## GUI起動

```powershell
python gui.py
```

- 入出力ファイル / フォルダ選択
- 処理対象の ON / OFF
- ジョブ別の除外属性、複数値属性、属性マッピング編集
- CSVヘッダ候補の読み込み
- 属性マッピングの表形式編集
- 設定保存、実行ログ表示、比較実行

## 主な構成

- `app/config_loader.py`
  - YAML 設定読込
- `app/idcorr_loader.py`
  - `idcorr.csv` 読込
- `app/standard_compare.py`
  - Document / Cabinet / Folder 比較
- `app/content_compare.py`
  - Content 比較
- `app/vd_structure_compare.py`
  - VD 構造比較
- `app/result_writer.py`
  - result / error / summary / attribute_summary 出力

## 入出力

- 入力例は `input/` 配下にサンプルを配置済みです。
- 出力は `output/` 配下に作成されます。

## 補足

- 現在は DuckDB と PyYAML を利用しています。
- `compare_config.yaml` ではジョブごとに `exclude_attributes`、`multi_value_attributes`、`attribute_mappings` を上書きできます。
- Document / Cabinet / Folder は既定値を持ち、設定側の値を追加・上書きする形で反映します。
- 実データを適用する際は、まず CSV ヘッダを確認して設定ファイル側の列定義を確定してください。

## コミットメッセージ規約

- 1行目に変更概要を記載する
- 2行目は空行にする
- 3行目以降に変更内容を箇条書きで記載する

例:

```text
タイプ別設定に対応した設定再設計とGUI改修

- 設定ファイルを新構造へ移行し、標準定義とローカル定義を分離
- タイプ別継承を考慮した比較実行ロジックを追加
- GUIで標準タイプ、親タイプ、カスタムタイプ設定を編集できるように変更
- dump読込と属性一覧操作の挙動を調整
- テストを追加・更新
```

