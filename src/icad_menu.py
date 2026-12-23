# -*- coding: utf-8 -*-
"""icad_menu.py – אייקונים צבעוניים ותפריט נפתח מימין לשמאל.
התפריט הרגיל של Windows מצייר אייקונים בשחור-לבן ומיישר לשמאל, ולכן יש כאן תפריט משלנו עם אותן פעולות כמו tk.Menu."""
import os, re, sys
import tkinter as tk
from tkinter import font as tkfont
from icad_icons import ICONS

_KEYS = sorted(ICONS, key=len, reverse=True)
_cache = {}
ICON_GAP = 5
BG, FG, HOVER, OFF, LINE, EDGE = "#ffffff", "#0f172a", "#e0f2fe", "#94a3b8", "#cbd5e1", "#94a3b8"
TONES = {None: (BG, FG), "help": ("#fef3c7", "#92400e")}

def split_icon(text):
    """'🔒 נעל' -> ('🔒', 'נעל'). בלי אייקון מוכר בתחילת הכיתוב: (None, text)."""
    for k in _KEYS:
        if text.startswith(k): return k, text[len(k):].strip()
    return None, text

def rtl(text):
    """Windows מצייר כל כיתוב משמאל לימין, ואז '36 מסכים' יוצא 'מסכים 36'. סימני כיוון בלתי נראים מסביב מסדרים את זה."""
    return "\u200f" + text + "\u200f" if re.search("[\u0590-\u05ff]", text) else text

def icon(master, key, px):
    """תמונת האייקון בגובה px, עם רווח שקוף משמאל (הכיתוב נמצא משמאל לאייקון)."""
    key_ = (key, px)
    if key_ not in _cache:
        try:
            import base64, io
            from PIL import Image
            im = Image.open(io.BytesIO(base64.b64decode(ICONS[key]))).convert("RGBA")
            im = im.resize((round(im.width * px / im.height), px), Image.Resampling.LANCZOS)
            buf = io.BytesIO(); im.save(buf, "PNG")
            src = tk.PhotoImage(master=master, data=base64.b64encode(buf.getvalue()))
        except ImportError:
            src = tk.PhotoImage(master=master, data=ICONS[key]).subsample(max(1, round(48 / px)))
        out = tk.PhotoImage(master=master, width=src.width() + ICON_GAP, height=src.height())
        out.tk.call(out, "copy", src, "-to", ICON_GAP, 0)
        _cache[key_] = out
    return _cache[key_]

def icon_px(master, font):
    return max(14, round(tkfont.Font(root=master, font=font).metrics("linespace") * 0.95))

def _other_app_active():
    if sys.platform != "win32": return False
    import ctypes
    u, pid = ctypes.windll.user32, ctypes.c_ulong()
    h = u.GetForegroundWindow()
    if h: u.GetWindowThreadProcessId(ctypes.c_void_p(h), ctypes.byref(pid))
    return bool(h) and pid.value != os.getpid()

class IconLabel(tk.Label):
    """תווית שאייקון בתחילת הכיתוב שלה מצויר בצבע, גם כשהכיתוב מתחלף."""
    def __init__(self, master, text="", **kw):
        super().__init__(master, **kw)
        self._px = icon_px(self, self.cget("font"))
        self.config(text=text)
    def configure(self, cnf=None, **kw):
        if "text" in kw:
            key, text = split_icon(kw["text"]); kw["text"] = rtl(text)
            kw.update(image=icon(self, key, self._px) if key else "", compound=tk.RIGHT)
        return super().configure(cnf, **kw)
    config = configure

class PopMenu:
    """תת-קבוצה של tk.Menu: add/insert/delete/entryconfig/tk_popup, כולל תפריטי משנה."""
    def __init__(self, master, font=("Segoe UI", 10, "bold")):
        self.master, self.font = master, font
        self.items = []
        self.win = self.parent = self.sub = None
        self.rows, self.cur, self._job = {}, None, None

    # ----- בנייה -----
    def insert_command(self, index, label, command=None, state="normal", tone=None):
        self.items.insert(index, dict(label=label, command=command, state=state, tone=tone, menu=None))
    def insert_separator(self, index): self.items.insert(index, None)
    def add_command(self, **kw): self.insert_command(len(self.items), **kw)
    def add_separator(self): self.items.append(None)
    def add_cascade(self, label, menu):
        self.items.append(dict(label=label, command=None, state="normal", tone=None, menu=menu))
    def delete(self, first, last=None):
        self.items[first:(len(self.items) if last == tk.END else (first if last is None else last) + 1)] = []
    def entryconfig(self, label, **kw):
        next(i for i in self.items if i and i["label"] == label).update(kw)

    # ----- הצגה -----
    def tk_popup(self, x, y, min_x=None):
        """פותח כך שהפינה הימנית-עליונה ב-(x, y). אם אין מקום משמאל, הפינה השמאלית ב-min_x (ברירת מחדל: x)."""
        self.close()
        self._build(None)
        w = self.win.winfo_reqwidth()
        left = x - w
        limit = self.master.winfo_toplevel().winfo_rootx() if min_x is not None else self.win.winfo_vrootx()
        if left < limit: left = x if min_x is None else min_x
        self._place(left, y)
        self.win.bind("<ButtonPress>", self._press)
        self.win.bind("<Key>", self._key)
        try: self.win.wait_visibility(); self.win.grab_set()
        except tk.TclError: pass
        if self.win:
            self.win.focus_force()
            self.win.after(300, self._check_active)

    def _build(self, parent):
        self.parent, self.cur, self.rows, self._down = parent, None, {}, None
        self.win = w = tk.Toplevel(parent.win if parent else self.master, bg=EDGE)
        w.withdraw(); w.overrideredirect(True)
        try: w.attributes("-topmost", True)
        except tk.TclError: pass
        body = tk.Frame(w, bg=BG, pady=4); body.pack(padx=1, pady=1, fill=tk.BOTH, expand=True)
        px = icon_px(w, self.font)
        for n, it in enumerate(self.items):
            if it is None:
                tk.Frame(body, bg=LINE, height=1).pack(fill=tk.X, pady=4); continue
            bg, fg = TONES[it["tone"]]
            if it["state"] == "disabled": fg = OFF
            key, text = split_icon(it["label"])
            row = tk.Frame(body, bg=bg, padx=10, pady=3); row.pack(fill=tk.X)
            ic = tk.Label(row, bg=bg, bd=0, image=icon(w, key, px) if key else "", width=0 if key else 1)
            ic.pack(side=tk.RIGHT)
            tx = tk.Label(row, text=rtl(text), bg=bg, fg=fg, font=self.font, bd=0, anchor="e"); tx.pack(side=tk.RIGHT, padx=(0, 3))
            ar = tk.Label(row, text="◂" if it["menu"] else "", bg=bg, fg=fg, font=self.font, bd=0); ar.pack(side=tk.LEFT, padx=(0, 22))
            self.rows[n] = (row, ic, tx, ar)
            for el in self.rows[n]:
                el.bind("<Enter>", lambda e, i=n: self._enter(i))
                el.bind("<ButtonPress>", lambda e, i=n: setattr(self, "_down", i))
                el.bind("<ButtonRelease>", lambda e, i=n: self._choose(i) if self._down == i else None)      # לא השחרור של הלחיצה שפתחה את התפריט
        w.update_idletasks()

    def _place(self, x, y):
        w = self.win; ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
        x0, y0 = w.winfo_vrootx(), w.winfo_vrooty()
        x1 = x0 + max(w.winfo_vrootwidth(), w.winfo_screenwidth()); y1 = y0 + max(w.winfo_vrootheight(), w.winfo_screenheight())
        w.geometry(f"+{max(x0, min(x, x1 - ww))}+{max(y0, min(y, y1 - wh))}")
        w.deiconify(); w.lift()

    def _paint(self, n, on):
        if n not in self.rows: return
        bg = HOVER if on and self.items[n]["state"] != "disabled" else TONES[self.items[n]["tone"]][0]
        for el in self.rows[n]: el.config(bg=bg)

    def _select(self, n):
        self._paint(self.cur, False); self.cur = n; self._paint(n, True)

    def _enter(self, n):
        self._select(n)
        if self._job: self.win.after_cancel(self._job)
        # השהיה קצרה, כדי שמעבר באלכסון אל תפריט המשנה לא יסגור אותו
        self._job = self.win.after(180, self._sync_sub)

    def _sync_sub(self):
        self._job = None
        want = self.items[self.cur]["menu"] if self.cur is not None else None
        if want is self.sub: return
        if self.sub: self.sub._destroy(); self.sub = None
        if want:
            self.sub = want; want._build(self)
            row = self.rows[self.cur][0]
            x = self.win.winfo_rootx() - want.win.winfo_reqwidth() + 2
            if x < want.win.winfo_vrootx(): x = self.win.winfo_rootx() + self.win.winfo_width() - 2
            want._place(x, row.winfo_rooty() - 5)

    def _choose(self, n):
        it = self.items[n]
        if it["state"] == "disabled": return
        self._select(n)
        if it["menu"]: return self._sync_sub()
        self._root().close()
        if it["command"]: it["command"]()

    # ----- סגירה ומקלדת -----
    def _root(self): return self.parent._root() if self.parent else self
    def _deep(self): return self.sub._deep() if self.sub else self
    def _destroy(self):
        if self.sub: self.sub._destroy(); self.sub = None
        w, self.win, self._job, self.rows, self.cur = self.win, None, None, {}, None
        if w:
            try: w.destroy()
            except tk.TclError: pass
    def close(self): self._destroy()

    def _inside(self, x, y):
        w = self.win
        return bool(w) and (0 <= x - w.winfo_rootx() < w.winfo_width() and 0 <= y - w.winfo_rooty() < w.winfo_height()
                            or bool(self.sub) and self.sub._inside(x, y))

    def _press(self, e):
        if self._inside(e.x_root, e.y_root): return
        self.close()
        if e.num == 3:          # קליק ימני במקום אחר פותח שם את התפריט, כמו בתפריט רגיל
            self.master.update_idletasks()
            t = self.master.winfo_containing(e.x_root, e.y_root)
            if t: t.event_generate("<Button-3>", x=e.x_root - t.winfo_rootx(), y=e.y_root - t.winfo_rooty(), rootx=e.x_root, rooty=e.y_root)

    def _check_active(self):
        """סוגר את התפריט כשעברו לתוכנה אחרת (Alt+Tab וכדומה)."""
        if not self.win: return
        if _other_app_active(): self.close()
        else: self.win.after(300, self._check_active)

    def _key(self, e):
        m = self._deep(); live = [n for n, i in enumerate(m.items) if i and i["state"] != "disabled"]
        if e.keysym == "Escape": self.close()
        elif e.keysym in ("Up", "Down") and live:
            d = 1 if e.keysym == "Down" else -1
            m._select(live[(live.index(m.cur) + d) % len(live)] if m.cur in live else live[0 if d > 0 else -1])
        elif e.keysym in ("Return", "space", "Left") and m.cur is not None:
            if e.keysym != "Left" or m.items[m.cur]["menu"]: m._choose(m.cur)
        elif e.keysym == "Right" and m.parent:
            p = m.parent; m._destroy(); p.sub = None
        return "break"
