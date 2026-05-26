# 属性比較ツール

設計書 `属性比較ツール_基本設計書.docx` に沿って作成した、CSV ベースの属性比較 CLI です。

## 実行

```powershell
python main.py -c compare_config.yaml
```

## 主な構成

- `attribute_comparison_checker/config_loader.py`
  - YAML 設定読込
- `attribute_comparison_checker/idcorr_loader.py`
  - `idcorr.csv` 読込
- `attribute_comparison_checker/standard_compare.py`
  - Document / Cabinet / Folder 比較
- `attribute_comparison_checker/content_compare.py`
  - Content 比較
- `attribute_comparison_checker/vd_structure_compare.py`
  - VD 構造比較
- `attribute_comparison_checker/result_writer.py`
  - result / error / summary / attribute_summary 出力

## 入出力

- 入力例は `input/` 配下にサンプルを配置済みです。
- 出力は `output/` 配下に作成されます。

## 補足

- 現在の実装は標準ライブラリ中心です。
- `requirements.txt` には設計書上の想定依存関係を記載しています。
- DuckDB への本格移行は `csv_loader.py` と比較モジュールの内部処理を差し替える形で進められます。
