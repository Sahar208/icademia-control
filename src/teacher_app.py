# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, font as tkfont
import socket, json, threading, time, os, sys, queue, subprocess, base64, io, datetime, ssl, urllib.request, re, ipaddress, errno
import concurrent.futures, webbrowser
import random
from concurrent.futures import ThreadPoolExecutor
import icad_core as core
import icad_net as net
import icad_lane
import icad_ui as ui
from icad_menu import PopMenu, IconLabel, split_icon, icon, icon_px, rtl

def _cfg(v, d):
    return d if str(v).startswith("__ICAD_") else v

# ---- מוחלפים אוטומטית ע"י prep.py בזמן הבנייה ----
APP_VERSION = _cfg("__ICAD_VERSION__", "28.0")
PUBKEY = _cfg("__ICAD_PUBKEY__", "")
UPDATE_URL = _cfg("__ICAD_UPDATE_URL__", "")
TRIAL_EXPIRY = _cfg("__ICAD_TRIAL_EXPIRY__", "2027-06-30")
TRIAL_SEATS = int(_cfg("__ICAD_TRIAL_SEATS__", "40"))
DEFAULT_TEACHER_VER = APP_VERSION
NO_WIN = 0x08000000
try:
    from PIL import ImageGrab, Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False

NESHER_SCHOOLS = list(core.KNOWN_SCHOOLS)      # רשימה מובנית; נבחר ברשימה = הסמל מתמלא לבד. אפשר להוסיף עוד (ראה "➕"). בלי בחירה – אין סמל

# ---------- פלטת צבעים אחידה ----------
C = dict(bg="#eef2f7", panel="#ffffff", line="#dbe3ee", ink="#0f172a", mute="#64748b",
         brand="#0369a1", dark="#0b1220", dark2="#1e293b", ok="#059669", warn="#f59e0b", bad="#dc2626",
         wifi="#0ea5e9", wired="#10b981", exam="#7e22ce", locked="#dc2626", help="#ea580c")

def _shade(hexcol, f):
    h = hexcol.lstrip("#")
    r, g, b = [int(h[i:i+2], 16) for i in (0, 2, 4)]
    r, g, b = [max(0, min(255, int(v * f))) for v in (r, g, b)]
    return f"#{r:02x}{g:02x}{b:02x}"

def mkbtn(parent, text, bg, fg, cmd, font=("Segoe UI", 9, "bold"), padx=8, pady=3, **kw):
    b = tk.Button(parent, text=text, bg=bg, fg=fg, activebackground=_shade(bg, 0.9), activeforeground=fg,
                  disabledforeground="#94a3b8", relief="flat", bd=0, font=font, padx=padx, pady=pady,
                  cursor="hand2", command=cmd, **kw)
    b.bind("<Enter>", lambda e: b.config(bg=_shade(bg, 0.93)) if str(b["state"]) != "disabled" else None)
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    return b

def soft_btn(parent, text, cmd, font=("Segoe UI", 9, "bold"), padx=10, pady=3):
    """כפתור אחיד ללא צבע (הצבע שמור למצבים שדורשים תשומת לב). ממקמים את b.box, שמצייר את המסגרת."""
    box = tk.Frame(parent, bg="#cbd5e1")
    key, text = split_icon(text)
    img = dict(image=icon(parent, key, icon_px(parent, font)), compound=tk.RIGHT) if key else {}
    b = tk.Button(box, text=rtl(text), **img, disabledforeground="#94a3b8", relief="flat", bd=0, highlightthickness=0, font=font, padx=padx, pady=pady, cursor="hand2", command=cmd)
    b.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
    b.box = box
    b.bind("<Enter>", lambda e: b.config(bg=_shade(b.base, 0.95)) if str(b["state"]) != "disabled" else None)
    b.bind("<Leave>", lambda e: b.config(bg=b.base))
    mark_soft_btn(b, False)
    return b

def mark_soft_btn(b, on):
    """on = האפשרות הפעילה כרגע (למשל התצוגה הנבחרת)."""
    b.base, fg = ("#e0f2fe", C["brand"]) if on else ("#ffffff", "#1e293b")
    b.config(bg=b.base, fg=fg, activebackground=_shade(b.base, 0.9), activeforeground=fg)
    b.box.config(bg=C["brand"] if on else "#cbd5e1")

def drop_btn(parent, text, items, before_open=None, **kw):
    """כפתור שפותח תפריט. items = [(כיתוב, פעולה)]; before_open(menu) נקרא לפני כל פתיחה."""
    def _open():
        if before_open: before_open(menu)
        menu.tk_popup(b.winfo_rootx() + b.winfo_width(), b.winfo_rooty() + b.winfo_height() + 2, min_x=b.winfo_rootx())
    b = soft_btn(parent, text, _open, **kw)
    menu = PopMenu(b)
    for label, cmd in items: menu.add_command(label=label, command=cmd)
    b.menu = menu
    return b

_TEXT_INPUT_CLASSES = ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox")

def _is_ctrl_a(e):
    # גם במקלדת עברית: Ctrl+ש. ב-Windows keycode 65 = המקש A בכל שפה
    return e.keysym in ("a", "A", "hebrew_shin") or (sys.platform == "win32" and getattr(e, "keycode", 0) == 65)

def bind_select_all(win, fn):
    """Ctrl+A בחלון = סימון הכל. בשדה טקסט Ctrl+A נשאר 'בחר את כל הטקסט'. fn(widget) מחזיר False כדי לוותר."""
    def _h(e):
        if not _is_ctrl_a(e): return None
        w = e.widget
        if isinstance(w, str) or w.winfo_class() in _TEXT_INPUT_CLASSES: return None
        if fn(w) is False: return None
        return "break"
    win.bind("<Control-KeyPress>", _h, add="+")

# ---------- פריסת כרטיסי המסכים ----------
CARD_EXTRA_W = 22      # מה שנוסף לרוחב התמונה בכל כרטיס: מסגרת 3+3, שוליים פנימיים 4+4, רווח בטבלה 4+4
THUMB_W = 128          # רוחב התמונה שהתלמיד שולח
MIN_THUMB_W = 100 if HAS_PIL else THUMB_W      # עד כמה מותר להקטין תמונה כדי שכולן ייכנסו (הקטנה דורשת PIL)

def card_layout(mode, n, view_w, view_h, chrome_h, compact):
    """(עמודות, רוחב תמונה, גובה תמונה) כך שהכרטיסים לא יוצאים מרוחב האזור. chrome_h = גובה הכרטיס בלי התמונה."""
    if mode != "SCREENS":
        w, h = (185, 100) if compact else (215, 118)
        w = max(60, min(w, view_w - CARD_EXTRA_W))
        return max(1, min(8, view_w // (w + CARD_EXTRA_W))), w, h
    def size(cols):
        w = max(60, view_w // cols - CARD_EXTRA_W)
        return cols, w, max(56, int(w * 0.5625))
    most = max(1, view_w // (MIN_THUMB_W + CARD_EXTRA_W))
    # מתחילים מ-6 עמודות ומוסיפים עד שכל המסכים נכנסים גם לגובה; אם אי אפשר – גוללים למטה
    for cols in range(min(6, most), most + 1):
        lay = size(cols)
        if -(-n // cols) * (lay[2] + chrome_h) <= view_h: return lay
    return size(max(1, view_w // (THUMB_W + CARD_EXTRA_W)))

def thumb_photo(b64, w, h):
    """תמונת התלמיד; מוקטנת רק אם הכרטיס קטן ממנה, אחרת מוצגת כמו שהיא."""
    if HAS_PIL and w < THUMB_W:
        img = Image.open(io.BytesIO(base64.b64decode(b64)))
        img.thumbnail((w, h), Image.Resampling.BILINEAR)
        buf = io.BytesIO(); img.save(buf, format="PNG"); b64 = base64.b64encode(buf.getvalue())
    return tk.PhotoImage(data=b64)

def checkbox_photo(size, on):
    """תיבת סימון כתמונה, לשורות הרשימה (סימן ☑ בגופן של הטבלה קטן מדי)."""
    def rgb(h): return [int(h[i:i+2], 16) for i in (1, 3, 5)]
    edge, fill, tick = rgb(C["brand"] if on else "#64748b"), rgb(C["brand"] if on else "#ffffff"), rgb("#ffffff")
    pts = [(size*0.24, size*0.52), (size*0.43, size*0.71), (size*0.77, size*0.29)]
    def dist(x, y, a, b):
        (ax, ay), (bx, by) = a, b
        t = max(0, min(1, ((x-ax)*(bx-ax) + (y-ay)*(by-ay)) / ((bx-ax)**2 + (by-ay)**2)))
        return ((x-ax-t*(bx-ax))**2 + (y-ay-t*(by-ay))**2) ** 0.5
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            c = edge if min(x, y, size-1-x, size-1-y) < 2 else fill
            if on:
                k = max(0, min(1, 2.0 - min(dist(x+.5, y+.5, pts[0], pts[1]), dist(x+.5, y+.5, pts[1], pts[2]))))     # קצוות מוחלקים
                c = [round(c[i] + (tick[i]-c[i])*k) for i in range(3)]
            row.append("#%02x%02x%02x" % tuple(c))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(width=size, height=size); img.put(" ".join(rows))
    return img

_fit_cache = {}
def fit_text(text, font, max_w):
    """מקצר טקסט עם … כדי ששם ארוך לא ירחיב את הכרטיס."""
    key = (text, str(font), max_w)
    if key not in _fit_cache:
        if len(_fit_cache) > 2000: _fit_cache.clear()
        out = text
        if font.measure(text) > max_w:
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if font.measure(text[:mid].rstrip() + "…") <= max_w: lo = mid
                else: hi = mid - 1
            out = text[:lo].rstrip() + "…"
        _fit_cache[key] = out
    return _fit_cache[key]

def chip(parent, text, bg=None, fg="#e2e8f0"):
    return IconLabel(parent, text=text, bg=bg or C["dark2"], fg=fg, font=("Segoe UI", 9, "bold"), padx=9, pady=3)

TEACHER_COMP = socket.gethostname()
# פורט ייעודי – לא 11100 (Veyon). המורה יוזם חיבור TCP אל התלמידים בפורט הזה.
CTRL_PORT = 44557
UDP_TEACHER_PORT, UDP_STUDENT_PORT = 44555, 44556
SCHOOL_SYMBOL, SCHOOL_NAME = "", ""      # בלי ברירת מחדל – רק מה שהוזן בכניסה
TEACHER_NAME = ""                        # שם מלא של המורה (מוזן בכניסה, נשלח לאדמין כדי לעקוב אחרי מורים)
teacher_broadcasting = False
students_pill_hidden = False
display_mode = "SCREENS"        # SCREENS = רק תמונות המחשבים, LIST = רק הרשימה, BOTH = משולב

def get_my_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try: return socket.gethostbyname(socket.gethostname())
        except Exception: return "127.0.0.1"

MY_TEACHER_IP = get_my_lan_ip()
_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE
PLAIN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
    "Content-Type": "text/plain; charset=utf-8"
}
cloud_state = {"rx": 0, "tx_ok": 0.0, "poll_ok": 0.0, "err": ""}

def current_cloud_room(suffix, back=0):
    return f"ic274_{SCHOOL_SYMBOL}_{suffix}_{int(core.cloud_time() // 600) - back}"

def cloud_rooms(suffix):
    return [current_cloud_room(suffix, 0), current_cloud_room(suffix, 1)]

def wrap_cloud_msg(payload_dict):
    return ("ICAD_PKT:" + json.dumps(payload_dict, ensure_ascii=False)).encode("utf-8")

def cloud_too_big(payload_dict):
    """ntfy הופך הודעה מעל 4096 בתים לקובץ מצורף. הצפנה מגדילה בשליש, לכן הסף נמוך יותר כשיש מפתח."""
    return len(wrap_cloud_msg(payload_dict)) > (2800 if CK.key() else 3900)

def unwrap_cloud_msg(txt):
    if not txt: return None
    s = txt.strip()
    if s.startswith("ICAD_PKT:"): s = s[9:].strip()
    if s.startswith("{"): return s
    return None

def secret_rooms(suffix):
    """חדרים סודיים (רק עם מפתח הענן של בית הספר, אחרי אישור המורה באדמין)."""
    K = CK.key()
    w = int(core.cloud_time() // 600)
    return [core.secret_room(K, SCHOOL_SYMBOL, suffix, w - b) for b in (0, 1)] if K else []

def students_without_key():
    """תלמידים (גם בגרסה ישנה) שעוד אין להם את מפתח הענן – להם עדיין שולחים גם בחדר הפתוח."""
    kid, now = CK.kid(), time.time()
    return any(now - i.get("last_seen", 0) < 900 and i.get("kid", "") != kid for i in list(active_students.values()))

def _ntfy_post(room, data):
    core.cloud_urlopen(urllib.request.Request(f"https://ntfy.sh/{room}", data=data, method="POST", headers=PLAIN_HEADERS), timeout=3.5, context=_ssl_ctx).read()

def cloud_post(suffix, payload, public=None):
    """עם מפתח: הודעה מוצפנת לחדר הסודי. החדר הפתוח רק בלי מפתח, או כשיש תלמידים שעוד לא קיבלו מפתח."""
    try:
        K = CK.key()
        if K:
            room = core.secret_room(K, SCHOOL_SYMBOL, suffix, int(core.cloud_time() // 600))
            _ntfy_post(room, core.seal(K, json.dumps(payload, ensure_ascii=False).encode("utf-8"), room).encode("ascii"))
        if not K or (public if public is not None else (suffix == "commands" and students_without_key())):
            _ntfy_post(current_cloud_room(suffix), wrap_cloud_msg(payload))
        cloud_state["tx_ok"] = time.time()
        return True
    except Exception as e:
        cloud_state["err"] = str(e)[:90]
        return False

TDATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "iCademiaTeacher")
os.makedirs(TDATA_DIR, exist_ok=True)
T_LIC_FILE = os.path.join(TDATA_DIR, "teacher_license_cache.json")
T_VER_FILE = os.path.join(TDATA_DIR, "teacher_live_version.txt")
T_CLS_FILE = os.path.join(TDATA_DIR, "teacher_classes_list.json")
T_FAV_FILE = os.path.join(TDATA_DIR, "teacher_url_favorites.json")
T_HOSTS_FILE = os.path.join(TDATA_DIR, "known_student_hosts.json")
T_NETS_FILE = os.path.join(TDATA_DIR, "scan_networks.json")

def _load_json(path, default):
    try: return json.loads(open(path, "r", encoding="utf-8").read())
    except Exception: return default

TEACHER_VERSION = APP_VERSION
classes_list = _load_json(T_CLS_FILE, [])   # מורה חדש מתחיל בלי כיתות פרטיות – רואה את כיתות בית הספר מהתלמידים
if not isinstance(classes_list, list): classes_list = []

def norm_class(n):
    """השוואת שמות כיתות בלי רווחים/גרשיים/המילה 'כיתה' – מונע כפילויות כמו 'ח2' מול 'כיתה ח2'."""
    t = str(n or "").strip()
    if t.startswith("כיתה"): t = t[4:]
    return "".join(ch for ch in t if ch not in " \t'\"׳״-_").lower()

def _school_cls_file():
    return os.path.join(TDATA_DIR, f"school_classes_{SCHOOL_SYMBOL or 'none'}.json")

school_classes_seen = {}   # שם כיתה -> {"n": מס' תלמידים שנראו, "seen": זמן} – נשמר כדי שהכיתות יופיעו גם לפני שהתלמידים מחוברים

def load_school_classes():
    global school_classes_seen
    d = _load_json(_school_cls_file(), {})
    school_classes_seen = d if isinstance(d, dict) else {}

def update_school_classes():
    """אוסף את כל הכיתות שהתלמידים מדווחים עליהם (מכל המורים בבית הספר)."""
    cnt = {}
    for inf in list(active_students.values()):
        for c in (inf.get("classes") or []):
            c = str(c).strip()
            if c: cnt[c] = cnt.get(c, 0) + 1
    changed = False
    now = time.time()
    for c, n in cnt.items():
        rec = school_classes_seen.get(c)
        if not rec or rec.get("n", 0) != n or now - rec.get("seen", 0) > 600:
            school_classes_seen[c] = {"n": n, "seen": now}; changed = True
    for c in list(school_classes_seen):
        if c not in cnt and now - school_classes_seen[c].get("seen", 0) > 14 * 86400:
            school_classes_seen.pop(c, None); changed = True
    if changed: save_school_classes()
    return cnt

def save_school_classes():
    try: open(_school_cls_file(), "w", encoding="utf-8").write(json.dumps(school_classes_seen, ensure_ascii=False))
    except Exception: pass

# ===== רישום כיתות משותף לכל המורים בבית הספר =====
# כיתה שמורה פותחת מופיעה גם אצל שאר המורים, עוד לפני שמשייכים אליה תלמידים.
# כל כיתה: [זמן עדכון, נמחקה 0/1]. המורים מחליפים את הרישום ברשת המקומית ובענן, והעדכון האחרון גובר (גם מחיקה).
class_registry = {}
CLASS_REG_SHARE = threading.Event()      # שיתוף מיידי אחרי שינוי

def _class_reg_file():
    return os.path.join(TDATA_DIR, f"class_registry_{SCHOOL_SYMBOL or 'none'}.json")

def load_class_registry():
    global class_registry
    d = _load_json(_class_reg_file(), {})
    class_registry = {str(k): [float(v[0]), int(v[1])] for k, v in d.items() if isinstance(v, list) and len(v) >= 2} if isinstance(d, dict) else {}

def save_class_registry():
    try: open(_class_reg_file(), "w", encoding="utf-8").write(json.dumps(class_registry, ensure_ascii=False))
    except Exception: pass

def reg_live_classes():
    return [n for n, v in list(class_registry.items()) if not v[1]]

def reg_touch(name, deleted=False):
    """פתיחה/מחיקה של כיתה ברישום המשותף, ושיתוף מיידי עם שאר המורים."""
    name = " ".join(str(name or "").split())[:30]
    if not name: return
    now = time.time()
    if deleted:
        k = norm_class(name)
        for n in [x for x in class_registry if norm_class(x) == k] + [name]: class_registry[n] = [now, 1]
    else:
        cur = class_registry.get(name)
        if cur and not cur[1]: return          # כבר פתוחה
        class_registry[name] = [now, 0]
    save_class_registry(); CLASS_REG_SHARE.set()

def _drop_local_class(name):
    k = norm_class(name)
    for c in [x for x in classes_list if norm_class(x) == k]: classes_list.remove(c)
    for c in [x for x in school_classes_seen if norm_class(x) == k]: school_classes_seen.pop(c, None)

def merge_class_registry(reg):
    """רישום שהגיע ממורה אחר: לכל כיתה גובר העדכון האחרון. מחיקה אצל מורה אחר מוחקת גם כאן."""
    changed = False
    for n, v in list(reg.items())[:200]:
        try: n, ts, d = " ".join(str(n).split())[:30], float(v[0]), 1 if int(v[1]) else 0
        except Exception: continue
        if not n or ts > time.time() + 86400: continue
        cur = class_registry.get(n)
        if cur is None or ts > cur[0] + 0.5:
            class_registry[n] = [ts, d]; changed = True
            if d: _drop_local_class(n)
    if changed:
        save_class_registry(); save_classes_list(); save_school_classes()
    return changed

def class_registry_packet():
    now = time.time()
    items = sorted(class_registry.items(), key=lambda kv: -kv[1][0])
    items = [(n, v) for n, v in items if not v[1] or now - v[0] < 60 * 86400]      # מחיקות ישנות (60 יום) לא נשלחות
    pkt = {"type": "class_registry", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "ip": MY_TEACHER_IP,
           "teacher_name": TEACHER_NAME, "creg": {n: [int(v[0]), v[1]] for n, v in items[:80]}, "ts": now}
    while len(pkt["creg"]) > 5 and cloud_too_big(pkt):
        pkt["creg"] = dict(list(pkt["creg"].items())[:len(pkt["creg"]) * 3 // 4])
    return pkt

def school_class_names():
    """כל כיתות בית הספר: מה שהתלמידים מדווחים + מה שמורים פתחו (בלי כיתות שנמחקו)."""
    out = []
    for c in list(school_classes_seen.keys()) + reg_live_classes():
        if c not in out: out.append(c)
    return out

def forget_class(name):
    """מוחק כיתה מהרשימות אצל המורה (שלי + בית הספר) ומהרישום המשותף – כך שתימחק גם אצל שאר המורים."""
    _drop_local_class(name)
    save_classes_list(); save_school_classes()
    reg_touch(name, deleted=True)

def find_school_class(name):
    k = norm_class(name)
    for c in list(classes_list) + school_class_names():
        if norm_class(c) == k: return c
    return None
url_favorites = _load_json(T_FAV_FILE, [
    {"title": "Google Classroom", "url": "https://classroom.google.com"},
    {"title": "אופק - מטח", "url": "https://ofek.cet.ac.il"},
    {"title": "משרד החינוך - הזדהות אחידה", "url": "https://lgn.edu.gov.il"},
    {"title": "טופס מבחן מתוקשב", "url": "https://docs.google.com/forms"},
    {"title": "ד״ר גבינה - יוטיוב", "url": "https://www.youtube.com/@doctorgvina"}
])
# הוספה חד-פעמית של ערוץ ד״ר גבינה גם למורים שכבר שמרו רשימה משלהם (אם מחקו אותו אחר כך, לא יחזור)
_GVINA_FAV = {"title": "ד״ר גבינה - יוטיוב", "url": "https://www.youtube.com/@doctorgvina"}
_GVINA_FLAG = os.path.join(TDATA_DIR, "fav_gvina_added.flag")
if not os.path.exists(_GVINA_FLAG):
    if not any(f.get("url", "").rstrip("/").lower() == _GVINA_FAV["url"].lower() for f in url_favorites):
        url_favorites.append(dict(_GVINA_FAV))
        try: open(T_FAV_FILE, "w", encoding="utf-8").write(json.dumps(url_favorites, ensure_ascii=False))
        except Exception: pass
    try: open(_GVINA_FLAG, "w").write("1")
    except Exception: pass
known_student_hosts = set(_load_json(T_HOSTS_FILE, []))
# טווחי סריקה: ידניים (שהמורה הוסיף) + נלמדים (נראו אצל תלמידים). ברירת מחדל: רשת ה-Wi-Fi מהדוגמה.
net_cfg = _load_json(T_NETS_FILE, {"manual": ["10.57.121.0/24"], "learned": []})
net_cfg.setdefault("manual", []); net_cfg.setdefault("learned", [])

def save_student_hosts():
    try: open(T_HOSTS_FILE, "w", encoding="utf-8").write(json.dumps(list(known_student_hosts)))
    except Exception: pass

def save_net_cfg():
    try: open(T_NETS_FILE, "w", encoding="utf-8").write(json.dumps(net_cfg, ensure_ascii=False))
    except Exception: pass

def save_classes_list():
    try: open(T_CLS_FILE, "w", encoding="utf-8").write(json.dumps(classes_list, ensure_ascii=False))
    except Exception: pass

def save_url_favorites():
    try: open(T_FAV_FILE, "w", encoding="utf-8").write(json.dumps(url_favorites, ensure_ascii=False))
    except Exception: pass

def compute_sos_pin(ch):
    h = 0
    for c in f"{ch}-ICAD-SOS": h = (h * 31 + ord(c)) % 900000
    return str(100000 + h)

# ---------------------------------------------------------------------
#  רישוי: טוקן חתום (Ed25519) + מושבים.  "מושב" = מחשב תלמיד אחד.
#  המורה מחזיק רשימת מושבים (comp -> ts ראשון); N הראשונים לפי זמן הם המורשים.
#  כל תלמיד שמקבל מושב "מסומן" (LICENSE_MARK) ומדווח על הסימון בטלמטריה, כך שגם מורים
#  אחרים באותו בית ספר (ואדמין) יכולים לספור את המושבים שנתפסו.
# ---------------------------------------------------------------------
LIC = core.LicenseManager(os.path.join(TDATA_DIR, "license_v2.json"), PUBKEY, lambda: SCHOOL_SYMBOL, TRIAL_EXPIRY, TRIAL_SEATS)
# הצפנת הענן: זוג מפתחות של המחשב הזה (האדמין מצפין אליו את מפתח בית הספר כשהוא מאשר את המורה)
XSK, XPUB = core.load_or_create_xkey(os.path.join(TDATA_DIR, "teacher_xkey.json"))
CK = core.CloudKey(os.path.join(TDATA_DIR, "cloud_keys.json"), PUBKEY, lambda: SCHOOL_SYMBOL)
_key_sent = {}

def accept_key_grants(blobs):
    got = False
    for b in blobs:
        if isinstance(b, dict) and XPUB in str(b.get("payload", "")) and CK.accept_grant(b, XSK, XPUB): got = True
    return got

def fetch_key_grants(base):
    try:
        d = json.loads(core.read_source(base, "key_grants.json").decode("utf-8"))
        lst = d.get(str(SCHOOL_SYMBOL)) if isinstance(d, dict) else None
        return lst if isinstance(lst, list) else []
    except Exception:
        return []

def share_key_lan(comp, ip, their_kid):
    """מעביר את מפתח הענן לתלמיד – רק ברשת המקומית (TCP ישיר), לעולם לא דרך הענן."""
    K, g = CK.key(), CK.grant()
    if not K or not g or their_kid == CK.kid() or not ip or not _is_ipv4(ip): return
    now = time.time()
    if now - _key_sent.get(comp, 0) < 60: return
    _key_sent[comp] = now
    raw = json.dumps({"command": "SCHOOL_KEY", "targets": [comp], "school_symbol": SCHOOL_SYMBOL, "key": K.hex(), "grant": g, "ts": now}).encode("utf-8")
    push_pool.submit(_push_tcp, ip, raw)
SEAT_STALE_SECONDS = float("inf")   # מושב לא משתחרר מעצמו: כל מחשב שהתחבר פעם אחת נגרע מהרישיון, גם כשהוא כבוי.
                                     # רק האדמין משחרר מושב: שחרור חתום (seat_releases.json / פקודת SEAT_RELEASE)
seat_lock = threading.RLock()
seats = {}                      # comp -> {"ts": first_seen, "seen": last_seen}
_last_mark_sent = {}
_seats_loaded_for = [None]

def _seats_file():
    return os.path.join(TDATA_DIR, f"seats_{SCHOOL_SYMBOL}.json")

def load_seats():
    with seat_lock:
        seats.clear()
        d = _load_json(_seats_file(), {})
        now = time.time()
        for c, v in (d.items() if isinstance(d, dict) else []):
            if isinstance(v, dict):
                seats[c] = {"ts": float(v.get("ts", now)), "seen": float(v.get("seen", now))}
        _seats_loaded_for[0] = SCHOOL_SYMBOL

def save_seats():
    try: open(_seats_file(), "w", encoding="utf-8").write(json.dumps(seats, ensure_ascii=False))
    except Exception: pass

def is_school_licensed():
    return LIC.current()["valid"]

def teacher_seat_key():
    return "T:" + str(TEACHER_COMP)

def ensure_teacher_seat():
    """מחשב המורה עצמו תופס מושב קבוע (בנוסף לתלמידים): כיתה של 30 תלמידים = 31 מושבים מהרישיון."""
    if not SCHOOL_SYMBOL or not LIC.current()["valid"]: return
    k = teacher_seat_key(); now = time.time()
    with seat_lock:
        rec = seats.get(k)
        if rec is None: seats[k] = {"ts": now, "seen": now}; save_seats()
        elif now - rec["seen"] > 60: rec["seen"] = now; save_seats()
        else: rec["seen"] = now

def licensed_set():
    cur = LIC.current()
    if not cur["valid"]: return set()
    now = time.time()
    with seat_lock:
        order = sorted(((c, v) for c, v in seats.items() if not c.startswith("T:") and now - v["seen"] < SEAT_STALE_SECONDS),
                        key=lambda kv: (kv[1]["ts"], kv[0]))
        n_teachers = sum(1 for c, v in seats.items() if c.startswith("T:") and now - v["seen"] < SEAT_STALE_SECONDS)
    return {c for c, _ in order[:max(0, cur["seats"] - n_teachers)]}      # מושבי מורים נגרעים מהמכסה של התלמידים

def lic_overflow():
    """כמה מחשבים פעילים (נראו לאחרונה) מעבר למספר המושבים ברישיון - מחשבים שהמורה לא יכול לשלוט בהם."""
    now = time.time()
    with seat_lock:
        fresh = sum(1 for c, v in seats.items() if not c.startswith("T:") and now - v["seen"] < SEAT_STALE_SECONDS)
    return max(0, fresh - len(licensed_set()))

def lic_usage():
    cur = LIC.current()
    with seat_lock: used = len(seats)
    return used, cur

def release_seat(comp):
    with seat_lock:
        seats.pop(comp, None); save_seats()
    _last_mark_sent.pop(comp, None)
    _send_direct(comp, {"command": "LICENSE_UNMARK", "targets": [comp]})

_REL_DONE_FILE = os.path.join(TDATA_DIR, "seat_releases_done.json")
_rel_done = set(_load_json(_REL_DONE_FILE, []) or [])

def apply_seat_release(blob):
    """שחרור מושבים שהאדמין חתם (Ed25519, אותו מפתח של הרישיונות). כל שחרור מוחל פעם אחת בלבד,
       ומוחק רק מושבים שנתפסו לפני זמן השחרור – מחשב שהתחבר שוב אחרי השחרור תופס מושב מחדש."""
    try:
        sig = str(blob.get("sig", ""))
        if not sig or sig in _rel_done: return 0
        p = core.open_blob(blob, PUBKEY)
        if not isinstance(p, dict) or p.get("kind") != "seat_release" or str(p.get("sym")) != str(SCHOOL_SYMBOL) or not SCHOOL_SYMBOL:
            return 0
        n = 0
        for comp in p.get("comps") or []:
            comp = str(comp)
            with seat_lock: rec = seats.get(comp)
            if rec and rec["ts"] < float(p.get("ts", 0)):
                release_seat(comp); n += 1
        _rel_done.add(sig)
        try: open(_REL_DONE_FILE, "w", encoding="utf-8").write(json.dumps(sorted(_rel_done)[-500:]))
        except Exception: pass
        if n and teacher_seat_key() in (p.get("comps") or []): ensure_teacher_seat()
        return n
    except Exception:
        return 0

# ---------- מצב המורה שהאדמין קבע (חתום): פעיל / מוגבל / מושהה ----------
_TSTATE_FILE = os.path.join(TDATA_DIR, "teacher_state.json")
TSTATE = _load_json(_TSTATE_FILE, {}) or {}            # {"sym":..., "state":..., "ts":...}
LIMITED_BLOCK = ("SHUTDOWN", "RESTART", "OPEN_URL", "START_EXAM", "EXAM_SITE_OK", "EXAM_SITE_ALLOW", "START_TEACHER_BROADCAST")
SUSPEND_ALLOW = ("UNLOCK", "EXIT_EXAM", "STOP_TEACHER_BROADCAST", "CLEAR_HELP")    # גם מורה מושהה יכול לשחרר

def teacher_state():
    return TSTATE.get("state", "active") if str(TSTATE.get("sym", "")) == str(SCHOOL_SYMBOL) else "active"

def apply_teacher_state(blob):
    try:
        p = core.open_blob(blob, PUBKEY)
        if not isinstance(p, dict) or p.get("kind") != "teacher_state" or not SCHOOL_SYMBOL or str(p.get("sym")) != str(SCHOOL_SYMBOL): return
        if str(p.get("comp")) != TEACHER_COMP or p.get("state") not in ("active", "limited", "suspended"): return
        if str(TSTATE.get("sym", "")) == str(SCHOOL_SYMBOL) and float(TSTATE.get("ts", 0)) >= float(p.get("ts", 0)): return
        old = teacher_state()
        TSTATE.clear(); TSTATE.update({"sym": str(SCHOOL_SYMBOL), "state": p["state"], "ts": float(p.get("ts", 0))})
        try: open(_TSTATE_FILE, "w", encoding="utf-8").write(json.dumps(TSTATE))
        except Exception: pass
        if p["state"] != old:
            msg = {"suspended": "מנהל המערכת השהה את תוכנת המורה במחשב הזה. אפשר לראות את התלמידים ולשחרר נעילה, אבל לא לשלוט בהם.",
                   "limited": "מנהל המערכת הגביל את תוכנת המורה במחשב הזה: אין כיבוי והפעלה מחדש, פתיחת אתרים, מבחן ושידור מסך.",
                   "active": "מנהל המערכת החזיר את תוכנת המורה לפעולה מלאה."}[p["state"]]
            app.after(0, lambda: show_admin_msg(msg))
    except Exception: pass

def fetch_teacher_states(base):
    try:
        d = json.loads(core.read_source(base, "teacher_states.json").decode("utf-8"))
        lst = d.get(str(SCHOOL_SYMBOL)) if isinstance(d, dict) else None
        return [b for b in lst if isinstance(b, dict)] if isinstance(lst, list) else []
    except Exception:
        return []

def fetch_seat_releases(base):
    try:
        d = json.loads(core.read_source(base, "seat_releases.json").decode("utf-8"))
        lst = d.get(str(SCHOOL_SYMBOL)) if isinstance(d, dict) else None
        return [b for b in lst if isinstance(b, dict)] if isinstance(lst, list) else []
    except Exception:
        return []

def _send_direct(comp, payload):
    payload["ts"] = time.time()
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ip = active_students.get(comp, {}).get("lan_ip", "")
    if ip and _is_ipv4(ip): push_pool.submit(_push_tcp, ip, raw)
    else: broadcast_cmd(payload, bypass_license=True)

def note_seat(comp, payload):
    """נקרא על כל טלמטריית תלמיד: מקצה מושב אם יש מקום, ושולח סימון אם חסר."""
    cur = LIC.current()
    if not cur["valid"]: return
    now = time.time()
    mk = payload.get("lic_mark")
    with seat_lock:
        rec = seats.get(comp)
        if rec is None:
            ts = now
            if isinstance(mk, dict) and str(mk.get("sym")) == str(SCHOOL_SYMBOL):
                try: ts = float(mk.get("ts", now))      # מאמצים סימון של מורה אחר
                except Exception: ts = now
            rec = seats[comp] = {"ts": ts, "seen": now}; save_seats()
        elif now - rec["seen"] > 60:
            rec["seen"] = now; save_seats()
        else:
            rec["seen"] = now
        ts_seat = rec["ts"]
    if comp in licensed_set():
        good = isinstance(mk, dict) and str(mk.get("sym")) == str(SCHOOL_SYMBOL) and abs(float(mk.get("ts", 0)) - ts_seat) < 1.0
        if not good and now - _last_mark_sent.get(comp, 0) > 45:
            _last_mark_sent[comp] = now
            _send_direct(comp, {"command": "LICENSE_MARK", "id": cur["id"], "sym": str(SCHOOL_SYMBOL), "ts": ts_seat, "token": cur["token"], "targets": [comp]})

# ---------------------------------------------------------------------
#  עדכון אוטומטי: מורה בודק manifest חתום, מוריד (ומאמת SHA-256) את ה-exe של המורה והתלמיד,
#  מחיל את שלו בהפעלה הבאה / בלחיצה, ומפיץ את קובץ התלמיד לכיתה דרך TCP 44557 (בלי אינטרנט).
# ---------------------------------------------------------------------
UPD = core.UpdateClient(TDATA_DIR, PUBKEY, APP_VERSION)
T_TARGET_EXE = sys.executable if getattr(sys, "frozen", False) else None
UPDATE_SRC_FILE = os.path.join(TDATA_DIR, "update_url.txt")      # אפשר גם נתיב תיקייה מקומי/רשת
upd_state = {"man": None, "blob": None, "msg": "", "last": 0.0, "staged_teacher": None}
_last_upd_push = {}
_fetch_sem = threading.Semaphore(6)

def update_source():
    try: v = open(UPDATE_SRC_FILE, "r", encoding="utf-8").read().strip()
    except Exception: v = ""
    return v or UPDATE_URL

def check_updates(force_push=False, fresh=False):
    base = update_source()
    if not PUBKEY or not base:
        upd_state["msg"] = "לא הוגדר מקור עדכונים"; return
    if not UPD.try_begin(): return
    try:
        raw = man = None
        # בלחיצה על "בדוק עכשיו" שואלים גם את GitHub ישירות, כדי לא לפספס גרסה שפורסמה בדקות האחרונות
        for read in ([core.read_source, core.read_fresh] if force_push or fresh else [core.read_source]):
            try:
                r = json.loads(read(base, "manifest.json").decode("utf-8"))
                m = core.open_blob(r, PUBKEY)
                if m and (not man or core.vtuple(m["version"]) > core.vtuple(man["version"])): raw, man = r, m
            except Exception: pass
        upd_state["last"] = time.time()
        if not man:
            upd_state["msg"] = "אין גישה למקור העדכונים (או חתימה לא תקינה)"; return
        upd_state["man"], upd_state["blob"] = man, raw
        newer_t, newer_s = UPD.newer(man, "teacher"), UPD.newer(man, "student")
        found = f"גרסה אחרונה בשרת: {man['version']}"
        if newer_t or newer_s: upd_state["msg"] = found + " · ⏳ מוריד את העדכון, זה יכול לקחת כמה דקות…"
        ok_t = not newer_t or UPD.stage_from_base(man, "teacher", base)
        if newer_t and ok_t: upd_state["staged_teacher"] = man["version"]
        ok_s = not newer_s or UPD.stage_from_base(man, "student", base)
        if not (newer_t or newer_s): upd_state["msg"] = found + " · אתה מעודכן"
        elif ok_t and ok_s: upd_state["msg"] = found + " · עדכון מוכן"
        else: upd_state["msg"] = found + " · ⚠️ ההורדה נכשלה. בדוק את החיבור לאינטרנט ולחץ שוב 'בדוק עכשיו'"
    except Exception as e:
        upd_state["msg"] = "שגיאת עדכון: " + str(e)[:60]
    finally:
        UPD.end()
    push_student_updates(force=force_push)

def push_student_updates(targets=None, force=False):
    """מודיע לתלמידים שגרסתם ישנה ומציע להם למשוך מהמורה."""
    man, blob = upd_state.get("man"), upd_state.get("blob")
    if not man or "student" not in man.get("files", {}): return
    have_file = UPD.staged_ok(man, "student")
    now = time.time()
    for comp, inf in list(active_students.items()):
        if targets is not None and comp not in targets: continue
        if now - inf.get("last_seen", 0) > 25: continue
        if core.vtuple(inf.get("version", "0")) >= core.vtuple(man["version"]): continue
        if not force and now - _last_upd_push.get(comp, 0) < 120: continue
        _last_upd_push[comp] = now
        _send_direct(comp, {"command": "UPDATE_AVAILABLE", "manifest": blob, "relay": MY_TEACHER_IP if have_file else ""})

def update_loop():
    time.sleep(15)
    UPD.cleanup()
    last_check = 0.0
    while True:
        try:
            if time.time() - last_check > 1800:
                last_check = time.time(); check_updates()
            else:
                push_student_updates()
            st = UPD.best_staged("teacher")
            upd_state["staged_teacher"] = st[0] if st else None
            if update_due(): app.after(0, show_update_countdown)
        except Exception: pass
        time.sleep(20)

# נכתב רק כשהתוכנה הפתוחה מתעדכנת ונפתחת מחדש: המורה חוזר למסך הכיתה בלי להיכנס שוב. תקף 10 דקות ולפעם אחת
RESUME_FILE = os.path.join(TDATA_DIR, "resume.json")
RESUME_CLASS = [""]

def apply_teacher_update_now():
    st = UPD.best_staged("teacher")
    if not st or T_TARGET_EXE is None: return False
    if not UPD.may_apply(st[0]):
        upd_state["failed"] = st[0]; return False          # שלושה ניסיונות נכשלו: לא מציגים שוב ושוב אזהרה
    try:
        if SCHOOL_SYMBOL:
            with open(RESUME_FILE, "w", encoding="utf-8") as f: json.dump({"ts": time.time(), "cls": CURRENT_CLASS[0]}, f, ensure_ascii=False)
    except Exception: pass
    core.apply_update_and_exit(st[1], T_TARGET_EXE)
    return True

def class_busy():
    """שידור מסך, נעילה או מבחן פעילים: לא זמן לסגור את תוכנת המורה."""
    now = time.time()
    return teacher_broadcasting or any((i.get("is_locked") or i.get("exam_mode")) and now - i.get("last_seen", 0) < 600 for i in list(active_students.values()))

def on_app_close():
    """המורה סוגר את התוכנה: עדכון שמחכה מותקן עכשיו, והתוכנה לא נפתחת שוב."""
    try:
        st = UPD.best_staged("teacher")
        if st and T_TARGET_EXE:
            app.withdraw(); core.apply_update_and_exit(st[1], T_TARGET_EXE, relaunch=False)
    except Exception: pass
    app.destroy()

# עדכון שירד מותקן לבד בסוף היום, אחרי אזהרה של דקה. האדמין יכול לבקש "עכשיו" או שעה אחרת להיום.
UPDATE_HOUR = 16
UPDATE_COUNTDOWN = 60
_upd_win = [None]

def _day(t): return time.localtime(t)[:3]

def end_of_day(now): return time.mktime(_day(now) + (UPDATE_HOUR, 0, 0, 0, 0, -1))

def update_due():
    """הגיע הזמן להתקין? השעה שנקבעה ("at") שייכת לגרסה אחת וליום אחד, כדי שעדכון חדש לא יותקן בבוקר בגלל בקשה מאתמול."""
    ver, now = upd_state.get("staged_teacher"), core.cloud_time()
    if not ver or T_TARGET_EXE is None or UPD.busy or upd_state.get("failed") == ver: return False
    v, at = upd_state.get("at") or (None, 0)
    return now >= (at if v == ver and _day(at) == _day(now) else end_of_day(now))

def admin_update(at=None):
    """עדכון מהאדמין: מוריד אם צריך, וקובע מתי להתקין (at=None: עכשיו). באמצע שידור, נעילה או מבחן מחכים שייגמרו."""
    for _ in range(60):
        if not UPD.busy: break
        time.sleep(10)
    check_updates(fresh=True)
    st = UPD.best_staged("teacher")
    if st: upd_state.update(staged_teacher=st[0], later=None, failed=None, at=(st[0], at or core.cloud_time()))

def show_update_countdown():
    if _upd_win[0] or class_busy(): return
    w = _upd_win[0] = tk.Toplevel(app); w.title("עדכון תוכנה"); w.attributes("-topmost", True); w.configure(bg="#fff")
    tk.Label(w, text="התוכנה מתעדכנת", font=("Segoe UI", 14, "bold"), bg="#fff", fg="#0f172a").pack(padx=24, pady=(18, 6))
    lbl = tk.Label(w, font=("Segoe UI", 12), bg="#fff", fg="#1e293b", wraplength=420, justify="right"); lbl.pack(padx=24, pady=6)
    def close(): _upd_win[0] = None; w.destroy()
    def later():
        t = core.cloud_time(); e = end_of_day(t)
        upd_state["at"] = (upd_state.get("staged_teacher"), e if t < e else t + 3600); close()
    def now(): close(); apply_teacher_update_now()
    def tick(n):
        if not w.winfo_exists(): return
        if class_busy(): return close()          # המורה התחיל בינתיים שידור, נעילה או מבחן
        if n <= 0: return now()
        t = core.cloud_time(); when = "בסוף היום" if t < end_of_day(t) else "בעוד שעה"
        lbl.config(text=rtl(f"בעוד {n} שניות התוכנה תיסגר ותיפתח מחדש לבד.\u200f\n") + rtl(f"באמצע שיעור? לחץ 'לא עכשיו', והיא תתעדכן {when}.\u200f"))
        w.after(1000, tick, n - 1)
    bf = tk.Frame(w, bg="#fff"); bf.pack(pady=(6, 18))
    mkbtn(bf, "עדכן עכשיו", C["ok"], "white", now, padx=16, pady=5).pack(side=tk.RIGHT, padx=5)
    mkbtn(bf, "לא עכשיו", "#e2e8f0", "#334155", later, padx=16, pady=5).pack(side=tk.RIGHT, padx=5)
    w.protocol("WM_DELETE_WINDOW", later); tick(UPDATE_COUNTDOWN); w.lift()

def serve_fetch_update(c_sock, req):
    """תלמיד מבקש חתיכה מקובץ העדכון שהורדנו. מחזיר JSON עם base64."""
    try:
        c_sock.settimeout(30)
        role, ver = str(req.get("role", "student")), str(req.get("version", ""))
        path = os.path.join(UPD.dir, f"{role}_{ver}.exe")
        if role != "student" or not os.path.isfile(path) or not _fetch_sem.acquire(blocking=False):
            c_sock.sendall(b'{"ok":false}'); return
        try:
            off = max(0, int(req.get("offset", 0))); ln = min(max(1, int(req.get("length", 524288))), 1 << 20)
            b64, total = core.read_chunk_b64(path, off, ln)
            c_sock.sendall(json.dumps({"ok": True, "b64": b64, "total": total}).encode("ascii"))
        finally:
            _fetch_sem.release()
    except Exception: pass

# הרצה ידנית של TeacherApp.exe מכל מקום = התקנה (מעתיק ל-%LOCALAPPDATA%\\iCademiaTeacher, מחליף ישן, יוצר קיצור בשולחן העבודה)
try:
    if getattr(sys, "frozen", False):
        _tgt = core.self_install("TeacherApp.exe", TDATA_DIR, APP_VERSION)
        if _tgt: T_TARGET_EXE = _tgt
        if not core.single_instance("iCademiaTeacherApp"): os._exit(0)
        # קיצור דרך בשולחן העבודה: נבדק בכל הפעלה (לא רק בראשונה), ונוצר מחדש אם חסר
        def _ensure_shortcut():
            try:
                desk = ""
                try:
                    import ctypes
                    buf = ctypes.create_unicode_buffer(260)
                    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0: desk = buf.value   # CSIDL_DESKTOPDIRECTORY (גם OneDrive)
                except Exception: pass
                desk = desk or os.path.join(os.path.expanduser("~"), "Desktop")
                pub = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")
                names = ("iCademiA Teacher.lnk", "iCademiA Control - Teacher.lnk")
                if any(os.path.exists(os.path.join(d, n)) for d in (desk, pub) for n in names):
                    # Windows שומר בזיכרון את האייקון הישן של הקיצור גם אחרי עדכון. פעם אחת מבקשים ממנו לקרוא אותו מחדש
                    mark = os.path.join(TDATA_DIR, "icon_v1.flag")
                    if not os.path.exists(mark):
                        import ctypes
                        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)      # SHCNE_ASSOCCHANGED
                        open(mark, "w").close()
                    return
                exe = os.path.join(TDATA_DIR, "TeacherApp.exe")
                if not os.path.exists(exe): exe = sys.executable
                q = lambda v: v.replace("'", "''")
                cmd = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('" + q(os.path.join(desk, names[0])) + "');"
                       "$s.TargetPath='" + q(exe) + "';$s.WorkingDirectory='" + q(os.path.dirname(exe)) + "';$s.IconLocation='" + q(exe) + ",0';$s.Save()")
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", cmd],
                               creationflags=NO_WIN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
                if not os.path.exists(os.path.join(desk, names[0])):      # גיבוי: VBScript, אם PowerShell חסום
                    vbs = os.path.join(TDATA_DIR, "mk_shortcut.vbs")
                    open(vbs, "w", encoding="utf-16").write(
                        'Set s = CreateObject("WScript.Shell").CreateShortcut("' + os.path.join(desk, names[0]) + '")\r\n'
                        's.TargetPath = "' + exe + '"\r\ns.WorkingDirectory = "' + os.path.dirname(exe) + '"\r\ns.Save\r\n')
                    subprocess.run(["wscript", "//B", "//Nologo", vbs], creationflags=NO_WIN, timeout=20)
            except Exception: pass
        threading.Thread(target=_ensure_shortcut, daemon=True).start()
except Exception: pass

# מחילים עדכון ממתין של המורה מיד בהפעלה (לפני שנפתח חלון)
try:
    _st0 = UPD.best_staged("teacher")
    if _st0 and T_TARGET_EXE and UPD.may_apply(_st0[0]):
        core.apply_update_and_exit(_st0[1], T_TARGET_EXE)
except Exception: pass

active_students, checked_computers = {}, set()
incoming_chats, seen_msg_ids, live_frames, card_widgets = queue.Queue(), set(), {}, {}
sticky_help_active = {}
exam_site_reqs = {}             # תלמיד במבחן -> {"id", "url", "note"}: בקשה פתוחה לאתר נוסף
logged_site_reqs = set()        # בקשות שכבר נרשמו בהודעות
answered_site_reqs = {}         # id -> זמן התשובה. אם התלמיד עדיין מדווח על הבקשה אחרי 15 שניות, הפקודה אבדה והיא מוצגת שוב
dismissed_help_tickets = set()
cmd_tx_queue = queue.Queue()
last_cmd_json = "{}"
# פקודות אחרונות (2 דקות): תלמיד שפונה למורה מקבל בתשובה את כל הפקודות שמיועדות לו, לא רק את האחרונה שנשלחה בכיתה.
# בלי זה, כשהמורה לא מצליח לפנות ישירות למחשב התלמיד (חומת אש), שיוך של כמה תלמידים ברצף "נבלע" – רק האחרון מגיע.
recent_cmds = []
recent_cmds_lock = threading.Lock()
RECENT_CMD_SECS = 120
# כיבוי / הפעלה מחדש נשארים בתשובות לתלמידים זמן קצר בלבד: מחשב בגרסה ישנה שכבר עלה מחדש היה מקבל אותם שוב ונכבה שוב
POWER_CMDS = ("SHUTDOWN", "RESTART")
POWER_CMD_SECS = 20
# סוכן מ-23.12 ואילך זוכר בדיסק מה כבר ביצע, ולכן אפשר לחכות לו: מחשב שמתעדכן או מתחבר עכשיו מקבל את הפקודה כשהוא חוזר
POWER_WAIT_SECS, POWER_SAFE_VER = 90, (29, 261223, 1000)

def power_secs(comp):
    return POWER_WAIT_SECS if core.vtuple((active_students.get(comp) or {}).get("version", "0")) >= POWER_SAFE_VER else POWER_CMD_SECS

def _stale_power(p, now):
    try: return p.get("command") in POWER_CMDS and now - float(p.get("ts") or 0) > POWER_CMD_SECS
    except Exception: return True

lock_book = core.LockBook()      # מי נעול ומי שוחרר – תלמיד שהמחשב שלו עלה מחדש מקבל את זה בתשובה

def _remember_cmd(payload):
    now = time.time()
    lock_book.note(payload)
    with recent_cmds_lock:
        recent_cmds.append((now, payload))
        while recent_cmds and (now - recent_cmds[0][0] > RECENT_CMD_SECS or len(recent_cmds) > 80): recent_cmds.pop(0)

peer_teachers = {}         # כתובת מורה אחר בבית הספר (באותה רשת) -> מתי נשמע לאחרונה

def live_peer_teachers():
    now = time.time()
    return [ip for ip, t in list(peer_teachers.items()) if now - t < 900]

def relay_to_peers(payload):
    """פקודה שלי נשלחת גם למורים האחרים ברשת: הם מצרפים אותה לתשובות שלהם לתלמידים.
    כך תלמיד שמדבר רק עם מורה אחת (חומת אש) מקבל גם את הפקודות של המורה השנייה."""
    peers = live_peer_teachers()
    if not peers: return
    raw = json.dumps({"type": "peer_cmd", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "cmd": payload}, ensure_ascii=False).encode("utf-8")
    if len(raw) > 60000: return
    for ip in peers:
        try: udp_tx.sendto(raw, (ip, UDP_TEACHER_PORT))
        except Exception: pass

_tel_fwd_ts = {}
def forward_tel_to_peers(comp, payload):
    """מעביר דיווח של תלמיד (בלי תמונה) לשאר המורות ברשת – לכל היותר פעם ב-6 שניות לכל מחשב, ומיד כשמשהו חשוב משתנה."""
    peers = live_peer_teachers()
    if not peers: return
    now = time.time(); cls = (payload.get("classes"), payload.get("help_ticket_id"), payload.get("is_locked"), payload.get("exam_mode"))      # שינוי כזה מועבר מיד
    last = _tel_fwd_ts.get(comp)
    if last and now - last[0] < 6 and last[1] == cls: return
    _tel_fwd_ts[comp] = (now, cls)
    t = {k: v for k, v in payload.items() if k not in ("thumb_b64",)}
    raw = json.dumps({"type": "peer_tel", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "tel": t}, ensure_ascii=False).encode("utf-8")
    if len(raw) > 60000: return
    for ip in peers:
        try: udp_tx.sendto(raw, (ip, UDP_TEACHER_PORT))
        except Exception: pass

_chat_fwd_ts = {}
def forward_chat_to_peers(payload):
    """תגובה של תלמיד למורה אחר: לא מוצגת כאן, ומועברת הלאה למקרה שהתלמיד לא מצליח להגיע אליו ישירות."""
    now, mid = time.time(), payload.get("msg_id")
    if now - _chat_fwd_ts.get(mid, 0) < 1: return          # אותה הודעה מגיעה בכמה ערוצים יחד
    if len(_chat_fwd_ts) > 500: _chat_fwd_ts.clear()
    _chat_fwd_ts[mid] = now
    raw = json.dumps({"type": "peer_chat", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "chat": payload}, ensure_ascii=False).encode("utf-8")
    if len(raw) > 60000: return
    for ip in live_peer_teachers():
        try: udp_tx.sendto(raw, (ip, UDP_TEACHER_PORT))
        except Exception: pass

def chat_ack(txt):
    """אישור קבלה להודעת תלמיד. בלי אישור התלמיד שולח שוב."""
    try: p = json.loads(txt)
    except Exception: return None
    if not isinstance(p, dict) or p.get("type") != "student_chat" or not p.get("msg_id"): return None
    if p.get("school_symbol") and str(p["school_symbol"]) != str(SCHOOL_SYMBOL): return None
    return {"type": "chat_ack", "msg_id": p["msg_id"], "teacher_host": TEACHER_COMP}

twin_names = core.TwinNames()
_split_sent = {}
def split_cmd(comp, hw):
    return {"command": "SPLIT_NAME", "targets": [comp], "hw": hw, "school_symbol": SCHOOL_SYMBOL, "teacher_ip": MY_TEACHER_IP}

def note_twin(comp, hw, ip):
    """עוד מחשב באותו שם: אומרים לאחד מהם לקחת סיומת, וכל אחד מקבל משבצת משלו עם שם הילד."""
    if not twin_names.extra(comp, hw) or not SCHOOL_SYMBOL or not _is_ipv4(ip): return
    now = time.time()
    if now - _split_sent.get(hw, 0) < 10: return
    _split_sent[hw] = now
    push_pool.submit(_push_tcp, ip, json.dumps(split_cmd(comp, hw)).encode("utf-8"))

def reply_for_student(data):
    """התשובה לתלמיד שדיווח: הפקודה האחרונה שמיועדת לו, ובשדה more – הפקודות שלפניה (סוכן ישן מתעלם מ-more)."""
    try: rep = json.loads(data) if data and data.lstrip().startswith("{") else {}
    except Exception: rep = {}
    comp = rep.get("computer")
    # מי אני: מחשב ש-Windows חוסם אצלו פניות נכנסות שומע ממני רק את התשובה הזו, ובלי זה הוא לא יודע שיש מורה ולא שולח תמונת מסך
    me = {"school_symbol": SCHOOL_SYMBOL, "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP} \
        if SCHOOL_SYMBOL and str(rep.get("school_symbol") or SCHOOL_SYMBOL) == str(SCHOOL_SYMBOL) else {}
    if me and comp and rep.get("type") == "telemetry" and twin_names.extra(comp, str(rep.get("hw") or "")): return json.dumps(split_cmd(comp, rep["hw"]))
    now = time.time()
    try: top = json.loads(last_cmd_json)
    except Exception: top = {}
    if not comp: return "{}" if _stale_power(top, now) else last_cmd_json
    if _stale_power(top, now): top = {}
    pw = power_secs(comp)
    with recent_cmds_lock:
        items = [p for t, p in recent_cmds if now - t <= (pw if p.get("command") in POWER_CMDS else RECENT_CMD_SECS)]
    mine = []
    for p in items:
        tg = p.get("targets")
        if isinstance(tg, list) and comp not in tg and "ALL" not in tg: continue
        mine.append(p)
    peers = live_peer_teachers()
    ls = lock_book.state(comp)
    ls = {"lock_state": dict(ls, sym=str(SCHOOL_SYMBOL))} if ls else {}
    if not mine:
        top.update(ls); top.update(me)
        top["teachers"] = [MY_TEACHER_IP] + peers      # גם לבד: כך תלמיד שעוד לא מכיר אותי לומד את הכתובת שלי
        top["tnow"] = time.time()          # השעון שלי – התלמיד מחשב ממנו הפרש שעונים
        return json.dumps(top, ensure_ascii=False)
    mine = mine[-25:]
    # למעלה: הפקודה האחרונה שנשלחה למחשב הזה בשמו (לסוכן ישן שקורא רק אותה); ב-more: כולן לפי הסדר (לסוכן חדש, כפילויות מסוננות)
    named = [p for p in mine if isinstance(p.get("targets"), list) and comp in p.get("targets")]
    top = dict(named[-1] if named else mine[-1])
    if len(mine) > 1: top["more"] = mine
    top.update(ls)
    top["teachers"] = [MY_TEACHER_IP] + peers      # התלמיד לומד את כל המורות בכיתה ומדווח לכולן
    top["tnow"] = time.time()
    return json.dumps(top, ensure_ascii=False)

# ===== אבחון: האם הפקודות מגיעות לכל מחשב =====
last_sent = {}             # מחשב -> (מזהה הפקודה האחרונה שנשלחה אליו, זמן)
NO_RX_CMDS = ("TEACHER_SCREEN_FRAME", "PING_STUDENT", "DISMISS_PAIRING", "LICENSE_MARK", "LICENSE_UNMARK", "SCHOOL_KEY")

def note_sent(payload):
    if payload.get("command") in NO_RX_CMDS or not payload.get("cmd_id"): return
    tg = payload.get("targets"); now = time.time()
    comps = list(active_students.keys()) if (tg == "ALL" or (isinstance(tg, list) and "ALL" in tg)) else (tg if isinstance(tg, list) else [])
    for c in comps: last_sent[c] = (str(payload["cmd_id"])[-14:], now)

def student_issue(comp, inf):
    """סיבה שמחשב שרואים לא מקבל פקודות (או "" אם הכל תקין)."""
    if inf.get("lic_valid") is False: return "⚠️ אין רישיון במחשב התלמיד"
    if inf.get("power_err"): return "⚠️ Windows סירב לכבות / להפעיל מחדש"
    if "rx" not in inf:
        sk = inf.get("skew")
        if sk is not None and abs(sk) > 290: return f"⚠️ שעון המחשב שגוי ({int(sk // 60)} דק') – צריך עדכון"
        return ""
    ls = last_sent.get(comp)
    if ls and time.time() - ls[1] > 20 and inf.get("rx_seen", 0) > ls[1] + 15 and ls[0] not in (inf.get("rx") or []):
        return "⚠️ לא מקבל פקודות"
    return ""

# שיוכים שנשלחו ועוד לא אושרו ע"י התלמיד: מוצגים כבר עכשיו, ונשלחים שוב עד שהתלמיד מאשר (עד 3 דקות).
pending_cls = {}           # מחשב -> {מפתח כיתה: [פעולה, שם, זמן שליחה ראשון, זמן שליחה אחרון]}
pending_lock = threading.Lock()
PENDING_CLS_SECS = 180
CLS_CMDS = {"ASSIGN_CLASS": "add", "UNASSIGN_CLASS": "del", "CLEAR_CLASSES": "clear"}

def note_pending_cls(payload):
    op = CLS_CMDS.get(payload.get("command")); tg = payload.get("targets")
    if not op or not isinstance(tg, list): return
    name = str(payload.get("class_name") or ""); now = time.time()
    with pending_lock:
        for c in tg:
            d = pending_cls.setdefault(c, {})
            if op == "clear": d.clear(); d["*"] = [op, "", now, now]
            elif name:
                if op == "add": d.pop("*", None)
                d[norm_class(name)] = [op, name, now, now]

def apply_pending_cls(comp, classes):
    """מתאים את רשימת הכיתות שהתלמיד דיווח לשינויים שעוד בדרך – כדי שהשיוך לא "ייעלם" עד שהתלמיד יאשר."""
    classes = [str(x) for x in (classes or [])]
    now = time.time()
    with pending_lock:
        d = pending_cls.get(comp)
        if not d: return classes
        for k, (op, name, t0, _t) in list(d.items()):
            has = any(norm_class(x) == k for x in classes)
            done = (op == "add" and has) or (op == "del" and not has) or (op == "clear" and not classes)
            if done or now - t0 > PENDING_CLS_SECS:
                d.pop(k, None); continue
            if op == "add": classes.append(name)
            elif op == "del": classes = [x for x in classes if norm_class(x) != k]
            else: classes = []
        if not d: pending_cls.pop(comp, None)
    return classes

def pending_resend_loop():
    """שליחה חוזרת (רק ברשת המקומית) של שיוכים שלא אושרו – כל 8 שניות."""
    while True:
        time.sleep(4)
        now = time.time(); out = []
        with pending_lock:
            for comp, d in list(pending_cls.items()):
                for k, rec in list(d.items()):
                    op, name, t0, t1 = rec
                    if now - t0 > PENDING_CLS_SECS: d.pop(k, None); continue
                    if now - t1 < 8: continue
                    rec[3] = now
                    cmd = {"add": "ASSIGN_CLASS", "del": "UNASSIGN_CLASS", "clear": "CLEAR_CLASSES"}[op]
                    p = {"command": cmd, "targets": [comp]}
                    if name: p["class_name"] = name
                    out.append(p)
                if not d: pending_cls.pop(comp, None)
        for p in out:
            p.update({"cmd_id": f"cmd-{int(time.time()*1000)}-{random.randint(0, 99999)}", "ts": time.time(), "school_symbol": SCHOOL_SYMBOL,
                      "school_name": SCHOOL_NAME, "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP, "_lan_only": True})
            try: cmd_tx_queue.put_nowait(p)
            except Exception: pass
host_ok, host_fail = {}, {}
scan_info = {"msg": "מתחיל סריקה…", "targets": 0, "cursor": 0}
discover_now, patient_now = threading.Event(), threading.Event()
host_port = {}             # כתובת -> הפורט שענה, רק כשזה לא הפורט הרגיל
patient_hosts = {}         # מחשבים שנמצאו רק בחיבור הסבלני: גם הפקודות אליהם מחכות יותר
veyon_seen = {}            # כתובת -> מתי Veyon ענה שם
patient_info = {"t": 0.0, "n": 0}
push_pool = ThreadPoolExecutor(max_workers=48)
scan_pool = ThreadPoolExecutor(max_workers=96)
patient_pool = ThreadPoolExecutor(max_workers=16)

udp_tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try: udp_tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
except Exception: pass

# =====================  שכבת רשת  =====================
def _is_ipv4(s):
    try: return ipaddress.ip_address(s).version == 4
    except Exception: return False

def own_subnet24():
    return ".".join(MY_TEACHER_IP.split(".")[:3]) + ".0/24"

def parse_net_entry(txt):
    t = (txt or "").strip()
    if not t: return None
    if t.endswith(".*"): t = t[:-2] + ".0/24"
    try:
        net = ipaddress.ip_network(t, strict=False)
        if net.version != 4 or net.prefixlen < 16: return None
        return str(net.network_address) if net.prefixlen == 32 else str(net)
    except Exception:
        return None

def net_to_hosts(n):
    try:
        net = ipaddress.ip_network(n, strict=False)
        if net.prefixlen < 16: return []
        return [str(h) for h in (list(net.hosts()) or list(net))]
    except Exception:
        return []

def add_known_host(ip):
    if ip and _is_ipv4(ip) and not ip.startswith("127.") and ip != MY_TEACHER_IP and ip not in known_student_hosts:
        known_student_hosts.add(ip); save_student_hosts()
        learn_subnet(ip)

def learn_subnet(ip):
    if not _is_ipv4(ip) or ip.startswith("127."): return
    cidr = ".".join(ip.split(".")[:3]) + ".0/24"
    if cidr != own_subnet24() and cidr not in net_cfg["learned"] and cidr not in net_cfg["manual"]:
        net_cfg["learned"].append(cidr); save_net_cfg()

def broadcast_targets():
    s = {"255.255.255.255", "127.0.0.1"}
    for n in [own_subnet24()] + net_cfg["manual"] + net_cfg["learned"]:
        if "/24" in n: s.add(".".join(n.split(".")[:3] + ["255"]))
    return s

def build_scan_targets():
    out, seen = [], set()
    for n in [own_subnet24()] + net_cfg["manual"] + net_cfg["learned"]:
        for h in net_to_hosts(n):
            if h not in seen and h != MY_TEACHER_IP:
                seen.add(h); out.append(h)
    return out

def recv_all(sock, limit=12 * 1024 * 1024):
    chunks, total = [], 0
    try:
        while True:
            d = sock.recv(65536)
            if not d: break
            chunks.append(d); total += len(d)
            if total > limit: break
    except Exception:
        pass
    return b"".join(chunks)

def tcp_exchange(host, raw_bytes, connect_timeout=1.0, io_timeout=4.0):
    if host in patient_hosts and time.time() - host_ok.get(host, 0) < 30: connect_timeout = max(connect_timeout, 3.0)
    try:
        cs = socket.create_connection((host, host_port.get(host, CTRL_PORT)), timeout=connect_timeout)
        try:
            cs.settimeout(io_timeout)
            cs.sendall(raw_bytes)
            try: cs.shutdown(socket.SHUT_WR)
            except Exception: pass
            resp = recv_all(cs).decode("utf-8", errors="ignore")
        finally:
            cs.close()
        return resp if resp.startswith("{") else None
    except Exception:
        return None

def poll_host(h, raw, ct=1.0, track=True):
    resp = tcp_exchange(h, raw, ct)
    if resp:
        host_ok[h] = time.time(); host_fail[h] = 0
        handle_incoming(resp, h)
        return True
    if track: host_fail[h] = host_fail.get(h, 0) + 1
    return False

def start_teacher_tcp_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", CTRL_PORT))
        s.listen(40)
    except Exception:
        return
    def _h(c_sock, c_ip):
        try:
            c_sock.settimeout(3.5)
            data = recv_all(c_sock).decode("utf-8", errors="ignore")
            if data[:200].find('"FETCH_UPDATE"') >= 0:
                try: req = json.loads(data)
                except Exception: req = None
                if isinstance(req, dict) and req.get("command") == "FETCH_UPDATE":
                    serve_fetch_update(c_sock, req); return
            if data: handle_incoming(data, c_ip)
            rep = reply_for_student(data)
            if data[:200].find('"student_chat"') >= 0 and chat_ack(data): rep = json.dumps(dict(json.loads(rep), ack_host=TEACHER_COMP), ensure_ascii=False)
            c_sock.sendall(rep.encode("utf-8"))
        except Exception: pass
        finally:
            try: c_sock.close()
            except Exception: pass
    def _accept():
        while True:
            try:
                conn, addr = s.accept()
                threading.Thread(target=_h, args=(conn, addr[0]), daemon=True).start()
            except Exception:
                time.sleep(0.2)
    threading.Thread(target=_accept, daemon=True).start()

def _push_tcp(h, b):
    resp = tcp_exchange(h, b, 1.0)
    if resp: handle_incoming(resp, h)

# ---------- שידור מסך המורה: רק למחשבים שנבחרו, ורק התמונה האחרונה ----------
comp_addrs = {}            # מחשב -> {כתובת: מתי דיווח ממנה}
frame_pool = ThreadPoolExecutor(max_workers=40)      # נפרד מהפקודות: שידור ברשת איטית לא מעכב נעילה או הודעה
frame_lock = threading.Lock()
frame_now = {"id": 0, "raw": b""}
frame_busy, frame_got = set(), {}     # frame_got: כתובת -> (טביעת התמונה האחרונה שהגיעה, מתי)
FRAME_REPEAT = 6                      # תמונה שלא השתנתה נשלחת שוב רק פעם ב-6 שניות

def frame_hosts(targets):
    if not isinstance(targets, list) or "ALL" in targets: return set(known_student_hosts)
    out, now = set(), time.time()
    for c in targets:
        ips = {ip for ip, t in list(comp_addrs.get(c, {}).items()) if now - t < 120}
        out |= ips or {ip for ip in ((active_students.get(c) or {}).get("lan_ip"),) if _is_ipv4(ip)}
    return out

def _frame_push(h):
    while True:
        with frame_lock:
            fid, raw, sig = frame_now["id"], frame_now["raw"], frame_now.get("sig")
            got = frame_got.get(h)
            if not raw or h not in frame_now["hosts"] or (got and got[2] == fid): frame_busy.discard(h); return
        ok = tcp_exchange(h, raw, 1.0)
        with frame_lock: frame_got[h] = (sig if ok else None, time.time(), fid)
        if ok: handle_incoming(ok, h)

def offer_frame(payload, raw_bytes):
    """מחליף את התמונה הקודמת. מחשב שעוד מקבל את הקודמת יקבל אחריה ישר את האחרונה, בלי תור של תמונות ישנות."""
    sig, now, hosts = hash(payload.get("image_b64")), time.time(), frame_hosts(payload.get("targets"))
    with frame_lock:
        frame_now.update(id=frame_now["id"] + 1, raw=raw_bytes, sig=sig, hosts=hosts)
        go = [h for h in hosts if h not in frame_busy and not ((g := frame_got.get(h)) and g[0] == sig and now - g[1] < FRAME_REPEAT)]
        frame_busy.update(go)
    for h in go: frame_pool.submit(_frame_push, h)

def stop_frames():
    with frame_lock: frame_now["raw"] = b""; frame_got.clear()

def register_cmd(payload):
    """מיד בלחיצה, לפני התור: תלמיד שפונה אלינו עכשיו מקבל את הפקודה בתשובה, גם אם השליחה ברשת מתעכבת."""
    global last_cmd_json
    if payload.get("command") == "TEACHER_SCREEN_FRAME" or payload.get("_reg"): return
    last_cmd_json = json.dumps({k: v for k, v in payload.items() if k != "_lan_only"}, ensure_ascii=False)
    _remember_cmd(json.loads(last_cmd_json)); note_sent(payload)
    payload["_reg"] = 1

direct_pool = ThreadPoolExecutor(max_workers=24)       # למחשבים שנבחרו: לא מחכה בתור אחרי כתובות של מחשבים כבויים
cloud_pool = ThreadPoolExecutor(max_workers=4)
udp_pool = ThreadPoolExecutor(max_workers=1)

def target_hosts(targets):
    """כתובות המחשבים שנבחרו, אם כולם מוכרים. "כולם" = ריק."""
    if not isinstance(targets, list) or "ALL" in targets: return []
    out, now = [], time.time()
    for c in targets:
        ips = [ip for ip, t in list(comp_addrs.get(c, {}).items()) if now - t < 120]
        lip = (active_students.get(c) or {}).get("lan_ip", "")
        if _is_ipv4(lip) and not lip.startswith("127."): ips.append(lip)
        out += [ip for ip in ips if ip not in out]
    return out

def _udp_cmd(raw_bytes, hosts):
    for dst in hosts:
        try: udp_tx.sendto(raw_bytes, (dst, UDP_STUDENT_PORT))
        except Exception: pass

def command_tx_worker():
    while True:
        payload = cmd_tx_queue.get()
        register_cmd(payload); payload.pop("_reg", None)
        lan_only = bool(payload.pop("_lan_only", False))
        raw_str = json.dumps(payload, ensure_ascii=False)
        is_frame = payload.get("command") == "TEACHER_SCREEN_FRAME"
        if not is_frame and not lan_only: relay_to_peers(payload)
        raw_bytes = raw_str.encode("utf-8")
        if is_frame:
            if teacher_broadcasting: offer_frame(payload, raw_bytes)
            continue
        if payload.get("command") in ("STOP_TEACHER_BROADCAST", "START_TEACHER_BROADCAST"): stop_frames()
        first = target_hosts(payload.get("targets"))
        live = bool(first) and payload.get("command") == "REQUEST_SCREEN"      # חוזרת כל שנייה וחצי: רק למחשב עצמו, לא לכל הכתובות
        if len(raw_bytes) < 60000:
            _udp_cmd(raw_bytes, first)                       # כאן ולא ברקע: נעילה ושחרור צמודים יוצאים לפי הסדר
            if not live: udp_pool.submit(_udp_cmd, raw_bytes, (broadcast_targets() | set(known_student_hosts)) - set(first))
        for shost in first: direct_pool.submit(_push_tcp, shost, raw_bytes)
        for shost in list(known_student_hosts):
            if shost not in first and not live: push_pool.submit(_push_tcp, shost, raw_bytes)
        if not lan_only:
            cloud_pool.submit(cloud_post, "commands", payload)

def broadcast_cmd(payload, bypass_license=False):
    st, c0 = teacher_state(), payload.get("command")
    if not bypass_license and ((st == "suspended" and c0 not in SUSPEND_ALLOW) or (st == "limited" and c0 in LIMITED_BLOCK)):
        messagebox.showwarning("הפעולה חסומה", "מנהל המערכת " + ("השהה את תוכנת המורה במחשב הזה." if st == "suspended" else "הגביל את הפעולה הזו במחשב הזה.") + "\nלפרטים פנו למנהל המערכת.")
        return False
    if not bypass_license and payload.get("command") not in ("UNLOCK", "EXIT_EXAM", "STOP_TEACHER_BROADCAST", "OTA_UPDATE", "HIDE_PILL", "SHOW_PILL", "CLEAR_HELP", "PING_STUDENT", "UNASSIGN_CLASS", "CLEAR_CLASSES"):
        if not is_school_licensed():
            cur = LIC.current()
            messagebox.showwarning("רישיון לא פעיל", f"הרישיון של בית הספר אינו פעיל ({cur['reason']}).\nלא ניתן לשלוט במחשבי התלמידים עד להטמעת רישיון חדש (כפתור 🔑 רישיון).")
            return False
        tg = payload.get("targets")
        if isinstance(tg, list):
            lic = licensed_set()
            ok_t = [c for c in tg if c in lic]
            if tg and not ok_t:
                messagebox.showwarning("אין מושב", "המחשבים שנבחרו אינם כלולים במספר המושבים ברישיון.")
                return False
            payload["targets"] = ok_t
    if not bypass_license and c0 not in net.ANYWHERE and isinstance(payload.get("targets"), list) and "ALL" not in payload["targets"]:
        tg = payload["targets"]
        near = [c for c in tg if not off_school(c, active_students.get(c) or {})]       # מחוץ לבית הספר אין שליטה
        if tg and not near:
            if c0 != "REQUEST_SCREEN": messagebox.showinfo("לא בבית הספר", "המחשב לא מחובר לרשת של בית הספר, ולכן אי אפשר לשלוט בו." if len(tg) == 1 else "המחשבים שנבחרו לא מחוברים לרשת של בית הספר, ולכן אי אפשר לשלוט בהם.")
            return False
        payload["targets"] = near
    payload["net"] = core.net_id()
    payload["cmd_id"] = f"cmd-{int(time.time()*1000)}-{id(payload)%999}"
    payload["ts"] = time.time()
    payload["school_symbol"] = SCHOOL_SYMBOL
    payload["school_name"] = SCHOOL_NAME
    payload["teacher_ip"] = MY_TEACHER_IP
    payload["teacher_host"] = TEACHER_COMP
    if c0 in ("TEACHER_MSG", "EXAM_SITE_DENY"): payload["teacher_name"] = TEACHER_NAME      # התלמיד רואה ממי ההודעה ועונה רק לו
    note_pending_cls(payload); register_cmd(payload)
    try: cmd_tx_queue.put_nowait(payload)
    except Exception: pass
    return True

def note_site_request(comp, req):
    """מעדכן את הבקשה הפתוחה של התלמיד לפי הדיווח שלו (ביטל / נענה אצל מורה אחרת / המבחן נגמר = נעלמת)."""
    if not (isinstance(req, dict) and req.get("id") and ui.valid_url(str(req.get("url", "")))):
        exam_site_reqs.pop(comp, None); return
    if time.time() - answered_site_reqs.get(str(req["id"]), 0) < 15: return
    if str(req["id"]) not in logged_site_reqs:
        logged_site_reqs.add(str(req["id"]))
        incoming_chats.put(((active_students.get(comp) or {}).get("student_name") or comp, comp, "🌐 מבקש/ת לפתוח קישור במבחן: " + str(req["url"])[:200], False))
    if (exam_site_reqs.get(comp) or {}).get("id") != str(req["id"]): exam_site_reqs.pop(comp, None)     # בקשה חדשה נכנסת לסוף הרשימה
    exam_site_reqs[comp] = {"id": str(req["id"]), "url": str(req["url"])[:500], "note": str(req.get("note", ""))[:120]}

def answer_site_requests(comps, ok):
    """תשובה לתלמיד אחד או לכמה יחד, בפקודה אחת."""
    reqs = {c: exam_site_reqs[c] for c in comps if c in exam_site_reqs}
    if not reqs: return
    ids = [q["id"] for q in reqs.values()]
    if broadcast_cmd({"command": "EXAM_SITE_OK" if ok else "EXAM_SITE_DENY", "req_id": ids[0], "req_ids": ids, "targets": list(reqs)}):
        _site_answered(reqs)

def allow_site_for_all(comp):
    """האתר שהתלמיד ביקש נפתח לו, ומותר מעכשיו לכל מי שבמבחן (אצל השאר לא קופץ כלום – הקישור פשוט עובד)."""
    req = exam_site_reqs.get(comp)
    if not req: return
    tg = [c for c, i in list(active_students.items()) if i.get("exam_mode") and time.time() - i.get("last_seen", 0) < 60]
    if comp not in tg: tg.append(comp)
    if broadcast_cmd({"command": "EXAM_SITE_ALLOW", "url": req["url"], "targets": tg}):
        _site_answered({c: q for c, q in list(exam_site_reqs.items()) if q["url"] == req["url"]})

def _site_answered(reqs):
    for c, q in reqs.items():
        answered_site_reqs[q["id"]] = time.time()
        if (exam_site_reqs.get(c) or {}).get("id") == q["id"]: exam_site_reqs.pop(c, None)

HELP_FLOOD, HELP_FLOOD_SECS, HELP_MUTE = 6, 120, 300
help_seen, help_mute_until = {}, {}      # תלמיד -> {מזהה קריאה: מתי הגיעה} / עד מתי הקריאות שלו מושתקות
help_flood_lock = threading.Lock()

def help_muted(comp, tid):
    """מחשב ששולח קריאות בלי הפסקה (מקש לחוץ בגרסה ישנה, או הודעות ישנות שנערמו אצלו): יותר מ-6 קריאות שונות ב-2 דקות
    משתיקות אותו עד 5 דקות אחרי שזה נפסק. סוכן חדש שולח לכל היותר 3, כך שתלמיד רגיל לא מגיע לכאן."""
    now = time.time()
    with help_flood_lock:
        seen = {t: at for t, at in help_seen.get(comp, {}).items() if now - at < HELP_FLOOD_SECS}
        if tid: seen.setdefault(tid, now)
        help_seen[comp] = seen
        was = now < help_mute_until.get(comp, 0)
        if tid and len(seen) > HELP_FLOOD: help_mute_until[comp] = now + HELP_MUTE
        muted = now < help_mute_until.get(comp, 0)
    if muted and not was:
        sticky_help_active.pop(comp, None)
        if comp in active_students: active_students[comp].update(help_requested=False, help_ticket_id="", help_now=False)
        incoming_chats.put(((active_students.get(comp) or {}).get("student_name") or comp, comp, "⏳ המחשב שולח קריאות עזרה בלי הפסקה. הקריאות ממנו מושתקות עד 5 דקות אחרי שזה ייפסק", True))
    return muted

def help_is_mine(comp):
    """האם קריאת העזרה של התלמיד שייכת לכיתה שנבחרה למעלה. None = עוד לא ידוע (התלמיד עוד לא דיווח באיזו כיתה הוא).
    תלמיד בלי כיתה מוצג לכל מורה, כדי שהקריאה שלו לא תלך לאיבוד. כך גם כשלא נבחרה כיתה."""
    k = norm_class(CURRENT_CLASS[0])
    if not k: return True
    i = active_students.get(comp) or {}
    if i.get("no_report") and time.time() - i.get("last_seen", 0) < 10: return None
    cl = i.get("classes") or []
    return not cl or any(norm_class(x) == k for x in cl)

def my_help_calls():
    """הקריאות הפתוחות של הכיתה שלי. קריאה מכיתה אחרת נשמרת בשקט ותוצג אם עוברים לכיתה הזו,
    ונמחקת כשהתלמיד כבר לא מבקש עזרה (המורה שלו טיפל) או שהמחשב נותק."""
    mine = []
    for c in list(sticky_help_active):
        m = help_is_mine(c)
        if m: mine.append(c)
        elif m is False:
            i = active_students.get(c) or {}
            if not i.get("help_now", True) or time.time() - i.get("last_seen", 0) > 120:
                sticky_help_active.pop(c, None)
                if c in active_students: active_students[c].update(help_requested=False, help_ticket_id="")
    return mine

def clear_student_help_immediately(comp_list):
    for c in comp_list:
        old_tid = sticky_help_active.pop(c, None)
        if old_tid: dismissed_help_tickets.add(old_tid)
        if c in active_students:
            tid2 = active_students[c].get("help_ticket_id", "")
            if tid2: dismissed_help_tickets.add(tid2)
            active_students[c]["help_requested"] = False
            active_students[c]["help_ticket_id"] = ""
    broadcast_cmd({"command": "CLEAR_HELP", "targets": comp_list}, bypass_license=True)

def veyon_mesh_discovery_loop():
    """גילוי + סקר מחשבים. המורה תמיד יוזם: עובד גם כש-Wi-Fi לא יכול ליזום אל הרשת הקווית."""
    cycle = 0
    while True:
        try:
            ping = json.dumps({"command": "PING_STUDENT", "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "ts": time.time()}).encode("utf-8")
            arp_ips = set()
            try:
                out = subprocess.check_output("arp -a", shell=True, stderr=subprocess.DEVNULL, creationflags=NO_WIN).decode("utf-8", errors="ignore")
                for ip in re.findall(r"(?:10|172|192)\.\d+\.\d+\.\d+", out):
                    if not ip.endswith(".255") and not ip.endswith(".0") and ip != MY_TEACHER_IP: arp_ips.add(ip)
            except Exception: pass

            known = list(known_student_hosts)
            for dst in broadcast_targets() | set(known):
                try: udp_tx.sendto(ping, (dst, UDP_STUDENT_PORT))
                except Exception: pass

            futs = [scan_pool.submit(poll_host, h, ping, 0.8) for h in known]
            futs += [scan_pool.submit(poll_host, h, ping, 0.4, False) for h in arp_ips if h not in known_student_hosts]
            for f in futs:
                try: f.result(timeout=8)
                except Exception: pass

            if cycle < 8 or cycle % 6 == 0 or discover_now.is_set():
                if discover_now.is_set():
                    scan_info["cursor"] = 0
                targets = [t for t in build_scan_targets() if t not in known_student_hosts]
                n = len(targets); scan_info["targets"] = n
                found_before = len(known_student_hosts)
                if n:
                    chunk = min(n, 1024)
                    start = scan_info["cursor"] % n
                    batch = (targets + targets)[start:start + chunk]
                    scan_info["cursor"] = (start + chunk) % n
                    fs = [scan_pool.submit(poll_host, h, ping, 0.35, False) for h in batch]
                    for f in fs:
                        try: f.result(timeout=12)
                        except Exception: pass
                discover_now.clear()
                new_found = len(known_student_hosts) - found_before
                scan_info["msg"] = f"נסרקו {min(n,1024) if n else 0}/{n} כתובות" + (f" · נמצאו {new_found} חדשים" if new_found > 0 else "")
        except Exception:
            pass
        cycle += 1
        time.sleep(2.5)

def patient_connect_pass():
    """סיבוב אחד בשיטה של Veyon, על כל כתובת שלא ענתה לאחרונה: כמה שניות המתנה, בפורט שלנו ובפורט של Veyon."""
    now = time.time()
    todo = [h for h in list(dict.fromkeys(list(known_student_hosts) + build_scan_targets())) if now - host_ok.get(h, 0) > 60]
    patient_info["n"] = len(todo)
    if not todo: patient_info["t"] = now; return
    cur = patient_info.get("cursor", 0) % len(todo); todo = (todo[cur:] + todo[:cur])[:1024]
    patient_info["cursor"] = cur + len(todo)
    ping = json.dumps({"command": "PING_STUDENT", "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "ts": now}).encode("utf-8")
    def _try(ip, port):
        if port == CTRL_PORT: host_port.pop(ip, None)
        else: host_port[ip] = port
        # מחשב שעונה מהר הוא מחשב רגיל. המתנה ארוכה רק למי שבאמת צריך אותה, כדי שמחשב שנכבה לא יעכב את האחרים
        patient_hosts.pop(ip, None)
        if poll_host(ip, ping, 0.8, False): return True
        if poll_host(ip, ping, net.PATIENT_TIMEOUT, False): patient_hosts[ip] = time.time(); return True
        host_port.pop(ip, None)
    def _opened(ip, port, sock):
        def _w():
            try:
                veyon = port == net.VEYON_PORT and net.is_veyon(sock)
            finally: sock.close()
            if veyon: veyon_seen[ip] = time.time()
            # הפורט הרגיל קודם: בנוסף נפנה רק אם הוא לא ענה
            elif port == CTRL_PORT or time.time() - host_ok.get(ip, 0) > 60: _try(ip, port)
        patient_pool.submit(_w)
    net.probe([(h, CTRL_PORT) for h in todo], _opened)
    time.sleep(1.0)
    net.probe([(h, net.VEYON_PORT) for h in todo if now - host_ok.get(h, 0) > 60 and now - veyon_seen.get(h, 0) > 600], _opened)
    patient_info["t"] = time.time()

def patient_connect_loop():
    """רץ לצד הסריקה המהירה ולא מאט אותה."""
    n = 0
    time.sleep(6)
    while True:
        try: patient_connect_pass()
        except Exception: pass
        n += 1
        patient_now.wait(15 if n < 4 else 120); patient_now.clear()

def cloud_hello_loop():
    """"אני כאן" בענן, פעם ב-4 דקות: תלמיד ברשת אחרת לומד מזה את כתובת המורה ופונה אליה בעצמו, כמו תלמיד קווי.
    נשלח לחדר הפתוח, כי תלמיד שעוד לא קיבל מפתח קורא רק אותו. כל גרסאות הסוכן כבר מבינות את ההודעה."""
    while True:
        try:
            if SCHOOL_SYMBOL and _is_ipv4(MY_TEACHER_IP) and not MY_TEACHER_IP.startswith(("127.", "169.254.")):
                _ntfy_post(current_cloud_room("commands"), wrap_cloud_msg({"command": "PING_STUDENT", "teacher_ip": MY_TEACHER_IP, "school_symbol": SCHOOL_SYMBOL, "net": core.net_id(), "ts": time.time()}))
        except Exception: pass
        time.sleep(240)

def _poll_rooms(rooms):
    url = core.cloud_poll_url(rooms, "100s")          # בקשה אחת לכל החדרים
    return core.cloud_urlopen(urllib.request.Request(url, headers=PLAIN_HEADERS), timeout=4.5, context=_ssl_ctx).read().decode("utf-8", errors="ignore").splitlines()

def admin_backlog_poll():
    """בכניסה: הודעות מהאדמין למורים מחצי השעה האחרונה, למקרה שהתוכנה הייתה סגורה כשנשלחו.
    רק הודעות למורים – פקודה ישנה לתלמידים (כמו שחרור נעילה) לא מבוצעת באיחור."""
    K = CK.key(); w = int(time.time() // 600)
    sec = [core.secret_room(K, SCHOOL_SYMBOL, "telemetry", w - b) for b in range(4)] if K else []
    rooms = sec + [current_cloud_room("telemetry", b) for b in range(4)]
    body = core.cloud_urlopen(urllib.request.Request(core.cloud_poll_url(rooms, "30m"), headers=PLAIN_HEADERS), timeout=10, context=_ssl_ctx).read()
    for ln in body.decode("utf-8", errors="ignore").splitlines():
        if '"ADMIN_CMD"' not in ln and "ICAD_ENC:" not in ln: continue
        try: ev = json.loads(ln)
        except Exception: continue
        msg, room = ev.get("message", "") or "", ev.get("topic", "")
        if room in sec:
            if not msg.startswith("ICAD_ENC:"): continue
            pt, _n = core.open_sealed(K, msg, room)
            m = pt.decode("utf-8", errors="ignore") if pt else None
        else:
            if K: continue                                   # יש מפתח: מהאדמין מתקבל רק מוצפן
            m = unwrap_cloud_msg(msg)
        if not m or '"ADMIN_CMD"' not in m: continue
        try:
            p = json.loads(m)
            if p.get("role") == "teachers": handle_admin_cmd(p)
        except Exception: pass

_cloud_seen, _cloud_rx_lock = set(), threading.Lock()

def _cloud_line(ln, K, sec, live=False):
    """הודעה אחת מחדר הדיווחים, מהסקר (live=False) או מהערוץ המהיר."""
    if not ln.strip(): return
    ev = json.loads(ln)
    eid = ev.get("id")
    with _cloud_rx_lock:
        if not eid or eid in _cloud_seen: return
        if len(_cloud_seen) > 4000: _cloud_seen.clear()
        _cloud_seen.add(eid)
    msg, room = ev.get("message", "") or "", ev.get("topic", "")
    if room in sec:
        if not msg.startswith("ICAD_ENC:"): return
        pt, _n = core.open_sealed(K, msg, room)
        m = pt.decode("utf-8", errors="ignore") if pt else None
    else:
        m = unwrap_cloud_msg(msg)
    if not m: return
    cloud_state["rx"] += 1
    if '"ADMIN_CMD"' in m:                         # פקודה מהאדמין (שחרור נעילה / הודעה)
        if K and room not in sec: return             # יש מפתח: מהאדמין מתקבל רק מוצפן
        try: handle_admin_cmd(json.loads(m))
        except Exception: pass
        return
    handle_incoming(m, lane=live)
    if live and '"student_chat"' in m:
        ack = chat_ack(m)
        if ack: lane_publish("commands", dict(ack, targets=[json.loads(m).get("computer")]))

def cloud_telemetry_poll_loop():
    """תלמידים שמדווחים לענן (למשל כשאינם ברשת של המורה). פעם בדקה, בבקשה אחת – כדי לא לחרוג ממכסת הענן."""
    try: admin_backlog_poll()
    except Exception as e: cloud_state["err"] = str(e)[:90]
    while True:
        K = CK.key()
        sec = secret_rooms("telemetry")
        try:
            lines = _poll_rooms(sec + cloud_rooms("telemetry"))
            cloud_state["poll_ok"] = time.time()
            for ln in lines: _cloud_line(ln, K, sec)
        except Exception as e:
            cloud_state["err"] = str(e)[:90]
        time.sleep(60)

# ---------- הערוץ המהיר: תלמידים שהרשת לא מעבירה אליהם. הפקודות עצמן יוצאות כרגיל ב-cloud_post, והממסר מוסר אותן מיד ----------
lane = None
LANE_SECS = 75             # תלמיד בערוץ מדווח פעם ב-25 שניות, לכן הוא נחשב מחובר קצת יותר זמן

def lane_publish(suffix, payload):
    """הודעה חיה שלא נשמרת בענן. אותם כללי הצפנה כמו cloud_post."""
    if lane is None or not lane.up or not SCHOOL_SYMBOL: return
    try:
        K = CK.key()
        if K:
            room = core.secret_room(K, SCHOOL_SYMBOL, suffix, int(core.cloud_time() // 600))
            lane.publish(room, core.seal(K, json.dumps(payload, ensure_ascii=False).encode("utf-8"), room))
        if not K or payload.get("command") == "PING_STUDENT" or students_without_key():
            lane.publish(current_cloud_room(suffix), wrap_cloud_msg(payload).decode("utf-8"))
    except Exception: pass

def _lane_lines(lines):
    K, sec = CK.key(), secret_rooms("telemetry")
    for ln in lines:
        try: _cloud_line(ln, K, sec, live=True)
        except Exception: pass

_lane_hello = threading.Event()

def lane_hello_loop():
    """"אני מקשיבה", פעם בחצי דקה: רק אז התלמידים שולחים דיווחים חיים."""
    while True:
        if _is_ipv4(MY_TEACHER_IP):
            lane_publish("commands", {"command": "PING_STUDENT", "lane": 1, "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "net": core.net_id(), "ts": time.time()})
        _lane_hello.wait(30); _lane_hello.clear()

def start_lane():
    global lane
    lane = icad_lane.Lane(lambda: core.relay_bases()[0], lambda: secret_rooms("telemetry") + cloud_rooms("telemetry") if SCHOOL_SYMBOL else [], _lane_lines,
                          want=lambda: bool(SCHOOL_SYMBOL), on_open=_lane_hello.set, ctx=_ssl_ctx, headers=PLAIN_HEADERS, on_net=core.note_net).start()
    threading.Thread(target=lane_hello_loop, daemon=True).start()

school_nets = net.SchoolNets()

def off_school(comp, inf):
    """"phone" / "other" כשהתלמיד יצא מרשת בית הספר, "home" כשהוא ברשת אחרת ולא היה היום בבית הספר, אחרת "". מי שמגיע אלינו ישירות נמצא ברשת, לא משנה מה הכתובת שלו."""
    now = time.time()
    if now - inf.get("direct_seen", 0) < 60 or now - inf.get("last_seen", 0) > 660: return ""      # 660: בלי הערוץ המהיר יש דיווח רק פעם ב-10 דקות
    own = {net.net_family(MY_TEACHER_IP)} | {net.net_family(n.split("/")[0]) for n in net_cfg["manual"]}
    return school_nets.where(comp, inf.get("lan_ip"), own, core.net_id(), inf.get("net", ""))

def is_online(i, secs):
    """דיווח בתוך secs שניות. מי שמדווח רק בערוץ המהיר מדווח לעיתים רחוקות יותר."""
    ago = time.time() - i.get("last_seen", 0)
    return ago < secs or (ago < LANE_SECS and i.get("lane_seen", 0) >= i.get("last_seen", 0) - 1)

# ---------- פקודות מהאדמין: מגיעות בענן (כל דקה) ומועברות לתלמידים ברשת המקומית ----------
# הודעות שכבר הוצגו נשמרות בקובץ, כדי שהודעה לא תקפוץ שוב אחרי פתיחה מחדש של התוכנה
ADMIN_SEEN_FILE = os.path.join(TDATA_DIR, "admin_seen.json")
_admin_seen = set(str(x) for x in (_load_json(ADMIN_SEEN_FILE, []) or [])[-500:] if isinstance(x, (str, int)))

def save_admin_seen():
    try:
        tmp = ADMIN_SEEN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(list(_admin_seen)[-500:], f)
        os.replace(tmp, ADMIN_SEEN_FILE)
    except Exception: pass

def show_admin_msg(text):
    try:
        text, link = core.split_link(text)
        w = tk.Toplevel(app); w.title("הודעה מהנהלת המערכת"); w.attributes("-topmost", True); w.configure(bg="#fff")
        tk.Label(w, text="📢 הודעה מהנהלת המערכת", font=("Segoe UI", 14, "bold"), bg="#fff", fg="#0f172a").pack(padx=24, pady=(18, 6))
        if text: tk.Label(w, text=text, font=("Segoe UI", 12), bg="#fff", fg="#1e293b", wraplength=460, justify="right").pack(padx=24, pady=6)
        if link:
            tk.Button(w, text=core.link_label(link), font=("Segoe UI", 12, "bold"), bg="#0284c7", fg="white", activebackground="#0369a1", activeforeground="white",
                      bd=0, padx=20, pady=6, cursor="hand2", command=lambda: webbrowser.open(link)).pack(padx=24, pady=8)
        tk.Button(w, text="אישור", font=("Segoe UI", 11), command=w.destroy, width=10).pack(pady=(6, 18))
        w.lift(); w.focus_force()
    except Exception: pass

def handle_admin_cmd(p):
    if p.get("command") != "ADMIN_CMD" or not core.admin_cmd_ok(p, _admin_seen, SCHOOL_SYMBOL): return
    save_admin_seen()
    role, act, scope = p.get("role"), p.get("action"), p.get("scope") or {}
    text = str(p.get("text") or "").strip()[:500]
    if role == "teachers":
        if act == "MSG" and text and core.admin_match(scope, TEACHER_COMP, []):
            app.after(0, lambda: show_admin_msg(text))
        elif act == "UPDATE" and core.admin_match(scope, TEACHER_COMP, []):
            threading.Thread(target=admin_update, daemon=True).start()
        elif act == "UPDATE_AT" and core.admin_match(scope, TEACHER_COMP, []):       # שם נפרד: הגרסה הקודמת מבינה UPDATE כ"עכשיו"
            try: at = float(p.get("at"))
            except Exception: return
            threading.Thread(target=admin_update, args=(at,), daemon=True).start()
        return
    if role != "students": return
    lvl = scope.get("level")
    if lvl == "school": tg = ["ALL"]
    elif lvl == "computer": tg = [str(c) for c in (scope.get("values") or [])][:200]
    else: tg = [c for c, i in list(active_students.items()) if core.admin_match(scope, c, i.get("classes"))]
    if not tg: return
    base = {"targets": tg, "cmd_id": "adm_" + str(p.get("id")), "ts": time.time(), "from_admin": True, "school_symbol": SCHOOL_SYMBOL}
    if act == "UNLOCK": cmd_tx_queue.put(dict(base, command="UNLOCK"))
    elif act == "MSG" and text: cmd_tx_queue.put(dict(base, command="TEACHER_MSG", text="📢 הודעה מהנהלה: " + text))

# ---------- מדידת שימוש (נשלח לאדמין) ----------
# לכל יום: m = שניות שהתוכנה פתוחה, s = שניות עם תלמידים מחוברים, c = {כיתה: [שניות עם תלמידים, מקסימום תלמידים]}
CURRENT_CLASS = [""]
usage_lock = threading.Lock()
_usage = {"sym": None, "days": {}}

def _usage_file():
    return os.path.join(TDATA_DIR, f"usage_{SCHOOL_SYMBOL}.json")

def usage_tick(dt):
    with usage_lock:
        if _usage["sym"] != SCHOOL_SYMBOL:
            d = _load_json(_usage_file(), {})
            _usage["days"] = d if isinstance(d, dict) else {}
            _usage["sym"] = SCHOOL_SYMBOL
        day = time.strftime("%Y-%m-%d")
        rec = _usage["days"].setdefault(day, {"m": 0, "s": 0, "c": {}})
        rec["m"] += dt
        now = time.time()
        online = [i for i in list(active_students.values()) if is_online(i, 25)]
        if online: rec["s"] += dt
        cls = CURRENT_CLASS[0]
        n = sum(1 for i in online if cls in (i.get("classes") or []))
        if cls and n:
            cr = rec["c"].setdefault(cls[:30], [0, 0]); cr[0] += dt; cr[1] = max(cr[1], n)
        for k in sorted(_usage["days"])[:-45]: _usage["days"].pop(k, None)

def usage_save():
    with usage_lock:
        try: open(_usage_file(), "w", encoding="utf-8").write(json.dumps(_usage["days"], ensure_ascii=False))
        except Exception: pass

def usage_packet():
    """14 הימים האחרונים בדקות, קומפקטי (הודעת ענן מוגבלת ל-4KB)."""
    with usage_lock:
        days = {}
        for k in sorted(_usage["days"])[-14:]:
            r = _usage["days"][k]
            days[k] = {"m": round(r["m"] / 60), "s": round(r["s"] / 60), "c": {c: [round(v[0] / 60), v[1]] for c, v in list(r["c"].items())[:6]}}
    pkt = {"type": "usage", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL, "teacher_name": TEACHER_NAME, "days": days, "ts": time.time()}
    while len(days) > 1 and cloud_too_big(pkt): days.pop(min(days))
    return pkt

def seats_packets():
    """זמן התחברות ראשון ואחרון של כל מושב, במנות קטנות."""
    with seat_lock: items = sorted((c, int(v["ts"]), int(v["seen"])) for c, v in seats.items())
    for i in range(0, len(items), 40):
        yield {"type": "seats", "role": "teacher", "computer": TEACHER_COMP, "school_symbol": SCHOOL_SYMBOL,
               "seats": {c: [a, b] for c, a, b in items[i:i + 40]}, "ts": time.time()}

def teacher_heartbeat_loop():
    last_tick = time.time(); last_report = 0.0
    while True:
        try:
            now = time.time(); usage_tick(min(90.0, max(0.0, now - last_tick))); last_tick = now
            if now - last_report > 600 and SCHOOL_SYMBOL:
                last_report = now; usage_save()
                cloud_post("telemetry", usage_packet())
                for pk in seats_packets(): cloud_post("telemetry", pk)
        except Exception: pass
        try:
            pkt = {
                "type": "telemetry", "role": "teacher", "computer": TEACHER_COMP,
                "teacher_ip": MY_TEACHER_IP, "teacher_host": TEACHER_COMP,
                "school_symbol": SCHOOL_SYMBOL, "school_name": SCHOOL_NAME, "teacher_name": TEACHER_NAME,
                "tpub": XPUB, "kid": CK.kid(),
                "version": TEACHER_VERSION, "connected_students": list(active_students.keys()), "ts": time.time()
            }
            try: ensure_teacher_seat()
            except Exception: pass
            _u, _c = lic_usage()
            pkt.update({"lic_id": _c["id"], "lic_seats": _c["seats"], "lic_used": _u, "lic_serial": _c["serial"], "lic_expires": _c["expires"],
                        "seat_list": sorted(licensed_set()), "lic_overflow": lic_overflow()})
            # מצב הכיתה לדשבורד באדמין (מספרים בלבד, בלי תמונות)
            _now = time.time(); _on = [i for i in list(active_students.values()) if _now - i.get("last_seen", 0) < 60]
            pkt["tstate"] = teacher_state()
            pkt.update({"st_locked": sum(1 for i in _on if i.get("is_locked")), "st_exam": sum(1 for i in _on if i.get("exam_mode")),
                        "st_help": sum(1 for i in _on if i.get("help_requested")), "cur_class": str(CURRENT_CLASS[0] or "")[:30],
                        "classes": sorted({str(c)[:24] for c in school_class_names() + list(classes_list or []) if str(c).strip()})[:60]})
            # הודעת ענן מעל 4KB הופכת לקובץ מצורף שלא נקרא: מקצרים (רשימת המושבים המלאה נשלחת גם בחבילות "seats")
            if cloud_too_big(pkt): pkt["classes"] = pkt["classes"][:15]
            if cloud_too_big(pkt):
                now_ = time.time()
                pkt["connected_students"] = [c for c, i in list(active_students.items()) if now_ - i.get("last_seen", 0) < 60][:120]
                if cloud_too_big(pkt): pkt["seat_list"] = []
                if cloud_too_big(pkt): pkt["connected_students"] = pkt["connected_students"][:40]
            cloud_post("telemetry", pkt)
        except Exception: pass
        time.sleep(60.0)       # דיווח לאדמין פעם בדקה – העבודה בכיתה ברשת המקומית לא תלויה בזה

def class_registry_share_loop():
    """משתף את רישום הכיתות עם שאר המורים: ברשת המקומית כל דקה (ומיד אחרי שינוי), בענן אחרי שינוי ופעם ב-10 דקות."""
    last_cloud = 0.0
    while True:
        changed = CLASS_REG_SHARE.wait(30); CLASS_REG_SHARE.clear()
        try:
            if not SCHOOL_SYMBOL: continue          # נשלח גם בלי כיתות: משמש גם כ"אני כאן" לשאר המורים ברשת
            pkt = class_registry_packet()
            raw = json.dumps(pkt, ensure_ascii=False).encode("utf-8")
            for dst in broadcast_targets():
                try: udp_tx.sendto(raw, (dst, UDP_TEACHER_PORT))
                except Exception: pass
            if changed or time.time() - last_cloud > 600:
                last_cloud = time.time(); cloud_post("telemetry", pkt)
        except Exception: pass

def capture_teacher_screen_b64():
    if not HAS_PIL: return ""
    try:
        img = ImageGrab.grab().resize((760, 428), Image.Resampling.BILINEAR)
        img = img.convert("RGB").quantize(256, dither=Image.Dither.NONE)      # 256 צבעים: בערך שליש מהגודל, וגם תוכנת תלמיד ישנה יודעת להציג
        buf = io.BytesIO(); img.save(buf, format="PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception: return ""

def handle_incoming(raw_str, sender_ip=None, lane=False):
    global teacher_broadcasting
    try: payload = json.loads(raw_str)
    except Exception: return
    if not isinstance(payload, dict): return

    if payload.get("command") == "LICENSE_STATE": return       # פרוטוקול ישן
    if payload.get("command") == "LICENSE_TOKEN":
        ok, _ = LIC.offer(payload.get("token", ""))
        return
    if payload.get("command") == "KEY_GRANT":
        if isinstance(payload.get("blob"), dict): accept_key_grants([payload["blob"]])
        return
    if payload.get("command") == "SCHOOL_KEY": return
    if payload.get("command") == "TEACHER_STATE":
        if isinstance(payload.get("blob"), dict): apply_teacher_state(payload["blob"])
        return
    if payload.get("command") == "SEAT_RELEASE":
        if isinstance(payload.get("blob"), dict): apply_seat_release(payload["blob"])
        return
    if payload.get("command") == "OTA_UPDATE":
        if payload.get("target_role") in ("teacher", "both") and str(payload.get("school_symbol") or SCHOOL_SYMBOL) == str(SCHOOL_SYMBOL):
            threading.Thread(target=check_updates, daemon=True).start()
        return

    if payload.get("school_symbol") and str(payload.get("school_symbol")) != str(SCHOOL_SYMBOL):
        return

    if payload.get("role") == "teacher" and payload.get("type") in ("class_registry", "peer_cmd", "peer_chat", "peer_tel"):
        if payload.get("computer") == TEACHER_COMP or not SCHOOL_SYMBOL or str(payload.get("school_symbol")) != str(SCHOOL_SYMBOL): return
        pip = sender_ip or str(payload.get("ip") or "")        # גם מהענן: המורה מצרפת את הכתובת שלה ברשת
        if pip and pip != MY_TEACHER_IP and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", pip): peer_teachers[pip] = time.time()
        if payload.get("type") == "peer_cmd":
            c = payload.get("cmd")
            if isinstance(c, dict) and c.get("command") and c.get("command") != "TEACHER_SCREEN_FRAME": _remember_cmd(c)
            return
        if payload.get("type") == "peer_chat":      # תגובת תלמיד שהגיעה למורה אחר. מוצגת רק אם היא מיועדת אליי
            t = payload.get("chat")
            if isinstance(t, dict) and t.get("type") == "student_chat" and t.get("to_teacher") == TEACHER_COMP:
                handle_incoming(json.dumps(t, ensure_ascii=False), None)
                ack = chat_ack(json.dumps(t))              # אישור ישר לתלמיד, כדי שיפסיק לשלוח שוב
                if ack and _is_ipv4(t.get("lan_ip")):
                    try: udp_tx.sendto(json.dumps(ack).encode("utf-8"), (t["lan_ip"], UDP_STUDENT_PORT))
                    except Exception: pass
            return
        if payload.get("type") == "peer_tel":       # דיווח של תלמיד שמורה אחרת קיבלה – כך כל המורות רואות את כל התלמידים ואת השיוכים שלהם
            t = payload.get("tel")
            if isinstance(t, dict) and t.get("type") == "telemetry" and t.get("computer"):
                t["_via_peer"] = True
                handle_incoming(json.dumps(t, ensure_ascii=False), None)
            return
    if payload.get("type") == "class_registry":     # כיתות שמורה אחר בבית הספר פתח / מחק
        if SCHOOL_SYMBOL and str(payload.get("school_symbol")) == str(SCHOOL_SYMBOL) and payload.get("computer") != TEACHER_COMP and isinstance(payload.get("creg"), dict):
            merge_class_registry(payload["creg"])
        return

    ptype, comp = payload.get("type"), payload.get("computer")
    if not comp or payload.get("role") == "teacher": return

    # דיווח דרך מורה אחרת נחוץ רק כשהתלמיד לא מגיע אליי ישירות (הדיווח הישיר טרי ומלא יותר)
    via_peer = bool(payload.pop("_via_peer", False))
    if ptype == "telemetry" and (via_peer or sender_ip): note_twin(comp, str(payload.get("hw") or ""), sender_ip or payload.get("lan_ip"))
    if (via_peer or (lane and ptype == "telemetry")) and time.time() - (active_students.get(comp) or {}).get("direct_seen", 0) < 15: return

    # למידת רשתות: כל תלמיד שנראה (בכל ערוץ) מוסיף את כתובתו ואת תת-הרשת שלו לסריקה
    for ip in (sender_ip, payload.get("lan_ip")):
        if ip: add_known_host(ip)

    if ptype == "telemetry":
        if sender_ip: comp_addrs.setdefault(comp, {})[sender_ip] = time.time()
        if not via_peer: note_site_request(comp, payload.get("exam_req") if payload.get("exam_mode") else None)      # בקשת קישור מוצגת אצל המורה שקיבלה אותה מהתלמיד
        inc_tid = str(payload.get("help_ticket_id", ""))
        inc_hlp = bool(payload.get("help_requested", False))
        if help_muted(comp, inc_tid if inc_hlp else ""): inc_hlp = False

        if inc_hlp and inc_tid and inc_tid not in dismissed_help_tickets:
            sticky_help_active[comp] = inc_tid
        elif via_peer and not inc_hlp: sticky_help_active.pop(comp, None)      # הודעת הביטול הגיעה רק למורה האחרת

        is_hlp_now = comp in sticky_help_active
        cur_tid_now = sticky_help_active.get(comp, "")

        st_nm = payload.get("student_name") or comp
        prev = active_students.get(comp, {})
        new_thumb = payload.get("thumb_b64", "") or prev.get("thumb_b64", "")
        diag = {k: prev[k] for k in ("rx", "rx_seen", "skew", "direct_seen", "lane_seen", "thumb_seen") if k in prev}
        if payload.get("thumb_b64"): diag["thumb_seen"] = time.time()
        school_nets.note(comp, sender_ip or payload.get("lan_ip"), bool(sender_ip or via_peer))
        if lane: diag["lane_seen"] = time.time()
        if sender_ip: diag["direct_seen"] = time.time()
        if sender_ip or via_peer or lane:            # ברשת המקומית או בערוץ המהיר: הדיווח טרי – אפשר לבדוק שעון ופקודות שהגיעו
            try: diag["skew"] = float(payload.get("ts")) - time.time()
            except Exception: pass
            lock_book.seen(comp, payload)
            if isinstance(payload.get("rx"), list): diag["rx"] = [str(x) for x in payload["rx"]][-8:]; diag["rx_seen"] = time.time()
        active_students[comp] = {
            "version": payload.get("version", "0"), "classes": apply_pending_cls(comp, payload.get("classes", [])),
            "net_type": payload.get("net_type", "קווי"),
            "lan_ip": payload.get("lan_ip") or sender_ip or prev.get("lan_ip", ""),
            "student_name": st_nm,
            "name_locked": payload.get("name_locked", False),
            "help_requested": is_hlp_now,
            "help_ticket_id": cur_tid_now, "help_now": inc_hlp,
            "battery": payload.get("battery", 100),
            "active_window": payload.get("active_window", "שולחן עבודה"),
            "is_locked": payload.get("is_locked", False), "exam_mode": payload.get("exam_mode", False),
            "thumb_b64": new_thumb, "last_seen": time.time(), "kid": str(payload.get("kid", "") or ""),
            "lic_valid": payload.get("lic_valid"), "port2": str(payload.get("port2") or ""), "net": str(payload.get("net") or ""), "power_err": str(payload.get("power_err") or ""), **diag
        }
        try:
            if not via_peer or isinstance(payload.get("lic_mark"), dict): note_seat(comp, payload)      # דרך מורה אחרת: רק מושב שכבר סומן
        except Exception: pass
        if sender_ip and not via_peer:
            try: forward_tel_to_peers(comp, payload)
            except Exception: pass
        if sender_ip:
            try: share_key_lan(comp, sender_ip, str(payload.get("kid", "") or ""))
            except Exception: pass
    elif ptype == "student_chat":
        mid = payload.get("msg_id")
        to = str(payload.get("to_teacher") or "")
        if mid and mid in seen_msg_ids:
            if to and to != TEACHER_COMP and sender_ip: forward_chat_to_peers(payload)      # התלמיד שולח שוב = המורה שלו עוד לא אישר
            return
        if mid: seen_msg_ids.add(mid)
        if to and to != TEACHER_COMP:                # התלמיד ענה להודעה של מורה אחר
            if sender_ip: forward_chat_to_peers(payload)
            return
        st_nm = payload.get("student_name") or comp
        txt = payload.get("text", "")
        to_name = str(payload.get("to_name") or "")
        if to and to_name and to_name != TEACHER_NAME[:30]: txt = f"(תגובה ל{to_name}) {txt}"      # מורה אחר התחבר בינתיים באותו מחשב
        tid = str(payload.get("help_ticket_id", f"HT-{comp}-{int(time.time()*1000)}"))
        if str(mid or "").startswith(("HELP-", "UNHELP-")) and help_muted(comp, tid if str(mid).startswith("HELP-") else ""): return
        if mid and str(mid).startswith("HELP-"):
            if tid not in dismissed_help_tickets:
                sticky_help_active[comp] = tid
                if comp not in active_students:
                    active_students[comp] = {"version": "0", "classes": [], "net_type": "קווי", "lan_ip": payload.get("lan_ip") or sender_ip or "", "student_name": st_nm, "name_locked": False, "help_requested": True, "help_ticket_id": tid, "battery": 100, "active_window": "", "is_locked": False, "exam_mode": False, "thumb_b64": "", "last_seen": time.time(), "no_report": True}
                else:
                    active_students[comp]["help_requested"] = True
                    active_students[comp]["help_ticket_id"] = tid
                    active_students[comp]["help_now"] = True
        elif mid and str(mid).startswith("UNHELP-"):
            old_tid = sticky_help_active.pop(comp, None)
            if old_tid: dismissed_help_tickets.add(old_tid)
            if comp in active_students:
                tid2 = active_students[comp].get("help_ticket_id", "")
                if tid2: dismissed_help_tickets.add(tid2)
                active_students[comp]["help_requested"] = False
                active_students[comp]["help_ticket_id"] = ""
        incoming_chats.put((st_nm, comp, txt, str(mid or "").startswith(("HELP-", "UNHELP-", "HBLOCK-"))))
    elif ptype == "screen_frame": live_frames[comp] = payload.get("image_b64", "")

def udp_listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("0.0.0.0", UDP_TEACHER_PORT))
        while True:
            d, a = s.recvfrom(65500)
            try:
                txt = d.decode("utf-8")
                handle_incoming(txt, a[0])
                # עונים לתלמיד לכתובת ולפורט שמהם שלח: תשובה עוברת את חומת האש שלו גם כשאי אפשר לפנות אליו ישירות
                if txt[:200].find('"student_chat"') >= 0 and txt[:200].find('"peer_chat"') < 0:
                    ack = chat_ack(txt)
                    if ack: s.sendto(json.dumps(ack).encode("utf-8"), a)
                elif txt[:300].find('"telemetry"') >= 0 and txt[:300].find('"role": "student"') >= 0 and txt[:300].find('"peer_tel"') < 0:
                    rep = reply_for_student(txt).encode("utf-8")
                    if len(rep) < 60000: s.sendto(rep, a)
            except Exception: pass
    except Exception: pass

# =====================  חלון ראשי  =====================
app = tk.Tk(); app.protocol("WM_DELETE_WINDOW", on_app_close); app.title(f"iCademiA Control v{TEACHER_VERSION} - עמדת מורה")
try:                                                    # אייקון הלוגו לחלון, לשורת המשימות ולכל החלונות שנפתחים מהתוכנה
    app.iconbitmap(default=os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "teacher.ico"))
except Exception: pass
ui.enable_clipboard(app)
sw_screen = app.winfo_screenwidth()
sh_screen = app.winfo_screenheight()
IS_COMPACT_14 = (sh_screen < 860 or sw_screen < 1440)
win_w = min(sw_screen - 40, 1480)
win_h = min(sh_screen - 60, 860)
app.geometry(f"{win_w}x{win_h}+15+15")
try: app.state("zoomed")
except Exception: pass
app.configure(bg=C["dark"])

style = ttk.Style()
try:
    style.theme_use("clam")
    style.configure("Treeview", font=("Segoe UI", 9), rowheight=22 if IS_COMPACT_14 else 26, background="#ffffff", fieldbackground="#ffffff", borderwidth=0)
    style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#e2e8f0", foreground="#1e293b", relief="flat", padding=4)
    style.map("Treeview", background=[("selected", "#bae6fd")], foreground=[("selected", "#0c4a6e")])
    style.configure("TCombobox", padding=3)
except Exception: pass

start_teacher_tcp_server()
threading.Thread(target=udp_listener, daemon=True).start()
threading.Thread(target=command_tx_worker, daemon=True).start()

# ---------- דיאלוג רשתות ----------
def open_network_dialog():
    w = tk.Toplevel(app); w.title("🌐 רשתות וכתובות IP – חיבור קווי ↔ אלחוטי"); w.geometry("660x600"); w.configure(bg=C["panel"])
    tk.Label(w, text="🌐 טווחי רשת לסריקה", bg=C["panel"], fg=C["brand"], font=("Segoe UI", 14, "bold")).pack(pady=(14, 2))
    expl = ("Broadcast לא עובר בין רשת קווית (10.37.x.x) לאלחוטית (10.57.x.x), לכן המורה סורק ישירות.\n"
            "הוסף טווח כמו 10.57.121.0/24 או 10.57.121.* או כתובת בודדת. מחשב שעונה מוסיף את הרשת שלו אוטומטית (🧠 נלמד).")
    tk.Label(w, text=expl, bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9), wraplength=600, justify="right").pack(padx=18, pady=4)
    lf = tk.Frame(w, bg=C["bg"], padx=6, pady=6); lf.pack(fill=tk.BOTH, expand=True, padx=18, pady=6)
    lb = tk.Listbox(lf, font=("Consolas", 10), bd=0, highlightthickness=0, activestyle="none", selectbackground="#bae6fd", selectforeground="#0c4a6e")
    lb.pack(fill=tk.BOTH, expand=True)
    info = tk.Label(w, text="", bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9, "bold")); info.pack()
    def _fill():
        lb.delete(0, tk.END)
        lb.insert(tk.END, f"🏠 הרשת שלך (אוטומטי): {own_subnet24()}")
        for n in net_cfg["manual"]: lb.insert(tk.END, f"✍️ ידני: {n}")
        for n in net_cfg["learned"]: lb.insert(tk.END, f"🧠 נלמד: {n}")
        info.config(text=f"מחשבים ידועים: {len(known_student_hosts)} | כתובות לסריקה: {len(build_scan_targets())} | {scan_info['msg']}")
    _fill()
    af = tk.Frame(w, bg=C["panel"]); af.pack(fill=tk.X, padx=18, pady=6)
    e = tk.Entry(af, font=("Consolas", 11), justify="center", width=24); e.pack(side=tk.RIGHT, padx=4); e.insert(0, "10.57.")
    def _add():
        raw = e.get().strip()
        n = parse_net_entry(raw)
        if not n:
            messagebox.showerror("כתובת לא תקינה", "פורמט נתמך: 10.57.121.0/24  |  10.57.121.*  |  10.57.121.5\n(טווח מינימלי /16)"); return
        if "/" not in n and not raw.endswith(".*"):
            if messagebox.askyesno("הוספת רשת", f"להוסיף את כל תת-הרשת של {n} (/24)?\nכן = כל הטווח  |  לא = רק המחשב הזה"):
                n = ".".join(n.split(".")[:3]) + ".0/24"
        if n not in net_cfg["manual"]:
            net_cfg["manual"].append(n); save_net_cfg()
        if n in net_cfg["learned"]: net_cfg["learned"].remove(n); save_net_cfg()
        discover_now.set(); patient_now.set(); _fill()
    def _remove():
        sel = lb.curselection()
        if not sel: return
        item = lb.get(sel[0])
        if item.startswith("🏠"): return
        val = item.split(": ", 1)[1]
        if item.startswith("✍️") and val in net_cfg["manual"]: net_cfg["manual"].remove(val)
        if item.startswith("🧠") and val in net_cfg["learned"]: net_cfg["learned"].remove(val)
        save_net_cfg(); _fill()
    def _scan_now():
        discover_now.set(); patient_now.set(); scan_info["msg"] = "סריקה מיידית התחילה…"; app.after(1500, _fill)
    def _clear_hosts():
        if messagebox.askyesno("איפוס", "למחוק את רשימת המחשבים הידועים? (הם יתגלו מחדש בסריקה)"):
            known_student_hosts.clear(); save_student_hosts(); _fill()
    mkbtn(af, "➕ הוסף", C["ok"], "white", _add, padx=12, pady=4).pack(side=tk.RIGHT, padx=3)
    mkbtn(af, "🗑️ הסר נבחר", "#fee2e2", "#991b1b", _remove, padx=10, pady=4).pack(side=tk.RIGHT, padx=3)
    bf = tk.Frame(w, bg=C["panel"]); bf.pack(fill=tk.X, padx=18, pady=(2, 14))
    mkbtn(bf, "🔎 סרוק עכשיו", C["brand"], "white", _scan_now, padx=14, pady=5).pack(side=tk.RIGHT, padx=3)
    mkbtn(bf, "♻️ אפס מחשבים ידועים", "#e2e8f0", "#334155", _clear_hosts, padx=10, pady=5).pack(side=tk.RIGHT, padx=3)
    mkbtn(bf, "🩺 אבחון", "#ede9fe", "#5b21b6", lambda: open_diag_window(), padx=10, pady=5).pack(side=tk.LEFT, padx=3)

# ---------- דיאלוג אבחון ----------
def _port_state(host, timeout=3.0):       # ב-Windows סירוב מגיע רק אחרי כ-2 שניות
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout)
    try: err = s.connect_ex((host, host_port.get(host, CTRL_PORT)))
    except Exception: err = -1
    finally:
        try: s.close()
        except Exception: pass
    if err == 0: return "OPEN"
    if err in (10061, errno.ECONNREFUSED): return "REFUSED"
    return "TIMEOUT"

def open_diag_window():
    w = tk.Toplevel(app); w.title("🩺 אבחון רשת – iCademiA"); w.geometry("820x640"); w.configure(bg=C["dark"])
    top = tk.Frame(w, bg=C["dark"]); top.pack(fill=tk.X, padx=12, pady=8)
    txt = tk.Text(w, font=("Consolas", 10), wrap="word", bg="#0b1220", fg="#e2e8f0", padx=12, pady=8, bd=0, insertbackground="white")
    txt.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
    txt.tag_config("ok", foreground="#34d399"); txt.tag_config("bad", foreground="#fb7185")
    txt.tag_config("warn", foreground="#fbbf24"); txt.tag_config("h", foreground="#38bdf8", font=("Consolas", 11, "bold"))
    state = {"lines": None}
    def _run():
        L = []
        add = lambda t, tag="": L.append((t, tag))
        add("== המחשב הזה ==", "h")
        add(f"שם: {TEACHER_COMP} | IP: {MY_TEACHER_IP} | רשת: {own_subnet24()} | פורט בקרה TCP {CTRL_PORT}")
        lst = _port_state("127.0.0.1", 0.5)
        add("האזנה מקומית על הפורט: " + ("תקין" if lst == "OPEN" else "לא פעיל! (תוכנה אחרת תופסת את הפורט?)"), "ok" if lst == "OPEN" else "bad")
        add("")
        add("== ענן HTTPS 443 (ממסר iCademiA / ntfy.sh) ==", "h")
        try:
            core.cloud_urlopen(urllib.request.Request("https://ntfy.sh/v1/health", headers=PLAIN_HEADERS), timeout=4, context=_ssl_ctx).read()
            add("נגיש ✔", "ok")
        except Exception as e:
            add(f"חסום או לא זמין ✖  ({str(e)[:70]})  – ייתכן שסינון האינטרנט חוסם. הפתרון האמיתי: לפתוח TCP {CTRL_PORT} בין הרשתות.", "warn")
        add(f"חבילות ענן שהתקבלו: {cloud_state['rx']}")
        add("")
        add("== מחשבי תלמידים ידועים ==", "h")
        hosts = sorted(known_student_hosts)
        name_by_ip = {i.get("lan_ip"): (i.get("student_name") or c) for c, i in active_students.items()}
        res = {}
        with ThreadPoolExecutor(max_workers=96) as ex:
            futs = {h: ex.submit(_port_state, h) for h in hosts}
            for h, f in futs.items():
                try: res[h] = f.result(timeout=6)
                except Exception: res[h] = "TIMEOUT"
        own_pref = ".".join(MY_TEACHER_IP.split(".")[:3]) + "."
        stat = {"same": {"OPEN": 0, "REFUSED": 0, "TIMEOUT": 0}, "other": {"OPEN": 0, "REFUSED": 0, "TIMEOUT": 0}}
        if not hosts: add("עדיין לא נמצא אף מחשב. הוסף טווח דרך ⚙️ הגדרות > 🌐 רשת ובדוק שה-StudentAgent רץ.", "warn")
        for h in hosts:
            st = res.get(h, "TIMEOUT")
            stat["same" if h.startswith(own_pref) else "other"][st] += 1
            age = (time.time() - host_ok[h]) if h in host_ok else None
            age_s = f"{int(age)}s" if age is not None else "מעולם"
            tag = "ok" if st == "OPEN" else ("warn" if st == "REFUSED" else "bad")
            add(f"{h:<16} {st:<8} עדכון אחרון: {age_s:<7} {name_by_ip.get(h, '')}", tag)
        add("")
        add("== מסקנה ==", "h")
        o, s_ = stat["other"], stat["same"]
        if hosts and o["OPEN"] + s_["OPEN"] == len(hosts): add("הכול תקין – כל המחשבים עונים ✔", "ok")
        if o["TIMEOUT"] and not o["OPEN"] and s_["OPEN"]:
            add(f"מחשבים ברשתות אחרות נותנים TIMEOUT בזמן שבאותה רשת הכול עובד ← חומת אש / VLAN / בידוד לקוחות ב-AP חוסמים.\nבקש ממנהל הרשת: לאפשר TCP {CTRL_PORT} מהרשת הקווית לאלחוטית (או לבטל Client Isolation).", "bad")
        if o["REFUSED"] or s_["REFUSED"]:
            add("REFUSED = המחשב חי והרשת פתוחה, אבל StudentAgent לא רץ שם. הרץ install_silent.bat כמנהל.", "warn")
        add("")
        add("== חיבור נוסף, בשיטה של Veyon ==", "h")
        now = time.time()
        add("סיבוב אחרון: " + (f"לפני {int(now - patient_info['t'])} שניות" if patient_info["t"] else "עוד לא הסתיים (עד כדקה וחצי מהכניסה)") + f" | כתובות: {patient_info['n']}")
        for h in sorted(set(patient_hosts) | set(host_port)): add(f"{h:<16} מחובר בשיטה הזו, פורט {host_port.get(h, CTRL_PORT)}", "ok")
        talking = {i.get("lan_ip") for i in list(active_students.values()) if now - i.get("last_seen", 0) < 60 and now - i.get("lane_seen", 0) > 75}
        only_v = sorted(h for h, t in list(veyon_seen.items()) if now - t < 1200 and h not in talking and now - host_ok.get(h, 0) > 60)
        if only_v:
            add(f"ב-{len(only_v)} מחשבים Veyon עונה ו-iCademiA לא: " + ", ".join(only_v[:12]) + (" …" if len(only_v) > 12 else ""), "bad")
            add("כלומר הרשת מגיעה אליהם. להריץ שם install_silent.bat כמנהל; אם זה לא עוזר, הרשת חוסמת את פורט " + str(CTRL_PORT) + ".", "warn")
        redo = sorted((i.get("student_name") or c) for c, i in list(active_students.items()) if i.get("port2") == "norule")
        if redo: add(f"ב-{len(redo)} מחשבי תלמידים הפורט הנוסף (11100) עוד לא פתוח. אם הם מתחברים כרגיל אין צורך לעשות כלום; כדי לפתוח אותו מריצים שם install_silent.bat כמנהל.")
        add("")
        add("הערה: iCademiA עובד בפורט 44557. בפורט של Veyon (11100) הוא משתמש רק במחשב תלמיד ש-Veyon לא מותקן בו.")
        state["lines"] = L
    def _start():
        state["lines"] = None
        txt.config(state="normal"); txt.delete("1.0", tk.END); txt.insert(tk.END, "בודק… (עד ~10 שניות)\n"); txt.config(state="disabled")
        threading.Thread(target=_run, daemon=True).start()
        _poll()
    def _poll():
        if not w.winfo_exists(): return
        if state["lines"] is None:
            w.after(250, _poll); return
        txt.config(state="normal"); txt.delete("1.0", tk.END)
        for t, tag in state["lines"]: txt.insert(tk.END, t + "\n", tag)
        txt.config(state="disabled")
    mkbtn(top, "🔄 בדוק שוב", C["brand"], "white", _start, padx=14, pady=5).pack(side=tk.RIGHT)
    mkbtn(top, "🌐 ערוך טווחי רשת", "#1e293b", "#e2e8f0", open_network_dialog, padx=12, pady=5).pack(side=tk.RIGHT, padx=8)
    _start()

# ---------- קבלת רישיונות מהענן / מקובץ licenses.json ----------
def lic_poll_loop():
    time.sleep(8)
    while True:
        try:
            base = update_source()
            if base:
                for tok in core.fetch_license_bundle(base): LIC.offer(tok)
                for blob in fetch_seat_releases(base): apply_seat_release(blob)
                for blob in fetch_teacher_states(base): apply_teacher_state(blob)
                accept_key_grants(fetch_key_grants(base))
            req = urllib.request.Request(f"https://ntfy.sh/ic280_lic_{SCHOOL_SYMBOL}/json?poll=1&since=12h", headers=PLAIN_HEADERS)
            for ln in core.cloud_urlopen(req, timeout=6, context=_ssl_ctx).read().decode("utf-8", errors="ignore").splitlines():
                if not ln.strip(): continue
                m = (json.loads(ln).get("message") or "").strip()
                if m.startswith("ICAD1."): LIC.offer(m)
        except Exception: pass
        time.sleep(600 if CK.key() else 120)   # ממתין לאישור מורה: בודק לעתים קרובות יותר

def adopt_symbol_from(p):
    """רישיון חתום נושא סמל מוסד. אם המורה לא הזין סמל – מאמצים אותו (כך אין תקלות 'הרישיון לא מזוהה')."""
    global SCHOOL_SYMBOL
    sym = str(p.get("sym", "")) if isinstance(p, dict) else ""
    if sym and not SCHOOL_SYMBOL:
        SCHOOL_SYMBOL = sym
        load_seats(); ensure_teacher_seat()
        try: open(os.path.join(TDATA_DIR, "last_school.json"), "w", encoding="utf-8").write(json.dumps({"name": SCHOOL_NAME, "symbol": SCHOOL_SYMBOL, "teacher": TEACHER_NAME}, ensure_ascii=False))
        except Exception: pass
        return True
    return False

# ---------- דיאלוג רישיון ----------
def open_license_dialog():
    w = tk.Toplevel(app); w.title("🔑 רישיון iCademiA"); w.geometry("700x640"); w.configure(bg=C["panel"])
    info = tk.Label(w, text="", bg=C["panel"], fg=C["ink"], font=("Segoe UI", 11, "bold"), justify="right"); info.pack(pady=(14, 4), padx=14, anchor="e")
    sub = tk.Label(w, text="", bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9), justify="right"); sub.pack(padx=14, anchor="e")
    tk.Label(w, text="הדבק / הקלד את קוד הרישיון (ארוך או קצר – גדולות/קטנות לא משנה), או טען את קובץ הרישיון שקיבלת במייל:", bg=C["panel"], fg="#475569", font=("Segoe UI", 9, "bold")).pack(pady=(12, 2), padx=14, anchor="e")
    tx = tk.Text(w, height=3, font=("Consolas", 9), relief="solid", bd=1); tx.pack(fill=tk.X, padx=14)
    msg = tk.Label(w, text="", bg=C["panel"], fg=C["brand"], font=("Segoe UI", 9, "bold")); msg.pack(pady=2)
    def _accept(text):
        ok, r = LIC.offer(text)
        if ok:
            adopted = adopt_symbol_from(r)
            extra = ""
            if SCHOOL_SYMBOL and str(r.get("sym")) != str(SCHOOL_SYMBOL):
                extra = f" (שים לב: הרישיון לסמל {r.get('sym')} ואתה מחובר עם סמל {SCHOOL_SYMBOL} – התחבר מחדש עם הסמל הנכון)"
            msg.config(text=f"✅ הרישיון הוטמע: {r.get('seats')} מושבים עד {r.get('expires')}" + (" · סמל המוסד הוגדר אוטומטית" if adopted else "") + extra, fg=C["ok"])
            tx.delete("1.0", tk.END); _fill()
        else:
            msg.config(text="⛔ " + str(r), fg=C["bad"])
    def _apply(): _accept(tx.get("1.0", tk.END))
    def _from_file():
        from tkinter import filedialog
        fp = filedialog.askopenfilename(title="בחר קובץ רישיון", filetypes=[("קובץ רישיון", "*.icadlic *.txt *.lic"), ("כל הקבצים", "*.*")])
        if not fp: return
        try: _accept(open(fp, "r", encoding="utf-8", errors="ignore").read(20000))
        except Exception as e: msg.config(text="⛔ לא ניתן לקרוא את הקובץ: " + str(e)[:60], fg=C["bad"])
    rbf = tk.Frame(w, bg=C["panel"]); rbf.pack()
    mkbtn(rbf, "הטמע רישיון", C["brand"], "white", _apply, padx=18, pady=4).pack(side=tk.RIGHT, padx=4)
    mkbtn(rbf, "📂 טען קובץ רישיון…", "#e0e7ff", "#3730a3", _from_file, padx=14, pady=4).pack(side=tk.RIGHT, padx=4)
    tk.Label(w, text="מושבים (מחשבי תלמידים שנספרים ברישיון):", bg=C["panel"], fg="#475569", font=("Segoe UI", 9, "bold")).pack(pady=(10, 2), padx=14, anchor="e")
    cols = ("n", "comp", "name", "state", "seen")
    lt = ttk.Treeview(w, columns=cols, show="headings", height=11)
    for c_, t_, wd in (("n", "#", 40), ("comp", "מחשב", 150), ("name", "תלמיד", 150), ("state", "סטטוס", 110), ("seen", "נראה לאחרונה", 150)):
        lt.heading(c_, text=t_); lt.column(c_, width=wd, anchor="center")
    lt.pack(fill=tk.BOTH, expand=True, padx=14, pady=4)
    overflow_lbl = tk.Label(w, text="", bg=C["panel"], font=("Segoe UI", 10, "bold"), justify="right"); overflow_lbl.pack(padx=14, pady=(0, 2), anchor="e")
    def _fill():
        cur = LIC.current(); used, _ = lic_usage(); ovf = lic_overflow()
        src = "חתום ע\"י היוצר" if cur["source"] == "signed" else "ניסיון מובנה"
        st = "✅ פעיל" if cur["valid"] else f"⛔ {cur['reason']}"
        info.config(text=f"{st}   |   מושבים: {used} נספרו מתוך {cur['seats']}   |   בתוקף עד {cur['expires']}")
        sub.config(text=f"בית ספר: {cur['school'] or SCHOOL_NAME} ({SCHOOL_SYMBOL}) · סוג: {src} · מזהה {cur['id']} · serial {cur['serial']}\n" + ("🔐 הענן מוצפן: המורה אושר ע\"י מנהל המערכת" if CK.key() else "🔓 הענן עוד לא מוצפן: ממתין לאישור המורה באדמין (" + (TEACHER_NAME or TEACHER_COMP) + ")"))
        if ovf > 0:
            overflow_lbl.config(text=f"⚠️ {ovf} מחשב/ים פעילים מעבר למכסת הרישיון - לא ניתן לשלוט בהם או לשייך לכיתה עד שיתפנה מושב (פנה למנהל המערכת להגדלת הרישיון או לשחרור מושב)", fg=C["bad"])
        else:
            overflow_lbl.config(text="✅ כל המחשבים הפעילים מכוסים ברישיון", fg=C["ok"])
        lt.delete(*lt.get_children())
        lic = licensed_set()
        now = time.time()
        with seat_lock: order = sorted(seats.items(), key=lambda kv: (kv[1]["ts"], kv[0]))
        for i, (c_, rec) in enumerate(order, 1):
            is_teacher, stale = c_.startswith("T:"), (now - rec["seen"] >= SEAT_STALE_SECONDS)
            if is_teacher: state = "✅ מושב מורה"
            elif c_ in lic: state = "✅ מורשה"
            else: state = "⛔ אין מושב פנוי"
            tag = "ovf" if (not is_teacher and not stale and c_ not in lic) else ("stale" if stale and not is_teacher else "")
            lt.insert("", tk.END, iid=c_, tags=(tag,) if tag else (),
                      values=(i, ("👩‍🏫 מורה: " + c_[2:]) if is_teacher else c_, "" if is_teacher else active_students.get(c_, {}).get("student_name", ""), state, time.strftime("%d/%m %H:%M", time.localtime(rec["seen"]))))
        lt.tag_configure("ovf", background="#fee2e2")
        lt.tag_configure("stale", background="#f1f5f9", foreground="#94a3b8")
    bf = tk.Frame(w, bg=C["panel"]); bf.pack(pady=8)
    mkbtn(bf, "🔄 רענן", "#e2e8f0", "#334155", _fill, padx=12, pady=4).pack(side=tk.RIGHT, padx=4)
    tk.Label(w, text="* מחשב שנשאר מחוץ לרישיון מופיע כ'אין מושב' ולא מקבל פקודות. כל מחשב שהתחבר פעם אחת נשאר במושב גם כשהוא כבוי; שחרור מושב נעשה רק ע\"י מנהל המערכת.",
             bg=C["panel"], fg=C["mute"], font=("Segoe UI", 8), wraplength=660, justify="right").pack(padx=14, pady=(0, 8))
    _fill()

# ---------- דיאלוג עדכונים ----------
def open_update_dialog():
    from tkinter import filedialog
    w = tk.Toplevel(app); w.title("🚀 עדכוני תוכנה"); w.geometry("620x420"); w.configure(bg=C["panel"])
    tk.Label(w, text="🚀 עדכון אוטומטי", bg=C["panel"], fg=C["brand"], font=("Segoe UI", 14, "bold")).pack(pady=(14, 4))
    lbl = tk.Label(w, text="", bg=C["panel"], fg=C["ink"], font=("Segoe UI", 10), justify="right", wraplength=580); lbl.pack(padx=14, pady=4)
    def _fill():
        man = upd_state.get("man")
        st = UPD.best_staged("teacher")
        t = f"גרסה מותקנת: {APP_VERSION}\nמקור עדכונים: {update_source() or '— לא הוגדר —'}\n"
        t += f"{upd_state.get('msg') or 'טרם נבדק'}\n"
        if st: t += f"✅ גרסה {st[0]} הורדה ומאומתת – תותקן לבד בסוף היום או כשתסגור את התוכנה (או לחץ 'עדכן עכשיו')\n"
        if man:
            n_old = sum(1 for i in active_students.values() if core.vtuple(i.get("version", "0")) < core.vtuple(man["version"]))
            t += f"תלמידים שגרסתם ישנה: {n_old} (מתעדכנים אוטומטית כשהמחשב פנוי – לא באמצע נעילה/מבחן/שידור)"
        lbl.config(text=t)
    def _check():
        lbl.config(text="בודק…")
        def run():
            check_updates(force_push=True)
            try: w.after(0, _fill)
            except Exception: pass
        threading.Thread(target=run, daemon=True).start()
        w.after(1000, _follow)
    def _follow():
        """מציג את ההתקדמות כל עוד בדיקה או הורדה רצות (גם אם התחילו ברקע)."""
        if not w.winfo_exists(): return
        _fill()
        if UPD.busy: w.after(1000, _follow)
    def _now():
        if not UPD.best_staged("teacher"):
            messagebox.showinfo("עדכון", "העדכון עדיין יורד. נסה שוב בעוד דקה." if UPD.busy else "אין עדכון מוכן להתקנה. לחץ קודם 'בדוק עכשיו'.", parent=w); return
        if messagebox.askyesno("עדכון", "התוכנה תיסגר ותיפתח מחדש בגרסה החדשה. להמשיך?"): apply_teacher_update_now()
    def _folder():
        d = filedialog.askdirectory(title="בחר תיקייה שמכילה manifest.json והקבצים (release)")
        if d:
            open(UPDATE_SRC_FILE, "w", encoding="utf-8").write(d); _check()
    def _clear():
        try: os.remove(UPDATE_SRC_FILE)
        except Exception: pass
        _fill()
    bf = tk.Frame(w, bg=C["panel"]); bf.pack(pady=8)
    mkbtn(bf, "🔎 בדוק עכשיו", C["brand"], "white", _check, padx=14, pady=5).pack(side=tk.RIGHT, padx=4)
    mkbtn(bf, "⬆️ עדכן עכשיו", "#d1fae5", "#065f46", _now, padx=14, pady=5).pack(side=tk.RIGHT, padx=4)
    mkbtn(bf, "📁 מקור ידני (תיקייה/רשת)", "#e0e7ff", "#3730a3", _folder, padx=12, pady=5).pack(side=tk.RIGHT, padx=4)
    mkbtn(bf, "↩️ חזור למקור ברירת מחדל", "#f1f5f9", "#334155", _clear, padx=12, pady=5).pack(side=tk.RIGHT, padx=4)
    tk.Label(w, text="כל עדכון חתום דיגיטלית ע\"י היוצר ומאומת (חתימה + SHA-256) לפני התקנה – קובץ מזויף ייפסל.\nהמורה מוריד פעם אחת ומפיץ לכיתה ברשת המקומית (פורט 44557), בלי שכל תלמיד יצטרך אינטרנט.",
             bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9), justify="right", wraplength=580).pack(padx=14, pady=10)
    _follow()

# ---------- בחירת דפדפן אצל התלמיד ----------
BROWSERS_OPEN = [("", "ללא בחירה (דפדפן ברירת המחדל)"), ("edge", "Microsoft Edge"), ("chrome", "Google Chrome"), ("firefox", "Firefox")]
BROWSERS_EXAM = [("", "ללא בחירה (Edge)"), ("chrome", "Google Chrome")]
def browser_picker(parent, choices, current, bg):
    """תיבת בחירה של דפדפן; מחזירה פונקציה שמחזירה את הקוד שנבחר ('' = ללא בחירה)."""
    labels = [l for _, l in choices]
    var = tk.StringVar(value=next((l for k, l in choices if k == current), labels[0]))
    f = tk.Frame(parent, bg=bg)
    tk.Label(f, text="פתח אצל התלמיד ב:", bg=bg, fg="#475569", font=("Segoe UI", 10, "bold")).pack(side=tk.RIGHT)
    ttk.Combobox(f, textvariable=var, values=labels, state="readonly", width=30, justify="right").pack(side=tk.RIGHT, padx=6)
    return f, (lambda: next((k for k, l in choices if l == var.get()), ""))

# ---------- דיאלוג מבחן ----------
EXAM_PREF_FILE = os.path.join(TDATA_DIR, "exam_prefs.json")
def ask_exam(targets):
    if not targets:
        messagebox.showinfo("מבחן", "אין תלמידים מורשים/נבחרים."); return
    pref = _load_json(EXAM_PREF_FILE, {})
    w = tk.Toplevel(app); w.title("🛡️ נעילה למבחן הרמטי"); w.geometry("560x590"); w.configure(bg=C["panel"]); w.grab_set()
    tk.Label(w, text=f"🛡️ מבחן הרמטי · {len(targets)} מחשבים", bg=C["panel"], fg=C["exam"], font=("Segoe UI", 14, "bold")).pack(pady=(14, 6))
    tk.Label(w, text="כתובת המבחן:", bg=C["panel"], fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20)
    uf = tk.Frame(w, bg=C["panel"]); uf.pack(fill=tk.X, padx=20, pady=3)
    ue = tk.Entry(uf, font=("Segoe UI", 11), relief="solid", bd=1, justify="left"); ue.insert(0, pref.get("url", "https://forms.gle/"))
    mkbtn(uf, "📋 הדבק", "#e0e7ff", "#3730a3", lambda: ui.paste_into(ue), padx=10, pady=2).pack(side=tk.LEFT, padx=(0, 6))
    ue.pack(side=tk.LEFT, fill=tk.X, expand=True)
    ue.focus_set(); ue.select_range(0, tk.END); ue.icursor(tk.END)      # הדבקה מחליפה את הכתובת הקודמת
    tk.Label(w, text="משך המבחן בדקות (0 = ללא הגבלה; בתום הזמן הנעילה משתחררת אוטומטית):", bg=C["panel"], fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20, pady=(8, 0))
    me = tk.Spinbox(w, from_=0, to=600, width=8, font=("Segoe UI", 11)); me.delete(0, tk.END); me.insert(0, str(pref.get("minutes", 90))); me.pack(anchor="e", padx=20, pady=3)
    tk.Label(w, text="אתרים נוספים מותרים (אופציונלי, בפסיק). ריק = נעילה מלאה על דף המבחן בלבד:", bg=C["panel"], fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20, pady=(8, 0))
    ae = tk.Entry(w, font=("Segoe UI", 11), relief="solid", bd=1, justify="left"); ae.insert(0, pref.get("allow", "")); ae.pack(fill=tk.X, padx=20, pady=3)
    tk.Label(w, text="קישורים שמוטמעים בדף המבחן:", bg=C["panel"], fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20, pady=(8, 0))
    links_var = tk.IntVar(w, value=0)                  # תמיד מתחיל בחסום, כדי שבחירה ממבחן קודם לא תישאר בטעות
    lf_ = tk.Frame(w, bg=C["panel"]); lf_.pack(anchor="e", padx=20)
    for v_, t_ in ((0, "🔒 חסומים"), (1, "🔗 מותרים (נפתחים בנפרד, המבחן נשאר פתוח)")):
        tk.Radiobutton(lf_, text=t_, variable=links_var, value=v_, bg=C["panel"], activebackground=C["panel"], font=("Segoe UI", 10), cursor="hand2").pack(side=tk.RIGHT, padx=(10, 0))
    bf_, get_browser = browser_picker(w, BROWSERS_EXAM, pref.get("browser", ""), C["panel"]); bf_.pack(anchor="e", padx=20, pady=(8, 0))
    tk.Label(w, text="במהלך המבחן: אין מעבר בין חלונות (Win / Alt+Tab / Alt+F4 חסומים), מנהל המשימות כבוי,\nהתלמיד נעול על דף המבחן. אם הקישורים מותרים, נפתח הדף שהקישור מוביל אליו,\nבלי מעבר לאתרים אחרים (קישור לדף הבית פותח את כל האתר). החלון תמיד בחזית. הנעילה שורדת הפעלה מחדש של המחשב.\nתלמיד יכול לבקש אתר נוסף, והוא נפתח רק אם תאשר. לשחרור: '❌ צא ממבחן'.",
             bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9), justify="right", wraplength=510).pack(padx=20, pady=10)
    def _go():
        u = ui.clean_url(ue.get())
        if not ui.valid_url(u):
            messagebox.showwarning("מבחן", "כתובת המבחן לא תקינה. צריך להדביק כתובת מלאה, למשל https://forms.gle/abc", parent=w); return
        try: mins = max(0, int(me.get()))
        except Exception: mins = 90
        al = ae.get().strip()
        try: open(EXAM_PREF_FILE, "w", encoding="utf-8").write(json.dumps({"url": u, "minutes": mins, "allow": al, "browser": get_browser()}, ensure_ascii=False))
        except Exception: pass
        broadcast_cmd({"command": "START_EXAM", "url": u, "minutes": mins, "allow": al, "links": bool(links_var.get()), "browser": get_browser(), "targets": list(targets)})
        w.destroy()
    mkbtn(w, "🚀 התחל מבחן", C["exam"], "white", _go, font=("Segoe UI", 12, "bold"), padx=30, pady=7).pack(pady=6)

# ---------- מסך כניסה ----------
login_f = tk.Frame(app, bg="#ffffff", padx=40, pady=0, highlightbackground="#1e3a5f", highlightthickness=1)
login_f.place(relx=0.5, rely=0.5, anchor="center")
tk.Frame(login_f, bg=C["wifi"], height=6).pack(fill=tk.X)
tk.Label(login_f, text="iCademiA Control", fg=C["brand"], bg="#ffffff", font=("Segoe UI", 20, "bold")).pack(pady=(18, 0))
tk.Label(login_f, text=f"עמדת מורה · v{TEACHER_VERSION}", fg=C["mute"], bg="#ffffff", font=("Segoe UI", 9)).pack(pady=(0, 10))
tk.Label(login_f, text="שם בית הספר (אופציונלי):", bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack()
CUSTOM_SCHOOLS_FILE = os.path.join(TDATA_DIR, "custom_schools.json")
NESHER_SCHOOLS = core.schools_all(CUSTOM_SCHOOLS_FILE)
def _school_choices(): return [f"{nm} ({sy})" for sy, nm in NESHER_SCHOOLS]
sn_e = ttk.Combobox(login_f, values=_school_choices(), font=("Segoe UI", 11), justify="center", width=32)
_saved_school = _load_json(os.path.join(TDATA_DIR, "last_school.json"), {})
sn_e.set(_saved_school.get("name", "")); sn_e.pack(pady=3)
tk.Label(login_f, text="סמל מוסד (מתמלא לבד כשבוחרים בית ספר; אפשר גם להקליד):", bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack()
sy_e = tk.Entry(login_f, font=("Segoe UI", 12), justify="center", width=18, relief="solid", bd=1); sy_e.insert(0, _saved_school.get("symbol", "")); sy_e.pack(pady=3)
def _on_sch_pick(e=None):
    v = sn_e.get()
    for sy, nm in NESHER_SCHOOLS:
        if v == f"{nm} ({sy})" or v.strip() == nm:
            sy_e.delete(0, tk.END); sy_e.insert(0, sy); sn_e.set(nm); break
sn_e.bind("<<ComboboxSelected>>", _on_sch_pick)
def _on_sym_type(e=None):
    v = sy_e.get().strip()
    for sy, nm in NESHER_SCHOOLS:
        if sy == v and not sn_e.get().strip():
            sn_e.set(nm); break
sy_e.bind("<KeyRelease>", _on_sym_type)
def _add_school():
    nm, sy = sn_e.get().strip(), sy_e.get().strip()
    for a, b in NESHER_SCHOOLS:
        if nm == f"{b} ({a})": nm = b
    if not nm or not sy.isdigit():
        messagebox.showinfo("הוספת בית ספר", "כתוב שם בית ספר בשדה הראשון וסמל מוסד (ספרות) בשני, ואז לחץ שוב.", parent=app); return
    if core.school_add(CUSTOM_SCHOOLS_FILE, sy, nm):
        NESHER_SCHOOLS[:] = core.schools_all(CUSTOM_SCHOOLS_FILE); sn_e["values"] = _school_choices()
        messagebox.showinfo("נוסף", f"נשמר: {nm} ({sy})", parent=app)
    else:
        messagebox.showinfo("הוספת בית ספר", "בית הספר כבר קיים ברשימה.", parent=app)
# בתי ספר שנפתחו באדמין (מתוך הרישיונות החתומים) נוספים לרשימה לבד, ברקע – בלי לעכב את מסך הפתיחה
_lic_schools = []
def _fetch_lic_schools():
    try:
        b = update_source()
        if b and PUBKEY: _lic_schools.extend(core.schools_from_licenses(b, PUBKEY))
    except Exception: pass
    _lic_schools.append(None)
def _merge_lic_schools(tries=0):
    if None not in _lic_schools:
        if tries < 120: app.after(250, _merge_lic_schools, tries + 1)
        return
    changed = False
    for sy, nm in [x for x in _lic_schools if x]:
        if sy not in dict(NESHER_SCHOOLS) or (sy not in dict(core.KNOWN_SCHOOLS) and dict(NESHER_SCHOOLS).get(sy) != nm):
            changed = core.school_add(CUSTOM_SCHOOLS_FILE, sy, nm) or changed
    if changed:
        NESHER_SCHOOLS[:] = core.schools_all(CUSTOM_SCHOOLS_FILE)
        try: sn_e["values"] = _school_choices(); _on_sym_type()
        except Exception: pass
threading.Thread(target=_fetch_lic_schools, daemon=True).start()
app.after(300, _merge_lic_schools)
core.start_relay_updater(update_source, os.path.join(TDATA_DIR, "relay.json"))
tk.Button(login_f, text="➕ הוסף בית ספר לרשימה", bg="#e2e8f0", fg="#334155", relief="flat", cursor="hand2", font=("Segoe UI", 9), command=_add_school).pack(pady=(0, 6))
tk.Label(login_f, text="שם מלא של המורה:", bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack()
tn_e = tk.Entry(login_f, font=("Segoe UI", 12), justify="center", width=26, relief="solid", bd=1); tn_e.insert(0, _saved_school.get("teacher", "")); tn_e.pack(pady=3)
tk.Label(login_f, text="סיסמת מורה (1234):", bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack()
ep = tk.Entry(login_f, show="*", font=("Segoe UI", 13), justify="center", width=18, relief="solid", bd=1); ep.pack(pady=4); ep.focus()

def build_dashboard():
    app.configure(bg=C["bg"])
    load_school_classes()
    class_var = tk.StringVar(value=RESUME_CLASS[0] if RESUME_CLASS[0] in list(classes_list) + list(school_class_names()) else (classes_list[0] if classes_list else (sorted(school_class_names())[0] if school_class_names() else "")))
    CURRENT_CLASS[0] = class_var.get()
    class_var.trace_add("write", lambda *a: CURRENT_CLASS.__setitem__(0, class_var.get()))
    VIEW_ALL, VIEW_CLASS_FREE, VIEW_CLASS, VIEW_FREE = "🏫 כל המחשבים", "👥 הכיתה + לא משויכים", "🎯 רק תלמידי הכיתה", "❔ רק לא משויכים"
    view_var = tk.StringVar(value=VIEW_CLASS)   # ברירת מחדל: רק תלמידי הכיתה הנבחרת

    # ----- כותרת כהה עם צ'יפים חיים -----
    hdr = tk.Frame(app, bg=C["dark"], padx=12, pady=7); hdr.pack(fill=tk.X)
    tk.Label(hdr, text="iCademiA Control", bg=C["dark"], fg="#ffffff", font=("Segoe UI", 15, "bold")).pack(side=tk.RIGHT)
    chip(hdr, f"v{TEACHER_VERSION}", "#1e293b", "#7dd3fc").pack(side=tk.RIGHT, padx=6)
    chip(hdr, f"🏫 {SCHOOL_NAME} ({SCHOOL_SYMBOL})", "#0c4a6e", "#e0f2fe").pack(side=tk.RIGHT, padx=2)
    chip_total = chip(hdr, "💻 0"); chip_total.pack(side=tk.LEFT, padx=2)
    chip_wired = chip(hdr, "🔌 קווי 0", "#064e3b", "#a7f3d0"); chip_wired.pack(side=tk.LEFT, padx=2)
    chip_wifi = chip(hdr, "📶 Wi-Fi 0", "#0c4a6e", "#bae6fd"); chip_wifi.pack(side=tk.LEFT, padx=2)
    chip_cloud = chip(hdr, "☁️ ענן", "#334155", "#e2e8f0"); chip_cloud.pack(side=tk.LEFT, padx=2)
    chip_scan = chip(hdr, "🔎 סריקה", "#312e81", "#c7d2fe"); chip_scan.pack(side=tk.LEFT, padx=2)
    chip_lic = chip(hdr, "🔑 רישיון", "#78350f", "#fde68a"); chip_lic.pack(side=tk.LEFT, padx=2)
    chip_lic.config(cursor="hand2"); chip_lic.bind("<Button-1>", lambda e: open_license_dialog())
    chip_upd = chip(hdr, "⬆️ עדכון מוכן", "#065f46", "#d1fae5"); chip_upd.config(cursor="hand2")
    chip_upd.bind("<Button-1>", lambda e: open_update_dialog())

    alerts_holder = tk.Frame(app, bg=C["bg"])
    alerts_holder.pack(fill=tk.X)

    lic_banner = tk.Label(alerts_holder, text="⛔ הרישיון של בית ספר זה פג תוקף או הושבת ע\"י האדמין – השליטה במחשבי התלמידים חסומה עד להפעלה מחדש", bg=C["bad"], fg="white", font=("Segoe UI", 10, "bold"), pady=4)

    help_banner = tk.Frame(alerts_holder, bg=C["warn"], highlightbackground="#b45309", highlightthickness=2, padx=14, pady=5)
    help_banner_lbl = tk.Label(help_banner, text="", bg=C["warn"], fg="#ffffff", font=("Segoe UI", 11, "bold"))
    help_banner_lbl.pack(side=tk.RIGHT, padx=6)

    # הודעה למורה שיש עדכון, עם מה לעשות. "אחר כך" מסתיר אותה עד הפתיחה הבאה או עד גרסה חדשה יותר
    upd_banner = tk.Frame(alerts_holder, bg="#d1fae5", highlightbackground="#065f46", highlightthickness=1, padx=14, pady=4)
    IconLabel(upd_banner, text="⬆️ יש עדכון לתוכנה. הוא יותקן לבד בסוף היום. אפשר גם לעדכן עכשיו, זה לוקח פחות מדקה.", bg="#d1fae5", fg="#065f46", font=("Segoe UI", 10, "bold")).pack(side=tk.RIGHT, padx=6)
    def _upd_later(): upd_state["later"] = upd_state.get("staged_teacher"); upd_banner.pack_forget()
    mkbtn(upd_banner, "אחר כך", "#ffffff", "#065f46", _upd_later, padx=10, pady=2).pack(side=tk.LEFT, padx=3)
    def _upd_now():
        if messagebox.askyesno("עדכון", ("יש עכשיו נעילה, מבחן או שידור. " if class_busy() else "") + "התוכנה תיסגר ותיפתח מחדש לבד בגרסה החדשה. לעדכן עכשיו?", parent=app) and not apply_teacher_update_now():
            messagebox.showinfo("עדכון", "העדכון לא הותקן. סגור את התוכנה ופתח אותה שוב.", parent=app)
    mkbtn(upd_banner, "עדכן עכשיו", "#065f46", "white", _upd_now, padx=10, pady=2).pack(side=tk.LEFT, padx=3)

    floating_help_win = [None]
    floating_help_lbl = [None]

    help_shown = [[]]

    def _dismiss_all_help_banner():
        if help_shown[0]: clear_student_help_immediately(help_shown[0])      # רק מי שמוצג בהתראה, לא קריאות של כיתות אחרות
        help_shown[0] = []
        help_banner.pack_forget()
        if floating_help_win[0] is not None:
            try: floating_help_win[0].destroy()
            except Exception: pass
            floating_help_win[0] = None; floating_help_lbl[0] = None

    mkbtn(help_banner, "✕ סגור", "#b45309", "white", _dismiss_all_help_banner, padx=8, pady=2).pack(side=tk.LEFT, padx=3)
    mkbtn(help_banner, "✓ סמן טופל (סגור התראה)", "#ffffff", "#92400e", _dismiss_all_help_banner, padx=10, pady=2).pack(side=tk.LEFT, padx=3)

    def sync_help_alert_ui():
        waiting_comps = help_shown[0] = my_help_calls()
        waiting_help = []
        for c in waiting_comps:
            inf = active_students.get(c, {})
            waiting_help.append(f"{inf.get('student_name') or c} ({c})")
        if waiting_help:
            msg_txt = f"✋ קריאת עזרה מתלמיד: {', '.join(waiting_help)}"
            help_banner_lbl.config(text=msg_txt)
            if not help_banner.winfo_ismapped():
                help_banner.pack(fill=tk.X, pady=1)
            if floating_help_win[0] is None or not floating_help_win[0].winfo_exists():
                fw = tk.Toplevel(app)
                floating_help_win[0] = fw
                fw.overrideredirect(True)
                fw.attributes("-topmost", True)
                fw_w, fw_h = 460, 42
                fw_x = max(20, (sw_screen - fw_w) // 2)
                fw.geometry(f"{fw_w}x{fw_h}+{fw_x}+12")
                fw.configure(bg=C["help"], highlightbackground="#ffffff", highlightthickness=2)
                fl = tk.Label(fw, text=msg_txt, bg=C["help"], fg="white", font=("Segoe UI", 10, "bold"))
                fl.pack(side=tk.RIGHT, padx=10)
                floating_help_lbl[0] = fl
                mkbtn(fw, "✓ טופל", "#ffffff", "#9a3412", _dismiss_all_help_banner, padx=8, pady=2).pack(side=tk.LEFT, padx=6, pady=6)
            elif floating_help_lbl[0] is not None:
                floating_help_lbl[0].config(text=msg_txt)
        else:
            if help_banner.winfo_ismapped():
                help_banner.pack_forget()
            if floating_help_win[0] is not None:
                try: floating_help_win[0].destroy()
                except Exception: pass
                floating_help_win[0] = None; floating_help_lbl[0] = None

    # ---------- בקשות של תלמידים במבחן לאתר נוסף ----------
    site_banner = tk.Frame(alerts_holder, bg=C["exam"], padx=14, pady=5)
    site_banner_lbl = tk.Label(site_banner, text="", bg=C["exam"], fg="#ffffff", font=("Segoe UI", 11, "bold"))
    site_banner_lbl.pack(side=tk.RIGHT, padx=6)
    mkbtn(site_banner, "הצג ואשר", "#ffffff", C["exam"], lambda: _open_site_win(), padx=12, pady=2).pack(side=tk.LEFT, padx=3)
    site_win, site_shown, site_known = [None], [None], set()
    SITE_ROWS = 7

    def _site_win_alive():
        return site_win[0] is not None and bool(site_win[0].winfo_exists())

    def _open_site_win():
        if not _site_win_alive():
            w = tk.Toplevel(app); site_win[0] = w
            w.title("🌐 בקשות לפתוח קישור במבחן"); w.attributes("-topmost", True); w.configure(bg=C["panel"], padx=12, pady=8)
            w.geometry(f"+{max(20, (sw_screen - 700) // 2)}+70")
        _fill_site_win(list(exam_site_reqs.items()))

    def _fill_site_win(reqs):
        w = site_win[0]
        for ch in w.winfo_children(): ch.destroy()
        tk.Label(w, text="🌐 תלמידים במבחן מבקשים לפתוח קישור", bg=C["panel"], fg=C["exam"], font=("Segoe UI", 12, "bold")).pack(anchor="e", pady=(0, 4))
        for c, q in reqs[:SITE_ROWS]:
            row = tk.Frame(w, bg="#f8fafc", highlightbackground=C["line"], highlightthickness=1, padx=8, pady=5); row.pack(fill=tk.X, pady=2)
            mkbtn(row, "✕ דחה", "#fee2e2", "#991b1b", lambda c=c: _site_act(answer_site_requests, [c], False), padx=8, pady=3).pack(side=tk.LEFT, padx=2)
            mkbtn(row, "אשר לכל הנבחנים", "#d1fae5", "#065f46", lambda c=c: _site_act(allow_site_for_all, c), padx=8, pady=3).pack(side=tk.LEFT, padx=2)
            mkbtn(row, "✓ אשר", C["ok"], "white", lambda c=c: _site_act(answer_site_requests, [c], True), padx=12, pady=3).pack(side=tk.LEFT, padx=2)
            tx = tk.Frame(row, bg="#f8fafc"); tx.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=6)
            nm = (active_students.get(c) or {}).get("student_name") or c
            tk.Label(tx, text=nm + (f" ({c})" if nm != c else ""), bg="#f8fafc", fg=C["ink"], font=("Segoe UI", 10, "bold")).pack(anchor="e")
            url = q["url"] if len(q["url"]) <= 120 else q["url"][:117] + "..."
            tk.Label(tx, text=url, bg="#f8fafc", fg=C["brand"], font=("Segoe UI", 9), wraplength=360, justify="left").pack(anchor="e")
            if q["note"]: tk.Label(tx, text=q["note"], bg="#f8fafc", fg=C["mute"], font=("Segoe UI", 9), wraplength=360, justify="right").pack(anchor="e")
        if len(reqs) > SITE_ROWS: tk.Label(w, text=f"ועוד {len(reqs) - SITE_ROWS} בקשות", bg=C["panel"], fg=C["mute"], font=("Segoe UI", 9, "bold")).pack(anchor="e")
        if len(reqs) > 1:
            cs = [c for c, _ in reqs]                                   # רק הבקשות שהיו בחלון כשהמורה לחץ, לא אחת שהגיעה באותו רגע
            bf = tk.Frame(w, bg=C["panel"]); bf.pack(fill=tk.X, pady=(6, 0))
            mkbtn(bf, f"✓ אשר את כל {len(cs)} הבקשות", C["ok"], "white", lambda: _site_act(answer_site_requests, cs, True), padx=14, pady=4).pack(side=tk.LEFT, padx=2)
            mkbtn(bf, "✕ דחה את כולן", "#fee2e2", "#991b1b", lambda: _site_act(answer_site_requests, cs, False), padx=14, pady=4).pack(side=tk.LEFT, padx=2)
        tk.Label(w, text="אישור פותח רק את הדף שהתבקש (כתובת ראשית = כל האתר). אם סוגרים את החלון, הבקשות מחכות בפס הסגול למעלה.", bg=C["panel"], fg=C["mute"], font=("Segoe UI", 8)).pack(anchor="e", pady=(4, 0))

    def _site_act(fn, *a):
        fn(*a); sync_site_requests_ui()

    def sync_site_requests_ui():
        reqs = list(exam_site_reqs.items())
        if reqs == site_shown[0]: return
        site_shown[0] = reqs
        if not reqs:
            if _site_win_alive(): site_win[0].destroy()
            site_win[0] = None; site_banner.pack_forget(); return
        site_banner_lbl.config(text="🌐 תלמיד במבחן מבקש לפתוח קישור" if len(reqs) == 1 else f"🌐 {len(reqs)} תלמידים במבחן מבקשים לפתוח קישור")
        if not site_banner.winfo_ismapped(): site_banner.pack(fill=tk.X, pady=1)
        new = {q["id"] for _, q in reqs} - site_known
        site_known.update(new)
        if new:
            app.bell(); _open_site_win()                                # בקשה חדשה מקפיצה את החלון גם אם נסגר
        elif _site_win_alive(): _fill_site_win(reqs)

    # ---------- תלמידים שיצאו מרשת בית הספר (נקודה חמה של טלפון) ----------
    off_banner = tk.Frame(alerts_holder, bg="#0f766e", padx=14, pady=5)
    off_banner_lbl = IconLabel(off_banner, text="", bg="#0f766e", fg="#ffffff", font=("Segoe UI", 11, "bold"))
    off_banner_lbl.pack(side=tk.RIGHT, padx=6)
    off_now, off_known, off_ack = [[]], set(), set()

    def _off_ok():
        off_ack.update(off_now[0]); off_banner.pack_forget()

    mkbtn(off_banner, "✓ הבנתי", "#ffffff", "#0f766e", _off_ok, padx=10, pady=2).pack(side=tk.LEFT, padx=3)

    def sync_off_school_ui(off, vis):
        """off = כל מי שמחוץ לרשת. בהתראה רק מי שמוצג בלוח, כדי שמורה לא תקבל התראות על כיתה אחרת."""
        back = {c for c in off_known | off_ack if c not in off and time.time() - active_students.get(c, {}).get("last_seen", 0) < 60}
        off_known.difference_update(back); off_ack.difference_update(back)          # חזר לרשת: יציאה נוספת תתריע שוב
        show = off_now[0] = sorted(c for c in off if off[c] != "home" and c in vis and c not in off_ack)
        if not show:
            if off_banner.winfo_ismapped(): off_banner.pack_forget()
            return
        def one(c):
            i = active_students.get(c, {}); win = _off_app(i)
            return (i.get("student_name") or c) + (f" ({win})" if win else "")
        txt = ", ".join(one(c) for c in show[:3]) + (f" ועוד {len(show) - 3}" if len(show) > 3 else "")
        off_banner_lbl.config(text="📱 \u202b" + ("יצא מרשת בית הספר: " if len(show) == 1 else "יצאו מרשת בית הספר: ") + txt + "\u202c")      # שם תוכנה באנגלית באמצע: בלי הסימנים האלה Windows הופך את סדר השמות
        if not off_banner.winfo_ismapped(): off_banner.pack(fill=tk.X, pady=1)
        if set(show) - off_known: app.bell()
        off_known.update(show)

    def _off_app(inf):
        w = str(inf.get("active_window") or "").strip("\u202a\u202b\u202c ")
        return "" if w in ("", "שולחן עבודה") else (w[:24] + "…" if len(w) > 25 else w)

    def get_vis():
        v = view_var.get()
        if v == VIEW_ALL: return dict(active_students)
        k = norm_class(class_var.get())
        if not k and v == VIEW_CLASS: return dict(active_students)   # אין כיתה עדיין: לא להשאיר לוח ריק
        out = {}
        for c, i in active_students.items():
            cl = i.get("classes") or []
            in_cls = bool(k) and any(norm_class(x) == k for x in cl)
            free = len(cl) == 0
            if (v == VIEW_CLASS and in_cls) or (v == VIEW_FREE and free) or (v == VIEW_CLASS_FREE and (in_cls or free)):
                out[c] = i
        return out

    def get_targets(ov=None):
        lic = licensed_set()
        if ov: return [ov] if ov in lic else []
        v = get_vis(); t = [c for c in v if c in checked_computers]
        t = t if t else list(v.keys())
        return [c for c in t if c in lic]       # רק מחשבים עם מושב ברישיון

    def restart_selected_cmd():
        tgs = get_targets()
        if not tgs:
            messagebox.showinfo("הפעלה מחדש", "אין כרגע מחשבים מחוברים ברשימה."); return
        n = len(tgs)
        if any(c in checked_computers for c in tgs):
            what = "המחשב המסומן" if n == 1 else f"{n} המחשבים המסומנים"
        else:
            what = "המחשב היחיד שמוצג" if n == 1 else f"כל {n} המחשבים שמוצגים"
        if not messagebox.askyesno("הפעלה מחדש", f"להפעיל מחדש את {what} ({view_var.get()})?\n\nעבודה שלא נשמרה במחשבי התלמידים תאבד.", icon="warning", default="no"): return
        broadcast_cmd({"command": "RESTART", "targets": tgs})

    def all_class_choices():
        update_school_classes()
        others = sorted(c for c in school_class_names() if c not in classes_list)
        return list(classes_list) + others

    def refresh_class_choices():
        cb.config(values=all_class_choices())

    def join_school_class(name):
        if name: reg_touch(name)            # הכיתה מופיעה גם אצל שאר המורים בבית הספר
        if name and name not in classes_list:
            classes_list.append(name); save_classes_list()
        refresh_class_choices(); class_var.set(name)

    def add_new_class_btn():
        nc = simpledialog.askstring("יצירת כיתה / הצטרפות לכיתה", "הזן שם כיתה (למשל: כיתה ח3 / מדעים ז1).\nאם הכיתה כבר קיימת בבית הספר – תצטרף אליה עם התלמידים שכבר משויכים אליה.")
        if nc and nc.strip():
            clean = " ".join(nc.split())
            same = find_school_class(clean)
            if same and same != clean:
                n = school_classes_seen.get(same, {}).get("n", 0)
                if not messagebox.askyesno("הכיתה כבר קיימת", f"בבית הספר כבר יש כיתה בשם '{same}' ({n} תלמידים משויכים).\nלהצטרף אליה במקום ליצור כיתה חדשה '{clean}'?\n(לא = ליצור כיתה חדשה בשם שהקלדת)"):
                    same = None
            join_school_class(same or clean)

    def delete_class_everywhere(cur, parent=None, confirm=True):
        """מחיקת כיתה לגמרי: מסיר את השיוך מכל המחשבים המחוברים ומוחק אותה מהרשימות. מחזיר True אם נמחקה."""
        if not cur: return False
        k = norm_class(cur)
        members = [c for c, i in active_students.items() if any(norm_class(x) == k for x in (i.get("classes") or []))]
        msg = f"למחוק את '{cur}'?\n\n"
        msg += (f"השיוך יוסר מ-{len(members)} המחשבים המחוברים שמשויכים אליה, והכיתה תימחק מהרשימה." if members else "אף מחשב מחובר לא משויך אליה – היא תימחק מהרשימה.")
        msg += "\n(מחשב כבוי שעדיין משויך אליה יחזיר אותה לרשימה כשיתחבר – אפשר למחוק שוב.)"
        if confirm and not messagebox.askyesno("מחיקת כיתה", msg, parent=parent or app): return False
        if members: bulk_unassign(members, [x for x in {y for c in members for y in _student_classes(c)} if norm_class(x) == k])
        forget_class(cur)
        return True

    def delete_class_btn():
        cur = class_var.get()
        if not cur:
            messagebox.showinfo("מחיקת כיתה", "לא נבחרה כיתה."); return
        if delete_class_everywhere(cur):
            ch = all_class_choices()
            cb.config(values=ch)
            class_var.set(classes_list[0] if classes_list else (ch[0] if ch else ""))

    def toggle_students_pill_btn():
        global students_pill_hidden
        students_pill_hidden = not students_pill_hidden
        cmd = "HIDE_PILL" if students_pill_hidden else "SHOW_PILL"
        broadcast_cmd({"command": cmd, "targets": get_targets()}, bypass_license=True)

    def open_guide_window():
        gw = tk.Toplevel(app); gw.title("מדריך הפעלה מהיר - iCademiA Control"); gw.geometry("640x520"); gw.configure(bg="#ffffff")
        tk.Label(gw, text="📖 מדריך הפעלה מהיר למורה (v29)", bg="#ffffff", fg=C["brand"], font=("Segoe UI", 13, "bold")).pack(pady=10)
        lines = [
            "1. שיוך עמדות ראשוני: בחר כיתה, ובתפריט '👥 כיתות' לחץ '🔍 שיוך'. מספרי עמדה יופיעו אצל התלמידים.",
            "   סמן/בטל סימון כדי לשייך או להסיר מחשבים מהכיתה.",
            "",
            "2. סימון תלמידים (☑): לחץ או גרור עם העכבר בעמודת ☑ בטבלה או על כרטיסי המסכים.",
            "   לחיצה על כותרת ☑ מסמנת/מבטלת סימון של כל הכיתה. קליק ימני פותח את כל הפעולות.",
            "",
            "3. הסתרת שורת התלמיד: לחיצה על '✕ הסתר' אצל התלמיד או '⚙️ הגדרות > 👁️ הצג/הסתר תגית'",
            "   אצל המורה מעלימה לחלוטין את השורה ממסך התלמיד.",
            "",
            "4. מחשבים ברשת אחרת (קווי ↔ Wi-Fi): לחץ '⚙️ הגדרות > 🌐 רשת' והוסף את הטווח של הרשת השנייה",
            "   (למשל 10.57.121.0/24). המורה סורק ישירות ומתחבר – בלי תלות ב-broadcast.",
            "",
            "5. משהו לא מתחבר? לחץ '⚙️ הגדרות > 🩺 אבחון': OPEN = תקין | REFUSED = הסוכן לא רץ |",
            "   TIMEOUT = חומת אש או בידוד AP חוסמים את פורט " + str(CTRL_PORT) + " (בקש ממנהל הרשת לפתוח).",
            "",
            "6. Veyon ממשיך לעבוד במקביל – iCademiA משתמש בפורט נפרד."
        ]
        txt = chr(10).join(lines)
        tk.Label(gw, text=txt, bg="#f8fafc", fg="#1e293b", font=("Segoe UI", 10), justify="right", padx=14, pady=12).pack(fill=tk.BOTH, expand=True, padx=14, pady=6)
        mkbtn(gw, "סגור הדרכה", C["brand"], "white", gw.destroy, padx=14, pady=5).pack(pady=8)

    def open_url_favorites_dialog(target_override=None):
        if not is_school_licensed(): return
        uw = tk.Toplevel(app); uw.title("🔗 רשימת אתרים מועדפים ושיגור מהיר"); uw.geometry("600x550"); uw.configure(bg="#ffffff")
        tk.Label(uw, text="בחר אתר לשיגור מיידי לתלמידים, או ערוך/הוסף אתר לרשימה הקבועה:", bg="#ffffff", fg="#1e1b4b", font=("Segoe UI", 10, "bold")).pack(pady=8)
        bpref_file = os.path.join(TDATA_DIR, "open_url_browser.json")
        bp_f, get_browser = browser_picker(uw, BROWSERS_OPEN, _load_json(bpref_file, {}).get("browser", ""), "#ffffff"); bp_f.pack(anchor="e", padx=16, pady=(0, 4))
        def _launch(u):
            b = get_browser()
            try: open(bpref_file, "w", encoding="utf-8").write(json.dumps({"browser": b}))
            except Exception: pass
            broadcast_cmd({"command": "OPEN_URL", "url": u, "browser": b, "targets": get_targets(target_override)}); uw.destroy()
        canvas_f = tk.Frame(uw, bg="#f8fafc"); canvas_f.pack(fill=tk.BOTH, expand=True, padx=14, pady=4)
        cvs = tk.Canvas(canvas_f, bg="#f8fafc", highlightthickness=0); sb = tk.Scrollbar(canvas_f, orient="vertical", command=cvs.yview)
        lf = tk.Frame(cvs, bg="#f8fafc", padx=8, pady=6)
        lf.bind("<Configure>", lambda e: cvs.configure(scrollregion=cvs.bbox("all")))
        cvs.create_window((0, 0), window=lf, anchor="nw"); cvs.configure(yscrollcommand=sb.set)
        cvs.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sb.pack(side=tk.RIGHT, fill=tk.Y)
        editing = {"idx": None}
        def _edit_fav(i):
            editing["idx"] = i
            e_tit.delete(0, tk.END); e_tit.insert(0, url_favorites[i].get("title", ""))
            e_url.delete(0, tk.END); e_url.insert(0, url_favorites[i].get("url", ""))
            add_btn.config(text="💾 שמור שינוי", bg="#f59e0b")
        def _render_favs():
            for w in lf.winfo_children(): w.destroy()
            if not url_favorites:
                tk.Label(lf, text="אין עדיין אתרים ברשימה - הוסף למטה.", bg="#f8fafc", fg="#64748b", font=("Segoe UI", 9)).pack(pady=10)
            for idx, item in enumerate(url_favorites):
                row = tk.Frame(lf, bg="#ffffff", pady=4, padx=6, highlightbackground="#e2e8f0", highlightthickness=1)
                row.pack(fill=tk.X, pady=2)
                tk.Label(row, text=f"{item.get('title')}  ({item.get('url')})", bg="#ffffff", fg="#1e293b", font=("Segoe UI", 9, "bold"), anchor="e", justify="right").pack(side=tk.RIGHT, fill=tk.X, expand=True)
                mkbtn(row, "🚀 שגר", "#4f46e5", "white",
                      (lambda u=item.get("url"): _launch(u)), font=("Segoe UI", 8, "bold"), padx=8, pady=1).pack(side=tk.LEFT, padx=3)
                mkbtn(row, "✏️ ערוך", "#e0e7ff", "#3730a3",
                      (lambda i=idx: _edit_fav(i)), font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=2)
                mkbtn(row, "🗑️", "#fee2e2", "#991b1b",
                      (lambda i=idx: (url_favorites.pop(i), save_url_favorites(), (editing.update(idx=None) or add_btn.config(text="➕ הוסף למועדפים", bg=C["ok"])) if editing["idx"] == i else None, _render_favs())), font=("Segoe UI", 8, "bold"), padx=5, pady=1).pack(side=tk.LEFT, padx=2)
        _render_favs()
        tk.Label(uw, text="כתובת (URL):", bg="#ffffff", fg="#475569", font=("Segoe UI", 8, "bold")).pack(anchor="e", padx=16)
        e_url = tk.Entry(uw, font=("Segoe UI", 9)); e_url.insert(0, "https://"); e_url.pack(fill=tk.X, padx=16, pady=(0, 4))
        tk.Label(uw, text="שם לתצוגה:", bg="#ffffff", fg="#475569", font=("Segoe UI", 8, "bold")).pack(anchor="e", padx=16)
        e_tit = tk.Entry(uw, font=("Segoe UI", 9)); e_tit.insert(0, "שם האתר"); e_tit.pack(fill=tk.X, padx=16, pady=(0, 4))
        add_f = tk.Frame(uw, bg="#ffffff", pady=6); add_f.pack(fill=tk.X, padx=14)
        def _cancel_edit():
            editing["idx"] = None; e_tit.delete(0, tk.END); e_tit.insert(0, "שם האתר"); e_url.delete(0, tk.END); e_url.insert(0, "https://")
            add_btn.config(text="➕ הוסף למועדפים", bg=C["ok"])
        def _add_fav():
            t, u = e_tit.get().strip(), ui.clean_url(e_url.get())
            if not t: return
            if not ui.valid_url(u):
                messagebox.showwarning("אתרים", "הכתובת לא תקינה. צריך להדביק כתובת מלאה, למשל https://example.com", parent=uw); return
            if editing["idx"] is not None:
                url_favorites[editing["idx"]] = {"title": t, "url": u}
            else:
                url_favorites.append({"title": t, "url": u})
            save_url_favorites(); _cancel_edit(); _render_favs()
        add_btn = mkbtn(add_f, "➕ הוסף למועדפים", C["ok"], "white", _add_fav, padx=10, pady=3); add_btn.pack(side=tk.RIGHT, padx=3)
        mkbtn(add_f, "ביטול עריכה", "#e2e8f0", "#334155", _cancel_edit, padx=10, pady=3).pack(side=tk.RIGHT, padx=3)

    def start_screen_broadcast():
        global teacher_broadcasting
        if teacher_broadcasting: return
        tgs = get_targets()
        if not broadcast_cmd({"command": "START_TEACHER_BROADCAST", "targets": tgs}): return
        teacher_broadcasting = True
        def _loop():
            while teacher_broadcasting and is_school_licensed():
                b64 = capture_teacher_screen_b64()
                if b64 and teacher_broadcasting:
                    broadcast_cmd({"command": "TEACHER_SCREEN_FRAME", "image_b64": b64, "targets": tgs}, bypass_license=True)
                time.sleep(1.5)
        threading.Thread(target=_loop, daemon=True).start()

    def stop_screen_broadcast():
        global teacher_broadcasting
        teacher_broadcasting = False
        tgs = get_targets()
        broadcast_cmd({"command": "STOP_TEACHER_BROADCAST", "targets": tgs}, bypass_license=True)

    def push_ota_students(targets_list):
        # בדיקת עדכון מיידית: המורה בודק את המקור, ואז מציע עדכון לתלמידים שגרסתם ישנה
        def run():
            check_updates(force_push=True)
            broadcast_cmd({"command": "OTA_UPDATE", "target_role": "student", "targets": list(targets_list) or "ALL"}, bypass_license=True)
        threading.Thread(target=run, daemon=True).start()

    def watch_live(comp=None):
        if not is_school_licensed(): return
        if not comp:
            sel = tr.selection()
            if not sel: return
            comp = sel[0]
        w = tk.Toplevel(app); w.title(f"מסך חי: {comp}"); w.geometry("760x480")
        lbl = tk.Label(w, text="טוען מסך...", bg="#e2e8f0", font=("Segoe UI", 13, "bold")); lbl.pack(fill=tk.BOTH, expand=True)
        def poll():
            if not w.winfo_exists() or not is_school_licensed(): return
            broadcast_cmd({"command": "REQUEST_SCREEN", "targets": [comp]})
            b64 = live_frames.get(comp, "")
            if b64:
                try: p = tk.PhotoImage(data=b64); lbl.config(image=p, text=""); lbl.image = p
                except Exception: pass
            w.after(1400, poll)
        poll()

    def edit_student_name_dialog(comp):
        if not is_school_licensed(): return
        cur_name = active_students.get(comp, {}).get("student_name", comp)
        nn = simpledialog.askstring("עריכת שם תלמיד", f"הזן שם חדש עבור {comp}:", initialvalue=cur_name)
        if nn and nn.strip():
            broadcast_cmd({"command": "SET_NAME", "targets": [comp], "student_name": nn.strip()})

    def open_pairing_dialog():
        if not is_school_licensed(): return
        ch = class_var.get()
        if not ch:
            messagebox.showinfo("בחר כיתה", "בחר כיתה מהרשימה או צור כיתה חדשה (➕ כיתה) לפני שיוך תלמידים.")
            return
        st_map = {}
        for idx, c in enumerate(sorted(active_students.keys()), start=1): st_map[c] = idx
        broadcast_cmd({"command": "SHOW_PAIRING", "station_numbers": st_map, "targets": "ALL"})
        dlg = tk.Toplevel(app); dlg.title(f"שיוך והסרת שיוך עמדות - {ch}"); dlg.geometry("600x600"); dlg.configure(bg="#ffffff")
        tk.Label(dlg, text=f"סמן עמדות לשיוך אל {ch} (בטל סימון להסרת שיוך):", bg="#ffffff", fg="#0f766e", font=("Segoe UI", 11, "bold")).pack(pady=(10, 4))
        top_f = tk.Frame(dlg, bg="#ffffff"); top_f.pack(fill=tk.X, padx=14)
        search_var = tk.StringVar()
        tk.Entry(top_f, textvariable=search_var, font=("Segoe UI", 10), justify="right").pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))
        tk.Label(top_f, text="🔎 חיפוש שם/מחשב:", bg="#ffffff", fg="#475569", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT, padx=4)
        sel_f = tk.Frame(dlg, bg="#ffffff"); sel_f.pack(fill=tk.X, padx=14, pady=(6, 2))
        canvas_f = tk.Frame(dlg, bg="#f8fafc"); canvas_f.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)
        cvs = tk.Canvas(canvas_f, bg="#f8fafc", highlightthickness=0); sb = tk.Scrollbar(canvas_f, orient="vertical", command=cvs.yview)
        lf = tk.Frame(cvs, bg="#f8fafc", padx=10, pady=8)
        lf.bind("<Configure>", lambda e: cvs.configure(scrollregion=cvs.bbox("all")))
        cvs.create_window((0, 0), window=lf, anchor="nw"); cvs.configure(yscrollcommand=sb.set)
        cvs.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sb.pack(side=tk.RIGHT, fill=tk.Y)
        vars_map = {c: tk.BooleanVar(value=(ch in active_students.get(c, {}).get("classes", []))) for c in st_map}
        rows = {}
        lic_now = licensed_set()
        n_ovf = sum(1 for c in st_map if c not in lic_now)
        ovf_note = tk.Label(sel_f, text=(f"⚠️ {n_ovf} מחשבים ללא מושב ברישיון (מסומנים באדום) - שיוך שלהם לא ישלח" if n_ovf else ""), bg="#ffffff", fg=C["bad"], font=("Segoe UI", 9, "bold"))
        ovf_note.pack(side=tk.LEFT, padx=6)
        def _build_rows():
            for w in lf.winfo_children(): w.destroy()
            rows.clear()
            for c, num in st_map.items():
                inf = active_students.get(c, {})
                is_lic = c in lic_now
                row_bg = "#f8fafc" if is_lic else "#fef2f2"
                row = tk.Frame(lf, bg=row_bg); row.pack(fill=tk.X, pady=3)
                tk.Checkbutton(row, variable=vars_map[c], text=("שייך" if is_lic else "⛔"), bg="#e0f2fe" if is_lic else row_bg, selectcolor="#ffffff", font=("Segoe UI", 10, "bold"), padx=6, cursor="hand2", state=("normal" if is_lic else "disabled")).pack(side=tk.RIGHT, padx=(0, 4))
                cur_c = ",".join(inf.get("classes", [])) or "לא משויך"
                ovf_note_txt = "" if is_lic else "  ⛔ אין מושב ברישיון"
                lbl_text = f"עמדה {num} | {inf.get('student_name') or c} ({c} - {inf.get('net_type','')} {inf.get('lan_ip','')})  [{cur_c}]{ovf_note_txt}"
                tk.Label(row, text=lbl_text, bg=row_bg, fg=("#1e293b" if is_lic else "#991b1b"), font=("Segoe UI", 10, "bold"), anchor="e", justify="right").pack(side=tk.RIGHT, padx=6, fill=tk.X, expand=True)
                rows[c] = (row, (inf.get("student_name") or "") + " " + c)
        _build_rows()
        def _apply_filter(*_a):
            q = search_var.get().strip().lower()
            for c, (row, hay) in rows.items():
                if q and q not in hay.lower(): row.pack_forget()
                else: row.pack(fill=tk.X, pady=3)
        search_var.trace_add("write", _apply_filter)
        def _select_visible(val):
            q = search_var.get().strip().lower()
            for c, (row, hay) in rows.items():
                if (not q or q in hay.lower()) and (not val or c in lic_now): vars_map[c].set(val)
        bind_select_all(dlg, lambda _w: _select_visible(True))
        mkbtn(sel_f, "☑️ בחר הכל (Ctrl+A)", "#e0f2fe", "#0369a1", lambda: _select_visible(True), font=("Segoe UI", 8, "bold"), padx=8, pady=2).pack(side=tk.RIGHT, padx=3)
        mkbtn(sel_f, "⬜ נקה הכל (בתצוגה)", "#f1f5f9", "#475569", lambda: _select_visible(False), font=("Segoe UI", 8, "bold"), padx=8, pady=2).pack(side=tk.RIGHT, padx=3)
        def _save_pair():
            for c, v in vars_map.items():
                was_in = ch in active_students.get(c, {}).get("classes", [])
                if v.get():
                    if c not in lic_now: continue      # ⛔ אין מושב - הצ'קבוקס מנוטרל ממילא, אבל נשמור גם כאן ליתר ביטחון
                    broadcast_cmd({"command": "ASSIGN_CLASS", "targets": [c], "class_name": ch})
                    active_students.get(c, {}).setdefault("classes", [])
                    if ch not in active_students[c]["classes"]: active_students[c]["classes"].append(ch)
                elif was_in:
                    broadcast_cmd({"command": "UNASSIGN_CLASS", "targets": [c], "class_name": ch})
                    if ch in active_students[c]["classes"]: active_students[c]["classes"].remove(ch)
            broadcast_cmd({"command": "DISMISS_PAIRING", "targets": "ALL"})
            dlg.destroy()
        def _cancel_pair():
            broadcast_cmd({"command": "DISMISS_PAIRING", "targets": "ALL"})
            dlg.destroy()
        dlg.protocol("WM_DELETE_WINDOW", _cancel_pair)
        bf = tk.Frame(dlg, bg="#ffffff"); bf.pack(fill=tk.X, padx=14, pady=10)
        mkbtn(bf, "✅ שמור שיוכים לכיתה", "#0d9488", "white", _save_pair, padx=12, pady=5).pack(side=tk.RIGHT, padx=4)
        mkbtn(bf, "ביטול", "#e2e8f0", "#334155", _cancel_pair, padx=12, pady=5).pack(side=tk.LEFT, padx=4)

    def unassign_selected_cmd():
        if not is_school_licensed(): return
        ch = class_var.get()
        tgs = get_targets()
        if not tgs: return
        broadcast_cmd({"command": "UNASSIGN_CLASS", "targets": tgs, "class_name": ch})
        for c in tgs:
            if c in active_students and ch in active_students[c].get("classes", []):
                active_students[c]["classes"].remove(ch)

    def _student_classes(comp):
        return list(active_students.get(comp, {}).get("classes", []) or [])

    def assign_student_class(comp, cl):
        if not comp: return
        if not cl:
            messagebox.showinfo("בחר כיתה", "בחר כיתה מהרשימה או צור כיתה חדשה (➕ כיתה) קודם."); return
        if not broadcast_cmd({"command": "ASSIGN_CLASS", "targets": [comp], "class_name": cl}): return
        reg_touch(cl)
        lst = active_students.get(comp, {}).setdefault("classes", []) if comp in active_students else None
        if lst is not None and cl not in lst: lst.append(cl)

    def unassign_student_classes(comp, cls):
        # הסרת שיוך לכל כיתה ברשימה – גם כיתות שאינן ברשימת הכיתות של המורה הנוכחי
        if not comp: return
        for cl in list(cls):
            if not cl: continue
            broadcast_cmd({"command": "UNASSIGN_CLASS", "targets": [comp], "class_name": cl})
            lst = active_students.get(comp, {}).get("classes", [])
            if cl in lst: lst.remove(cl)

    def clear_student_classes(comp):
        # CLEAR_CLASSES מנקה גם שמות עם רווחים/תווים שונים; UNASSIGN לכל כיתה – לסוכנים בגרסה ישנה
        if not comp: return
        cur = _student_classes(comp)
        broadcast_cmd({"command": "CLEAR_CLASSES", "targets": [comp]})
        unassign_student_classes(comp, cur)
        if comp in active_students: active_students[comp]["classes"] = []

    def show_student_info(comp):
        if not comp: return
        inf = active_students.get(comp, {})
        cur = _student_classes(comp)
        cls_txt = "\n".join(f"  • {x}" + ("" if x in classes_list else "  (לא שלי)") for x in cur) or "  לא משויך לאף כיתה"
        messagebox.showinfo("פרטי תלמיד", f"שם: {inf.get('student_name') or comp}\nמחשב: {comp}\nכתובת: {inf.get('lan_ip', '')} ({inf.get('net_type', '')})\nגרסת סוכן: {inf.get('version', '')}\nרישיון: {'יש מושב' if comp in licensed_set() else 'אין מושב'}\nמצב קבלת פקודות: {student_issue(comp, inf) or 'תקין'}\n\nכיתות:\n{cls_txt}")

    def bulk_assign(comps, cls):
        """שיוך מספר מחשבים לכיתות – פקודה אחת לכל כיתה (רק מחשבים עם מושב)."""
        comps = [c for c in comps if c]
        if not comps or not cls: return 0
        lic = licensed_set()
        ok = [c for c in comps if c in lic]
        if not ok:
            messagebox.showwarning("אין מושב", "לאף אחד מהמחשבים שנבחרו אין מושב ברישיון – לא ניתן לשייך אותם."); return 0
        for cl in cls:
            reg_touch(cl)
            broadcast_cmd({"command": "ASSIGN_CLASS", "targets": list(ok), "class_name": cl})
            for c in ok:
                lst = active_students.get(c, {}).setdefault("classes", []) if c in active_students else None
                if lst is not None and cl not in lst: lst.append(cl)
        return len(ok)

    def bulk_unassign(comps, cls=None):
        """הסרת שיוך ממספר מחשבים. cls=None = כל השיוכים. לא דורש מושב."""
        comps = [c for c in comps if c]
        if not comps: return 0
        if cls is None:
            broadcast_cmd({"command": "CLEAR_CLASSES", "targets": list(comps)})
            allc = sorted({x for c in comps for x in _student_classes(c)})
            for cl in allc: broadcast_cmd({"command": "UNASSIGN_CLASS", "targets": list(comps), "class_name": cl})
            for c in comps:
                if c in active_students: active_students[c]["classes"] = []
            return len(comps)
        for cl in cls:
            broadcast_cmd({"command": "UNASSIGN_CLASS", "targets": list(comps), "class_name": cl})
            k = norm_class(cl)
            for c in comps:
                if c in active_students:
                    active_students[c]["classes"] = [x for x in _student_classes(c) if norm_class(x) != k]
        return len(comps)

    assign_mgr_win = [None]
    def open_assign_manager():
        if assign_mgr_win[0] is not None and assign_mgr_win[0].winfo_exists():
            assign_mgr_win[0].lift(); return
        w = tk.Toplevel(app); assign_mgr_win[0] = w
        w.title("🏷️ ניהול שיוכים לכיתות – כל המחשבים"); w.geometry("1180x720"); w.minsize(1000, 600); w.configure(bg="#ffffff")
        tk.Label(w, text="קליק על מחשב מסמן ☑ / מבטל. סמן כיתות מימין (או הקלד שם), ולחץ על פעולה. עובד גם על כיתות שלא קיימות ברשימה.",
                 bg="#f0f9ff", fg="#0369a1", font=("Segoe UI", 10, "bold"), anchor="e", justify="right").pack(fill=tk.X, ipady=5)
        body = tk.Frame(w, bg="#ffffff"); body.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        # ----- צד ימין: כיתות -----
        right = tk.Frame(body, bg="#ffffff", width=300); right.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0)); right.pack_propagate(False)
        tk.Label(right, text="כיתות – קליק לסימון ☑ (אפשר כמה):", bg="#ffffff", fg="#334155", font=("Segoe UI", 10, "bold"), anchor="e").pack(fill=tk.X)
        lb_f = tk.Frame(right, bg="#ffffff"); lb_f.pack(fill=tk.BOTH, expand=True, pady=4)
        cls_lb = tk.Listbox(lb_f, selectmode=tk.MULTIPLE, font=("Segoe UI", 10), justify="right", exportselection=False, activestyle="none")
        lsb = tk.Scrollbar(lb_f, orient="vertical", command=cls_lb.yview); cls_lb.configure(yscrollcommand=lsb.set)
        cls_lb.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True); lsb.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(right, text="או הקלד שם כיתה (גם חדשה / שלא קיימת):", bg="#ffffff", fg="#475569", font=("Segoe UI", 9, "bold"), anchor="e").pack(fill=tk.X, pady=(6, 0))
        typed_var = tk.StringVar()
        tk.Entry(right, textvariable=typed_var, font=("Segoe UI", 11), justify="right").pack(fill=tk.X, pady=3)
        cls_names = []

        cls_sel = set()
        def _cls_label(c):
            n = sum(1 for inf in active_students.values() if c in (inf.get("classes") or []))
            return f"{'☑' if c in cls_sel else '☐'}  {'⭐' if c in classes_list else '🏫'} {c}  ({n})"
        def _on_cls_select(e=None):
            cls_sel.clear(); cls_sel.update(cls_names[i] for i in cls_lb.curselection() if i < len(cls_names))
            for i, c in enumerate(cls_names):
                cls_lb.delete(i); cls_lb.insert(i, _cls_label(c))
                if c in cls_sel: cls_lb.selection_set(i)
        cls_lb.bind("<<ListboxSelect>>", _on_cls_select)

        def _fill_classes():
            update_school_classes()
            names = list(classes_list) + sorted(c for c in school_class_names() if c not in classes_list)
            for inf in list(active_students.values()):
                for x in (inf.get("classes") or []):
                    if x and x not in names: names.append(x)
            cls_names[:] = names
            y0 = cls_lb.yview()[0]
            cls_sel.intersection_update(names)
            cls_lb.delete(0, tk.END)
            for i, c in enumerate(names):
                cls_lb.insert(tk.END, _cls_label(c))
                if c in cls_sel: cls_lb.selection_set(i)
            cls_lb.yview_moveto(y0)

        def chosen_classes():
            out = [c for c in cls_names if c in cls_sel]
            t = " ".join(typed_var.get().split())
            if t:
                out.append(find_school_class(t) or t)
            seen = []
            for c in out:
                if c not in seen: seen.append(c)
            return seen

        # ----- צד שמאל: מחשבים -----
        left = tk.Frame(body, bg="#ffffff"); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ff = tk.Frame(left, bg="#ffffff"); ff.pack(fill=tk.X)
        search_var = tk.StringVar(); flt_var = tk.StringVar(value="כל המחשבים")
        tk.Entry(ff, textvariable=search_var, font=("Segoe UI", 10), justify="right", width=22).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Label(ff, text="🔎 חיפוש:", bg="#ffffff", fg="#475569", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)
        flt_cb = ttk.Combobox(ff, textvariable=flt_var, state="readonly", width=26)
        flt_cb.pack(side=tk.RIGHT, padx=8)
        tk.Label(ff, text="הצג:", bg="#ffffff", fg="#475569", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)
        cols = ("classes", "seat", "ip", "comp", "name", "chk")
        tv_f = tk.Frame(left, bg="#ffffff"); tv_f.pack(fill=tk.BOTH, expand=True, pady=6)
        tv = ttk.Treeview(tv_f, columns=cols, show="headings", selectmode="extended")
        for c, t, wd in (("chk", "☑", 36), ("name", "שם תלמיד", 150), ("comp", "מחשב", 115), ("ip", "כתובת", 100), ("seat", "מושב", 48), ("classes", "כיתות משויכות", 220)):
            tv.heading(c, text=t); tv.column(c, width=wd, minwidth=(36 if c == "chk" else 40), anchor=("center" if c == "chk" else "e"), stretch=(c != "chk"))
        tv.heading("chk", text="☑", command=lambda: (tv.selection_remove(tv.selection()) if len(tv.selection()) == len(tv.get_children()) else tv.selection_set(tv.get_children())))
        tv.tag_configure("foreign", foreground="#92400e"); tv.tag_configure("none", foreground="#64748b"); tv.tag_configure("noseat", foreground="#991b1b")
        tsb = tk.Scrollbar(tv_f, orient="vertical", command=tv.yview); tv.configure(yscrollcommand=tsb.set)
        tv.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); tsb.pack(side=tk.RIGHT, fill=tk.Y)
        sel_bar = tk.Frame(left, bg="#ffffff"); sel_bar.pack(fill=tk.X)
        status_lbl = tk.Label(left, text="", bg="#ffffff", fg="#0f766e", font=("Segoe UI", 9, "bold"), anchor="e"); status_lbl.pack(fill=tk.X, pady=(4, 0))

        def _filter_options():
            return ["כל המחשבים", "משויכים לכיתה כלשהי", "לא משויכים לאף כיתה", "עם כיתות שאינן שלי"] + [f"בכיתה: {c}" for c in cls_names]

        def _match(c, inf):
            f = flt_var.get(); cl = inf.get("classes") or []
            if f == "לא משויכים לאף כיתה" and cl: return False
            if f == "משויכים לכיתה כלשהי" and not cl: return False
            if f == "עם כיתות שאינן שלי" and not any(x not in classes_list for x in cl): return False
            if f.startswith("בכיתה: ") and f[7:] not in cl: return False
            q = search_var.get().strip().lower()
            if q and q not in ((inf.get("student_name") or "") + " " + c + " " + (inf.get("lan_ip") or "") + " " + " ".join(cl)).lower(): return False
            return True

        def _fill_students():
            sel = set(tv.selection()); y0 = tv.yview()[0]
            lic = licensed_set()
            for iid in tv.get_children(): tv.delete(iid)
            for c in sorted(active_students.keys(), key=lambda k: ((active_students[k].get("student_name") or k).lower())):
                inf = active_students.get(c, {})
                if not _match(c, inf): continue
                cl = inf.get("classes") or []
                txt = " , ".join(x if x in classes_list else f"{x} (לא שלי)" for x in cl) or "— לא משויך —"
                tag = "noseat" if c not in lic else ("foreign" if any(x not in classes_list for x in cl) else ("none" if not cl else ""))
                tv.insert("", tk.END, iid=c, values=(txt, "✔" if c in lic else "⛔", inf.get("lan_ip", ""), c, inf.get("student_name") or c, "☐"), tags=(tag,))
            keep = [i for i in sel if tv.exists(i)]
            if keep: tv.selection_set(keep)
            tv.yview_moveto(y0)
            _sync_checks()

        def _upd_status(msg=None):
            n_sel = len(tv.selection()); n_all = len(tv.get_children())
            status_lbl.config(text=(msg + "   |   " if msg else "") + f"נבחרו {n_sel} מתוך {n_all} מחשבים בתצוגה")
        def _sync_checks(e=None):
            sel = set(tv.selection())
            for iid in tv.get_children(): tv.set(iid, "chk", "☑" if iid in sel else "☐")
            _upd_status()
        tv.bind("<<TreeviewSelect>>", _sync_checks)
        def _tv_click(e):
            if tv.identify_region(e.x, e.y) != "cell": return None
            r = tv.identify_row(e.y)
            if r: tv.selection_toggle(r)
            return "break"      # קליק = סימון/ביטול סימון (בלי צורך ב-Ctrl)
        tv.bind("<Button-1>", _tv_click)

        def _sel_all(): tv.selection_set(tv.get_children())
        def _sel_none(): tv.selection_remove(tv.selection())
        def _ctrl_a(wdg):
            if wdg is cls_lb:                      # ברשימת הכיתות: בוחר את כל הכיתות
                _cls_all(True); return             # מעדכן גם את סימוני ☑
            _sel_all(); tv.focus_set()
        bind_select_all(w, _ctrl_a)
        mkbtn(sel_bar, "☑️ בחר הכל (Ctrl+A)", "#e0f2fe", "#0369a1", _sel_all, font=("Segoe UI", 8, "bold"), padx=8, pady=2).pack(side=tk.RIGHT, padx=3)
        mkbtn(sel_bar, "⬜ נקה בחירה", "#f1f5f9", "#475569", _sel_none, font=("Segoe UI", 8, "bold"), padx=8, pady=2).pack(side=tk.RIGHT, padx=3)
        mkbtn(sel_bar, "✔ סמן את המסומנים בלוח הראשי", "#f1f5f9", "#475569", lambda: tv.selection_set([c for c in checked_computers if tv.exists(c)]), font=("Segoe UI", 8, "bold"), padx=8, pady=2).pack(side=tk.RIGHT, padx=3)

        def _need_sel():
            s_ = list(tv.selection())
            if not s_: messagebox.showinfo("בחר מחשבים", "בחר קודם מחשב אחד או יותר ברשימה.", parent=w)
            return s_
        def _need_cls():
            c_ = chosen_classes()
            if not c_: messagebox.showinfo("בחר כיתה", "בחר כיתה מהרשימה או הקלד שם כיתה.", parent=w)
            return c_

        def act_add():
            comps = _need_sel()
            if not comps: return
            cls = _need_cls()
            if not cls: return
            n = bulk_assign(comps, cls)
            typed_var.set(""); _refresh_all(f"✅ שויכו {n} מחשבים ל: {', '.join(cls)}")
        def act_remove():
            comps = _need_sel()
            if not comps: return
            cls = _need_cls()
            if not cls: return
            n = bulk_unassign(comps, cls)
            typed_var.set(""); _refresh_all(f"➖ הוסר שיוך ל: {', '.join(cls)} מ-{n} מחשבים")
        def act_move():
            comps = _need_sel()
            if not comps: return
            cls = _need_cls()
            if not cls: return
            if not messagebox.askyesno("העברה לכיתה", f"להסיר מ-{len(comps)} המחשבים את כל השיוכים הקיימים ולשייך אותם רק ל: {', '.join(cls)}?", parent=w): return
            bulk_unassign(comps, None); n = bulk_assign(comps, cls)
            typed_var.set(""); _refresh_all(f"🔁 {n} מחשבים הועברו ל: {', '.join(cls)}")
        def act_foreign():
            comps = _need_sel()
            if not comps: return
            fx = sorted({x for c in comps for x in _student_classes(c) if x not in classes_list})
            if not fx: _upd_status("אין כיתות שאינן שלך אצל המחשבים שנבחרו"); return
            if not messagebox.askyesno("הסרת כיתות שאינן שלי", f"להסיר את השיוכים הבאים מ-{len(comps)} מחשבים?\n\n" + "\n".join(fx), parent=w): return
            bulk_unassign(comps, fx); _refresh_all(f"🧹 הוסרו {len(fx)} כיתות שאינן שלך")
        def act_clear():
            comps = _need_sel()
            if not comps: return
            if not messagebox.askyesno("ניקוי כל השיוכים", f"להסיר את כל השיוכים (כולל של מורים אחרים) מ-{len(comps)} מחשבים?", parent=w): return
            n = bulk_unassign(comps, None); _refresh_all(f"🗑️ נוקו כל השיוכים מ-{n} מחשבים")
        def act_join():
            cls = _need_cls()
            if not cls: return
            for c in cls:
                reg_touch(c)
                if c not in classes_list: classes_list.append(c)
            save_classes_list(); refresh_class_choices(); _refresh_all(f"⭐ נוספו לכיתות שלי: {', '.join(cls)}")
        def act_select_class_members():
            cls = _need_cls()
            if not cls: return
            ks = {norm_class(c) for c in cls}
            ids = [c for c in tv.get_children() if any(norm_class(x) in ks for x in _student_classes(c))]
            tv.selection_set(ids); _upd_status(f"נבחרו כל המחשבים בכיתות: {', '.join(cls)}")

        af = tk.LabelFrame(right, text="פעולות על המחשבים שנבחרו", bg="#ffffff", fg="#334155", font=("Segoe UI", 9, "bold"), padx=6, pady=4)
        af.pack(fill=tk.X, pady=(8, 0))
        for txt, bg, fg, fn in (("➕ הוסף שיוך לכיתה", "#0d9488", "white", act_add),
                                ("➖ הסר שיוך מהכיתה", "#e11d48", "white", act_remove),
                                ("🔁 העבר לכיתה (במקום הקיימות)", "#0369a1", "white", act_move),
                                ("🧹 הסר כיתות שאינן שלי", "#fef3c7", "#92400e", act_foreign),
                                ("🗑️ נקה את כל השיוכים", "#ffe4e6", "#9f1239", act_clear)):
            mkbtn(af, txt, bg, fg, fn, font=("Segoe UI", 9, "bold"), padx=8, pady=3).pack(fill=tk.X, pady=2)
        cf0 = tk.Frame(right, bg="#ffffff"); cf0.pack(fill=tk.X, before=lb_f)
        def _cls_all(v):
            cls_sel.clear()
            if v: cls_sel.update(cls_names)
            _fill_classes()
        mkbtn(cf0, "☑ סמן הכל", "#e0f2fe", "#0369a1", lambda: _cls_all(True), font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.RIGHT, padx=2)
        mkbtn(cf0, "☐ נקה", "#f1f5f9", "#475569", lambda: _cls_all(False), font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.RIGHT, padx=2)
        mkbtn(cf0, "🏫 סמן כיתות שאינן שלי", "#fef3c7", "#92400e", lambda: (cls_sel.clear(), cls_sel.update(c for c in cls_names if c not in classes_list), _fill_classes()), font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.RIGHT, padx=2)
        cf2 = tk.Frame(right, bg="#ffffff"); cf2.pack(fill=tk.X, pady=(6, 0))
        mkbtn(cf2, "🎯 בחר את תלמידי הכיתה", "#e0f2fe", "#0369a1", act_select_class_members, font=("Segoe UI", 8, "bold"), padx=6, pady=2).pack(side=tk.RIGHT, padx=2)
        mkbtn(cf2, "⭐ הוסף לכיתות שלי", "#fef3c7", "#92400e", act_join, font=("Segoe UI", 8, "bold"), padx=6, pady=2).pack(side=tk.LEFT, padx=2)
        def act_delete_class():
            cls = _need_cls()
            if not cls: return
            if len(cls) > 1:
                if not messagebox.askyesno("מחיקת כיתות", f"למחוק {len(cls)} כיתות לגמרי?\n\n" + "\n".join(cls) + "\n\nהשיוך יוסר מכל המחשבים המחוברים, והכיתות יימחקו מהרשימות.", parent=w): return
                done = [c for c in cls if delete_class_everywhere(c, parent=w, confirm=False)]
            else:
                done = [c for c in cls if delete_class_everywhere(c, parent=w)]
            if done:
                refresh_class_choices()
                if class_var.get() in done: class_var.set(classes_list[0] if classes_list else "")
                typed_var.set(""); cls_lb.selection_clear(0, tk.END); cls_sel.clear()
                _refresh_all(f"🗑️ נמחקו: {', '.join(done)}")
        mkbtn(right, "🗑️ מחק את הכיתות המסומנות לגמרי", "#ffe4e6", "#9f1239", act_delete_class, font=("Segoe UI", 8, "bold"), padx=6, pady=2).pack(fill=tk.X, pady=(4, 0))

        def _refresh_all(msg=None):
            _fill_classes()
            flt_cb.config(values=_filter_options())
            if flt_var.get() not in _filter_options(): flt_var.set("כל המחשבים")
            _fill_students()
            if msg: _upd_status(msg); status_lbl.after(6000, lambda: status_lbl.winfo_exists() and _upd_status())
        search_var.trace_add("write", lambda *a: _fill_students())
        flt_cb.bind("<<ComboboxSelected>>", lambda e: _fill_students())
        _refresh_all()
        def _auto():
            if not w.winfo_exists(): return
            try:
                # לא מרעננים בזמן שהמשתמש בוחר/מקליד – רק נתונים, הבחירה נשמרת
                _refresh_all()
            except Exception: pass
            w.after(3000, _auto)
        w.after(3000, _auto)
        w.protocol("WM_DELETE_WINDOW", lambda: (assign_mgr_win.__setitem__(0, None), w.destroy()))

    def set_mode_ui(m):
        global display_mode
        display_mode = m
        mode_btn.config(text=rtl(_mode_text()))
        for k in list(card_widgets.keys()):
            try: card_widgets[k]["f"].destroy()
            except Exception: pass
        card_widgets.clear()
        _place_panes()
        app.after_idle(_view_changed)       # מציגים מיד, בלי לחכות לרענון

    def _place_panes():
        """מציג את הרשימה, את תמונות המחשבים או את שניהם, לפי התצוגה שנבחרה."""
        for p in main_pane.panes(): main_pane.forget(p)
        if display_mode == "LIST": list_head.pack(fill=tk.X, before=tr_scroll)
        else: list_head.pack_forget()
        if display_mode != "SCREENS": main_pane.add(top_table_frame, weight=1)
        if display_mode != "LIST": main_pane.add(sg_outer, weight=5)

    # ----- סרגל כלים -----
    top = tk.Frame(app, bg="#ffffff", pady=5, padx=8, highlightbackground=C["line"], highlightthickness=1); top.pack(fill=tk.X)
    cb = ttk.Combobox(top, textvariable=class_var, values=list(classes_list), state="readonly", width=14, font=("Segoe UI", 10, "bold")); cb.pack(side=tk.RIGHT, padx=2)
    cb.config(postcommand=refresh_class_choices)
    cls_info_lbl = tk.Label(top, text="", bg="#ffffff", fg="#475569", font=("Segoe UI", 8, "bold"))
    join_btn = mkbtn(top, "⭐ הוסף לכיתות שלי", "#fef3c7", "#92400e", lambda: join_school_class(class_var.get()), font=("Segoe UI", 8, "bold"), padx=7, pady=2)
    def update_class_info():
        ch = class_var.get()
        n_on = sum(1 for i in active_students.values() if ch and ch in (i.get("classes") or []))
        if not ch:
            cls_info_lbl.config(text="⚠️ בחר או צור כיתה", fg=C["bad"]); join_btn.pack_forget()
        elif ch in classes_list:
            cls_info_lbl.config(text=rtl(f"{n_on} תלמידים"), fg="#475569"); join_btn.pack_forget()
        else:
            cls_info_lbl.config(text=f"🏫 כיתה של בית הספר · {n_on} תלמידים", fg="#92400e")
            if not join_btn.winfo_ismapped(): join_btn.pack(side=tk.RIGHT, padx=2, after=cls_info_lbl)
    cls_info_lbl.pack(side=tk.RIGHT, padx=4)
    def _classes_menu_state(m):
        st = "normal" if is_school_licensed() else "disabled"
        for label in ("🔍 שיוך", "🚫 הסר שיוך"): m.entryconfig(label, state=st)
    classes_btn = drop_btn(top, "👥 כיתות ▾", [
        ("➕ כיתה חדשה", add_new_class_btn),
        ("🗑️ מחק כיתה", delete_class_btn),
        ("🏷️ ניהול שיוכים", open_assign_manager),
        ("🔍 שיוך", open_pairing_dialog),
        ("🚫 הסר שיוך", unassign_selected_cmd)
    ], before_open=_classes_menu_state)
    classes_btn.box.pack(side=tk.RIGHT, padx=4)
    tk.Label(top, text="הצג:", bg="#ffffff", fg="#475569", font=("Segoe UI", 8, "bold")).pack(side=tk.RIGHT, padx=(10, 1))
    view_cb = ttk.Combobox(top, textvariable=view_var, values=[VIEW_ALL, VIEW_CLASS, VIEW_CLASS_FREE, VIEW_FREE], state="readonly", width=19, font=("Segoe UI", 9, "bold"))
    view_cb.pack(side=tk.RIGHT, padx=1)
    view_count_lbl = tk.Label(top, text="", bg="#ffffff", fg="#64748b", font=("Segoe UI", 8, "bold"))
    view_count_lbl.pack(side=tk.RIGHT, padx=(1, 4))
    def _view_changed(*_a):
        try: _refresh_body()
        except Exception: pass
    view_cb.bind("<<ComboboxSelected>>", _view_changed)
    class_var.trace_add("write", lambda *a: app.after_idle(_view_changed))
    MODES = {"SCREENS": "🖥️ מחשבים", "LIST": "📋 רשימה", "BOTH": "📋+🖥️ משולב"}
    def _mode_text(): return f"תצוגה: {split_icon(MODES[display_mode])[1]} ▾"
    mode_btn = drop_btn(top, "🖥️ " + _mode_text(), [(t, lambda m=m: set_mode_ui(m)) for m, t in MODES.items()])
    mode_btn.box.pack(side=tk.RIGHT, padx=3)

    settings_btn = drop_btn(top, "⚙️ הגדרות ▾", [
        ("🚀 עדכונים", open_update_dialog),
        ("🔑 רישיון", open_license_dialog),
        ("👁️ הצג/הסתר תגית תלמיד", toggle_students_pill_btn),
        ("🌐 רשת", open_network_dialog),
        ("🩺 אבחון", open_diag_window),
        ("📖 הדרכה", open_guide_window)
    ])
    settings_btn.box.pack(side=tk.LEFT, padx=2)

    # ----- כפתורי הפעולה במהלך שיעור; השאר תחת "עוד" -----
    cf = tk.Frame(app, bg=C["bg"], padx=6, pady=4); cf.pack(fill=tk.X, padx=8, pady=2)
    act_font = ("Segoe UI", 8 if IS_COMPACT_14 else 9, "bold")
    btns = [
        ("🔒 החשך", lambda: broadcast_cmd({"command": "LOCK", "targets": get_targets()})),
        ("🔓 שחרר", lambda: broadcast_cmd({"command": "UNLOCK", "targets": get_targets()})),
        ("📺 שדר מסך", start_screen_broadcast),
        ("⏹️ עצור שידור", stop_screen_broadcast),
        ("💬 הודעה", lambda: (lambda m: broadcast_cmd({"command": "TEACHER_MSG", "text": m, "targets": get_targets()}) if m else None)(simpledialog.askstring("הודעה", "הקלד הודעה:"))),
        ("🔗 אתרים", lambda: open_url_favorites_dialog()),
        ("🛡️ מבחן", lambda: ask_exam(get_targets())),
        ("❌ צא ממבחן", lambda: broadcast_cmd({"command": "EXIT_EXAM", "targets": get_targets()})),
        ("🔄 הפעל מחדש", restart_selected_cmd)
    ]
    btn_widgets = [soft_btn(cf, t, cm, font=act_font, padx=3, pady=5) for t, cm in btns]
    btn_widgets.append(drop_btn(cf, "⋯ עוד ▾", [
        ("🪪 שמות", lambda: broadcast_cmd({"command": "ASK_NAME", "targets": get_targets()})),
        ("🆘 SOS", lambda: (lambda ch: messagebox.showinfo("SOS", f"קוד שחרור: {compute_sos_pin(ch)}") if ch else None)(simpledialog.askstring("SOS", "קוד אתגר:")))
    ], font=act_font, padx=3, pady=5))
    for i, b in enumerate(btn_widgets):
        cf.columnconfigure(i, weight=1, uniform="b")
        b.box.grid(row=0, column=i, sticky="ew", padx=3, pady=1)

    # ----- שורת סטטוס תחתונה + צ'אט -----
    status_bar = tk.Frame(app, bg=C["dark"], padx=10, pady=3); status_bar.pack(fill=tk.X, side=tk.BOTTOM)
    status_lbl = tk.Label(status_bar, text="", bg=C["dark"], fg="#94a3b8", font=("Segoe UI", 8)); status_lbl.pack(side=tk.RIGHT)
    tk.Label(status_bar, text="Veyon נפרד · פורט בקרה TCP " + str(CTRL_PORT), bg=C["dark"], fg="#64748b", font=("Segoe UI", 8)).pack(side=tk.LEFT)

    chat_f = tk.LabelFrame(app, text="הודעות צ'אט מתלמידים", bg="#ffffff", fg="#475569", font=("Segoe UI", 8, "bold"), padx=6, pady=1)
    chat_f.pack(fill=tk.X, padx=8, pady=1, side=tk.BOTTOM)
    chat_lb = tk.Listbox(chat_f, height=2, font=("Segoe UI", 8), bd=0, bg="#f8fafc", highlightthickness=0); chat_lb.pack(fill=tk.X)

    main_pane = ttk.PanedWindow(app, orient=tk.VERTICAL)
    main_pane.pack(fill=tk.BOTH, expand=True, padx=8, pady=2)

    row_box = 20 if IS_COMPACT_14 else 22
    style.configure("Board.Treeview", rowheight=row_box + 6)
    style.map("Board.Treeview", background=[("selected", "#e2e8f0")], foreground=[("selected", "#0f172a")])     # אפור, כדי שלא ייראה כמו שורה מסומנת
    style.layout("Board.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [("Treeitem.image", {"sticky": ""})]})])
    row_imgs = {on: checkbox_photo(row_box, on) for on in (False, True)}
    top_table_frame = tk.Frame(main_pane, bg="#ffffff", highlightbackground=C["line"], highlightthickness=1)
    tr_scroll = ttk.Scrollbar(top_table_frame, orient="vertical")
    tr = ttk.Treeview(top_table_frame, style="Board.Treeview", columns=("Name", "Comp", "IP", "Net", "Battery", "Classes", "Win", "State"), show="tree headings", selectmode="none", height=3 if IS_COMPACT_14 else 4, yscrollcommand=tr_scroll.set)
    tr_scroll.config(command=tr.yview)
    tr_scroll.pack(side=tk.LEFT, fill=tk.Y)
    for col, txt_, w in [("Name","שם תלמיד",160),("Comp","מחשב",110),("IP","כתובת IP",105),("Net","רשת",70),("Battery","סוללה",70),("Classes","כיתות",115),("Win","חלון פעיל",170),("State","מצב",95)]:
        tr.heading(col, text=txt_); tr.column(col, width=w, anchor="center")
    tr.column("#0", width=row_box + 24, minwidth=row_box + 24, stretch=False, anchor="center")
    tr.tag_configure("marked_row", background="#bfdbfe", foreground="#0c4a6e")
    tr.tag_configure("help_row", background="#fef3c7", foreground="#92400e")
    tr.tag_configure("locked_row", background="#fee2e2", foreground="#991b1b")
    tr.tag_configure("exam_row", background="#f3e8ff", foreground="#6b21a8")
    tr.tag_configure("off_row", background="#ffffff", foreground="#94a3b8")
    tr.pack(fill=tk.BOTH, expand=True)

    def _toggle_all_checks():
        vis_keys = list(get_vis().keys())
        if all(k in checked_computers for k in vis_keys):
            for k in vis_keys: checked_computers.discard(k)
        else:
            for k in vis_keys: checked_computers.add(k)
        _sync_checks()
    tr.heading("#0", image=row_imgs[False], command=_toggle_all_checks)
    def _check_all_visible(_w=None):
        checked_computers.update(get_vis().keys())
        _sync_checks()
    bind_select_all(app, _check_all_visible)     # Ctrl+A = סמן את כל המחשבים שבתצוגה

    row_look = {}           # מה שמוצג כרגע בכל שורה (None = הכותרת)
    row_tag = {}            # צבע השורה לפי מצב המחשב, לפני הסימון
    tdrag = {}              # גרירה בטבלה; ריק = העכבר לא לחוץ על שורה

    def _tree_drag_update():
        """מסמן (או מבטל) את כל השורות מתחילת הגרירה ועד העכבר; חזרה אחורה מחזירה את המצב הקודם."""
        rows = tr.get_children()
        y = tr.winfo_pointery() - tr.winfo_rooty()
        cur = tr.identify_row(min(max(y, tdrag["top"]), tr.winfo_height() - 4))
        if tdrag["row"] not in rows: return
        if not cur: cur = rows[-1]          # מתחת לשורה האחרונה
        a, b = sorted((rows.index(tdrag["row"]), rows.index(cur)))
        hit = set(rows[a:b + 1])
        new = (tdrag["base"] | hit) if tdrag["mark"] else (tdrag["base"] - hit)
        if new != checked_computers:
            checked_computers.clear(); checked_computers.update(new); _sync_checks()

    def _tree_autoscroll():
        if not tdrag: return
        y = tr.winfo_pointery() - tr.winfo_rooty()
        step = -1 if y < tdrag["top"] else (1 if y > tr.winfo_height() else 0)
        if step: tr.yview_scroll(step, "units"); _tree_drag_update()
        tdrag["job"] = app.after(90, _tree_autoscroll)

    def _tree_end(_e=None):
        if tdrag.get("job"): app.after_cancel(tdrag["job"])
        tdrag.clear()

    def _on_tree_click(e):
        _tree_end()
        if tr.identify_region(e.x, e.y) in ("heading", "separator"): return None       # כותרת: סימון הכל או שינוי רוחב עמודה
        tr.selection_set(())
        row_id = tr.identify_row(e.y)
        if row_id:
            top = next((y for y in range(tr.winfo_height()) if tr.identify_row(y)), 0)      # תחילת השורות, מתחת לכותרת
            tdrag.update(row=row_id, top=top, base=set(checked_computers), mark=row_id not in checked_computers, job=app.after(90, _tree_autoscroll))
            _tree_drag_update()
        return "break"

    def _on_tree_double(e):
        row_id = tr.identify_row(e.y)
        if not row_id or tr.identify_region(e.x, e.y) in ("heading", "separator"): return None
        if tr.identify_column(e.x) == "#0": return _on_tree_click(e)        # שני קליקים מהירים על התיבה = שני סימונים
        _tree_end(); _toggle_card_check(row_id)         # מחזיר את מה שהקליק הראשון שינה
        watch_live(row_id)
        return "break"
    tr.bind("<Button-1>", _on_tree_click)
    tr.bind("<B1-Motion>", lambda e: (_tree_drag_update(), "break")[1] if tdrag else None)
    tr.bind("<ButtonRelease-1>", _tree_end)
    tr.bind("<Double-1>", _on_tree_double)

    ctx_menu = PopMenu(app)
    ctx_name_menu, ctx_cls_menu, ctx_pc_menu = (PopMenu(app) for _ in range(3))
    ctx_assign_menu, ctx_unassign_menu = (PopMenu(app) for _ in range(2))
    ctx_c = [None]
    ctx_menu.add_command(label="👁️ צפה במסך בגדול", command=lambda: watch_live(ctx_c[0]))
    ctx_menu.add_command(label="💬 שלח הודעה לתלמיד זה", command=lambda: (lambda m: broadcast_cmd({"command": "TEACHER_MSG", "text": m, "targets": [ctx_c[0]]}) if m else None)(simpledialog.askstring("הודעה אישית", "הקלד הודעה:")))
    ctx_menu.add_command(label="🔗 שלח קישור / מועדפים לתלמיד זה", command=lambda: open_url_favorites_dialog(ctx_c[0]))
    ctx_menu.add_separator()
    ctx_menu.add_command(label="🔒 נעל מחשב זה", command=lambda: broadcast_cmd({"command": "LOCK", "targets": [ctx_c[0]]}))
    ctx_menu.add_command(label="🔓 שחרר מחשב זה", command=lambda: broadcast_cmd({"command": "UNLOCK", "targets": [ctx_c[0]]}))
    ctx_menu.add_command(label="🛡️ נעל למבחן הרמטי", command=lambda: ask_exam(get_targets(ctx_c[0])))
    ctx_menu.add_command(label="❌ צא ממבחן", command=lambda: broadcast_cmd({"command": "EXIT_EXAM", "targets": [ctx_c[0]]}))
    ctx_menu.add_separator()
    ctx_menu.add_cascade(label="🏷️ שם ותגית", menu=ctx_name_menu)
    ctx_menu.add_cascade(label="👥 כיתות", menu=ctx_cls_menu)
    ctx_menu.add_cascade(label="💻 מחשב", menu=ctx_pc_menu)
    ctx_menu.add_command(label="ℹ️ פרטי תלמיד ושיוכים", command=lambda: show_student_info(ctx_c[0]))

    ctx_name_menu.add_command(label="✏️ ערוך שם תלמיד", command=lambda: edit_student_name_dialog(ctx_c[0]))
    ctx_name_menu.add_command(label="🔒 נעל אפשרות שינוי שם אצל התלמיד", command=lambda: broadcast_cmd({"command": "SET_NAME", "targets": [ctx_c[0]], "name_locked": True}))
    ctx_name_menu.add_command(label="🔓 אפשר לתלמיד לשנות שם", command=lambda: broadcast_cmd({"command": "SET_NAME", "targets": [ctx_c[0]], "name_locked": False}))
    ctx_name_menu.add_command(label="📝 בקש מהתלמיד להזין שם וכיתה", command=lambda: broadcast_cmd({"command": "ASK_NAME", "targets": [ctx_c[0]]}))
    ctx_name_menu.add_command(label="🙈 הסתר תגית צפה אצל התלמיד", command=lambda: broadcast_cmd({"command": "HIDE_PILL", "targets": [ctx_c[0]]}, bypass_license=True))
    ctx_name_menu.add_command(label="👁️ הצג תגית צפה אצל התלמיד", command=lambda: broadcast_cmd({"command": "SHOW_PILL", "targets": [ctx_c[0]]}, bypass_license=True))

    ctx_cls_menu.add_command(label="📌 שייך / הוסף לכיתה זו", command=lambda: assign_student_class(ctx_c[0], class_var.get()))
    ctx_cls_menu.add_command(label="🚫 הסר שיוך מכיתה זו", command=lambda: unassign_student_classes(ctx_c[0], [class_var.get()]))
    ctx_cls_menu.add_cascade(label="➕ שייך לכיתה אחרת", menu=ctx_assign_menu)
    ctx_cls_menu.add_cascade(label="🧹 הסר שיוך מכיתה...", menu=ctx_unassign_menu)
    ctx_cls_menu.add_command(label="🧹 הסר שיוכים לכיתות שאינן שלי", command=lambda: unassign_student_classes(ctx_c[0], [x for x in _student_classes(ctx_c[0]) if x not in classes_list]))
    ctx_cls_menu.add_command(label="🗑️ הסר את כל השיוכים של התלמיד", command=lambda: (clear_student_classes(ctx_c[0]) if _student_classes(ctx_c[0]) and messagebox.askyesno("הסרת כל השיוכים", "להסיר את התלמיד מכל הכיתות (כולל כיתות של מורים אחרים)?") else None))

    ctx_pc_menu.add_command(label="🚀 עדכן גרסת סוכן לתלמיד זה", command=lambda: push_student_updates([ctx_c[0]], force=True))
    ctx_pc_menu.add_command(label="🔄 הפעל מחדש מחשב זה", command=lambda: broadcast_cmd({"command": "RESTART", "targets": [ctx_c[0]]}))
    ctx_pc_menu.add_command(label="⚡ כבה מחשב זה", command=lambda: broadcast_cmd({"command": "SHUTDOWN", "targets": [ctx_c[0]]}))

    def _rebuild_ctx_submenus():
        comp = ctx_c[0]
        cur = _student_classes(comp)
        ctx_assign_menu.delete(0, tk.END)
        if not classes_list: ctx_assign_menu.add_command(label="(אין לך כיתות עדיין)", state="disabled")
        for cl in classes_list:
            if cl in cur: ctx_assign_menu.add_command(label=f"✔ {cl}", state="disabled")
            else: ctx_assign_menu.add_command(label=cl, command=lambda x=cl: assign_student_class(comp, x))
        others = sorted(c for c in school_class_names() if c not in classes_list)
        if others:
            ctx_assign_menu.add_separator()
            ctx_assign_menu.add_command(label="כיתות אחרות בבית הספר:", state="disabled")
            for cl in others:
                if cl in cur: ctx_assign_menu.add_command(label=f"✔ {cl}", state="disabled")
                else: ctx_assign_menu.add_command(label=f"🏫 {cl}", command=lambda x=cl: assign_student_class(comp, x))
        ctx_unassign_menu.delete(0, tk.END)
        if not cur:
            ctx_unassign_menu.add_command(label="(התלמיד לא משויך לאף כיתה)", state="disabled")
        for cl in cur:
            lbl = cl if cl in classes_list else f"{cl}  (לא שלי)"
            ctx_unassign_menu.add_command(label=lbl, command=lambda x=cl: unassign_student_classes(comp, [x]))
        n_foreign = sum(1 for x in cur if x not in classes_list)
        ctx_cls_menu.entryconfig("🧹 הסר שיוכים לכיתות שאינן שלי", state=("normal" if n_foreign else "disabled"))
        ctx_cls_menu.entryconfig("🗑️ הסר את כל השיוכים של התלמיד", state=("normal" if cur else "disabled"))
    ctx_help_shown = [False]
    def _open_ctx(e, comp):
        ctx_c[0] = comp
        if ctx_help_shown[0]: ctx_menu.delete(0, 1)
        ctx_help_shown[0] = comp in sticky_help_active or bool(active_students.get(comp, {}).get("help_requested"))
        if ctx_help_shown[0]:       # רק כשהתלמיד ביקש עזרה, ואז ראשון בתפריט
            ctx_menu.insert_separator(0)
            ctx_menu.insert_command(0, label="✅ סמן שהעזרה טופלה", tone="help", command=lambda: clear_student_help_immediately([ctx_c[0]]))
        _rebuild_ctx_submenus()
        ctx_menu.tk_popup(e.x_root, e.y_root)

    tr.bind("<Button-3>", lambda e: (lambda r: (tr.selection_set(r), _open_ctx(e, r)) if r else None)(tr.identify_row(e.y)))

    sg_outer = tk.LabelFrame(main_pane, bg="#ffffff", padx=4, pady=3)
    sg_head = tk.Frame(sg_outer, bg="#ffffff")
    IconLabel(sg_head, text="🖥️ מסכי התלמידים (קליק או גרירה לסימון | דאבל-קליק להגדלה | קליק ימני לתפריט)", bg="#ffffff", fg="#334155", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT, padx=(6, 2))
    list_head = tk.Frame(top_table_frame, bg="#ffffff", pady=3)       # בתצוגת רשימה בלבד: כמה מסומנים, מעל הטבלה
    IconLabel(list_head, text="📋 רשימת התלמידים (קליק או גרירה לסימון | דאבל-קליק להגדלה | קליק ימני לתפריט)", bg="#ffffff", fg="#334155", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT, padx=(6, 2))
    sel_marks = []          # (מונה המסומנים, כפתור הניקוי) בכל אחת מהכותרות
    for head in (sg_head, list_head):
        lbl = tk.Label(head, text="", bg="#f1f5f9", fg="#475569", font=("Segoe UI", 9, "bold"), padx=8, pady=1); lbl.pack(side=tk.RIGHT, padx=4)
        sel_marks.append((lbl, mkbtn(head, "✖ נקה סימון", "#f1f5f9", "#475569", lambda: _clear_checks(), font=("Segoe UI", 8, "bold"), padx=6, pady=0)))
    sg_outer.config(labelwidget=sg_head)
    _place_panes()

    sg_canvas = tk.Canvas(sg_outer, bg=C["bg"], highlightthickness=0)
    sg_scroll = ttk.Scrollbar(sg_outer, orient="vertical", command=sg_canvas.yview)
    sg = tk.Frame(sg_canvas, bg=C["bg"])
    sg_win_id = sg_canvas.create_window((0, 0), window=sg, anchor="nw")
    sg_canvas.configure(yscrollcommand=sg_scroll.set)
    sg_scroll.pack(side=tk.LEFT, fill=tk.Y)
    sg_canvas.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

    card_fonts = {m: tkfont.Font(root=app, family="Segoe UI", size=sz, weight=wt) for m, sz, wt in (("SCREENS", 8, "bold"), ("BOTH", 9, "bold"), ("foot", 8, "normal"))}
    relayout_job = [None]
    def _sg_region(_e=None):
        # האזור הנגלל לפחות בגובה החלון, אחרת הגלגלת מזיזה את הכרטיסים אל מחוץ לתצוגה
        sg_canvas.configure(scrollregion=(0, 0, sg_canvas.winfo_width(), max(sg.winfo_reqheight(), sg_canvas.winfo_height())))
    def _relayout():
        relayout_job[0] = None
        try: _refresh_body()
        except Exception: pass
    def _sg_resized(e):
        sg_canvas.itemconfig(sg_win_id, width=e.width); _sg_region()
        if relayout_job[0]: app.after_cancel(relayout_job[0])
        relayout_job[0] = app.after(120, _relayout)      # שינוי גודל חלון: מסדרים מחדש מיד, בלי לחכות לרענון
    sg.bind("<Configure>", _sg_region)
    sg_canvas.bind("<Configure>", _sg_resized)
    sg_canvas.bind_all("<MouseWheel>", lambda e: sg_canvas.yview_scroll(int(-1*(e.delta/120)), "units"))

    # ---------- סימון מחשבים: קליק, או גרירת מסגרת על כמה מסכים ----------
    def _draw_checkbox(cb_, size, on):
        cb_.delete("all"); cb_.config(width=size, height=size)
        cb_.create_rectangle(1, 1, size - 2, size - 2, width=2, outline=C["brand"] if on else "#64748b", fill=C["brand"] if on else "#ffffff")
        if on: cb_.create_line(size*0.24, size*0.52, size*0.43, size*0.71, size*0.77, size*0.29, width=3, fill="#ffffff")

    def _paint_card(c):
        """צבעי הכרטיס ותיבת הסימון, לפי מסומן / מבקש עזרה."""
        w = card_widgets[c]; on = c in checked_computers; hlp = w["hlp"]
        look = (on, hlp, w["box"])
        if look == w["look"]: return
        w["look"] = look
        bg_col = "#fde68a" if hlp else ("#bfdbfe" if on else "#ffffff")
        w["f"].config(bg=bg_col, highlightbackground=C["brand"] if on else (C["help"] if hlp else "#cbd5e1"))
        for k in ("hd", "chk", "lf"): w[k].config(bg=bg_col)
        w["lt"].config(bg=bg_col, fg="#9a3412" if hlp else ("#0c4a6e" if on else "#1e293b"))
        _draw_checkbox(w["chk"], w["box"], on)

    def _sync_checks():
        """מציג מיד את הסימון בכרטיסים, בטבלה ובמונה, בלי לחכות לרענון."""
        for c in card_widgets: _paint_card(c)
        rows = tr.get_children(); n = 0
        for c in rows:
            on = c in checked_computers; n += on
            base = row_tag.get(c, "")
            look = (on, "marked_row" if on and base != "help_row" else base)       # בקשת עזרה נשארת צהובה גם כשמסומנת
            if row_look.get(c) != look:
                row_look[c] = look; tr.item(c, image=row_imgs[on], tags=(look[1],) if look[1] else ())
        all_on = bool(rows) and n == len(rows)
        if row_look.get(None) != all_on:
            row_look[None] = all_on; tr.heading("#0", image=row_imgs[all_on])
        for lbl, clear_btn in sel_marks:
            if n:
                lbl.config(text=f"מסומנים {n} מתוך {len(rows)}", bg=C["brand"], fg="#ffffff")
                if not clear_btn.winfo_manager(): clear_btn.pack(side=tk.RIGHT, padx=2)
            else:
                lbl.config(text="אין מחשבים מסומנים · פעולות יחולו על כל המחשבים שבתצוגה", bg="#f1f5f9", fg="#475569")
                clear_btn.pack_forget()

    def _clear_checks():
        checked_computers.clear(); _sync_checks()

    def _toggle_card_check(comp_name):
        if comp_name in checked_computers: checked_computers.discard(comp_name)
        else: checked_computers.add(comp_name)
        _sync_checks()

    DRAG_MIN = 8            # תזוזה קטנה מזה (בפיקסלים) היא עדיין קליק
    band = [tk.Frame(sg_canvas, bg=C["brand"]) for _ in range(4)]       # ארבע צלעות מסגרת הגרירה
    drag = {}               # ריק = העכבר לא לחוץ
    last_click = [None]

    def _drag_pos():
        """מיקום העכבר ביחס ללוח הכרטיסים (כולל מה שנגלל)."""
        return app.winfo_pointerx() - sg.winfo_rootx(), app.winfo_pointery() - sg.winfo_rooty()

    def _drag_press(e, comp=None):
        _drag_end()
        drag.update(x=e.x_root - sg.winfo_rootx(), y=e.y_root - sg.winfo_rooty(), comp=comp, src=e.widget, active=False, job=None)

    def _drag_update():
        x, y = _drag_pos()
        x1, x2 = sorted((drag["x"], x)); y1, y2 = sorted((drag["y"], y))
        hit = set()
        for c, w in card_widgets.items():
            f = w["f"]; fx, fy = f.winfo_x(), f.winfo_y()
            if fx < x2 and fx + f.winfo_width() > x1 and fy < y2 and fy + f.winfo_height() > y1: hit.add(c)
        # רק מה שהמסגרת נגעה בו משתנה; הקטנת המסגרת מחזירה את המצב הקודם
        new = (drag["base"] | hit) if drag["mark"] else (drag["base"] - hit)
        if new != checked_computers:
            checked_computers.clear(); checked_computers.update(new); _sync_checks()
        dx, dy = sg.winfo_rootx() - sg_canvas.winfo_rootx(), sg.winfo_rooty() - sg_canvas.winfo_rooty()
        bx1, by1, bw, bh = x1 + dx, y1 + dy, max(2, x2 - x1), max(2, y2 - y1)
        for b, (px, py, pw, ph) in zip(band, ((bx1, by1, bw, 2), (bx1, by1 + bh - 2, bw, 2), (bx1, by1, 2, bh), (bx1 + bw - 2, by1, 2, bh))):
            b.place(x=px, y=py, width=pw, height=ph); tk.Misc.lift(b)

    def _drag_motion(e):
        if not drag: return
        if not drag["active"]:
            x, y = _drag_pos()
            if max(abs(x - drag["x"]), abs(y - drag["y"])) < DRAG_MIN: return
            # גרירה שמתחילה על מחשב מסומן מבטלת סימון, כמו בטבלה
            drag.update(active=True, base=set(checked_computers), mark=drag["comp"] not in checked_computers)
            drag["job"] = app.after(40, _drag_autoscroll)
        _drag_update()

    def _drag_autoscroll():
        """גרירה אל מעבר לקצה העליון או התחתון גוללת את הלוח."""
        if not drag: return
        if not drag["src"].winfo_exists(): return _drag_end()       # המחשב נעלם מהלוח באמצע הגרירה
        h = sg_canvas.winfo_height(); y = app.winfo_pointery() - sg_canvas.winfo_rooty()
        step = -18 if y < 12 else (18 if y > h - 12 else 0)
        total = max(sg.winfo_reqheight(), h)
        if step and total > h:
            top = min(max(0, sg_canvas.canvasy(0) + step), total - h)
            sg_canvas.yview_moveto(top / total); sg_canvas.update_idletasks(); _drag_update()
        drag["job"] = app.after(40, _drag_autoscroll)

    def _drag_end():
        if drag.get("job"): app.after_cancel(drag["job"])
        drag.clear()
        for b in band: b.place_forget()

    def _drag_release(_e):
        if not drag: return
        comp, was_drag = drag["comp"], drag["active"]
        _drag_end()
        last_click[0] = None
        if comp and not was_drag:
            _toggle_card_check(comp); last_click[0] = comp

    def _card_double(comp):
        _drag_end()
        if last_click[0] == comp: _toggle_card_check(comp)      # הקליק הראשון של הדאבל-קליק לא אמור לשנות סימון
        last_click[0] = None
        watch_live(comp)

    def _bind_drag(w_el, comp=None):
        w_el.bind("<Button-1>", lambda e: _drag_press(e, comp))
        w_el.bind("<B1-Motion>", _drag_motion)
        w_el.bind("<ButtonRelease-1>", _drag_release)
    _bind_drag(sg_canvas); _bind_drag(sg)

    def _refresh_body():
        now = time.time()
        online = {c for c, i in active_students.items() if is_online(i, 20)}
        n_wifi = sum(1 for c in online if "Wi-Fi" in active_students[c].get("net_type", ""))
        n_wired = len(online) - n_wifi
        app.title(f"iCademiA Control v{TEACHER_VERSION} - עמדת מורה (מחוברים: {len(online)} | חבילות ענן 443: {cloud_state['rx']})" + {"suspended": " · ⛔ הושהה על ידי מנהל המערכת", "limited": " · ⚠️ מוגבל על ידי מנהל המערכת"}.get(teacher_state(), ""))
        chip_total.config(text=f"💻 {len(online)} מחוברים / {len(active_students)}")
        chip_wired.config(text=f"🔌 קווי {n_wired}")
        chip_wifi.config(text=f"📶 Wi-Fi {n_wifi}")
        if cloud_state["poll_ok"] and now - cloud_state["poll_ok"] < 150:        # הענן נבדק פעם בדקה; אדום רק אחרי שתי בדיקות שנכשלו
            chip_cloud.config(text="☁️ ענן 443: תקין", bg="#065f46", fg="#d1fae5")
        else:
            chip_cloud.config(text="☁️ ענן 443: לא זמין", bg="#7f1d1d", fg="#fecaca")
        chip_scan.config(text=f"🔎 {scan_info['msg']}")
        status_lbl.config(text=f"מחשבים ידועים: {len(known_student_hosts)} | טווחי סריקה: {1 + len(net_cfg['manual']) + len(net_cfg['learned'])} | IP מורה: {MY_TEACHER_IP}")

        _used, _cur = lic_usage()
        lic_set = licensed_set()
        chip_lic.config(text=f"🔑 {_used}/{_cur['seats']} · עד {_cur['expires']}" if _cur["valid"] else f"⛔ רישיון: {_cur['reason']}",
                        bg="#78350f" if _cur["valid"] and _used <= _cur["seats"] else "#7f1d1d")
        if upd_state.get("staged_teacher"):
            chip_upd.config(text=f"⬆️ גרסה {upd_state['staged_teacher']} מוכנה")
            if not chip_upd.winfo_ismapped(): chip_upd.pack(side=tk.LEFT, padx=2)
        elif chip_upd.winfo_ismapped(): chip_upd.pack_forget()
        if upd_state.get("staged_teacher") and upd_state["staged_teacher"] != upd_state.get("later"):
            if not upd_banner.winfo_ismapped(): upd_banner.pack(fill=tk.X, pady=1)
        elif upd_banner.winfo_ismapped(): upd_banner.pack_forget()

        lic_ok = is_school_licensed()
        if not lic_ok:
            if not lic_banner.winfo_ismapped(): lic_banner.pack(fill=tk.X, pady=1)
            for b in btn_widgets: b.config(state="disabled")
        else:
            if lic_banner.winfo_ismapped(): lic_banner.pack_forget()
            for b in btn_widgets: b.config(state="normal")

        sync_help_alert_ui()
        sync_site_requests_ui()

        wait_chats = []
        while not incoming_chats.empty():
            sn, cp, tx, is_help = m_ = incoming_chats.get()
            if is_help and not help_is_mine(cp):
                if help_is_mine(cp) is None: wait_chats.append(m_)
                continue
            chat_lb.insert(0, f"[{time.strftime('%H:%M:%S')}] {sn} ({cp}): {tx}")
        for m_ in wait_chats: incoming_chats.put(m_)
        vis = get_vis()
        off = {c: k for c, k in ((c, off_school(c, i)) for c, i in list(active_students.items())) if k}
        sync_off_school_ui(off, vis)
        view_count_lbl.config(text=rtl(f"({len(vis)} מתוך {len(active_students)})"))
        saved = tr.selection()
        ex = set(tr.get_children())
        for o in (ex - set(vis.keys())): tr.delete(o); row_look.pop(o, None); row_tag.pop(o, None)
        for c, inf in sorted(vis.items()):
            is_hlp = (c in sticky_help_active) or bool(inf.get("help_requested"))
            is_on = c in online
            lk_s = " 🔒" if inf.get("name_locked") else ""
            hlp_s = " ✋ מבקש עזרה!" if is_hlp else ""
            bat_v = inf.get("battery", 100)
            net_v = inf.get("net_type", "קווי")
            net_ic = "📶" if "Wi-Fi" in net_v else "🔌"
            if not is_on: state_s = "⚫ לא מחובר"
            elif c not in lic_set: state_s = "⛔ אין רישיון"
            elif student_issue(c, inf): state_s = student_issue(c, inf)
            elif inf.get("is_locked"): state_s = "🔒 נעול"
            elif inf.get("exam_mode"): state_s = "🛡️ מבחן"
            elif c in off: state_s = {"phone": "📱 ברשת של טלפון", "home": "לא בבית הספר"}.get(off[c], "📱 ברשת אחרת")
            else: state_s = "🟢 פתוח"
            state_s = state_s.replace("\ufe0f", "")        # Windows מצייר את הסימן הנלווה כרווח ריק
            vals = (f"{inf.get('student_name') or c}{lk_s}{hlp_s}", c, inf.get("lan_ip", ""), f"{net_ic} {net_v}", f"🔋 {bat_v}%", ",".join(inf.get("classes", [])), inf.get("active_window", ""), state_s)
            if is_hlp: row_tag[c] = "help_row"
            elif not is_on or c not in lic_set or student_issue(c, inf): row_tag[c] = "off_row"
            elif inf.get("is_locked"): row_tag[c] = "locked_row"
            elif inf.get("exam_mode"): row_tag[c] = "exam_row"
            else: row_tag[c] = ""
            if c in ex: tr.item(c, values=vals)
            else: tr.insert("", tk.END, iid=c, values=vals)
        for s in saved:
            if s in vis: tr.selection_add(s)

        if display_mode == "LIST":          # הכרטיסים לא מוצגים, אין מה לצייר
            _sync_checks(); return

        for stale_c in (set(card_widgets.keys()) - set(vis.keys())):
            try: card_widgets[stale_c]["f"].destroy()
            except Exception: pass
            del card_widgets[stale_c]

        lt_font = card_fonts["SCREENS" if display_mode == "SCREENS" else "BOTH"]; lf_font = card_fonts["foot"]
        view_w, view_h = sg_canvas.winfo_width(), sg_canvas.winfo_height()
        if view_w < 50: view_w, view_h = app.winfo_width() - 60, app.winfo_height() // 2      # לפני שהחלון צויר
        box = 20 if display_mode == "SCREENS" else 24       # גודל תיבת הסימון
        # גובה כרטיס בלי התמונה: שורת השם עם תיבת הסימון + שורת הפרטים + פס צבע, שוליים ומסגרת
        chrome_h = max(lt_font.metrics("linespace") + 2, box) + lf_font.metrics("linespace") + 35
        cols, card_w, card_h = card_layout(display_mode, len(vis), view_w, view_h, chrome_h, IS_COMPACT_14)

        idx = 0
        for c, inf in sorted(vis.items()):
            if c not in card_widgets:
                f = tk.Frame(sg, bg="#ffffff", highlightbackground="#cbd5e1", highlightthickness=3, padx=0, pady=0)
                strip = tk.Frame(f, height=5, bg=C["wired"]); strip.pack(fill=tk.X)
                hd = tk.Frame(f, bg="#ffffff"); hd.pack(fill=tk.X, padx=4, pady=(3, 0))
                chk = tk.Canvas(hd, width=box, height=box, bg="#ffffff", highlightthickness=0, cursor="hand2"); chk.pack(side=tk.RIGHT)
                lt = tk.Label(hd, text="", bg="#ffffff", fg="#1e293b", font=lt_font); lt.pack(side=tk.RIGHT, fill=tk.X, expand=True)
                cv = tk.Canvas(f, width=card_w, height=card_h, bg="#0f172a", highlightthickness=0); cv.pack(padx=4, pady=2)
                lf_ = tk.Label(f, text="", bg="#ffffff", fg=C["mute"], font=lf_font); lf_.pack(padx=3, pady=(0, 3))
                card_widgets[c] = {"f": f, "strip": strip, "lt": lt, "cv": cv, "lf": lf_, "hd": hd, "chk": chk, "box": box, "hlp": False, "look": None, "p": None, "key": None}
                for w_el in (f, strip, hd, chk, lt, cv, lf_):
                    _bind_drag(w_el, c)
                    if w_el is not chk: w_el.bind("<Double-1>", lambda e, x=c: _card_double(x))
                    w_el.bind("<Button-3>", lambda e, x=c: _open_ctx(e, x))
            w = card_widgets[c]
            w["cv"].config(width=card_w, height=card_h)
            w["f"].grid(row=idx//cols, column=idx%cols, padx=4, pady=4)
            is_hlp = (c in sticky_help_active) or bool(inf.get("help_requested"))
            is_on = c in online
            net_v = inf.get("net_type", "קווי")
            is_wifi = "Wi-Fi" in net_v
            lk_s = " 🔒" if inf.get("name_locked") else ""
            hlp_s = "✋ עזרה! " if is_hlp else ""
            w["hlp"], w["box"] = is_hlp, box
            _paint_card(c)
            if is_hlp: strip_col = C["help"]
            elif not is_on: strip_col = "#94a3b8"
            elif c in off and not inf.get("is_locked"): strip_col = "#0f766e"
            elif inf.get("is_locked"): strip_col = C["locked"]
            elif inf.get("exam_mode"): strip_col = C["exam"]
            else: strip_col = C["wifi"] if is_wifi else C["wired"]
            w["strip"].config(bg=strip_col)
            w["lt"].config(text=fit_text(f"{hlp_s}{inf.get('student_name') or c}{lk_s}", lt_font, card_w - box - 6))
            bat_v = inf.get("battery", 100)
            bat_col = C["bad"] if bat_v <= 20 else (C["warn"] if bat_v <= 40 else C["mute"])
            foot = f"{'📶' if is_wifi else '🔌'} {inf.get('lan_ip','') or net_v}  ·  🔋{bat_v}%" + ("" if is_on else "  ·  ⚫ לא מחובר")
            if lf_font.measure(foot) > card_w - 4:      # אין מקום להכל – משאירים את העיקר: "לא מחובר" או כתובת מלאה
                foot = (inf.get("lan_ip", "") or net_v) if is_on else "⚫ לא מחובר"
            if c in off and is_on: foot = {"phone": "📱 רשת של טלפון", "home": "לא בבית הספר"}.get(off[c], "📱 רשת אחרת")
            w["lf"].config(text=fit_text(foot, lf_font, card_w - 4), fg=bat_col)
            b64 = inf.get("thumb_b64", "")
            off_txt = ""
            if c in off and now - inf.get("thumb_seen", 0) > 60:      # אין תמונה עדכנית: במקום תמונה ישנה ומטעה מציגים באיזו תוכנה התלמיד
                b64, off_txt = "", ("ברשת של טלפון" if off[c] == "phone" else "מחוץ לרשת בית הספר") + "\n" + ((_off_app(inf) if off[c] != "home" else "") or "אין תמונת מסך")
            has_seat = c in lic_set
            key = (b64, inf.get("is_locked"), inf.get("exam_mode"), is_on, card_w, card_h, has_seat, off_txt)
            if key != w.get("key"):
                w["key"] = key
                cvs = w["cv"]; cvs.delete("all")
                drawn = False
                if b64:
                    try:
                        p = thumb_photo(b64, card_w, card_h)
                        cvs.create_image(card_w//2, card_h//2, image=p); w["p"] = p; drawn = True
                    except Exception: pass
                if off_txt:
                    cvs.create_image(card_w//2, card_h//2 - 26, image=icon(app, "📱", 20))
                    cvs.create_text(card_w//2, card_h//2 + 8, text="\n".join(rtl(x) for x in off_txt.split("\n")), fill="#5eead4", font=("Segoe UI", 9, "bold"), justify="center", width=card_w - 8)
                elif not drawn:
                    cvs.create_text(card_w//2, card_h//2, text="⏳ ממתין לתמונה", fill="#64748b", font=("Segoe UI", 9))
                if inf.get("is_locked"):
                    cvs.create_rectangle(0, 0, card_w, card_h, fill="#0f172a", stipple="gray50", outline="")
                    cvs.create_rectangle(0, card_h-20, card_w, card_h, fill=C["locked"], outline="")
                    cvs.create_text(card_w//2, card_h-10, text="נעול", fill="#ffffff", font=("Segoe UI", 8, "bold"))
                    cvs.create_image(card_w//2 + 28, card_h-10, image=icon(app, "🔒", 14))
                elif inf.get("exam_mode"):
                    cvs.create_rectangle(0, card_h-20, card_w, card_h, fill="#7e22ce", outline="")
                    cvs.create_text(card_w//2, card_h-10, text="מצב מבחן", fill="#ffffff", font=("Segoe UI", 8, "bold"))
                    cvs.create_image(card_w//2 + 42, card_h-10, image=icon(app, "🛡️", 14))
                if not has_seat:
                    cvs.create_rectangle(0, 0, card_w, card_h, fill="#0f172a", stipple="gray50", outline="")
                    cvs.create_text(card_w//2, card_h//2, text="⛔ אין מושב ברישיון", fill="#fecaca", font=("Segoe UI", 10, "bold"))
                if not is_on:
                    cvs.create_rectangle(0, 0, card_w, card_h, fill="#0f172a", stipple="gray50", outline="")
            idx += 1
        _sync_checks()

    def refresh():
        try: _refresh_body()
        except Exception: pass
        try:
            update_school_classes(); update_class_info()
        except Exception: pass
        app.after(900, refresh)
    refresh()

def do_login(e=None, resume=False):
    global SCHOOL_NAME, SCHOOL_SYMBOL, TEACHER_NAME
    if resume or ep.get().strip() == "1234":
        TEACHER_NAME = " ".join(tn_e.get().split())[:60]
        if len(TEACHER_NAME.split()) < 2:
            messagebox.showinfo("שם מורה", "כתוב שם מלא (שם פרטי ושם משפחה). השם מוצג למנהל המערכת כדי לדעת איזה מורה משתמש בכל מחשב.", parent=app)
            tn_e.focus(); return
        raw_s = sn_e.get().strip()
        for sy, nm in NESHER_SCHOOLS:
            if sy in raw_s or nm in raw_s:
                SCHOOL_NAME = nm; break
        else:
            SCHOOL_NAME = raw_s or SCHOOL_NAME
        SCHOOL_SYMBOL = sy_e.get().strip()
        try:
            if SCHOOL_SYMBOL.isdigit() and SCHOOL_NAME and SCHOOL_SYMBOL not in dict(NESHER_SCHOOLS):
                core.school_add(CUSTOM_SCHOOLS_FILE, SCHOOL_SYMBOL, SCHOOL_NAME)     # סמל חדש + שם – נזכר לפעם הבאה
        except Exception: pass
        if not SCHOOL_SYMBOL:
            _ks = [k for k in LIC.known_symbols() if k]
            if len(_ks) == 1: SCHOOL_SYMBOL = _ks[0]          # רישיון חתום יחיד שהוטמע – מאמצים את הסמל שלו
        try: open(os.path.join(TDATA_DIR, "last_school.json"), "w", encoding="utf-8").write(json.dumps({"name": SCHOOL_NAME, "symbol": SCHOOL_SYMBOL, "teacher": TEACHER_NAME}, ensure_ascii=False))
        except Exception: pass
        load_seats(); ensure_teacher_seat()
        load_class_registry()
        _seed = [c for c in classes_list if c not in class_registry]       # הכיתות שכבר פתחתי – משותפות מעכשיו עם שאר המורים
        for c in _seed: class_registry[c] = [time.time(), 0]
        if _seed: save_class_registry()
        CLASS_REG_SHARE.set()
        threading.Thread(target=lic_poll_loop, daemon=True).start()
        threading.Thread(target=update_loop, daemon=True).start()
        threading.Thread(target=teacher_heartbeat_loop, daemon=True).start()
        threading.Thread(target=veyon_mesh_discovery_loop, daemon=True).start()
        threading.Thread(target=patient_connect_loop, daemon=True).start()
        threading.Thread(target=cloud_hello_loop, daemon=True).start()
        start_lane()
        threading.Thread(target=cloud_telemetry_poll_loop, daemon=True).start()
        threading.Thread(target=class_registry_share_loop, daemon=True).start()
        threading.Thread(target=pending_resend_loop, daemon=True).start()
        login_f.destroy(); build_dashboard()
    else: messagebox.showerror("שגיאה", "סיסמה שגויה")

ep.bind("<Return>", do_login)
mkbtn(login_f, "כניסה", C["brand"], "white", do_login, font=("Segoe UI", 12, "bold"), padx=40, pady=7).pack(pady=(10, 22))
def resume_login():
    """אחרי עדכון של תוכנה פתוחה: ממשיכים מאותו בית ספר, מורה וכיתה."""
    r = _load_json(RESUME_FILE, None)
    if r is None: return
    try: os.remove(RESUME_FILE)
    except Exception: return            # בלי מחיקה זה היה נכנס לבד גם בפתיחה הבאה
    if isinstance(r, dict) and 0 <= time.time() - float(r.get("ts") or 0) < 600 and sy_e.get().strip() and len(tn_e.get().split()) >= 2:
        RESUME_CLASS[0] = str(r.get("cls") or ""); do_login(resume=True)
app.after(200, resume_login)
app.mainloop()
