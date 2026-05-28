from __future__ import annotations

import csv
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import yaml

from attribute_comparison_checker.cli import run_with_config


JOB_NAMES = ["document", "content", "vd_structure", "cabinet", "folder"]


class ComparisonToolApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("属性比較ツール")
        self.root.geometry("1220x820")
        self.config_path = Path("compare_config.yaml").resolve()
        self.config_data: dict = {}
        self.path_vars: dict[str, tk.StringVar] = {}
        self.job_enabled_vars: dict[str, tk.BooleanVar] = {}
        self.job_exclude_widgets: dict[str, tk.Text] = {}
        self.job_multi_standard_widgets: dict[str, tk.Text] = {}
        self.job_multi_custom_widgets: dict[str, tk.Text] = {}
        self.job_mapping_views: dict[str, ttk.Treeview] = {}
        self.job_mapping_models: dict[str, list[dict[str, str]]] = {}
        self.header_preview_widgets: dict[str, tk.Text] = {}
        self.display_mode_var = tk.StringVar(value="diff_only")
        self.status_var = tk.StringVar(value="準備完了")
        self.mapping_dialog_vars: dict[str, tk.StringVar] = {}
        self.log_widget: tk.Text | None = None
        self.run_button: ttk.Button | None = None
        self._build_ui()
        self.load_config(self.config_path)

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        notebook = ttk.Notebook(self.root)
        notebook.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        paths_frame = ttk.Frame(notebook, padding=12)
        jobs_frame = ttk.Frame(notebook, padding=12)
        settings_frame = ttk.Frame(notebook, padding=12)
        log_frame = ttk.Frame(notebook, padding=12)
        notebook.add(paths_frame, text="入出力")
        notebook.add(jobs_frame, text="処理選択")
        notebook.add(settings_frame, text="設定")
        notebook.add(log_frame, text="実行ログ")

        self._build_paths_tab(paths_frame)
        self._build_jobs_tab(jobs_frame)
        self._build_settings_tab(settings_frame)
        self._build_log_tab(log_frame)

        footer = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        footer.grid(row=1, column=0, sticky="ew")
        footer.columnconfigure(1, weight=1)
        ttk.Button(footer, text="設定読込", command=self.load_config_dialog).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(footer, text="設定保存", command=self.save_config_dialog).grid(row=0, column=1, sticky="w")
        ttk.Button(footer, text="ヘッダ再読込", command=self.refresh_header_previews).grid(row=0, column=2, padx=(8, 0), sticky="w")
        ttk.Label(footer, textvariable=self.status_var).grid(row=0, column=3, sticky="e")
        self.run_button = ttk.Button(footer, text="実行", command=self.run_comparison)
        self.run_button.grid(row=0, column=4, padx=(8, 0))

    def _build_paths_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(1, weight=1)
        rows = [
            ("idcorr.csv", "idcorr", "file"),
            ("Document source", "document", "source_dir"),
            ("Document target", "document", "target_dir"),
            ("Content source", "content", "source"),
            ("Content target", "content", "target"),
            ("VD source", "vd_structure", "source"),
            ("VD target", "vd_structure", "target"),
            ("Cabinet source", "cabinet", "source"),
            ("Cabinet target", "cabinet", "target"),
            ("Folder source", "folder", "source"),
            ("Folder target", "folder", "target"),
            ("出力先", "output", "base_dir"),
        ]
        for row_index, (label, section, key) in enumerate(rows):
            ttk.Label(frame, text=label).grid(row=row_index, column=0, sticky="w", pady=4)
            var = tk.StringVar()
            self.path_vars[f"{section}.{key}"] = var
            ttk.Entry(frame, textvariable=var).grid(row=row_index, column=1, sticky="ew", padx=8)
            is_dir = key.endswith("_dir") or key == "base_dir"
            ttk.Button(frame, text="参照", command=lambda v=var, directory=is_dir: self._choose_path(v, directory)).grid(row=row_index, column=2, sticky="ew")

    def _build_jobs_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text="実行対象").grid(row=0, column=0, sticky="w")
        for index, job_name in enumerate(JOB_NAMES, start=1):
            var = tk.BooleanVar(value=True)
            self.job_enabled_vars[job_name] = var
            ttk.Checkbutton(frame, text=job_name, variable=var).grid(row=index, column=0, sticky="w", pady=4)

    def _build_settings_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        common = ttk.Frame(frame)
        common.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(common, text="display_mode").grid(row=0, column=0, sticky="w")
        ttk.Combobox(common, textvariable=self.display_mode_var, values=["diff_only", "all"], state="readonly", width=20).grid(row=0, column=1, sticky="w", padx=8)

        notebook = ttk.Notebook(frame)
        notebook.grid(row=1, column=0, sticky="nsew")
        for job_name in JOB_NAMES:
            job_frame = ttk.Frame(notebook, padding=8)
            notebook.add(job_frame, text=job_name)
            self._build_job_settings(job_frame, job_name)

    def _build_job_settings(self, frame: ttk.Frame, job_name: str) -> None:
        frame.columnconfigure(0, weight=3)
        frame.columnconfigure(1, weight=2)
        frame.rowconfigure(1, weight=1)
        frame.rowconfigure(3, weight=1)
        frame.rowconfigure(5, weight=1)
        frame.rowconfigure(7, weight=2)

        ttk.Label(frame, text="exclude_attributes (1行1項目)").grid(row=0, column=0, sticky="w")
        exclude_text = tk.Text(frame, height=6)
        exclude_text.grid(row=1, column=0, sticky="nsew", pady=(0, 8), padx=(0, 8))
        self.job_exclude_widgets[job_name] = exclude_text

        ttk.Label(frame, text="source/target ヘッダ候補").grid(row=0, column=1, sticky="w")
        header_preview = tk.Text(frame, height=6, state="disabled")
        header_preview.grid(row=1, column=1, sticky="nsew", pady=(0, 8))
        self.header_preview_widgets[job_name] = header_preview

        ttk.Label(frame, text="multi_value_attributes 標準属性 (1行1項目)").grid(row=2, column=0, sticky="w")
        multi_standard_text = tk.Text(frame, height=5)
        multi_standard_text.grid(row=3, column=0, sticky="nsew", pady=(0, 8), padx=(0, 8))
        self.job_multi_standard_widgets[job_name] = multi_standard_text

        ttk.Label(frame, text="multi_value_attributes カスタム属性 (1行1項目)").grid(row=4, column=0, sticky="w")
        multi_custom_text = tk.Text(frame, height=5)
        multi_custom_text.grid(row=5, column=0, sticky="nsew", pady=(0, 8), padx=(0, 8))
        self.job_multi_custom_widgets[job_name] = multi_custom_text

        mapping_tools = ttk.Frame(frame)
        mapping_tools.grid(row=6, column=0, columnspan=2, sticky="ew")
        ttk.Label(mapping_tools, text="attribute_mappings").grid(row=0, column=0, sticky="w")
        if job_name == "document":
            ttk.Button(mapping_tools, text="legacy既定値", command=self._load_document_default_mappings).grid(row=0, column=1, padx=(8, 4))
            button_offset = 1
        else:
            button_offset = 0
        ttk.Button(mapping_tools, text="追加", command=lambda job=job_name: self._open_mapping_dialog(job)).grid(row=0, column=1 + button_offset, padx=(8, 4))
        ttk.Button(mapping_tools, text="編集", command=lambda job=job_name: self._edit_selected_mapping(job)).grid(row=0, column=2 + button_offset, padx=4)
        ttk.Button(mapping_tools, text="削除", command=lambda job=job_name: self._remove_selected_mapping(job)).grid(row=0, column=3 + button_offset, padx=4)

        tree = ttk.Treeview(frame, columns=("name", "source", "target", "target_candidates"), show="headings", height=8)
        tree.heading("name", text="name")
        tree.heading("source", text="source")
        tree.heading("target", text="target")
        tree.heading("target_candidates", text="target_candidates")
        tree.column("name", width=180, anchor="w")
        tree.column("source", width=260, anchor="w")
        tree.column("target", width=260, anchor="w")
        tree.column("target_candidates", width=320, anchor="w")
        tree.grid(row=7, column=0, columnspan=2, sticky="nsew")
        self.job_mapping_views[job_name] = tree
        self.job_mapping_models[job_name] = []

    def _build_log_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.log_widget = tk.Text(frame, state="disabled")
        self.log_widget.grid(row=0, column=0, sticky="nsew")
        button_frame = ttk.Frame(frame)
        button_frame.grid(row=1, column=0, sticky="e", pady=(8, 0))
        ttk.Button(button_frame, text="ログクリア", command=self.clear_log).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_frame, text="出力フォルダを開く", command=self.open_output_dir).grid(row=0, column=1)

    def load_config_dialog(self) -> None:
        selected = filedialog.askopenfilename(filetypes=[("YAML", "*.yaml *.yml")], initialdir=str(self.config_path.parent))
        if selected:
            self.load_config(Path(selected))

    def save_config_dialog(self) -> None:
        selected = filedialog.asksaveasfilename(defaultextension=".yaml", filetypes=[("YAML", "*.yaml *.yml")], initialfile=self.config_path.name, initialdir=str(self.config_path.parent))
        if selected:
            self.save_config(Path(selected))

    def load_config(self, path: Path) -> None:
        self.config_path = path.resolve()
        self._clear_form()
        self.config_data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        self._apply_config_to_form()
        self.refresh_header_previews()
        self.status_var.set(f"設定読込: {self.config_path}")

    def save_config(self, path: Path | None = None) -> None:
        self._apply_form_to_config()
        target = (path or self.config_path).resolve()
        target.write_text(yaml.safe_dump(self.config_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.config_path = target
        self.status_var.set(f"設定保存: {self.config_path}")

    def refresh_header_previews(self) -> None:
        self._apply_form_to_config()
        jobs_by_name = {job["name"]: job for job in self.config_data.get("comparison_jobs", [])}
        for job_name in JOB_NAMES:
            source_headers = self._load_headers_for_job(jobs_by_name.get(job_name, {}), True)
            target_headers = self._load_headers_for_job(jobs_by_name.get(job_name, {}), False)
            lines = [
                "source:",
                ", ".join(source_headers[:40]) if source_headers else "(未取得)",
                "",
                "target:",
                ", ".join(target_headers[:40]) if target_headers else "(未取得)",
            ]
            widget = self.header_preview_widgets[job_name]
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", "\n".join(lines))
            widget.configure(state="disabled")
        self.status_var.set("ヘッダ候補を更新")

    def _load_headers_for_job(self, job: dict, is_source: bool) -> list[str]:
        path_value = ""
        if job.get("type") == "document":
            path_value = job.get("source_dir" if is_source else "target_dir", "")
            if not path_value:
                return []
            directory = Path(path_value)
            if not directory.is_absolute():
                directory = (self.config_path.parent / directory).resolve()
            if not directory.exists():
                return []
            csv_files = sorted(directory.glob("*.csv"))
            if not csv_files:
                return []
            return self._read_csv_headers(csv_files[0])
        path_value = job.get("source" if is_source else "target", "")
        if not path_value:
            return []
        file_path = Path(path_value)
        if not file_path.is_absolute():
            file_path = (self.config_path.parent / file_path).resolve()
        if not file_path.exists():
            return []
        return self._read_csv_headers(file_path)

    @staticmethod
    def _read_csv_headers(path: Path) -> list[str]:
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.reader(handle)
                return next(reader, [])
        except Exception:
            return []

    def _apply_config_to_form(self) -> None:
        self.path_vars["idcorr.file"].set(self._get_nested(["idcorr", "file"], ""))
        self.path_vars["output.base_dir"].set(self._get_nested(["output", "base_dir"], ""))
        self.display_mode_var.set(self._get_nested(["output", "display_mode"], "diff_only"))
        jobs_by_name = {job["name"]: job for job in self.config_data.get("comparison_jobs", [])}
        for key, var in self.path_vars.items():
            section, field = key.split(".", 1)
            if section in {"idcorr", "output"}:
                continue
            var.set(jobs_by_name.get(section, {}).get(field, ""))
        for job_name, var in self.job_enabled_vars.items():
            job = jobs_by_name.get(job_name, {})
            effective_job = self._effective_job_settings(job_name, job)
            var.set(bool(job.get("enabled", True)))
            self._set_text_lines(self.job_exclude_widgets[job_name], effective_job.get("exclude_attributes", []))
            standard_attrs, custom_attrs = self._get_multi_value_sections(effective_job.get("multi_value_attributes", {}))
            self._set_text_lines(self.job_multi_standard_widgets[job_name], standard_attrs)
            self._set_text_lines(self.job_multi_custom_widgets[job_name], custom_attrs)
            self.job_mapping_models[job_name] = list(effective_job.get("attribute_mappings", []))
            self._refresh_mapping_view(job_name)

    def _apply_form_to_config(self) -> None:
        self.config_data.setdefault("idcorr", {})["file"] = self.path_vars["idcorr.file"].get().strip()
        self.config_data.setdefault("output", {})["base_dir"] = self.path_vars["output.base_dir"].get().strip()
        self.config_data.setdefault("output", {})["display_mode"] = self.display_mode_var.get().strip()
        jobs = self.config_data.setdefault("comparison_jobs", [])
        jobs_by_name = {job["name"]: job for job in jobs}
        for job_name, enabled_var in self.job_enabled_vars.items():
            job = jobs_by_name.setdefault(job_name, {"name": job_name, "type": job_name})
            if job_name == "vd_structure":
                job["type"] = "vd_structure"
            job["enabled"] = bool(enabled_var.get())
            for field in ("source", "target", "source_dir", "target_dir"):
                value = self.path_vars.get(f"{job_name}.{field}")
                if value is None:
                    continue
                raw = value.get().strip()
                if raw:
                    job[field] = raw
                elif field in job:
                    del job[field]
            job_defaults = self._job_defaults(job_name)
            job["exclude_attributes"] = self._diff_lines(self._get_text_lines(self.job_exclude_widgets[job_name]), job_defaults.get("exclude_attributes", []))
            default_standard, default_custom = self._get_multi_value_sections(job_defaults.get("multi_value_attributes", {}))
            current_standard = self._get_text_lines(self.job_multi_standard_widgets[job_name])
            current_custom = self._get_text_lines(self.job_multi_custom_widgets[job_name])
            job["multi_value_attributes"] = {
                "standard": self._diff_lines(current_standard, default_standard),
                "custom": self._diff_lines(current_custom, default_custom),
            }
            job["attribute_mappings"] = self._diff_mappings(self.job_mapping_models[job_name], job_defaults.get("attribute_mappings", []))
        self.config_data["comparison_jobs"] = [jobs_by_name[name] for name in JOB_NAMES if name in jobs_by_name]

    def run_comparison(self) -> None:
        self.save_config(self.config_path)
        self.status_var.set("実行中")
        if self.run_button is not None:
            self.run_button.configure(state="disabled")
        self._append_log(f"実行開始: {self.config_path}")
        thread = threading.Thread(target=self._run_worker, daemon=True)
        thread.start()

    def _run_worker(self) -> None:
        try:
            run_with_config(self.config_path, logger=self._threadsafe_log)
            self.root.after(0, lambda: self.status_var.set("完了"))
        except Exception as exc:  # noqa: BLE001
            self.root.after(0, lambda: messagebox.showerror("実行エラー", str(exc)))
            self.root.after(0, lambda: self.status_var.set("エラー"))
        finally:
            self.root.after(0, self._finish_run)

    def _finish_run(self) -> None:
        if self.run_button is not None:
            self.run_button.configure(state="normal")

    def open_output_dir(self) -> None:
        output_dir = self.path_vars["output.base_dir"].get().strip()
        if not output_dir:
            messagebox.showinfo("確認", "出力先が未設定です。")
            return
        subprocess.run(["explorer", str(Path(output_dir).resolve())], check=False)

    def _choose_path(self, var: tk.StringVar, directory: bool) -> None:
        if directory:
            selected = filedialog.askdirectory()
        else:
            selected = filedialog.askopenfilename()
        if selected:
            var.set(selected)
            self.refresh_header_previews()

    def _open_mapping_dialog(self, job_name: str, index: int | None = None) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{job_name} attribute_mappings")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        source_headers = self._load_headers_for_job(self._current_job_config(job_name), True)
        target_headers = self._load_headers_for_job(self._current_job_config(job_name), False)
        current = self.job_mapping_models[job_name][index] if index is not None else {"name": "", "source": "", "target": "", "target_candidates": []}
        name_var = tk.StringVar(value=current.get("name", ""))
        source_var = tk.StringVar(value=current.get("source", ""))
        target_var = tk.StringVar(value=current.get("target", ""))
        target_candidates_var = tk.StringVar(value="|".join(current.get("target_candidates", [])))
        ttk.Label(dialog, text="name").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(dialog, textvariable=name_var).grid(row=0, column=1, sticky="ew", padx=8, pady=8)
        ttk.Label(dialog, text="source").grid(row=1, column=0, sticky="w", padx=8, pady=8)
        ttk.Combobox(dialog, textvariable=source_var, values=source_headers, width=50).grid(row=1, column=1, sticky="ew", padx=8, pady=8)
        ttk.Label(dialog, text="target").grid(row=2, column=0, sticky="w", padx=8, pady=8)
        ttk.Combobox(dialog, textvariable=target_var, values=target_headers, width=50).grid(row=2, column=1, sticky="ew", padx=8, pady=8)
        ttk.Label(dialog, text="target_candidates").grid(row=3, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(dialog, textvariable=target_candidates_var).grid(row=3, column=1, sticky="ew", padx=8, pady=8)
        ttk.Label(dialog, text="候補は | 区切り").grid(row=4, column=1, sticky="w", padx=8)

        def save_mapping() -> None:
            item = {"name": name_var.get().strip(), "source": source_var.get().strip()}
            target = target_var.get().strip()
            target_candidates = [value.strip() for value in target_candidates_var.get().split("|") if value.strip()]
            if target:
                item["target"] = target
            if target_candidates:
                item["target_candidates"] = target_candidates
            if not item["name"] or not item["source"] or (not item.get("target") and not item.get("target_candidates")):
                messagebox.showinfo("確認", "name, source と target または target_candidates を入力してください。")
                return
            if index is None:
                self.job_mapping_models[job_name].append(item)
            else:
                self.job_mapping_models[job_name][index] = item
            self._refresh_mapping_view(job_name)
            dialog.destroy()

        button_frame = ttk.Frame(dialog)
        button_frame.grid(row=5, column=0, columnspan=2, sticky="e", padx=8, pady=8)
        ttk.Button(button_frame, text="保存", command=save_mapping).grid(row=0, column=0, padx=4)
        ttk.Button(button_frame, text="閉じる", command=dialog.destroy).grid(row=0, column=1, padx=4)

    def _edit_selected_mapping(self, job_name: str) -> None:
        index = self._selected_mapping_index(job_name)
        if index is None:
            messagebox.showinfo("確認", "編集する行を選択してください。")
            return
        self._open_mapping_dialog(job_name, index=index)

    def _remove_selected_mapping(self, job_name: str) -> None:
        index = self._selected_mapping_index(job_name)
        if index is None:
            messagebox.showinfo("確認", "削除する行を選択してください。")
            return
        del self.job_mapping_models[job_name][index]
        self._refresh_mapping_view(job_name)

    def _selected_mapping_index(self, job_name: str) -> int | None:
        selection = self.job_mapping_views[job_name].selection()
        if not selection:
            return None
        return int(selection[0])

    def _refresh_mapping_view(self, job_name: str) -> None:
        tree = self.job_mapping_views[job_name]
        tree.delete(*tree.get_children())
        for index, item in enumerate(self.job_mapping_models[job_name]):
            tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    item.get("name", ""),
                    item.get("source", ""),
                    item.get("target", ""),
                    "|".join(item.get("target_candidates", [])),
                ),
            )

    def _load_document_default_mappings(self) -> None:
        from attribute_comparison_checker.cli import DEFAULT_DOCUMENT_MAPPINGS

        self.job_mapping_models["document"] = [dict(item) for item in DEFAULT_DOCUMENT_MAPPINGS]
        self._refresh_mapping_view("document")
        self.status_var.set("Document legacy既定マッピングを読込")

    def _job_defaults(self, job_name: str) -> dict:
        return (((self.config_data.get("global") or {}).get("defaults") or {}).get(job_name) or {})

    def _effective_job_settings(self, job_name: str, job: dict) -> dict:
        defaults = self._job_defaults(job_name)
        merged = dict(job)
        merged["exclude_attributes"] = self._merge_lines(defaults.get("exclude_attributes", []), job.get("exclude_attributes", []))
        default_standard, default_custom = self._get_multi_value_sections(defaults.get("multi_value_attributes", {}))
        job_standard, job_custom = self._get_multi_value_sections(job.get("multi_value_attributes", {}))
        merged["multi_value_attributes"] = {
            "standard": self._merge_lines(default_standard, job_standard),
            "custom": self._merge_lines(default_custom, job_custom),
        }
        merged["attribute_mappings"] = self._merge_mappings(defaults.get("attribute_mappings", []), job.get("attribute_mappings", []))
        return merged

    @staticmethod
    def _merge_lines(defaults: list[str], values: list[str]) -> list[str]:
        return list(dict.fromkeys([*(defaults or []), *(values or [])]))

    @staticmethod
    def _get_multi_value_sections(values) -> tuple[list[str], list[str]]:
        if isinstance(values, dict):
            return list(values.get("standard", []) or []), list(values.get("custom", []) or [])
        return list(values or []), []

    @staticmethod
    def _diff_lines(values: list[str], defaults: list[str]) -> list[str]:
        default_set = set(defaults or [])
        return [value for value in values if value not in default_set]

    @staticmethod
    def _mapping_identity(item: dict) -> str:
        return item.get("source") or item.get("name") or item.get("logical_name") or item.get("target") or ""

    def _merge_mappings(self, defaults: list[dict], values: list[dict]) -> list[dict]:
        merged = [dict(item) for item in defaults or []]
        for item in values or []:
            name = self._mapping_identity(item)
            if name:
                merged = [existing for existing in merged if self._mapping_identity(existing) != name]
            merged.append(dict(item))
        return merged

    def _diff_mappings(self, values: list[dict], defaults: list[dict]) -> list[dict]:
        default_by_name = {self._mapping_identity(item): item for item in defaults or []}
        diff: list[dict] = []
        for item in values or []:
            name = self._mapping_identity(item)
            default_item = default_by_name.get(name)
            if default_item == item:
                continue
            diff.append(dict(item))
        return diff

    def _current_job_config(self, job_name: str) -> dict:
        self._apply_form_to_config()
        jobs_by_name = {job["name"]: job for job in self.config_data.get("comparison_jobs", [])}
        return jobs_by_name.get(job_name, {})

    def _append_log(self, message: str) -> None:
        if self.log_widget is None:
            return
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", message + "\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def _threadsafe_log(self, message: str) -> None:
        self.root.after(0, lambda: self._append_log(message))

    def clear_log(self) -> None:
        if self.log_widget is None:
            return
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

    def _clear_form(self) -> None:
        for var in self.path_vars.values():
            var.set("")
        for var in self.job_enabled_vars.values():
            var.set(True)
        self.display_mode_var.set("diff_only")
        for widget in self.job_exclude_widgets.values():
            self._set_text_lines(widget, [])
        for widget in self.job_multi_standard_widgets.values():
            self._set_text_lines(widget, [])
        for widget in self.job_multi_custom_widgets.values():
            self._set_text_lines(widget, [])
        for job_name in JOB_NAMES:
            self.job_mapping_models[job_name] = []
            self._refresh_mapping_view(job_name)
        for widget in self.header_preview_widgets.values():
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.configure(state="disabled")

    @staticmethod
    def _set_text_lines(widget: tk.Text, values: list[str]) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", "\n".join(values))

    @staticmethod
    def _get_text_lines(widget: tk.Text) -> list[str]:
        return [line.strip() for line in widget.get("1.0", "end").splitlines() if line.strip()]

    def _get_nested(self, keys: list[str], default):
        current = self.config_data
        for key in keys:
            if not isinstance(current, dict) or key not in current:
                return default
            current = current[key]
        return current


def main() -> int:
    root = tk.Tk()
    ComparisonToolApp(root)
    root.mainloop()
    return 0
