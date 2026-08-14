# -*- coding: utf-8 -*-
"""三角洲交易助手（桌面 UI，鼠标操作）

页签一「定时买卖」：弹种选择、kkrb 当前价、目标数量、买入/卖出时间调度，
到点真实执行 BuyBot/SellBot；提前 5 分钟自动启动游戏并进入大厅。

页签二「市场抢购」：融合 DeltaForceMarketBot 的循环抢购，核心逻辑原样保留：
- 正常模式：底价 > 最高价 → 免费刷新；底价 > 理想价 → 买 31 发刷新；
  底价 ≤ 理想价 → 买 200 发
- 钥匙卡模式：底价 > 理想价 → 免费刷新；底价 ≤ 理想价 → 买 1 次，
  达到购买数量自动停止
- 哈夫币余额模式：用哈夫币余额差值估算实际成交价（价格柱被隐藏时使用）
F8 = 记录鼠标位置并开始循环，F9 = 停止循环（也可用界面按钮）。

启动：pythonw main_ui.py（桌面快捷方式「三角洲交易助手」已指向本文件）
"""
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import tkinter as tk
from tkinter import ttk, messagebox

import collector
import db
import signals as signals_mod
from config import BULLETS, DB_PATH

DB = os.path.join(BASE, DB_PATH)
UI_LOG = os.path.join(BASE, "ui.log")

# 三角洲本体（2026-08-13 定位）：WeGame 安装目录 C:\Program Files\三角洲行动(2001918)
GAME_DIR = r"C:\Program Files\三角洲行动(2001918)\DeltaForce\Binaries\Win64"
GAME_EXE = os.path.join(GAME_DIR, "DeltaForceClient-Win64-Shipping.exe")
LAUNCH_AHEAD_SEC = 300  # 到点前 5 分钟启动游戏

# ---------------- 主题配色（深色、低对比、去重） ----------------
C = {
    "bg": "#12161d",        # 窗口背景
    "panel": "#1b232e",     # 分组面板
    "field": "#0e141b",     # 输入框
    "border": "#2b3644",
    "fg": "#dde5ee",        # 主文字
    "fg2": "#8b9aab",       # 次要文字（说明/提示）
    "accent": "#6da4ff",    # 强调蓝
    "accent_bg": "#2f5ea8",
    "accent_hover": "#3b6fc2",
    "ok": "#55c98f",        # 成功绿
    "warn": "#e0b25e",      # 警告琥珀
    "bad": "#e36b6b",       # 错误红
}
FONT = ("Microsoft YaHei UI", 10)
FONT_SM = ("Microsoft YaHei UI", 9)
FONT_TITLE = ("Microsoft YaHei UI", 10, "bold")


class LogStream:
    """把 print 重定向到 UI 日志区 + ui.log 文件（线程安全）。
    文件写入在此完成，窗口关闭后后台执行日志仍能落盘。"""

    def __init__(self, path):
        self.q = queue.Queue()
        self._path = path
        self._lock = threading.Lock()

    def write(self, s):
        if s:
            self.q.put(s)
            try:
                with self._lock:
                    with open(self._path, "a", encoding="utf-8") as f:
                        f.write(s)
            except Exception:
                pass

    def flush(self):
        pass


class CommaEntry(tk.Entry):
    """千位分隔输入框：只接受数字（自动加逗号），读取时用 value() 取整数。
    行为对齐 MarketBot 原版 formatter：非法字符忽略、光标尽量保持。"""

    def __init__(self, master, default="0", width=14, **kw):
        super().__init__(
            master, width=width,
            bg=C["field"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", highlightthickness=1,
            highlightbackground=C["border"], highlightcolor=C["accent"],
            font=FONT,
            disabledbackground=C["field"], disabledforeground=C["fg2"],
            **kw)
        self._last_valid = default
        self.insert(0, default)
        self.bind("<KeyRelease>", self._schedule)
        self.bind("<FocusOut>", self._schedule)

    def _schedule(self, _event=None):
        self.after_idle(self._apply_format)

    def _apply_format(self):
        try:
            text = self.get()
        except tk.TclError:
            return
        raw = text.replace(",", "")
        if raw == "":
            return
        if not raw.isdigit():
            # 非法字符：恢复上一次合法内容
            self.delete(0, "end")
            self.insert(0, self._last_valid)
            return
        formatted = "{:,}".format(int(raw))
        self._last_valid = formatted
        if formatted == text:
            return
        try:
            cursor = self.index("insert")
        except Exception:
            cursor = len(text)
        old_commas = text[:cursor].count(",")
        new_commas = formatted[:cursor].count(",")
        new_cursor = max(0, min(len(formatted), cursor + (new_commas - old_commas)))
        self.delete(0, "end")
        self.insert(0, formatted)
        try:
            self.icursor(new_cursor)
        except Exception:
            pass

    def value(self):
        raw = self.get().replace(",", "")
        try:
            return int(raw) if raw else 0
        except ValueError:
            return 0


def refresh_market():
    try:
        n = collector.collect_once(DB)
        return f"行情已刷新 {n} 条（kkrb）"
    except Exception as e:
        return f"行情刷新失败: {e}"


def latest_price(item):
    try:
        rows = signals_mod.run(DB, [item], window_hours=24)
        return rows[0]["price"] if rows else None
    except Exception:
        return None


def suggest_times(item, window_hours=168):
    """按 kkrb 近 window_hours 小时价格，取每小时均价最低/最高的时段。"""
    conn = db.connect(DB)
    hist = db.history(conn, item, window_hours)
    conn.close()
    sums = {}
    for ts, price in hist:
        try:
            h = datetime.fromisoformat(ts).hour
        except Exception:
            continue
        s = sums.setdefault(h, [0, 0])
        s[0] += int(price)
        s[1] += 1
    if not sums:
        return None, None
    avg = {h: s[0] / s[1] for h, s in sums.items()}
    return f"{min(avg, key=avg.get):02d}:00", f"{max(avg, key=avg.get):02d}:00"


class App:
    def __init__(self, root):
        self.root = root
        self.cmd_q = queue.Queue()  # 工作线程 -> 主线程命令
        self.cancel_evt = threading.Event()
        self.running = False
        # 市场抢购状态
        self.mb_worker = None
        self.mb_engine = None
        self.mb_running = False
        self.mb_pos = None
        self._style()
        self._build_ui()
        self._drain()
        threading.Thread(target=self._setup_hotkeys, daemon=True).start()
        # 启动时后台刷新行情 + 填充第一个弹种的建议时间
        threading.Thread(target=self._startup_refresh, daemon=True).start()

    # ---------- 主题 ----------
    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background=C["bg"], foreground=C["fg"], font=FONT)
        style.configure("TFrame", background=C["bg"])
        style.configure("Panel.TFrame", background=C["panel"])
        style.configure("TLabel", background=C["bg"], foreground=C["fg"])
        style.configure("Panel.TLabel", background=C["panel"], foreground=C["fg"])
        style.configure("Hint.TLabel", background=C["bg"], foreground=C["fg2"], font=FONT_SM)
        style.configure("Panel.Hint.TLabel", background=C["panel"], foreground=C["fg2"], font=FONT_SM)
        style.configure("Section.TLabel", background=C["bg"], foreground=C["accent"], font=FONT_TITLE)
        style.configure("Accent.TLabel", background=C["bg"], foreground=C["accent"])
        style.configure("OK.TLabel", background=C["bg"], foreground=C["ok"])
        style.configure("WARN.TLabel", background=C["bg"], foreground=C["warn"])
        style.configure("BAD.TLabel", background=C["bg"], foreground=C["bad"])
        style.configure("IDLE.TLabel", background=C["bg"], foreground=C["fg2"])
        style.configure("Status.TLabel", background=C["bg"], foreground=C["fg2"], font=FONT_SM)
        style.configure("TNotebook", background=C["bg"], borderwidth=0, tabmargins=(4, 6, 4, 0))
        style.configure("TNotebook.Tab", background="#222c38", foreground="#aab6c4",
                        padding=(20, 8), font=FONT)
        style.map("TNotebook.Tab",
                  background=[("selected", C["panel"])],
                  foreground=[("selected", "#ffffff")])
        style.configure("TButton", background="#263241", foreground="#dfe7f0",
                        padding=(12, 6), borderwidth=0, focusthickness=0, font=FONT)
        style.map("TButton",
                  background=[("active", "#31404f"), ("pressed", "#1d2834"),
                              ("disabled", "#1b222c")],
                  foreground=[("disabled", "#5d6a78")])
        style.configure("Accent.TButton", background=C["accent_bg"], foreground="#ffffff",
                        padding=(12, 6), borderwidth=0, focusthickness=0, font=FONT)
        style.map("Accent.TButton",
                  background=[("active", C["accent_hover"]), ("pressed", "#274a75"),
                              ("disabled", "#27456b")],
                  foreground=[("disabled", "#aebfd4")])
        style.configure("Danger.TButton", background="#7d3a3a", foreground="#ffffff",
                        padding=(12, 6), borderwidth=0, focusthickness=0, font=FONT)
        style.map("Danger.TButton",
                  background=[("active", "#945050"), ("pressed", "#5f2d2d"),
                              ("disabled", "#41292e")],
                  foreground=[("disabled", "#b98d8d")])
        style.configure("TCheckbutton", background=C["bg"], foreground=C["fg"])
        style.map("TCheckbutton", background=[("active", C["bg"])])
        style.configure("Panel.TCheckbutton", background=C["panel"], foreground=C["fg"])
        style.map("Panel.TCheckbutton",
                  background=[("active", C["panel"])],
                  foreground=[("disabled", C["fg2"])])
        style.configure("TEntry", fieldbackground=C["field"], foreground=C["fg"],
                        insertcolor=C["fg"], bordercolor=C["border"],
                        lightcolor=C["field"], darkcolor=C["field"], padding=5)
        style.map("TEntry",
                  fieldbackground=[("disabled", C["field"])],
                  foreground=[("disabled", C["fg2"])])
        style.configure("TCombobox", fieldbackground=C["field"], background="#263241",
                        foreground=C["fg"], arrowcolor=C["fg"],
                        bordercolor=C["border"], lightcolor=C["field"],
                        darkcolor=C["field"], padding=5)
        style.map("TCombobox",
                  fieldbackground=[("readonly", C["field"])],
                  foreground=[("readonly", C["fg"])],
                  background=[("readonly", "#263241")],
                  selectbackground=[("readonly", C["field"])])
        style.configure("Panel.TLabelframe", background=C["panel"],
                        bordercolor=C["border"], relief="flat")
        style.configure("Panel.TLabelframe.Label", background=C["panel"],
                        foreground=C["fg2"], font=FONT_SM)
        self.root.option_add("*TCombobox*Listbox.background", C["field"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#2c3a4b")
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    # ---------- UI ----------
    def _build_ui(self):
        root = self.root
        root.title("三角洲交易助手（定时买卖 + 市场抢购）")
        root.geometry("700x800")
        root.minsize(640, 720)
        root.configure(bg=C["bg"])

        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True, padx=10, pady=(8, 2))
        tab_sched = ttk.Frame(nb, style="TFrame", padding=4)
        tab_market = ttk.Frame(nb, style="TFrame", padding=4)
        nb.add(tab_sched, text="  定时买卖  ")
        nb.add(tab_market, text="  市场抢购  ")
        self._build_tab_schedule(tab_sched)
        self._build_tab_market(tab_market)

        # 底部日志
        log_frame = ttk.Frame(root, style="TFrame")
        log_frame.pack(fill="both", expand=True, padx=10, pady=(4, 2))
        ttk.Label(log_frame, text="日志", style="Section.TLabel").pack(anchor="w", pady=(0, 2))
        self.log_text = tk.Text(log_frame, height=13, state="disabled", wrap="word",
                                bg="#0c1117", fg="#c7d2df", insertbackground="#c7d2df",
                                font=("Consolas", 9), relief="flat", borderwidth=0,
                                padx=8, pady=6, selectbackground="#2c3a4b")
        sb = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, color in (("act", C["accent"]), ("ok", C["ok"]),
                           ("warn", C["warn"]), ("err", C["bad"])):
            self.log_text.tag_configure(tag, foreground=color)

        ttk.Label(root, text="F8 = 记录位置并开始市场抢购  ·  F9 = 停止  ·  定时任务到点前 5 分钟自动启动游戏",
                  style="Status.TLabel", anchor="w").pack(fill="x", padx=12, pady=(0, 6))

        self._log("三角洲交易助手已启动：定时买卖按计划执行，市场抢购按 F8/F9 控制。")
        self._on_item()

    def _build_tab_schedule(self, parent):
        # 弹种与行情
        box = ttk.LabelFrame(parent, text="弹种与行情", style="Panel.TLabelframe", padding=(14, 10))
        box.pack(fill="x", pady=(4, 10))
        row = ttk.Frame(box, style="Panel.TFrame")
        row.pack(fill="x")
        ttk.Label(row, text="弹种", style="Panel.TLabel", width=8).pack(side="left")
        self.item_var = tk.StringVar()
        names = list(BULLETS.keys())
        self.item_combo = ttk.Combobox(row, textvariable=self.item_var,
                                       values=names, state="readonly", width=28)
        self.item_combo.pack(side="left", fill="x", expand=True)
        self.item_combo.bind("<<ComboboxSelected>>", lambda e: self._on_item())
        if names:
            self.item_combo.current(0)
        self.refresh_btn = ttk.Button(row, text="刷新行情", command=self._refresh_clicked)
        self.refresh_btn.pack(side="left", padx=(10, 0))
        self.price_lbl = ttk.Label(row, text="当前价：--", style="Accent.TLabel")
        self.price_lbl.pack(side="left", padx=(14, 0))

        # 买卖计划
        box2 = ttk.LabelFrame(parent, text="买卖计划（到点真实执行，已过顺延到次日）",
                              style="Panel.TLabelframe", padding=(14, 10))
        box2.pack(fill="x", pady=(0, 10))

        row = ttk.Frame(box2, style="Panel.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="目标数量", style="Panel.TLabel", width=8).pack(side="left")
        self.qty_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.qty_var, width=14).pack(side="left")
        ttk.Label(row, text="留空或 ≥库存 = 全部售出（买入默认 200 发）",
                  style="Panel.Hint.TLabel").pack(side="left", padx=10)

        row = ttk.Frame(box2, style="Panel.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="买入时间", style="Panel.TLabel", width=8).pack(side="left")
        self.buy_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.buy_var, width=10).pack(side="left")
        ttk.Label(row, text="HH:MM，到点执行；已过顺延到次日",
                  style="Panel.Hint.TLabel").pack(side="left", padx=10)
        self.buy_hint = ttk.Label(box2, text="建议买入：--:--（kkrb 近7日最低价时段）",
                                  style="OK.TLabel")
        self.buy_hint.pack(anchor="w", padx=(18, 0))

        row = ttk.Frame(box2, style="Panel.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="卖出时间", style="Panel.TLabel", width=8).pack(side="left")
        self.sell_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.sell_var, width=10).pack(side="left")
        ttk.Label(row, text="HH:MM，到点执行；已过顺延到次日",
                  style="Panel.Hint.TLabel").pack(side="left", padx=10)
        self.sell_hint = ttk.Label(box2, text="建议卖出：--:--（kkrb 近7日最高价时段）",
                                   style="WARN.TLabel")
        self.sell_hint.pack(anchor="w", padx=(18, 0))

        btns = ttk.Frame(box2, style="Panel.TFrame")
        btns.pack(fill="x", pady=(10, 2))
        self.run_btn = ttk.Button(btns, text="确  定", style="Accent.TButton",
                                  command=self._on_run)
        self.run_btn.pack(side="left", expand=True, fill="x", padx=(0, 6))
        self.cancel_btn = ttk.Button(btns, text="取消任务", command=self._on_cancel,
                                     state="disabled")
        self.cancel_btn.pack(side="left", expand=True, fill="x", padx=(6, 0))

        ttk.Label(parent,
                  text="到点前 5 分钟自动启动游戏并进入大厅；关闭窗口后任务仍在后台执行（日志写 ui.log）。",
                  style="Hint.TLabel").pack(anchor="w", pady=(0, 2))

    def _build_tab_market(self, parent):
        # 目标商品
        box = ttk.LabelFrame(parent, text="目标商品（先在游戏商店页面操作）",
                             style="Panel.TLabelframe", padding=(14, 10))
        box.pack(fill="x", pady=(4, 10))
        ttk.Label(box, text="进入商店页面，把鼠标移到要抢购的物品上（不要点击），然后记录位置：",
                  style="Panel.TLabel").pack(anchor="w")
        row = ttk.Frame(box, style="Panel.TFrame")
        row.pack(fill="x", pady=(6, 0))
        self.mb_record_btn = ttk.Button(row, text="记录当前位置", command=self._mb_record)
        self.mb_record_btn.pack(side="left")
        self.mb_pos_lbl = ttk.Label(row, text="未记录（F8 会先记录再开始）",
                                    style="Panel.Hint.TLabel")
        self.mb_pos_lbl.pack(side="left", padx=12)

        # 价格参数
        box2 = ttk.LabelFrame(parent, text="价格参数", style="Panel.TLabelframe", padding=(14, 10))
        box2.pack(fill="x", pady=(0, 10))
        frm = ttk.Frame(box2, style="Panel.TFrame")
        frm.pack(fill="x")
        frm.columnconfigure(1, minsize=150)
        frm.columnconfigure(3, weight=1)
        self.mb_ideal = CommaEntry(frm, default="0")
        self.mb_unacceptable = CommaEntry(frm, default="0")
        self.mb_loop_var = tk.StringVar(value="150")
        self.mb_target_var = tk.StringVar(value="1")
        ttk.Label(frm, text="理想价格", style="Panel.TLabel").grid(row=0, column=0, sticky="w", pady=3, padx=(0, 10))
        self.mb_ideal.grid(row=0, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="低于它就买（钥匙卡模式买 1 次）",
                  style="Panel.Hint.TLabel").grid(row=0, column=2, columnspan=2, sticky="w", padx=14)
        ttk.Label(frm, text="最高价格", style="Panel.TLabel").grid(row=1, column=0, sticky="w", pady=3, padx=(0, 10))
        self.mb_unacceptable.grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="高于它就免费刷新（钥匙卡模式忽略）",
                  style="Panel.Hint.TLabel").grid(row=1, column=2, columnspan=2, sticky="w", padx=14)
        ttk.Label(frm, text="循环间隔", style="Panel.TLabel").grid(row=2, column=0, sticky="w", pady=3, padx=(0, 10))
        self.mb_loop_entry = ttk.Entry(frm, textvariable=self.mb_loop_var, width=14)
        self.mb_loop_entry.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="毫秒，推荐 150（越大越稳）",
                  style="Panel.Hint.TLabel").grid(row=2, column=2, columnspan=2, sticky="w", padx=14)
        ttk.Label(frm, text="购买数量", style="Panel.TLabel").grid(row=3, column=0, sticky="w", pady=3, padx=(0, 10))
        self.mb_target_entry = ttk.Entry(frm, textvariable=self.mb_target_var, width=14)
        self.mb_target_entry.grid(row=3, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="钥匙卡模式的购买次数",
                  style="Panel.Hint.TLabel").grid(row=3, column=2, columnspan=2, sticky="w", padx=14)

        # 模式
        box3 = ttk.LabelFrame(parent, text="模式", style="Panel.TLabelframe", padding=(14, 10))
        box3.pack(fill="x", pady=(0, 10))
        self.mb_convertible = tk.BooleanVar(value=True)
        self.mb_key = tk.BooleanVar(value=False)
        self.mb_half = tk.BooleanVar(value=False)
        chk_row = ttk.Frame(box3, style="Panel.TFrame")
        chk_row.pack(fill="x")
        ttk.Checkbutton(chk_row, text="物品可兑换", variable=self.mb_convertible,
                        style="Panel.TCheckbutton").pack(side="left", padx=(0, 20))
        ttk.Checkbutton(chk_row, text="钥匙卡模式", variable=self.mb_key,
                        style="Panel.TCheckbutton").pack(side="left", padx=(0, 20))
        ttk.Checkbutton(chk_row, text="哈夫币余额计算价格", variable=self.mb_half,
                        style="Panel.TCheckbutton").pack(side="left")
        for v in (self.mb_convertible, self.mb_key, self.mb_half):
            v.trace_add("write", lambda *_: self._mb_push_params())
        self.mb_key.trace_add("write", self._mb_key_toggle)

        # 控制
        box4 = ttk.LabelFrame(parent, text="控制", style="Panel.TLabelframe", padding=(14, 10))
        box4.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(box4, style="Panel.TFrame")
        row.pack(fill="x")
        self.mb_start_btn = ttk.Button(row, text="开始循环  (F8)", style="Accent.TButton",
                                       command=self._mb_start)
        self.mb_start_btn.pack(side="left", expand=True, fill="x", padx=(0, 6))
        self.mb_stop_btn = ttk.Button(row, text="停止循环  (F9)", style="Danger.TButton",
                                      command=self._mb_stop, state="disabled")
        self.mb_stop_btn.pack(side="left", expand=True, fill="x", padx=(6, 0))
        self.mb_status = ttk.Label(box4, text="待机", style="IDLE.TLabel")
        self.mb_status.pack(anchor="w", pady=(8, 0))

        # 逻辑说明
        box5 = ttk.LabelFrame(parent, text="循环逻辑（与原版一致）",
                              style="Panel.TLabelframe", padding=(14, 10))
        box5.pack(fill="x", pady=(0, 4))
        desc = ("正常模式：底价 > 最高价 → 免费刷新；底价 > 理想价 → 买 31 发刷新；底价 ≤ 理想价 → 买 200 发。\n"
                "钥匙卡模式：底价 > 理想价 → 免费刷新；底价 ≤ 理想价 → 买 1 次，达到购买数量自动停止。\n"
                "哈夫币余额模式：用哈夫币余额差值估算实际成交价（适合价格柱被隐藏时）。")
        ttk.Label(box5, text=desc, style="Panel.Hint.TLabel", justify="left").pack(anchor="w")

        # 参数联动
        self.mb_ideal.bind("<KeyRelease>", lambda e: self._mb_push_params())
        self.mb_unacceptable.bind("<KeyRelease>", lambda e: self._mb_push_params())
        self.mb_loop_entry.bind("<KeyRelease>", lambda e: self._mb_push_params())
        self.mb_target_entry.bind("<KeyRelease>", lambda e: self._mb_push_params())
        self._mb_key_toggle()

    def _log(self, line, tag=None):
        if not line:
            return
        if tag is None:
            if any(k in line for k in ("失败", "错误", "异常")):
                tag = "err"
            elif "警告" in line:
                tag = "warn"
            elif any(k in line for k in ("完成", "成功", "已启动", "已停止", "已取消")):
                tag = "ok"
            elif line.startswith("[") or "开始" in line or "识别" in line:
                tag = "act"
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n", tag or ())
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _drain(self):
        # 消费日志流
        stream = getattr(sys.stdout, "q", None)
        if stream is not None:
            try:
                while True:
                    self._log(stream.get_nowait().rstrip("\n"))
            except queue.Empty:
                pass
        # 消费命令
        try:
            while True:
                cmd = self.cmd_q.get_nowait()
                if cmd == "done":
                    self.running = False
                    self.run_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    self._log("=== 本轮结束，可再次点击「确定」 ===", tag="ok")
                elif cmd == "on_item":
                    self._on_item()
                elif cmd == "mb_running":
                    self.mb_start_btn.configure(state="disabled")
                    self.mb_stop_btn.configure(state="normal")
                    self._mb_set_status("running")
                elif isinstance(cmd, tuple) and cmd[0] == "mb_pos":
                    pos = cmd[1]
                    self.mb_pos_lbl.configure(text=f"已记录 @ {pos[0]}, {pos[1]}")
                elif isinstance(cmd, tuple) and cmd[0] == "mb_error":
                    self.mb_running = False
                    self.mb_start_btn.configure(state="normal")
                    self.mb_stop_btn.configure(state="disabled")
                    self._mb_set_status("error")
                elif isinstance(cmd, tuple) and cmd[0] == "hotkey_ready":
                    msg = cmd[1]
                    tag = "ok" if msg.startswith("热键已就绪") else "warn"
                    self._log(msg, tag=tag)
                elif isinstance(cmd, tuple) and cmd[0] == "hotkey":
                    if cmd[1] == 0:
                        self._mb_start()
                    else:
                        self._mb_stop()
        except queue.Empty:
            pass
        self._mb_poll()
        self.root.after(150, self._drain)

    def _startup_refresh(self):
        print(refresh_market(), flush=True)
        self.cmd_q.put("on_item")

    def _refresh_clicked(self):
        threading.Thread(target=self._startup_refresh, daemon=True).start()

    def _on_item(self):
        item = self.item_var.get()
        if not item:
            return
        price = latest_price(item)
        self.price_lbl.configure(text=f"当前价：{price if price is not None else '--'}")
        buy_h, sell_h = suggest_times(item)
        if buy_h and sell_h:
            self.buy_hint.configure(text=f"建议买入：{buy_h}（kkrb 近7日最低价时段）")
            self.sell_hint.configure(text=f"建议卖出：{sell_h}（kkrb 近7日最高价时段）")
            if not self.buy_var.get():
                self.buy_var.set(buy_h)
            if not self.sell_var.get():
                self.sell_var.set(sell_h)
        else:
            self.buy_hint.configure(text="建议买入：数据不足")
            self.sell_hint.configure(text="建议卖出：数据不足")

    # ---------- 定时买卖调度 ----------
    def _on_run(self):
        if self.running:
            messagebox.showinfo("提示", "上一轮任务还在执行中")
            return
        item = self.item_var.get()
        if not item:
            messagebox.showwarning("提示", "请先选择弹种")
            return
        buy_t = self.buy_var.get().strip()
        sell_t = self.sell_var.get().strip()
        if not buy_t and not sell_t:
            messagebox.showwarning("提示", "请至少填写买入或卖出时间（留空=跳过）")
            return
        for name, v in (("买入", buy_t), ("卖出", sell_t)):
            if v and not self._valid_time(v):
                messagebox.showwarning("提示", f"{name}时间格式错误：{v}（应为 HH:MM）")
                return
        qty_s = self.qty_var.get().strip()
        qty = None
        if qty_s:
            try:
                qty = int(qty_s)
                if qty < 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("提示", f"数量格式错误：{qty_s}")
                return
        self.running = True
        self.run_btn.configure(state="disabled")
        self.cancel_evt.clear()
        self.cancel_btn.configure(state="normal")
        threading.Thread(target=self._worker, args=(item, qty, buy_t, sell_t),
                         daemon=False).start()

    def _on_cancel(self):
        if not self.running:
            return
        self.cancel_evt.set()
        self.cancel_btn.configure(state="disabled")
        self._log("已请求取消：等待中的任务将跳过；已开始的执行无法中断，卖出前会停住", tag="warn")

    @staticmethod
    def _valid_time(s):
        try:
            h, m = s.split(":")
            return 0 <= int(h) <= 23 and 0 <= int(m) <= 59
        except Exception:
            return False

    def _plan_time(self, hhmm):
        now = datetime.now()
        h, m = map(int, hhmm.split(":"))
        target = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target

    def _wait_until(self, target, label):
        secs = (target - datetime.now()).total_seconds()
        print(f"[{label}] 计划 {target:%Y-%m-%d %H:%M} 执行，等待 {int(secs)} 秒...", flush=True)
        while datetime.now() < target and not self.cancel_evt.is_set():
            time.sleep(1)
            left = (target - datetime.now()).total_seconds()
            if left > 0 and int(left) % 300 == 0:
                print(f"[{label}] 剩余等待 {int(left)} 秒", flush=True)
        if self.cancel_evt.is_set():
            print(f"[{label}] 已取消，跳过执行", flush=True)

    # ---------- 提前启动游戏 ----------
    def _game_window_exists(self):
        try:
            from execution import focus
            return focus.game_window_exists()
        except Exception:
            return False

    def _launch_game(self):
        print(f"[游戏] 启动 {GAME_EXE}", flush=True)
        try:
            subprocess.Popen([GAME_EXE], cwd=GAME_DIR)
            return True
        except Exception as e:
            print(f"[游戏] 启动失败：{e}", flush=True)
            return False

    def _enter_lobby(self):
        """窗口出现后：点击「烽火地带」→ 空格 → Tab 进入大厅（用户提供流程）。"""
        try:
            from execution import focus, input_ctrl
            from execution.finder import Finder
            import pyautogui

            g = focus.GameWindow()
            if not g.detect():
                print("[游戏] 未找到游戏窗口，无法发送按键", flush=True)
                return
            g.activate()
            time.sleep(1.0)
            input_ctrl.GUARD = g
            f = Finder()
            clicked = False
            # 窗口出现时可能还在 splash/加载，先等 15 秒再开始找「烽火地带」
            time.sleep(15)
            deadline = time.time() + 150
            while time.time() < deadline:
                f.scan()
                hit = f.find("烽火地带")
                if hit:
                    print(f"[游戏] 点击「烽火地带」@ ({hit[0]:.3f},{hit[1]:.3f})", flush=True)
                    input_ctrl.click((hit[0], hit[1]), g.rect)
                    time.sleep(2.0)
                    clicked = True
                    break
                time.sleep(5)
            if not clicked:
                print("[游戏] 150 秒内未找到「烽火地带」，直接发送 空格+Tab（实测可进大厅）", flush=True)
            pyautogui.press("space")
            print("[游戏] 已发送 空格", flush=True)
            time.sleep(4)
            pyautogui.press("tab")
            print("[游戏] 已发送 Tab，预计进入大厅", flush=True)
            time.sleep(8)
        except Exception as e:
            print(f"[游戏] 进入大厅按键失败：{e}", flush=True)

    def _ensure_game_ready(self, target):
        """到点前 5 分钟启动游戏并进入大厅；游戏已在运行则直接跳过。"""
        launch_at = target - timedelta(seconds=LAUNCH_AHEAD_SEC)
        while datetime.now() < launch_at:
            if self.cancel_evt.is_set() or self._game_window_exists():
                break
            time.sleep(5)
        if self.cancel_evt.is_set():
            return
        # 窗口存在也可能只是启动 splash/瞬态（实测“检测到→2 分钟后窗口消失”），
        # 短暂复核仍存在才认为游戏就绪，避免卖出时对桌面/IME 覆盖层误操作
        if self._game_window_exists():
            time.sleep(8)
            if self._game_window_exists():
                print("[游戏] 三角洲已在运行，无需启动", flush=True)
                return
            print("[游戏] 检测到窗口后又消失（可能仍在启动），继续等待...", flush=True)
            # 等窗口重现：三角洲启动/切换全屏模式时窗口会短暂消失再出现，
            # 此时重复拉起第二个实例反而添乱
            appear_deadline = time.time() + 90
            while time.time() < appear_deadline and not self.cancel_evt.is_set() \
                    and not self._game_window_exists():
                time.sleep(5)
            if self.cancel_evt.is_set():
                return
            if self._game_window_exists():
                print("[游戏] 三角洲窗口已重现，无需重复启动", flush=True)
                return
        print(f"[游戏] 提前 {LAUNCH_AHEAD_SEC // 60} 分钟启动三角洲...", flush=True)
        if not self._launch_game():
            return
        deadline = time.time() + 240
        while time.time() < deadline and not self.cancel_evt.is_set() \
                and not self._game_window_exists():
            time.sleep(5)
        if self.cancel_evt.is_set():
            return
        if not self._game_window_exists():
            print("[游戏] 240 秒内未检测到游戏窗口，请手动打开三角洲", flush=True)
            return
        print("[游戏] 窗口已出现，等待开始画面后进入大厅", flush=True)
        self._enter_lobby()

    def _worker(self, item, qty, buy_t, sell_t):
        try:
            print(f"===== 开始：{item} =====", flush=True)
            print(refresh_market(), flush=True)
            price = latest_price(item)
            print(f"当前价（kkrb）：{price if price is not None else '未知'}", flush=True)
            target_b = self._plan_time(buy_t) if buy_t else None
            target_s = self._plan_time(sell_t) if sell_t else None
            if target_b:
                print(f"[买入] 计划 {target_b:%Y-%m-%d %H:%M} 执行（数量默认 200）", flush=True)
            if target_s:
                qty_desc = f"{qty} 发" if qty else "全部"
                print(f"[卖出] 计划 {target_s:%Y-%m-%d %H:%M} 执行（数量 {qty_desc}）", flush=True)
            if not target_b and not target_s:
                print("未填写任何时间，本轮跳过", flush=True)
                return

            first_target = min(t for t in (target_b, target_s) if t)
            self._ensure_game_ready(first_target)

            def _do_buy():
                try:
                    from execution.buy_bot import BuyBot
                    print("[买入] 开始执行...", flush=True)
                    BuyBot().run(item, expected_price=price, until="done")
                    print(f"[买入] 完成：{item}", flush=True)
                except Exception as e:
                    print(f"[买入] 失败：{e}", flush=True)

            def _do_sell():
                try:
                    from execution.sell_bot import SellBot
                    qty_desc = f"{qty} 发" if qty else "全部"
                    print(f"[卖出] 开始执行（数量：{qty_desc}）...", flush=True)
                    SellBot().run(item, until="done", qty=qty)
                    print(f"[卖出] 完成：{item}（{qty_desc}）", flush=True)
                except Exception as e:
                    print(f"[卖出] 失败：{e}", flush=True)

            # 买入/卖出相互独立：各自按自己的时间执行，先到先跑，不再强制先买后卖
            jobs = []
            if target_b:
                jobs.append((target_b, "买入", _do_buy))
            if target_s:
                jobs.append((target_s, "卖出", _do_sell))
            for target, label, action in sorted(jobs, key=lambda j: j[0]):
                self._wait_until(target, label)
                if self.cancel_evt.is_set():
                    return
                action()
        finally:
            self.cmd_q.put("done")

    # ---------- 市场抢购（MarketBot） ----------
    def _setup_hotkeys(self):
        try:
            from marketbot.worker import KeyMonitor
            self.key_monitor = KeyMonitor(self._mb_hotkey)
            if not self.key_monitor.enabled:
                self.cmd_q.put(("hotkey_ready",
                                f"热键监听不可用（{self.key_monitor.error}），请用界面按钮控制"))
            else:
                self.cmd_q.put(("hotkey_ready",
                                "热键已就绪：F8 = 记录位置并开始市场抢购，F9 = 停止"))
        except Exception as e:
            self.cmd_q.put(("hotkey_ready", f"热键初始化失败：{e}"))

    def _mb_hotkey(self, x):
        # keyboard 回调在工作线程，转交主线程处理
        self.cmd_q.put(("hotkey", x))

    def _mb_record(self):
        try:
            from marketbot.utils import get_mouse_position
            self.mb_pos = get_mouse_position()
            self.mb_pos_lbl.configure(text=f"已记录 @ {self.mb_pos[0]}, {self.mb_pos[1]}")
            if self.mb_worker is not None:
                self.mb_worker.record_mouse_position()
        except Exception as e:
            self._log(f"记录鼠标位置失败：{e}", tag="err")

    def _mb_params(self):
        ideal = self.mb_ideal.value()
        unacceptable = self.mb_unacceptable.value()
        try:
            loop_gap = int(self.mb_loop_var.get().strip())
        except ValueError:
            raise ValueError("循环间隔必须是整数（毫秒）")
        try:
            target = int(self.mb_target_var.get().strip())
        except ValueError:
            raise ValueError("购买数量必须是整数")
        if loop_gap <= 0:
            raise ValueError("循环间隔必须大于 0")
        if target <= 0:
            raise ValueError("购买数量必须大于 0")
        return {
            "ideal": ideal,
            "unacceptable": unacceptable,
            "loop_gap": loop_gap,
            "target": target,
            "convertible": bool(self.mb_convertible.get()),
            "key": bool(self.mb_key.get()),
            "half": bool(self.mb_half.get()),
        }

    def _mb_push_params(self):
        worker = self.mb_worker
        if worker is None:
            return
        try:
            p = self._mb_params()
        except ValueError:
            return
        worker.update_params(p["ideal"], p["unacceptable"], p["convertible"],
                             p["key"], p["half"], p["loop_gap"], p["target"])

    def _mb_key_toggle(self, *_):
        key = self.mb_key.get()
        self.mb_unacceptable.configure(state="disabled" if key else "normal")
        self.mb_target_entry.configure(state="normal" if key else "disabled")
        self._mb_push_params()

    def _mb_start(self):
        if self.mb_running:
            return
        try:
            params = self._mb_params()
        except ValueError as e:
            messagebox.showwarning("参数错误", str(e))
            return
        # 启动前校验：防止 最高价格=0 导致永远走「免费刷新」不买入
        if params["ideal"] <= 0:
            messagebox.showwarning(
                "参数错误",
                "理想价格必须大于 0（底价 ≤ 理想价格才会买入；填 0 会永远不买）。")
            return
        if not params["key"] and params["unacceptable"] <= 0:
            messagebox.showwarning(
                "参数错误",
                "最高价格必须大于 0（当前为 0：任何底价都会触发免费刷新，无法买入）。\n"
                "建议：理想价格 = 期望买入价，最高价格 = 可接受上限，例如 580 / 620。")
            return
        self.mb_running = True
        self.mb_start_btn.configure(state="disabled")
        self.mb_stop_btn.configure(state="normal")
        self.mb_status.configure(text="正在初始化识别引擎…", style="WARN.TLabel")
        self._log("市场抢购启动中（easyocr 首次加载约 10~30 秒，请稍候）...")
        threading.Thread(target=self._mb_boot, args=(params,), daemon=True).start()

    def _mb_boot(self, params):
        try:
            if self.mb_engine is None:
                from marketbot.BuyBot import BuyBot as MarketBuyBot
                print("市场抢购引擎初始化中...", flush=True)
                self.mb_engine = MarketBuyBot()
            if not self.mb_running:
                # 初始化期间用户点了停止，直接放弃本次启动
                return
            worker = self.mb_worker
            if worker is None or not worker.is_alive():
                from marketbot.worker import Worker
                worker = Worker(self.mb_engine)
                self.mb_worker = worker
            worker.update_params(params["ideal"], params["unacceptable"],
                                 params["convertible"], params["key"],
                                 params["half"], params["loop_gap"], params["target"])
            worker.record_mouse_position()
            self.mb_pos = worker.mouse_position
            if not self.mb_pos:
                raise RuntimeError("未记录鼠标位置")
            self.cmd_q.put(("mb_pos", list(self.mb_pos)))
            worker.set_running(True)
            worker.start()
            self.cmd_q.put("mb_running")
        except Exception as e:
            self.mb_running = False
            print(f"市场抢购启动失败：{e}", flush=True)
            self.cmd_q.put(("mb_error", str(e)))

    def _mb_stop(self):
        if self.mb_worker is not None:
            self.mb_worker.set_running(False)
        self.mb_running = False
        self.mb_start_btn.configure(state="normal")
        self.mb_stop_btn.configure(state="disabled")
        self._mb_set_status("stopped")

    def _mb_set_status(self, state):
        if state == "running":
            self.mb_status.configure(text="循环运行中（F8/F9 或按钮控制）", style="OK.TLabel")
        elif state == "stopped":
            self.mb_status.configure(text="已停止", style="IDLE.TLabel")
        elif state == "error":
            self.mb_status.configure(text="启动失败，见日志", style="BAD.TLabel")
        else:
            self.mb_status.configure(text="待机", style="IDLE.TLabel")

    def _mb_poll(self):
        worker = self.mb_worker
        if worker is None:
            return
        alive = worker.is_alive()
        flag = bool(worker._is_running)
        if self.mb_running and alive and flag:
            self._mb_set_status("running")
        elif self.mb_running and alive and not flag:
            self._mb_set_status("starting")
        elif self.mb_running and not alive:
            self.mb_running = False
            self.mb_start_btn.configure(state="normal")
            self.mb_stop_btn.configure(state="disabled")
            self._mb_set_status("stopped")
            self._log("市场抢购已停止（达到购买数量或循环结束）", tag="ok")

    # ---------- 关闭 ----------
    def _on_close(self):
        busy = self.running or self.mb_running
        if busy:
            if messagebox.askyesno(
                    "后台执行",
                    "任务仍在等待/执行中。\n关闭窗口后任务会继续在后台运行，日志写入 ui.log。\n确定关闭窗口？"):
                self.root.destroy()
            return
        self.root.destroy()


def main():
    # 先重定向 print，确保 pythonw 下 bot 日志能进 UI
    stream = LogStream(os.path.join(BASE, "ui.log"))
    sys.stdout = stream
    sys.stderr = stream
    try:
        root = tk.Tk()
        app = App(root)
        root.protocol("WM_DELETE_WINDOW", app._on_close)
        if os.environ.get("UI_TEST_AUTOCLOSE"):
            root.after(int(os.environ["UI_TEST_AUTOCLOSE"]) * 1000, root.destroy)
        root.mainloop()
    except Exception:
        import traceback

        with open(os.path.join(BASE, "ui_crash.log"), "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        raise


if __name__ == "__main__":
    main()
