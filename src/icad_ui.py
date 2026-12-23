# -*- coding: utf-8 -*-
"""icad_ui – עזרי ממשק משותפים למורה, לתלמיד ולאדמין: הדבקה/העתקה בכל שפת מקלדת, וניקוי כתובת שהודבקה."""
import re, sys
import tkinter as tk

INPUT_CLASSES = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")
# Tk קושר Ctrl+V לאות הלטינית v. כשהמקלדת בעברית המקש שולח "ה" וההדבקה לא קורית.
# ב-Windows ה-keycode הוא המקש הפיזי, זהה בכל שפה; בשאר המערכות לפי שם האות העברית.
_WIN_KEYS = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}
_HEB_KEYS = {"hebrew_he": "<<Paste>>", "hebrew_bet": "<<Copy>>", "hebrew_samech": "<<Cut>>", "hebrew_samekh": "<<Cut>>", "hebrew_shin": "<<SelectAll>>"}

def edit_event(keysym, keycode, platform=sys.platform):
    """אירוע העריכה שצריך להפעיל ידנית, או None כש-Tk כבר מטפל במקש בעצמו (אות לטינית)."""
    ks = keysym or ""
    if ks.lower() in ("a", "c", "v", "x"):
        return None
    if platform == "win32":
        return _WIN_KEYS.get(keycode)
    return _HEB_KEYS.get(ks.lower())

def enable_clipboard(app):
    """מפעיל בכל שדות הטקסט: Ctrl+V/C/X/A גם במקלדת עברית, ותפריט לחצן ימני עם הדבקה."""
    def on_ctrl(e):
        if e.state & 0x20000 and sys.platform == "win32":      # Alt לחוץ (AltGr) – לא קיצור עריכה
            return None
        ev = edit_event(e.keysym, e.keycode)
        if not ev:
            return None
        e.widget.event_generate(ev)
        return "break"

    menu = tk.Menu(app, tearoff=0)
    def popup(e):
        w = e.widget
        try:
            w.focus_set()
            ro = str(w.cget("state")) in ("readonly", "disabled")
        except Exception:
            ro = False
        menu.delete(0, tk.END)
        for label, ev, edits in (("הדבק", "<<Paste>>", True), ("העתק", "<<Copy>>", False), ("גזור", "<<Cut>>", True), ("בחר הכל", "<<SelectAll>>", False)):
            menu.add_command(label=label, state="disabled" if (ro and edits) else "normal", command=lambda v=ev: w.event_generate(v))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()
        return "break"

    for cls in INPUT_CLASSES:
        app.bind_class(cls, "<Control-KeyPress>", on_ctrl, add="+")
        app.bind_class(cls, "<Button-3>", popup)

_HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\x00-\x1f\x7f]")

def clean_url(text, prefills=("https://", "http://", "https://forms.gle/")):
    """כתובת כפי שהודבקה → כתובת תקינה: בלי תווים נסתרים (WhatsApp), בלי ההתחלה שכבר הייתה בשדה, ועם https:// אם חסר."""
    u = _HIDDEN.sub("", text or "").replace("\u00a0", " ").strip().strip("<>\"'").strip()
    for p in sorted(prefills, key=len, reverse=True):          # הודבק אחרי ברירת המחדל: https://forms.gle/https://...
        rest = u[len(p):]
        if u.lower().startswith(p) and rest.lower().startswith(("http://", "https://")):
            u = rest
            break
    if u and not re.match(r"[a-z][a-z0-9+.-]*://", u, re.I):
        u = "https://" + u.lstrip("/")
    return u

def valid_url(u):
    """http/https עם שם אתר, בלי רווחים."""
    return bool(re.match(r"https?://[^\s/?#]+([/?#]\S*)?$", u or "", re.I))

def paste_into(entry):
    """מחליף את תוכן השדה בכתובת שבלוח. מחזיר False כשהלוח ריק."""
    try:
        t = clean_url(entry.clipboard_get())
    except tk.TclError:
        return False
    if not t:
        return False
    entry.delete(0, tk.END); entry.insert(0, t); entry.icursor(tk.END); entry.focus_set()
    return True
