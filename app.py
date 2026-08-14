"""AisBackupEditor — 爱思备份编辑器."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from patcher import BackupInfo, PendingPatch, common_backup_dirs, inspect_backup, save_patch, verify_patch
from preview import PlistHit, apply_preview_values, load_preview_bundle
from ui import (
    BG,
    BORDER,
    CARD,
    DANGER_BG,
    DANGER_FG,
    FONT,
    INPUT,
    MUTED,
    HEADER_BG,
    HEADER_SUB,
    PRIMARY,
    PRIMARY_SOFT,
    SOFT_HOVER,
    SUCCESS_BG,
    SUCCESS_FG,
    TEXT,
    card,
    field,
    ghost_btn,
    heading,
    init_theme,
    pill,
    primary_btn,
)
from versions import Firmware, fetch_device_firmwares, format_release_date, lower_firmwares

APP_NAME = "AisBackupEditor"
APP_TITLE = "爱思备份编辑器"
APP_VERSION = "1.0"
WIN_SIZE = "1220x820"


class App(ctk.CTk):
    def __init__(self) -> None:
        init_theme()
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION}  ·  {APP_TITLE}")
        self.minsize(1000, 680)
        self.configure(fg_color=BG)
        self.backup: BackupInfo | None = None
        self.firmwares: list[Firmware] = []
        self.preview_bundle: dict[str, dict] = {}
        self.preview_hits: list[PlistHit] = []
        self.preview_texts: dict[str, ctk.CTkTextbox] = {}
        self.fw_rows: list[ctk.CTkButton] = []
        self.loc_rows: dict[str, ctk.CTkButton] = {}
        self.current_hit_index = 0
        self._suppress_preview = False
        self.pending: PendingPatch | None = None
        self._build()
        self.after(50, self._place_on_screen)
        self.after(200, self._suggest_default_dir)

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_header()
        self._build_top()
        self._build_workspace()
        self._build_action()
        self._build_log()

    def _build_header(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=HEADER_BG, corner_radius=0, height=76, border_width=0)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=24, pady=14)
        mark = ctk.CTkLabel(
            inner,
            text="AE",
            width=42,
            height=42,
            corner_radius=14,
            fg_color=PRIMARY,
            text_color="#FFFFFF",
            font=(FONT, 16, "bold"),
        )
        mark.pack(side="left")
        titles = ctk.CTkFrame(inner, fg_color="transparent")
        titles.pack(side="left", padx=12)
        ctk.CTkLabel(titles, text=f"{APP_NAME}  {APP_VERSION}", text_color=TEXT, font=(FONT, 20, "bold"), anchor="w").pack(fill="x")
        ctk.CTkLabel(titles, text=APP_TITLE, text_color=HEADER_SUB, font=(FONT, 12), anchor="w").pack(fill="x")

    def _build_top(self) -> None:
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, sticky="ew", padx=20, pady=(16, 0))
        row.grid_columnconfigure(0, weight=3)
        row.grid_columnconfigure(1, weight=2)

        open_card = card(row)
        open_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        heading(open_card, "打开备份", "选择能直接看到 Info.plist 的全备份目录").pack(fill="x", padx=18, pady=(16, 10))
        path_row = ctk.CTkFrame(open_card, fg_color="transparent")
        path_row.pack(fill="x", padx=18, pady=(0, 18))
        self.path_var = ctk.StringVar()
        field(path_row, self.path_var, width=420).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ghost_btn(path_row, "浏览", self.choose_folder, 72).pack(side="left", padx=(0, 8))
        primary_btn(path_row, "读取", self.load_backup, 72).pack(side="left")

        info_card = card(row)
        info_card.grid(row=0, column=1, sticky="nsew")
        heading(info_card, "备份信息").pack(fill="x", padx=18, pady=(16, 10))
        grid = ctk.CTkFrame(info_card, fg_color="transparent")
        grid.pack(fill="x", padx=18, pady=(0, 10))
        grid.grid_columnconfigure((0, 1), weight=1)
        self.stat_name = ctk.StringVar(value="-")
        self.stat_type = ctk.StringVar(value="-")
        self.stat_ver = ctk.StringVar(value="-")
        self.stat_build = ctk.StringVar(value="-")
        self._stat(grid, "设备", self.stat_name, 0, 0)
        self._stat(grid, "型号", self.stat_type, 0, 1)
        self._stat(grid, "版本", self.stat_ver, 1, 0)
        self._stat(grid, "Build", self.stat_build, 1, 1)
        self.info_note = ctk.StringVar(value="还没有读取备份")
        ctk.CTkLabel(info_card, textvariable=self.info_note, text_color=MUTED, font=(FONT, 12), anchor="w").pack(
            fill="x", padx=18, pady=(0, 16)
        )

    def _stat(self, parent: ctk.CTkFrame, label: str, variable: ctk.StringVar, row: int, col: int) -> None:
        box = ctk.CTkFrame(parent, fg_color=INPUT, corner_radius=12)
        box.grid(row=row, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0 if col == 1 else 6), pady=4)
        ctk.CTkLabel(box, text=label, text_color=MUTED, font=(FONT, 11), anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        ctk.CTkLabel(box, textvariable=variable, text_color=PRIMARY, font=(FONT, 14, "bold"), anchor="w").pack(
            fill="x", padx=10, pady=(0, 8)
        )

    def _build_workspace(self) -> None:
        work = ctk.CTkFrame(self, fg_color="transparent")
        work.grid(row=2, column=0, sticky="nsew", padx=20, pady=(12, 0))
        work.grid_columnconfigure(0, weight=2)
        work.grid_columnconfigure(1, weight=3)
        work.grid_rowconfigure(0, weight=1)

        left = card(work)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(2, weight=1)
        left.grid_columnconfigure(0, weight=1)
        head = ctk.CTkFrame(left, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 6))
        heading(head, "低版本列表", "点一行即可填入下方目标版本").pack(side="left", fill="x", expand=True)
        ghost_btn(head, "查询", self.query_versions, 72).pack(side="right")
        self.query_status = ctk.StringVar(value="读取备份后会按机型查询 ipsw.me")
        ctk.CTkLabel(left, textvariable=self.query_status, text_color=MUTED, font=(FONT, 12), anchor="w").grid(
            row=1, column=0, sticky="ew", padx=18
        )
        self.fw_list = ctk.CTkScrollableFrame(left, fg_color=INPUT, corner_radius=14, border_width=0)
        self.fw_list.grid(row=2, column=0, sticky="nsew", padx=18, pady=(8, 16))

        right = card(work)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(2, weight=1)
        right.grid_columnconfigure(0, weight=1)
        phead = ctk.CTkFrame(right, fg_color="transparent")
        phead.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 6))
        heading(phead, "预览定位", "点位置即可跳转，不用搜索").pack(side="left", fill="x", expand=True)
        nav = ctk.CTkFrame(phead, fg_color="transparent")
        nav.pack(side="right")
        ghost_btn(nav, "上一处", lambda: self.cycle_hit(-1), 72).pack(side="left")
        ghost_btn(nav, "下一处", lambda: self.cycle_hit(1), 72).pack(side="left", padx=(14, 0))
        self.preview_status = ctk.StringVar(value="读取后会列出要改的字段")
        ctk.CTkLabel(right, textvariable=self.preview_status, text_color=MUTED, font=(FONT, 12), anchor="w").grid(
            row=1, column=0, sticky="ew", padx=18
        )

        split = ctk.CTkFrame(right, fg_color="transparent")
        split.grid(row=2, column=0, sticky="nsew", padx=18, pady=(8, 16))
        split.grid_columnconfigure(1, weight=1)
        split.grid_rowconfigure(0, weight=1)
        self.loc_list = ctk.CTkScrollableFrame(split, fg_color=INPUT, corner_radius=14, width=280)
        self.loc_list.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.tabs = ctk.CTkTabview(
            split,
            fg_color=INPUT,
            corner_radius=14,
            border_width=0,
            segmented_button_fg_color=PRIMARY_SOFT,
            segmented_button_selected_color=PRIMARY,
            segmented_button_unselected_color=PRIMARY_SOFT,
            segmented_button_selected_hover_color=PRIMARY,
            segmented_button_unselected_hover_color=SOFT_HOVER,
            text_color="#FFFFFF",
        )
        self.tabs.grid(row=0, column=1, sticky="nsew")
        for name in ("Info.plist", "Manifest.plist"):
            page = self.tabs.add(name)
            box = ctk.CTkTextbox(
                page,
                fg_color=CARD,
                text_color=TEXT,
                corner_radius=12,
                border_width=1,
                border_color=BORDER,
                font=("Consolas", 12),
            )
            box.pack(fill="both", expand=True)
            inner = box._textbox
            inner.configure(bg=CARD, fg=TEXT, insertbackground=PRIMARY)
            inner.tag_configure("hit_key", background="#E4F5F0", foreground=PRIMARY)
            inner.tag_configure("hit_value", background="#E8F8F0")
            inner.tag_configure("hit_new", background="#D6F0E8")
            inner.tag_configure("jump", background="#BFE6D8")
            self.preview_texts[name] = box

    def _build_action(self) -> None:
        action = card(self)
        action.grid(row=3, column=0, sticky="ew", padx=20, pady=(12, 0))
        row = ctk.CTkFrame(action, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=14)
        ctk.CTkLabel(row, text="目标版本", text_color=TEXT, font=(FONT, 14, "bold")).pack(side="left")
        ctk.CTkLabel(row, text="版本号", text_color=MUTED, font=(FONT, 12)).pack(side="left", padx=(16, 0))
        self.version_var = ctk.StringVar()
        field(row, self.version_var, 120).pack(side="left", padx=(8, 12))
        ctk.CTkLabel(row, text="Build", text_color=MUTED, font=(FONT, 12)).pack(side="left")
        self.build_var = ctk.StringVar()
        field(row, self.build_var, 120).pack(side="left", padx=(8, 16))
        self.verify_state = ctk.StringVar(value="尚未验证")
        self.verify_badge = pill(row, self.verify_state)
        self.verify_badge.pack(side="left")
        self.save_btn = primary_btn(row, "保存", self.run_save, 88)
        self.save_btn.pack(side="right")
        self.save_btn.configure(state="disabled")
        primary_btn(row, "验证", self.run_verify, 88).pack(side="right", padx=(0, 10))
        self.version_var.trace_add("write", lambda *_: self._on_target_change())
        self.build_var.trace_add("write", lambda *_: self._on_target_change())

    def _build_log(self) -> None:
        log_card = card(self)
        log_card.grid(row=4, column=0, sticky="ew", padx=20, pady=16)
        heading(log_card, "运行日志").pack(fill="x", padx=18, pady=(14, 6))
        self.log = ctk.CTkTextbox(
            log_card,
            height=72,
            fg_color=INPUT,
            text_color=TEXT,
            corner_radius=12,
            font=("Consolas", 12),
        )
        self.log.pack(fill="x", padx=18, pady=(0, 14))
        self._log("先读取备份，再从低版本列表选择，确认目标后验证，最后保存。")

    def _place_on_screen(self) -> None:
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(1220, max(1000, screen_w - 80))
        height = min(820, max(700, screen_h - 100))
        left = max(0, (screen_w - width) // 2)
        top = max(20, (screen_h - height) // 2)
        self.geometry(f"{width}x{height}+{left}+{top}")

    def _log(self, text: str) -> None:
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")

    def _suggest_default_dir(self) -> None:
        dirs = common_backup_dirs()
        if dirs and not self.path_var.get():
            self.path_var.set(str(dirs[0]))
            self._log(f"已填入常见备份目录：{dirs[0]}")

    def choose_folder(self) -> None:
        initial = self.path_var.get() or str(Path.home())
        picked = filedialog.askdirectory(title="选择爱思全备份目录", initialdir=initial)
        if picked:
            self.path_var.set(picked)
            self.load_backup()

    def load_backup(self) -> None:
        raw = self.path_var.get().strip()
        if not raw:
            messagebox.showwarning(APP_TITLE, "请先选择备份文件夹。")
            return
        try:
            self.backup = inspect_backup(Path(raw))
            self.preview_bundle = load_preview_bundle(self.backup.info_path, self.backup.manifest_path)
        except Exception as exc:
            self.backup = None
            self.preview_bundle = {}
            messagebox.showerror(APP_TITLE, str(exc))
            return

        self.path_var.set(str(self.backup.root))
        self.stat_name.set(self.backup.device_name or "-")
        self.stat_type.set(self.backup.product_type or "未识别")
        self.stat_ver.set(f"iOS {self.backup.product_version}" if self.backup.product_version else "-")
        self.stat_build.set(self.backup.build_version or "-")
        notes = [
            f"Info.plist {'有' if self.backup.info_path else '无'}  ·  Manifest.plist {'有' if self.backup.manifest_path else '无'}"
        ]
        notes.extend(self.backup.notes)
        self.info_note.set("  ·  ".join(notes))
        self._log(f"已读取：{self.backup.root}")
        self._invalidate_pending("已重新读取备份，需要重新验证。")
        self.refresh_preview(jump_first=True)
        if self.backup.product_type:
            self.query_versions()

    def query_versions(self) -> None:
        if not self.backup:
            self.load_backup()
        if not self.backup:
            return
        identifier = self.backup.product_type
        if not identifier:
            messagebox.showwarning(APP_TITLE, "备份里没有设备型号，无法联网按机型查询。请手动填写目标版本和 Build。")
            return
        self.query_status.set("正在查询 ipsw.me …")
        self._clear_list(self.fw_list)
        self.fw_rows.clear()
        thread = threading.Thread(target=self._query_worker, args=(identifier, self.backup.product_version), daemon=True)
        thread.start()

    def _query_worker(self, identifier: str, current: str) -> None:
        try:
            name, items = fetch_device_firmwares(identifier)
            lower = lower_firmwares(items, current)
            self.after(0, lambda: self._fill_versions(name, lower, current, None))
        except Exception as exc:
            self.after(0, lambda: self._fill_versions("", [], current, exc))

    def _fill_versions(self, name: str, items: list[Firmware], current: str, error: Exception | None) -> None:
        if error:
            self.query_status.set("查询失败，可手填版本号")
            messagebox.showerror(APP_TITLE, f"联网查询失败：{error}")
            return
        self.firmwares = items
        self._clear_list(self.fw_list)
        self.fw_rows.clear()
        for item in items:
            label = f"  iOS {item.version}    {item.buildid}    {format_release_date(item.releasedate)}"
            if item.signed:
                label += "    仍签名"
            btn = ctk.CTkButton(
                self.fw_list,
                text=label,
                anchor="w",
                height=38,
                corner_radius=12,
                fg_color=CARD,
                hover_color=PRIMARY_SOFT,
                text_color=TEXT,
                font=(FONT, 12),
                command=lambda it=item: self._pick_firmware(it),
            )
            btn.pack(fill="x", pady=3)
            self.fw_rows.append(btn)
        device = name or (self.backup.product_type if self.backup else "")
        self.query_status.set(f"{device}  ·  低于 {current or '当前'} 的固件 {len(items)} 条")
        self._log(f"已加载 {len(items)} 个更低版本（{device}）。")

    def _pick_firmware(self, item: Firmware) -> None:
        self._suppress_preview = True
        self.version_var.set(item.version)
        self.build_var.set(item.buildid)
        self._suppress_preview = False
        self.refresh_preview(jump_first=True)

    def _target_for(self, hit: PlistHit) -> str:
        if hit.kind == "version":
            return self.version_var.get().strip()
        return self.build_var.get().strip()

    def _clear_list(self, frame: ctk.CTkScrollableFrame) -> None:
        for child in frame.winfo_children():
            child.destroy()

    def refresh_preview(self, jump_first: bool = False) -> None:
        if self._suppress_preview:
            return
        self.preview_hits = []
        self.loc_rows.clear()
        self._clear_list(self.loc_list)
        for name, box in self.preview_texts.items():
            inner = box._textbox
            inner.configure(state="normal")
            box.delete("1.0", "end")
            item = self.preview_bundle.get(name)
            if not item:
                box.insert("1.0", "这个备份里没有该文件。")
                continue
            hits: list[PlistHit] = item["hits"]
            xml = item["xml"]
            version = self.version_var.get().strip()
            build = self.build_var.get().strip()
            shown = apply_preview_values(xml, hits, version, build) if (version or build) else xml
            box.insert("1.0", shown)
            for hit in hits:
                self.preview_hits.append(hit)
                after = self._target_for(hit)
                text = f"{hit.file_name}\n第{hit.value_line}行  {hit.path}\n{hit.value}  →  {after or '未选'}"
                btn = ctk.CTkButton(
                    self.loc_list,
                    text=text,
                    anchor="w",
                    height=64,
                    corner_radius=12,
                    fg_color=CARD,
                    hover_color=PRIMARY_SOFT,
                    text_color=TEXT,
                    font=(FONT, 12),
                    command=lambda h=hit: self.jump_to(h),
                )
                btn.pack(fill="x", pady=3)
                self.loc_rows[f"{hit.file_name}:{hit.value_line}:{hit.path}"] = btn
                inner.tag_add("hit_key", f"{hit.key_line}.0", f"{hit.key_line}.end")
                value_tag = "hit_new" if after and after != hit.value else "hit_value"
                inner.tag_add(value_tag, f"{hit.value_line}.0", f"{hit.value_line}.end")
        count = len(self.preview_hits)
        self.preview_status.set(f"找到 {count} 处，点左侧即可跳转")
        if jump_first and self.preview_hits:
            self.jump_to(self.preview_hits[0])

    def jump_to(self, hit: PlistHit) -> None:
        box = self.preview_texts.get(hit.file_name)
        if box is None:
            return
        self.tabs.set(hit.file_name)
        inner = box._textbox
        inner.tag_remove("jump", "1.0", "end")
        inner.tag_add("jump", f"{hit.key_line}.0", f"{hit.value_line}.end")
        inner.see(f"{hit.value_line}.0")
        after = self._target_for(hit)
        extra = f"  →  {after}" if after and after != hit.value else ""
        self.preview_status.set(f"{hit.file_name} 第 {hit.value_line} 行  {hit.path} = {hit.value}{extra}")
        try:
            self.current_hit_index = self.preview_hits.index(hit)
        except ValueError:
            self.current_hit_index = 0

    def cycle_hit(self, step: int) -> None:
        if not self.preview_hits:
            return
        self.current_hit_index = (self.current_hit_index + step) % len(self.preview_hits)
        self.jump_to(self.preview_hits[self.current_hit_index])

    def _on_target_change(self) -> None:
        self.refresh_preview()
        if self.pending and self.pending.passed:
            version = self.version_var.get().strip()
            build = self.build_var.get().strip()
            if version != self.pending.version or build != self.pending.build:
                self._invalidate_pending("目标版本已改，上次验证作废，请重新验证。")

    def _set_badge(self, text: str, bg: str, fg: str) -> None:
        self.verify_state.set(text)
        self.verify_badge.configure(fg_color=bg, text_color=fg)

    def _invalidate_pending(self, reason: str) -> None:
        if self.pending:
            self.pending.discard_temps()
            self.pending = None
            if reason:
                self._log(reason)
        self.save_btn.configure(state="disabled")
        self._set_badge("尚未验证", PRIMARY_SOFT, PRIMARY)

    def _dump_logs(self, lines: list[str] | str) -> None:
        if isinstance(lines, str):
            lines = lines.splitlines()
        for line in lines:
            if line:
                self._log(line)

    def run_verify(self) -> None:
        if not self.backup:
            self.load_backup()
        if not self.backup:
            return
        version = self.version_var.get().strip()
        build = self.build_var.get().strip()
        if not version:
            messagebox.showwarning(APP_TITLE, "请先选择或填写目标版本号。")
            return
        if not build:
            if not messagebox.askyesno(APP_TITLE, "没有填写 Build。爱思有时会同时校验 Build，确定只验证版本号？"):
                return
        self._invalidate_pending("")
        self._log("---------- 验证开始 ----------")
        try:
            self.pending = verify_patch(self.backup.root, version, build)
        except Exception as exc:
            self.pending = None
            self.save_btn.configure(state="disabled")
            self._set_badge("验证未通过", DANGER_BG, DANGER_FG)
            self._dump_logs(str(exc))
            self._log("---------- 验证失败，未保存 ----------")
            messagebox.showerror(APP_TITLE, "验证未通过，原文件未改。详情见下方日志。")
            return
        self._dump_logs(self.pending.logs)
        self._log("---------- 验证通过，可以保存 ----------")
        self.save_btn.configure(state="normal")
        self._set_badge(f"已验证  iOS {version}" + (f" / {build}" if build else ""), SUCCESS_BG, SUCCESS_FG)
        messagebox.showinfo(APP_TITLE, "验证通过。原文件还没改，确认后再点保存。")

    def run_save(self) -> None:
        if not self.pending or not self.pending.passed:
            messagebox.showwarning(APP_TITLE, "请先验证通过，再保存。")
            return
        places = "\n".join(
            f"- {hit.file_name} 第{hit.value_line}行 {hit.path}：{hit.value} → {self._target_for(hit) or hit.value}"
            for hit in self.preview_hits
        )
        hint = f"将写入已验证的结果：iOS {self.pending.version}"
        if self.pending.build:
            hint += f" / {self.pending.build}"
        hint += "。\n\n将修改这些位置：\n" + (places or "（未定位到字段）")
        hint += "\n\n是否保存？"
        if not messagebox.askyesno(APP_TITLE, hint):
            self._log("已取消保存，原文件未改。")
            return
        self._log("---------- 保存开始 ----------")
        try:
            logs = save_patch(self.pending)
        except Exception as exc:
            self.save_btn.configure(state="disabled")
            self._set_badge("保存失败，已还原", DANGER_BG, DANGER_FG)
            self._dump_logs(str(exc))
            self._log("---------- 保存失败 ----------")
            messagebox.showerror(APP_TITLE, "保存失败，已尝试还原。详情见下方日志。")
            return
        self._dump_logs(logs)
        self._log("---------- 保存完成 ----------")
        self.pending = None
        self.save_btn.configure(state="disabled")
        self._set_badge("已保存", SUCCESS_BG, SUCCESS_FG)
        self.load_backup()
        messagebox.showinfo(APP_TITLE, "已保存。回到爱思助手刷新备份列表后再做全恢复。")


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        raise
