# 属性比較ツール

Documentum 抽出 CSV を比較し、移行元 / 移行先の一致状況、差異、欠落、警告を出力するツールです。

CLI と GUI の両方を持ち、比較設定、SQL 出力、結果確認までを同じ設定体系で扱います。

## 実行

```powershell
python main.py -c config\compare_config.local.yaml
```

## GUI起動

```powershell
python gui.py
```

## 主な機能

- ジョブ単位の比較実行
- 標準タイプ / カスタムタイプ / 親タイプを持つ属性設定
- 比較対象外属性、比較対象外説明、マッピング、移行先追加属性の管理
- Documentum Dump からの属性候補読込
- source / target SQL 出力
- result / error / warning / summary の CSV 出力
- 設定変更の autosave
- 画面サイズの表示と復元

## 対象ジョブ

- cabinet
- folder
- document
- content
- d2snapshot
- snapshot
- vd_structure
- snapshot_structure

`cabinet / folder / document` は複数 type を持つ job です。

## 設定ファイル

- `config/compare_config.yaml`
  - 製品標準
  - 標準タイプ名
  - 標準属性
  - 標準の比較対象外
  - 標準のマッピング
- `config/compare_config.local.yaml`
  - 実行環境依存設定
  - パス
  - カスタムタイプ
  - 親タイプ
  - job override
  - 画面サイズ

## 現在の主要仕様

- `document / cabinet / folder`
  - `標準` とカスタムタイプを持つ
  - カスタムタイプは親タイプを 1 つだけ持てる
- `content / d2snapshot / snapshot / vd_structure / snapshot_structure`
  - 単一 type 前提
- SQL 出力ファイル名
  - `<プレフィックス>_<source|target>_<タイプ名>.sql`
  - 複数 type job の `タイプ名`
    - 標準タイプ: `standard_type_name`
    - カスタムタイプ: `type_overrides` の key
    - 親タイプ: 親指定された type 名をそのまま使う
  - 単一 type job の `タイプ名`
    - `global.standard_definitions.<job>.sql_object_name`
- `result.csv`
  - 非マッピング属性: `sre_<属性名>` / `tgt_<属性名>`
  - マッピング属性: `sre_<マッピング名>_<移行元属性名>` / `tgt_<マッピング名>_<移行先属性名>`
  - 列順は `sre_A, tgt_A, sre_B, tgt_B`
- `ref_` 列
  - 比較対象外だが確認用に result.csv へ出す参照列
- GUI の設定変更
  - 通常操作は autosave で即時保存される
  - `設定保存` は明示保存用として残す
- 画面サイズ
  - 画面下に `現在サイズ: 幅 x 高さ` を表示
  - `compare_config.local.yaml` に保存し、次回起動時に復元

## Jobごとの idcorr の見方

- `snapshot`
  - Revision idcorr で同一文書参照を確認
  - `dm_assembly` に存在するレコードのみ比較対象
- `vd_structure`
  - `component_id` は Revision idcorr で同一文書参照を確認
  - `parent_id` は idcorr 変換比較の対象外
- `snapshot_structure`
  - `component_id` と `parent_id` は Revision idcorr で同一文書参照を確認

## 主な構成

- `app/config_loader.py`
  - base/local 設定読込とマージ
- `app/gui.py`
  - GUI 設定編集
- `app/cli.py`
  - 実行制御
- `app/standard_compare.py`
  - cabinet / folder / document / d2snapshot / snapshot 比較
- `app/content_compare.py`
  - content 比較
- `app/vd_structure_compare.py`
  - VD 構造比較
- `app/snapshot_structure_compare.py`
  - snapshot 構造比較
- `app/sql_export.py`
  - SQL 出力
- `app/result_writer.py`
  - 結果出力

## 入出力

- 入力例は `input/` 配下
- SQL 出力は設定値から生成する
- 出力は `output/` 配下

詳細仕様は [docs/仕様書.md](/abs/path/C:/Users/YusukeOikawa/PycharmProjects/attribute_comparison_checker/docs/仕様書.md) を参照してください。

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

