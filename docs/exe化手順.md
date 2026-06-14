# 属性比較ツール exe化手順

## 1. 目的
本手順は、属性比較ツールを Windows 向け GUI 実行ファイルとして配布するための手順を示す。

対象配布物:
- `AttributeComparisonTool.exe`

配布形態:
- one-folder 形式

## 2. 前提
本章の前提は、配布先ではなく exe を作成するビルド環境に対する要件とする。

- Windows 環境であること
- Python が利用可能であること
- 依存パッケージがインストール済みであること
- PyInstaller がインストール済みであること

必要パッケージ例:
- `duckdb`
- `PyYAML`
- `pyinstaller`

## 3. 使用ファイル
- `tools/release/attribute_comparison_tool_gui.spec`
- `tools/release/build_exe.ps1`
- `tools/release/run_build_gui.py`

## 3.1 GUI の役割
- `gui.py`
  - 属性比較ツール本体の GUI
- `tools/release/run_build_gui.py`
  - ビルド支援専用 GUI

## 4. ビルド手順

### 4.1 依存関係をインストール
```powershell
python -m pip install -r requirements.txt
python -m pip install pyinstaller
```

### 4.2 exe をビルド
```powershell
.\tools\release\build_exe.ps1
```

## 5. 出力先
ビルド後、以下に出力される。

```text
dist\AttributeComparisonTool\
```

主な配布物:
- `AttributeComparisonTool.exe`
- `config\compare_config.yaml`
- `input\`
- `output\`
- `README.md`

## 6. 実行仕様
- 起動ファイル: `AttributeComparisonTool.exe`
- GUI アプリとして起動する
- バージョンは `app/version.py` の `__version__` を使用する
- 設定ファイルは以下の順に探索する
  1. `config\compare_config.local.yaml`
  2. `compare_config.local.yaml`
  3. `config\compare_config.yaml`
  4. `compare_config.yaml`

## 6.1 バージョン管理方針
- 形式は `MAJOR.MINOR.PATCH` とする
- 初期バージョンは `1.0.0` とする
- GUI タイトルと実行ログにバージョンを表示する
- Git tag はビルド後ではなく、コミット完了後に別途作成する

## 7. 配布時の注意
- `config\compare_config.yaml` は同梱する
- `config\compare_config.local.yaml` は同梱しない
- `config\compare_config.local.yaml` は必要に応じて利用者環境で作成する
- `input\` 配下の CSV は配布物には含めない
- `output\` は実行時に使用する
- 配布用の `config\compare_config.yaml` / `README.md` は `build_exe.ps1` が dist 直下へコピーする
- 配布先では `PyInstaller` のインストールは不要

## 8. 現時点の注意事項
- 本リポジトリには PyInstaller を依存として固定していない
- ビルド環境ごとに `pyinstaller` を別途導入する必要がある
- アイコン設定や署名設定は未実装

## 9. 今後の拡張候補
- アイコン付与
- バージョン情報埋込
- CLI 用 exe の追加
- インストーラ化

