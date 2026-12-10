"""Графический интерфейс ZapretControl (Tkinter, без внешних зависимостей)."""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from . import assistant, core, vpn
from .presets import family_by_title, family_titles

TITLE = f"{core.APP_NAME} {core.VERSION}"

#: Две палитры: светлая и тёмная. Стили ttk и консоли перекрашиваются вместе.
PALETTES = {
    "light": {
        "bg": "#f2f5fb",
        "card": "#ffffff",
        "fg": "#182033",
        "muted": "#5c6a80",
        "accent": "#2f6fed",
        "accent_hover": "#2458c8",
        "accent_text": "#ffffff",
        "good": "#187a3c",
        "bad": "#c0392b",
        "border": "#d5ddec",
        "chip": "#e6edfb",
        "console_bg": "#0f1522",
        "console_fg": "#d8e2f4",
        "select": "#cfe0ff",
    },
    "dark": {
        "bg": "#121722",
        "card": "#1b2231",
        "fg": "#e7edf9",
        "muted": "#9aa8c2",
        "accent": "#4d8dff",
        "accent_hover": "#3d78e0",
        "accent_text": "#0b1120",
        "good": "#4ade80",
        "bad": "#ff6b6b",
        "border": "#2a3346",
        "chip": "#232c3f",
        "console_bg": "#0a0e17",
        "console_fg": "#d8e2f4",
        "select": "#2d4a7a",
    },
}
HINT_SUBDOMAINS = (
    "Поддомены zapret применяет автоматически к записи домена.\n"
    "Отдельные поддомены нужны, если корень исключён (^домен) или для IP-набора."
)
HINT_APPS = (
    "WinDivert не умеет фильтровать по процессу: winws работает по портам и доменам.\n"
    "Поэтому профиль приложения = «запустить zapret + запустить программу» и, при желании,\n"
    "широкий фильтр портов (аналог Game Filter во Flowseal), чтобы под обход попал любой\n"
    "трафик приложения, а не только 80/443."
)


class ZapretControlApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITLE)
        self.geometry("1240x820")
        self.minsize(1040, 680)

        self.cfg = core.load_config()
        self.zapret_dir: Path | None = None
        self.lists: core.ZapretLists | None = None
        self._queue: queue.Queue = queue.Queue()
        self._subs_cancel = threading.Event()
        self._stopping = False
        self._release_url = f"https://github.com/{core.ZAPRET_REPO}/releases"
        self.theme = str(self.cfg.get("theme") or "light")
        self.palette = PALETTES.get(self.theme, PALETTES["light"])
        self._themed_texts: list[tk.Text] = []
        self._themed_lists: list[tk.Listbox] = []
        self._assistant_busy = False

        self._init_style()
        self._build_top()
        self._build_tabs()
        self._build_bottom()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._drain_queue)
        self.after(60, self.initial_load)

    # ------------------------------------------------------------------
    # общие помощники
    # ------------------------------------------------------------------
    def _init_style(self) -> None:
        p = self.palette
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.configure(background=p["bg"])
        style.configure(".", font=("Segoe UI", 10), background=p["bg"], foreground=p["fg"])
        style.configure("TFrame", background=p["bg"])
        style.configure("Card.TFrame", background=p["card"], relief="flat")
        style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        style.configure("Card.TLabel", background=p["card"], foreground=p["fg"])
        style.configure("Heading.TLabel", font=("Segoe UI", 11, "bold"), background=p["bg"], foreground=p["fg"])
        style.configure("Title.TLabel", font=("Segoe UI", 16, "bold"), background=p["card"], foreground=p["fg"])
        style.configure("Hint.TLabel", background=p["bg"], foreground=p["muted"])
        style.configure("CardHint.TLabel", background=p["card"], foreground=p["muted"])
        style.configure("Warn.TLabel", background=p["bg"], foreground=p["bad"])
        style.configure("Good.TLabel", background=p["bg"], foreground=p["good"])
        style.configure("Bad.TLabel", background=p["bg"], foreground=p["bad"])
        style.configure("Chip.TLabel", background=p["chip"], foreground=p["fg"], padding=(10, 4))
        style.configure("Header.TFrame", background=p["accent"])
        style.configure("HeaderTitle.TLabel", background=p["accent"], foreground=p["accent_text"], font=("Segoe UI", 21, "bold"))
        style.configure("HeaderSub.TLabel", background=p["accent"], foreground=p["accent_text"], font=("Segoe UI", 10))
        style.configure("Header.TButton", background=p["accent"], foreground=p["accent_text"], bordercolor=p["accent_text"], padding=(10, 6))
        style.map("Header.TButton", background=[("active", p["accent_hover"])])
        style.configure("TButton", background=p["card"], foreground=p["fg"], bordercolor=p["border"], padding=(9, 5))
        style.map(
            "TButton",
            background=[("active", p["chip"]), ("disabled", p["bg"])],
            foreground=[("disabled", p["muted"])],
        )
        style.configure(
            "Accent.TButton",
            background=p["accent"],
            foreground=p["accent_text"],
            font=("Segoe UI", 11, "bold"),
            padding=(14, 9),
            bordercolor=p["accent"],
        )
        style.map("Accent.TButton", background=[("active", p["accent_hover"])])
        style.configure(
            "Big.TButton",
            background=p["accent"],
            foreground=p["accent_text"],
            font=("Segoe UI", 14, "bold"),
            padding=(18, 14),
            bordercolor=p["accent"],
        )
        style.map("Big.TButton", background=[("active", p["accent_hover"])])
        style.configure("Good.TButton", background=p["good"], foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=(10, 6))
        style.configure("Bad.TButton", background=p["bad"], foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=(10, 6))
        style.configure("TLabelframe", background=p["bg"], bordercolor=p["border"], relief="solid", borderwidth=1)
        style.configure("TLabelframe.Label", background=p["bg"], foreground=p["accent"], font=("Segoe UI", 10, "bold"))
        style.configure("Card.TLabelframe", background=p["card"], bordercolor=p["border"], relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe.Label", background=p["card"], foreground=p["accent"], font=("Segoe UI", 10, "bold"))
        style.configure("TNotebook", background=p["bg"], bordercolor=p["border"], borderwidth=0, tabmargins=(2, 4, 2, 0))
        style.configure("TNotebook.Tab", background=p["chip"], foreground=p["muted"], padding=(13, 7), font=("Segoe UI", 10))
        style.map(
            "TNotebook.Tab",
            background=[("selected", p["card"]), ("active", p["chip"])],
            foreground=[("selected", p["accent"]), ("active", p["fg"])],
        )
        style.configure("Treeview", background=p["card"], fieldbackground=p["card"], foreground=p["fg"], rowheight=24, bordercolor=p["border"])
        style.configure("Treeview.Heading", background=p["chip"], foreground=p["fg"], font=("Segoe UI", 9, "bold"), padding=(6, 5))
        style.map("Treeview", background=[("selected", p["select"])], foreground=[("selected", p["fg"])])
        style.configure("TEntry", fieldbackground=p["card"], foreground=p["fg"], bordercolor=p["border"], padding=5)
        style.configure("TCombobox", fieldbackground=p["card"], background=p["card"], foreground=p["fg"], arrowcolor=p["fg"], padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", p["card"])], foreground=[("readonly", p["fg"])])
        style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"], padding=(0, 2))
        style.map("TCheckbutton", background=[("active", p["bg"])])
        style.configure("TRadiobutton", background=p["bg"], foreground=p["fg"])
        style.configure("Vertical.TScrollbar", background=p["chip"], troughcolor=p["bg"], bordercolor=p["bg"], arrowcolor=p["fg"])
        for widget in getattr(self, "_themed_texts", []):
            self._paint_console(widget)
        for widget in getattr(self, "_themed_lists", []):
            self._paint_list(widget)

    # ------------------------------------------------------------------
    # тема и вспомогательные виджеты
    # ------------------------------------------------------------------
    def _paint_console(self, widget: tk.Text) -> None:
        p = self.palette
        widget.configure(
            background=p["console_bg"],
            foreground=p["console_fg"],
            insertbackground=p["console_fg"],
            selectbackground=p["select"],
            selectforeground=p["console_fg"],
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=6,
        )
        try:
            widget.tag_configure("user", foreground="#8ab4ff")
            widget.tag_configure("bot", foreground="#7ee2b8")
            widget.tag_configure("note", foreground="#f0c674")
            widget.tag_configure("error", foreground="#ff8f8f")
        except tk.TclError:
            pass

    def _paint_list(self, widget: tk.Listbox) -> None:
        p = self.palette
        widget.configure(
            background=p["card"],
            foreground=p["fg"],
            selectbackground=p["select"],
            selectforeground=p["fg"],
            highlightthickness=0,
            borderwidth=0,
            relief="flat",
        )

    def _console(self, parent, height: int = 14) -> ScrolledText:
        widget = ScrolledText(parent, height=height, wrap="word", state="disabled")
        self._paint_console(widget)
        self._themed_texts.append(widget)
        return widget

    def _listbox(self, parent, **kwargs) -> tk.Listbox:
        widget = tk.Listbox(parent, activestyle="none", exportselection=False, **kwargs)
        self._paint_list(widget)
        self._themed_lists.append(widget)
        return widget

    def toggle_theme(self) -> None:
        self.theme = "dark" if self.theme == "light" else "light"
        self.palette = PALETTES[self.theme]
        self.cfg["theme"] = self.theme
        core.save_config(self.cfg)
        self._init_style()
        for canvas in (
            getattr(self, "canvas_apps", None),
            getattr(self, "canvas_vpn", None),
            getattr(self, "canvas_settings", None),
        ):
            if canvas is not None:
                canvas.configure(background=self.palette["bg"], highlightthickness=0)
        self.btn_theme.configure(text="Тема: светлая" if self.theme == "dark" else "Тема: тёмная")
        self.after(60, self.update_status)
        self.log(f"Тема переключена: {self.theme}")

    def log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{stamp}] {text}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def post(self, callback) -> None:
        if not self._stopping:
            self._queue.put(callback)

    def _drain_queue(self) -> None:
        if self._stopping:
            return
        while True:
            try:
                callback = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception as exc:  # noqa: BLE001 - интерфейс не должен падать
                self.log(f"Ошибка интерфейса: {exc}")
        try:
            self.after(80, self._drain_queue)
        except tk.TclError:
            self._stopping = True

    def set_busy(self, text: str | None) -> None:
        self.lbl_busy.configure(text=text or "Готово")
        self.configure(cursor="watch" if text else "")

    def work(self, job, done=None, busy_text: str = "Выполняется…") -> None:
        self.set_busy(busy_text)

        def runner() -> None:
            try:
                result = job()
            except Exception as exc:  # noqa: BLE001 - показываем пользователю
                result = exc
            self.post(lambda: self._work_done(result, done))

        threading.Thread(target=runner, daemon=True).start()

    def _work_done(self, result, done) -> None:
        self.set_busy(None)
        if isinstance(result, BaseException):
            self.log(f"Ошибка: {result}")
            messagebox.showerror(core.APP_NAME, str(result), parent=self)
            return
        if done is not None:
            done(result)

    def open_path(self, path: Path) -> None:
        if not path.exists():
            messagebox.showwarning(core.APP_NAME, f"Не найдено:\n{path}", parent=self)
            return
        try:
            if core.IS_WINDOWS:
                os.startfile(str(path))  # noqa: S606 - открытие в проводнике
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror(core.APP_NAME, f"Не удалось открыть:\n{exc}", parent=self)

    # ------------------------------------------------------------------
    # верхняя панель
    # ------------------------------------------------------------------
    def _build_top(self) -> None:
        header = ttk.Frame(self, style="Header.TFrame", padding=(18, 12, 18, 12))
        header.pack(fill="x")
        left = ttk.Frame(header, style="Header.TFrame")
        left.pack(side="left")
        ttk.Label(left, text=core.APP_NAME, style="HeaderTitle.TLabel").pack(anchor="w")
        ttk.Label(
            left,
            text="обход блокировок · YouTube WS · VPN · ИИ-помощник",
            style="HeaderSub.TLabel",
        ).pack(anchor="w")

        actions = ttk.Frame(header, style="Header.TFrame")
        actions.pack(side="right")
        self.btn_theme = ttk.Button(
            actions,
            text="Тема: тёмная" if self.theme == "light" else "Тема: светлая",
            style="Header.TButton",
            command=self.toggle_theme,
        )
        self.btn_theme.pack(side="right", padx=(8, 0))
        self.btn_elevate = ttk.Button(
            actions, text="Запустить от администратора", style="Header.TButton", command=self.elevate
        )
        self.btn_elevate.pack(side="right")
        ttk.Label(actions, text=f"v{core.VERSION}", style="HeaderSub.TLabel").pack(side="right", padx=(0, 12))

        bar = ttk.Frame(self, style="Card.TFrame", padding=(12, 8))
        bar.pack(fill="x", padx=12, pady=(10, 4))
        bar.columnconfigure(1, weight=1)
        ttk.Label(bar, text="Каталог zapret:", style="Card.TLabel").grid(row=0, column=0, sticky="w")

        self.var_zdir = tk.StringVar(value=self.cfg.get("zapret_dir", ""))
        entry = ttk.Entry(bar, textvariable=self.var_zdir)
        entry.grid(row=0, column=1, sticky="we", padx=8)
        entry.bind("<Return>", lambda _e: self.attach_dir())

        ttk.Button(bar, text="Обзор…", command=self.browse_dir).grid(row=0, column=2, padx=2)
        ttk.Button(bar, text="Подключить", command=self.attach_dir).grid(row=0, column=3, padx=2)
        ttk.Button(bar, text="Найти", command=self.autodetect_dir).grid(row=0, column=4, padx=2)

        status = ttk.Frame(self, padding=(12, 0, 12, 6))
        status.pack(fill="x")
        self.lbl_zdir = ttk.Label(status, text="сборка: —", style="Chip.TLabel")
        self.lbl_zdir.pack(side="left", padx=(0, 8))
        self.lbl_engine = ttk.Label(status, text="движок: —", style="Chip.TLabel")
        self.lbl_engine.pack(side="left", padx=(0, 8))
        self.lbl_service = ttk.Label(status, text="служба: —", style="Chip.TLabel")
        self.lbl_service.pack(side="left", padx=(0, 8))
        self.lbl_admin = ttk.Label(status, text="права: —", style="Chip.TLabel")
        self.lbl_admin.pack(side="left", padx=(0, 8))

    # ------------------------------------------------------------------
    # вкладки
    # ------------------------------------------------------------------
    def _build_tabs(self) -> None:
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        self._build_tab_simple()
        self._build_tab_apps()
        self._build_tab_repair()
        self._build_tab_vpn()
        self._build_tab_assistant()
        self._build_tab_domains()
        self._build_tab_strategies()
        self._build_tab_updates()
        self._build_tab_settings()
        self._build_tab_diagnostics()
        self._build_tab_log()

    # ------------------------------------------------------------------
    # простой режим
    # ------------------------------------------------------------------
    def _build_tab_simple(self) -> None:
        tab = ttk.Frame(self.nb, padding=10)
        self.nb.add(tab, text="Простой")
        self.tab_simple = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        state = ttk.Frame(tab, style="Card.TFrame", padding=12)
        state.grid(row=0, column=0, sticky="we")
        state.columnconfigure(0, weight=1)
        self.lbl_simple_state = ttk.Label(state, text="Обход: проверяю…", style="Title.TLabel")
        self.lbl_simple_state.grid(row=0, column=0, sticky="w")
        self.lbl_simple_hint = ttk.Label(
            state,
            text="Одна большая кнопка включает обход, вторая — добавляет сайт и его поддомены.",
            style="CardHint.TLabel",
            justify="left",
        )
        self.lbl_simple_hint.grid(row=1, column=0, sticky="w", pady=(2, 8))
        state_buttons = ttk.Frame(state, style="Card.TFrame")
        state_buttons.grid(row=2, column=0, sticky="w")
        ttk.Button(state_buttons, text="ВКЛЮЧИТЬ ОБХОД", style="Accent.TButton", command=self.simple_start).pack(
            side="left"
        )
        ttk.Button(state_buttons, text="ВЫКЛЮЧИТЬ", command=self.simple_stop).pack(side="left", padx=8)
        ttk.Button(state_buttons, text="ПРОВЕРИТЬ ВСЁ", command=self.simple_check).pack(side="left")
        ttk.Button(state_buttons, text="Настройки", command=lambda: self.nb.select(self.tab_settings)).pack(
            side="left", padx=(8, 0)
        )

        add = ttk.Labelframe(tab, text="Добавить сайт в обход", padding=10)
        add.grid(row=1, column=0, sticky="we", pady=(8, 0))
        add.columnconfigure(0, weight=1)
        ttk.Label(
            add,
            text="Вставьте ссылку или домен — например https://www.example.com/video",
            style="Hint.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self.var_simple_site = tk.StringVar()
        entry = ttk.Entry(add, textvariable=self.var_simple_site, font=("Segoe UI", 13))
        entry.grid(row=1, column=0, sticky="we", pady=(3, 8))
        entry.bind("<Return>", lambda _e: self.simple_add(False))

        self.var_simple_subs = tk.BooleanVar(value=bool(self.cfg.get("simple_subdomains", True)))
        self.var_simple_ips = tk.BooleanVar(value=bool(self.cfg.get("simple_ips", False)))
        self.var_simple_verify = tk.BooleanVar(value=bool(self.cfg.get("simple_verify", True)))
        checks = ttk.Frame(add)
        checks.grid(row=2, column=0, sticky="w")
        ttk.Checkbutton(checks, text="Найти и добавить поддомены", variable=self.var_simple_subs).pack(side="left")
        ttk.Checkbutton(checks, text="Добавить IP в ipset", variable=self.var_simple_ips).pack(side="left", padx=12)
        ttk.Checkbutton(checks, text="Проверить, что открывается", variable=self.var_simple_verify).pack(side="left")

        buttons = ttk.Frame(add)
        buttons.grid(row=3, column=0, sticky="we", pady=(8, 0))
        buttons.columnconfigure(0, weight=1)
        buttons.columnconfigure(1, weight=1)
        ttk.Button(buttons, text="ДОБАВИТЬ САЙТ", style="Big.TButton", command=lambda: self.simple_add(False)).grid(
            row=0, column=0, sticky="we", padx=(0, 6)
        )
        ttk.Button(
            buttons,
            text="НЕ ОТКРЫВАЕТСЯ? СДЕЛАТЬ ВСЁ",
            style="Accent.TButton",
            command=lambda: self.simple_add(True),
        ).grid(row=0, column=1, sticky="we", padx=(6, 0))

        bottom = ttk.Frame(tab)
        bottom.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        bottom.columnconfigure(1, weight=1)
        bottom.rowconfigure(0, weight=1)

        recent = ttk.Labelframe(bottom, text="Мои сайты", padding=6)
        recent.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        recent.columnconfigure(0, weight=1)
        recent.rowconfigure(0, weight=1)
        self.lb_simple_sites = self._listbox(recent, height=7, width=28)
        self.lb_simple_sites.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(recent, orient="vertical", command=self.lb_simple_sites.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.lb_simple_sites.configure(yscrollcommand=scroll.set)
        ttk.Button(recent, text="Убрать из обхода", command=self.simple_forget).grid(
            row=1, column=0, columnspan=2, sticky="we", pady=(6, 0)
        )

        log_box = ttk.Labelframe(bottom, text="Что делает программа", padding=6)
        log_box.grid(row=0, column=1, sticky="nsew")
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.txt_simple = self._console(log_box, height=9)
        self.txt_simple.grid(row=0, column=0, sticky="nsew")

    def _simple_log(self, text: str) -> None:
        self.txt_simple.configure(state="normal")
        self.txt_simple.insert("end", text + "\n")
        self.txt_simple.see("end")
        self.txt_simple.configure(state="disabled")

    def _clear_simple(self) -> None:
        self.txt_simple.configure(state="normal")
        self.txt_simple.delete("1.0", "end")
        self.txt_simple.configure(state="disabled")

    def _suggest_vpn(self, reason: str) -> None:
        if not bool(self.cfg.get("vpn_auto_suggest", True)):
            return
        if messagebox.askyesno(
            "Не открывается",
            reason + "\n\nВыбрать VPN-клиент и переключиться на него?",
            parent=self,
        ):
            self.nb.select(self.tab_vpn)
            self.refresh_vpn()

    def simple_add(self, full: bool = False) -> None:
        if not self.require_lists():
            return
        raw = self.var_simple_site.get().strip()
        if not raw:
            messagebox.showinfo(core.APP_NAME, "Вставьте ссылку или домен, например example.com", parent=self)
            return
        if full and not messagebox.askyesno(
            "Сделать всё",
            "Добавить сайт, починить сервисы и при необходимости перебрать все стратегии?\n\n"
            "Это может занять 1–3 минуты и требует прав администратора. Продолжить?",
            parent=self,
        ):
            return
        sub = bool(self.var_simple_subs.get())
        ips = bool(self.var_simple_ips.get())
        verify = bool(self.var_simple_verify.get())
        self.cfg.update(simple_subdomains=sub, simple_ips=ips, simple_verify=verify)
        core.save_config(self.cfg)
        self._clear_simple()

        def log(text: str) -> None:
            self.post(lambda: self._simple_log(text))

        def job() -> dict:
            if full:
                return core.fix_site_completely(self.zapret_dir, self.cfg, raw, log=log)
            return core.add_site(
                self.zapret_dir,
                self.cfg,
                raw,
                log=log,
                subdomains=sub,
                ips=ips,
                verify=verify,
            )

        def done(report: dict) -> None:
            self.refresh_domains()
            self.refresh_simple_sites()
            self.update_status()
            core.save_config(self.cfg)
            self.var_simple_site.set("")
            if full:
                if report.get("success"):
                    messagebox.showinfo(core.APP_NAME, "Готово успешно", parent=self)
                else:
                    self._suggest_vpn(f"{report.get('domain')} не открылся даже после перебора стратегий.")
            elif report.get("ok") is False:
                self._suggest_vpn(f"{report.get('domain')} не открылся.")
            self.log(
                f"Простой режим: {report.get('domain')} — "
                + ("работает" if report.get("ok") else "проверьте консоль")
            )

        self.work(job, done, busy_text="Добавляю сайт и проверяю…" if not full else "Делаю всё, чтобы сайт открылся…")

    def refresh_simple_sites(self) -> None:
        if not hasattr(self, "lb_simple_sites"):
            return
        self.lb_simple_sites.delete(0, "end")
        for site in self.cfg.get("simple_sites", []):
            self.lb_simple_sites.insert("end", site)

    def simple_forget(self) -> None:
        lists = self.require_lists()
        if not lists:
            return
        selection = self.lb_simple_sites.curselection()
        if not selection:
            messagebox.showinfo(core.APP_NAME, "Выберите сайт в списке.", parent=self)
            return
        domain = self.lb_simple_sites.get(selection[0])
        if not messagebox.askyesno(
            core.APP_NAME,
            f"Убрать {domain} из списка обхода?\n\nПоддомены останутся — их можно удалить на вкладке «Домены».",
            parent=self,
        ):
            return
        removed = lists.remove_hosts(lists.include, [domain])
        self.cfg["simple_sites"] = [
            site for site in self.cfg.get("simple_sites", []) if site != domain
        ]
        core.save_config(self.cfg)
        self.refresh_simple_sites()
        self.refresh_domains()
        self._simple_log(f"Убрано из списка обхода: {domain} (записей: {removed})")
        if removed:
            core.apply_list_changes(self.cfg, self._simple_log)

    def simple_start(self) -> None:
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        name = str(self.cfg.get("service_name") or "zapret")
        preset = self.selected_strategy()
        wide = bool(self.var_wide_app.get())

        def job() -> str:
            status = core.service_status(name)
            if status["installed"]:
                if not core.is_admin():
                    return "admin"
                core.service_action("start", name)
                time.sleep(2.0)
                return "ok" if core.service_status(name)["running"] or core.is_engine_running() else "fail"
            if preset is None:
                return "no_strategy"
            core.start_strategy(preset, self.zapret_dir, wide=wide)
            time.sleep(2.5)
            return "ok" if core.is_engine_running() else "fail"

        def done(result: str) -> None:
            messages = {
                "admin": "Для запуска службы нужны права администратора.",
                "no_strategy": "В сборке нет .bat-стратегий — установите службу через service.bat.",
                "fail": "Обход не поднялся. Проверьте права администратора и журнал.",
                "ok": "Обход включён.",
            }
            self._simple_log(messages.get(result, result))
            self.log(messages.get(result, result))
            self.update_status()

        self.work(job, done, busy_text="Включаю обход…")

    def simple_stop(self) -> None:
        name = str(self.cfg.get("service_name") or "zapret")

        def job() -> str:
            status = core.service_status(name)
            if status["running"]:
                if not core.is_admin():
                    return "Служба работает: без прав администратора её не остановить."
                result = core.service_action("stop", name)
            else:
                result = "Служба уже остановлена."
            return result + " " + core.stop_zapret(silent=True)

        def done(message: str) -> None:
            self._simple_log(message.replace("\n", " ").strip())
            self.log("Выключение обхода: " + message.replace("\n", " ").strip())
            self.update_status()

        self.work(job, done, busy_text="Выключаю обход…")

    def simple_check(self) -> None:
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        self._clear_simple()

        def log(text: str) -> None:
            self.post(lambda: self._simple_log(text))

        def job() -> dict:
            return core.check_zapret_access(self.zapret_dir, self.cfg, log=log)

        def done(report: dict) -> None:
            self.log("Простая проверка: " + ("всё доступно" if report["success"] else "есть проблемы"))
            self.update_status()
            if not report["success"]:
                self._suggest_vpn("Часть сервисов не открывается: DPI или блокировка на уровне IP.")

        self.work(job, done, busy_text="Проверяю сервисы…")

    # ------------------------------------------------------------------
    # VPN
    # ------------------------------------------------------------------
    def _build_tab_vpn(self) -> None:
        tab = ttk.Frame(self.nb, padding=10)
        self.nb.add(tab, text="VPN")
        self.tab_vpn = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        ttk.Label(
            tab,
            text=(
                "Когда zapret не помогает (блокировка IP, гео-блок, Telegram), выручает VPN.\n"
                "Устанавливать и настраивать клиент нужно самому: программе нужна только его программа запуска.\n"
                "VPN и zapret одновременно не работают — переключение делает программа."
            ),
            justify="left",
        ).grid(row=0, column=0, sticky="w")

        status = ttk.Frame(tab, style="Card.TFrame", padding=12)
        status.grid(row=1, column=0, sticky="we", pady=(8, 0))
        status.columnconfigure(0, weight=1)
        self.lbl_vpn_state = ttk.Label(status, text="VPN: проверяю…", style="Title.TLabel")
        self.lbl_vpn_state.grid(row=0, column=0, sticky="w")
        self.lbl_vpn_tunnels = ttk.Label(status, text="", style="CardHint.TLabel", justify="left")
        self.lbl_vpn_tunnels.grid(row=1, column=0, sticky="w", pady=(2, 8))
        row = ttk.Frame(status, style="Card.TFrame")
        row.grid(row=2, column=0, sticky="w")
        ttk.Button(row, text="ВЕРНУТЬСЯ НА ZAPRET", style="Accent.TButton", command=self.vpn_off).pack(side="left")
        ttk.Button(row, text="Обновить состояние", command=self.refresh_vpn).pack(side="left", padx=8)
        ttk.Button(row, text="Как это работает", command=self.vpn_help).pack(side="left")

        clients = ttk.Labelframe(tab, text="VPN-клиенты", padding=6)
        clients.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        clients.columnconfigure(0, weight=1)
        clients.rowconfigure(0, weight=1)
        line = ttk.Frame(clients)
        line.grid(row=0, column=0, sticky="nsew")
        line.columnconfigure(0, weight=1)
        line.rowconfigure(0, weight=1)
        self.canvas_vpn = tk.Canvas(line, highlightthickness=0, borderwidth=0, background=self.palette["bg"])
        self.canvas_vpn.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(line, orient="vertical", command=self.canvas_vpn.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas_vpn.configure(yscrollcommand=scroll.set)
        self.frame_vpn = ttk.Frame(self.canvas_vpn)
        self.frame_vpn.columnconfigure(0, weight=1)
        self._vpn_window = self.canvas_vpn.create_window((0, 0), window=self.frame_vpn, anchor="nw")
        self.frame_vpn.bind(
            "<Configure>", lambda _e: self.canvas_vpn.configure(scrollregion=self.canvas_vpn.bbox("all"))
        )
        self.canvas_vpn.bind(
            "<Configure>", lambda e: self.canvas_vpn.itemconfigure(self._vpn_window, width=e.width)
        )
        self.txt_vpn = self._console(tab, height=5)
        self.txt_vpn.grid(row=3, column=0, sticky="we", pady=(8, 0))
        self._vpn_items: list[dict] = []
        self.after(200, self.refresh_vpn)

    def _vpn_log(self, text: str) -> None:
        self.txt_vpn.configure(state="normal")
        self.txt_vpn.insert("end", text + "\n")
        self.txt_vpn.see("end")
        self.txt_vpn.configure(state="disabled")

    def refresh_vpn(self) -> None:
        def job() -> dict:
            return {"clients": vpn.detect_vpn_clients(), "status": vpn.vpn_status(self.cfg)}

        def done(payload: dict) -> None:
            self._vpn_items = payload["clients"]
            for child in self.frame_vpn.winfo_children():
                child.destroy()
            for index, client in enumerate(self._vpn_items):
                self._add_vpn_row(index, client)
            status = payload["status"]
            active = bool(status["active"])
            self.lbl_vpn_state.configure(
                text="VPN активен" if active else "VPN выключен · работает zapret",
                foreground=self.palette["good"] if active else self.palette["fg"],
            )
            parts = []
            if status["tunnels"]:
                parts.append("Туннели: " + ", ".join(status["tunnels"]))
            if status["clients"]:
                parts.append("Запущены: " + ", ".join(item["title"] for item in status["clients"]))
            if not active:
                parts.append("Служба zapret: " + status["zapret"]["state"])
            self.lbl_vpn_tunnels.configure(text=" · ".join(parts) or "Активных туннелей не найдено")

        self.work(job, done, busy_text="Ищу VPN-клиенты…")

    def _add_vpn_row(self, index: int, client: dict) -> None:
        row = ttk.Frame(self.frame_vpn, style="Card.TFrame", padding=(8, 6))
        row.grid(row=index, column=0, sticky="we", pady=2)
        row.columnconfigure(0, weight=1)
        title = ttk.Label(row, text=client["title"], style="Card.TLabel", font=("Segoe UI", 10, "bold"))
        title.grid(row=0, column=0, sticky="w")
        state = "найден: " + client["path"] if client["detected"] else "не найден на этом компьютере"
        ttk.Label(row, text=state + " · " + client["hint"], style="CardHint.TLabel", wraplength=720).grid(
            row=1, column=0, sticky="w"
        )
        buttons = ttk.Frame(row, style="Card.TFrame")
        buttons.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        if client["detected"]:
            ttk.Button(
                buttons,
                text="ВКЛЮЧИТЬ VPN",
                style="Good.TButton",
                command=lambda c=client: self.vpn_on(c),
            ).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Скачать", command=lambda c=client: webbrowser.open(c["url"])).pack(side="left")

    def vpn_on(self, client: dict | None = None) -> None:
        if client is None:
            client = next((item for item in self._vpn_items if item["detected"]), None)
        if client is None:
            messagebox.showinfo(
                core.APP_NAME,
                "Ни один VPN-клиент не найден. Нажмите «Скачать» у нужного клиента, установите его и обновите список.",
                parent=self,
            )
            return
        self.cfg["vpn_last_client"] = client["key"]
        core.save_config(self.cfg)
        self._vpn_log(f"Включаю VPN: {client['title']}…")

        def log(text: str) -> None:
            self.post(lambda: self._vpn_log(text))

        def job() -> dict:
            return vpn.activate_vpn(client, self.cfg, log=log)

        def done(report: dict) -> None:
            self.log(f"VPN: запущен {client['title']}")
            self.update_status()
            self.refresh_vpn()

        self.work(job, done, busy_text=f"Переключаюсь на {client['title']}…")

    def vpn_off(self) -> None:
        self._vpn_log("Возвращаю zapret…")

        def log(text: str) -> None:
            self.post(lambda: self._vpn_log(text))

        def job() -> dict:
            return vpn.deactivate_vpn(self.cfg, log=log)

        def done(report: dict) -> None:
            self.log("VPN выключен, zapret запущен" if report["started"] else "VPN выключен")
            self.update_status()
            self.refresh_vpn()

        self.work(job, done, busy_text="Возвращаю zapret…")

    def vpn_help(self) -> None:
        messagebox.showinfo("VPN и zapret", vpn.vpn_help_text(), parent=self)

    # ------------------------------------------------------------------
    # ИИ-ассистент
    # ------------------------------------------------------------------
    def _build_tab_assistant(self) -> None:
        tab = ttk.Frame(self.nb, padding=10)
        self.nb.add(tab, text="ИИ")
        self.tab_assistant = tab
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(0, weight=1)

        chat_box = ttk.Labelframe(tab, text="Qwen · ассистент ZapretControl", padding=6)
        chat_box.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        chat_box.columnconfigure(0, weight=1)
        chat_box.rowconfigure(0, weight=1)

        self.txt_chat = self._console(chat_box, height=20)
        self.txt_chat.grid(row=0, column=0, columnspan=2, sticky="nsew")

        self.var_assistant = tk.StringVar()
        entry = ttk.Entry(chat_box, textvariable=self.var_assistant, font=("Segoe UI", 11))
        entry.grid(row=1, column=0, sticky="we", pady=(8, 0), padx=(0, 6))
        entry.bind("<Return>", lambda _e: self.assistant_send())
        self.btn_assistant_send = ttk.Button(
            chat_box, text="Отправить", style="Accent.TButton", command=self.assistant_send
        )
        self.btn_assistant_send.grid(row=1, column=1, sticky="e", pady=(8, 0))

        quick = ttk.Frame(chat_box)
        quick.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        for title, prompt in (
            ("Проверь всё", "проверь всё"),
            ("Почини YouTube", "почини YouTube и Discord"),
            ("YouTube WS", "включи YouTube WS"),
            ("Статус", "статус"),
            ("Что ты умеешь?", "что ты умеешь"),
        ):
            ttk.Button(quick, text=title, command=lambda p=prompt: self.assistant_send(p)).pack(
                side="left", padx=(0, 6)
            )
        ttk.Button(quick, text="Очистить", command=self._clear_chat).pack(side="left")

        side = ttk.Labelframe(tab, text="Мозг ассистента", padding=10)
        side.grid(row=0, column=1, sticky="nsew")
        side.columnconfigure(0, weight=1)

        self.lbl_brain = ttk.Label(side, text="", style="Heading.TLabel", wraplength=290)
        self.lbl_brain.grid(row=0, column=0, sticky="w")
        ttk.Label(
            side,
            text=(
                "Встроенный мозг работает всегда и без интернета.\n"
                "Qwen добавляет свободный разговор — он запускается локально."
            ),
            style="Hint.TLabel",
            justify="left",
            wraplength=290,
        ).grid(row=1, column=0, sticky="w", pady=(2, 8))

        self.var_qwen = tk.BooleanVar(value=bool(self.cfg.get("qwen_enabled", False)))
        ttk.Checkbutton(
            side, text="Использовать локальный Qwen", variable=self.var_qwen, command=self._sync_assistant_cfg
        ).grid(row=2, column=0, sticky="w")

        ttk.Label(side, text="Адрес сервера (Ollama / LM Studio):", style="Hint.TLabel").grid(
            row=3, column=0, sticky="w", pady=(8, 0)
        )
        self.var_qwen_endpoint = tk.StringVar(value=str(self.cfg.get("qwen_endpoint") or "http://127.0.0.1:11434"))
        ttk.Entry(side, textvariable=self.var_qwen_endpoint).grid(row=4, column=0, sticky="we")

        ttk.Label(side, text="Модель:", style="Hint.TLabel").grid(row=5, column=0, sticky="w", pady=(6, 0))
        self.var_qwen_model = tk.StringVar(value=str(self.cfg.get("qwen_model") or "qwen2.5:3b-instruct"))
        ttk.Entry(side, textvariable=self.var_qwen_model).grid(row=6, column=0, sticky="we")

        qwen_buttons = ttk.Frame(side)
        qwen_buttons.grid(row=7, column=0, sticky="we", pady=(8, 0))
        ttk.Button(qwen_buttons, text="Проверить Qwen", command=self.check_qwen).pack(side="left")
        ttk.Button(qwen_buttons, text="Как подключить", command=self.show_qwen_help).pack(side="left", padx=6)

        self.lbl_qwen = ttk.Label(side, text="", style="Hint.TLabel", justify="left", wraplength=290)
        self.lbl_qwen.grid(row=8, column=0, sticky="w", pady=(8, 0))

        ttk.Separator(side).grid(row=9, column=0, sticky="we", pady=10)
        ttk.Label(
            side,
            text=(
                "Примеры:\n"
                "«добавь сайт rutracker.org»\n"
                "«почини YouTube и Telegram»\n"
                "«включи YouTube WS ws-fake»\n"
                "«включи VPN» / «верни zapret»\n"
                "«проверь всё» / «статус»"
            ),
            style="Hint.TLabel",
            justify="left",
        ).grid(row=10, column=0, sticky="w")
        self._update_brain_label()
        self._append_chat(
            "Qwen: Привет! Я ассистент ZapretControl. Могу добавить сайт, починить сервисы, "
            "перебрать стратегии, включить YouTube WS или VPN. Напишите «что ты умеешь».",
            "bot",
        )

    def _update_brain_label(self) -> None:
        if bool(self.cfg.get("qwen_enabled", False)):
            text = "Qwen (локально)"
        else:
            text = "Встроенный мозг"
        if hasattr(self, "lbl_brain"):
            self.lbl_brain.configure(text=text)

    def _append_chat(self, text: str, tag: str = "bot") -> None:
        self.txt_chat.configure(state="normal")
        if self.txt_chat.index("end-1c") != "1.0":
            self.txt_chat.insert("end", "\n")
        self.txt_chat.insert("end", text + "\n", tag)
        self.txt_chat.see("end")
        self.txt_chat.configure(state="disabled")

    def _clear_chat(self) -> None:
        self.txt_chat.configure(state="normal")
        self.txt_chat.delete("1.0", "end")
        self.txt_chat.configure(state="disabled")

    def _sync_assistant_cfg(self) -> None:
        self.cfg["qwen_enabled"] = bool(self.var_qwen.get())
        self.cfg["qwen_endpoint"] = self.var_qwen_endpoint.get().strip() or "http://127.0.0.1:11434"
        self.cfg["qwen_model"] = self.var_qwen_model.get().strip() or "qwen2.5:3b-instruct"
        core.save_config(self.cfg)
        self._update_brain_label()

    def _assistant_context_data(self) -> dict:
        context: dict = {
            "zapret_dir": str(self.zapret_dir or ""),
            "engine": core.is_engine_running(),
            "admin": core.is_admin(),
            "service": core.service_status(self.cfg.get("service_name", "zapret"))["state"],
        }
        if self.zapret_dir:
            context["version"] = core.local_zapret_version(self.zapret_dir)
            context["youtube_ws"] = core.YOUTUBE_WS_MODES.get(
                core.read_youtube_ws_mode(self.zapret_dir), ""
            )
        try:
            context["vpn"] = vpn.vpn_active()
        except Exception:  # noqa: BLE001 - определение туннеля не должно ломать чат
            context["vpn"] = None
        return context

    def assistant_send(self, text: str | None = None) -> None:
        if self._assistant_busy:
            return
        prompt = (text if text is not None else self.var_assistant.get()).strip()
        if not prompt:
            return
        self.var_assistant.set("")
        self._append_chat("Вы: " + prompt, "user")
        self._sync_assistant_cfg()
        self._assistant_busy = True
        self.btn_assistant_send.state(["disabled"])

        def job() -> dict:
            return assistant.Assistant(self.cfg).think(prompt, self._assistant_context_data())

        def done(result: dict) -> None:
            self._assistant_busy = False
            self.btn_assistant_send.state(["!disabled"])
            source = "Qwen" if result.get("source") == "qwen" else "Помощник"
            self._append_chat(f"{source}: {result.get('text', '')}", "bot")
            if result.get("note"):
                self._append_chat(result["note"], "note")
            action = result.get("action")
            if action:
                self._assistant_dispatch(action)

        self.work(job, done, busy_text="Ассистент думает…")

    def _assistant_dispatch(self, action: dict) -> None:
        name = action.get("name", "")
        arg = action.get("arg", "")
        if name == "status":
            self.update_status()
        elif name == "settings":
            self.nb.select(self.tab_settings)
        elif name == "add":
            self.nb.select(self.tab_simple)
            self.var_simple_site.set(arg)
            self._append_chat(f"Открыл простой режим и добавляю {arg}.", "note")
            self.simple_add(False)
        elif name == "repair":
            self.nb.select(self.tab_repair)
            self.run_repair(confirm=False)
        elif name == "check":
            self.nb.select(self.tab_repair)
            self.run_check()
            self._append_chat("Проверка запущена — результат на вкладке «Ремонт».", "note")
        elif name == "strategy":
            self.nb.select(self.tab_repair)
            self.run_strategy_fix(confirm=False, hosts=[])
        elif name == "vpn":
            self.nb.select(self.tab_vpn)
            if arg == "off":
                self.vpn_off()
            else:
                client = next(
                    (
                        item
                        for item in self._vpn_items
                        if item["key"] == self.cfg.get("vpn_last_client") and item["detected"]
                    ),
                    None,
                ) or next((item for item in self._vpn_items if item["detected"]), None)
                if client is None:
                    self._append_chat(
                        "VPN-клиент не найден. На вкладке «VPN» нажмите «Скачать» у Happ/MantaRay/Amnezia, "
                        "установите и обновите список.",
                        "note",
                    )
                else:
                    self.vpn_on(client)
        elif name == "youtube_ws":
            self._apply_ws_from_assistant(arg)
        elif name == "stop":
            self.simple_stop()
        elif name == "start":
            self.simple_start()

    def _apply_ws_from_assistant(self, mode: str) -> None:
        if not self.zapret_dir:
            self._append_chat("Сначала подключите каталог zapret.", "note")
            return

        def log(text: str) -> None:
            self.post(lambda: (self._append_chat(text, "note"), self.log(text)))

        def job() -> dict:
            return core.apply_youtube_ws_mode(self.zapret_dir, self.cfg, mode, log=log)

        def done(report: dict) -> None:
            if hasattr(self, "var_ws_mode"):
                self.var_ws_mode.set(core.YOUTUBE_WS_MODES.get(report["mode"], report["mode"]))
            if report.get("applied"):
                self._append_chat(f"Готово: YouTube WS — {report['mode']}.", "bot")
            else:
                self._append_chat(report.get("message", "Режим не применён."), "note")
            self.update_status()

        self.work(job, done, busy_text="Применяю режим YouTube WS…")

    def check_qwen(self) -> None:
        self._sync_assistant_cfg()

        def job() -> tuple[bool, str]:
            return assistant.Assistant(self.cfg).check_qwen()

        def done(payload: tuple[bool, str]) -> None:
            ok, message = payload
            self.lbl_qwen.configure(
                text=message, foreground=self.palette["good"] if ok else self.palette["bad"]
            )
            self._append_chat("Qwen: " + message if ok else "Qwen: " + message, "bot" if ok else "note")

        self.work(job, done, busy_text="Проверяю Qwen…")

    def show_qwen_help(self) -> None:
        messagebox.showinfo("Как подключить Qwen", assistant.qwen_setup_text(), parent=self)

    # ------------------------------------------------------------------
    # расширенные настройки
    # ------------------------------------------------------------------
    def _build_tab_settings(self) -> None:
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Настройки")
        self.tab_settings = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)

        self.canvas_settings = tk.Canvas(tab, highlightthickness=0, borderwidth=0, background=self.palette["bg"])
        self.canvas_settings.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tab, orient="vertical", command=self.canvas_settings.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas_settings.configure(yscrollcommand=scroll.set)

        inner = ttk.Frame(self.canvas_settings, padding=12)
        inner.columnconfigure(0, weight=1, uniform="settings")
        inner.columnconfigure(1, weight=1, uniform="settings")
        window = self.canvas_settings.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: self.canvas_settings.configure(scrollregion=self.canvas_settings.bbox("all")))
        self.canvas_settings.bind(
            "<Configure>", lambda e: self.canvas_settings.itemconfigure(window, width=e.width)
        )

        general = ttk.Labelframe(inner, text="Общие", padding=10)
        general.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
        general.columnconfigure(1, weight=1)
        ttk.Label(general, text="Тема оформления:").grid(row=0, column=0, sticky="w")
        self.var_theme = tk.StringVar(value="Тёмная" if self.theme == "dark" else "Светлая")
        ttk.Combobox(general, textvariable=self.var_theme, values=("Светлая", "Тёмная"), state="readonly").grid(
            row=0, column=1, sticky="we", padx=(8, 0)
        )
        self.var_autostart = tk.BooleanVar(value=core.is_autostart_enabled() or bool(self.cfg.get("autostart")))
        self.var_auto_updates = tk.BooleanVar(value=bool(self.cfg.get("auto_check_updates", False)))
        self.var_auto_restart = tk.BooleanVar(value=bool(self.cfg.get("auto_restart", True)))
        ttk.Checkbutton(general, text="Запускать вместе с Windows", variable=self.var_autostart).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        ttk.Checkbutton(
            general, text="Проверять обновления zapret при запуске", variable=self.var_auto_updates
        ).grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(
            general, text="Перезапускать службу сразу после правки списков", variable=self.var_auto_restart
        ).grid(row=3, column=0, columnspan=2, sticky="w")

        simple = ttk.Labelframe(inner, text="Простой режим и проверка", padding=10)
        simple.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        simple.columnconfigure(1, weight=1)
        self.var_set_subs = tk.BooleanVar(value=bool(self.cfg.get("simple_subdomains", True)))
        self.var_set_ips = tk.BooleanVar(value=bool(self.cfg.get("simple_ips", False)))
        self.var_set_verify = tk.BooleanVar(value=bool(self.cfg.get("simple_verify", True)))
        ttk.Checkbutton(simple, text="Искать поддомены при добавлении сайта", variable=self.var_set_subs).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(simple, text="Добавлять IP сайта в ipset", variable=self.var_set_ips).grid(
            row=1, column=0, columnspan=2, sticky="w"
        )
        ttk.Checkbutton(simple, text="Сразу проверять, что сайт открывается", variable=self.var_set_verify).grid(
            row=2, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(simple, text="Максимум поддоменов:").grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.var_set_max_subs = tk.StringVar(value=str(self.cfg.get("simple_max_subdomains", 300)))
        ttk.Spinbox(simple, from_=10, to=2000, textvariable=self.var_set_max_subs, width=8).grid(
            row=3, column=1, sticky="e", padx=(8, 0), pady=(8, 0)
        )
        ttk.Label(simple, text="Таймаут проверки, сек:").grid(row=4, column=0, sticky="w")
        self.var_set_timeout = tk.StringVar(value=str(self.cfg.get("check_timeout", 8.0)))
        ttk.Spinbox(simple, from_=2, to=60, textvariable=self.var_set_timeout, width=8).grid(
            row=4, column=1, sticky="e", padx=(8, 0)
        )

        brain = ttk.Labelframe(inner, text="ИИ-ассистент", padding=10)
        brain.grid(row=1, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
        brain.columnconfigure(0, weight=1)
        self.var_set_assistant = tk.BooleanVar(value=bool(self.cfg.get("assistant_enabled", True)))
        ttk.Checkbutton(brain, text="Включить вкладку ИИ-ассистента", variable=self.var_set_assistant).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            brain,
            text="Qwen, адрес сервера и модель настраиваются на вкладке «ИИ».",
            style="Hint.TLabel",
            wraplength=380,
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(4, 6))
        brain_buttons = ttk.Frame(brain)
        brain_buttons.grid(row=2, column=0, sticky="w")
        ttk.Button(brain_buttons, text="Открыть ИИ", command=lambda: self.nb.select(self.tab_assistant)).pack(
            side="left"
        )
        ttk.Button(brain_buttons, text="Как подключить Qwen", command=self.show_qwen_help).pack(
            side="left", padx=6
        )

        vpn_box = ttk.Labelframe(inner, text="VPN", padding=10)
        vpn_box.grid(row=1, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        vpn_box.columnconfigure(1, weight=1)
        self.var_set_vpn_suggest = tk.BooleanVar(value=bool(self.cfg.get("vpn_auto_suggest", True)))
        ttk.Checkbutton(
            vpn_box, text="Предлагать VPN, когда zapret не справился", variable=self.var_set_vpn_suggest
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(vpn_box, text="Клиент по умолчанию:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        vpn_clients = vpn.detect_vpn_clients()
        self._settings_vpn_clients = vpn_clients
        self.var_set_vpn_client = tk.StringVar(
            value=next((c["title"] for c in vpn_clients if c["key"] == self.cfg.get("vpn_last_client")), "")
        )
        ttk.Combobox(
            vpn_box,
            textvariable=self.var_set_vpn_client,
            values=[c["title"] for c in vpn_clients if c["detected"]],
            state="readonly",
        ).grid(row=1, column=1, sticky="we", padx=(8, 0), pady=(8, 0))
        ttk.Label(
            vpn_box,
            text="Клиенты и их установка — на вкладке «VPN».",
            style="Hint.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        paths = ttk.Labelframe(inner, text="Служба и файлы списков (продвинутое)", padding=10)
        paths.grid(row=2, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
        paths.columnconfigure(1, weight=1)
        ttk.Label(paths, text="Имя службы:").grid(row=0, column=0, sticky="w")
        self.var_set_service = tk.StringVar(value=str(self.cfg.get("service_name") or "zapret"))
        ttk.Entry(paths, textvariable=self.var_set_service).grid(row=0, column=1, sticky="we", padx=(8, 0))
        self._settings_file_vars: dict[str, tk.StringVar] = {}
        rows = (
            ("include_file", "Список обхода:"),
            ("exclude_file", "Список исключений:"),
            ("ipset_file", "ipset:"),
            ("ipset_exclude_file", "ipset-исключения:"),
        )
        for index, (key, title) in enumerate(rows, start=1):
            ttk.Label(paths, text=title).grid(row=index, column=0, sticky="w", pady=(4, 0))
            var = tk.StringVar(value=str(self.cfg.get(key) or ""))
            self._settings_file_vars[key] = var
            line = ttk.Frame(paths)
            line.grid(row=index, column=1, sticky="we", padx=(8, 0), pady=(4, 0))
            line.columnconfigure(0, weight=1)
            ttk.Entry(line, textvariable=var).grid(row=0, column=0, sticky="we")
            ttk.Button(line, text="…", width=3, command=lambda k=key: self._browse_setting_file(k)).grid(
                row=0, column=1, padx=(4, 0)
            )
        ttk.Label(
            paths,
            text="Пустое поле = программа выберет файл сама (по выбранной стратегии).",
            style="Hint.TLabel",
            wraplength=380,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

        backups = ttk.Labelframe(inner, text="Резервные копии списков", padding=10)
        backups.grid(row=2, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        backups.columnconfigure(0, weight=1)
        ttk.Label(
            backups,
            text="Перед каждой правкой сохраняется копия. Можно вернуть любую.",
            style="Hint.TLabel",
            wraplength=380,
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        self.var_backup = tk.StringVar()
        self.cmb_backup = ttk.Combobox(backups, textvariable=self.var_backup, state="readonly")
        self.cmb_backup.grid(row=1, column=0, sticky="we", pady=(6, 4))
        target_line = ttk.Frame(backups)
        target_line.grid(row=2, column=0, sticky="we")
        target_line.columnconfigure(1, weight=1)
        ttk.Label(target_line, text="Вернуть в:").grid(row=0, column=0, sticky="w")
        self.var_backup_target = tk.StringVar(value="Список обхода")
        ttk.Combobox(
            target_line,
            textvariable=self.var_backup_target,
            values=("Список обхода", "Исключения", "ipset"),
            state="readonly",
        ).grid(row=0, column=1, sticky="we", padx=(8, 0))
        backup_buttons = ttk.Frame(backups)
        backup_buttons.grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Button(backup_buttons, text="Обновить список", command=self.refresh_backups).pack(side="left")
        ttk.Button(backup_buttons, text="Восстановить", command=self.restore_backup).pack(side="left", padx=6)

        actions = ttk.Frame(inner)
        actions.grid(row=3, column=0, columnspan=2, sticky="we", pady=(4, 0))
        ttk.Button(actions, text="СОХРАНИТЬ", style="Accent.TButton", command=self.save_settings).pack(side="left")
        ttk.Button(actions, text="Экспорт…", command=self.export_settings).pack(side="left", padx=6)
        ttk.Button(actions, text="Импорт…", command=self.import_settings).pack(side="left")
        ttk.Button(actions, text="Сбросить к умолчаниям", command=self.reset_settings).pack(side="left", padx=6)
        ttk.Label(
            actions,
            text="Настройки хранятся в " + str(core.config_dir()),
            style="Hint.TLabel",
        ).pack(side="right")

        self._backup_paths: list[Path] = []
        self.refresh_backups()

    def _browse_setting_file(self, key: str) -> None:
        path = filedialog.askopenfilename(parent=self, title="Выберите файл списка", filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")])
        if path:
            self._settings_file_vars[key].set(path)

    def refresh_backups(self) -> None:
        if not hasattr(self, "cmb_backup"):
            return
        self._backup_paths = core.list_backups()
        self.cmb_backup.configure(values=[path.name for path in self._backup_paths[:100]])
        if self._backup_paths:
            self.var_backup.set(self._backup_paths[0].name)
        else:
            self.var_backup.set("")

    def restore_backup(self) -> None:
        lists = self.require_lists()
        if not lists:
            return
        name = self.var_backup.get()
        path = next((item for item in self._backup_paths if item.name == name), None)
        if path is None:
            messagebox.showinfo(core.APP_NAME, "Выберите резервную копию.", parent=self)
            return
        target_key = {"Список обхода": "include", "Исключения": "exclude", "ipset": "ipset"}[
            self.var_backup_target.get()
        ]
        target = lists.paths[target_key]
        if not messagebox.askyesno(
            core.APP_NAME,
            f"Заменить {target.name} содержимым копии «{path.name}»?\n\nТекущий файл тоже будет сохранён.",
            parent=self,
        ):
            return
        try:
            snapshot = core.restore_backup(path, target)
        except OSError as exc:
            messagebox.showerror(core.APP_NAME, f"Не удалось восстановить: {exc}", parent=self)
            return
        self.log(f"Восстановлен {target.name} из {path.name}")
        if snapshot:
            self.log(f"Текущая версия сохранена: {snapshot.name}")
        self.refresh_domains()
        self.refresh_backups()
        core.apply_list_changes(self.cfg, self.log)

    def _load_settings_fields(self) -> None:
        self.var_theme.set("Тёмная" if self.cfg.get("theme") == "dark" else "Светлая")
        self.var_autostart.set(core.is_autostart_enabled() or bool(self.cfg.get("autostart")))
        self.var_auto_updates.set(bool(self.cfg.get("auto_check_updates", False)))
        self.var_auto_restart.set(bool(self.cfg.get("auto_restart", True)))
        self.var_set_subs.set(bool(self.cfg.get("simple_subdomains", True)))
        self.var_set_ips.set(bool(self.cfg.get("simple_ips", False)))
        self.var_set_verify.set(bool(self.cfg.get("simple_verify", True)))
        self.var_set_max_subs.set(str(self.cfg.get("simple_max_subdomains", 300)))
        self.var_set_timeout.set(str(self.cfg.get("check_timeout", 8.0)))
        self.var_set_assistant.set(bool(self.cfg.get("assistant_enabled", True)))
        self.var_set_vpn_suggest.set(bool(self.cfg.get("vpn_auto_suggest", True)))
        self.var_set_service.set(str(self.cfg.get("service_name") or "zapret"))
        for key, var in self._settings_file_vars.items():
            var.set(str(self.cfg.get(key) or ""))
        self.var_set_vpn_client.set(
            next(
                (c["title"] for c in self._settings_vpn_clients if c["key"] == self.cfg.get("vpn_last_client")),
                "",
            )
        )
        if hasattr(self, "var_qwen"):
            self.var_qwen.set(bool(self.cfg.get("qwen_enabled", False)))
            self.var_qwen_endpoint.set(str(self.cfg.get("qwen_endpoint") or "http://127.0.0.1:11434"))
            self.var_qwen_model.set(str(self.cfg.get("qwen_model") or "qwen2.5:3b-instruct"))
            self._update_brain_label()

    def save_settings(self) -> None:
        cfg = self.cfg
        cfg["theme"] = "dark" if self.var_theme.get() == "Тёмная" else "light"
        cfg["autostart"] = bool(self.var_autostart.get())
        cfg["auto_check_updates"] = bool(self.var_auto_updates.get())
        cfg["auto_restart"] = bool(self.var_auto_restart.get())
        cfg["simple_subdomains"] = bool(self.var_set_subs.get())
        cfg["simple_ips"] = bool(self.var_set_ips.get())
        cfg["simple_verify"] = bool(self.var_set_verify.get())
        cfg["assistant_enabled"] = bool(self.var_set_assistant.get())
        cfg["vpn_auto_suggest"] = bool(self.var_set_vpn_suggest.get())
        cfg["service_name"] = self.var_set_service.get().strip() or "zapret"
        for key, var in self._settings_file_vars.items():
            cfg[key] = var.get().strip()
        client = next(
            (c for c in self._settings_vpn_clients if c["title"] == self.var_set_vpn_client.get()), None
        )
        if client is not None:
            cfg["vpn_last_client"] = client["key"]
        try:
            cfg["simple_max_subdomains"] = int(float(self.var_set_max_subs.get()))
        except ValueError:
            cfg["simple_max_subdomains"] = 300
        try:
            cfg["check_timeout"] = float(self.var_set_timeout.get().replace(",", "."))
        except ValueError:
            cfg["check_timeout"] = 8.0
        core.sanitize_config(cfg)
        core.save_config(cfg)
        try:
            if cfg["autostart"] != core.is_autostart_enabled():
                self.log(core.set_autostart(cfg["autostart"]))
        except (OSError, RuntimeError) as exc:
            self.log(f"Автозапуск не изменился: {exc}")
        if cfg["theme"] != self.theme:
            self.toggle_theme()
        if self.zapret_dir:
            self.rebuild_lists()
            self.refresh_domains()
        self.update_status()
        self.log("Настройки сохранены")

    def export_settings(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Экспорт настроек",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="zapretcontrol-settings.json",
        )
        if not path:
            return
        try:
            core.export_settings(path, self.cfg)
        except OSError as exc:
            messagebox.showerror(core.APP_NAME, f"Не удалось сохранить: {exc}", parent=self)
            return
        self.log(f"Настройки экспортированы: {path}")

    def import_settings(self) -> None:
        path = filedialog.askopenfilename(
            parent=self, title="Импорт настроек", filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")]
        )
        if not path:
            return
        try:
            imported = core.import_settings(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(core.APP_NAME, f"Файл не подошёл: {exc}", parent=self)
            return
        if not messagebox.askyesno(
            core.APP_NAME,
            "Заменить текущие настройки импортированными?\n\nСписки доменов не изменятся.",
            parent=self,
        ):
            return
        self.cfg.clear()
        self.cfg.update(imported)
        core.save_config(self.cfg)
        self._load_settings_fields()
        if self.cfg["theme"] != self.theme:
            self.toggle_theme()
        if self.zapret_dir:
            self.rebuild_lists()
            self.refresh_domains()
        self.log(f"Настройки импортированы: {path}")

    def reset_settings(self) -> None:
        if not messagebox.askyesno(
            core.APP_NAME,
            "Вернуть все настройки к значениям по умолчанию?\n\nПуть к zapret, программы и списки сохранятся.",
            parent=self,
        ):
            return
        keep = {
            "zapret_dir": self.cfg.get("zapret_dir", ""),
            "apps": self.cfg.get("apps", []),
            "apps_needed": self.cfg.get("apps_needed", []),
            "simple_sites": self.cfg.get("simple_sites", []),
        }
        self.cfg.clear()
        self.cfg.update(core.sanitize_config({**core.DEFAULT_CONFIG, **keep}))
        core.save_config(self.cfg)
        self._load_settings_fields()
        try:
            core.set_autostart(False)
        except (OSError, RuntimeError):
            pass
        if self.theme != "light":
            self.toggle_theme()
        if self.zapret_dir:
            self.rebuild_lists()
            self.refresh_domains()
        self.log("Настройки сброшены к умолчаниям")

    def _build_tab_domains(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Домены и поддомены")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        tab.rowconfigure(2, weight=1)

        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="nsew")
        top.columnconfigure(0, weight=3)
        top.columnconfigure(1, weight=2)

        # --- домен и семейства
        add = ttk.Labelframe(top, text="Добавить домен", padding=8)
        add.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        add.columnconfigure(0, weight=1)

        ttk.Label(add, text="Домен, ссылка или *.домен").grid(row=0, column=0, columnspan=2, sticky="w")
        self.var_domain = tk.StringVar()
        entry = ttk.Entry(add, textvariable=self.var_domain)
        entry.grid(row=1, column=0, columnspan=2, sticky="we", pady=(2, 6))
        entry.bind("<Return>", lambda _e: self.add_domain(False))

        ttk.Button(add, text="В обход", command=lambda: self.add_domain(False)).grid(row=2, column=0, sticky="we")
        ttk.Button(add, text="В исключения", command=lambda: self.add_domain(True)).grid(
            row=2, column=1, sticky="we", padx=(6, 0)
        )
        ttk.Label(add, text=HINT_SUBDOMAINS, style="Hint.TLabel", justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )

        families = ttk.Labelframe(top, text="Готовые семейства сервисов", padding=8)
        families.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        families.columnconfigure(0, weight=1)

        self.var_family = tk.StringVar(value=family_titles()[0] if family_titles() else "")
        combo = ttk.Combobox(families, textvariable=self.var_family, values=family_titles(), state="readonly")
        combo.grid(row=0, column=0, columnspan=2, sticky="we")
        combo.bind("<<ComboboxSelected>>", lambda _e: self.show_family_info())
        self.lbl_family = ttk.Label(families, text="", style="Hint.TLabel", justify="left", wraplength=330)
        self.lbl_family.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 6))
        ttk.Button(families, text="Добавить (обход)", command=lambda: self.add_family("include")).grid(
            row=2, column=0, sticky="we"
        )
        ttk.Button(families, text="Добавить (исключение)", command=lambda: self.add_family("exclude")).grid(
            row=2, column=1, sticky="we", padx=(6, 0)
        )
        self.show_family_info()

        # --- поддомены
        subs = ttk.Labelframe(tab, text="Поддомены домена (семейство)", padding=8)
        subs.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        subs.columnconfigure(0, weight=1)
        subs.rowconfigure(3, weight=1)

        line = ttk.Frame(subs)
        line.grid(row=0, column=0, sticky="we")
        line.columnconfigure(1, weight=1)
        ttk.Label(line, text="Домен:").grid(row=0, column=0, sticky="w")
        self.var_sub_entry = tk.StringVar()
        ttk.Entry(line, textvariable=self.var_sub_entry).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(line, text="crt.sh", command=lambda: self.search_subdomains("crt")).grid(
            row=0, column=2, padx=2
        )
        ttk.Button(line, text="DNS-перебор", command=lambda: self.search_subdomains("dns")).grid(
            row=0, column=3, padx=2
        )
        ttk.Button(line, text="Стоп", command=self.cancel_subdomains).grid(row=0, column=4, padx=2)

        self.lbl_subs = ttk.Label(subs, text="Найдено: 0", style="Hint.TLabel")
        self.lbl_subs.grid(row=1, column=0, sticky="w", pady=(6, 0))

        list_line = ttk.Frame(subs)
        list_line.grid(row=2, column=0, columnspan=2, sticky="nsew")
        list_line.columnconfigure(0, weight=1)
        list_line.rowconfigure(1, weight=1)

        self.lb_subs = self._listbox(list_line, selectmode="extended", height=7)
        self.lb_subs.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_line, orient="vertical", command=self.lb_subs.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.lb_subs.configure(yscrollcommand=scroll.set)

        actions = ttk.Frame(list_line)
        actions.grid(row=2, column=0, columnspan=2, sticky="we", pady=(6, 0))
        ttk.Button(actions, text="Добавить выбранные", command=lambda: self.add_subdomains("selected")).pack(
            side="left"
        )
        ttk.Button(actions, text="Добавить все", command=lambda: self.add_subdomains("all")).pack(
            side="left", padx=6
        )
        ttk.Button(actions, text="IP выбранных → ipset", command=self.subdomains_to_ipset).pack(side="left")
        ttk.Button(actions, text="Очистить", command=self.clear_subdomains).pack(side="right")

        # --- текущие списки
        current = ttk.Labelframe(tab, text="Пользовательские списки zapret", padding=8)
        current.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        current.columnconfigure(0, weight=1)
        current.rowconfigure(2, weight=1)

        self.lbl_targets = ttk.Label(current, text="Целевые файлы: —", style="Hint.TLabel")
        self.lbl_targets.grid(row=0, column=0, sticky="w", pady=(0, 4))

        tree_line = ttk.Frame(current)
        tree_line.grid(row=1, column=0, sticky="nsew")
        tree_line.columnconfigure(0, weight=1)
        tree_line.rowconfigure(0, weight=1)

        self.tree_domains = ttk.Treeview(
            tree_line, columns=("domain", "kind"), show="headings", height=6, selectmode="extended"
        )
        self.tree_domains.heading("domain", text="Домен")
        self.tree_domains.heading("kind", text="Список")
        self.tree_domains.column("domain", width=420)
        self.tree_domains.column("kind", width=130, stretch=False)
        self.tree_domains.grid(row=0, column=0, sticky="nsew")
        tree_scroll = ttk.Scrollbar(tree_line, orient="vertical", command=self.tree_domains.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree_domains.configure(yscrollcommand=tree_scroll.set)

        row = ttk.Frame(current)
        row.grid(row=2, column=0, sticky="we", pady=(6, 0))
        ttk.Button(row, text="Обновить", command=self.refresh_domains).pack(side="left")
        ttk.Button(row, text="Удалить выбранные", command=self.delete_domains).pack(side="left", padx=6)
        ttk.Button(row, text="Открыть файл обхода", command=lambda: self.open_list_file("include")).pack(
            side="left"
        )
        ttk.Button(row, text="Открыть файл исключений", command=lambda: self.open_list_file("exclude")).pack(
            side="left", padx=6
        )
        ttk.Button(row, text="Папка списков", command=lambda: self.open_lists_folder()).pack(side="right")

    def _build_tab_apps(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Приложения")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)

        ttk.Label(
            tab,
            text=(
                "Отметьте галочками программы, которые нужны,\n"
                "и нажмите большую кнопку — откроются все отмеченные сразу."
            ),
            style="Heading.TLabel",
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            tab,
            text=(
                "Список уже содержит установленные Telegram, Discord, Spotify, Claude, Steam и браузеры.\n"
                "Галочки запоминаются: в следующий раз достаточно одной кнопки."
            ),
            style="Hint.TLabel",
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(2, 6))

        line = ttk.Frame(tab)
        line.grid(row=2, column=0, sticky="nsew")
        line.columnconfigure(0, weight=1)
        line.rowconfigure(0, weight=1)

        self.canvas_apps = tk.Canvas(line, highlightthickness=0, borderwidth=0, background=self.palette["bg"])
        self.canvas_apps.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(line, orient="vertical", command=self.canvas_apps.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas_apps.configure(yscrollcommand=scroll.set)
        self.frame_apps = ttk.Frame(self.canvas_apps)
        self.frame_apps.columnconfigure(0, weight=1)
        self._apps_window = self.canvas_apps.create_window((0, 0), window=self.frame_apps, anchor="nw")
        self.frame_apps.bind(
            "<Configure>",
            lambda _e: self.canvas_apps.configure(scrollregion=self.canvas_apps.bbox("all")),
        )
        self.canvas_apps.bind(
            "<Configure>",
            lambda e: self.canvas_apps.itemconfigure(self._apps_window, width=e.width),
        )

        ttk.Button(
            tab,
            text="ЗАПУСТИТЬ ВСЁ НУЖНОЕ СРАЗУ",
            style="Accent.TButton",
            command=self.launch_needed_apps,
        ).grid(row=3, column=0, sticky="we", pady=(10, 8))

        buttons = ttk.Frame(tab)
        buttons.grid(row=4, column=0, sticky="w")
        ttk.Button(buttons, text="Добавить свою программу…", command=self.add_app).pack(side="left")
        ttk.Button(buttons, text="Обновить список", command=self.refresh_apps).pack(side="left", padx=6)
        ttk.Button(buttons, text="Остановить zapret", command=self.stop_engine).pack(side="right")

        self.var_wide_app = tk.BooleanVar(value=bool(self.cfg.get("wide_ports", True)))
        ttk.Checkbutton(
            tab,
            text="Широкий фильтр портов (для игр и лаунчеров)",
            variable=self.var_wide_app,
        ).grid(row=5, column=0, sticky="w", pady=(10, 0))

        self.var_stop_on_exit = tk.BooleanVar(value=bool(self.cfg.get("stop_zapret_on_app_exit", False)))
        ttk.Checkbutton(
            tab,
            text="Останавливать zapret, когда приложение закрылось",
            variable=self.var_stop_on_exit,
            command=self._save_runtime_flags,
        ).grid(row=6, column=0, sticky="w", pady=(4, 0))

        ttk.Label(
            tab,
            text=HINT_APPS + "\nЕсли служба zapret уже работает, программа просто откроется — второй winws не нужен.",
            style="Hint.TLabel",
            justify="left",
        ).grid(row=7, column=0, sticky="w", pady=(8, 0))

        self._app_items: list[dict] = []
        self._app_vars: dict[str, tk.BooleanVar] = {}
        self.refresh_apps()

    def _build_tab_strategies(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Стратегии и служба")
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(0, weight=1)

        left = ttk.Labelframe(tab, text="Стратегии (.bat)", padding=8)
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        self.lb_strategies = self._listbox(left, height=16)
        self.lb_strategies.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.lb_strategies.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.lb_strategies.configure(yscrollcommand=scroll.set)
        self.lb_strategies.bind("<<ListboxSelect>>", self.on_strategy_selected)
        ttk.Button(left, text="Обновить список", command=self.refresh_strategies).grid(
            row=1, column=0, columnspan=2, sticky="we", pady=(6, 0)
        )

        right = ttk.Frame(tab, padding=(10, 0, 0, 0))
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)

        run = ttk.Labelframe(right, text="Запуск", padding=8)
        run.grid(row=0, column=0, sticky="we")
        run.columnconfigure(0, weight=1)
        ttk.Button(run, text="Запустить выбранную", command=lambda: self.start_selected_strategy(False)).grid(
            row=0, column=0, sticky="we"
        )
        ttk.Button(
            run,
            text="Запустить с широким фильтром портов",
            command=lambda: self.start_selected_strategy(True),
        ).grid(row=1, column=0, sticky="we", pady=6)
        ttk.Button(run, text="Остановить winws2 / winws / nfqws", command=self.stop_engine).grid(
            row=2, column=0, sticky="we"
        )
        ttk.Label(
            run,
            text="Широкий фильтр подходит для игр и любых приложений:\n"
            "winws берёт TCP 80/443 и 1024-65535, UDP 443 и 1024-65535.",
            style="Hint.TLabel",
            justify="left",
        ).grid(row=3, column=0, sticky="w", pady=(8, 0))

        service = ttk.Labelframe(right, text="Служба zapret", padding=8)
        service.grid(row=1, column=0, sticky="we", pady=(10, 0))
        service.columnconfigure(0, weight=1)
        self.lbl_service_box = ttk.Label(service, text="состояние: —")
        self.lbl_service_box.grid(row=0, column=0, sticky="w")
        row = ttk.Frame(service)
        row.grid(row=1, column=0, sticky="we", pady=(6, 0))
        for text, action in (("Старт", "start"), ("Стоп", "stop"), ("Перезапуск", "restart"), ("Статус", "status")):
            ttk.Button(row, text=text, command=lambda a=action: self.service_control(a)).pack(
                side="left", padx=(0, 6)
            )
        ttk.Label(
            service,
            text="Служба ставится родным service.bat из zapret (Windows) или\n"
            "установщиком zapret (Linux). Здесь — только управление.",
            style="Hint.TLabel",
            justify="left",
        ).grid(row=2, column=0, sticky="w", pady=(8, 0))

        ws = ttk.Labelframe(right, text="YouTube WS (zapret 2.x)", padding=8)
        ws.grid(row=2, column=0, sticky="we", pady=(10, 0))
        ws.columnconfigure(0, weight=1)
        ttk.Label(
            ws,
            text="Режим для googlevideo.com: помогает, когда видео YouTube буферизуется.",
            style="Hint.TLabel",
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        self.var_ws_mode = tk.StringVar()
        self.cmb_ws_mode = ttk.Combobox(
            ws, textvariable=self.var_ws_mode, values=list(core.YOUTUBE_WS_MODES.values()), state="readonly"
        )
        self.cmb_ws_mode.grid(row=1, column=0, sticky="we", pady=(6, 0))
        ttk.Button(ws, text="Применить режим", command=self.apply_ws_mode).grid(
            row=2, column=0, sticky="we", pady=(6, 0)
        )
        self.lbl_ws = ttk.Label(ws, text="", style="Hint.TLabel", wraplength=330, justify="left")
        self.lbl_ws.grid(row=3, column=0, sticky="w", pady=(4, 0))

        tools = ttk.Labelframe(right, text="Сервис", padding=8)
        tools.grid(row=3, column=0, sticky="we", pady=(10, 0))
        ttk.Button(tools, text="Открыть папку zapret", command=lambda: self.open_path(self.zapret_dir or Path("."))).pack(
            side="left"
        )
        ttk.Button(tools, text="Папка настроек ZapretControl", command=lambda: self.open_path(core.config_dir())).pack(
            side="left", padx=6
        )

    def _build_tab_updates(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Обновления")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)

        ttk.Label(
            tab,
            text=(
                "Проверка обновлений zapret-discord-youtube через GitHub Releases.\n"
                "Обновление списков только дописывает новые записи апстрима: существующие строки и файлы "
                "*user*.txt не изменяются, перед правкой делается резервная копия."
            ),
            style="Hint.TLabel",
            justify="left",
        ).grid(row=0, column=0, sticky="w")

        box = ttk.Labelframe(tab, text=f"{core.ZAPRET_REPO} · GitHub", padding=8)
        box.grid(row=1, column=0, sticky="we", pady=(8, 0))
        box.columnconfigure(0, weight=1)
        self.lbl_update_local = ttk.Label(box, text="установлено: —")
        self.lbl_update_local.grid(row=0, column=0, sticky="w")
        self.lbl_update_remote = ttk.Label(box, text="на GitHub: —", style="Hint.TLabel")
        self.lbl_update_remote.grid(row=1, column=0, sticky="w", pady=(2, 6))

        buttons = ttk.Frame(box)
        buttons.grid(row=2, column=0, sticky="w")
        ttk.Button(buttons, text="Проверить обновления", command=self.check_updates).pack(side="left")
        ttk.Button(buttons, text="Открыть страницу релизов", command=self.open_releases).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="Обновить списки", command=self.update_lists_from_github).pack(side="left")

        self.txt_update = self._console(tab, height=16)
        self.txt_update.grid(row=3, column=0, sticky="nsew", pady=(8, 0))

        ttk.Label(
            tab,
            text=(
                "Что не обновляется автоматически: list-exclude.txt, ipset-exclude.txt и любые "
                "*user*.txt. Так удалённые вами исключения и добавленные домены останутся как есть."
            ),
            style="Hint.TLabel",
            justify="left",
        ).grid(row=4, column=0, sticky="w", pady=(6, 0))

    def refresh_update_info(self) -> None:
        version = core.local_zapret_version(self.zapret_dir) if self.zapret_dir else ""
        self.lbl_update_local.configure(text=f"установлено: {version or 'версия неизвестна'}")

    def _write_update_log(self, text: str) -> None:
        self.txt_update.configure(state="normal")
        self.txt_update.delete("1.0", "end")
        self.txt_update.insert("1.0", text)
        self.txt_update.configure(state="disabled")

    def open_releases(self) -> None:
        webbrowser.open(self._release_url or f"https://github.com/{core.ZAPRET_REPO}/releases")

    def check_updates(self) -> None:
        self.lbl_update_remote.configure(text="на GitHub: проверяю…")

        def done(info: dict) -> None:
            self._release_url = info["release_url"] or self._release_url
            published = f" · {info['published'][:10]}" if info["published"] else ""
            self.lbl_update_remote.configure(text=f"на GitHub: {info['latest']}{published}")
            installed = info["installed"] or "неизвестна"
            if info["update_available"]:
                verdict = f"Доступно обновление: {installed} → {info['latest']}"
            elif info["update_available"] is False:
                verdict = f"Версия актуальна ({installed})"
            else:
                verdict = "Версия сборки неизвестна — сравните вручную со страницей релизов"
            lines = [verdict, f"Релиз: {info['release_url']}"]
            if info["notes"].strip():
                lines += ["", "Что нового:", info["notes"].strip()[:4000]]
            self._write_update_log("\n".join(lines))
            self.log(verdict)

        self.work(lambda: core.check_zapret_update(self.zapret_dir), done, "Проверяю обновления на GitHub…")

    def update_lists_from_github(self) -> None:
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        if not messagebox.askyesno(
            "Обновить списки",
            "Дописать в списки новые записи из GitHub?\n\n"
            "Существующие строки останутся на месте, файлы *user*.txt не изменятся.\n"
            "Перед изменением будет сделана резервная копия.",
            parent=self,
        ):
            return

        def done(report: dict) -> None:
            lines = [f"Источник: {core.ZAPRET_REPO} {report['ref']}", ""]
            for name, count in report["updated"]:
                lines.append(f"{name}: +{count}" if count else f"{name}: новых записей нет")
            for name, reason in report["skipped"]:
                lines.append(f"{name}: пропущено — {reason}")
            if report["untouched"]:
                lines += ["", "Не тронуты: " + ", ".join(report["untouched"])]
            self._write_update_log("\n".join(lines))
            self.log("Списки обновлены: " + ", ".join(f"{n} +{c}" for n, c in report["updated"]))
            self.refresh_domains()
            if any(count for _name, count in report["updated"]):
                self._reload_bypass("обновление списков")
            messagebox.showinfo(
                core.APP_NAME,
                "Списки дополнены. Пользовательские файлы не изменялись.",
                parent=self,
            )

        self.work(
            lambda: core.update_zapret_lists(self.zapret_dir, self.cfg),
            done,
            busy_text="Обновляю списки из GitHub…",
        )

    def _build_tab_repair(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Ремонт")
        self.tab_repair = tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(4, weight=1)

        ttk.Label(
            tab,
            text=(
                "Если YouTube, Discord, Telegram, SoundCloud, Spotify, Claude, ChatGPT, Instagram\n"
                "или RuTracker не работают — нажмите «ПОЧИНИТЬ». Программа добавит нужные домены,\n"
                "включит ipset для Telegram, перезапустит службу и проверит доступ.\n"
                "«ПРОВЕРИТЬ» ничего не меняет — только показывает состояние.\n"
                "Если домен в списке, а сайт всё равно не открывается — «ПОДОБРАТЬ СТРАТЕГИЮ»:\n"
                "программа сама переберёт все .bat и закрепит в службе ту, при которой сайт открылся."
            ),
            justify="left",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            tab,
            text="Перед изменениями делаются резервные копии; файлы *user*.txt не перезаписываются.",
            style="Hint.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(2, 8))

        buttons = ttk.Frame(tab)
        buttons.grid(row=2, column=0, sticky="we")
        buttons.columnconfigure(0, weight=3)
        buttons.columnconfigure(1, weight=1)
        ttk.Button(buttons, text="ПОЧИНИТЬ", style="Accent.TButton", command=self.run_repair).grid(
            row=0, column=0, sticky="we", padx=(0, 6)
        )
        ttk.Button(buttons, text="ПРОВЕРИТЬ", command=self.run_check).grid(row=0, column=1, sticky="we")

        ttk.Button(
            tab,
            text="НЕ РАБОТАЕТ? ПОДОБРАТЬ СТРАТЕГИЮ",
            command=self.run_strategy_fix,
        ).grid(row=3, column=0, sticky="we", pady=(6, 0))

        self.txt_repair = self._console(tab, height=18)
        self.txt_repair.grid(row=4, column=0, sticky="nsew", pady=(10, 0))

    def _append_repair(self, text: str) -> None:
        self.txt_repair.configure(state="normal")
        self.txt_repair.insert("end", text + "\n")
        self.txt_repair.see("end")
        self.txt_repair.configure(state="disabled")

    def run_repair(self, confirm: bool = True) -> None:
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        if confirm and not messagebox.askyesno(
            "Починить",
            "Починить доступ к YouTube, Discord, Telegram, SoundCloud, Spotify, Claude,\n"
            "ChatGPT, Instagram и RuTracker?\n\n"
            "Программа дополнит списки, при необходимости включит ipset и перезапустит службу zapret.",
            parent=self,
        ):
            return
        self.txt_repair.configure(state="normal")
        self.txt_repair.delete("1.0", "end")
        self.txt_repair.configure(state="disabled")

        def log(text: str) -> None:
            self.post(lambda: self._append_repair(text))

        def job() -> dict:
            return core.repair_zapret(self.zapret_dir, self.cfg, log=log)

        def done(report: dict) -> None:
            self.log("Ремонт: " + ("готово успешно" if report["success"] else "остались проблемы"))
            self.refresh_domains()
            self.refresh_update_info()
            self.update_status()
            if report["success"]:
                messagebox.showinfo(core.APP_NAME, "Готово успешно", parent=self)

        self.work(job, done, busy_text="Починяю…")

    def run_strategy_fix(self, confirm: bool = True, hosts: list[str] | None = None) -> None:
        """Перебирает стратегии и закрепляет в службе ту, при которой домены открываются."""
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        if hosts is None:
            answer = simpledialog.askstring(
                "Подобрать стратегию",
                "Введите домены, которые должны открываться (через пробел или запятую):",
                initialvalue="www.youtube.com rutracker.org",
                parent=self,
            )
            if not answer:
                return
            hosts = []
            for part in re.split(r"[\s,;]+", answer):
                name = core.normalize_domain(part)
                if name and name not in hosts:
                    hosts.append(name)
            if not hosts:
                messagebox.showwarning(core.APP_NAME, "Не похоже на домены: " + answer, parent=self)
                return
        if not hosts:
            hosts = ["www.youtube.com", "discord.com"]
        if confirm and not messagebox.askyesno(
            "Подобрать стратегию",
            "Программа остановит службу, запустит по очереди все .bat-стратегии,\n"
            "проверит домены и закрепит в службе первую рабочую.\n\n"
            "Это занимает 1–3 минуты и требует прав администратора. Продолжить?",
            parent=self,
        ):
            return
        if not core.is_admin():
            if messagebox.askyesno(
                core.APP_NAME,
                "Нужны права администратора. Перезапустить ZapretControl с повышением прав?",
                parent=self,
            ):
                core.elevate_command()
            return

        self.txt_repair.configure(state="normal")
        self.txt_repair.delete("1.0", "end")
        self.txt_repair.configure(state="disabled")

        def log(text: str) -> None:
            self.post(lambda: self._append_repair(text))

        def job() -> dict:
            return core.fix_with_strategies(self.zapret_dir, hosts, self.cfg, log=log)

        def done(report: dict) -> None:
            if report["best"]:
                self.cfg["strategy"] = report["best"]
                core.save_config(self.cfg)
                self.log(f"Служба zapret переведена на стратегию «{report['best']}»")
            else:
                self.log("Подбор стратегии: ни одна не дала доступа")
            self.refresh_strategies()
            self.update_status()
            if report["success"]:
                messagebox.showinfo(core.APP_NAME, "Готово успешно", parent=self)

        self.work(job, done, busy_text="Перебираю стратегии и проверяю домены…")

    def run_check(self) -> None:
        """Проверка YouTube/Discord и остальных сервисов без изменений в файлах."""
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        self.txt_repair.configure(state="normal")
        self.txt_repair.delete("1.0", "end")
        self.txt_repair.configure(state="disabled")

        def log(text: str) -> None:
            self.post(lambda: self._append_repair(text))

        def job() -> dict:
            return core.check_zapret_access(self.zapret_dir, self.cfg, log=log)

        def done(report: dict) -> None:
            self.log("Проверка: " + ("всё доступно" if report["success"] else "есть проблемы"))

        self.work(job, done, busy_text="Проверяю YouTube, Discord и остальные…")

    def _build_tab_diagnostics(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Диагностика")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)

        ttk.Label(
            tab,
            text="Проверка домена: DNS → TCP :443 → TLS с SNI. Если TCP проходит, а TLS падает — "
            "похоже на DPI-блокировку, домен стоит добавить в обход.",
            style="Hint.TLabel",
            justify="left",
        ).grid(row=0, column=0, sticky="w")

        line = ttk.Frame(tab)
        line.grid(row=1, column=0, sticky="we", pady=(8, 0))
        line.columnconfigure(1, weight=1)
        ttk.Label(line, text="Домены:").grid(row=0, column=0, sticky="w")
        self.var_check = tk.StringVar(value="discord.com youtube.com")
        ttk.Entry(line, textvariable=self.var_check).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(line, text="Проверить", command=self.check_entered).grid(row=0, column=2, padx=2)
        ttk.Button(line, text="Из списка обхода", command=self.check_from_list).grid(row=0, column=3, padx=2)

        self.lbl_check = ttk.Label(tab, text="", style="Hint.TLabel")
        self.lbl_check.grid(row=2, column=0, sticky="w", pady=(6, 0))

        tree_line = ttk.Frame(tab)
        tree_line.grid(row=3, column=0, sticky="nsew")
        tree_line.columnconfigure(0, weight=1)
        tree_line.rowconfigure(0, weight=1)

        columns = ("host", "ips", "tcp", "tls", "ms", "verdict")
        self.tree_check = ttk.Treeview(tree_line, columns=columns, show="headings", height=12)
        headings = {
            "host": "Домен",
            "ips": "IP",
            "tcp": "TCP",
            "tls": "TLS",
            "ms": "Время",
            "verdict": "Вывод",
        }
        widths = {"host": 240, "ips": 180, "tcp": 60, "tls": 60, "ms": 80, "verdict": 220}
        for column in columns:
            self.tree_check.heading(column, text=headings[column])
            self.tree_check.column(column, width=widths[column], stretch=column in {"host", "verdict"})
        self.tree_check.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tree_line, orient="vertical", command=self.tree_check.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree_check.configure(yscrollcommand=scroll.set)

    def _build_tab_log(self) -> None:
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Журнал")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)

        self.txt_log = self._console(tab, height=20)
        self.txt_log.grid(row=0, column=0, sticky="nsew")

        row = ttk.Frame(tab)
        row.grid(row=1, column=0, sticky="we", pady=(6, 0))
        ttk.Button(row, text="Очистить", command=self._clear_log).pack(side="left")
        ttk.Button(row, text="Копировать", command=self._copy_log).pack(side="left", padx=6)
        ttk.Button(row, text="Сохранить в файл…", command=self._save_log).pack(side="left")
        ttk.Button(row, text="Открыть папку настроек", command=lambda: self.open_path(core.config_dir())).pack(
            side="left", padx=6
        )

    def _build_bottom(self) -> None:
        bottom = ttk.Frame(self, padding=(12, 0, 12, 8))
        bottom.pack(fill="x", side="bottom")
        self.lbl_busy = ttk.Label(bottom, text="Готово", style="Hint.TLabel")
        self.lbl_busy.pack(side="left")
        ttk.Label(bottom, text=f"zapret — сторонний проект bol-van / Flowseal", style="Hint.TLabel").pack(
            side="right"
        )

    def _clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _copy_log(self) -> None:
        try:
            text = self.txt_log.get("1.0", "end")
            self.clipboard_clear()
            self.clipboard_append(text)
            self.log("Журнал скопирован в буфер обмена")
        except tk.TclError as exc:
            messagebox.showerror(core.APP_NAME, f"Не удалось скопировать: {exc}", parent=self)

    def _save_log(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Сохранить журнал",
            defaultextension=".txt",
            filetypes=[("Текст", "*.txt"), ("Все файлы", "*.*")],
            initialfile="zapretcontrol-log.txt",
        )
        if not path:
            return
        try:
            Path(path).write_text(self.txt_log.get("1.0", "end"), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror(core.APP_NAME, f"Не удалось сохранить: {exc}", parent=self)
            return
        self.log(f"Журнал сохранён: {path}")

    # ------------------------------------------------------------------
    # каталог zapret
    # ------------------------------------------------------------------
    def initial_load(self) -> None:
        base = core.configured_zapret_base(self.cfg)
        resolved = core.resolve_zapret_root(base) if base else None
        if resolved is None:
            found = core.find_zapret_dir({**self.cfg, "zapret_dir": ""})
            if found:
                base, resolved = found, found
        if base and resolved:
            self.var_zdir.set(str(base))
            self.attach_dir(silent=True)
        else:
            self.log("zapret ещё не выбран — спрошу, куда его поставить.")
            self.first_run_prompt()
        if not core.is_admin():
            self.log("Программа запущена без прав администратора: winws/служба потребуют их.")
        self.refresh_simple_sites()
        if bool(self.cfg.get("auto_check_updates", False)) and self.zapret_dir:
            self.after(1200, self.check_updates)

    def first_run_prompt(self) -> None:
        """Первый запуск: «Куда поставить zapret?» — путь сохраняется навсегда."""
        default = core.default_zapret_base()
        choose = messagebox.askyesno(
            "Куда поставить zapret?",
            f"Куда поставить zapret?\n\n"
            f"По умолчанию: {default}\n\n"
            "В этой папке программа будет искать сборку: z, zapret-discord-youtube, "
            "zapret-linux и т. п. Путь сохранится и будет использоваться постоянно.\n\n"
            "Выбрать другую папку?",
            parent=self,
        )
        base = default
        if choose:
            initial = default if default.parent.exists() else Path.home()
            chosen = filedialog.askdirectory(
                parent=self, title="Куда поставить zapret?", initialdir=str(initial)
            )
            if chosen:
                base = Path(chosen)
        self.var_zdir.set(str(base))
        self.attach_dir(create_base=True)

    def browse_dir(self) -> None:
        path = filedialog.askdirectory(
            parent=self, title="Куда поставить zapret?", initialdir=self.var_zdir.get() or None
        )
        if path:
            self.var_zdir.set(path)
            self.attach_dir()

    def autodetect_dir(self) -> None:
        found = core.find_zapret_dir(self.cfg, use_configured=False)
        if not found:
            messagebox.showinfo(
                core.APP_NAME,
                "Не нашёл zapret. Скачайте сборку (zapret-discord-youtube или bol-van/zapret), "
                "положите её в выбранную папку и нажмите «Подключить».",
                parent=self,
            )
            return
        default = core.default_zapret_base()
        base = default if default in found.parents else found
        self.var_zdir.set(str(base))
        self.attach_dir()

    def attach_dir(self, silent: bool = False, create_base: bool = False) -> None:
        """Подключает базовую папку: внутри неё ищется сборка zapret."""
        raw = self.var_zdir.get().strip()
        if not raw:
            return
        base = Path(raw).expanduser()
        if create_base and not base.exists():
            try:
                base.mkdir(parents=True, exist_ok=True)
                self.log(f"Создана папка для zapret: {base}")
            except OSError as exc:
                messagebox.showerror(core.APP_NAME, f"Не удалось создать папку:\n{exc}", parent=self)
                return

        self.cfg["zapret_dir"] = str(base)
        core.save_config(self.cfg)

        resolved = core.resolve_zapret_root(base)
        if resolved is None:
            self.zapret_dir = None
            self.lists = None
            self.clear_lists_ui()
            self.lbl_zdir.configure(text="сборка: не найдена")
            self.log(f"В папке {base} сборка zapret не найдена.")
            if not silent:
                messagebox.showwarning(
                    core.APP_NAME,
                    f"Путь сохранён: {base}\n\n"
                    "Сборки там пока нет. Положите в эту папку zapret "
                    "(например папку z или распакованный zapret-1.10.4.zip) "
                    "и нажмите «Подключить» ещё раз.",
                    parent=self,
                )
            self.update_status()
            return

        self.zapret_dir = resolved
        self.lbl_zdir.configure(text=f"сборка: {resolved}")
        if resolved != base:
            self.log(f"В {base} найдена сборка zapret: {resolved}")
        self.log(f"Подключён zapret: {self.zapret_dir}")
        self.refresh_strategies()
        self.rebuild_lists()
        self.refresh_domains()
        self.refresh_update_info()
        self.refresh_ws()
        self.refresh_simple_sites()
        self.update_status()

    def clear_lists_ui(self) -> None:
        self.tree_domains.delete(*self.tree_domains.get_children())
        self.lb_strategies.delete(0, "end")
        self.lbl_targets.configure(text="Целевые файлы: —")

    def rebuild_lists(self, preset: Path | None = None) -> None:
        """Пересобирает списки под выбранную стратегию (какие файлы она читает)."""
        if not self.zapret_dir:
            return
        chosen = preset or self.selected_strategy()
        override: dict[str, Path | None] = {}
        if chosen is not None:
            override = core.detect_strategy_lists(self.zapret_dir, chosen)
            files = core.strategy_list_files(self.zapret_dir, chosen)
            names = sorted({path.name for group in files.values() for path in group})
            self.log(f"Списки стратегии «{chosen.name}»: {', '.join(names) if names else 'не найдены'}")
        self.lists = core.ZapretLists(self.zapret_dir, self.cfg, paths_override=override)
        self.lbl_targets.configure(
            text=(
                f"Целевые файлы: {self.lists.include.name} · "
                f"{self.lists.exclude.name} · {self.lists.ipset.name}"
            )
        )
        if chosen is not None:
            referenced = core.strategy_list_files(self.zapret_dir, chosen)["include"]
            if self.lists.include not in referenced:
                self.log(
                    f"Внимание: стратегия «{chosen.name}» не читает {self.lists.include.name} — "
                    "добавьте в неё --hostlist или выберите другую стратегию."
                )

    def on_strategy_selected(self, _event=None) -> None:
        preset = self.selected_strategy()
        if not preset:
            return
        self.cfg["strategy"] = preset.name
        core.save_config(self.cfg)
        self.rebuild_lists(preset)
        self.refresh_domains()

    def require_lists(self) -> core.ZapretLists | None:
        if self.lists is None:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
        return self.lists

    # ------------------------------------------------------------------
    # домены
    # ------------------------------------------------------------------
    def add_domain(self, exclude: bool) -> None:
        lists = self.require_lists()
        if not lists:
            return
        parts = [p for p in re.split(r"[\s,;]+", self.var_domain.get()) if p.strip()]
        if not parts:
            messagebox.showinfo(core.APP_NAME, "Введите домен, например example.com", parent=self)
            return
        valid, invalid = [], []
        for part in parts:
            norm = core.normalize_domain(part)
            (valid if norm else invalid).append(norm or part)
        if not valid:
            messagebox.showwarning(
                core.APP_NAME, "Не похоже на домен: " + ", ".join(invalid), parent=self
            )
            return
        target = lists.exclude if exclude else lists.include
        added = lists.add_hosts(target, valid, note="ZapretControl")
        kind = "исключения" if exclude else "обхода"
        if added:
            self.log(f"В список {kind} добавлено: {', '.join(added)}")
        else:
            self.log(f"Уже есть в списке {kind}: {', '.join(valid)}")
        if invalid:
            self.log("Пропущено (не домены): " + ", ".join(invalid))
        self.var_sub_entry.set(valid[0])
        self.var_domain.set("")
        self.refresh_domains()
        if added:
            self._reload_bypass("новый домен")

    def _reload_bypass(self, note: str) -> None:
        """Применяет новые списки: winws читает hostlist/ipset только при старте."""
        if not bool(self.cfg.get("auto_restart", True)):
            self.log("Списки записаны. Авто-перезапуск выключен в настройках — примените вручную.")
            return
        name = str(self.cfg.get("service_name") or "zapret")
        if core.service_status(name)["running"]:
            if not core.is_admin():
                self.log(
                    "Списки записаны, но служба zapret работает со старой копией. Перезапустите службу "
                    "(нужны права администратора), иначе новые записи не подействуют."
                )
                return
            self.log(f"Перезапускаю службу zapret, чтобы применить списки ({note})…")
            self.log(core.service_action("restart", name).replace("\n", " ").strip())
            self.update_status()
            return
        if not core.is_engine_running():
            self.log("Списки записаны. Запустите zapret — новые записи применятся при старте.")
            return
        preset = self.selected_strategy()
        if preset is None:
            return
        self.log(f"Перезапускаю winws, чтобы применить списки ({note})…")
        core.stop_zapret(silent=True)
        core.start_strategy(preset, self.zapret_dir, wide=bool(self.var_wide_app.get()))
        self.update_status()

    def show_family_info(self) -> None:
        item = family_by_title(self.var_family.get())
        if not item:
            self.lbl_family.configure(text="")
            return
        target = "обход" if item["target"] == "include" else "исключение"
        preview = ", ".join(item["domains"][:4])
        if len(item["domains"]) > 4:
            preview += f" и ещё {len(item['domains']) - 4}"
        self.lbl_family.configure(text=f"{len(item['domains'])} доменов, по умолчанию: {target}\n{preview}")

    def add_family(self, target: str) -> None:
        lists = self.require_lists()
        if not lists:
            return
        item = family_by_title(self.var_family.get())
        if not item:
            return
        path = lists.exclude if target == "exclude" else lists.include
        added = lists.add_hosts(path, item["domains"], note=f"семейство {item['title']}")
        self.log(
            f"Семейство «{item['title']}»: добавлено {len(added)} из {len(item['domains'])} "
            f"в {'исключения' if target == 'exclude' else 'обход'}"
        )
        self.refresh_domains()
        if added:
            self._reload_bypass(f"семейство {item['title']}")

    def refresh_domains(self) -> None:
        if not self.lists:
            return
        self.tree_domains.delete(*self.tree_domains.get_children())
        index = 0
        for host in self.lists.hosts(self.lists.include):
            self.tree_domains.insert("", "end", iid=f"i{index}", values=(host, "обход"))
            index += 1
        for host in self.lists.hosts(self.lists.exclude):
            self.tree_domains.insert("", "end", iid=f"i{index}", values=(host, "исключение"))
            index += 1

    def delete_domains(self) -> None:
        lists = self.require_lists()
        if not lists:
            return
        selection = self.tree_domains.selection()
        if not selection:
            messagebox.showinfo(core.APP_NAME, "Выберите строки в таблице.", parent=self)
            return
        include, exclude = [], []
        for iid in selection:
            host, kind = self.tree_domains.item(iid, "values")
            (exclude if kind == "исключение" else include).append(host)
        removed = lists.remove_hosts(lists.include, include) + lists.remove_hosts(lists.exclude, exclude)
        self.log(f"Удалено записей: {removed}")
        self.refresh_domains()
        if removed:
            self._reload_bypass("удаление доменов")

    def open_list_file(self, key: str) -> None:
        lists = self.require_lists()
        if lists:
            self.open_path(lists.paths[key])

    def open_lists_folder(self) -> None:
        lists = self.require_lists()
        if lists:
            self.open_path(lists.lists_dir)

    # ------------------------------------------------------------------
    # поддомены
    # ------------------------------------------------------------------
    def cancel_subdomains(self) -> None:
        self._subs_cancel.set()
        self.log("Поиск поддоменов остановлен.")

    def clear_subdomains(self) -> None:
        self.lb_subs.delete(0, "end")
        self.lbl_subs.configure(text="Найдено: 0")

    def search_subdomains(self, source: str) -> None:
        if not self.require_lists():
            return
        domain = core.normalize_domain(self.var_sub_entry.get())
        if not domain:
            messagebox.showwarning(
                core.APP_NAME, "Введите корректный домен, например discord.com", parent=self
            )
            return
        self._subs_cancel.clear()
        self.lbl_subs.configure(text=f"Ищу поддомены {domain}…")

        def job() -> list[str]:
            if source == "crt":
                return core.crt_sh_subdomains(domain)
            return core.dns_subdomains(domain)

        def done(names: list[str]) -> None:
            self.clear_subdomains()
            for name in names:
                self.lb_subs.insert("end", name)
            self.lbl_subs.configure(text=f"Найдено: {len(names)} поддоменов для {domain}")
            self.log(
                f"{'crt.sh' if source == 'crt' else 'DNS-перебор'} для {domain}: найдено {len(names)}"
            )

        self.work(job, done, busy_text=f"Поиск поддоменов {domain}…")

    def add_subdomains(self, mode: str) -> None:
        lists = self.require_lists()
        if not lists:
            return
        if mode == "all":
            names = list(self.lb_subs.get(0, "end"))
            if not names:
                messagebox.showinfo(core.APP_NAME, "Сначала найдите поддомены.", parent=self)
                return
        else:
            names = [self.lb_subs.get(i) for i in self.lb_subs.curselection()]
            if not names:
                messagebox.showinfo(core.APP_NAME, "Выберите поддомены в списке.", parent=self)
                return
        added = lists.add_hosts(lists.include, names, note="поддомены")
        self.log(f"Добавлено поддоменов: {len(added)} (всего выбрано {len(names)})")
        self.refresh_domains()
        if added:
            self._reload_bypass("новые поддомены")

    def subdomains_to_ipset(self) -> None:
        lists = self.require_lists()
        if not lists:
            return
        names = [self.lb_subs.get(i) for i in self.lb_subs.curselection()] or list(self.lb_subs.get(0, "end"))
        if not names:
            messagebox.showinfo(core.APP_NAME, "Сначала найдите поддомены.", parent=self)
            return

        def job() -> list[str]:
            ips: list[str] = []
            with ThreadPoolExecutor(max_workers=12) as pool:
                for resolved in pool.map(core.resolve_host, names):
                    ips.extend(resolved)
            return lists.add_ips(lists.ipset, ips, note="IP поддоменов")

        def done(added: list[str]) -> None:
            self.log(f"В ipset добавлено адресов: {len(added)} (из {len(names)} хостов)")
            if added:
                self._reload_bypass("новые IP")
            if not added:
                messagebox.showinfo(
                    core.APP_NAME,
                    "Новых адресов нет: либо хосты не резолвятся, либо IP уже в списке.",
                    parent=self,
                )

        self.work(job, done, busy_text="Резолвлю поддомены и обновляю ipset…")

    # ------------------------------------------------------------------
    # приложения
    # ------------------------------------------------------------------
    def refresh_apps(self) -> None:
        for child in self.frame_apps.winfo_children():
            child.destroy()
        self._app_items = []
        self._app_vars = {}
        needed = {str(path).lower() for path in self.cfg.get("apps_needed", [])}
        seen: set[str] = set()
        for profile in self.cfg.get("apps", []):
            path = str(profile.get("path", ""))
            if path.lower() in seen:
                continue
            seen.add(path.lower())
            self._add_app_row(profile, path.lower() in needed)
        for profile in core.detect_installed_apps():
            if profile["path"].lower() in seen:
                continue
            seen.add(profile["path"].lower())
            self._add_app_row(dict(profile, detected=True), profile["path"].lower() in needed)

    def _add_app_row(self, profile: dict, checked: bool) -> None:
        path = str(profile.get("path", ""))
        name = profile.get("name") or Path(path).stem
        index = len(self._app_items)
        self._app_items.append(profile)
        var = tk.BooleanVar(value=checked)
        self._app_vars[path.lower()] = var

        row = ttk.Frame(self.frame_apps)
        row.grid(row=index, column=0, sticky="we")
        row.columnconfigure(0, weight=1)
        ttk.Checkbutton(
            row,
            text=f"{name}   —   {path}",
            variable=var,
            command=self._save_needed_apps,
        ).grid(row=0, column=0, sticky="w", pady=1)
        if profile.get("detected"):
            ttk.Label(row, text="найдена", style="Hint.TLabel").grid(row=0, column=1, padx=6)
        else:
            ttk.Button(row, text="Убрать", command=lambda p=profile: self.remove_app(p)).grid(
                row=0, column=1, padx=6, pady=1
            )

    def _save_needed_apps(self) -> None:
        self.cfg["apps_needed"] = [path for path, var in self._app_vars.items() if var.get()]
        core.save_config(self.cfg)

    def needed_apps(self) -> list[dict]:
        result = []
        for item in self._app_items:
            var = self._app_vars.get(item["path"].lower())
            if var is not None and var.get():
                result.append(item)
        return result

    def add_app(self) -> None:
        if core.IS_WINDOWS:
            types = [("Программы", "*.exe"), ("Все файлы", "*.*")]
        else:
            types = [("Все файлы", "*")]
        path = filedialog.askopenfilename(parent=self, title="Выберите программу", filetypes=types)
        if not path:
            return
        profile = core.app_profile(Path(path).stem, path, "", bool(self.var_wide_app.get()))
        self.cfg.setdefault("apps", []).append(profile)
        core.save_config(self.cfg)
        self.refresh_apps()
        self.log(f"Добавлена программа: {profile['name']}")

    def remove_app(self, profile: dict) -> None:
        name = str(profile.get("name") or Path(profile.get("path", "")).stem)
        if not messagebox.askyesno(core.APP_NAME, f"Убрать «{name}» из моего списка?", parent=self):
            return
        apps = self.cfg.get("apps", [])
        for index, item in enumerate(apps):
            if item is profile:
                del apps[index]
                break
        removed = str(profile.get("path", "")).lower()
        self.cfg["apps_needed"] = [
            path for path in self.cfg.get("apps_needed", []) if str(path).lower() != removed
        ]
        core.save_config(self.cfg)
        self.refresh_apps()
        self.log(f"Программа убрана из списка: {name}")

    def launch_needed_apps(self) -> None:
        """Big button: opens every checked program, zapret запускается один раз."""
        profiles = self.needed_apps()
        if not profiles:
            messagebox.showinfo(
                core.APP_NAME,
                "Отметьте галочками программы, которые нужно запустить.",
                parent=self,
            )
            return
        ready = [item for item in profiles if Path(item.get("path", "")).is_file()]
        for item in profiles:
            if item not in ready:
                self.log(f"Пропущено «{item.get('name')}»: файл не найден ({item.get('path')})")
        if not ready:
            messagebox.showerror(
                core.APP_NAME,
                "Файлы отмеченных программ не найдены. Обновите список или добавьте программы заново.",
                parent=self,
            )
            return
        self._prepare_zapret(lambda: self._launch_profiles(ready))

    def _prepare_zapret(self, on_ready) -> None:
        """Готовит обход: если zapret уже работает — сразу запускает программы."""
        if not self.zapret_dir:
            messagebox.showwarning(
                core.APP_NAME, "Сначала укажите каталог zapret наверху окна.", parent=self
            )
            return
        wide = bool(self.var_wide_app.get())
        service_running = core.service_status(self.cfg.get("service_name", "zapret"))["running"]
        if service_running or core.is_engine_running():
            self.log("zapret уже работает — открываю программы без второго winws.")
            on_ready()
            return

        preset = self.selected_strategy()
        if preset is None:
            messagebox.showwarning(
                core.APP_NAME,
                "Нет доступных стратегий (.bat). Запустите zapret вручную или через службу.",
                parent=self,
            )
            return
        if not core.is_admin():
            if messagebox.askyesno(
                core.APP_NAME,
                "Для запуска zapret нужны права администратора.\nПерезапустить ZapretControl с повышением прав?",
                parent=self,
            ):
                core.elevate_command()
            return

        self.cfg["strategy"] = preset.name
        core.save_config(self.cfg)

        def job() -> bool:
            core.start_strategy(preset, self.zapret_dir, wide=wide)
            time.sleep(2.5)
            return core.is_engine_running()

        def done(running: bool) -> None:
            if running:
                self.log(
                    f"zapret запущен стратегией «{preset.name}»"
                    + (" (широкий фильтр портов)" if wide else "")
                )
            else:
                self.log("winws не обнаружен — проверьте права администратора.")
            on_ready()

        self.work(job, done, busy_text="Запускаю zapret…")

    def _launch_profiles(self, profiles: list[dict]) -> None:
        started = 0
        for profile in profiles:
            target = Path(profile.get("path", ""))
            try:
                process = core.launch_app(profile)
            except OSError as exc:
                self.log(f"Не удалось запустить «{profile.get('name')}»: {exc}")
                continue
            started += 1
            self.log(f"Запущено приложение: {profile.get('name')} ({target})")
            # Останавливать обход имеет смысл, когда открыта ровно одна программа.
            if self.var_stop_on_exit.get() and len(profiles) == 1:
                threading.Thread(target=self._wait_app_exit, args=(process, profile), daemon=True).start()
        if started:
            self.log(f"Открыто программ: {started}")
        else:
            messagebox.showerror(core.APP_NAME, "Ни одну программу запустить не удалось.", parent=self)
        self.update_status()


    def _wait_app_exit(self, process, profile: dict) -> None:
        try:
            process.wait()
        except Exception:  # noqa: BLE001
            return
        core.stop_zapret()
        self.post(lambda: (self.log(f"Приложение «{profile['name']}» закрыто — zapret остановлен."), self.update_status()))

    def stop_engine(self) -> None:
        message = core.stop_zapret(silent=False)
        self.log(message)
        self.update_status()

    # ------------------------------------------------------------------
    # стратегии и служба
    # ------------------------------------------------------------------
    def refresh_ws(self) -> None:
        if not hasattr(self, "cmb_ws_mode"):
            return
        if not self.zapret_dir:
            self.var_ws_mode.set(core.YOUTUBE_WS_MODES["disabled"])
            self.cmb_ws_mode.state(["disabled"])
            self.lbl_ws.configure(text="Подключите сборку zapret 2.x — режим YouTube WS есть только там.")
            return
        root = Path(self.zapret_dir)
        if not (root / "bin" / "winws2.exe").is_file():
            self.var_ws_mode.set(core.YOUTUBE_WS_MODES["disabled"])
            self.cmb_ws_mode.state(["disabled"])
            self.lbl_ws.configure(text="В этой сборке используется winws (1.x): режим YouTube WS не применяется.")
            return
        mode = core.read_youtube_ws_mode(root)
        self.cmb_ws_mode.state(["!disabled"])
        self.var_ws_mode.set(core.YOUTUBE_WS_MODES.get(mode, mode))
        self.lbl_ws.configure(text=f"Сейчас: {core.YOUTUBE_WS_MODES.get(mode, mode)}")

    def apply_ws_mode(self) -> None:
        if not self.zapret_dir:
            messagebox.showwarning(core.APP_NAME, "Сначала укажите каталог zapret.", parent=self)
            return
        title = self.var_ws_mode.get()
        mode = next((key for key, value in core.YOUTUBE_WS_MODES.items() if value == title), None)
        if mode is None:
            return
        if not messagebox.askyesno(
            "YouTube WS",
            f"Применить режим «{title}»?\n\n"
            "Режим вшивается в команду службы: она будет пересобрана и перезапущена (нужны права администратора).",
            parent=self,
        ):
            return
        self._append_repair(f"YouTube WS: применяю «{title}»…")

        def log(text: str) -> None:
            self.post(lambda: self._append_repair(text))

        def job() -> dict:
            return core.apply_youtube_ws_mode(self.zapret_dir, self.cfg, mode, log=log)

        def done(report: dict) -> None:
            self.log(f"YouTube WS: {report['mode']} — {report.get('message') or 'применён'}")
            self.refresh_ws()
            self.update_status()
            if not report.get("applied"):
                messagebox.showinfo(core.APP_NAME, report.get("message", "Режим записан"), parent=self)

        self.work(job, done, busy_text="Применяю режим YouTube WS…")

    def refresh_strategies(self) -> None:
        self.lb_strategies.delete(0, "end")
        if not self.zapret_dir:
            return
        strategies = core.list_strategies(self.zapret_dir)
        for path in strategies:
            self.lb_strategies.insert("end", path.name)
        preferred = self.cfg.get("strategy", "")
        for index, path in enumerate(strategies):
            if preferred and path.name == preferred:
                self.lb_strategies.selection_set(index)
                self.lb_strategies.see(index)
                break
        self.log(f"Найдено стратегий: {len(strategies)}")

    def selected_strategy(self) -> Path | None:
        if not self.zapret_dir:
            return None
        strategies = core.list_strategies(self.zapret_dir)
        if not strategies:
            return None
        selection = self.lb_strategies.curselection()
        if selection:
            index = selection[0]
            if 0 <= index < len(strategies):
                return strategies[index]
        preferred = self.cfg.get("strategy", "")
        for path in strategies:
            if path.name == preferred:
                return path
        return strategies[0]

    def start_selected_strategy(self, wide: bool) -> None:
        if not self.require_lists():
            return
        preset = self.selected_strategy()
        if preset is None:
            messagebox.showwarning(core.APP_NAME, "Стратегии (.bat) не найдены.", parent=self)
            return
        if not core.is_admin():
            if messagebox.askyesno(
                core.APP_NAME,
                "winws требует прав администратора.\nПерезапустить ZapretControl с повышением прав?",
                parent=self,
            ):
                core.elevate_command()
            return
        self.cfg["strategy"] = preset.name
        core.save_config(self.cfg)

        def job() -> bool:
            core.start_strategy(preset, self.zapret_dir, wide=wide)
            time.sleep(2.5)
            return core.is_engine_running()

        def done(running: bool) -> None:
            self.log(
                f"Стратегия «{preset.name}»{' с широким фильтром' if wide else ''}: "
                + ("движок работает" if running else "winws не поднялся")
            )
            self.update_status()

        self.work(job, done, busy_text=f"Запуск «{preset.name}»…")

    def service_control(self, action: str) -> None:
        name = self.cfg.get("service_name", "zapret")

        def done(message: str) -> None:
            self.log(f"Служба {name}: {message}")
            self.update_status()

        self.work(lambda: core.service_action(action, name), done, busy_text="Обращаюсь к службе…")

    def elevate(self) -> None:
        started, message = core.elevate_command()
        self.log(message)
        if not started:
            messagebox.showinfo(
                core.APP_NAME,
                "Запустите программу от имени администратора вручную.",
                parent=self,
            )

    def update_status(self) -> None:
        def job() -> tuple[bool, dict, bool]:
            return core.is_engine_running(), core.service_status(self.cfg.get("service_name", "zapret")), core.is_admin()

        def done(payload: tuple[bool, dict, bool]) -> None:
            engine, status, admin = payload
            self.lbl_engine.configure(
                text=f"движок: {'работает' if engine else 'остановлен'}",
                foreground=self.palette["good"] if engine else self.palette["bad"],
            )
            self.lbl_service.configure(text=f"служба: {status['state']}")
            self.lbl_service_box.configure(text=f"состояние: {status['state']}")
            self.lbl_admin.configure(
                text="права: администратор" if admin else "права: обычный пользователь",
                foreground=self.palette["good"] if admin else self.palette["bad"],
            )
            if hasattr(self, "lbl_simple_state"):
                running = bool(engine or status["running"])
                self.lbl_simple_state.configure(
                    text="Обход включён" if running else "Обход выключен",
                    foreground=self.palette["good"] if running else self.palette["bad"],
                )
                hint = "Служба: " + status["state"]
                if self.zapret_dir:
                    preset = self.cfg.get("strategy") or "авто"
                    hint += f" · стратегия: {preset}"
                    mode = core.read_youtube_ws_mode(self.zapret_dir)
                    hint += f" · YouTube WS: {core.YOUTUBE_WS_MODES.get(mode, mode)}"
                if not self.zapret_dir:
                    hint = "Сначала подключите папку zapret наверху окна."
                self.lbl_simple_hint.configure(text=hint)
            if hasattr(self, "lbl_vpn_state"):
                pass
            if admin:
                self.btn_elevate.state(["disabled"])

        self.work(job, done, busy_text="Обновляю состояние…")

    # ------------------------------------------------------------------
    # диагностика / служебное
    # ------------------------------------------------------------------
    def check_entered(self) -> None:
        hosts = []
        for raw in re.split(r"[\s,;]+", self.var_check.get()):
            norm = core.normalize_domain(raw) or (raw.strip() if raw.strip() else None)
            if norm:
                hosts.append(norm)
        self.run_checks(hosts)

    def check_from_list(self) -> None:
        lists = self.require_lists()
        if not lists:
            return
        hosts = lists.hosts(lists.include)[:60]
        self.run_checks(hosts)

    def run_checks(self, hosts: list[str]) -> None:
        if not hosts:
            messagebox.showinfo(core.APP_NAME, "Нечего проверять.", parent=self)
            return
        self.tree_check.delete(*self.tree_check.get_children())
        self.lbl_check.configure(text=f"Проверяю {len(hosts)} доменов…")

        def job() -> list[dict]:
            with ThreadPoolExecutor(max_workers=8) as pool:
                return list(pool.map(core.check_host, hosts))

        def done(results: list[dict]) -> None:
            blocked = 0
            for result in results:
                ok = "ok" if result["tcp"] else "нет"
                tls = "ok" if result["tls"] else "нет"
                if not result["tls"]:
                    blocked += 1
                self.tree_check.insert(
                    "",
                    "end",
                    values=(
                        result["host"],
                        ", ".join(result["ips"][:2]) or "—",
                        ok,
                        tls,
                        f'{result["ms"]} мс',
                        result["verdict"] + (f" ({result['error']})" if result["error"] else ""),
                    ),
                )
            self.lbl_check.configure(
                text=f"Проверено: {len(results)} · проблемных: {blocked} (TLS не установился)"
            )
            self.log(f"Диагностика: {len(results)} доменов, проблемных {blocked}")

        self.work(job, done, busy_text="Проверяю домены…")

    def _save_runtime_flags(self) -> None:
        self.cfg["stop_zapret_on_app_exit"] = bool(self.var_stop_on_exit.get())
        core.save_config(self.cfg)

    def _on_close(self) -> None:
        self._stopping = True
        self._save_runtime_flags()
        self.cfg["zapret_dir"] = self.var_zdir.get().strip()
        core.save_config(self.cfg)
        self.destroy()


def run_gui(smoke: bool = False) -> int:
    app = ZapretControlApp()
    if smoke:
        app.update_idletasks()
        app.update()
        app._stopping = True
        app.destroy()
        return 0
    app.mainloop()
    return 0
