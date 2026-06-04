from __future__ import annotations

import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from app.version import __version__


def _normalize_semver_text(value: str) -> str:
    version = value.strip()
    if version.lower().startswith("v"):
        version = version[1:]
    parts = version.split(".")
    if len(parts) != 3 or any(not part.isdigit() for part in parts):
        raise ValueError(f"Invalid semantic version: {value}")
    return ".".join(parts)


def _bump_semver(version: str, bump_type: str) -> str:
    major, minor, patch = [int(part) for part in _normalize_semver_text(version).split(".")]
    if bump_type == "major":
        return f"{major + 1}.0.0"
    if bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    if bump_type == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unsupported bump type: {bump_type}")


class BuildToolApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"属性比較ツール ビルド支援 v{__version__}")
        self.root.geometry("1080x760")
        self.build_current_version_var = tk.StringVar(value=__version__)
        self.build_latest_tag_var = tk.StringVar(value="(未取得)")
        self.build_target_version_var = tk.StringVar(value=__version__)
        self.build_status_var = tk.StringVar(value="ビルド情報未取得")
        self.build_changes_widget: tk.Text | None = None
        self.log_widget: tk.Text | None = None
        self.build_button: ttk.Button | None = None
        self._build_ui()
        self.refresh_build_info()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        self.root.rowconfigure(2, weight=1)

        top = ttk.LabelFrame(self.root, text="バージョンとビルド設定", padding=12)
        top.grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        for index in range(4):
            top.columnconfigure(index, weight=1 if index in {1, 3} else 0)

        ttk.Label(top, text="現在バージョン").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Label(top, textvariable=self.build_current_version_var).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(top, text="最新タグ").grid(row=0, column=2, sticky="w", pady=4)
        ttk.Label(top, textvariable=self.build_latest_tag_var).grid(row=0, column=3, sticky="w", padx=8)

        ttk.Label(top, text="次バージョン").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.build_target_version_var, width=20).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(top, text="Git tag はコミット後に別途作成").grid(row=1, column=2, columnspan=2, sticky="w", padx=8)

        bump_frame = ttk.Frame(top)
        bump_frame.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(bump_frame, text="バージョン更新").grid(row=0, column=0, sticky="w")
        ttk.Button(bump_frame, text="PATCH", command=lambda: self._set_bumped_version("patch")).grid(row=0, column=1, padx=(8, 4))
        ttk.Button(bump_frame, text="MINOR", command=lambda: self._set_bumped_version("minor")).grid(row=0, column=2, padx=4)
        ttk.Button(bump_frame, text="MAJOR", command=lambda: self._set_bumped_version("major")).grid(row=0, column=3, padx=4)
        ttk.Button(bump_frame, text="変更点を再読込", command=self.refresh_build_info).grid(row=0, column=4, padx=(16, 0))
        self.build_button = ttk.Button(bump_frame, text="ビルド実行", command=self.run_build)
        self.build_button.grid(row=0, column=5, padx=(8, 0))

        ttk.Label(self.root, textvariable=self.build_status_var).grid(row=1, column=0, sticky="w", padx=8)

        changes_frame = ttk.LabelFrame(self.root, text="前回タグからの変更内容", padding=8)
        changes_frame.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        changes_frame.columnconfigure(0, weight=1)
        changes_frame.rowconfigure(0, weight=1)
        self.build_changes_widget = tk.Text(changes_frame, state="disabled")
        self.build_changes_widget.grid(row=0, column=0, sticky="nsew")

        log_frame = ttk.LabelFrame(self.root, text="ビルドログ", padding=8)
        log_frame.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 8))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_widget = tk.Text(log_frame, state="disabled", height=10)
        self.log_widget.grid(row=0, column=0, sticky="nsew")

    def refresh_build_info(self) -> None:
        latest_tag = self._git_latest_tag()
        self.build_current_version_var.set(__version__)
        self.build_latest_tag_var.set(latest_tag or "(タグなし)")
        if self.build_target_version_var.get().strip() == "":
            self.build_target_version_var.set(__version__)
        self._set_build_changes(self._build_change_summary_lines(latest_tag))
        self.build_status_var.set("Git差分を更新")

    def run_build(self) -> None:
        target_version = self.build_target_version_var.get().strip()
        try:
            normalized_version = _normalize_semver_text(target_version)
        except ValueError as exc:
            messagebox.showerror("入力エラー", str(exc))
            return
        latest_tag = self._git_latest_tag()
        change_preview = "\n".join(self._build_change_summary_lines(latest_tag)[:20])
        confirm_lines = [
            f"現在バージョン: {__version__}",
            f"次バージョン: {normalized_version}",
            f"最新タグ: {latest_tag or '(タグなし)'}",
            "タグ作成: この画面では実施しない",
            "",
            "変更内容:",
            change_preview or "(変更内容なし)",
            "",
            "この内容でビルドを実行しますか。",
        ]
        if not messagebox.askyesno("ビルド確認", "\n".join(confirm_lines)):
            return
        self.build_status_var.set("ビルド実行中")
        if self.build_button is not None:
            self.build_button.configure(state="disabled")
        thread = threading.Thread(target=self._run_build_worker, args=(normalized_version,), daemon=True)
        thread.start()

    def _run_build_worker(self, target_version: str) -> None:
        project_root = Path(__file__).resolve().parent.parent
        version_path = Path(__file__).resolve().parent / "version.py"
        previous_content = version_path.read_text(encoding="utf-8")
        try:
            version_path.write_text(f'__version__ = "{target_version}"\n', encoding="utf-8")
            self.root.after(0, lambda: self._append_log(f"ビルド開始: version={target_version}"))
            process = subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(project_root / "tools" / "release" / "build_exe.ps1")],
                cwd=project_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            stdout = (process.stdout or "").strip()
            stderr = (process.stderr or "").strip()
            if stdout:
                self.root.after(0, lambda text=stdout: self._append_log(text))
            if stderr:
                self.root.after(0, lambda text=stderr: self._append_log(text))
            if process.returncode != 0:
                raise RuntimeError(f"ビルド失敗: exit={process.returncode}")
            self.root.after(0, lambda: self._build_completed(target_version))
        except Exception as exc:  # noqa: BLE001
            version_path.write_text(previous_content, encoding="utf-8")
            self.root.after(0, lambda: messagebox.showerror("ビルドエラー", str(exc)))
            self.root.after(0, lambda: self.build_status_var.set("ビルド失敗"))
        finally:
            self.root.after(0, self._finish_build)

    def _build_completed(self, target_version: str) -> None:
        self.build_current_version_var.set(target_version)
        self.build_target_version_var.set(target_version)
        self.build_status_var.set(f"ビルド完了: v{target_version}")
        self._append_log(f"ビルド完了: version={target_version}")
        self.refresh_build_info()

    def _finish_build(self) -> None:
        if self.build_button is not None:
            self.build_button.configure(state="normal")

    def _set_bumped_version(self, bump_type: str) -> None:
        base_version = self.build_current_version_var.get().strip() or __version__
        self.build_target_version_var.set(_bump_semver(base_version, bump_type))

    def _build_change_summary_lines(self, latest_tag: str) -> list[str]:
        lines: list[str] = []
        commit_range = f"{latest_tag}..HEAD" if latest_tag else "HEAD"
        lines.append(f"基準タグ: {latest_tag}" if latest_tag else "基準タグ: なし")
        commit_lines = self._git_lines(["log", "--oneline", "--no-merges", commit_range])
        file_lines = self._git_lines(["diff", "--name-only", commit_range]) if latest_tag else self._git_lines(["diff", "--name-only", "HEAD"])
        lines.append("")
        lines.append("コミット一覧:")
        lines.extend([f"  {line}" for line in commit_lines] or ["  変更なし"])
        lines.append("")
        lines.append("変更ファイル一覧:")
        lines.extend([f"  {line}" for line in file_lines] or ["  変更なし"])
        return lines

    def _set_build_changes(self, lines: list[str]) -> None:
        if self.build_changes_widget is None:
            return
        self.build_changes_widget.configure(state="normal")
        self.build_changes_widget.delete("1.0", "end")
        self.build_changes_widget.insert("1.0", "\n".join(lines))
        self.build_changes_widget.configure(state="disabled")

    def _git_latest_tag(self) -> str:
        tags = self._git_lines(["tag", "--sort=-v:refname"])
        return tags[0] if tags else ""

    def _git_lines(self, args: list[str]) -> list[str]:
        process = subprocess.run(
            ["git", *args],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if process.returncode != 0 or process.stdout is None:
            return []
        return [line.strip() for line in process.stdout.splitlines() if line.strip()]

    def _append_log(self, message: str) -> None:
        if self.log_widget is None:
            return
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", f"{message}\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")


def main() -> int:
    root = tk.Tk()
    BuildToolApp(root)
    root.mainloop()
    return 0

