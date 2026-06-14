from __future__ import annotations

import csv
import copy
import subprocess
import threading
import tkinter as tk
from collections import OrderedDict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import yaml

from app.cli import BASE_CONFIG_NAME, CONFIG_DIR, LOCAL_CONFIG_NAME, _multi_file_match_key, default_config_path, export_sql_with_config, run_with_config
from app.version import __version__


JOB_NAMES = ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]
MULTI_FILE_JOB_NAMES = {"document", "cabinet", "folder"}


class ComparisonToolApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"属性比較ツール v{__version__}")
        self._set_initial_window_size()
        self.config_path = Path(default_config_path()).resolve()
        self.base_config_path: Path | None = None
        self.local_config_path: Path | None = None
        self.base_config_data: dict = {}
        self.local_config_data: dict = {}
        self.config_data: dict = {}
        self.path_vars: dict[str, tk.StringVar] = {}
        self.sql_file_prefix_vars: dict[str, tk.StringVar] = {}
        self.job_enabled_vars: dict[str, tk.BooleanVar] = {}
        self.job_exclude_widgets: dict[str, tk.Text] = {}
        self.job_multi_standard_widgets: dict[str, tk.Text] = {}
        self.job_multi_custom_widgets: dict[str, tk.Text] = {}
        self.job_mapping_views: dict[str, ttk.Treeview] = {}
        self.job_mapping_models: dict[str, list[dict[str, str]]] = {}
        self.header_preview_widgets: dict[str, tk.Text] = {}
        self.job_attribute_pool_views: dict[str, ttk.Treeview] = {}
        self.job_attribute_pool_models: dict[str, list[str]] = {}
        self.job_single_attribute_views: dict[str, ttk.Treeview] = {}
        self.job_single_attribute_models: dict[str, list[str]] = {}
        self.job_repeat_attribute_views: dict[str, ttk.Treeview] = {}
        self.job_repeat_attribute_models: dict[str, list[str]] = {}
        self.job_exclude_views: dict[str, ttk.Treeview] = {}
        self.job_exclude_models: dict[str, list[str]] = {}
        self.job_exclude_description_models: dict[str, dict[str, str]] = {}
        self.job_target_only_views: dict[str, ttk.Treeview] = {}
        self.job_target_only_models: dict[str, list[str]] = {}
        self.job_propagate_buttons: dict[tuple[str, str], ttk.Button] = {}
        self.job_dump_classifications: dict[str, dict[str, str]] = {}
        self.job_scope_vars: dict[str, tk.StringVar] = {}
        self.job_scope_value_maps: dict[str, dict[str, str]] = {}
        self.job_scope_selectors: dict[str, ttk.Combobox] = {}
        self.job_scope_states: dict[str, dict[str, dict[str, list | dict]]] = {}
        self.job_scope_inherited_states: dict[str, dict[str, dict[str, list | dict]]] = {}
        self.job_active_scope_keys: dict[str, str] = {}
        self.job_parent_scope_vars: dict[str, tk.BooleanVar] = {}
        self.job_parent_scope_checks: dict[str, ttk.Checkbutton] = {}
        self.standard_attribute_models: dict[str, list[str]] = {}
        self.standard_type_name_models: dict[str, str] = {}
        self.standard_sql_object_name_models: dict[str, str] = {}
        self.standard_attribute_view: ttk.Treeview | None = None
        self.standard_attribute_type_var = tk.StringVar(value="キャビネット")
        self.standard_attribute_active_job = "cabinet"
        self.standard_type_name_var = tk.StringVar(value="")
        self.standard_sql_object_name_var = tk.StringVar(value="")
        self.display_mode_var = tk.StringVar(value="diff_only")
        self.sql_export_source_db_var = tk.StringVar(value="oracle")
        self.sql_export_target_db_var = tk.StringVar(value="sqlserver")
        self.status_var = tk.StringVar(value="準備完了")
        self.window_size_var = tk.StringVar(value="")
        self.mapping_dialog_vars: dict[str, tk.StringVar] = {}
        self.log_widget: tk.Text | None = None
        self.run_button: ttk.Button | None = None
        self.export_sql_button: ttk.Button | None = None
        self.main_notebook: ttk.Notebook | None = None
        self.log_tab: ttk.Frame | None = None
        self.settings_notebook: ttk.Notebook | None = None
        self._suspend_autosave = False
        self._autosave_after_id: str | None = None
        self._build_ui()
        self._register_autosave_handlers()
        self.root.bind("<Configure>", self._on_root_configure)
        self.load_config(self.config_path)

    def _set_initial_window_size(self) -> None:
        self.root.update_idletasks()
        screen_width = max(self.root.winfo_screenwidth(), 1280)
        screen_height = max(self.root.winfo_screenheight(), 900)
        width = min(max(int(screen_width * 0.9), 1500), screen_width)
        height = min(max(int(screen_height * 0.9), 980), screen_height)
        pos_x = max((screen_width - width) // 2, 0)
        pos_y = max((screen_height - height) // 2, 0)
        self.root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

    def _build_ui(self) -> None:
        self._configure_styles()
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        notebook = ttk.Notebook(self.root)
        notebook.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self.main_notebook = notebook

        process_frame = ttk.Frame(notebook, padding=12)
        settings_frame = ttk.Frame(notebook, padding=12)
        log_frame = ttk.Frame(notebook, padding=12)
        self.log_tab = log_frame
        notebook.add(process_frame, text="処理内容")
        notebook.add(settings_frame, text="設定")
        notebook.add(log_frame, text="実行ログ")

        self._build_process_tab(process_frame)
        self._build_settings_tab(settings_frame)
        self._build_log_tab(log_frame)

        footer = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        footer.grid(row=1, column=0, sticky="ew")
        footer.columnconfigure(1, weight=1)
        left_controls = ttk.Frame(footer)
        left_controls.grid(row=0, column=0, sticky="w")
        ttk.Button(left_controls, text="設定読込", command=self.load_config_dialog).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(left_controls, text="設定保存", command=self.save_config).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(left_controls, text="設定エクスポート", command=self.export_config_dialog).grid(row=0, column=2)
        center_info = ttk.Frame(footer)
        center_info.grid(row=0, column=1, sticky="e")
        ttk.Label(center_info, text=f"バージョン: {__version__}").grid(row=0, column=0, sticky="e", padx=(0, 12))
        ttk.Label(center_info, textvariable=self.window_size_var).grid(row=0, column=1, sticky="e", padx=(0, 12))

        right_controls = ttk.Frame(footer)
        right_controls.grid(row=0, column=2, sticky="e")
        self.run_button = ttk.Button(right_controls, text="実行", command=self.run_comparison)
        self.run_button.grid(row=0, column=0, padx=(8, 0))
        self.export_sql_button = ttk.Button(right_controls, text="SQL出力", command=self.export_sql)
        self.export_sql_button.grid(row=0, column=1, padx=(8, 0))

    def _build_process_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        canvas = tk.Canvas(frame, highlightthickness=0)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        xscroll = ttk.Scrollbar(frame, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")

        body = ttk.Frame(canvas)
        body.columnconfigure(0, weight=1)
        canvas_window = canvas.create_window((0, 0), window=body, anchor="nw")

        def on_body_configure(_event=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas_configure(event) -> None:
            canvas.itemconfigure(canvas_window, width=max(event.width, body.winfo_reqwidth()))

        body.bind("<Configure>", on_body_configure)
        canvas.bind("<Configure>", on_canvas_configure)
        self._bind_canvas_mousewheel(canvas)

        jobs_group = ttk.LabelFrame(body, text="処理対象", padding=12)
        jobs_group.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self._build_jobs_section(jobs_group)

        paths_group = ttk.LabelFrame(body, text="入出力", padding=12)
        paths_group.grid(row=1, column=0, sticky="nsew")
        self._build_paths_section(paths_group)

        canvas.update_idletasks()
        canvas.yview_moveto(0.0)
        canvas.xview_moveto(0.0)

    def _build_paths_section(self, frame: ttk.LabelFrame) -> None:
        frame.columnconfigure(0, weight=1)
        common_group = ttk.Frame(frame)
        common_group.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        common_group.columnconfigure(1, weight=1)

        common_rows = [
            ("IDマッピングファイル", "idcorr.file", False),
            ("出力先フォルダ", "output.base_dir", True),
            ("SQL出力先", "sql_export.output_dir", True),
        ]
        for row_index, (label, key, is_dir) in enumerate(common_rows):
            ttk.Label(common_group, text=label).grid(row=row_index, column=0, sticky="w", pady=4)
            var = tk.StringVar()
            self.path_vars[key] = var
            ttk.Entry(common_group, textvariable=var).grid(row=row_index, column=1, sticky="ew", padx=8)
            ttk.Button(common_group, text="参照", command=lambda v=var, directory=is_dir: self._choose_path(v, directory)).grid(row=row_index, column=2, sticky="ew")

        jobs_container = ttk.Frame(frame)
        jobs_container.grid(row=1, column=0, sticky="nsew")
        jobs_container.columnconfigure(0, weight=1)
        jobs_container.columnconfigure(1, weight=1)

        left_jobs = ["cabinet", "folder", "document", "content"]
        right_jobs = ["d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]

        for row_index, job_name in enumerate(left_jobs):
            group = ttk.LabelFrame(jobs_container, text=self._job_display_name(job_name), padding=12)
            group.grid(row=row_index, column=0, sticky="nsew", pady=(0, 8), padx=(0, 8))
            group.columnconfigure(1, weight=1)
            self._build_job_path_group(group, job_name)

        for row_index, job_name in enumerate(right_jobs):
            group = ttk.LabelFrame(jobs_container, text=self._job_display_name(job_name), padding=12)
            group.grid(row=row_index, column=1, sticky="nsew", pady=(0, 8))
            group.columnconfigure(1, weight=1)
            self._build_job_path_group(group, job_name)

    def _build_job_path_group(self, frame: ttk.LabelFrame, job_name: str) -> None:
        sql_prefix_var = tk.StringVar()
        self.sql_file_prefix_vars[job_name] = sql_prefix_var
        if job_name in MULTI_FILE_JOB_NAMES:
            source_dir_var = tk.StringVar()
            target_dir_var = tk.StringVar()
            csv_condition_var = tk.StringVar()
            self.path_vars[f"{job_name}.source_dir"] = source_dir_var
            self.path_vars[f"{job_name}.target_dir"] = target_dir_var
            self.path_vars[f"{job_name}.csv_condition"] = csv_condition_var

            ttk.Label(frame, text="移行元フォルダ").grid(row=0, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=source_dir_var).grid(row=0, column=1, sticky="ew", padx=8)
            ttk.Button(frame, text="参照", command=lambda v=source_dir_var: self._choose_path(v, True)).grid(row=0, column=2, sticky="ew")

            ttk.Label(frame, text="移行先フォルダ").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=target_dir_var).grid(row=1, column=1, sticky="ew", padx=8)
            ttk.Button(frame, text="参照", command=lambda v=target_dir_var: self._choose_path(v, True)).grid(row=1, column=2, sticky="ew")

            ttk.Label(frame, text="対象CSVファイル条件").grid(row=2, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=csv_condition_var).grid(row=2, column=1, columnspan=2, sticky="ew", padx=8)
            ttk.Label(frame, text="glob形式。空欄時は *.csv、例: SQL0*_*.csv").grid(row=3, column=1, columnspan=2, sticky="w", padx=8)
            ttk.Label(frame, text="SQLファイル名プレフィックス").grid(row=4, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=sql_prefix_var).grid(row=4, column=1, columnspan=2, sticky="ew", padx=8)
            return

        detail_var = tk.StringVar()
        source_var = tk.StringVar()
        target_var = tk.StringVar()
        self.path_vars[f"{job_name}.detail_dir"] = detail_var
        self.path_vars[f"{job_name}.source_name"] = source_var
        self.path_vars[f"{job_name}.target_name"] = target_var

        ttk.Label(frame, text="場所").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=detail_var).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(frame, text="参照", command=lambda v=detail_var: self._choose_path(v, True)).grid(row=0, column=2, sticky="ew")

        ttk.Label(frame, text="移行元ファイル名").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=source_var).grid(row=1, column=1, columnspan=2, sticky="ew", padx=8)

        ttk.Label(frame, text="移行先ファイル名").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=target_var).grid(row=2, column=1, columnspan=2, sticky="ew", padx=8)
        ttk.Label(frame, text="SQLファイル名プレフィックス").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=sql_prefix_var).grid(row=3, column=1, columnspan=2, sticky="ew", padx=8)
        if job_name == "snapshot":
            ttk.Label(
                frame,
                text="※ Revision idcorr で同一文書参照を確認。dm_assembly に存在するレコードのみ比較",
            ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        if job_name == "vd_structure":
            ttk.Label(
                frame,
                text="※ component_id は idcorr リストで同一文書参照を確認。parent_id は直接比較しない",
            ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        if job_name == "snapshot_structure":
            ttk.Label(
                frame,
                text="※ component_id と parent_id は idcorr リストで同一文書参照を確認",
            ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(6, 0))

    def _build_jobs_section(self, frame: ttk.LabelFrame) -> None:
        for index, job_name in enumerate(JOB_NAMES):
            var = tk.BooleanVar(value=True)
            self.job_enabled_vars[job_name] = var
            ttk.Checkbutton(frame, text=self._job_display_name(job_name), variable=var).grid(row=0, column=index, sticky="w", padx=(0, 16))

    def _build_settings_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        common = ttk.Frame(frame)
        common.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(common, text="display_mode").grid(row=0, column=0, sticky="w")
        ttk.Combobox(common, textvariable=self.display_mode_var, values=["diff_only", "all"], state="readonly", width=20).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(common, text="移行元DB").grid(row=0, column=2, sticky="w", padx=(16, 0))
        ttk.Combobox(common, textvariable=self.sql_export_source_db_var, values=["oracle", "sqlserver"], state="readonly", width=16).grid(row=0, column=3, sticky="w", padx=8)
        ttk.Label(common, text="移行先DB").grid(row=0, column=4, sticky="w", padx=(16, 0))
        ttk.Combobox(common, textvariable=self.sql_export_target_db_var, values=["oracle", "sqlserver"], state="readonly", width=16).grid(row=0, column=5, sticky="w", padx=8)

        notebook = ttk.Notebook(frame)
        notebook.grid(row=1, column=0, sticky="nsew")
        self.settings_notebook = notebook
        for job_name in JOB_NAMES:
            job_frame = ttk.Frame(notebook, padding=8)
            notebook.add(job_frame, text=self._job_display_name(job_name))
            self._build_job_settings(job_frame, job_name)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.configure(
            "HeaderColor.Treeview.Heading",
            background="#cfe2ff",
            foreground="#1f2d3d",
            relief="solid",
            borderwidth=1,
            padding=(6, 4),
        )
        style.map(
            "HeaderColor.Treeview.Heading",
            background=[("active", "#cfe2ff"), ("pressed", "#b7d3fb")],
            foreground=[("active", "#1f2d3d"), ("pressed", "#1f2d3d")],
        )

    def _build_standard_attributes_tab(self, frame: ttk.Frame) -> None:
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        controls = ttk.Frame(frame)
        controls.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(controls, text="対象タイプ").grid(row=0, column=0, sticky="w")
        types = [self._job_display_name(job_name) for job_name in JOB_NAMES]
        selector = ttk.Combobox(controls, textvariable=self.standard_attribute_type_var, values=types, state="readonly", width=20)
        selector.grid(row=0, column=1, sticky="w", padx=8)
        selector.bind("<<ComboboxSelected>>", lambda _event: self._on_standard_attribute_job_changed())
        ttk.Label(controls, text="標準タイプ名").grid(row=0, column=2, sticky="w", padx=(16, 0))
        ttk.Entry(controls, textvariable=self.standard_type_name_var, width=24).grid(row=0, column=3, sticky="w", padx=8)
        ttk.Label(controls, text="SQLタイプ名").grid(row=0, column=4, sticky="w", padx=(16, 0))
        ttk.Entry(controls, textvariable=self.standard_sql_object_name_var, width=24).grid(row=0, column=5, sticky="w", padx=8)
        ttk.Button(controls, text="追加", command=self._add_standard_attribute).grid(row=0, column=6, padx=(8, 4))
        ttk.Button(controls, text="削除", command=self._remove_standard_attribute).grid(row=0, column=7)

        tree = ttk.Treeview(frame, columns=("attribute_name",), show="headings", height=18, selectmode="extended", style="HeaderColor.Treeview")
        tree.heading("attribute_name", text="属性名")
        tree.column("attribute_name", width=420, anchor="w")
        tree.grid(row=1, column=0, sticky="nsew")
        self._attach_tree_scrollbars(frame, tree, 1, 0)
        self._bind_select_all(tree)
        self.standard_attribute_view = tree

    def _build_job_settings(self, frame: ttk.Frame, job_name: str) -> None:
        if job_name in JOB_NAMES:
            self._build_dump_job_settings(frame, job_name)
            return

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
        ttk.Button(mapping_tools, text="追加", command=lambda job=job_name: self._open_mapping_dialog(job)).grid(row=0, column=1, padx=(8, 4))
        ttk.Button(mapping_tools, text="編集", command=lambda job=job_name: self._edit_selected_mapping(job)).grid(row=0, column=2, padx=4)
        ttk.Button(mapping_tools, text="削除", command=lambda job=job_name: self._remove_selected_mapping(job)).grid(row=0, column=3, padx=4)

        tree = ttk.Treeview(frame, columns=("name", "source", "target", "target_candidates"), show="headings", height=8, style="HeaderColor.Treeview")
        tree.heading("name", text="name")
        tree.heading("source", text="source")
        tree.heading("target", text="target")
        tree.heading("target_candidates", text="target_candidates")
        tree.column("name", width=180, anchor="w")
        tree.column("source", width=260, anchor="w")
        tree.column("target", width=260, anchor="w")
        tree.column("target_candidates", width=320, anchor="w")
        tree.grid(row=7, column=0, columnspan=2, sticky="nsew")
        self._attach_tree_scrollbars(frame, tree, 7, 0, columnspan=2)
        self.job_mapping_views[job_name] = tree
        self.job_mapping_models[job_name] = []

    def _build_dump_job_settings(self, frame: ttk.Frame, job_name: str) -> None:
        frame.columnconfigure(0, weight=1)
        info_texts = {
            "snapshot": "※ Revision idcorr で同一文書参照を確認。dm_assembly に存在するレコードのみ比較",
            "vd_structure": "※ component_id は idcorr リストで同一文書参照を確認。parent_id は直接比較しない",
            "snapshot_structure": "※ component_id と parent_id は idcorr リストで同一文書参照を確認",
        }
        info_text = info_texts.get(job_name, "")

        top_controls = ttk.Frame(frame)
        top_controls.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        if job_name in MULTI_FILE_JOB_NAMES:
            ttk.Label(top_controls, text="設定対象").grid(row=0, column=0, sticky="w", padx=(0, 8))
            scope_var = tk.StringVar(value="標準")
            self.job_scope_vars[job_name] = scope_var
            selector = ttk.Combobox(top_controls, textvariable=scope_var, state="readonly", width=28)
            self.job_scope_selectors[job_name] = selector
            selector.grid(row=0, column=1, sticky="w", padx=(0, 8))
            selector.bind("<<ComboboxSelected>>", lambda _event, job=job_name: self._on_scope_selected(job))
            ttk.Button(top_controls, text="タイプ追加", command=lambda job=job_name: self._open_add_custom_type_dialog(job)).grid(row=0, column=2, sticky="w", padx=(0, 8))
            ttk.Button(top_controls, text="属性コピー", command=lambda job=job_name: self._open_copy_custom_type_dialog(job)).grid(row=0, column=3, sticky="w", padx=(0, 8))
            parent_var = tk.BooleanVar(value=False)
            self.job_parent_scope_vars[job_name] = parent_var
            check = ttk.Checkbutton(top_controls, text="親タイプにする", variable=parent_var, command=lambda job=job_name: self._toggle_parent_scope(job))
            self.job_parent_scope_checks[job_name] = check
            check.grid(row=0, column=4, sticky="w", padx=(0, 8))
        dump_button_column = 2 if job_name in MULTI_FILE_JOB_NAMES else 0
        if job_name in MULTI_FILE_JOB_NAMES:
            dump_button_column = 5
        ttk.Button(top_controls, text="Documentum Dumpから属性読込", command=lambda job=job_name: self._open_dump_dialog(job)).grid(row=0, column=dump_button_column, sticky="w")

        body_grid_row = 1
        if info_text:
            ttk.Label(frame, text=info_text).grid(row=1, column=0, sticky="w", pady=(0, 8))
            body_grid_row = 2
        frame.rowconfigure(body_grid_row, weight=1)

        body_host = frame
        body = frame
        row_offset = body_grid_row
        if job_name in MULTI_FILE_JOB_NAMES:
            body_host = ttk.Frame(frame)
            body_host.grid(row=body_grid_row, column=0, sticky="nsew")
            body_host.columnconfigure(0, weight=1)
            body_host.rowconfigure(0, weight=1)
            canvas = tk.Canvas(body_host, highlightthickness=0)
            yscroll = ttk.Scrollbar(body_host, orient="vertical", command=canvas.yview)
            xscroll = ttk.Scrollbar(body_host, orient="horizontal", command=canvas.xview)
            canvas.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
            canvas.grid(row=0, column=0, sticky="nsew")
            yscroll.grid(row=0, column=1, sticky="ns")
            xscroll.grid(row=1, column=0, sticky="ew")
            body = ttk.Frame(canvas)
            canvas_window = canvas.create_window((0, 0), window=body, anchor="nw")
            body.columnconfigure(0, weight=1)
            body.columnconfigure(1, weight=0)
            body.columnconfigure(2, weight=1)
            body.rowconfigure(0, weight=1)
            body.rowconfigure(2, weight=1)

            def on_body_configure(_event=None) -> None:
                canvas.configure(scrollregion=canvas.bbox("all"))

            def on_canvas_configure(event) -> None:
                canvas.itemconfigure(canvas_window, width=max(event.width, body.winfo_reqwidth()))

            body.bind("<Configure>", on_body_configure)
            canvas.bind("<Configure>", on_canvas_configure)
            self._bind_canvas_mousewheel(canvas)
            row_offset = 0
        else:
            frame.columnconfigure(0, weight=1)
            frame.columnconfigure(1, weight=0)
            frame.columnconfigure(2, weight=1)
            frame.rowconfigure(body_grid_row + 2, weight=1)

        top_section = ttk.Frame(body)
        top_section.grid(row=row_offset + 0, column=0, columnspan=3, sticky="ew")
        top_section.columnconfigure(0, weight=1, minsize=150)
        top_section.columnconfigure(1, weight=0, minsize=64)
        top_section.columnconfigure(2, weight=1, minsize=210)
        top_section.columnconfigure(3, weight=2, minsize=320)
        top_section.rowconfigure(0, weight=1)

        pool_frame = ttk.LabelFrame(top_section, text="属性一覧", padding=8)
        pool_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        pool_frame.configure(width=150)
        pool_frame.columnconfigure(0, weight=1)
        pool_frame.rowconfigure(1, weight=1)
        pool_tools = ttk.Frame(pool_frame)
        pool_tools.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(pool_tools, text="追加", command=lambda job=job_name: self._open_attribute_picker(job, "pool")).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(pool_tools, text="削除", command=lambda job=job_name: self._remove_selected_attribute(job, "pool")).grid(row=0, column=1)
        pool_tree = ttk.Treeview(pool_frame, columns=("attribute_name",), show="headings", height=14, selectmode="extended", style="HeaderColor.Treeview")
        pool_tree.heading("attribute_name", text="属性名")
        pool_tree.column("attribute_name", width=120, anchor="w", stretch=True)
        pool_tree.grid(row=1, column=0, sticky="nsew")
        self._attach_tree_scrollbars(pool_frame, pool_tree, 1, 0)
        self._bind_select_all(pool_tree)
        self.job_attribute_pool_views[job_name] = pool_tree
        self.job_attribute_pool_models[job_name] = []
        self.job_dump_classifications[job_name] = {}

        move_frame = ttk.Frame(top_section)
        move_frame.grid(row=0, column=1, sticky="ns")
        move_frame.configure(width=64)
        move_frame.columnconfigure(0, weight=1, minsize=64)
        move_frame.rowconfigure(0, weight=1)
        button_stack = ttk.Frame(move_frame)
        button_stack.grid(row=0, column=0)
        button_stack.rowconfigure(3, weight=1)
        ttk.Button(button_stack, text=">単一", command=lambda job=job_name: self._move_attributes(job, "pool", "single")).grid(row=0, column=0, pady=(16, 4))
        ttk.Button(button_stack, text="<単一", command=lambda job=job_name: self._move_attributes(job, "single", "pool")).grid(row=1, column=0, pady=4)
        ttk.Button(button_stack, text="<<ALL", command=lambda job=job_name: self._move_all_attributes(job, "single", "pool")).grid(row=2, column=0, pady=(4, 8))
        ttk.Button(button_stack, text="自動反映", command=lambda job=job_name: self._auto_assign_dump_attributes(job)).grid(row=3, column=0, pady=8)
        ttk.Button(button_stack, text=">繰返", command=lambda job=job_name: self._move_attributes(job, "pool", "repeat")).grid(row=4, column=0, pady=(8, 4))
        ttk.Button(button_stack, text="<繰返", command=lambda job=job_name: self._move_attributes(job, "repeat", "pool")).grid(row=5, column=0, pady=4)
        ttk.Button(button_stack, text="<<ALL", command=lambda job=job_name: self._move_all_attributes(job, "repeat", "pool")).grid(row=6, column=0, pady=(4, 16))

        right_frame = ttk.Frame(top_section)
        right_frame.grid(row=0, column=2, sticky="nsew", padx=(0, 8))
        right_frame.configure(width=210)
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(0, weight=1)
        right_frame.rowconfigure(1, weight=1)

        single_frame = ttk.LabelFrame(right_frame, text="単一属性一覧", padding=8)
        single_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        single_frame.columnconfigure(0, weight=1)
        single_frame.rowconfigure(0, weight=1)
        single_tree = ttk.Treeview(single_frame, columns=("attribute_name",), show="headings", height=7, selectmode="extended", style="HeaderColor.Treeview")
        single_tree.heading("attribute_name", text="属性名")
        single_tree.column("attribute_name", width=150, anchor="w", stretch=True)
        single_tree.grid(row=0, column=0, sticky="nsew")
        self._attach_tree_scrollbars(single_frame, single_tree, 0, 0)
        self._bind_select_all(single_tree)
        self.job_single_attribute_views[job_name] = single_tree
        self.job_single_attribute_models[job_name] = []

        repeat_frame = ttk.LabelFrame(right_frame, text="繰り返し属性一覧", padding=8)
        repeat_frame.grid(row=1, column=0, sticky="nsew")
        repeat_frame.columnconfigure(0, weight=1)
        repeat_frame.rowconfigure(0, weight=1)
        repeat_tree = ttk.Treeview(repeat_frame, columns=("attribute_name",), show="headings", height=7, selectmode="extended", style="HeaderColor.Treeview")
        repeat_tree.heading("attribute_name", text="属性名")
        repeat_tree.column("attribute_name", width=150, anchor="w", stretch=True)
        repeat_tree.grid(row=0, column=0, sticky="nsew")
        self._attach_tree_scrollbars(repeat_frame, repeat_tree, 0, 0)
        self._bind_select_all(repeat_tree)
        self.job_repeat_attribute_views[job_name] = repeat_tree
        self.job_repeat_attribute_models[job_name] = []

        target_only_host = ttk.Frame(top_section)
        target_only_host.grid(row=0, column=3, sticky="nsew")
        target_only_host.columnconfigure(0, weight=1)
        target_only_host.rowconfigure(0, weight=1)
        target_only_host.rowconfigure(1, weight=1)
        target_only_host.rowconfigure(2, weight=2)

        target_only_frame = ttk.LabelFrame(target_only_host, text="移行先での追加属性一覧", padding=8)
        target_only_frame.grid(row=0, column=0, sticky="nsew")
        target_only_frame.columnconfigure(0, weight=1)
        target_only_frame.rowconfigure(1, weight=1)
        target_only_tools = ttk.Frame(target_only_frame)
        target_only_tools.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(target_only_tools, text="追加", command=lambda job=job_name: self._open_attribute_picker(job, "target_only")).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(target_only_tools, text="削除", command=lambda job=job_name: self._remove_selected_attribute(job, "target_only")).grid(row=0, column=1)
        propagate_target_only = ttk.Button(target_only_tools, text="下位タイプに属性継承", command=lambda job=job_name: self._propagate_scope_attributes(job, "target_only"))
        propagate_target_only.grid(row=0, column=2, padx=(8, 0))
        self.job_propagate_buttons[(job_name, "target_only")] = propagate_target_only
        target_only_tree = ttk.Treeview(target_only_frame, columns=("attribute_name",), show="headings", height=5, style="HeaderColor.Treeview")
        target_only_tree.heading("attribute_name", text="属性名")
        target_only_tree.column("attribute_name", width=200, anchor="w")
        target_only_tree.grid(row=1, column=0, sticky="nsew")
        self._attach_tree_scrollbars(target_only_frame, target_only_tree, 1, 0)
        self.job_target_only_views[job_name] = target_only_tree
        self.job_target_only_models[job_name] = []

        exclude_frame = ttk.LabelFrame(target_only_host, text="比較対象外一覧", padding=8)
        exclude_frame.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        exclude_frame.columnconfigure(0, weight=1)
        exclude_frame.rowconfigure(1, weight=1)
        exclude_tools = ttk.Frame(exclude_frame)
        exclude_tools.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(exclude_tools, text="追加", command=lambda job=job_name: self._open_attribute_picker(job, "exclude")).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(exclude_tools, text="編集", command=lambda job=job_name: self._edit_selected_exclude_attribute(job)).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(exclude_tools, text="削除", command=lambda job=job_name: self._remove_selected_attribute(job, "exclude")).grid(row=0, column=2)
        propagate_exclude = ttk.Button(exclude_tools, text="下位タイプに属性継承", command=lambda job=job_name: self._propagate_scope_attributes(job, "exclude"))
        propagate_exclude.grid(row=0, column=3, padx=(8, 0))
        self.job_propagate_buttons[(job_name, "exclude")] = propagate_exclude
        exclude_tree = ttk.Treeview(exclude_frame, columns=("attribute_name", "description"), show="headings", height=5, style="HeaderColor.Treeview")
        exclude_tree.heading("attribute_name", text="属性名")
        exclude_tree.heading("description", text="説明")
        exclude_tree.column("attribute_name", width=140, anchor="w")
        exclude_tree.column("description", width=220, anchor="w")
        exclude_tree.grid(row=1, column=0, sticky="nsew")
        self._attach_tree_scrollbars(exclude_frame, exclude_tree, 1, 0)
        self.job_exclude_views[job_name] = exclude_tree
        self.job_exclude_models[job_name] = []
        self.job_exclude_description_models[job_name] = {}

        mapping_frame = ttk.LabelFrame(target_only_host, text="マッピング一覧", padding=8)
        mapping_frame.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        mapping_frame.columnconfigure(0, weight=1)
        mapping_frame.rowconfigure(1, weight=1)
        mapping_tools = ttk.Frame(mapping_frame)
        mapping_tools.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(mapping_tools, text="追加", command=lambda job=job_name: self._open_mapping_dialog(job)).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(mapping_tools, text="編集", command=lambda job=job_name: self._edit_selected_mapping(job)).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(mapping_tools, text="削除", command=lambda job=job_name: self._remove_selected_mapping(job)).grid(row=0, column=2)
        propagate_mapping = ttk.Button(mapping_tools, text="下位タイプに属性継承", command=lambda job=job_name: self._propagate_scope_attributes(job, "mappings"))
        propagate_mapping.grid(row=0, column=3, padx=(8, 0))
        self.job_propagate_buttons[(job_name, "mappings")] = propagate_mapping
        mapping_tree = ttk.Treeview(mapping_frame, columns=("name", "source", "target", "target_candidates"), show="headings", height=10, style="HeaderColor.Treeview")
        mapping_tree.heading("name", text="name")
        mapping_tree.heading("source", text="source")
        mapping_tree.heading("target", text="target")
        mapping_tree.heading("target_candidates", text="target_candidates")
        mapping_tree.column("name", width=100, anchor="w")
        mapping_tree.column("source", width=140, anchor="w")
        mapping_tree.column("target", width=140, anchor="w")
        mapping_tree.column("target_candidates", width=180, anchor="w")
        mapping_tree.grid(row=1, column=0, sticky="nsew")
        self._attach_tree_scrollbars(mapping_frame, mapping_tree, 1, 0)
        self.job_mapping_views[job_name] = mapping_tree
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

    def export_config_dialog(self) -> None:
        selected = filedialog.asksaveasfilename(
            defaultextension=".yaml",
            filetypes=[("YAML", "*.yaml *.yml")],
            initialfile=self.config_path.name,
            initialdir=str(Path.home()),
        )
        if selected:
            self.save_config(Path(selected), update_current_path=False)

    def load_config(self, path: Path) -> None:
        self._suspend_autosave = True
        self.config_path = path.resolve()
        try:
            self._clear_form()
            self.base_config_path, self.local_config_path, self.base_config_data, self.local_config_data, self.config_data = self._load_config_parts(
                self.config_path
            )
            self._apply_window_size_from_config()
            self._apply_config_to_form()
            self.refresh_header_previews()
            self.status_var.set(f"設定読込: {self.config_path}")
        finally:
            self._suspend_autosave = False

    def save_config(self, path: Path | None = None, update_current_path: bool = True, announce: bool = True) -> None:
        self._apply_form_to_config()
        target = (path or self.config_path).resolve()
        if path is None and target.name in {BASE_CONFIG_NAME, LOCAL_CONFIG_NAME} and self.base_config_path and self.local_config_path:
            self._save_split_config_files()
            self.base_config_path, self.local_config_path, self.base_config_data, self.local_config_data, self.config_data = self._load_config_parts(
                self.local_config_path if self.config_path.name == LOCAL_CONFIG_NAME else self.base_config_path
            )
            self._suspend_autosave = True
            try:
                self._apply_config_to_form()
            finally:
                self._suspend_autosave = False
            if announce and update_current_path:
                self.status_var.set(f"設定保存: {self.base_config_path} / {self.local_config_path}")
            elif announce:
                self.status_var.set(f"設定エクスポート: {self.base_config_path} / {self.local_config_path}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(self.config_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        if update_current_path:
            self.config_path = target
            if announce:
                self.status_var.set(f"設定保存: {self.config_path}")
            return
        if announce:
            self.status_var.set(f"設定エクスポート: {target}")

    def _register_autosave_handlers(self) -> None:
        autosave_vars: list[tk.Variable] = [
            *self.path_vars.values(),
            *self.sql_file_prefix_vars.values(),
            *self.job_enabled_vars.values(),
            self.display_mode_var,
            self.sql_export_source_db_var,
            self.sql_export_target_db_var,
            self.standard_type_name_var,
            self.standard_sql_object_name_var,
        ]
        for var in autosave_vars:
            var.trace_add("write", lambda *_args: self._queue_autosave())

    def _queue_autosave(self) -> None:
        if getattr(self, "_suspend_autosave", False) or not getattr(self, "config_path", None):
            return
        root = getattr(self, "root", None)
        if root is None:
            return
        if getattr(self, "_autosave_after_id", None) is not None:
            try:
                root.after_cancel(self._autosave_after_id)
            except Exception:
                pass
        self._autosave_after_id = root.after(250, self._run_autosave)

    def _run_autosave(self) -> None:
        self._autosave_after_id = None
        if getattr(self, "_suspend_autosave", False) or not getattr(self, "config_path", None):
            return
        self.save_config(self.config_path, announce=False)

    def _on_root_configure(self, event) -> None:
        if event.widget is not self.root:
            return
        self._update_window_size_state(event.width, event.height)

    def _update_window_size_state(self, width: int, height: int) -> None:
        if width <= 1 or height <= 1:
            return
        self.window_size_var.set(f"現在サイズ: {width} x {height}")
        ui_window = self.config_data.setdefault("ui_window", {})
        if ui_window.get("width") == width and ui_window.get("height") == height:
            return
        ui_window["width"] = width
        ui_window["height"] = height
        self._queue_autosave()

    def _apply_window_size_from_config(self) -> None:
        ui_window = self.config_data.get("ui_window") or {}
        width = int(ui_window.get("width") or 0)
        height = int(ui_window.get("height") or 0)
        if width <= 0 or height <= 0:
            return
        screen_width = max(self.root.winfo_screenwidth(), width)
        screen_height = max(self.root.winfo_screenheight(), height)
        width = min(width, screen_width)
        height = min(height, screen_height)
        pos_x = max((screen_width - width) // 2, 0)
        pos_y = max((screen_height - height) // 2, 0)
        self.root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        self.window_size_var.set(f"現在サイズ: {width} x {height}")

    def refresh_header_previews(self) -> None:
        self._apply_form_to_config()
        jobs_by_name = {job["name"]: job for job in self.config_data.get("comparison_jobs", [])}
        for job_name in JOB_NAMES:
            if job_name not in self.header_preview_widgets:
                continue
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
        if job.get("type") in MULTI_FILE_JOB_NAMES:
            path_value = job.get("source_dir" if is_source else "target_dir", "")
            if not path_value:
                return []
            directory = Path(path_value)
            if not directory.is_absolute():
                directory = (self.config_path.parent / directory).resolve()
            if not directory.exists():
                return []
            pattern = (job.get("csv_file_condition") or "*.csv").strip() or "*.csv"
            csv_files = sorted(directory.glob(pattern))
            if job.get("type") in {"cabinet", "folder"}:
                token = "_source_" if is_source else "_target_"
                filtered = [path for path in csv_files if token in path.stem.lower()]
                if filtered:
                    csv_files = filtered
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
        self.path_vars["idcorr.file"].set(self._resolve_config_path(self._get_nested(["idcorr", "file"], ""), False))
        self.path_vars["output.base_dir"].set(self._resolve_config_path(self._get_nested(["output", "base_dir"], ""), True))
        self.path_vars["sql_export.output_dir"].set(self._resolve_config_path(self._get_nested(["sql_export", "output_dir"], "./output/sql"), True))
        self.display_mode_var.set(self._get_nested(["output", "display_mode"], "diff_only"))
        self.sql_export_source_db_var.set(str(self._get_nested(["sql_export", "source_db"], "oracle") or "oracle").lower())
        self.sql_export_target_db_var.set(str(self._get_nested(["sql_export", "target_db"], "sqlserver") or "sqlserver").lower())
        sql_file_prefixes = (self._get_nested(["sql_export", "file_prefixes"], {}) or {})
        self._load_standard_attribute_models()
        self._load_scope_models()
        jobs_by_name = {job["name"]: job for job in self.config_data.get("comparison_jobs", [])}
        for job_name in JOB_NAMES:
            self.sql_file_prefix_vars[job_name].set(str(sql_file_prefixes.get(job_name, "")))
            job = jobs_by_name.get(job_name, {})
            if job_name in MULTI_FILE_JOB_NAMES:
                source_dir, target_dir, csv_condition = self._split_multi_file_job_paths(job_name, job)
                self.path_vars[f"{job_name}.source_dir"].set(source_dir)
                self.path_vars[f"{job_name}.target_dir"].set(target_dir)
                self.path_vars[f"{job_name}.csv_condition"].set(csv_condition)
            else:
                detail_dir, source_name, target_name = self._split_job_paths(job_name, job)
                self.path_vars[f"{job_name}.detail_dir"].set(detail_dir)
                self.path_vars[f"{job_name}.source_name"].set(source_name)
                self.path_vars[f"{job_name}.target_name"].set(target_name)
        for job_name, var in self.job_enabled_vars.items():
            job = jobs_by_name.get(job_name, {})
            effective_job = self._effective_job_settings(job_name, job)
            var.set(True)
            if job_name in JOB_NAMES:
                self._configure_scope_selector(job_name)
                scope_name = self._selected_scope_key(job_name, "standard")
                self._load_scope_into_views(job_name, scope_name)
            else:
                self._set_text_lines(self.job_exclude_widgets[job_name], effective_job.get("exclude_attributes", []))
                standard_attrs, custom_attrs = self._get_multi_value_sections(effective_job.get("multi_value_attributes", {}))
                self._set_text_lines(self.job_multi_standard_widgets[job_name], standard_attrs)
                self._set_text_lines(self.job_multi_custom_widgets[job_name], custom_attrs)
                self.job_mapping_models[job_name] = list(effective_job.get("attribute_mappings", []))
                self._refresh_mapping_view(job_name)
        self._refresh_standard_attribute_view()

    def _apply_form_to_config(self) -> None:
        self.config_data.setdefault("idcorr", {})["file"] = self._normalize_full_path(self.path_vars["idcorr.file"].get().strip(), False)
        self.config_data.setdefault("output", {})["base_dir"] = self._normalize_full_path(self.path_vars["output.base_dir"].get().strip(), True)
        self.config_data.setdefault("output", {})["display_mode"] = self.display_mode_var.get().strip()
        self.config_data.setdefault("sql_export", {})["output_dir"] = self._normalize_full_path(self.path_vars["sql_export.output_dir"].get().strip(), True)
        self.config_data.setdefault("sql_export", {})["source_db"] = self.sql_export_source_db_var.get().strip().lower() or "oracle"
        self.config_data.setdefault("sql_export", {})["target_db"] = self.sql_export_target_db_var.get().strip().lower() or "sqlserver"
        file_prefixes = self.config_data.setdefault("sql_export", {}).setdefault("file_prefixes", {})
        for job_name in JOB_NAMES:
            prefix = self.sql_file_prefix_vars[job_name].get().strip()
            if prefix:
                file_prefixes[job_name] = prefix
            else:
                file_prefixes.pop(job_name, None)
        self._save_current_scope_states()
        self._save_standard_attribute_models()
        self._save_scope_models()
        jobs = self.config_data.setdefault("comparison_jobs", [])
        jobs_by_name = {job["name"]: job for job in jobs}
        for job_name, enabled_var in self.job_enabled_vars.items():
            job = jobs_by_name.setdefault(job_name, {"name": job_name, "type": job_name})
            if job_name in {"vd_structure", "snapshot_structure"}:
                job["type"] = "vd_structure"
                if job_name == "snapshot_structure":
                    job["type"] = "snapshot_structure"
            job["enabled"] = bool(enabled_var.get())
            if job_name in MULTI_FILE_JOB_NAMES:
                self._apply_multi_file_job_paths_to_config(job_name, job)
            else:
                self._apply_job_paths_to_config(job_name, job)
            job_defaults = self._job_defaults(job_name)
            default_standard, default_custom = self._get_multi_value_sections(job_defaults.get("multi_value_attributes", {}))
            if job_name in JOB_NAMES:
                job.pop("exclude_attributes", None)
                job.pop("multi_value_attributes", None)
                job.pop("attribute_mappings", None)
                job.pop("single_attributes", None)
                job.pop("repeat_attributes", None)
            else:
                job["exclude_attributes"] = self._diff_lines(self._get_text_lines(self.job_exclude_widgets[job_name]), job_defaults.get("exclude_attributes", []))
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
        errors = self._validate_run_inputs()
        if errors:
            messagebox.showerror("実行エラー", "\n".join(errors))
            return
        self.status_var.set("実行中")
        if self.main_notebook is not None and self.log_tab is not None:
            self.main_notebook.select(self.log_tab)
        if self.run_button is not None:
            self.run_button.configure(state="disabled")
        self._append_log(f"実行開始: {self.config_path}")
        thread = threading.Thread(target=self._run_worker, daemon=True)
        thread.start()

    def _run_worker(self) -> None:
        try:
            run_with_config(self.config_path, logger=self._threadsafe_log)
            self.root.after(0, self._append_run_summary)
            self.root.after(0, lambda: self.status_var.set("完了"))
        except Exception as exc:  # noqa: BLE001
            self.root.after(0, lambda: messagebox.showerror("実行エラー", str(exc)))
            self.root.after(0, lambda: self.status_var.set("エラー"))
        finally:
            self.root.after(0, self._finish_run)

    def _finish_run(self) -> None:
        if self.run_button is not None:
            self.run_button.configure(state="normal")
        if self.export_sql_button is not None:
            self.export_sql_button.configure(state="normal")

    def export_sql(self) -> None:
        self.save_config(self.config_path)
        self.status_var.set("SQL出力中")
        if self.export_sql_button is not None:
            self.export_sql_button.configure(state="disabled")
        if self.run_button is not None:
            self.run_button.configure(state="disabled")
        self._append_log(f"SQL出力開始: {self.config_path}")
        thread = threading.Thread(target=self._export_sql_worker, daemon=True)
        thread.start()

    def _validate_run_inputs(self) -> list[str]:
        errors: list[str] = []
        jobs_by_name = {job.get("name"): job for job in self.config_data.get("comparison_jobs", []) if job.get("name")}
        for job_name in JOB_NAMES:
            job = jobs_by_name.get(job_name, {})
            if not job or not job.get("enabled", True):
                continue
            if job_name in MULTI_FILE_JOB_NAMES:
                source_dir_value = str(job.get("source_dir", "") or "")
                target_dir_value = str(job.get("target_dir", "") or "")
                if not source_dir_value or not target_dir_value:
                    errors.append(f"{self._job_display_name(job_name)}: 移行元フォルダまたは移行先フォルダが未設定です。")
                    continue
                source_dir = Path(source_dir_value)
                target_dir = Path(target_dir_value)
                if not source_dir.exists():
                    errors.append(f"{self._job_display_name(job_name)}: 移行元フォルダが存在しません: {source_dir}")
                    continue
                if not target_dir.exists():
                    errors.append(f"{self._job_display_name(job_name)}: 移行先フォルダが存在しません: {target_dir}")
                    continue
                pattern = str(job.get("csv_file_condition", "") or "*.csv").strip() or "*.csv"
                source_candidates = sorted(source_dir.glob(pattern))
                target_candidates = sorted(target_dir.glob(pattern))
                source_candidates = [path for path in source_candidates if "_source_" in path.stem.lower()]
                target_candidates = [path for path in target_candidates if "_target_" in path.stem.lower()]
                if not source_candidates:
                    errors.append(f"{self._job_display_name(job_name)}: 対象の移行元CSVファイルが存在しません: {source_dir} ({pattern})")
                    continue
                if not target_candidates:
                    errors.append(f"{self._job_display_name(job_name)}: 対象の移行先CSVファイルが存在しません: {target_dir} ({pattern})")
                    continue
                target_files = {_multi_file_match_key(path.stem, "source_target_name"): path for path in target_candidates}
                matched = [source_file for source_file in source_candidates if _multi_file_match_key(source_file.stem, "source_target_name") in target_files]
                if not matched:
                    errors.append(
                        f"{self._job_display_name(job_name)}: 移行元と移行先で対応するCSVファイルの組が見つかりません: {source_dir} / {target_dir} ({pattern})"
                    )
                continue

            source_value = str(job.get("source", "") or "")
            target_value = str(job.get("target", "") or "")
            if not source_value or not target_value:
                errors.append(f"{self._job_display_name(job_name)}: 移行元ファイル名または移行先ファイル名が未設定です。")
                continue
            source_path = Path(source_value)
            target_path = Path(target_value)
            if not source_path.exists():
                errors.append(f"{self._job_display_name(job_name)}: 移行元CSVファイルが存在しません: {source_path}")
            if not target_path.exists():
                errors.append(f"{self._job_display_name(job_name)}: 移行先CSVファイルが存在しません: {target_path}")
        return errors

    def _export_sql_worker(self) -> None:
        try:
            export_sql_with_config(self.config_path, logger=self._threadsafe_log)
            self.root.after(0, lambda: self.status_var.set("SQL出力完了"))
        except Exception as exc:  # noqa: BLE001
            self.root.after(0, lambda: messagebox.showerror("SQL出力エラー", str(exc)))
            self.root.after(0, lambda: self.status_var.set("エラー"))
        finally:
            self.root.after(0, self._finish_run)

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
            self._queue_autosave()

    def _open_mapping_dialog(self, job_name: str, index: int | None = None) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{job_name} attribute_mappings")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        if job_name in {"document", "cabinet", "folder", "d2snapshot", "snapshot"}:
            source_headers = self._combined_known_attributes(job_name)
            target_headers = self._combined_known_attributes(job_name)
        else:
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
            self._queue_autosave()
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
        if job_name in MULTI_FILE_JOB_NAMES:
            scope_name = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
            if scope_name == "standard" or self._is_parent_scope(job_name, scope_name):
                if not messagebox.askyesno("確認", "選択した属性を下位タイプからも削除しますか？"):
                    return
                self._save_scope_state(job_name, scope_name=scope_name)
                self._propagate_scope_mapping_removal(job_name, dict(self.job_mapping_models[job_name][index]))
                self._save_and_reload_after_scope_propagation(job_name, "属性を削除しました。")
                return
        del self.job_mapping_models[job_name][index]
        self._refresh_mapping_view(job_name)
        self._queue_autosave()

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

    def _refresh_attribute_table(self, tree: ttk.Treeview, values: list[str]) -> None:
        tree.delete(*tree.get_children())
        for index, value in enumerate(values):
            tree.insert("", "end", iid=str(index), values=(value,))

    def _refresh_exclude_table(self, job_name: str) -> None:
        tree = self.job_exclude_views[job_name]
        if tree is None:
            return
        values = self.job_exclude_models[job_name]
        descriptions = getattr(self, "job_exclude_description_models", {}).get(job_name, {})
        tree.delete(*tree.get_children())
        for index, value in enumerate(values):
            tree.insert("", "end", iid=str(index), values=(value, descriptions.get(value, "")))

    @staticmethod
    def _attach_tree_scrollbars(parent: tk.Misc, tree: ttk.Treeview, row: int, column: int, columnspan: int = 1) -> None:
        yscroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        xscroll = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        yscroll.grid(row=row, column=column + columnspan, sticky="ns")
        xscroll.grid(row=row + 1, column=column, columnspan=columnspan, sticky="ew")

    @staticmethod
    def _bind_canvas_mousewheel(canvas: tk.Canvas) -> None:
        def on_mousewheel(event) -> str:
            delta = -1 * int(event.delta / 120) if event.delta else 0
            if delta:
                canvas.yview_scroll(delta, "units")
            return "break"

        def on_shift_mousewheel(event) -> str:
            delta = -1 * int(event.delta / 120) if event.delta else 0
            if delta:
                canvas.xview_scroll(delta, "units")
            return "break"

        canvas.bind("<Enter>", lambda _event: canvas.focus_set())
        canvas.bind("<MouseWheel>", on_mousewheel)
        canvas.bind("<Shift-MouseWheel>", on_shift_mousewheel)

    @staticmethod
    def _bind_select_all(tree: ttk.Treeview) -> None:
        def select_all(_event=None):
            children = tree.get_children()
            if children:
                tree.selection_set(children)
            return "break"

        tree.bind("<Control-a>", select_all)
        tree.bind("<Control-A>", select_all)

    def _selected_attribute_value(self, tree: ttk.Treeview, values: list[str]) -> str | None:
        selection = tree.selection()
        if not selection:
            return None
        index = int(selection[0])
        if 0 <= index < len(values):
            return values[index]
        return None

    def _move_attributes(self, job_name: str, source_kind: str, target_kind: str) -> None:
        source_values = self._attribute_model(job_name, source_kind)
        target_values = self._attribute_model(job_name, target_kind)
        source_view = self._attribute_view(job_name, source_kind)
        moved = [source_values[int(item_id)] for item_id in source_view.selection()]
        if not moved:
            return
        remaining = [value for value in source_values if value not in moved]
        updated_target = self._sorted_unique([*target_values, *moved])
        self._set_attribute_model(job_name, source_kind, remaining)
        self._set_attribute_model(job_name, target_kind, updated_target)
        self._refresh_attribute_table(self._attribute_view(job_name, source_kind), remaining)
        self._refresh_attribute_table(self._attribute_view(job_name, target_kind), updated_target)
        self._queue_autosave()

    def _move_all_attributes(self, job_name: str, source_kind: str, target_kind: str) -> None:
        source_values = list(self._attribute_model(job_name, source_kind))
        if not source_values:
            return
        target_values = self._attribute_model(job_name, target_kind)
        updated_target = self._sorted_unique([*target_values, *source_values])
        self._set_attribute_model(job_name, source_kind, [])
        self._set_attribute_model(job_name, target_kind, updated_target)
        self._refresh_attribute_table(self._attribute_view(job_name, source_kind), [])
        self._refresh_attribute_table(self._attribute_view(job_name, target_kind), updated_target)
        self._queue_autosave()

    def _attribute_model(self, job_name: str, kind: str) -> list[str]:
        if kind == "pool":
            return self.job_attribute_pool_models[job_name]
        if kind == "single":
            return self.job_single_attribute_models[job_name]
        if kind == "repeat":
            return self.job_repeat_attribute_models[job_name]
        if kind == "exclude":
            return self.job_exclude_models[job_name]
        if kind == "target_only":
            return self.job_target_only_models[job_name]
        raise ValueError(kind)

    def _set_attribute_model(self, job_name: str, kind: str, values: list[str]) -> None:
        if kind == "pool":
            self.job_attribute_pool_models[job_name] = values
        elif kind == "single":
            self.job_single_attribute_models[job_name] = values
        elif kind == "repeat":
            self.job_repeat_attribute_models[job_name] = values
        elif kind == "exclude":
            self.job_exclude_models[job_name] = values
            self.job_exclude_description_models[job_name] = {
                key: value
                for key, value in self.job_exclude_description_models.get(job_name, {}).items()
                if key in values
            }
        elif kind == "target_only":
            self.job_target_only_models[job_name] = values
        else:
            raise ValueError(kind)

    def _attribute_view(self, job_name: str, kind: str) -> ttk.Treeview:
        if kind == "pool":
            return self.job_attribute_pool_views[job_name]
        if kind == "single":
            return self.job_single_attribute_views[job_name]
        if kind == "repeat":
            return self.job_repeat_attribute_views[job_name]
        if kind == "exclude":
            return self.job_exclude_views[job_name]
        if kind == "target_only":
            return self.job_target_only_views[job_name]
        raise ValueError(kind)

    def _auto_assign_dump_attributes(self, job_name: str) -> None:
        classifications = self.job_dump_classifications.get(job_name, {})
        if not classifications:
            messagebox.showinfo("確認", "先に dump を読み込んでください。")
            return
        active_scope = self.job_active_scope_keys.get(job_name, "standard")
        standard_single: set[str] = set()
        standard_repeat: set[str] = set()
        if job_name in MULTI_FILE_JOB_NAMES and active_scope != "standard":
            standard_state = self.job_scope_states.get(job_name, {}).get("standard", self._build_scope_state([], [], [], {}, [], []))
            standard_single = set(standard_state["single"])
            standard_repeat = set(standard_state["repeat"])
        singles = list(self.job_single_attribute_models[job_name])
        repeats = list(self.job_repeat_attribute_models[job_name])
        pool = list(self.job_attribute_pool_models[job_name])
        for attr, attr_type in classifications.items():
            if attr in singles or attr in repeats:
                continue
            if job_name in MULTI_FILE_JOB_NAMES and active_scope != "standard" and (attr in standard_single or attr in standard_repeat):
                pool = [value for value in pool if value != attr]
                continue
            if attr_type == "repeat":
                repeats.append(attr)
            else:
                singles.append(attr)
            pool = [value for value in pool if value != attr]
        self.job_single_attribute_models[job_name] = self._sorted_unique(singles)
        self.job_repeat_attribute_models[job_name] = self._sorted_unique(repeats)
        self.job_attribute_pool_models[job_name] = self._sorted_unique(pool)
        self._refresh_attribute_table(self.job_single_attribute_views[job_name], self.job_single_attribute_models[job_name])
        self._refresh_attribute_table(self.job_repeat_attribute_views[job_name], self.job_repeat_attribute_models[job_name])
        self._refresh_attribute_table(self.job_attribute_pool_views[job_name], self.job_attribute_pool_models[job_name])
        self._queue_autosave()

    def _open_dump_dialog(self, job_name: str) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{self._job_display_name(job_name)} dump読込")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        text = tk.Text(dialog, height=24, width=100)
        text.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=8, pady=8)

        def load_dump() -> None:
            try:
                classifications = self._parse_documentum_dump(text.get("1.0", "end"))
            except ValueError as exc:
                messagebox.showerror("dump読込エラー", str(exc), parent=dialog)
                return
            self.job_dump_classifications[job_name] = classifications
            self.job_single_attribute_models[job_name] = []
            self.job_repeat_attribute_models[job_name] = []
            self._refresh_attribute_table(self.job_single_attribute_views[job_name], [])
            self._refresh_attribute_table(self.job_repeat_attribute_views[job_name], [])
            excluded_for_pool = self._excluded_attributes_for_dump_pool(job_name)
            pool = [attr for attr in classifications if attr not in excluded_for_pool]
            self.job_attribute_pool_models[job_name] = self._sorted_unique(pool)
            self._refresh_attribute_table(self.job_attribute_pool_views[job_name], self.job_attribute_pool_models[job_name])
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=1, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="dump読込", command=load_dump).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)

    @staticmethod
    def _parse_documentum_dump(dump_text: str) -> dict[str, str]:
        lines = dump_text.splitlines()
        started = False
        classifications: OrderedDict[str, str] = OrderedDict()
        for line in lines:
            stripped = line.strip()
            if not started:
                if stripped.upper() == "USER ATTRIBUTES":
                    started = True
                    continue
                if ":" in line and stripped:
                    started = True
                else:
                    continue
            if ":" not in line:
                continue
            before_colon = line.split(":", 1)[0]
            attr_type = "repeat" if "]" in before_colon else "single"
            if "]" in before_colon:
                before_colon = before_colon.split("[", 1)[0]
            attribute_name = before_colon.strip()
            if not attribute_name:
                continue
            classifications.setdefault(attribute_name, attr_type)
        if not classifications:
            raise ValueError("dump から属性を取得できませんでした。")
        return dict(classifications)

    def _open_attribute_picker(self, job_name: str, target_kind: str) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("属性追加")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        values = self._combined_known_attributes(job_name)
        selected_var = tk.StringVar()
        ttk.Label(dialog, text="属性名").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 8))
        if target_kind == "pool":
            ttk.Entry(dialog, textvariable=selected_var).grid(row=0, column=1, sticky="ew", padx=8, pady=(8, 8))
        else:
            def refresh_candidates() -> None:
                keyword = selected_var.get().strip().lower()
                if keyword:
                    filtered = [value for value in values if value.lower().startswith(keyword)]
                else:
                    filtered = list(values)
                combo["values"] = filtered

            combo = ttk.Combobox(dialog, textvariable=selected_var, values=values, width=50, postcommand=refresh_candidates)
            combo.grid(row=0, column=1, sticky="ew", padx=8, pady=(8, 8))
        description_var = tk.StringVar()
        if target_kind == "exclude":
            ttk.Label(dialog, text="説明").grid(row=1, column=0, sticky="w", padx=8, pady=(0, 8))
            ttk.Entry(dialog, textvariable=description_var).grid(row=1, column=1, sticky="ew", padx=8, pady=(0, 8))

        def add_value() -> None:
            value = selected_var.get().strip()
            if not value:
                messagebox.showinfo("確認", "属性名を入力してください。", parent=dialog)
                return
            if target_kind != "pool" and value not in values:
                messagebox.showinfo("確認", "候補に存在する属性のみ追加できます。", parent=dialog)
                return
            updated = self._sorted_unique([*self._attribute_model(job_name, target_kind), value])
            self._set_attribute_model(job_name, target_kind, updated)
            if target_kind == "exclude":
                description = description_var.get().strip()
                current = dict(getattr(self, "job_exclude_description_models", {}).get(job_name, {}))
                if description:
                    current[value] = description
                elif value not in current:
                    current[value] = ""
                getattr(self, "job_exclude_description_models")[job_name] = current
                self._refresh_exclude_table(job_name)
            else:
                self._refresh_attribute_table(self._attribute_view(job_name, target_kind), updated)
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        button_row = 2 if target_kind == "exclude" else 1
        buttons.grid(row=button_row, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="追加", command=add_value).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)
        self._center_dialog(dialog)

    def _edit_selected_exclude_attribute(self, job_name: str) -> None:
        view = self.job_exclude_views[job_name]
        selection = view.selection()
        if not selection:
            messagebox.showinfo("確認", "編集する属性を選択してください。")
            return
        index = int(selection[0])
        values = self.job_exclude_models[job_name]
        if not (0 <= index < len(values)):
            return
        attribute_name = values[index]
        current_description = getattr(self, "job_exclude_description_models", {}).get(job_name, {}).get(attribute_name, "")

        dialog = tk.Toplevel(self.root)
        dialog.title("比較対象外説明編集")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)

        description_var = tk.StringVar(value=current_description)
        ttk.Label(dialog, text="属性名").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 8))
        ttk.Label(dialog, text=attribute_name).grid(row=0, column=1, sticky="w", padx=8, pady=(8, 8))
        ttk.Label(dialog, text="説明").grid(row=1, column=0, sticky="w", padx=8, pady=(0, 8))
        ttk.Entry(dialog, textvariable=description_var).grid(row=1, column=1, sticky="ew", padx=8, pady=(0, 8))

        def save_description() -> None:
            descriptions = dict(getattr(self, "job_exclude_description_models", {}).get(job_name, {}))
            descriptions[attribute_name] = description_var.get().strip()
            self.job_exclude_description_models[job_name] = descriptions
            self._refresh_exclude_table(job_name)
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=2, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="保存", command=save_description).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)
        self._center_dialog(dialog)

    def _remove_selected_attribute(self, job_name: str, target_kind: str) -> None:
        view = self._attribute_view(job_name, target_kind)
        values = self._attribute_model(job_name, target_kind)
        selected = [values[int(item_id)] for item_id in view.selection()]
        if not selected:
            return
        if target_kind in {"exclude", "target_only"} and job_name in MULTI_FILE_JOB_NAMES:
            scope_name = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
            if scope_name == "standard" or self._is_parent_scope(job_name, scope_name):
                if not messagebox.askyesno("確認", "選択した属性を下位タイプからも削除しますか？"):
                    return
                self._save_scope_state(job_name, scope_name=scope_name)
                self._propagate_scope_attribute_removal(job_name, target_kind, selected)
                self._save_and_reload_after_scope_propagation(job_name, "属性を削除しました。")
                return
        updated = [value for value in values if value not in selected]
        self._set_attribute_model(job_name, target_kind, updated)
        if target_kind == "exclude":
            self._refresh_exclude_table(job_name)
        else:
            if target_kind == "exclude":
                self._refresh_exclude_table(job_name)
            else:
                self._refresh_attribute_table(view, updated)
        self._queue_autosave()

    def _center_dialog(self, dialog: tk.Toplevel) -> None:
        dialog.update_idletasks()
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_width = self.root.winfo_width()
        root_height = self.root.winfo_height()
        dialog_width = dialog.winfo_width()
        dialog_height = dialog.winfo_height()
        pos_x = root_x + max((root_width - dialog_width) // 2, 0)
        pos_y = root_y + max((root_height - dialog_height) // 2, 0)
        dialog.geometry(f"+{pos_x}+{pos_y}")

    def _excluded_attributes_for_dump_pool(self, job_name: str) -> set[str]:
        excluded: set[str] = set()
        if job_name not in MULTI_FILE_JOB_NAMES:
            return excluded
        active_scope = self.job_active_scope_keys.get(job_name, "standard")
        if active_scope == "standard":
            return excluded
        standard_state = self.job_scope_states.get(job_name, {}).get("standard", self._build_scope_state([], [], [], {}, [], []))
        excluded.update(standard_state["single"])
        excluded.update(standard_state["repeat"])
        for scope_name, state in self.job_scope_states.get(job_name, {}).items():
            if scope_name in {"standard", active_scope}:
                continue
            if state.get("use_as_parent", False):
                excluded.update(state["single"])
                excluded.update(state["repeat"])
                break
        return excluded

    def _combined_known_attributes(self, job_name: str) -> list[str]:
        return self._ordered_unique(
            [
                *self.job_single_attribute_models.get(job_name, []),
                *self.job_repeat_attribute_models.get(job_name, []),
                *self.job_attribute_pool_models.get(job_name, []),
                *self.job_target_only_models.get(job_name, []),
                *self.standard_attribute_models.get(job_name, []),
            ]
        )

    def _load_standard_attribute_models(self) -> None:
        raw = (((self.config_data.get("global") or {}).get("standard_definitions")) or {})
        for job_name in JOB_NAMES:
            item = raw.get(job_name, {}) or {}
            self.standard_type_name_models[job_name] = str(item.get("standard_type_name", "") or "")
            self.standard_sql_object_name_models[job_name] = str(item.get("sql_object_name", "") or "")
            self.standard_attribute_models[job_name] = self._sorted_unique(
                [*list(item.get("single_attributes", []) or []), *list(item.get("repeat_attributes", []) or [])]
            )

    def _save_standard_attribute_models(self) -> None:
        pass

    def _load_scope_models(self) -> None:
        self.job_scope_states = {job_name: {} for job_name in JOB_NAMES}
        self.job_scope_inherited_states = {job_name: {} for job_name in JOB_NAMES}
        global_defs = (((self.config_data.get("global") or {}).get("standard_definitions")) or {})
        type_overrides = self.config_data.get("type_overrides", {}) or {}
        job_overrides = self.config_data.get("job_overrides", {}) or {}
        for job_name in JOB_NAMES:
            standard = global_defs.get(job_name, {}) or {}
            self.job_scope_states[job_name]["standard"] = self._build_scope_state(
                standard.get("single_attributes", []),
                standard.get("repeat_attributes", []),
                standard.get("exclude_attributes", []),
                standard.get("exclude_attribute_details", {}),
                standard.get("attribute_mappings", []),
                standard.get("target_only_attributes", []),
            )
            self.job_scope_inherited_states[job_name]["standard"] = self._build_scope_state([], [], [], {}, [], [])
            if job_name in MULTI_FILE_JOB_NAMES:
                parent_scope_name = self._parent_scope_name_from_raw_overrides(type_overrides.get(job_name, {}) or {})
                for object_type, item in (type_overrides.get(job_name, {}) or {}).items():
                    standard_excludes = list(standard.get("exclude_attributes", []) or [])
                    standard_exclude_details = dict(standard.get("exclude_attribute_details", {}) or {})
                    standard_mappings = list(standard.get("attribute_mappings", []) or [])
                    inherited_target_only = self._inherited_target_only_from_raw(
                        standard,
                        type_overrides.get(job_name, {}) or {},
                        object_type,
                        parent_scope_name,
                    )
                    inherited = self._build_scope_state(
                        standard.get("single_attributes", []),
                        standard.get("repeat_attributes", []),
                        standard_excludes,
                        standard_exclude_details,
                        standard_mappings,
                        inherited_target_only,
                    )
                    self.job_scope_inherited_states[job_name][object_type] = inherited
                    self.job_scope_states[job_name][object_type] = self._build_scope_state(
                        item.get("custom_single_attributes", []),
                        item.get("custom_repeat_attributes", []),
                        item.get("exclude_attributes", standard_excludes),
                        item.get("exclude_attribute_details", standard_exclude_details),
                        item.get("attribute_mappings", standard_mappings),
                        item.get("target_only_attributes", inherited_target_only),
                        bool(item.get("use_as_parent", False)),
                    )
            else:
                item = job_overrides.get(job_name, {}) or {}
                standard_excludes = list(standard.get("exclude_attributes", []) or [])
                standard_exclude_details = dict(standard.get("exclude_attribute_details", {}) or {})
                standard_mappings = list(standard.get("attribute_mappings", []) or [])
                standard_target_only = list(standard.get("target_only_attributes", []) or [])
                self.job_scope_inherited_states[job_name]["job_override"] = self._build_scope_state(
                    standard.get("single_attributes", []),
                    standard.get("repeat_attributes", []),
                    standard_excludes,
                    standard_exclude_details,
                    standard_mappings,
                    standard_target_only,
                )
                self.job_scope_states[job_name]["job_override"] = self._build_scope_state(
                    item.get("custom_single_attributes", []),
                    item.get("custom_repeat_attributes", []),
                    item.get("exclude_attributes", standard_excludes),
                    item.get("exclude_attribute_details", standard_exclude_details),
                    item.get("attribute_mappings", standard_mappings),
                    item.get("target_only_attributes", standard_target_only),
                    bool(item.get("use_as_parent", False)),
                )

    def _save_scope_models(self) -> None:
        global_data = self.config_data.setdefault("global", {})
        standard_definitions: dict[str, dict] = {}
        type_overrides: dict[str, dict] = {}
        job_overrides: dict[str, dict] = {}
        for job_name in JOB_NAMES:
            states = self.job_scope_states.get(job_name, {})
            standard_state = states.get("standard", self._build_scope_state([], [], [], {}, [], []))
            standard_definitions[job_name] = {
                "standard_type_name": self.standard_type_name_models.get(job_name, "").strip() or None,
                "sql_object_name": self.standard_sql_object_name_models.get(job_name, "").strip() or None,
                "single_attributes": list(standard_state["single"]),
                "repeat_attributes": list(standard_state["repeat"]),
                "exclude_attributes": list(standard_state["exclude"]),
                "exclude_attribute_details": self._filtered_exclude_descriptions(standard_state["exclude"], standard_state.get("exclude_details", {})),
                "attribute_mappings": list(standard_state["mappings"]),
                "target_only_attributes": list(standard_state.get("target_only", [])),
            }
            if job_name in MULTI_FILE_JOB_NAMES:
                overrides = {}
                for scope_name, state in states.items():
                    if scope_name == "standard":
                        continue
                    overrides[scope_name] = {
                        "custom_single_attributes": list(state["single"]),
                        "custom_repeat_attributes": list(state["repeat"]),
                        "exclude_attributes": list(state["exclude"]),
                        "exclude_attribute_details": self._filtered_exclude_descriptions(state["exclude"], state.get("exclude_details", {})),
                        "attribute_mappings": list(state["mappings"]),
                        "target_only_attributes": list(state.get("target_only", [])),
                        "use_as_parent": bool(state.get("use_as_parent", False)),
                    }
                if overrides:
                    type_overrides[job_name] = overrides
            else:
                state = states.get("job_override")
                if state and any(state[key] for key in ("single", "repeat", "exclude", "mappings", "target_only")):
                    job_overrides[job_name] = {
                        "custom_single_attributes": list(state["single"]),
                        "custom_repeat_attributes": list(state["repeat"]),
                        "exclude_attributes": list(state["exclude"]),
                        "exclude_attribute_details": self._filtered_exclude_descriptions(state["exclude"], state.get("exclude_details", {})),
                        "attribute_mappings": list(state["mappings"]),
                        "target_only_attributes": list(state.get("target_only", [])),
                        "use_as_parent": bool(state.get("use_as_parent", False)),
                    }
        global_data["standard_definitions"] = standard_definitions
        self.config_data["type_overrides"] = type_overrides
        self.config_data["job_overrides"] = job_overrides
        global_data.pop("standard_attributes", None)
        if "global" in self.config_data:
            self.config_data["global"].pop("defaults", None)

    @staticmethod
    def _build_scope_state(
        single: list[str],
        repeat: list[str],
        exclude: list[str],
        exclude_details: dict[str, str],
        mappings: list[dict],
        target_only: list[str],
        use_as_parent: bool = False,
    ) -> dict[str, list | dict]:
        return {
            "single": list(single or []),
            "repeat": list(repeat or []),
            "exclude": list(exclude or []),
            "exclude_details": {str(key): str(value or "") for key, value in dict(exclude_details or {}).items() if str(key) in list(exclude or [])},
            "mappings": [dict(item) for item in mappings or []],
            "target_only": list(target_only or []),
            "pool": [],
            "dump_classifications": {},
            "use_as_parent": use_as_parent,
        }

    def _build_custom_scope_state_from_standard(self, job_name: str) -> dict[str, list | dict]:
        standard = self.job_scope_states.get(job_name, {}).get("standard", self._build_scope_state([], [], [], {}, [], []))
        return self._build_scope_state([], [], list(standard["exclude"]), dict(standard.get("exclude_details", {})), list(standard["mappings"]), self._inherited_target_only_values(job_name))

    @staticmethod
    def _parent_scope_name_from_raw_overrides(overrides: dict[str, dict]) -> str | None:
        for object_type, item in overrides.items():
            if bool((item or {}).get("use_as_parent", False)):
                return object_type
        return None

    @staticmethod
    def _inherited_target_only_from_raw(
        standard: dict,
        overrides: dict[str, dict],
        object_type: str,
        parent_scope_name: str | None,
    ) -> list[str]:
        values = list((standard or {}).get("target_only_attributes", []) or [])
        if parent_scope_name and object_type != parent_scope_name:
            values.extend(list(((overrides.get(parent_scope_name) or {}).get("target_only_attributes", [])) or []))
        return ComparisonToolApp._sorted_unique(values)

    def _inherited_target_only_values(self, job_name: str, scope_name: str | None = None) -> list[str]:
        standard = self.job_scope_states.get(job_name, {}).get("standard", {})
        values = list((standard or {}).get("target_only", []) or [])
        scope_keys = getattr(self, "job_active_scope_keys", {})
        scope_name = scope_name or scope_keys.get(job_name, "standard")
        if scope_name == "standard":
            return self._sorted_unique(values)
        parent_scope_name = None
        for object_type, state in self.job_scope_states.get(job_name, {}).items():
            if object_type == "standard":
                continue
            if bool(state.get("use_as_parent", False)):
                parent_scope_name = object_type
                break
        if parent_scope_name and scope_name != parent_scope_name:
            values.extend(list((self.job_scope_states.get(job_name, {}).get(parent_scope_name, {}) or {}).get("target_only", []) or []))
        return self._sorted_unique(values)

    def _effective_target_only_values(self, job_name: str, scope_name: str, state: dict[str, list | dict]) -> list[str]:
        if scope_name == "standard":
            return self._sorted_unique(list(state.get("target_only", [])))
        return self._sorted_unique([*self._inherited_target_only_values(job_name, scope_name), *list(state.get("target_only", []))])

    def _configure_scope_selector(self, job_name: str) -> None:
        selector = self.job_scope_selectors.get(job_name)
        if selector is None:
            return
        previous_key = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        scopes = list(self.job_scope_states.get(job_name, {}).keys())
        display_map = {
            scope: self._scope_display_name(scope, bool(self.job_scope_states.get(job_name, {}).get(scope, {}).get("use_as_parent", False)))
            for scope in scopes
        }
        self.job_scope_value_maps[job_name] = {display: scope for scope, display in display_map.items()}
        selector["values"] = list(display_map.values())
        selected_display = display_map.get(previous_key)
        if selected_display:
            self.job_scope_vars[job_name].set(selected_display)
        elif scopes:
            self.job_scope_vars[job_name].set(display_map.get(scopes[0], "標準"))
        else:
            self.job_scope_vars[job_name].set("標準")
        self.job_active_scope_keys[job_name] = self._selected_scope_key(job_name)
        self._refresh_parent_scope_control(job_name)

    def _on_scope_selected(self, job_name: str) -> None:
        previous_scope = self.job_active_scope_keys.get(job_name, "standard")
        self._save_scope_state(job_name, scope_name=previous_scope)
        next_scope = self._selected_scope_key(job_name)
        self.job_active_scope_keys[job_name] = next_scope
        self._load_scope_into_views(job_name, next_scope)
        self._refresh_parent_scope_control(job_name)
        self._queue_autosave()

    def _toggle_parent_scope(self, job_name: str) -> None:
        if job_name not in MULTI_FILE_JOB_NAMES:
            return
        scope_name = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        if scope_name == "standard":
            self._refresh_parent_scope_control(job_name)
            return
        enabled = bool(self.job_parent_scope_vars[job_name].get())
        for name, state in self.job_scope_states.get(job_name, {}).items():
            if name == "standard":
                continue
            state["use_as_parent"] = False
            self.job_scope_states[job_name].setdefault(scope_name, self._build_scope_state([], [], [], {}, [], []))["use_as_parent"] = enabled
        self._configure_scope_selector(job_name)
        self.job_scope_vars[job_name].set(self._scope_display_name(scope_name))
        self._refresh_parent_scope_control(job_name)
        self._queue_autosave()

    def _refresh_parent_scope_control(self, job_name: str) -> None:
        check = getattr(self, "job_parent_scope_checks", {}).get(job_name)
        var = getattr(self, "job_parent_scope_vars", {}).get(job_name)
        if check is None or var is None:
            return
        scope_name = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        is_custom_scope = scope_name != "standard"
        use_as_parent = bool(self.job_scope_states.get(job_name, {}).get(scope_name, {}).get("use_as_parent", False))
        var.set(use_as_parent)
        check.configure(state="normal" if is_custom_scope else "disabled")

    def _open_add_custom_type_dialog(self, job_name: str) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("カスタムタイプ追加")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        value_var = tk.StringVar()
        ttk.Label(dialog, text="タイプ名").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(dialog, textvariable=value_var).grid(row=0, column=1, sticky="ew", padx=8, pady=8)

        def add_type() -> None:
            type_name = value_var.get().strip()
            if not type_name:
                messagebox.showinfo("確認", "タイプ名を入力してください。", parent=dialog)
                return
            if type_name == "standard":
                messagebox.showinfo("確認", "standard は予約済みです。別のタイプ名を入力してください。", parent=dialog)
                return
            states = self.job_scope_states.setdefault(job_name, {})
            if type_name in states:
                messagebox.showinfo("確認", "同名のタイプが既に存在します。", parent=dialog)
                return
            self._save_scope_state(job_name)
            standard = states.get("standard", self._build_scope_state([], [], [], {}, [], []))
            self.job_scope_inherited_states.setdefault(job_name, {})[type_name] = self._build_scope_state(
                standard["single"],
                standard["repeat"],
                standard["exclude"],
                standard.get("exclude_details", {}),
                standard["mappings"],
                standard.get("target_only", []),
            )
            states[type_name] = self._build_custom_scope_state_from_standard(job_name)
            self._configure_scope_selector(job_name)
            self.job_scope_vars[job_name].set(
                self._scope_display_name(type_name, bool(states[type_name].get("use_as_parent", False)))
            )
            self._load_scope_into_views(job_name, type_name)
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=1, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="追加", command=add_type).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)

    def _open_copy_custom_type_dialog(self, job_name: str) -> None:
        current_scope = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        if current_scope == "standard":
            messagebox.showinfo("確認", "コピー先としてカスタムタイプを選択してください。")
            return
        source_candidates = [
            scope_name
            for scope_name in self.job_scope_states.get(job_name, {})
            if scope_name not in {"standard", current_scope}
        ]
        if not source_candidates:
            messagebox.showinfo("確認", "コピー元にできるカスタムタイプがありません。")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("カスタムタイプ属性コピー")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        source_var = tk.StringVar(value=source_candidates[0])
        ttk.Label(dialog, text="コピー元").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Combobox(dialog, textvariable=source_var, values=source_candidates, state="readonly", width=28).grid(
            row=0, column=1, sticky="ew", padx=8, pady=8
        )

        def copy_attributes() -> None:
            source_scope = source_var.get().strip()
            if not source_scope:
                messagebox.showinfo("確認", "コピー元を選択してください。", parent=dialog)
                return
            self._save_scope_state(job_name)
            if not self._copy_custom_type_attributes(job_name, source_scope, current_scope):
                messagebox.showerror("コピーエラー", "コピー元またはコピー先のタイプが見つかりません。", parent=dialog)
                return
            self._load_scope_into_views(job_name, current_scope)
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=1, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="コピー", command=copy_attributes).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)

    def _copy_custom_type_attributes(self, job_name: str, source_scope: str, target_scope: str) -> bool:
        source_state = self.job_scope_states.get(job_name, {}).get(source_scope)
        target_state = self.job_scope_states.get(job_name, {}).get(target_scope)
        if source_state is None or target_state is None:
            return False
        target_state["single"] = self._sorted_unique(list(source_state.get("single", [])))
        target_state["repeat"] = self._sorted_unique(list(source_state.get("repeat", [])))
        return True

    def _save_current_scope_states(self) -> None:
        for job_name in JOB_NAMES:
            self._save_scope_state(job_name)

    def _save_scope_state(self, job_name: str, scope_name: str | None = None) -> None:
        default_scope = "standard" if job_name in MULTI_FILE_JOB_NAMES else "job_override"
        scope_name = scope_name or self.job_active_scope_keys.get(job_name) or self._selected_scope_key(job_name, default_scope)
        if not scope_name:
            return
        if not hasattr(self, "job_exclude_description_models"):
            self.job_exclude_description_models = {}
        self.job_scope_states.setdefault(job_name, {})[scope_name] = {
            "single": list(self.job_single_attribute_models.get(job_name, [])),
            "repeat": list(self.job_repeat_attribute_models.get(job_name, [])),
            "exclude": list(self.job_exclude_models.get(job_name, [])),
            "exclude_details": self._filtered_exclude_descriptions(
                self.job_exclude_models.get(job_name, []),
                getattr(self, "job_exclude_description_models", {}).get(job_name, {}),
            ),
            "mappings": [dict(item) for item in self.job_mapping_models.get(job_name, [])],
            "target_only": list(self.job_target_only_models.get(job_name, [])),
            "pool": list(self.job_attribute_pool_models.get(job_name, [])),
            "dump_classifications": dict(self.job_dump_classifications.get(job_name, {})),
            "use_as_parent": bool(self.job_scope_states.get(job_name, {}).get(scope_name, {}).get("use_as_parent", False)),
        }

    def _load_scope_into_views(self, job_name: str, scope_name: str) -> None:
        state = self.job_scope_states.get(job_name, {}).get(scope_name, self._build_scope_state([], [], [], {}, [], []))
        if not hasattr(self, "job_exclude_description_models"):
            self.job_exclude_description_models = {}
        self.job_active_scope_keys[job_name] = scope_name
        self.job_single_attribute_models[job_name] = self._sorted_unique(list(state["single"]))
        self.job_repeat_attribute_models[job_name] = self._sorted_unique(list(state["repeat"]))
        self.job_exclude_models[job_name] = self._sorted_unique(list(state["exclude"]))
        self.job_exclude_description_models[job_name] = self._filtered_exclude_descriptions(self.job_exclude_models[job_name], state.get("exclude_details", {}))
        self.job_target_only_models[job_name] = self._effective_target_only_values(job_name, scope_name, state)
        self.job_mapping_models[job_name] = [dict(item) for item in state["mappings"]]
        self.job_attribute_pool_models[job_name] = self._sorted_unique(list(state.get("pool", [])))
        self.job_dump_classifications[job_name] = dict(state.get("dump_classifications", {}))
        self._refresh_attribute_table(self.job_single_attribute_views[job_name], self.job_single_attribute_models[job_name])
        self._refresh_attribute_table(self.job_repeat_attribute_views[job_name], self.job_repeat_attribute_models[job_name])
        self._refresh_exclude_table(job_name)
        self._refresh_attribute_table(self.job_target_only_views[job_name], self.job_target_only_models[job_name])
        self._refresh_attribute_table(self.job_attribute_pool_views[job_name], self.job_attribute_pool_models[job_name])
        self._refresh_mapping_view(job_name)
        self._refresh_propagate_buttons(job_name, scope_name)

    def _selected_scope_key(self, job_name: str, default: str = "standard") -> str:
        scope_var = self.job_scope_vars.get(job_name)
        display = scope_var.get() if scope_var is not None else self._scope_display_name(default)
        return self.job_scope_value_maps.get(job_name, {}).get(display, default)

    @staticmethod
    def _scope_display_name(scope_name: str, use_as_parent: bool = False) -> str:
        if scope_name == "standard":
            return "標準"
        return f"{scope_name} [親]" if use_as_parent else scope_name

    @staticmethod
    def _filtered_exclude_descriptions(attributes: list[str], descriptions: dict[str, str]) -> dict[str, str]:
        valid = set(attributes or [])
        return {
            str(key): str(value or "")
            for key, value in dict(descriptions or {}).items()
            if str(key) in valid
        }

    @staticmethod
    def _merge_exclude_descriptions(existing: dict[str, str], additions: dict[str, str], allowed_names: list[str]) -> dict[str, str]:
        merged = dict(existing or {})
        for name in allowed_names or []:
            if name in merged:
                continue
            if name in additions:
                merged[name] = str(additions.get(name, "") or "")
        return merged

    def _refresh_propagate_buttons(self, job_name: str, scope_name: str) -> None:
        visible = job_name in MULTI_FILE_JOB_NAMES and (scope_name == "standard" or self._is_parent_scope(job_name, scope_name))
        for kind in ("exclude", "mappings", "target_only"):
            button = getattr(self, "job_propagate_buttons", {}).get((job_name, kind))
            if button is None:
                continue
            if visible:
                button.grid()
            else:
                button.grid_remove()

    def _is_parent_scope(self, job_name: str, scope_name: str) -> bool:
        if scope_name == "standard":
            return False
        return bool(self.job_scope_states.get(job_name, {}).get(scope_name, {}).get("use_as_parent", False))

    def _find_parent_scope(self, job_name: str) -> str | None:
        for scope_name, state in self.job_scope_states.get(job_name, {}).items():
            if scope_name == "standard":
                continue
            if bool(state.get("use_as_parent", False)):
                return scope_name
        return None

    def _propagate_scope_attributes(self, job_name: str, target_kind: str) -> None:
        scope_name = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        labels = {
            "exclude": "比較対象外一覧",
            "mappings": "マッピング一覧",
            "target_only": "移行先での追加属性一覧",
        }
        if not messagebox.askyesno("確認", f"下位タイプに「{labels[target_kind]}」の属性をコピーしますか？すでにある場合は追加されません。"):
            return
        self._save_scope_state(job_name, scope_name=scope_name)
        if target_kind == "mappings":
            self._propagate_scope_mappings(job_name, scope_name)
        else:
            self._propagate_scope_list_values(job_name, scope_name, target_kind)
        self._save_and_reload_after_scope_propagation(job_name, "属性をコピーしました。")

    def _propagate_scope_list_values(self, job_name: str, scope_name: str, target_kind: str) -> None:
        states = self.job_scope_states.get(job_name, {})
        source_values = list((states.get(scope_name) or {}).get(target_kind, []) or [])
        source_descriptions = dict((states.get(scope_name) or {}).get("exclude_details", {}) or {}) if target_kind == "exclude" else {}
        parent_scope = self._find_parent_scope(job_name)
        if scope_name == "standard":
            if parent_scope:
                parent_state = states.get(parent_scope)
                if parent_state is not None:
                    parent_state[target_kind] = self._sorted_unique([*list(parent_state.get(target_kind, [])), *source_values])
                    if target_kind == "exclude":
                        parent_state["exclude_details"] = self._merge_exclude_descriptions(
                            parent_state.get("exclude_details", {}),
                            source_descriptions,
                            source_values,
                        )
            for child_scope, child_state in states.items():
                if child_scope in {"standard", parent_scope}:
                    continue
                child_state[target_kind] = self._sorted_unique([*list(child_state.get(target_kind, [])), *source_values])
                if target_kind == "exclude":
                    child_state["exclude_details"] = self._merge_exclude_descriptions(
                        child_state.get("exclude_details", {}),
                        source_descriptions,
                        source_values,
                    )
            return
        for child_scope, child_state in states.items():
            if child_scope in {"standard", scope_name}:
                continue
            child_state[target_kind] = self._sorted_unique([*list(child_state.get(target_kind, [])), *source_values])
            if target_kind == "exclude":
                child_state["exclude_details"] = self._merge_exclude_descriptions(
                    child_state.get("exclude_details", {}),
                    source_descriptions,
                    source_values,
                )

    def _propagate_scope_attribute_removal(self, job_name: str, target_kind: str, selected: list[str]) -> None:
        states = self.job_scope_states.get(job_name, {})
        scope_name = getattr(self, "job_active_scope_keys", {}).get(job_name, "standard")
        target_scopes: list[str] = [scope_name]
        if scope_name == "standard":
            parent_scope = self._find_parent_scope(job_name)
            if parent_scope:
                target_scopes.append(parent_scope)
            target_scopes.extend(scope for scope in states if scope not in {"standard", parent_scope})
        else:
            target_scopes.extend(scope for scope in states if scope not in {"standard", scope_name})
        for target_scope in target_scopes:
            state = states.get(target_scope)
            if state is None:
                continue
            state[target_kind] = [value for value in list(state.get(target_kind, [])) if value not in selected]
            if target_kind == "exclude":
                details = dict(state.get("exclude_details", {}) or {})
                for value in selected:
                    details.pop(value, None)
                state["exclude_details"] = details

    @staticmethod
    def _mapping_propagation_identity(item: dict) -> tuple[str, str]:
        source = str(item.get("source", "") or "")
        if item.get("target"):
            return source, str(item.get("target", "") or "")
        return source, "|".join(str(value) for value in list(item.get("target_candidates", [])) if value)

    def _merge_propagated_mappings(self, existing: list[dict], additions: list[dict]) -> list[dict]:
        merged = [dict(item) for item in existing or []]
        existing_keys = {self._mapping_propagation_identity(item) for item in merged}
        for item in additions or []:
            key = self._mapping_propagation_identity(item)
            if key in existing_keys:
                continue
            merged.append(dict(item))
            existing_keys.add(key)
        return merged

    def _propagate_scope_mappings(self, job_name: str, scope_name: str) -> None:
        states = self.job_scope_states.get(job_name, {})
        source_values = [dict(item) for item in (states.get(scope_name) or {}).get("mappings", [])]
        parent_scope = self._find_parent_scope(job_name)
        if scope_name == "standard":
            if parent_scope:
                parent_state = states.get(parent_scope)
                if parent_state is not None:
                    parent_state["mappings"] = self._merge_propagated_mappings(parent_state.get("mappings", []), source_values)
            for child_scope, child_state in states.items():
                if child_scope in {"standard", parent_scope}:
                    continue
                child_state["mappings"] = self._merge_propagated_mappings(child_state.get("mappings", []), source_values)
            return
        for child_scope, child_state in states.items():
            if child_scope in {"standard", scope_name}:
                continue
            child_state["mappings"] = self._merge_propagated_mappings(child_state.get("mappings", []), source_values)

    def _propagate_scope_mapping_removal(self, job_name: str, mapping_item: dict) -> None:
        states = self.job_scope_states.get(job_name, {})
        scope_name = getattr(self, "job_active_scope_keys", {}).get(job_name, "standard")
        target_scopes: list[str] = [scope_name]
        if scope_name == "standard":
            parent_scope = self._find_parent_scope(job_name)
            if parent_scope:
                target_scopes.append(parent_scope)
            target_scopes.extend(scope for scope in states if scope not in {"standard", parent_scope})
        else:
            target_scopes.extend(scope for scope in states if scope not in {"standard", scope_name})
        removal_key = self._mapping_propagation_identity(mapping_item)
        for target_scope in target_scopes:
            state = states.get(target_scope)
            if state is None:
                continue
            state["mappings"] = [dict(item) for item in list(state.get("mappings", [])) if self._mapping_propagation_identity(item) != removal_key]

    def _save_and_reload_after_scope_propagation(self, job_name: str, message: str) -> None:
        active_scope = self.job_active_scope_keys.get(job_name, self._selected_scope_key(job_name))
        self._load_scope_into_views(job_name, active_scope)
        self.save_config(self.config_path, announce=False)
        messagebox.showinfo("確認", message)

    def _refresh_standard_attribute_view(self) -> None:
        if self.standard_attribute_view is None:
            return
        current_job = self._job_name_from_display_name(self.standard_attribute_type_var.get())
        self.standard_attribute_active_job = current_job
        self.standard_type_name_var.set(self.standard_type_name_models.get(current_job, ""))
        self.standard_sql_object_name_var.set(self.standard_sql_object_name_models.get(current_job, ""))
        values = self.standard_attribute_models.get(current_job, [])
        self._refresh_attribute_table(self.standard_attribute_view, values)

    def _on_standard_attribute_job_changed(self) -> None:
        self.standard_type_name_models[self.standard_attribute_active_job] = self.standard_type_name_var.get().strip()
        self.standard_sql_object_name_models[self.standard_attribute_active_job] = self.standard_sql_object_name_var.get().strip()
        self._refresh_standard_attribute_view()
        self._queue_autosave()

    def _add_standard_attribute(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("標準属性追加")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.columnconfigure(1, weight=1)
        value_var = tk.StringVar()
        ttk.Label(dialog, text="属性名").grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Entry(dialog, textvariable=value_var).grid(row=0, column=1, sticky="ew", padx=8, pady=8)

        def add_value() -> None:
            value = value_var.get().strip()
            if not value:
                messagebox.showinfo("確認", "属性名を入力してください。", parent=dialog)
                return
            job_name = self._job_name_from_display_name(self.standard_attribute_type_var.get())
            self.standard_attribute_models[job_name] = self._sorted_unique([*self.standard_attribute_models.get(job_name, []), value])
            self._refresh_standard_attribute_view()
            self._queue_autosave()
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=1, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="追加", command=add_value).grid(row=0, column=0, padx=(0, 4))
        ttk.Button(buttons, text="キャンセル", command=dialog.destroy).grid(row=0, column=1)

    def _remove_standard_attribute(self) -> None:
        if self.standard_attribute_view is None:
            return
        job_name = self._job_name_from_display_name(self.standard_attribute_type_var.get())
        values = self.standard_attribute_models.get(job_name, [])
        selected = [values[int(item_id)] for item_id in self.standard_attribute_view.selection()]
        if not selected:
            return
        self.standard_attribute_models[job_name] = [value for value in values if value not in selected]
        self._refresh_standard_attribute_view()
        self._queue_autosave()

    @staticmethod
    def _ordered_unique(values: list[str]) -> list[str]:
        return [value for value in OrderedDict.fromkeys(v for v in values if v).keys()]

    @staticmethod
    def _sorted_unique(values: list[str]) -> list[str]:
        return sorted(ComparisonToolApp._ordered_unique(values), key=str.lower)

    def _job_defaults(self, job_name: str) -> dict:
        return (((self.config_data.get("global") or {}).get("defaults") or {}).get(job_name) or {})

    def _load_effective_config_data(self, path: Path) -> dict:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if path.name != LOCAL_CONFIG_NAME:
            return data
        base_path = path.parent / BASE_CONFIG_NAME
        if not base_path.exists() and path.parent.name != CONFIG_DIR:
            candidate = path.parent / CONFIG_DIR / BASE_CONFIG_NAME
            if candidate.exists():
                base_path = candidate
        if not base_path.exists():
            return data
        base_data = yaml.safe_load(base_path.read_text(encoding="utf-8")) or {}
        return self._deep_merge_dicts(base_data, data)

    def _load_config_parts(self, path: Path) -> tuple[Path | None, Path | None, dict, dict, dict]:
        if path.name == LOCAL_CONFIG_NAME:
            local_path = path
            base_path = path.parent / BASE_CONFIG_NAME
            base_data = yaml.safe_load(base_path.read_text(encoding="utf-8")) if base_path.exists() else {}
            local_data = yaml.safe_load(local_path.read_text(encoding="utf-8")) if local_path.exists() else {}
            merged = self._deep_merge_dicts(base_data or {}, local_data or {})
            return base_path, local_path, base_data or {}, local_data or {}, merged
        if path.name == BASE_CONFIG_NAME:
            base_path = path
            local_path = path.with_name(LOCAL_CONFIG_NAME)
            base_data = yaml.safe_load(base_path.read_text(encoding="utf-8")) if base_path.exists() else {}
            local_data = yaml.safe_load(local_path.read_text(encoding="utf-8")) if local_path.exists() else {}
            merged = self._deep_merge_dicts(base_data or {}, local_data or {})
            return base_path, local_path, base_data or {}, local_data or {}, merged
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        return None, None, {}, {}, data or {}

    def _save_split_config_files(self) -> None:
        base_data = copy.deepcopy(self.base_config_data or {})
        local_data = copy.deepcopy(self.local_config_data or {})

        merged_global = (self.config_data.get("global") or {})
        merged_output = (self.config_data.get("output") or {})
        merged_sql_export = (self.config_data.get("sql_export") or {})
        merged_jobs = list(self.config_data.get("comparison_jobs", []) or [])

        base_global = base_data.setdefault("global", {})
        if "normalize" in merged_global:
            base_global["normalize"] = copy.deepcopy(merged_global.get("normalize") or {})
        base_global["standard_definitions"] = copy.deepcopy(merged_global.get("standard_definitions") or {})
        base_global.pop("defaults", None)
        base_global.pop("standard_attributes", None)

        base_output = base_data.setdefault("output", {})
        if "display_mode" in merged_output:
            base_output["display_mode"] = merged_output.get("display_mode")

        base_sql_export = base_data.setdefault("sql_export", {})
        base_sql_export["file_prefixes"] = copy.deepcopy(merged_sql_export.get("file_prefixes") or {})
        for key in ("source_db", "target_db", "output_dir"):
            base_sql_export.pop(key, None)

        base_data["comparison_jobs"] = self._build_base_job_configs(merged_jobs)
        base_data.pop("type_overrides", None)
        base_data.pop("job_overrides", None)

        local_data.pop("global", None)
        local_idcorr = local_data.setdefault("idcorr", {})
        if "file" in (self.config_data.get("idcorr") or {}):
            local_idcorr["file"] = (self.config_data.get("idcorr") or {}).get("file")
        local_idcorr.pop("header", None)

        local_output = local_data.setdefault("output", {})
        if "base_dir" in merged_output:
            local_output["base_dir"] = merged_output.get("base_dir")
        local_output.pop("display_mode", None)

        local_sql_export = local_data.setdefault("sql_export", {})
        for key in ("source_db", "target_db", "output_dir"):
            if key in merged_sql_export:
                local_sql_export[key] = merged_sql_export.get(key)
        local_sql_export.pop("file_prefixes", None)

        local_ui_window = local_data.setdefault("ui_window", {})
        merged_ui_window = self.config_data.get("ui_window") or {}
        for key in ("width", "height"):
            if key in merged_ui_window:
                local_ui_window[key] = merged_ui_window.get(key)

        local_data["comparison_jobs"] = self._build_local_job_configs(merged_jobs)
        local_data["type_overrides"] = copy.deepcopy(self.config_data.get("type_overrides") or {})
        local_data["job_overrides"] = copy.deepcopy(self.config_data.get("job_overrides") or {})

        assert self.base_config_path is not None
        assert self.local_config_path is not None
        self.base_config_path.parent.mkdir(parents=True, exist_ok=True)
        self.local_config_path.parent.mkdir(parents=True, exist_ok=True)
        self.base_config_path.write_text(yaml.safe_dump(base_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.local_config_path.write_text(yaml.safe_dump(local_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.base_config_data = base_data
        self.local_config_data = local_data

    @staticmethod
    def _build_base_job_configs(jobs: list[dict]) -> list[dict]:
        base_jobs: list[dict] = []
        for job in jobs:
            name = job.get("name")
            job_type = job.get("type")
            if not name or not job_type:
                continue
            base_jobs.append({"name": name, "type": job_type})
        return base_jobs

    @staticmethod
    def _build_local_job_configs(jobs: list[dict]) -> list[dict]:
        local_jobs: list[dict] = []
        local_keys = {"name", "enabled", "source", "target", "source_dir", "target_dir", "csv_file_condition"}
        for job in jobs:
            item = {key: copy.deepcopy(job.get(key)) for key in local_keys if key in job}
            if item.get("name"):
                local_jobs.append(item)
        return local_jobs

    @staticmethod
    def _deep_merge_dicts(base: dict, override: dict) -> dict:
        merged = dict(base)
        for key, value in override.items():
            if key == "comparison_jobs" and isinstance(value, list) and isinstance(merged.get(key), list):
                merged[key] = ComparisonToolApp._merge_job_lists(merged[key], value)
                continue
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = ComparisonToolApp._deep_merge_dicts(merged[key], value)
            else:
                merged[key] = value
        return merged

    @staticmethod
    def _merge_job_lists(base_jobs: list[dict], override_jobs: list[dict]) -> list[dict]:
        merged = {item.get("name"): dict(item) for item in base_jobs if item.get("name")}
        order = [item.get("name") for item in base_jobs if item.get("name")]
        for item in override_jobs:
            name = item.get("name")
            if not name:
                continue
            if name in merged:
                merged[name] = ComparisonToolApp._deep_merge_dicts(merged[name], item)
            else:
                merged[name] = dict(item)
                order.append(name)
        return [merged[name] for name in order]

    @staticmethod
    def _job_display_name(job_name: str) -> str:
        labels = {
            "cabinet": "キャビネット",
            "folder": "フォルダ",
            "document": "文書(VDも含む)",
            "content": "コンテンツ",
            "vd_structure": "VD構造",
            "d2snapshot": "D2スナップショット",
            "snapshot": "標準スナップショット",
            "snapshot_structure": "スナップショット構造",
        }
        return labels.get(job_name, job_name)

    @staticmethod
    def _job_name_from_display_name(display_name: str) -> str:
        for job_name in JOB_NAMES:
            if ComparisonToolApp._job_display_name(job_name) == display_name:
                return job_name
        return display_name

    def _split_multi_file_job_paths(self, job_name: str, job: dict) -> tuple[str, str, str]:
        source_dir = job.get("source_dir", "")
        target_dir = job.get("target_dir", "")
        if not source_dir and job.get("source"):
            source_dir = str(Path(job.get("source", "")).parent)
        if not target_dir and job.get("target"):
            target_dir = str(Path(job.get("target", "")).parent)
        source_dir = self._absolute_display_path(Path(source_dir)) if source_dir else ""
        target_dir = self._absolute_display_path(Path(target_dir)) if target_dir else ""
        csv_condition = (job.get("csv_file_condition") or "").strip()
        return source_dir, target_dir, csv_condition

    def _split_job_paths(self, job_name: str, job: dict) -> tuple[str, str, str]:
        source = job.get("source", "")
        target = job.get("target", "")
        return self._split_common_base(source, target)

    def _split_common_base(self, source_path: str, target_path: str) -> tuple[str, str, str]:
        source = Path(source_path) if source_path else None
        target = Path(target_path) if target_path else None
        if source and target and source.parent == target.parent:
            return self._absolute_display_path(source.parent), source.name, target.name
        if source:
            return self._absolute_display_path(source.parent), source.name, target.name if target else ""
        if target:
            return self._absolute_display_path(target.parent), source.name if source else "", target.name
        return "", "", ""

    def _apply_job_paths_to_config(self, job_name: str, job: dict) -> None:
        detail_dir = self._normalize_full_path(self.path_vars[f"{job_name}.detail_dir"].get().strip(), True)
        source_name = self.path_vars[f"{job_name}.source_name"].get().strip()
        target_name = self.path_vars[f"{job_name}.target_name"].get().strip()

        self._set_or_delete(job, "source", self._join_path(detail_dir, source_name))
        self._set_or_delete(job, "target", self._join_path(detail_dir, target_name))
        job.pop("source_dir", None)
        job.pop("target_dir", None)
        job.pop("csv_file_condition", None)

    def _apply_multi_file_job_paths_to_config(self, job_name: str, job: dict) -> None:
        source_dir = self._normalize_full_path(self.path_vars[f"{job_name}.source_dir"].get().strip(), True)
        target_dir = self._normalize_full_path(self.path_vars[f"{job_name}.target_dir"].get().strip(), True)
        csv_condition = self.path_vars[f"{job_name}.csv_condition"].get().strip()

        self._set_or_delete(job, "source_dir", source_dir)
        self._set_or_delete(job, "target_dir", target_dir)
        self._set_or_delete(job, "csv_file_condition", csv_condition)
        job.pop("source", None)
        job.pop("target", None)

    @staticmethod
    def _join_path(directory: str, name: str) -> str:
        if not directory and not name:
            return ""
        if not directory:
            return name
        if not name:
            return directory
        return str((Path(directory) / name).resolve())

    @staticmethod
    def _set_or_delete(target: dict, key: str, value: str) -> None:
        if value:
            target[key] = value
        else:
            target.pop(key, None)

    def _resolve_config_path(self, value: str, directory: bool) -> str:
        if not value:
            return ""
        return self._normalize_full_path(value, directory)

    def _normalize_full_path(self, value: str, directory: bool) -> str:
        if not value:
            return ""
        path = Path(value)
        if not path.is_absolute():
            path = (self.config_path.parent / path).resolve()
        elif directory:
            path = path.resolve()
        else:
            path = path.resolve()
        return str(path)

    def _absolute_display_path(self, path: Path) -> str:
        if not path.is_absolute():
            path = (self.config_path.parent / path).resolve()
        else:
            path = path.resolve()
        return str(path)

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

    def _append_run_summary(self) -> None:
        output_dir = Path(self.path_vars["output.base_dir"].get().strip())
        for line in self._build_run_summary_lines(output_dir):
            self._append_log(line)

    @staticmethod
    def _build_run_summary_lines(output_dir: Path) -> list[str]:
        summary_path = output_dir / "overall_summary.csv"
        error_summary_path = output_dir / "overall_error_summary.csv"
        warning_summary_path = output_dir / "overall_warning_summary.csv"
        if not summary_path.exists():
            return ["処理サマリを読み込めませんでした。"]

        lines = ["", "処理結果サマリ"]
        with summary_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                lines.append(
                    "  "
                    f"{row['job_name']}: "
                    f"result={row['result_count']} "
                    f"match={row['match_count']} "
                    f"diff={row['diff_count']} "
                    f"source_only={row['source_only_count']} "
                    f"target_only={row['target_only_count']} "
                    f"error={row['error_count']} "
                    f"warning={row.get('warning_count', '0')}"
                )

        if error_summary_path.exists():
            with error_summary_path.open("r", encoding="utf-8", newline="") as handle:
                error_rows = list(csv.DictReader(handle))
            if error_rows:
                lines.append("")
                lines.append("エラー集計")
                for row in error_rows:
                    lines.append(f"  {row['job_name']}: {row['error_code']}={row['count']}")
        if warning_summary_path.exists():
            with warning_summary_path.open("r", encoding="utf-8", newline="") as handle:
                warning_rows = list(csv.DictReader(handle))
            if warning_rows:
                lines.append("")
                lines.append("ワーニング集計")
                for row in warning_rows:
                    lines.append(f"  {row['job_name']}: {row['warning_code']}={row['count']}")
        return lines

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
        self.standard_attribute_type_var.set("キャビネット")
        self.display_mode_var.set("diff_only")
        self.sql_export_source_db_var.set("oracle")
        self.sql_export_target_db_var.set("sqlserver")
        for var in self.sql_file_prefix_vars.values():
            var.set("")
        for widget in self.job_exclude_widgets.values():
            self._set_text_lines(widget, [])
        for widget in self.job_multi_standard_widgets.values():
            self._set_text_lines(widget, [])
        for widget in self.job_multi_custom_widgets.values():
            self._set_text_lines(widget, [])
        for job_name in JOB_NAMES:
            self.job_mapping_models[job_name] = []
            self.job_attribute_pool_models[job_name] = []
            self.job_single_attribute_models[job_name] = []
            self.job_repeat_attribute_models[job_name] = []
            self.job_exclude_models[job_name] = []
            self.job_exclude_description_models[job_name] = {}
            self.job_target_only_models[job_name] = []
            self.job_dump_classifications[job_name] = {}
            self.job_scope_states[job_name] = {}
            self.job_scope_inherited_states[job_name] = {}
            self.job_scope_value_maps[job_name] = {}
            self.job_active_scope_keys[job_name] = "standard"
            if job_name in self.job_scope_vars:
                self.job_scope_vars[job_name].set("標準")
            if job_name in self.job_parent_scope_vars:
                self.job_parent_scope_vars[job_name].set(False)
            if job_name in self.job_scope_selectors:
                self.job_scope_selectors[job_name]["values"] = ()
            self._refresh_mapping_view(job_name)
            if job_name in self.job_attribute_pool_views:
                self._refresh_attribute_table(self.job_attribute_pool_views[job_name], [])
                self._refresh_attribute_table(self.job_single_attribute_views[job_name], [])
                self._refresh_attribute_table(self.job_repeat_attribute_views[job_name], [])
                self._refresh_exclude_table(job_name)
                self._refresh_attribute_table(self.job_target_only_views[job_name], [])
        for widget in self.header_preview_widgets.values():
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.configure(state="disabled")
        for job_name in JOB_NAMES:
            self.standard_attribute_models[job_name] = []
            self.standard_type_name_models[job_name] = ""
            self.standard_sql_object_name_models[job_name] = ""
        self.standard_attribute_active_job = "cabinet"
        self.standard_type_name_var.set("")
        self.standard_sql_object_name_var.set("")
        if self.standard_attribute_view is not None:
            self._refresh_attribute_table(self.standard_attribute_view, [])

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

