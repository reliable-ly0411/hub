"""Cross-platform NodeScope desktop. All controller calls run on Tk's event thread."""
import tkinter as tk
import unicodedata
from collections import Counter
from dataclasses import dataclass
from tkinter import ttk, filedialog, messagebox, font
from functools import lru_cache
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread

import preferences
from current_network import current_network, NetworkCheckError, summary as network_summary
from probes import SITES
from table_layout import CHECK_WIDTH, COLUMN_MIN, COLUMN_MAX, columns

INK, SOFT, EDGE, WHITE = "#142c45", "#526980", "#dce5ee", "#ffffff"
BLUE, PALE, BACK = "#1163cf", "#e9f2ff", "#f3f6fa"
GOOD, WARN, BAD = "#00755e", "#995200", "#b72e47"
LABELS = {
    "ok": "通过", "partial": "部分异常", "auth": "需登录", "challenge": "需验证", "limited": "限流",
    "blocked": "网站拒绝", "region": "地区限制", "risk": "地区风险", "timeout": "超时",
    "refused": "连接拒绝", "reset": "连接重置", "unreachable": "不可达",
    "dns": "DNS 故障", "certificate": "证书异常", "server": "网站故障",
    "socks": "代理故障", "transport": "传输故障", "proxy_auth": "代理认证",
    "eof": "连接中断",
    "network": "网络异常", "tls": "TLS 异常", "unknown": "待确认",
    "cancelled": "已取消", "error": "错误", "skipped": "跳过", "running": "检测中",
    "": "未检测",
}
CATEGORIES = {
    "全部结果": (),
    "双 AI 预检通过": (),
    "部分异常": ("partial",),
    "地区限制": ("region",),
    "地区风险": ("risk",),
    "网络故障": ("network", "timeout", "refused", "reset", "unreachable", "dns", "eof", "transport"),
    "连接超时": ("timeout",),
    "节点 / 代理": ("socks", "transport", "proxy_auth", "error", "skipped"),
    "TLS / 证书": ("tls", "certificate"),
    "验证 / 限流": ("auth", "challenge", "limited"),
    "网站拒绝": ("blocked",),
    "网站故障": ("server",),
    "待确认": ("unknown",),
}


def delay_text(p):
    delay = getattr(p, "delay", None)
    return "—" if delay is None else ("失败" if delay < 0 else f"{delay} ms")


def result_heading(label, record):
    fields = [label, LABELS.get(record.get("state", ""), "未知"), record.get("phase")]
    if record.get("code"):
        fields.append(f"HTTP {record['code']}")
    if record.get("ms") is not None:
        fields.append(f"{record['ms']} ms")
    fields.append(record.get("at"))
    return "  ·  ".join(str(value) for value in fields if value)


def tone(state):
    if state == "ok":
        return GOOD, "#def6ed"
    if state in ("partial", "risk", "auth", "challenge", "limited", "unknown"):
        return WARN, "#fff1d6"
    if state == "region":
        return "#7737ad", "#f0e5ff"
    if state in LABELS and state not in ("", "running", "cancelled", "skipped"):
        return BAD, "#fce8ed"
    if state == "running":
        return BLUE, PALE
    return SOFT, "#eef2f7"


STRATEGIES = {"轮询": "RoundRobin", "随机": "Random", "最低延迟": "LeastPing"}
DARK = {INK: "#e5ecf7", SOFT: "#b3c2d6", EDGE: "#3c4859", WHITE: "#202633",
        BLUE: "#75b4ff", PALE: "#203e61", BACK: "#171d27", GOOD: "#61d8b7",
        WARN: "#f5bd6d", BAD: "#ff97ac", "#def6ed": "#163e3b", "#fff1d6": "#493423",
        "#7737ad": "#d5afff", "#f0e5ff": "#422f56", "#fce8ed": "#502937",
        "#eef2f7": "#313c49", "#edf3fa": "#2a3343", "#cbd9e7": "#475468",
        "#eaf0f6": "#303846", "#f1f7ff": "#263246", "#f9fbfd": "#232c39",
        "#74889d": "#9caec1", "#c7d5e2": "#536074", "#e5edf6": "#313e51",
        "#ffd8df": "#743449", "#d7eaff": "#294b73", "#d8eaff": "#1e456a"}


@dataclass
class Press:
    x: int
    y: int
    state: int
    top: int
    left: int
    key: str | None
    double: bool
    axis: str = ""


class Desktop:
    def __init__(self, root, controller):
        self.root, self.c = root, controller
        self.selected, self.rows = set(), []
        self.sort_key, self.reverse, self.anchor = None, False, None
        self.version, self.top, self.left = None, 0, 0
        self.cols, self.column_drag = [], None
        self.full = 1
        cache_path = getattr(getattr(controller, "cache", None), "path", None)
        self.data_dir = Path(cache_path).parent if cache_path else None
        widths = self.load_setting("column-widths.json")
        self.column_widths = {key: value for key, value in widths.items()
                              if key in COLUMN_MIN and type(value) is int and COLUMN_MIN[key] <= value <= COLUMN_MAX}
        self.preferences = self.load_setting("ui.json")
        self.current, self.dialog = None, None
        self.pending = self.debounce = None
        self.network_request = None
        self.profile_map = {}
        self.window_system = root.tk.call("tk", "windowingsystem")
        self.mac = self.window_system == "aqua"
        self.dark = tk.BooleanVar(root, self.preferences.get("dark") is True)
        self.address = tk.BooleanVar(root)
        self.render = tk.BooleanVar(root, getattr(controller, "render_gemini", False))
        self.strategy = tk.StringVar(root, "轮询")
        self.tab_index = 0
        self.link_signature = None
        self.link_acknowledged = False
        self.search, self.group = tk.StringVar(root), tk.StringVar(root)
        self.category = tk.StringVar(root, "全部结果")
        self.passed, self.retry = tk.BooleanVar(root), tk.BooleanVar(root)
        self.sites = {s: tk.BooleanVar(root, True) for s in SITES}
        self.threads, self.timeout = tk.StringVar(root, "2"), tk.StringVar(root, "16")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.scale = max(.86, min(1 if self.mac else root.winfo_fpixels("1i") / 96, sw / 940, sh / 630))
        u = self.u
        version = Path(__file__).with_name("VERSION")
        if not version.is_file():
            version = version.parent.parent / "VERSION"
        root.title(f"NodeScope {version.read_text(encoding='utf-8').strip()}  ·  v2rayN 节点预检")
        w, h = min(sw - u(26), u(1220)), min(sh - u(86), u(805))
        root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//3)}")
        root.minsize(min(w, u(850)), min(h, u(450)))
        self.options_visible = None
        self.compact = h < u(650)
        self.fonts = {}
        available = set(font.families(root))
        family = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
                       "苹方-简", "Hiragino Sans GB", "Heiti SC", "Noto Sans CJK SC",
                       "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN",
                       "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback",
                       "Arial Unicode MS") if f in available),
                      font.nametofont("TkDefaultFont", root=root).actual("family"))
        for key, size, weight in (("title", 21, "bold"), ("body", 14, "normal"),
                                  ("bold", 14, "bold"), ("small", 13, "normal"),
                                  ("compact", 12, "normal"), ("tag", 12, "bold")):
            self.fonts[key] = font.Font(root, family=family,
                                        size=-u(size), weight=weight)
        self.configure_styles()
        self.actions = []
        self.build()
        self.refresh()
        root.after(150, self.tick)

    def load_setting(self, name):
        return preferences.load(self.data_dir / name) if self.data_dir else {}

    def save_setting(self, name, value):
        if not self.data_dir:
            return
        try:
            preferences.save(self.data_dir / name, value)
        except OSError:
            messagebox.showwarning("界面设置", f"本次更改已生效，但无法保存 {name}。请检查数据目录写入权限。",
                                   parent=self.root)

    def configure_styles(self):
        root, u = self.root, self.u
        root.configure(bg=self.color(BACK))
        style = ttk.Style(root)
        style.theme_use("clam")
        c = self.color
        style.configure("TCombobox", background=c(BACK), arrowcolor=c(INK), padding=u(4), fieldbackground=c(WHITE),
                        bordercolor=c(EDGE), lightcolor=c(WHITE), darkcolor=c(WHITE), arrowsize=u(14))
        style.map("TCombobox", fieldbackground=[("readonly", c(WHITE))],
                  foreground=[("readonly", c(INK))], selectbackground=[("readonly", c(WHITE))],
                  selectforeground=[("readonly", c(INK))])
        style.configure("Horizontal.TProgressbar", background="#0a9987", troughcolor=c(EDGE),
                        borderwidth=0, thickness=u(5), lightcolor="#0a9987", darkcolor="#0a9987")
        style.configure("TScrollbar", background=c("#c7d5e2"), troughcolor=c(BACK),
                        borderwidth=0, arrowsize=u(13))
        root.option_add("*TCombobox*Listbox.font", self.fonts["small"])
        for opt, color in (("background", WHITE), ("foreground", INK),
                           ("selectBackground", BLUE), ("selectForeground", WHITE)):
            root.option_add(f"*TCombobox*Listbox.{opt}", c(color))

    def color(self, value):
        return DARK.get(value, value) if self.dark.get() else value

    def change_theme(self):
        self.preferences["dark"] = self.dark.get()
        self.save_setting("ui.json", self.preferences)
        self.configure_styles()
        # 原地更新经典 Tk 控件，不销毁正在操作的输入框、详情与选择快照。
        palette = DARK if self.dark.get() else {dark: light for light, dark in DARK.items()}

        def repaint(parent):
            for child in parent.winfo_children():
                if isinstance(child, ttk.Combobox):
                    # 已经弹出过的下拉列表在 Tcl 侧缓存颜色。
                    popup = f"{child}.popdown.f.l"
                    if child.tk.call("winfo", "exists", popup):
                        child.tk.call(popup, "configure", "-background", self.color(WHITE),
                                      "-foreground", self.color(INK), "-selectbackground", self.color(BLUE),
                                      "-selectforeground", self.color(WHITE))
                elif not isinstance(child, ttk.Widget):
                    options = ("background", "foreground", "activebackground", "activeforeground",
                               "selectcolor", "highlightbackground", "insertbackground")
                    keys = child.keys()
                    changes = {k: palette[v] for k in options if k in keys
                               and (v := str(child[k])) in palette}
                    if changes:
                        child.configure(**changes)
                repaint(child)

        repaint(self.root)
        if self.dialog is not None and self.dialog.winfo_exists():
            self.info.tag_configure("sub", foreground=self.color(SOFT))
            self.info.content = None
        self.refresh()

    def u(self, size):
        return round(self.scale * size)

    def label(self, parent, text="", key="body", color=INK, **kw):
        return tk.Label(parent, text=text, fg=self.color(color), bg=parent["bg"], bd=0,
                        font=self.fonts[key], anchor="w", **kw)

    def button(self, parent, text, command, kind="soft", side="left", lock=False):
        bg, fg, active = {
            "main": (BLUE, WHITE, "#084ead"), "soft": (PALE, BLUE, "#d7eaff"),
            "plain": (parent["bg"], SOFT, "#e5edf6"), "danger": ("#fce8ed", BAD, "#ffd8df")
        }[kind]
        fg = self.color(fg)
        if kind == "main":
            bg, fg = "#1266ba", "#fff"
        if self.mac:
            fg = self.color(INK)
        b = tk.Button(parent, text=text, font=self.fonts["small"], relief="flat",
                      bd=0, bg=self.color(bg), fg=fg, activeforeground=fg, activebackground=self.color(active),
                      disabledforeground="#8395a9", cursor="hand2", command=command,
                      padx=self.u(7), pady=self.u(4), highlightthickness=0)
        b.pack(side=side, padx=self.u(2))

        def hover(inside):
            if b["state"] != "disabled":
                normal = parent["bg"] if kind == "plain" else self.color(bg)
                b.configure(bg=self.color(active) if inside else normal)

        b.bind("<Enter>", lambda e: hover(True))
        b.bind("<Leave>", lambda e: hover(False))
        if lock:
            self.actions.append(b)
        return b

    def check(self, parent, text, var, cb=None):
        b = tk.Checkbutton(parent, text=text, variable=var, command=cb, bg=parent["bg"],
                           fg=self.color(INK), activebackground=parent["bg"], activeforeground=self.color(BLUE),
                           selectcolor=self.color(WHITE),
                           font=self.fonts["small"], bd=0, cursor="hand2", highlightthickness=0)
        b.pack(side="left", padx=self.u(4))
        return b

    def build(self):
        u, root = self.u, self.root
        c = self.color
        self.frames = []

        def panel(color, **kw):
            widget = tk.Frame(root, bg=c(color), **kw)
            self.frames.append(widget)
            return widget
        top = panel(WHITE, padx=u(6), pady=u(4))
        top.pack(fill="x")
        # Pack the fixed action before the status, so long messages cannot hide it.
        self.connect_btn = self.button(top, "启动联动版", self.connect, "soft", "right")
        self.label(top, "NodeScope", "bold", BLUE).pack(side="left", padx=u(6))
        self.button(top, "目录", self.choose_dir, "plain", lock=True)
        self.button(top, "重读", lambda: self.call(self.c.reload, self.c.path), "plain", lock=True)
        self.label(top, "│", "small", SOFT).pack(side="left")
        self.activate_btn = self.button(top, "设为活动", self.activate, "soft")
        self.balance_btn = self.button(top, "负载均衡", self.balance, "soft")
        self.strategy_box = ttk.Combobox(top, textvariable=self.strategy, state="readonly",
                                         values=list(STRATEGIES), width=8, font=self.fonts["small"])
        self.strategy_box.pack(side="left", padx=u(3))
        self.undo_btn = self.button(top, "撤销", self.undo, "plain")
        self.check(top, "暗色", self.dark, self.change_theme)
        self.link = self.label(top, "", "small", SOFT, width=1, cursor="hand2")
        self.link.bind("<Button-1>", lambda e: messagebox.showinfo(
            "v2rayN 联动状态", self.link["text"], parent=root))
        self.link.pack(side="right", fill="x", expand=True, padx=u(6))
        notice = panel(BACK, padx=u(10), pady=u(2))
        notice.pack(fill="x")
        self.label(notice, "检测不切换节点。切换、均衡或撤销会重载核心，TUN 可能重连。", "small", WARN).pack(side="left")
        self.path = self.label(notice, "", "small", SOFT, width=1)
        self.path.configure(anchor="e")
        self.path.pack(side="right", fill="x", expand=True)
        self.path.bind("<Configure>", lambda e: self.show_path())
        controls = panel(WHITE, padx=u(6), pady=u(4))
        controls.pack(fill="x")
        row = tk.Frame(controls, bg=c(WHITE))
        row.pack(fill="x")
        self.main = self.button(row, "检测全部（跨组）", lambda: self.run("all"), "main")
        self.filtered = self.button(row, "检测筛选", lambda: self.run("filter"))
        self.picked = self.button(row, "检测选中", lambda: self.run("selected"))
        self.failed = self.button(row, "重测失败", lambda: self.run("failed"), "plain")
        self.cancel = self.button(row, "取消检测", lambda: self.call(self.c.stop), "danger")
        self.network_btn = self.button(row, "检测当前网络", self.check_current_network, "soft", "right")
        self.settings_btn = self.button(row, "检测设置", self.toggle_options, "plain", "right")
        opts = self.options_panel = tk.Frame(controls, bg=c(WHITE))
        self.label(opts, "站点", "small", SOFT).pack(side="left", padx=u(4))
        self.options = [self.check(opts, s, v, self.update_actions) for s, v in self.sites.items()]
        for title, v, nums in (("并发", self.threads, range(1, 6)),
                               ("超时秒数", self.timeout, range(4, 21))):
            self.label(opts, title, "small", SOFT).pack(side="left", padx=(u(9), u(4)))
            box = ttk.Combobox(opts, width=3, textvariable=v, values=list(nums),
                               state="readonly", font=self.fonts["small"])
            box.pack(side="left")
            self.options.append(box)
        self.options.append(self.check(opts, "重试 1 次", self.retry))
        self.options.append(self.check(opts, "匿名浏览器复核 Gemini", self.render, self.render_changed))
        self.show_options()
        root.bind("<Configure>", self.resize)
        footer = panel(WHITE, padx=u(9), pady=u(4))
        footer.pack(side="bottom", fill="x")
        self.button(footer, "导出筛选 CSV", self.export, "plain", "right")
        self.progress = ttk.Progressbar(footer, length=u(104))
        self.progress.pack(side="right", padx=(u(10), 0))
        self.count = self.label(footer, "", "small", BLUE)
        self.count.pack(side="right")
        self.status = self.label(footer, "", "small", SOFT, width=1)
        self.status.pack(side="left", fill="x", expand=True)
        tabs = panel(BACK, padx=u(5))
        tabs.pack(fill="x", pady=u(2))
        self.button(tabs, "〈", lambda: self.move_tabs(-1), "plain")
        self.button(tabs, "〉", lambda: self.move_tabs(1), "plain", "right")
        self.tabs = tk.Canvas(tabs, bg=c(BACK), highlightthickness=0, height=u(32),
                              width=1, cursor="hand2")
        self.tabs.pack(side="left", fill="x", expand=True)
        self.tabs.bind("<Configure>", lambda e: self.draw_tabs())
        self.tabs.bind("<Button-1>", self.use_tab)
        self.tabs.bind("<MouseWheel>", lambda e: self.move_tabs(-1 if e.delta > 0 else 1) if e.delta else None)
        if self.window_system == "x11":
            for number, delta in ((4, -1), (5, 1)):
                self.tabs.bind(f"<Button-{number}>", lambda e, d=delta: self.move_tabs(d))
        bar = panel(WHITE, padx=u(7), pady=u(3))
        bar.pack(fill="x")
        field = tk.Frame(bar, bg=c(WHITE), highlightthickness=1, highlightbackground=c(EDGE))
        field.pack(side="left")
        self.label(field, "搜索", "small", SOFT).pack(side="left", padx=u(7))
        search = tk.Entry(field, textvariable=self.search, font=self.fonts["body"], width=12,
                          relief="flat", bg=c(WHITE), fg=c(INK), insertbackground=c(BLUE))
        search.pack(side="left", pady=u(5))
        clear = self.label(field, " × ", "body", SOFT, cursor="hand2")
        clear.pack(side="left")
        clear.bind("<Button-1>", lambda e: self.search.set(""))
        root.bind("<Control-f>", lambda e: (search.focus_set(), search.selection_range(0, "end")))
        search.bind("<Escape>", lambda e: self.search.set(""))
        self.search.trace_add("write", self.search_changed)
        self.groups = ttk.Combobox(bar, state="readonly", textvariable=self.group,
                                   font=self.fonts["small"], width=12)
        self.groups.pack(side="left", padx=u(6))
        self.groups.bind("<<ComboboxSelected>>", lambda e: self.select_group(self.groups.current()))
        self.categories = ttk.Combobox(bar, state="readonly", textvariable=self.category,
                                       values=list(CATEGORIES), font=self.fonts["small"], width=13)
        self.categories.pack(side="left", padx=(0, u(8)))
        self.categories.bind("<<ComboboxSelected>>", lambda e: self.filter_changed(False))
        self.check(bar, "三站预检通过", self.passed, lambda: self.filter_changed(True))
        self.check(bar, "地址与端口", self.address, self.schedule)
        self.summary = self.label(bar, "", "small", GOOD)
        self.summary.pack(side="right")
        strip = panel(BACK)
        strip.pack(side="bottom", fill="x", padx=u(6), pady=u(2))
        self.button(strip, "清空选择", self.clear, "plain", "right")
        self.detail_btn = self.button(strip, "查看详情", self.details, "soft", "right")
        self.review_btn = self.button(strip, "已选 0", self.review, "plain")
        self.hint = self.label(strip, "", "small", SOFT, width=1)
        self.hint.pack(side="left", fill="x", expand=True)
        shell = panel(WHITE, highlightthickness=1, highlightbackground=c(EDGE))
        shell.pack(fill="both", expand=True, padx=u(5))
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(1, weight=1)
        self.head = tk.Canvas(shell, height=u(33), bg=c("#edf3fa"), highlightthickness=0)
        self.head.grid(row=0, column=0, sticky="ew")
        self.body = tk.Canvas(shell, width=1, height=1, bg=c(WHITE),
                              highlightthickness=0, takefocus=True)
        self.body.grid(row=1, column=0, sticky="nsew")
        self.vbar = ttk.Scrollbar(shell, command=self.scroll)
        self.vbar.grid(row=1, column=1, sticky="ns")
        self.hbar = ttk.Scrollbar(shell, orient="horizontal", command=self.hscroll)
        self.rh = u(32)
        self.body.bind("<Configure>", lambda e: self.schedule())
        self.head.bind("<Button-1>", self.header_click)
        self.head.bind("<Motion>", self.header_motion)
        self.head.bind("<B1-Motion>", self.header_drag)
        self.head.bind("<ButtonRelease-1>", self.header_release)
        self.head.bind("<Double-Button-1>", self.header_reset)
        # Tk 将主触点映射为指针时，三端均在释放时提交选择。
        self.list_press = self.list_last_tap = None
        self.body.bind("<Button-1>", self.list_pointer_down)
        self.body.bind("<Double-Button-1>", lambda e: self.list_pointer_down(e, True))
        self.body.bind("<B1-Motion>", self.list_pointer_move)
        self.body.bind("<ButtonRelease-1>", self.list_pointer_up)
        self.body.bind("<Control-a>", lambda e: self.select_visible(True))
        self.body.bind("<Return>", lambda e: self.activate())
        self.body.bind("<Button-3>", self.context)
        for target in (self.head, self.body):
            target.bind("<MouseWheel>", self.wheel)
            target.bind("<Shift-MouseWheel>", lambda e: self.wheel(e, horizontal=True))
            if self.window_system == "x11":
                for button, delta in ((4, 120), (5, -120)):
                    target.bind(f"<Button-{button}>", lambda e, d=delta: self.wheel(e, delta=d))
                    target.bind(f"<Shift-Button-{button}>", lambda e, d=delta: self.wheel(e, True, d))
                    try:  # 部分 X11 Tk 版本只支持 1–5 号按钮。
                        target.bind(f"<Button-{button+2}>", lambda e, d=delta: self.wheel(e, True, d))
                    except tk.TclError:
                        pass
        self.body.bind("<Left>", lambda e: self.hscroll("scroll", -1, "units"))
        self.body.bind("<Right>", lambda e: self.hscroll("scroll", 1, "units"))
        if self.mac:
            self.body.bind("<Button-2>", self.context)
            self.body.bind("<Control-Button-1>", self.context)
            self.body.bind("<Command-a>", lambda e: self.select_visible(True))
            root.bind("<Command-f>", lambda e: (search.focus_set(), search.selection_range(0, "end")))
        self.body.bind("<Escape>", lambda e: self.clear())
        for k, n in (("Prior", -1), ("Next", 1)):
            self.body.bind("<"+k+">", lambda e, d=n: self.scroll("scroll", d, "pages"))

    def resize(self, event):
        if event.widget is self.root:
            compact = event.height < self.u(650)
            if self.compact != compact:
                self.compact = compact
                self.show_options()

    def toggle_options(self):
        self.options_visible = not bool(self.options_panel.winfo_manager())
        self.show_options()

    def show_options(self):
        # 小屏默认让出一行给列表，用户主动展开或收起后不再随窗口变化。
        visible = not self.compact if self.options_visible is None else self.options_visible
        if visible:
            self.options_panel.pack(fill="x", pady=(self.u(4), 0))
        else:
            self.options_panel.pack_forget()
        self.settings_btn.configure(text="收起设置" if visible else f"设置 · {len(self.enabled_sites())} 站")

    def enabled_sites(self):
        return [name for name, value in self.sites.items() if value.get()]

    def render_changed(self):
        self.c.render_gemini = self.render.get()

    def review(self):
        if not self.selected:
            return
        # A read-only snapshot. Changing the selection never issues a command.
        shown = {p.id for p in self.rows}
        entries = [p for p in self.rows if p.id in self.selected]
        entries.extend(p for p in self.profile_map.values()
                       if p.id in self.selected and p.id not in shown)
        d = tk.Toplevel(self.root, bg=self.color(WHITE))
        d.title(f"已选节点快照 · {len(entries)} 个")
        d.transient(self.root)
        d.bind("<Escape>", lambda e: d.destroy())
        listing = tk.Listbox(d, font=self.fonts["body"], width=64, height=16,
                             bg=self.color(WHITE), fg=self.color(INK), relief="flat")
        sb = ttk.Scrollbar(d, command=listing.yview)
        sb.pack(side="right", fill="y")
        listing.configure(yscrollcommand=sb.set)
        listing.pack(side="left", fill="both", expand=True)
        for p in entries:
            status = "（筛选外）" if p.id not in shown else ""
            name = self.display_name(p.name or "未命名", "body")
            listing.insert("end", f"{status}  {name}   ·   {p.group}   ·   {p.protocol}")

    def select_group(self, i):
        self.groups.current(i)
        if i not in self.tab_slots.values():
            self.tab_index = i
        self.refresh(True)

    def move_tabs(self, delta):
        self.tab_index = max(0, min(len(self.group_values), self.tab_index+delta))
        self.draw_tabs()

    def use_tab(self, event):
        for (x, end), i in self.tab_slots.items():
            if x <= event.x < end:
                self.select_group(i)
                break

    def draw_tabs(self):
        t, u = self.tabs, self.u
        t.delete("all")
        x, self.tab_slots = 0, {}
        for i in range(self.tab_index, len(self.tab_labels)):
            label = self.tab_labels[i]
            selected = self.groups.current() == i
            key = "bold" if selected else "small"
            width = self.fonts[key].measure(label)+u(26)
            if x and x+width > t.winfo_width():
                break
            if selected:
                t.create_rectangle(x, 0, x+width, u(32), fill=self.color(WHITE), outline="")
                t.create_rectangle(x, u(29), x+width, u(32), fill=self.color(BLUE), outline="")
            self.write(t, x+u(13), u(15), label, key, BLUE if selected else SOFT)
            self.tab_slots[x, x+width] = i
            x += width

    def connection(self):
        return tuple(getattr(self.c, k, None) for k in
                     ("active_id", "linked", "link_status", "switching", "can_undo"))

    def connect(self):
        if self.busy() or getattr(self.c, "linked", False):
            return
        if not hasattr(self.c, "connect"):
            return
        if hasattr(self.c, "connect_notice") and (notice := self.c.connect_notice()):
            messagebox.showwarning("v2rayN 联动", notice, parent=self.root)
            return
        if not self.link_acknowledged:
            accepted = messagebox.askokcancel(
                "启动 v2rayN 联动版",
                "请先从原版 v2rayN 的托盘菜单手动正常退出，再点“确定”。\n"
                "联动版独立运行，使用原版的核心和配置。\n\n"
                "• 设为活动或启用负载均衡会重载核心，TUN 会短暂重连。\n"
                "• 均衡会在“未分组”中新增或复用策略组。\n"
                "• 撤销仅恢复之前的活动节点，保留均衡策略组。\n"
                "• 检测始终不会切换活动节点。",
                parent=self.root, icon="info", default="cancel")
            if not accepted:
                return
            self.link_acknowledged = True
        # The nested native dialog can dispatch poll events before it returns.
        if not self.busy() and not getattr(self.c, "linked", False):
            self.call(self.c.connect)

    def busy(self):
        return self.c.busy or getattr(self.c, "switching", False) or self.network_request is not None

    def targets(self):
        if self.debounce:
            self.visible_ids()
        if self.busy():
            return []
        ids = [p.id for p in self.rows if p.id in self.selected]
        return ids if len(ids) == len(self.selected) else []

    def activate(self):
        ids = self.targets()
        if len(ids) == 1 and hasattr(self.c, "activate"):
            self.call(self.c.activate, ids[0])
        return "break"

    def balance(self):
        ids = self.targets()
        if len(ids) >= 2 and hasattr(self.c, "balance"):
            self.call(self.c.balance, ids, STRATEGIES[self.strategy.get()])

    def undo(self):
        if getattr(self.c, "can_undo", False) and not self.busy():
            self.call(self.c.undo)

    def context(self, event):
        self.list_press = self.list_last_tap = None
        i = self.row_at(event.y)
        if not 0 <= i < len(self.rows):
            return "break"
        self.current = self.rows[i].id
        if self.current not in self.selected:
            self.selected = {self.current}
            self.anchor = self.current
        self.selection_changed()
        menu = tk.Menu(self.root, tearoff=False, font=self.fonts["small"],
                       bg=self.color(WHITE), fg=self.color(INK))
        menu.add_command(label="设为活动（重载核心）", accelerator="Enter",
                         state=self.activate_btn["state"], command=self.activate)
        menu.add_command(label=f"负载均衡 · {self.strategy.get()}（重载核心）",
                         state=self.balance_btn["state"], command=self.balance)
        menu.add_separator()
        menu.add_command(label="查看预检详情", command=self.details)
        menu.add_command(label=self.picked["text"], state=self.picked["state"],
                         command=lambda: self.run("selected"))
        menu.add_command(label=self.failed["text"], state=self.failed["state"],
                         command=lambda: self.run("failed"))
        menu.add_command(label="清空选择", command=self.clear)
        if hasattr(self, "popup"):
            self.popup.destroy()
        self.popup = menu
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def filter_changed(self, passed):
        if passed:
            self.category.set("全部结果")
        else:
            self.passed.set(False)
        self.refresh(True)

    def search_changed(self, *_):
        if self.debounce:
            self.root.after_cancel(self.debounce)
        self.debounce = self.root.after(110, self.apply_search)

    def apply_search(self):
        self.debounce = None
        self.refresh(True)

    def show_path(self):
        w = self.path.winfo_width() - self.u(12)
        self.path.configure(text=self.fit(str(self.c.path or "请选择 v2rayN 目录"), w, "small", True))

    def tick(self):
        try:
            self.c.poll()
            if self.version != self.c.version or self.connection() != self.link_signature:
                self.refresh()
        finally:
            self.root.after(150, self.tick)

    def call(self, fn, *args):
        err = fn(*args)
        self.refresh()
        if err:
            messagebox.showwarning("节点连通性检测", err, parent=self.root)

    def choose_dir(self):
        path = filedialog.askdirectory(parent=self.root, title="选择 v2rayN 安装目录",
                                       initialdir=self.c.path or None)
        if path:
            self.call(self.c.reload, path)

    def visible_ids(self):
        if self.debounce:
            self.root.after_cancel(self.debounce)
            self.apply_search()
        return [p.id for p in self.rows]

    def export(self):
        ids = self.visible_ids()
        if not ids:
            return messagebox.showinfo("导出 CSV", "当前筛选没有节点。", parent=self.root)
        file = filedialog.asksaveasfilename(parent=self.root, title="导出当前筛选的节点",
                initialfile="节点连通性.csv", defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if file:
            self.call(self.c.export, file, ids)

    def check_current_network(self):
        if self.busy():
            return
        labels = self.enabled_sites()
        if not labels:
            return
        path, timeout = self.c.path, int(self.timeout.get())
        result = self.network_request = SimpleQueue()
        self.update_actions()

        def check():
            try:
                result.put((True, network_summary(current_network(path, labels, timeout))))
            except NetworkCheckError as exc:
                result.put((False, str(exc)))
            except Exception:
                result.put((False, "当前网络检测未完成。"))

        def finish():
            try:
                ok, output = result.get_nowait()
            except Empty:
                self.root.after(120, finish)
                return
            self.network_request = None
            self.update_actions()
            show = messagebox.showinfo if ok else messagebox.showwarning
            show("当前网络（不测试候选节点）", output, parent=self.root)

        Thread(target=check, daemon=True).start()
        self.root.after(120, finish)

    def run(self, mode):
        if self.busy():
            return
        ids = self.visible_ids()
        if mode == "all":
            ids = list(self.profile_map)
        elif mode == "selected" or (mode == "failed" and self.selected):
            ids = [k for k in self.profile_map if k in self.selected]
        sites = self.enabled_sites()
        if ids and sites:
            self.call(self.c.start, ids, sites, int(self.threads.get()), int(self.timeout.get()),
                      self.retry.get(), mode == "failed")

    def result(self, p, site):
        return self.c.results.get(p.id, {}).get(site, {})

    def refresh(self, reset=False):
        c = self.c
        old = self.rows[self.offset].id if 0 < self.offset < len(self.rows) and not reset else None
        self.version = c.version
        self.link_signature = self.connection()
        self.profile_map = {p.id: p for p in c.profiles}
        self.selected.intersection_update(self.profile_map)
        self.show_path()
        counts = Counter(p.group for p in c.profiles)
        groups = list(counts)
        entries = ["全部分组"] + [g or "未分组" for g in groups]
        if getattr(self, "group_values", None) != groups:
            prev = self.group.get()
            self.group_values = groups
            self.groups.configure(values=entries)
            self.groups.current(entries.index(prev) if prev in entries else 0)
        self.tab_index = min(self.tab_index, len(groups))
        self.tab_labels = [f"全部 ({len(c.profiles)})"] + [
            f"{self.fit(g or '未分组', self.u(145), 'bold')} ({n})" for g, n in counts.items()]
        self.draw_tabs()
        gi = self.groups.current()
        query, passed = self.search.get().strip().casefold(), self.passed.get()
        pool = [p for p in c.profiles if (gi <= 0 or p.group == groups[gi-1]) and
                (not query or query in f"{p.name} {p.group} {p.protocol} {p.error}".casefold()
                 or any(query == str(self.result(p, site).get("region", "")).casefold() for site in SITES))]
        category = self.category.get()
        wanted = CATEGORIES[category]
        self.scores = {}
        matching, good = [], []
        for p in pool:
            states = tuple(self.result(p, s).get("state", "") for s in SITES)
            tested = any(st not in ("", "running", "cancelled", "skipped") for st in states)
            score = states.count("ok") if tested else -1
            self.scores[p.id] = score
            if score == 3:
                good.append(p)
            if category == "双 AI 预检通过":
                if states[:2] == ("ok", "ok"):
                    matching.append(p)
            elif not wanted or any(st in wanted for st in states) or any(
                    check.get("state") in wanted for site in SITES
                    for check in (self.result(p, site).get("checks") or ())):
                matching.append(p)
            elif category == "节点 / 代理" and (p.error or any(
                    st not in ("", "ok", "running", "cancelled") and
                    str(self.result(p, site).get("phase", "")).startswith(
                        ("节点", "连接节点", "连接本机代理", "SOCKS5"))
                    for site, st in zip(SITES, states))):
                matching.append(p)
        self.summary.configure(text=f"三站通过  {len(good)} / {len(pool)}")
        self.rows = good if passed else matching
        if self.sort_key:
            key = self.sort_key
            if key in SITES:
                def rank(p):
                    r = self.result(p, key)
                    state = r.get("state", "")
                    ms = r.get("ms")
                    return (list(LABELS).index(state) if state in LABELS else 99,
                            ms if ms is not None else 10**8)
                self.rows.sort(key=rank, reverse=self.reverse)
            elif key == "score":
                self.rows.sort(key=lambda p: self.scores[p.id], reverse=not self.reverse)
            elif key == "delay":
                def original_delay(p):
                    ms = getattr(p, "delay", None)
                    return (ms is None or ms < 0, ms or 0)
                self.rows.sort(key=original_delay, reverse=self.reverse)
            elif key == "port":
                self.rows.sort(key=lambda p: getattr(p, key, 0) or 0, reverse=self.reverse)
            else:
                self.rows.sort(key=lambda p: str(getattr(p, key, "")).casefold(), reverse=self.reverse)
        if reset:
            self.offset = 0
        elif old is not None:
            row = next((i for i, p in enumerate(self.rows) if p.id == old), self.offset)
            self.top = row * self.rh + self.top % self.rh
        self.status.configure(text=c.status or "就绪  ·  请选择站点和检测范围")
        self.count.configure(text=f"{c.done} / {c.total}" if c.total else f"共 {len(c.profiles)} 个节点")
        self.progress.configure(maximum=max(1, c.total), value=c.done)
        self.selection_changed()

    def selection_changed(self):
        self.update_actions()
        self.schedule()
        self.update_detail()

    def update_actions(self):
        busy = self.busy()
        ready = not busy and bool(self.enabled_sites())
        self.picked.configure(text=f"检测选中 ({len(self.selected)})")
        self.filtered.configure(text=f"检测筛选 ({len(self.rows)})")
        self.failed.configure(text="重测选中失败项" if self.selected else "重测筛选失败项")
        for b in self.actions:
            b.configure(state="disabled" if busy else "normal")
        for b, valid in ((self.main, self.profile_map), (self.filtered, self.rows),
                         (self.picked, self.selected), (self.failed, self.selected or self.rows)):
            b.configure(state="normal" if ready and valid else "disabled")
        self.network_btn.configure(state="normal" if ready else "disabled",
                                   text="检测当前网络" if self.network_request is None else "正在检测当前网络")
        self.main.configure(bg="#1266ba" if ready and self.profile_map else self.color(EDGE))
        self.cancel.configure(state="normal" if self.c.busy else "disabled",
                              bg=self.color("#fce8ed" if self.c.busy else BACK))
        for b in self.options:
            b.configure(state="disabled" if busy else
                        ("readonly" if isinstance(b, ttk.Combobox) else "normal"))
        self.detail_btn.configure(state="normal" if self.current in self.profile_map else "disabled")
        self.visible_selected = sum(p.id in self.selected for p in self.rows)
        hidden = len(self.selected) - self.visible_selected
        self.review_btn.configure(text=f"已选 {len(self.selected)} 个" + ("  ▾" if self.selected else ""),
                                  state="normal" if self.selected else "disabled")
        for button, allowed in ((self.activate_btn, not hidden and self.visible_selected == 1),
                                (self.balance_btn, not hidden and self.visible_selected >= 2),
                                (self.undo_btn, getattr(self.c, "can_undo", False))):
            button.configure(state="normal" if allowed and not busy else "disabled")
        self.strategy_box.configure(state="disabled" if busy else "readonly")
        linked = getattr(self.c, "linked", False)
        if linked and self.connect_btn.winfo_manager():
            self.connect_btn.pack_forget()
        elif not linked and not self.connect_btn.winfo_manager():
            self.connect_btn.pack(side="right", before=self.link, padx=self.u(2))
        self.connect_btn.configure(state="disabled" if busy else "normal")
        self.link.configure(text=getattr(self.c, "link_status", "") or
                            ("v2rayN 已连接" if linked else "v2rayN 未连接"),
                            fg=self.color(GOOD if linked else SOFT))
        if hidden:
            note = f"含筛选外 {hidden} 个，请清空后重选，再切换或均衡"
        elif self.selected:
            names = [p.name or "未命名" for p in self.rows if p.id in self.selected]
            note = self.fit(self.display_name("、".join(names[:4]), "small"), self.u(225), "small")
            note += "…" if len(names) > 4 else ""
        else:
            note = "拖动表头右边缘调宽，双击复位 · Shift + 滚轮横移"
        self.hint.configure(text=note + "   ·   仅匿名预检")

    @lru_cache(maxsize=2048)
    def display_name(self, name, key):
        # X11 下 Tk 的彩色字体回退可能把单个符号量成零宽或上万像素。
        # 仅在显示层替换异常字形，保留原名用于搜索、排序和导出。
        if self.window_system != "x11":
            return name
        f = self.fonts[key]
        replacements = {}
        for ch in set(name):
            if unicodedata.category(ch) == "So" and not 0 < f.measure(ch) <= 2 * f.metrics("linespace"):
                replacements[ord(ch)] = "[火箭]" if ch == "🚀" else f"[U+{ord(ch):X}]"
        return name.translate(replacements) if replacements else name

    @lru_cache(maxsize=2048)
    def name_cell(self, name, width, active):
        # 按字号从大到小找能放下全名的一档。仍放不下时，用原字号省略，详情可看全名。
        keys = ("bold", "tag") if active else ("body", "small", "compact")
        name = " ".join(name.split())
        for key in keys:
            label = self.display_name(name, key)
            if self.fonts[key].measure(label) <= width:
                return label, key
        key = keys[0]
        return self.fit(self.display_name(name, key), width, key), key

    @lru_cache(maxsize=8192)
    def fit(self, text, width, key, from_end=False):
        text = " ".join(text.split())
        f = self.fonts[key]
        if f.measure(text) <= width:
            return text
        a, b = 0, len(text)
        while a < b:
            i = (a+b+1)//2
            part = "…" + text[-i:] if from_end else text[:i] + "…"
            if f.measure(part) <= width:
                a = i
            else:
                b = i-1
        return ("…" + text[len(text)-a:]) if from_end else text[:a]+"…"

    def schedule(self):
        if not self.pending:
            self.pending = self.root.after_idle(self.draw)

    @property
    def offset(self):
        return self.top // self.rh

    @offset.setter
    def offset(self, row):
        self.top = row * self.rh

    def row_at(self, y):
        return (self.top + y) // self.rh

    def move_view(self, *, top=None, left=None):
        self.list_last_tap = None
        if top is not None:
            self.top = max(0, min(top, len(self.rows)*self.rh - self.body.winfo_height()))
        if left is not None:
            self.left = max(0, min(left, self.full - self.body.winfo_width()))
        self.schedule()
        return "break"

    def scroll(self, action, value, unit=None):
        if action == "moveto":
            return self.move_view(top=round(float(value) * len(self.rows) * self.rh))
        step = max(self.rh, self.body.winfo_height()-self.rh) if unit == "pages" else self.rh
        return self.move_view(top=self.top + int(value)*step)

    def hscroll(self, action, value, unit=None):
        if action == "moveto":
            return self.move_view(left=round(float(value) * self.full))
        step = max(1, self.body.winfo_width()-self.u(36)) if unit == "pages" else self.u(32)
        return self.move_view(left=self.left + int(value)*step)

    def wheel(self, event, horizontal=False, delta=None):
        delta = event.delta if delta is None else delta
        if not delta:
            return "break"
        # Win32/X11 一格 120 对应两行，精细滚轮保留小增量。Aqua 直接报告小步数。
        unit = self.u(12) if self.mac else self.rh * 2 / 120
        pixels = max(1, round(abs(delta) * unit)) * (-1 if delta > 0 else 1)
        if horizontal:
            return self.move_view(left=self.left + pixels)
        return self.move_view(top=self.top + pixels)

    def box(self, cn, x, y, checked, partial=False):
        d, u = self.u(7), self.u
        cn.create_rectangle(x-d, y-d, x+d, y+d, outline=self.color(BLUE if checked else "#a5b7c9"),
                            fill="#1266ba" if checked else self.color(WHITE))
        if checked:
            if partial:
                cn.create_line(x-u(4), y, x+u(4), y, fill=WHITE, width=u(2))
            else:
                cn.create_line(x-u(4), y, x-u(1), y+u(3), x+u(5), y-u(4),
                               fill=WHITE, width=u(2))

    def write(self, cn, x, y, text, key="body", color=INK, anchor="w"):
        cn.create_text(x, y, text=text, anchor=anchor, font=self.fonts[key], fill=self.color(color))

    def draw(self):
        self.pending = None
        b, h, u = self.body, self.head, self.u
        w, ht = b.winfo_width(), b.winfo_height()
        self.page = max(1, ht//self.rh)
        n = len(self.rows)
        height = max(1, n*self.rh)
        self.top = max(0, min(self.top, height-ht))
        self.vbar.set(self.top/height, min(1, (self.top+ht)/height))
        layout = columns(w, self.scale, self.address.get(), self.column_widths)
        self.full = max(w, sum(cw for _, _, cw in layout))
        self.left = max(0, min(self.left, self.full-w))
        if w < self.full:
            self.hbar.grid(row=2, column=0, sticky="ew")
            self.hbar.set(self.left/self.full, (self.left+w)/self.full)
        else:
            self.hbar.grid_remove()
        h.delete("all")
        b.delete("all")
        x = -self.left
        self.cols = []
        for key, title, cw in layout:
            self.cols.append((x, cw, key))
            if key is None:
                self.box(h, x+cw//2, u(16), self.visible_selected > 0, self.visible_selected < n)
            else:
                descending = self.reverse != (key == "score")
                indicator = (" ↓" if descending else " ↑") if self.sort_key == key else ""
                color = BLUE if indicator else INK
                h.create_line(x+cw-1, u(6), x+cw-1, u(26), fill=self.color("#cbd9e7"))
                caption = self.fit(title+indicator, cw-u(15), "bold")
                self.write(h, x+u(8), u(16), caption, "bold", color)
            x += cw
        if not n:
            msg = "没有符合筛选条件的节点" if self.profile_map else "尚未读取到节点"
            self.write(b, w//2, ht//2-u(15), msg, "bold", INK, "center")
            self.write(b, w//2, ht//2+u(15), "请调整搜索或筛选条件" if self.profile_map else
                       "请在左上角选择 v2rayN 安装目录，再重新读取", "small", SOFT, "center")
        for i, p in enumerate(self.rows[self.offset:self.offset+self.page+2]):
            y = self.rh*i - self.top % self.rh
            mid = y + self.rh//2
            checked = p.id in self.selected
            active = p.id == getattr(self.c, "active_id", None)
            if checked or active or (i+self.offset)%2:
                bg = "#d8eaff" if active else PALE if checked else "#f9fbfd"
                b.create_rectangle(0, y, w, y+self.rh, outline="", fill=self.color(bg))
            if active:
                b.create_rectangle(0, y, u(4), y+self.rh, outline="", fill=self.color(BLUE))
            b.create_line(0, y+self.rh-1, w, y+self.rh-1, fill=self.color("#eaf0f6"))
            for x, cw, key in self.cols:
                if key is None:
                    self.box(b, x+cw//2, mid, checked)
                elif key == "score":
                    score = self.scores[p.id]
                    self.write(b, x+u(5), mid, "—" if score < 0 else f"{score}/3",
                               "bold", GOOD if score == 3 else SOFT)
                elif key == "delay":
                    value = delay_text(p)
                    self.write(b, x+u(5), mid, self.fit(value, cw-u(9), "small"), "small",
                               BAD if value == "失败" else SOFT)
                elif key in SITES:
                    r = self.result(p, key)
                    state = r.get("state", "")
                    fg, bg = tone(state)
                    if state:
                        caption = LABELS.get(state, "未知")
                        if key == "ChatGPT" and state != "region" and any(
                                item.get("state") == "region" for item in (r.get("checks") or [])[1:]):
                            caption = "接口限区"
                            fg, bg = tone("region")
                        badge = self.fonts["tag"].measure(caption) + u(12)
                        b.create_rectangle(x+u(4), mid-u(11), x+u(4)+badge, mid+u(11),
                                           fill=self.color(bg), outline="")
                        self.write(b, x+u(4)+badge//2, mid, caption, "tag", fg, "center")
                        ms = r.get("ms")
                        if isinstance(ms, (int, float)):
                            available = cw - badge - u(13)
                            value = f"{ms} ms"
                            if ms >= 1000 and self.fonts["small"].measure(value) > available:
                                value = f"{ms/1000:.1f} s"
                            region = r.get("region", "")
                            if region:
                                full = f"{region}  {value}"
                                value = full if self.fonts["small"].measure(full) <= available else region
                            value = self.fit(value, available, "small")
                            self.write(b, x+cw-u(5), mid, value, "small", SOFT, "e")
                    else:
                        self.write(b, x+u(16), mid, "未检测", "small", "#74889d")
                else:
                    raw = str(getattr(p, key, "") or {"name": "未命名节点", "group": "未分组"}.get(key, "—"))
                    if key == "name":
                        error = p.error and p.protocol != "策略组"
                        if error:
                            raw = "!  " + raw
                        if active:
                            raw = "▶ " + raw
                        value, font_key = self.name_cell(raw, cw-u(12), active)
                        fg = BLUE if active else BAD if error else INK
                    else:
                        if key == "group" and not p.group_enabled:
                            raw = "[停更] " + raw
                        value = self.fit(raw, cw-u(12), "small")
                        font_key, fg = "small", SOFT
                    self.write(b, x+u(5), mid, value, font_key, fg)

    def column_edge(self, pointer):
        return next(((key, cw) for x, cw, key in self.cols
                     if key is not None and abs(pointer-(x+cw)) <= self.u(5)), None)

    def header_motion(self, event):
        self.head.configure(cursor="sb_h_double_arrow" if self.column_drag or self.column_edge(event.x) else "hand2")

    def header_drag(self, event):
        if self.column_drag is not None:
            key, start, width, initial = self.column_drag
            delta = event.x_root-start
            if delta:
                value = round((width+delta)/self.scale)
                self.column_widths[key] = min(COLUMN_MAX, max(COLUMN_MIN[key], value))
            elif initial is None:
                self.column_widths.pop(key, None)
            else:
                self.column_widths[key] = initial
            self.schedule()
        return "break"

    def header_release(self, event):
        if self.column_drag is not None:
            key, _, _, initial = self.column_drag
            self.header_drag(event)
            self.column_drag = None
            if self.column_widths.get(key) != initial:
                self.save_setting("column-widths.json", self.column_widths)
            self.header_motion(event)
        return "break"

    def header_reset(self, event):
        edge = self.column_edge(event.x)
        if edge:
            self.column_drag = None
            if self.column_widths.pop(edge[0], None) is not None:
                self.save_setting("column-widths.json", self.column_widths)
                self.schedule()
            return "break"
        return self.header_click(event)

    def header_click(self, event):
        edge = self.column_edge(event.x)
        if edge:
            key, width = edge
            self.column_drag = (key, event.x_root, width, self.column_widths.get(key))
            self.header_motion(event)
            return "break"
        for x, cw, key in self.cols:
            if x <= event.x < x+cw:
                if key is None:
                    self.select_visible(self.visible_selected < len(self.rows))
                else:
                    if self.sort_key == key and self.reverse:
                        self.sort_key, self.reverse = None, False
                    else:
                        self.reverse = self.sort_key == key
                        self.sort_key = key
                    self.refresh(True)
                break

    def clear(self):
        self.selected.clear()
        self.anchor = None
        self.selection_changed()

    def select_visible(self, enabled):
        op = self.selected.update if enabled else self.selected.difference_update
        op(p.id for p in self.rows)
        self.selection_changed()

    def list_pointer_down(self, event, double=False):
        i = self.row_at(event.y)
        key = self.rows[i].id if 0 <= i < len(self.rows) else None
        self.list_press = Press(event.x, event.y, event.state, self.top, self.left, key, double)

    def list_pointer_move(self, event):
        press = self.list_press
        if press is None:
            return
        dx, dy = press.x - event.x, press.y - event.y
        if not press.axis:
            # 8 个逻辑像素内视为轻点抖动。越过阈值后锁定方向，即使滑回起点也不选行。
            if max(abs(dx), abs(dy)) < self.u(8):
                return
            press.axis = "y" if abs(dy) >= abs(dx) else "x"
        if press.axis == "y":
            return self.move_view(top=press.top + dy)
        return self.move_view(left=press.left + dx)

    def list_pointer_up(self, event):
        press = self.list_press
        if press is None:
            return
        self.list_pointer_move(event)
        self.list_press = None
        i = self.row_at(press.y)
        if (press.axis or press.top != self.top or press.left != self.left
                or not 0 <= event.x < self.body.winfo_width()
                or not 0 <= event.y < self.body.winfo_height()
                or not 0 <= i < len(self.rows) or self.rows[i].id != press.key):
            self.list_last_tap = None
        elif press.double and press.key == self.list_last_tap:
            self.list_last_tap = None
            self.double_click(press)
        else:
            self.list_last_tap = press.key
            self.click(press)
        return "break"

    def click(self, event):
        i = self.row_at(event.y)
        if not 0 <= i < len(self.rows):
            return
        self.body.focus_set()
        k = self.rows[i].id
        self.current = k
        if event.state & 1 and self.anchor is not None:
            j = next((j for j, p in enumerate(self.rows) if p.id == self.anchor), i)
            self.selected.update(p.id for p in self.rows[min(i,j):max(i,j)+1])
        else:
            if event.x+self.left < self.u(CHECK_WIDTH) or event.state & (12 if self.mac else 4):
                self.selected.symmetric_difference_update([k])
            else:
                self.selected = {k}
            self.anchor = k
        self.selection_changed()

    def double_click(self, event):
        i = self.row_at(event.y)
        if 0 <= i < len(self.rows) and event.x+self.left >= self.u(CHECK_WIDTH):
            self.current = self.rows[i].id
            self.details()

    def details(self):
        if self.current not in self.profile_map:
            return
        if self.dialog is None or not self.dialog.winfo_exists():
            d = self.dialog = tk.Toplevel(self.root, bg=self.color(WHITE))
            d.transient(self.root)
            d.title("节点检测详情")
            d.bind("<Escape>", lambda e: d.destroy())
            self.info = tk.Text(d, bg=self.color(WHITE), fg=self.color(INK), relief="flat", wrap="word", width=68,
                                height=22, font=self.fonts["body"], padx=self.u(20),
                                pady=self.u(15), spacing3=self.u(4))
            self.info.tag_configure("title", font=self.fonts["title"])
            self.info.tag_configure("sub", foreground=self.color(SOFT), font=self.fonts["small"])
            sb = ttk.Scrollbar(d, command=self.info.yview)
            sb.pack(side="right", fill="y")
            self.info.configure(yscrollcommand=sb.set)
            self.info.pack(fill="both", expand=True)
        self.update_detail()
        self.dialog.lift()

    def update_detail(self):
        if self.dialog is None or not self.dialog.winfo_exists():
            return
        p = self.profile_map.get(self.current)
        if not p:
            self.dialog.destroy()
            return
        t = self.info
        lines = [(self.display_name(p.name or "未命名节点", "title")+"\n", "title"),
                 (f"{p.group or '未分组'}   /   {p.protocol}   /   " +
                  ("订阅更新已启用" if p.group_enabled else "订阅停更，仍可检测")+
                  f"   /   v2rayN 原延迟 {delay_text(p)}\n", "sub")]
        lines.append(("免登录预检，未验证实际对话。地区标记仅供参考。\n", "sub"))
        if p.error:
            lines.append((p.error+"\n", "error"))
        for s in SITES:
            r = self.result(p, s)
            state = r.get("state", "")
            lines.append(("\n" + result_heading(s, r) + "\n", state or "sub"))
            if r.get("detail"):
                lines.append((r["detail"]+"\n", "sub"))
            if r.get("evidence"):
                lines.append(("判断依据  "+str(r["evidence"])+"\n", "sub"))
            if r.get("region"):
                lines.append((f"地区标记  {r['region']}（仅供参考）\n", "sub"))
            for check in r.get("checks") or ():
                status = check.get("state", "")
                heading = result_heading(check.get("label") or "端点", check)
                lines.append(("   •  " + heading + "\n", status or "sub"))
                if check.get("detail"):
                    lines.append(("       "+str(check["detail"])+"\n", "sub"))
        lines.append(("\n预检通过不代表帐号登录、模型调用或 Git 操作可用。", "sub"))
        if getattr(t, "content", None) == lines:
            return
        t.content = lines
        t.configure(state="normal")
        t.delete("1.0", "end")
        for line, key in lines:
            if key in LABELS:
                t.tag_configure(key, foreground=self.color(tone(key)[0]), font=self.fonts["bold"])
            t.insert("end", line, key)
        t.configure(state="disabled")
