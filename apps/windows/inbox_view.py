"""Native rendering of the original Tomato PiMessage web inbox's warm paper design."""

from math import ceil, cos, pi, sin, sqrt
import tkinter as tk
from tkinter import font, ttk

from app_icon import ICON, icon_data
from notify_store import KINDS
from panel_view import one_line, rounded

PAGE, PAPER, INK, MUTED, LINE = "#f7f5ef", "#fffefb", "#302e29", "#68645c", "#e5ded3"
CLAY, BLUSH = "#a34e37", "#f3e4da"
SAGE, MINT = "#45624e", "#eaf0e6"
SAND, GOLD = "#78551b", "#f5ebd7"
MAST, TOOLBAR, DETAIL, HOVER = "#fbf9f4", "#fcfaf5", "#fcfaf6", "#f8eee4"
TONES = {"ready": (SAGE, MINT), "waiting": (SAND, GOLD), "failed": (CLAY, BLUSH)}
JUMP_LABEL = "桌面直达 ↗"


class PaperStyle:
    def __init__(self, root):
        self.scale = root.winfo_fpixels("1i") / 96
        self.px = lambda n: round(self.scale * n)
        self.sans = self.face(root, "Microsoft YaHei UI", 13)
        self.small = self.face(root, "Microsoft YaHei UI", 11)
        self.row_title = self.face(root, "Microsoft YaHei UI", 13, "bold")
        self.kicker = self.face(root, "Segoe UI", 10, "bold")
        self.subheading = self.face(root, "SimSun", 24, "bold")
        self.heading = self.face(root, "SimSun", 39, "bold")
        self.hero_pi = self.face(root, "Georgia", 40, "bold")
        self.brand = self.face(root, "Georgia", 20, "bold")
        self.number = self.face(root, "Georgia", 23, "bold")
        self.pi_glyph = self.face(root, "Georgia", 24)
        self.assets = []
        root.configure(bg=PAGE)
        style = ttk.Style(root)
        style.theme_use("clam")
        self.button_style(root, style, "Paper", PAPER, LINE, INK)
        self.button_style(root, style, "Filter", TOOLBAR, TOOLBAR, INK)
        self.button_style(root, style, "Chosen", BLUSH, BLUSH, CLAY)
        style.configure("Paper.Vertical.TScrollbar", background="#d8cbbd", troughcolor=TOOLBAR, bordercolor=TOOLBAR,
                        lightcolor="#d8cbbd", darkcolor="#d8cbbd", arrowsize=self.px(9))
        try:
            root.iconbitmap(default=str(ICON))
        except tk.TclError:
            mark = self.brand_mark(root)
            if mark is not None:
                root.iconphoto(True, mark)

    def brand_mark(self, root):
        try:
            data = icon_data(self.px(36))
            if data:
                mark = tk.PhotoImage(master=root, data=data, format="png")
                self.assets.append(mark)
                return mark
        except (tk.TclError, OSError):
            pass
        return None

    def face(self, root, family, size, weight="normal"):
        return font.Font(root=root, family=family, size=-self.px(size), weight=weight)

    def image(self, root, fill, border):
        n, r = self.px(22), self.px(6)
        img = tk.PhotoImage(master=root, width=n, height=n)
        for y in range(n):
            q = max(0, r - min(y, n-1-y))
            x = round(r - sqrt(r*r-q*q))
            img.put(border, to=(x, y, n-x, y+1))
            if 0 < y < n-1 and n-2*x > 2:
                img.put(fill, to=(x+1, y, n-x-1, y+1))
        self.assets.append(img)
        return img

    def button_style(self, root, style, name, bg, border, fg):
        normal = self.image(root, bg, border)
        hover = self.image(root, HOVER, "#d9cdbc")
        focus = self.image(root, bg, CLAY)
        element = f"{name}.border"
        style.element_create(element, "image", normal, ("disabled", normal), ("focus", focus), ("active", hover),
                             border=self.px(7), sticky="nsew")
        style.layout(f"{name}.TButton", [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        style.configure(f"{name}.TButton", font=self.small, foreground=fg, background=bg, anchor="center",
                        width=0, padding=(self.px(12), self.px(7)))
        style.map(f"{name}.TButton", foreground=[("disabled", "#827a6e")])

    def label(self, parent, text="", *, bg=PAGE, fg=INK, face=None, **kwargs):
        return tk.Label(parent, text=text, bg=bg, fg=fg, font=face or self.sans, padx=0, pady=0, **kwargs)

    @staticmethod
    def button(parent, text, command, style="Paper.TButton"):
        return ttk.Button(parent, text=text, command=command, style=style, width=0)


def surface(parent, bg, **kwargs):
    return tk.Frame(parent, bg=bg, **kwargs)


def paint_pill(canvas, text, x, y, face, colors, px):
    ink, fill = colors
    width, height = face.measure(text) + px(14), px(21)
    rounded(canvas, x, y-height/2, x+width, y+height/2, height/2, fill)
    canvas.create_text(x+width/2, y, text=text, font=face, fill=ink)
    return width


def art_bell(canvas, x, y, scale, color):
    def path(points, smooth=True):
        canvas.create_line(*(coord for a, b in points for coord in (x+a*scale, y+b*scale)),
                           fill=color, width=max(1, scale*1.55), smooth=smooth, capstyle="round", joinstyle="round", tags="hero")

    path([(-17, 10), (-17, 10), (-12, 5), (-12, -12), (0, -20), (12, -12), (12, 5), (17, 10), (17, 10)])
    path([(-17, 10), (17, 10)], False)
    path([(-4, 16), (-4, 16), (0, 20), (4, 16), (4, 16)])


def gradient(canvas, width, height, r):
    xs = sorted({width*i/48 for i in range(49)} | {i for i in range(r)} | {width-i for i in range(r)})
    for x1, x2 in zip(xs, xs[1:]):
        t = max(0, ((x1+x2)/(2*width) - .25) / .75)
        rgb = [round(a+(b-a)*t) for a, b in zip((252, 248, 240), (241, 227, 214))]
        color = "#%02x%02x%02x" % tuple(rgb)

        def inset(x):
            return r - sqrt(r*r - max(0, r-min(x, width-x))**2)

        y1, y2 = inset(x1), inset(x2)
        canvas.create_polygon(x1, y1, x2+.4, y2, x2+.4, height-y2, x1, height-y1, fill=color, tags="hero")
    edge = rounded(canvas, .75, .75, width-.75, height-.75, r, "", "#e9dbce")
    canvas.addtag_withtag("hero", edge)


class Hero(tk.Canvas):
    def __init__(self, parent, skin, toggle, test):
        super().__init__(parent, bg=PAGE, bd=0, highlightthickness=0, height=skin.px(174))
        self.skin, self.headline = skin, "正在检查有没有新消息…"
        self.alert = skin.button(self, "桌面通知", toggle)
        self.test = skin.button(self, "测试提醒", test)
        self.alert_place = self.create_window(0, 0, window=self.alert, anchor="nw")
        self.test_place = self.create_window(0, 0, window=self.test, anchor="nw")
        self.bind("<Configure>", lambda _: self.draw())

    def draw(self):
        self.delete("hero")
        w, h = self.winfo_width(), self.winfo_height()
        p = self.skin.px
        if w < p(100) or h < p(100):
            return
        gradient(self, w, h, p(15))
        # The original webpage's orbital lines and bell, drawn natively.
        s = min(w*.31, p(320)) / 330
        cx, cy = w-p(22)-150*s, h/2
        for a, b, angle in [(132, 53, -15), (122, 45, 17), (74, 57, -48)]:
            theta = angle*pi/180
            xy = []
            for n in range(97):
                u, v = a*cos(n*pi/48), b*sin(n*pi/48)
                xy.extend((cx+s*(u*cos(theta)-v*sin(theta)), cy+s*(u*sin(theta)+v*cos(theta))))
            self.create_line(*xy, fill="#d5aa95", tags="hero")
        for a, b, r in [(-107, -8, 4), (87, -52, 3), (55, 53, 3)]:
            x, y, d = cx+a*s, cy+b*s, r*s
            self.create_oval(x-d, y-d, x+d, y+d, fill="#bb755a", outline="", tags="hero")
        q = 35*s
        self.create_oval(cx-q, cy-q, cx+q, cy+q, fill="#f7ebe1", outline="#d7a38f", tags="hero")
        art_bell(self, cx, cy-2*s, s, CLAY)
        self.create_line(p(28), p(27), p(49), p(27), fill=CLAY, tags="hero")
        self.create_text(p(57), p(27), text="P I  N O T I F Y  /  L O C A L  I N B O X", fill=CLAY, font=self.skin.kicker,
                         anchor="w", tags="hero")
        x = p(28)
        self.create_text(x, p(66), text="Pi", fill=INK, font=self.skin.hero_pi, anchor="w", tags="hero")
        self.create_text(x+self.skin.hero_pi.measure("Pi")+p(9), p(67), text="消息中心", fill=INK, font=self.skin.heading,
                         anchor="w", tags="hero")
        if self.headline.startswith("你有 "):
            head, count, tail = self.headline.split(" ", 2)
            for value, color, face in [(head+" ", MUTED, self.skin.sans), (count, CLAY, self.skin.row_title),
                                       (" "+tail, MUTED, self.skin.sans)]:
                self.create_text(x, p(103), text=value, fill=color, font=face, anchor="w", tags="hero")
                x += face.measure(value)
            x = p(28)
        else:
            self.create_text(x, p(103), text=self.headline, fill=MUTED, font=self.skin.sans, anchor="w", tags="hero")
        self.coords(self.alert_place, x, p(124))
        self.coords(self.test_place, x+self.alert.winfo_reqwidth()+p(8), p(124))
        self.tag_raise(self.alert_place)
        self.tag_raise(self.test_place)

    def update_text(self, headline, alerts):
        if headline != self.headline or self.alert.cget("text") != alerts:
            self.headline = headline
            self.alert.configure(text=alerts)
            self.draw()


class Metric(tk.Canvas):
    def __init__(self, parent, skin, label, mark, colors):
        super().__init__(parent, bg=PAGE, bd=0, highlightthickness=0, height=skin.px(66), width=1)
        self.skin, self.label, self.mark, self.colors, self.value = skin, label, mark, colors, "—"
        self.bind("<Configure>", lambda _: self.draw())

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        p = self.skin.px
        if w < p(55):
            return
        ink, fill = self.colors
        rounded(self, 1, 1, w-2, h-2, p(11), PAPER, LINE)
        x, cy = p(12), h/2
        rounded(self, x, cy-p(17), x+p(34), cy+p(17), p(8), fill)
        a = x+p(17)
        if self.mark == "inbox":
            xy = [(a-p(8),cy+p(5)),(a-p(8),cy),(a-p(5),cy-p(6)),(a+p(5),cy-p(6)),
                  (a+p(8),cy),(a+p(8),cy+p(5)),(a-p(8),cy+p(5))]
            self.create_line(*xy, fill=ink, joinstyle="round")
            self.create_line(a-p(8),cy,a-p(3),cy,a-p(2),cy+p(2),a+p(2),cy+p(2),a+p(3),cy,a+p(8),cy,fill=ink)
        else:
            r = p(7)
            self.create_oval(a-r, cy-r, a+r, cy+r, outline=ink)
            if self.mark == "clock":
                self.create_line(a, cy-p(4), a, cy, a+p(3), cy+p(2), fill=ink)
            else:
                self.create_line(a, cy-p(4), a, cy+p(1), fill=ink)
                self.create_oval(a, cy+p(3), a+1, cy+p(3)+1, fill=ink, outline="")
        self.create_text(x+p(45), cy-p(10), text=self.label, font=self.skin.small, fill=MUTED, anchor="w")
        self.create_text(x+p(45), cy+p(10), text=self.value, font=self.skin.number,
                         fill=ink if self.mark == "inbox" else INK, anchor="w")

    def update_value(self, value):
        if self.value != value:
            self.value = str(value)
            self.draw()


class Feed(tk.Frame):
    """Virtualized two-line rows. Keep keyboard and wheel navigation native."""

    def __init__(self, parent, skin, select, jump):
        super().__init__(parent, bg=PAPER)
        self.skin, self.select, self.jump = skin, select, jump
        self.rows, self.selected, self.hot, self.active = [], None, None, None
        self.hot_jump = self.jump_seq = None
        self.message = ("正在同步", "请稍等，正在检查 Tomato PiMessage 收件箱。")
        self.canvas = tk.Canvas(self, bg=PAPER, bd=0, highlightthickness=0, width=1, height=1,
                                takefocus=True, yscrollincrement=1)
        self.bar = ttk.Scrollbar(self, style="Paper.Vertical.TScrollbar", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrolled)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns")
        self.bar.grid_remove()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.size = skin.px(68)
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", lambda _: self.set_hot(None, False))
        self.canvas.bind("<FocusIn>", lambda _: self.draw())
        self.canvas.bind("<FocusOut>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Up>", lambda _: self.move(-1))
        self.canvas.bind("<Down>", lambda _: self.move(1))
        self.canvas.bind("<Return>", self.enter)
        self.canvas.bind("<space>", self.enter)
        self.canvas.bind("<Control-Return>", self.enter_jump)

    def set_rows(self, rows, selected, message, reveal=False):
        old = self.active
        self.rows, self.selected, self.message = rows, selected, message
        if old not in {row["seq"] for row in rows}:
            self.active = selected if selected is not None else (rows[0]["seq"] if rows else None)
        self.resize()
        if reveal and selected is not None:
            self.reveal(selected)

    def resize(self, _=None):
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), len(self.rows)*self.size))
        if len(self.rows)*self.size > self.canvas.winfo_height():
            self.bar.grid()
        else:
            self.bar.grid_remove()
            self.canvas.yview_moveto(0)
        self.draw()

    def scrolled(self, first, last):
        self.bar.set(first, last)
        self.draw()

    def draw(self):
        c, p, skin = self.canvas, self.skin.px, self.skin
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w <= p(80) or h <= p(25):
            return
        if not self.rows:
            c.create_text(w/2, h/2-p(13), text=self.message[0], fill=INK, font=skin.subheading)
            c.create_text(w/2, h/2+p(17), text=self.message[1], fill=MUTED, font=skin.small, width=w-p(28))
            return
        start = max(0, int(c.canvasy(0)) // self.size)
        end = min(len(self.rows), start + h // self.size + 3)
        focused = c.focus_get() is c
        for i in range(start, end):
            row = self.rows[i]
            seq, y = row["seq"], self.size*i
            selected = seq == self.selected
            if selected or seq == self.hot:
                c.create_rectangle(0,y,w,y+self.size,fill=HOVER,outline="")
            if selected:
                c.create_rectangle(0,y,p(3),y+self.size,fill=CLAY,outline="")
            if focused and seq == self.active:
                c.create_rectangle(2,y+2,w-3,y+self.size-2,outline=CLAY,dash=(2, 2))
            if not row["read"]:
                c.create_oval(p(15),y+p(19),p(21),y+p(25),fill=CLAY,outline="")
            x, end_x = p(32), w-p(15)
            stamp = row["display_time"]
            c.create_text(end_x,y+p(21),text=stamp,fill=MUTED,font=skin.small,anchor="e")
            title = one_line(row["project"] or "未命名项目", skin.row_title, end_x-x-skin.small.measure(stamp)-p(11))
            c.create_text(x,y+p(21),text=title,fill=INK,font=skin.row_title,anchor="w")
            left, top, right, bottom = self.jump_box(w)
            hot = self.hot_jump == seq and self.jump_seq is None
            rounded(c,left,y+top,right,y+bottom,p(6),BLUSH if hot else PAPER,CLAY if hot else LINE)
            c.create_text((left+right)/2,y+(top+bottom)/2,text="定位中…" if seq == self.jump_seq else JUMP_LABEL,
                          fill=CLAY,font=skin.small)
            chip = paint_pill(c, KINDS[row["kind"]], x, y+p(45), skin.small, TONES.get(row["kind"], (MUTED, "#eeeae1")), p)
            body_x = x+chip+p(8)
            body = one_line(row["summary"] or "无正文摘要",skin.small,left-body_x-p(7))
            c.create_text(body_x,y+p(45),text=body,fill=MUTED,font=skin.small,anchor="w")
            c.create_line(0,y+self.size-1,w,y+self.size-1,fill=LINE)

    def jump_box(self, width):
        p = self.skin.px
        right = width-p(15)
        return right-self.skin.small.measure(JUMP_LABEL)-p(16), p(32), right, p(58)

    def is_jump(self, event):
        left, top, right, bottom = self.jump_box(self.canvas.winfo_width())
        y = int(self.canvas.canvasy(event.y)) % self.size
        return left <= event.x <= right and top <= y <= bottom

    def at(self, y):
        index = int(self.canvas.canvasy(y)) // self.size
        return self.rows[index]["seq"] if 0 <= index < len(self.rows) else None

    def click(self, event):
        seq = self.at(event.y)
        if seq is not None:
            self.active = seq
            self.canvas.focus_set()
            # The button is separate from opening/marking the message as read.
            (self.jump if self.is_jump(event) else self.select)(seq)
        return "break"

    def hover(self, event):
        self.set_hot(self.at(event.y), self.is_jump(event))

    def set_hot(self, seq, over_jump):
        button = seq if over_jump else None
        if self.hot != seq or self.hot_jump != button:
            self.hot, self.hot_jump = seq, button
            self.canvas.configure(cursor="hand2" if seq is not None else "")
            self.draw()

    def wheel(self, event):
        if event.delta and self.bar.winfo_ismapped():
            self.canvas.yview_scroll(int(-event.delta/abs(event.delta))*self.skin.px(57)*max(1,abs(event.delta)//120),"units")
        return "break"

    def reveal(self, seq):
        for i, row in enumerate(self.rows):
            if row["seq"] == seq:
                h, y = self.canvas.winfo_height(), self.canvas.canvasy(0)
                if i*self.size < y or (i+1)*self.size > y+h:
                    target = max(0, min(i*self.size,(i+1)*self.size-h))
                    self.canvas.yview_moveto(target/(len(self.rows)*self.size))
                break

    def move(self, delta):
        if self.rows:
            keys = [row["seq"] for row in self.rows]
            i = keys.index(self.active) if self.active in keys else 0
            self.active = keys[max(0,min(len(keys)-1,i+delta))]
            self.reveal(self.active)
            self.draw()
        return "break"

    def enter(self, _):
        if self.active is not None:
            self.select(self.active)
        return "break"

    def enter_jump(self, _):
        if self.active is not None:
            self.jump(self.active)
        return "break"


class InboxView:
    def __init__(self, root, controller):
        self.root = root
        self.skin = skin = PaperStyle(root)
        p = skin.px
        self.narrow = False
        self.has_detail = False
        root.title("Tomato PiMessage · 消息")
        root.minsize(p(520), p(535))
        width = max(p(520), min(p(1050), root.winfo_screenwidth()-p(44)))
        height = max(p(535), min(p(790), root.winfo_screenheight()-p(72)))
        root.geometry(f"{width}x{height}")

        mast = surface(root, MAST)
        mast.pack(fill="x")
        inside = surface(mast, MAST)
        inside.pack(fill="x", padx=p(24), pady=p(10))
        icon = tk.Canvas(inside, width=p(36), height=p(36), bd=0, highlightthickness=0, bg=MAST)
        icon.pack(side="left", padx=(0,p(10)))
        mark = skin.brand_mark(root)
        if mark is not None:
            icon.create_image(p(18), p(18), image=mark)
        else:
            rounded(icon,0,0,p(36),p(36),p(9),CLAY)
            icon.create_text(p(18),p(17),text="π",font=skin.pi_glyph,fill=PAPER)
        brand = surface(inside, MAST)
        brand.pack(side="left")
        skin.label(brand,"Tomato PiMessage",bg=MAST,face=skin.brand).pack(anchor="w")
        skin.label(brand,"本地工作台",bg=MAST,fg=MUTED,face=skin.small).pack(anchor="w")
        skin.button(inside,"刷新列表",lambda: controller.refresh(force=True)).pack(side="right")
        self.connection = tk.Canvas(inside,width=p(88),height=p(27),bd=0,highlightthickness=0,bg=MAST)
        self.connection.pack(side="right",padx=p(10))
        surface(root,LINE,height=1).pack(fill="x")

        body = surface(root,PAGE)
        body.pack(fill="both",expand=True,padx=p(24),pady=(p(17),p(11)))
        self.hero = Hero(body,skin,controller.toggle_alerts,controller.test)
        self.hero.pack(fill="x")
        nums = surface(body,PAGE)
        nums.pack(fill="x",pady=(p(12),p(17)))
        self.metrics = [Metric(nums,skin,*args) for args in [("未读消息","inbox",(CLAY,BLUSH)),
                       ("等你操作","wait",(SAND,GOLD)),("最新消息","clock",(SAGE,MINT))]]
        for i, metric in enumerate(self.metrics):
            nums.columnconfigure(i,weight=1,uniform="metrics")
            metric.grid(row=0,column=i,sticky="ew",padx=(0,p(9) if i<2 else 0))

        footer = surface(body,PAGE)
        footer.pack(side="bottom",fill="x",pady=(p(9),0))
        skin.label(footer,"●  仅本机访问 · 已读状态仅存于本机收件箱",fg=SAGE,face=skin.small).pack(side="left")
        skin.label(footer,"通知来源：Tomato PiMessage",fg=MUTED,face=skin.small).pack(side="right")
        panel = surface(body,PAPER,highlightthickness=1,highlightbackground=LINE,highlightcolor=LINE)
        panel.pack(fill="both",expand=True)
        heading = surface(panel,PAPER)
        heading.pack(fill="x",padx=p(17),pady=(p(11),p(9)))
        block = surface(heading,PAPER)
        block.pack(side="left")
        skin.label(block,"收件箱",bg=PAPER,face=skin.subheading).pack(anchor="w")
        self.total = skin.label(block,"查看 Tomato PiMessage 通知摘要",bg=PAPER,fg=MUTED,face=skin.small)
        self.total.pack(anchor="w",pady=(p(3),0))
        self.read = skin.button(heading,"全部标为已读",controller.mark_all)
        self.read.pack(side="right")
        self.notice = skin.label(panel,"",bg=HOVER,fg=CLAY,face=skin.small,anchor="w",justify="left")
        panel.bind("<Configure>",lambda e: self.notice.configure(wraplength=max(p(80),e.width-p(52))))
        self.toolbar = toolbar = surface(panel,TOOLBAR)
        surface(toolbar,LINE,height=1).pack(side="top",fill="x")
        surface(toolbar,LINE,height=1).pack(side="bottom",fill="x")
        toolbar.pack(fill="x")
        filters = surface(toolbar,TOOLBAR)
        filters.pack(side="left",padx=p(13),pady=p(5))
        self.filters = {}
        for key, name in [("all","全部"),("unread","未读"),("waiting","待处理")]:
            btn = skin.button(filters,name,lambda k=key: controller.set_filter(k), "Filter.TButton")
            btn.pack(side="left",padx=(0,p(2)))
            self.filters[key] = btn
        search_box = surface(toolbar,PAPER,width=p(244),height=p(31),highlightthickness=1,highlightbackground=LINE,highlightcolor=LINE)
        search_box.pack(side="right",padx=(p(12),p(14)),pady=p(5))
        search_box.pack_propagate(False)
        glyph = tk.Canvas(search_box,bg=PAPER,bd=0,highlightthickness=0,width=p(24),height=p(23))
        glyph.pack(side="left")
        glyph.create_oval(p(8),p(6),p(16),p(14),outline=MUTED)
        glyph.create_line(p(15),p(13),p(19),p(17),fill=MUTED)
        self.search = tk.StringVar(master=root,value="搜索项目、消息…")
        self.placeholder = True
        self.entry = tk.Entry(search_box,textvariable=self.search,bg=PAPER,fg=MUTED,insertbackground=INK,font=skin.small,
                              relief="flat",bd=0,highlightthickness=0,width=4)
        self.entry.pack(side="left",fill="x",expand=True,padx=(p(2),p(6)),ipady=p(3))
        self.search.trace_add("write",lambda *_: controller.search(self.search.get() if not self.placeholder else ""))
        self.entry.bind("<FocusIn>",self.focus_search)
        self.entry.bind("<FocusOut>",self.blur_search)
        root.bind("<Control-f>",lambda _: self.entry.focus_set())

        self.split = surface(panel,PAPER)
        self.split.pack(fill="both",expand=True)
        self.split.columnconfigure(0,weight=1,uniform="columns")
        self.split.columnconfigure(1,weight=1,uniform="columns")
        self.split.rowconfigure(0,weight=1)
        self.feed_col = surface(self.split,PAPER)
        self.more = skin.button(self.feed_col,"加载更多",controller.load_more)
        self.feed = Feed(self.feed_col,skin,controller.choose,controller.jump)
        self.feed.pack(fill="both",expand=True)
        self.detail_col = surface(self.split,DETAIL,highlightthickness=1,highlightbackground=LINE,highlightcolor=LINE)
        self.empty = surface(self.detail_col,DETAIL)
        self.empty.place(relx=.5,rely=.5,anchor="center")
        art = tk.Canvas(self.empty,width=p(59),height=p(59),bd=0,highlightthickness=0,bg=DETAIL)
        art.pack(pady=(0,p(8)))
        rounded(art,1,1,p(58),p(58),p(13),"#f7eee4","#eadbcd")
        rounded(art,p(13),p(19),p(46),p(40),p(5),"",CLAY)
        art.create_line(p(14),p(23),p(29),p(32),p(45),p(23),fill=CLAY)
        skin.label(self.empty,"选择一条消息",bg=DETAIL,face=skin.subheading).pack()
        skin.label(self.empty,"在这里阅读摘要和时间。",bg=DETAIL,fg=MUTED,face=skin.small).pack(pady=(p(4),0))
        self.detail = surface(self.detail_col,DETAIL)
        self.back = skin.button(self.detail,"← 返回消息列表",controller.back)
        self.kicker = skin.label(self.detail,"M E S S A G E  /  消 息 详 情",bg=DETAIL,fg=CLAY,face=skin.kicker)
        self.kicker.pack(anchor="w")
        self.project = skin.label(self.detail,"",bg=DETAIL,face=skin.subheading,justify="left",anchor="w")
        self.project.pack(fill="x",pady=(p(5),p(7)))
        self.detail_actions = surface(self.detail,DETAIL)
        self.detail_actions.pack(fill="x")
        self.kind = skin.label(self.detail_actions,"",bg=MINT,fg=SAGE,face=skin.small)
        self.kind.pack(side="left",ipadx=p(8),ipady=p(3))
        self.detail_jump = skin.button(self.detail_actions,JUMP_LABEL,lambda: controller.jump(self.detail_seq))
        self.detail_jump.pack(side="right")
        self.detail_seq = None
        self.when_group = when = surface(self.detail,DETAIL)
        surface(when,LINE,height=1).pack(fill="x",pady=(0,p(6)))
        skin.label(when,"收到时间",bg=DETAIL,fg=MUTED,face=skin.small).pack(side="left")
        self.when = skin.label(when,"",bg=DETAIL,face=skin.small)
        self.when.pack(side="left",padx=p(15))
        self.summary = tk.Text(self.detail,bg=DETAIL,fg=INK,font=skin.sans,relief="flat",bd=0,highlightthickness=0,
                               width=1,height=1,padx=0,pady=0,wrap="word",spacing2=p(3),spacing3=p(5),state="disabled")
        self.summary.pack(fill="x",pady=(p(12),p(8)))
        when.pack(fill="x",pady=(p(3),0))
        self.detail_data = ""
        self.detail.bind("<Configure>", self.fit_detail)
        root.bind("<Configure>",self.resize,add="+")
        self.layout()

    def fit_detail(self, _=None):
        width = self.detail.winfo_width()
        if width < self.skin.px(90):
            return
        self.project.configure(wraplength=width)
        p = self.skin.px
        local = self.detail.winfo_height() - sum(w.winfo_reqheight() for w in
                    [self.kicker, self.project, self.detail_actions, self.when_group]) - p(50 if not self.narrow else 92)
        line_height = self.skin.sans.metrics("linespace") + p(4)
        estimated = sum(max(1, ceil(self.skin.sans.measure(line) / max(1, width-p(10))))
                        for line in self.detail_data.split("\n"))
        self.summary.configure(height=min(max(1, local // line_height), estimated))

    def focus_search(self, _):
        self.entry.configure(fg=INK)
        self.entry.master.configure(highlightbackground=CLAY)
        if self.placeholder:
            self.placeholder = False
            self.search.set("")

    def blur_search(self, _):
        self.entry.master.configure(highlightbackground=LINE)
        if not self.search.get().strip():
            self.placeholder = True
            self.entry.configure(fg=MUTED)
            self.search.set("搜索项目、消息…")

    def resize(self, event):
        if event.widget is self.root:
            narrow = event.width < self.skin.px(705)
            if narrow != self.narrow:
                self.narrow = narrow
                self.layout()

    def layout(self):
        self.back.pack_forget()
        self.feed_col.grid_remove()
        self.detail_col.grid_remove()
        self.split.columnconfigure(1,weight=0 if self.narrow else 1,uniform="" if self.narrow else "columns")
        if self.narrow and self.has_detail:
            self.detail_col.grid(row=0,column=0,sticky="nsew")
            self.back.pack(before=self.kicker,anchor="w",pady=(0,self.skin.px(8)))
        else:
            self.feed_col.grid(row=0,column=0,sticky="nsew")
            if not self.narrow:
                self.detail_col.grid(row=0,column=1,sticky="nsew")

    def overview(self, available, unread, waiting, stamp, total, error, alerts):
        if error:
            status, fg, bg = "●  同步异常", CLAY, BLUSH
        elif available:
            status, fg, bg = "●  已连接", SAGE, MINT
        else:
            status, fg, bg = "●  正在检查", SAND, GOLD
        self.connection.delete("all")
        pill_width = paint_pill(self.connection, status, self.skin.px(1), self.skin.px(13), self.skin.small, (fg, bg), self.skin.px)
        self.connection.configure(width=pill_width+self.skin.px(2))
        headline = (f"你有 {unread} 条未读消息。" if unread else "没有未读消息。") if available else "正在检查有没有新消息…"
        self.hero.update_text(headline,"关闭桌面通知" if alerts else "开启桌面通知")
        for metric,value in zip(self.metrics,(unread if available else "—",waiting if available else "—",stamp)):
            metric.update_value(value)
        self.total.configure(text=f"{total} 条通知 · 最新在前" if available else "查看 Tomato PiMessage 通知摘要")
        self.read.state(["!disabled" if unread else "disabled"])

    def feedback(self, text):
        self.notice.configure(text=text)
        if text:
            self.notice.pack(before=self.toolbar,fill="x",padx=self.skin.px(14),pady=(0,self.skin.px(7)),ipadx=self.skin.px(8),ipady=self.skin.px(5))
        else:
            self.notice.pack_forget()

    def render_rows(self, rows, selected, filter_name, empty, more, reveal):
        for key,button in self.filters.items():
            button.configure(style="Chosen.TButton" if key==filter_name else "Filter.TButton")
        if more:
            self.more.pack(before=self.feed,side="bottom",pady=self.skin.px(5))
        else:
            self.more.pack_forget()
        self.feed.set_rows(rows,selected,empty,reveal)

    def set_jump(self, seq):
        if self.feed.jump_seq != seq:
            self.feed.jump_seq = seq
            self.feed.draw()
        self.detail_jump.state(["disabled" if seq is not None else "!disabled"])
        self.detail_jump.configure(text="定位中…" if seq is not None and seq == self.detail_seq else JUMP_LABEL)

    def render_detail(self, row):
        before = self.has_detail
        self.has_detail = row is not None
        self.detail_seq = row["seq"] if row is not None else None
        if row is None:
            self.detail.pack_forget()
            self.empty.place(relx=.5,rely=.5,anchor="center")
        else:
            self.empty.place_forget()
            self.detail.pack(fill="both",expand=True,padx=self.skin.px(19),pady=self.skin.px(16))
            self.project.configure(text=row["project"] or "未命名项目")
            fg,bg = TONES.get(row["kind"],(MUTED,"#eeeae1"))
            self.kind.configure(text=KINDS[row["kind"]],fg=fg,bg=bg)
            self.when.configure(text=row["full_time"])
            text = row["summary"] or "这条消息没有正文摘要。"
            if text != self.detail_data:
                self.detail_data = text
                self.summary.configure(state="normal")
                self.summary.delete("1.0","end")
                self.summary.insert("1.0",text)
                self.summary.configure(state="disabled")
            self.fit_detail()
        if before != self.has_detail:
            self.layout()
