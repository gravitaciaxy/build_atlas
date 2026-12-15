"""A standalone Windows campaign window. Interacts only with its own HWND."""
import ctypes
from ctypes import wintypes
import sys
import tkinter as tk

from .i18n import english

BG, BAR, INK, SOFT = "#181919", "#101113", "#f0ede2", "#bcbab2"
GOLD, GREEN, MUTED = "#dfbd81", "#abdca4", "#879187"


def window_style(root, clickthrough):
    if sys.platform != "win32":
        return
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetAncestor.restype = wintypes.HWND
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    hwnd = user.GetAncestor(root.winfo_id(), 2)
    if hwnd:
        flags = user.GetWindowLongW(hwnd, -20)
        # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED
        flags |= 0x08080080
        user.SetWindowLongW(hwnd, -20, flags | 0x20 if clickthrough else flags & ~0x20)


def difference(s):
    if s["areaLevel"] is None or "town" in (s["zoneId"] or "").lower():
        return ""
    delta = s["level"] - s["areaLevel"]
    return f"{delta:+}" if delta else "±0"


class Overlay:
    def __init__(self, tracker, language=None):
        self.tracker = tracker
        self.language = language
        self.root = t = tk.Tk()
        t.withdraw()
        t.title(self.translate("Build Atlas · Кампания"))
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=BAR)
        t.protocol("WM_DELETE_WINDOW", lambda: self.change("overlay", False))
        self.version = self.drag = None
        self.settings = False
        self.zone = None
        self.page = 0
        self.width = max(343, round(t.winfo_fpixels("1i") * 3.58))

    def change(self, action, value):
        try:
            self.tracker.change(action, value)
        except (ValueError, OSError):
            self.version = None
        self.root.after_idle(self.refresh)

    def translate(self, text):
        if self.language is None or self.language.current != "en":
            return text
        return text.replace(text.strip(), english(text.strip()))

    def label(self, parent, text, color=SOFT, size=10, *, bold=False, cmd=None, **kw):
        text = self.translate(text)
        label = tk.Label(parent, text=text, fg=color, bg=parent.cget("bg"), padx=0, pady=1,
                         font=("Segoe UI", size, "bold" if bold else "normal"), **kw)
        if cmd:
            label.configure(cursor="hand2")
            label.bind("<Button-1>", lambda e: cmd())
            label.bind("<Enter>", lambda e: label.configure(fg="white"))
            label.bind("<Leave>", lambda e: label.configure(fg=color))
        return label

    def start_drag(self, e):
        self.drag = (e.x_root-self.root.winfo_x(), e.y_root-self.root.winfo_y())

    def move(self, e):
        if self.drag:
            self.place(e.x_root-self.drag[0], e.y_root-self.drag[1])

    def drop(self, e):
        if self.drag:
            self.drag = None
            self.change("pos", [self.root.winfo_x(), self.root.winfo_y()])

    def place(self, x, y):
        t = self.root
        x = max(0, min(t.winfo_screenwidth()-self.width, x))
        y = max(0, min(t.winfo_screenheight()-t.winfo_reqheight(), y))
        t.geometry(f"{self.width}x{t.winfo_reqheight()}+{x}+{y}")

    def toggle_settings(self):
        self.settings = not self.settings
        self.version = None
        self.root.after_idle(self.refresh)

    def turn_page(self, page):
        self.page = page
        self.version = None
        self.root.after_idle(self.refresh)

    def draw(self, s):
        t = self.root
        for child in t.winfo_children():
            child.destroy()
        head = tk.Frame(t, bg=BAR, padx=7, pady=3)
        head.pack(fill="x")
        def button(text, fn, color=SOFT, side="right"):
            self.label(head, text, color, 10, cmd=fn).pack(side=side, padx=5)
        button("▸" if s["collapsed"] else "▴", lambda: self.change("collapsed", not s["collapsed"]), side="left")
        button("×", lambda: self.change("overlay", False))
        button("⚙", self.toggle_settings, GOLD if self.settings else SOFT)
        button("◆" if s["pinned"] else "◇", lambda: self.change("pinned", not s["pinned"]), GOLD)
        mode = "Просмотр" if s["manual"] else "Пауза" if not s["auto"] else "Нет журнала" if not s["online"] else "Кампания"
        title = s["name"] if s["collapsed"] and s["name"] else f"Build Atlas  ·  {self.translate(mode)}"
        handle = self.label(head, title, GOLD, 9)
        handle.pack(fill="x", expand=True)
        if not s["pinned"]:
            handle.configure(cursor="fleur")
            handle.bind("<ButtonPress-1>", self.start_drag)
            handle.bind("<B1-Motion>", self.move)
            handle.bind("<ButtonRelease-1>", self.drop)
        if self.settings:
            line = tk.Frame(t, bg=BAR, padx=12, pady=5)
            line.pack(fill="x")
            self.label(line, "Непрозрачность", size=9).pack(side="left")
            for n in (65, 80, 94, 100):
                self.label(line, f"{n}%", GOLD if s["opacity"]==n else SOFT, 9,
                           cmd=lambda n=n: self.change("opacity", n)).pack(side="left", padx=6)
        if s["collapsed"]:
            return
        body = tk.Frame(t, bg=BG, padx=12, pady=8)
        body.pack(fill="x")
        zone = tk.Frame(body, bg=BG)
        zone.pack(fill="x")
        diff = difference(s)
        if diff:
            badge = self.label(zone, f" {diff} ", GREEN if abs(s["level"]-s["areaLevel"])<=2 else GOLD, 9, bold=True)
            badge.configure(bg="#2c3d31" if badge.cget("fg")==GREEN else "#483a29")
            badge.pack(side="right")
        self.label(zone, s["name"] or "Жду входа в локацию", INK, 10, bold=True,
                   anchor="w", wraplength=self.width-85, justify="left").pack(side="left")
        tk.Frame(body, bg="#363531", height=1).pack(fill="x", pady=6)
        if not s["steps"]:
            self.label(body, "Для этой зоны пока нет шагов" if s["name"] else "Проверь Client.txt в приложении",
                       size=9).pack(anchor="w")
        steps = s["steps"]
        if self.zone != s["zoneId"]:
            self.zone = s["zoneId"]
            self.page = 0
        if len(steps) > 3:
            steps = sorted(steps, key=lambda step: step["done"])
            pages = (len(steps)+2)//3
            self.page %= pages
            nav = tk.Frame(body, bg=BG)
            nav.pack(side="bottom", fill="x", pady=(5,0))
            self.label(nav, "‹ Назад", GOLD, 9, cmd=lambda: self.turn_page(self.page-1)).pack(side="left")
            self.label(nav, "Далее ›", GOLD, 9, cmd=lambda: self.turn_page(self.page+1)).pack(side="right")
            self.label(nav, f"{self.page+1} / {pages}", MUTED, 9).pack()
            steps = steps[self.page*3:self.page*3+3]
        for step in steps:
            callback = None if step["auto"] else lambda r=step: self.change("step", {"id":r["id"], "done":not r["done"]})
            row = tk.Frame(body, bg=BG)
            row.pack(fill="x", pady=1)
            done = step["done"]
            self.label(row, "✓" if done else "•", GREEN if done else GOLD, 10, cmd=callback, width=2).pack(side="left", anchor="n")
            if step["optional"]:
                opt = self.label(row, " ДОП ", SOFT, 8, bold=True, cmd=callback)
                opt.configure(bg="#34342e")
                opt.pack(side="right", anchor="n", pady=2)
            line = self.label(row, step["text"], MUTED if done else INK, 10, cmd=callback, justify="left",
                              wraplength=self.width-(112 if step["optional"] else 60), anchor="w")
            line.pack(fill="x", expand=True)
            if step["reward"] and not done:
                reward = self.label(body, "  "+step["reward"]+"  ", GREEN, 9, cmd=callback,
                                    anchor="w", justify="left", wraplength=self.width-64)
                reward.configure(bg="#233328")
                reward.pack(anchor="w", padx=20, pady=(0, 3))

    def refresh(self):
        s = self.tracker.snapshot()
        version = (s["version"], self.language.current if self.language else "ru")
        if self.drag or version == self.version:
            return
        self.version = version
        t = self.root
        t.title(self.translate("Build Atlas · Кампания"))
        if not s["overlay"]:
            t.withdraw()
            return
        self.draw(s)
        t.attributes("-alpha", s["opacity"]/100)
        t.update_idletasks()
        self.place(*(s["pos"] or [t.winfo_screenwidth()-self.width-30, 95]))
        window_style(t, s["clickthrough"])
        if t.state() == "withdrawn":
            t.deiconify()
            t.attributes("-topmost", True)
            t.update_idletasks()
            window_style(t, s["clickthrough"])

    def tick(self):
        try:
            self.refresh()
        finally:
            self.root.after(600, self.tick)

    def run(self):
        self.tick()
        self.root.mainloop()
