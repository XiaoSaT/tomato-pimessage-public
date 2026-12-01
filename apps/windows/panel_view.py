"""Presentation widgets for the native switcher (no extra packages)."""

import ctypes as c
from ctypes import wintypes as win
from dataclasses import dataclass
import sys
import tkinter as tk
from tkinter import font, ttk
from typing import Hashable


@dataclass(frozen=True)
class Colors:
    page: str
    card: str
    text: str
    muted: str
    line: str
    accent: str
    tint: str
    hover: str
    active: str
    active_line: str
    good: str
    warning: str
    error: str


LIGHT = Colors("#F4F6FA", "#FFFFFF", "#19263B", "#53637B", "#DAE1EB", "#344FB6",
               "#E8EEFF", "#F8FAFF", "#EDF2FF", "#9FB1E9", "#237456", "#8F5500", "#AE343A")
DARK = Colors("#171C27", "#222A38", "#EEF2FC", "#ABB8CF", "#364153", "#B4C5FF",
              "#303E61", "#2A354A", "#273551", "#5A70AA", "#7BCBA9", "#FFCD80", "#FFA9B0")


def system_dark():
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return not bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])
    except OSError:
        return False


def enable_dpi_awareness():
    if sys.platform == "win32":
        try:
            aware = c.windll.user32.SetProcessDpiAwarenessContext
            aware.argtypes, aware.restype = [c.c_void_p], win.BOOL
            aware(c.c_void_p(-2))  # SYSTEM_AWARE, before creating any Tk windows
        except (AttributeError, OSError):
            pass


def dark_caption(root):
    if sys.platform != "win32":
        return
    try:
        ancestor = c.windll.user32.GetAncestor
        ancestor.argtypes, ancestor.restype = [win.HWND, win.UINT], win.HWND
        hwnd = ancestor(root.winfo_id(), 2)  # GA_ROOT: Tk's outer frame
        set_attribute = c.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [win.HWND, win.DWORD, c.c_void_p, win.DWORD]
        value = win.BOOL(True)
        set_attribute(hwnd, 20, c.byref(value), c.sizeof(value))  # DWMWA_USE_IMMERSIVE_DARK_MODE
    except (AttributeError, OSError):
        pass


class Skin:
    def __init__(self, root, dark=None):
        self.dark = system_dark() if dark is None else dark
        self.colors = p = DARK if self.dark else LIGHT
        self.scale = root.winfo_fpixels("1i") / 96
        self.title = self.make_font(root, 24, "bold")
        self.section = self.make_font(root, 14, "bold")
        self.card_title = self.make_font(root, 14, "bold")
        self.regular = self.make_font(root, 13)
        self.small = self.make_font(root, 12)
        self.key = self.make_font(root, 13, "bold", "Segoe UI")
        self.pi = self.make_font(root, 21, "bold", "Segoe UI")
        root.configure(bg=p.page)
        if self.dark:
            root.bind("<Map>", lambda event: dark_caption(root) if event.widget is root else None, add="+")
        self.icon = self.build_icon(root)
        root.iconphoto(True, self.icon)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Switcher.TButton", font=self.regular, background=p.card, foreground=p.text, bordercolor=p.line,
                        lightcolor=p.card, darkcolor=p.card, focuscolor=p.accent, padding=(self.px(15), self.px(7)), anchor="center")
        style.map("Switcher.TButton", background=[("disabled", p.page), ("pressed", p.tint), ("active", p.hover)],
                  foreground=[("disabled", p.muted)], bordercolor=[("focus", p.accent), ("active", p.active_line)])
        style.configure("Switcher.Vertical.TScrollbar", background=p.active_line, troughcolor=p.page, bordercolor=p.page,
                        lightcolor=p.active_line, darkcolor=p.active_line, arrowsize=self.px(9))

    def px(self, value):
        return round(value * self.scale)

    def make_font(self, root, size, weight="normal", family="Microsoft YaHei UI"):
        return font.Font(root=root, family=family, size=-max(1, self.px(size)), weight=weight)

    def build_icon(self, root):
        icon = tk.PhotoImage(master=root, width=32, height=32)
        offsets = (4, 2, 1, 1, *([0] * 12))
        for y in range(32):
            # Small rounded square on a transparent backing.
            offset = offsets[min(y, 31 - y)]
            icon.put("#364FB4", to=(offset, y, 32 - offset, y + 1))
        for x1, y1, x2, y2 in [(12, 7, 25, 9), (23, 7, 25, 20), (8, 11, 21, 24)]:
            icon.put("#FFFFFF", to=(x1, y1, x2, y2))
        icon.put("#364FB4", to=(10, 13, 19, 22))
        return icon


def rounded(canvas, x1, y1, x2, y2, radius, fill, outline=""):
    r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    return canvas.create_polygon(x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1, x2, y1, x2, y1+r,
                                 x2, y1+r, x2, y2-r, x2, y2-r, x2, y2, x2-r, y2, x2-r, y2,
                                 x1+r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y2-r, x1, y1+r, x1, y1+r,
                                 x1, y1, smooth=True, splinesteps=12, fill=fill, outline=outline)


def title_icon(parent, skin):
    px, p = skin.px, skin.colors
    area = tk.Canvas(parent, height=px(46), width=px(46), bd=0, highlightthickness=0, bg=p.page)
    rounded(area, 0, 0, px(46), px(46), px(12), p.tint)
    rounded(area, px(19), px(12), px(34), px(26), px(3), p.tint, p.accent)
    rounded(area, px(12), px(19), px(28), px(34), px(3), p.card, p.accent)
    area.create_line(px(14), px(23), px(26), px(23), fill=p.accent)
    return area


def one_line(text, face, width):
    text = " ".join(text.split())
    if face.measure(text) <= width:
        return text
    if face.measure("…") > width:
        return ""
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if face.measure(text[:mid] + "…") <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + "…"


class ScrollBody(tk.Frame):
    def __init__(self, parent, skin):
        super().__init__(parent, bg=skin.colors.page)
        self.wheel_distance = skin.px(40)
        self.canvas = tk.Canvas(self, bg=skin.colors.page, bd=0, highlightthickness=0, yscrollincrement=1)
        self.bar = ttk.Scrollbar(self, style="Switcher.Vertical.TScrollbar", orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns", padx=(skin.px(7), 0))
        self.bar.grid_remove()
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.content = tk.Frame(self.canvas, bg=skin.colors.page)
        self.item = self.canvas.create_window(0, 0, window=self.content, anchor="nw")
        self.canvas.bind("<Configure>", self.resize)
        self.content.bind("<Configure>", self.scrollregion)
        parent.winfo_toplevel().bind("<MouseWheel>", self.mousewheel, add="+")

    def resize(self, event):
        self.canvas.itemconfigure(self.item, width=event.width)
        self.scrollregion()

    def scrollregion(self, _=None):
        width, height = self.content.winfo_width(), self.content.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, width, height))
        if height > self.canvas.winfo_height() + 1:
            self.bar.grid()
        else:
            self.bar.grid_remove()
            self.canvas.yview_moveto(0)

    def mousewheel(self, event):
        if str(event.widget).startswith(str(self) + ".") and self.bar.winfo_ismapped() and event.delta:
            steps = max(1, abs(event.delta) // 120)
            self.canvas.yview_scroll(self.wheel_distance * steps * (-1 if event.delta > 0 else 1), "units")
            return "break"

    def reveal(self, child):
        if not child.winfo_exists() or child.focus_get() is not child or not self.bar.winfo_ismapped():
            return
        top = child.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + child.winfo_height()
        first = self.canvas.canvasy(0)
        visible = self.canvas.winfo_height()
        if top < first or bottom > first + visible:
            self.canvas.yview_moveto(max(0, min(top, bottom - visible)) / self.content.winfo_height())


@dataclass(frozen=True)
class Card:
    key: Hashable
    title: str
    mark: str
    detail: str = ""
    current: bool = False


class ActionCard(tk.Canvas):
    def __init__(self, parent, skin, data, action, reveal, move, menu):
        super().__init__(parent, bg=skin.colors.page, height=skin.px(62 if data.detail else 50), bd=0,
                         highlightthickness=0, takefocus=True, cursor="hand2")
        self.skin, self.data = skin, data
        self.action, self.menu = action, menu
        self.hover, self.focused = False, False
        self.bind("<Configure>", lambda _: self.draw())
        self.bind("<Enter>", lambda _: self.highlight("hover", True))
        self.bind("<Leave>", lambda _: self.highlight("hover", False))
        self.bind("<FocusIn>", lambda _: (self.highlight("focused", True), self.after_idle(reveal, self)))
        self.bind("<FocusOut>", lambda _: self.highlight("focused", False))
        self.bind("<Button-1>", lambda _: self.focus_set())
        self.bind("<ButtonRelease-1>", self.click)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self.bind("<Up>", lambda _: move(self.data.key, -1))
        self.bind("<Down>", lambda _: move(self.data.key, 1))
        if menu:
            self.bind("<Button-3>", self.context)
            self.bind("<Shift-F10>", self.context)
            self.bind("<Menu>", self.context)

    def update_data(self, data):
        if data != self.data:
            self.data = data
            self.draw()

    def highlight(self, field, value):
        if getattr(self, field) != value:
            setattr(self, field, value)
            self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        px, p = self.skin.px, self.skin.colors
        if w <= px(100) or h <= px(25):
            return
        selected = self.data.current
        fill = p.active if selected else (p.hover if self.hover or self.focused else p.card)
        line = p.accent if self.focused else p.active_line if selected or self.hover else p.line
        rounded(self, 1, 1, w-2, h-2, px(9), fill, line)
        cy = h // 2
        symbol_fill = p.tint if self.data.detail or selected else p.page
        rounded(self, px(12), cy-px(16), px(44), cy+px(16), px(8), symbol_fill)
        mark_font = self.skin.pi if self.data.detail else self.skin.key
        self.create_text(px(28), cy, text=self.data.mark, fill=p.accent if self.data.detail or selected else p.muted, font=mark_font)
        right = w - px(18)
        self.create_line(right-px(4), cy-px(4), right, cy, right-px(4), cy+px(4), width=max(1, px(1.4)),
                         fill=p.accent if self.hover or self.focused or selected else p.muted, capstyle="round", joinstyle="round")
        end_text = right-px(13)
        if selected:
            label = "当前桌面" if not self.data.detail else "此桌面"
            badge = self.skin.small.measure(label) + px(16)
            rounded(self, end_text-badge, cy-px(11), end_text, cy+px(11), px(11), p.tint)
            self.create_text(end_text-badge/2, cy, text=label, fill=p.accent, font=self.skin.small)
            end_text -= badge+px(8)
        start_text = px(56)
        title_y = cy-px(9) if self.data.detail else cy
        title = one_line(self.data.title, self.skin.card_title, end_text-start_text)
        self.create_text(start_text, title_y, text=title, fill=p.text, font=self.skin.card_title, anchor="w")
        if self.data.detail:
            detail = one_line(self.data.detail, self.skin.small, end_text-start_text)
            self.create_text(start_text, cy+px(10), text=detail, fill=p.muted, font=self.skin.small, anchor="w")

    def click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            return self.invoke()

    def invoke(self, _=None):
        self.action(self.data.key)
        return "break"

    def context(self, event):
        self.focus_set()
        if event.type == tk.EventType.ButtonPress:
            x, y = event.x_root, event.y_root
        else:
            x = self.winfo_rootx() + self.skin.px(24)
            y = self.winfo_rooty() + self.winfo_height()
        self.menu(self.data.key, x, y)
        return "break"


class CardList(tk.Frame):
    def __init__(self, parent, skin, heading, action, reveal, menu=None):
        self.skin, self.action, self.reveal, self.menu = skin, action, reveal, menu
        self.cards = {}
        p, px = skin.colors, skin.px
        super().__init__(parent, bg=p.page)
        head = tk.Frame(self, bg=p.page)
        head.pack(fill="x", pady=(0, px(8)))
        tk.Label(head, text=heading, font=skin.section, fg=p.text, bg=p.page, padx=0).pack(side="left")
        self.count = tk.Label(head, font=skin.small, fg=p.muted, bg=p.page, padx=0, pady=0)
        self.count.pack(side="right")
        self.rows = tk.Frame(self, bg=p.page)
        self.rows.pack(fill="x")
        self.rows.columnconfigure(0, weight=1)
        self.empty = tk.Label(self.rows, bg=p.card, fg=p.muted, font=skin.regular, anchor="w", justify="left",
                              padx=px(13), pady=px(12), highlightthickness=1,
                              highlightbackground=p.line, highlightcolor=p.line)
        self.rows.bind("<Configure>", lambda e: self.empty.configure(wraplength=max(px(100), e.width-px(28))))

    def replace(self, entries, empty_text):
        px = self.skin.px
        self.count.configure(text=f"{len(entries)} 个" if entries else "")
        old = self.cards
        self.cards = {}
        for item in entries:
            row = old.pop(item.key, None)
            if row is None:
                row = ActionCard(self.rows, self.skin, item, self.action, self.reveal, self.move, self.menu)
            else:
                row.update_data(item)
            row.grid(row=len(self.cards), column=0, sticky="ew", pady=(0, px(6)))
            self.cards[item.key] = row
        for row in old.values():
            row.destroy()
        if entries:
            self.empty.grid_remove()
        else:
            self.empty.configure(text=empty_text)
            self.empty.grid(row=0, column=0, sticky="ew", pady=(0, px(6)))

    def move(self, key, amount):
        keys = tuple(self.cards)
        i = keys.index(key) + amount
        if 0 <= i < len(keys):
            self.cards[keys[i]].focus_set()
        return "break"

    def focus_first(self):
        if self.cards:
            next(iter(self.cards.values())).focus_set()
