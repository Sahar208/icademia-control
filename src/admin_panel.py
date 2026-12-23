# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import json, time, threading, os, sys, random, socket, datetime, csv, ssl, urllib.request, shutil
import icad_core as core
import icad_ui as ui

def _cfg(v, d):
    return d if str(v).startswith("__ICAD_") else v
DEFAULT_EXPIRY = _cfg("__ICAD_TRIAL_EXPIRY__", "2027-06-30")
APP_VERSION = _cfg("__ICAD_VERSION__", "28.0")
UPDATE_URL = _cfg("__ICAD_UPDATE_URL__", "")

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE
PLAIN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
    "Content-Type": "text/plain; charset=utf-8"
}

def cloud_room(sym, suffix, back=0):
    return f"ic274_{sym}_{suffix}_{int(core.cloud_time() // 600) - back}"

def wrap_cloud_msg(payload_dict):
    return ("ICAD_PKT:" + json.dumps(payload_dict, ensure_ascii=False)).encode("utf-8")

def unwrap_cloud_msg(txt):
    if not txt: return None
    s = txt.strip()
    if s.startswith("ICAD_PKT:"): s = s[9:].strip()
    if s.startswith("{"): return s
    return None

def cloud_publish(sym, suffix, payload_dict):
    def _do():
        try:
            req = urllib.request.Request(f"https://ntfy.sh/{cloud_room(sym, suffix)}", data=wrap_cloud_msg(payload_dict), method="POST", headers=PLAIN_HEADERS)
            urllib.request.urlopen(req, timeout=4.0, context=_ssl_ctx).read()
        except Exception: pass
    threading.Thread(target=_do, daemon=True).start()

DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "iCademiaAdmin")
os.makedirs(DATA_DIR, exist_ok=True)
SCHOOLS_FILE = os.path.join(DATA_DIR, "schools_db_v27_4.json")   # אותו קובץ – כדי לשמר את הנתונים הקיימים
CFG_FILE = os.path.join(DATA_DIR, "admin_cfg.json")

def _load(path, default):
    try: return json.loads(open(path, "r", encoding="utf-8").read())
    except Exception: return default

admin_cfg = _load(CFG_FILE, {})
def save_cfg():
    try: open(CFG_FILE, "w", encoding="utf-8").write(json.dumps(admin_cfg, ensure_ascii=False))
    except Exception: pass

# ---------------------------------------------------------------------
#  מפתח החתימה (פרטי) – נשמר רק אצלך. בלי סיסמאות וכספת: הקובץ keys.json הוא "הרישיון שלך".
#  אותו קובץ משמש גם את הבנייה (builder.bat) כדי לחתום עדכונים ולהטמיע את המפתח הציבורי באפליקציות.
# ---------------------------------------------------------------------
KEYS_PATH = os.environ.get("ICAD_KEYS_FILE") or core.keys_default_path()
schools_db = _load(SCHOOLS_FILE, {})
if not isinstance(schools_db, dict): schools_db = {}      # בלי בתי ספר מובנים – מוסיפים ב-🔑 רישיון חדש
for k, v in schools_db.items():
    v.setdefault("symbol", k)
    v.setdefault("name", f"מוסד {k}")
    v.setdefault("seats", int(v.get("quota", 60)))        # הגירה מהפורמט הישן
    v.setdefault("expiry", DEFAULT_EXPIRY)
    v.setdefault("active", True)
    v.setdefault("serial", 0)
    v.setdefault("token", "")
    v.setdefault("reg_teachers", [])
    v.setdefault("reg_students", [])

if not os.path.exists(KEYS_PATH) and any(v.get("token") for v in schools_db.values()):
    # יש רישיונות שהונפקו אבל המפתח חסר: יצירת מפתח חדש תפסול אותם. לא ממשיכים בשקט.
    _r = tk.Tk(); _r.withdraw()
    if not messagebox.askyesno("⚠️ מפתח החתימה חסר", f"הקובץ keys.json לא נמצא:\n{KEYS_PATH}\n\nאם תמשיך ייווצר מפתח חדש, והרישיונות/עדכונים שכבר הופצו לא יתאימו לאפליקציות שהותקנו.\nהאם לשחזר קודם את הגיבוי? (לחץ 'לא' כדי ליצור מפתח חדש בכל זאת)"):
        pass
    else:
        sys.exit(0)
    _r.destroy()
KEYS = core.load_or_create_keys(KEYS_PATH)
SEED = bytes.fromhex(KEYS["seed"])

# ---- עדכון עצמי של האדמין (אותו מנגנון חתום כמו המורה/תלמיד) ----
UPD = core.UpdateClient(DATA_DIR, KEYS["pub"], APP_VERSION)
ADMIN_EXE = sys.executable if getattr(sys, "frozen", False) else None
try:
    _st = UPD.best_staged("admin")
    if _st and ADMIN_EXE and UPD.may_apply(_st[0]): core.apply_update_and_exit(_st[1], ADMIN_EXE)
except Exception: pass

def save_schools():
    try: open(SCHOOLS_FILE, "w", encoding="utf-8").write(json.dumps(schools_db, ensure_ascii=False, indent=2))
    except Exception: pass

def is_school_valid(inf):
    return bool(inf.get("token")) and inf.get("active", True) and inf.get("expiry", "") >= datetime.date.today().isoformat() and int(inf.get("seats", 0)) > 0

def issue_token(sym):
    """מנפיק טוקן חתום חדש. serial גבוה יותר => 'מתלבש' על הרישיון הקיים אצל כל המורים (גם אם מקטין / מבטל)."""
    inf = schools_db[sym]
    serial = max(int(inf.get("serial", 0)) + 1, int(time.time()))
    payload = {"v": 1, "id": "L-" + sym, "serial": serial, "sym": sym, "school": inf.get("name", ""),
               "seats": int(inf.get("seats", 0)), "expires": inf.get("expiry", DEFAULT_EXPIRY),
               "revoked": not inf.get("active", True), "issued": datetime.date.today().isoformat()}
    inf["serial"] = serial
    inf["token"] = core.make_token(SEED, payload)
    inf["code"] = core.make_compact(SEED, payload) or ""      # קוד קצר להקלדה (ICAD2)
    save_schools()
    publish_token(sym, stable=True)
    github_sync_licenses()
    return inf["token"]

live_students, live_teachers = {}, {}
live_used = {}            # sym -> {comp: (used, ts)} כפי שדווח ע"י מורים
live_overflow = {}        # sym -> {comp: (overflow, ts)} - מחשבים פעילים מעבר למכסת הרישיון, כפי שדווח ע"י מורים
live_marked = {}          # sym -> {student comp: ts} מחשבי תלמידים שדווחו עם lic_mark
teacher_ver = {}
udp_tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try: udp_tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
except Exception: pass

def get_active_dict(store, sym, timeout_sec=35):
    now = time.time()
    d = store.get(sym, {})
    return {k: ts for k, ts in list(d.items()) if (now - ts) <= timeout_sec}

def register_computer_seat(sym, comp, role="student"):
    if not comp: return
    if sym not in schools_db: return          # בתי ספר נוספים רק ע"י הזנה ידנית
    inf = schools_db[sym]
    lst = inf.setdefault("reg_teachers" if role == "teacher" else "reg_students", [])
    if comp not in lst: lst.append(comp); save_schools()

def used_seats(sym):
    now = time.time()
    fresh = [u for (u, ts) in live_used.get(sym, {}).values() if now - ts < 120]
    if fresh:
        # כל מורה מדווח את הספירה שלו (תלמידים מסומנים + המחשב שלו); מורים נוספים בבית הספר = עוד מושב לכל אחד
        t_live = sum(1 for ts in live_teachers.get(sym, {}).values() if now - ts < 120)
        return max(fresh) + max(0, t_live - 1)
    return sum(1 for ts in live_marked.get(sym, {}).values() if now - ts < 86400)

def overflow_seats(sym):
    """מחשבים מחוברים כרגע מעבר למכסת הרישיון של בית הספר, כפי שדווח ע"י המורה/ים (ערך הכי גבוה = הכי אמין)."""
    now = time.time()
    fresh = [v for (v, ts) in live_overflow.get(sym, {}).values() if now - ts < 120]
    return max(fresh) if fresh else 0

def publish_token(sym, stable=False):
    inf = schools_db.get(sym)
    if not inf or not inf.get("token"): return
    pkt_dict = {"command": "LICENSE_TOKEN", "school_symbol": sym, "token": inf["token"], "ts": time.time()}
    pkt = json.dumps(pkt_dict, ensure_ascii=False).encode("utf-8")
    for port in (44555, 44556):
        try: udp_tx.sendto(pkt, ("255.255.255.255", port))
        except Exception: pass
    cloud_publish(sym, "commands", pkt_dict)
    if stable:
        def _do():
            try:
                req = urllib.request.Request(f"https://ntfy.sh/ic280_lic_{sym}", data=inf["token"].encode("ascii"), method="POST", headers=PLAIN_HEADERS)
                urllib.request.urlopen(req, timeout=5.0, context=_ssl_ctx).read()
            except Exception: pass
        threading.Thread(target=_do, daemon=True).start()

def github_sync_licenses():
    """דוחף licenses.json ל-GitHub אוטומטית (גיבוי קבוע לרישיונות, בנוסף לענן) – ברקע."""
    gh = core.load_github_cfg()
    if not (gh.get("repo") and gh.get("token")): return
    def _do():
        # מיזוג עם הקובץ הקיים: רישיונות שהונפקו מאדמין הרשת (docs/admin) לא נמחקים, ולכל סמל נשאר ה-serial הגבוה
        lic = {}
        try:
            cur = json.loads(core.read_source(core.github_raw_url(gh["repo"]), "licenses.json").decode("utf-8")).get("licenses") or {}
            lic = {str(k): v for k, v in cur.items() if core.parse_token(v, KEYS["pub"])}
        except Exception:
            pass
        for sy, v in schools_db.items():
            if not v.get("token"): continue
            rp = core.parse_token(lic.get(sy, ""), KEYS["pub"]) if lic.get(sy) else None
            if not rp or int(rp.get("serial", 0)) < int(v.get("serial", 0)): lic[sy] = v["token"]
        data = json.dumps({"v": 1, "licenses": lic}, ensure_ascii=False, indent=1).encode("utf-8")
        ok, msg = core.github_put_file(gh["repo"], gh["token"], "licenses.json", data, message="licenses")
        admin_cfg["gh_last"] = ("✅ " if ok else "⚠️ ") + time.strftime("%H:%M ") + msg
    threading.Thread(target=_do, daemon=True).start()

def github_dialog():
    gh = core.load_github_cfg()
    repo = simpledialog.askstring("GitHub", "מאגר ציבורי בפורמט owner/repo (למשל moshe/icademia-updates):", initialvalue=gh.get("repo", ""))
    if not repo: return
    tok = simpledialog.askstring("GitHub", "טוקן (Fine-grained, הרשאת Contents: Read & write על המאגר הזה בלבד).\nנשמר מקומית ליד keys.json ולא נכנס לאפליקציות:", initialvalue=gh.get("token", ""), show="*")
    if tok is None: return
    core.save_github_cfg(repo, tok)
    messagebox.showinfo("GitHub", "נשמר.\nכתובת העדכונים לבנייה: " + core.github_raw_url(repo) + "\n(הבונה מפרסם לשם אוטומטית; רישיונות נדחפים בכל הנפקה.)")
    github_sync_licenses()

upd_state = {"msg": "", "staged": None}

def admin_check_update(manual=False):
    base = (open(os.path.join(DATA_DIR, "update_url.txt"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(DATA_DIR, "update_url.txt")) else "") or UPDATE_URL
    if not base:
        upd_state["msg"] = "לא הוגדר מקור עדכונים"; return
    try:
        man = core.fetch_manifest(base, KEYS["pub"])
        if not man: upd_state["msg"] = "אין גישה למקור העדכונים"; return
        if UPD.newer(man, "admin") and UPD.stage_from_base(man, "admin", base):
            upd_state["staged"] = man["version"]; upd_state["msg"] = "גרסה %s מוכנה" % man["version"]
        else:
            upd_state["msg"] = "האדמין מעודכן (גרסה %s)" % APP_VERSION
    except Exception as e:
        upd_state["msg"] = "שגיאת עדכון: " + str(e)[:50]

def admin_update_loop():
    time.sleep(10)
    while True:
        admin_check_update()
        time.sleep(1800)

def admin_apply_update():
    st = UPD.best_staged("admin")
    if not st: messagebox.showinfo("עדכון", upd_state.get("msg") or "אין עדכון מוכן."); return
    if ADMIN_EXE is None: messagebox.showinfo("עדכון", "רץ מקוד מקור – אין החלפה עצמית."); return
    if messagebox.askyesno("עדכון", "האדמין ייסגר ויפתח מחדש בגרסה %s. להמשיך?" % st[0]):
        if UPD.may_apply(st[0]): core.apply_update_and_exit(st[1], ADMIN_EXE)

def license_sync_loop():
    n = 0
    while True:
        for sym in list(schools_db.keys()): publish_token(sym, stable=(n % 12 == 0))   # ~כל שעתיים גם לערוץ הקבוע
        n += 1
        time.sleep(600)

def export_license_bundle(folder):
    bundle = {"v": 1, "licenses": {sy: v["token"] for sy, v in schools_db.items() if v.get("token")}, "generated": datetime.datetime.now().isoformat(timespec="seconds")}
    path = os.path.join(folder, "licenses.json")
    open(path, "w", encoding="utf-8").write(json.dumps(bundle, ensure_ascii=False, indent=1))
    return path

def broadcast_update_check(role="both", sym=None):
    pkt = {"ota_id": f"ota-{int(time.time()*1000)}", "command": "OTA_UPDATE", "target_role": role, "targets": "ALL", "school_symbol": sym, "ts": time.time()}
    raw = json.dumps(pkt, ensure_ascii=False).encode("utf-8")
    for port in (44555, 44556):
        try: udp_tx.sendto(raw, ("255.255.255.255", port))
        except Exception: pass
    for s_k in ([sym] if sym else list(schools_db.keys())): cloud_publish(s_k, "commands", pkt)
    messagebox.showinfo("בקשת עדכון נשלחה", "המורים והתלמידים התבקשו לבדוק עדכון עכשיו.\n(העדכון עצמו נמשך מהמקור שהוגדר בבנייה, חתום ומאומת.)")

def export_excel_csv():
    path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("Excel CSV", "*.csv")], initialfile="icademia_licenses_report.csv")
    if not path: return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["סמל מוסד", "שם בית הספר", "רישיונות שהונפקו", "מושבים בשימוש", "מורים שנראו", "תלמידים שנראו", "תוקף", "serial", "סטטוס"])
        for sym, inf in sorted(schools_db.items()):
            w.writerow([sym, inf.get("name", ""), inf.get("seats", 0), used_seats(sym), len(inf.get("reg_teachers", [])), len(inf.get("reg_students", [])),
                        inf.get("expiry", ""), inf.get("serial", 0), "פעיל" if is_school_valid(inf) else ("ניסיון בלבד" if not inf.get("token") else "פג / מבוטל")])
    messagebox.showinfo("ייצוא הושלם", f"הדוח נשמר:\n{path}")

app = tk.Tk(); app.title(f"iCademiA License Admin v{APP_VERSION}"); app.geometry("1240x700"); app.configure(bg="#eef2f7")
ui.enable_clipboard(app)
style = ttk.Style()
try:
    style.theme_use("clam")
    style.configure("Treeview", font=("Segoe UI", 10), rowheight=28, background="#ffffff", fieldbackground="#ffffff", borderwidth=0)
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#e2e8f0", foreground="#1e293b", relief="flat", padding=5)
    style.map("Treeview", background=[("selected", "#bae6fd")], foreground=[("selected", "#0c4a6e")])
except Exception: pass

hdr = tk.Frame(app, bg="#0b1220", pady=10); hdr.pack(fill=tk.X)
tk.Label(hdr, text=f"👑 iCademiA License Admin v{APP_VERSION}", bg="#0b1220", fg="#ffffff", font=("Segoe UI", 15, "bold")).pack(side=tk.RIGHT, padx=16)
tk.Label(hdr, text="הנפקת רישיונות חתומים · בלי סיסמאות · הקובץ keys.json הוא המפתח שלך", bg="#0b1220", fg="#7dd3fc", font=("Segoe UI", 10)).pack(side=tk.RIGHT, padx=6)

def backup_keys():
    dst = filedialog.asksaveasfilename(defaultextension=".json", initialfile="icademia_keys_BACKUP.json", title="שמור גיבוי של מפתח החתימה (במקום בטוח!)")
    if dst:
        try: shutil.copy2(KEYS_PATH, dst); admin_cfg["backup_done"] = True; save_cfg(); messagebox.showinfo("גיבוי", "המפתח נשמר.\nשמור אותו בדיסק-און-קי / ענן פרטי. מי שמחזיק בו יכול להנפיק רישיונות!")
        except Exception as e: messagebox.showerror("שגיאה", str(e))

rb = tk.Frame(app, bg="#f3e8ff", pady=6, padx=15); rb.pack(fill=tk.X, padx=15, pady=8)
tk.Label(rb, text="🔑 רישיון חדש 'מתלבש' על הקיים אצל כל המורים (גם אם מקטין או מבטל) · מורים בלבד מחזיקים רישיון; המושבים נספרים לפי מחשבי תלמידים", bg="#f3e8ff", fg="#581c87", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)
tk.Button(rb, text="🔎 בדוק עדכון עכשיו (כולם)", bg="#7e22ce", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=3, command=lambda: broadcast_update_check("both")).pack(side=tk.LEFT, padx=4)
tk.Button(rb, text="📥 דוח CSV", bg="#059669", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=3, command=export_excel_csv).pack(side=tk.LEFT, padx=4)
upd_btn = tk.Button(rb, text="🔄 עדכון לאדמין", bg="#0891b2", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=3, command=lambda: (admin_check_update(), admin_apply_update()))
upd_btn.pack(side=tk.LEFT, padx=4)
tk.Button(rb, text="🌐 חיבור GitHub", bg="#334155", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=3, command=github_dialog).pack(side=tk.LEFT, padx=4)
tk.Button(rb, text="💾 גבה מפתח חתימה", bg="#b45309", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=3, command=backup_keys).pack(side=tk.LEFT, padx=4)

key_lbl = tk.Label(app, text=f"מפתח חתימה: {KEYS_PATH}   ·   נוצר {KEYS.get('created','')}   ·   מזהה ציבורי: {KEYS['pub'][:16]}…", bg="#eef2f7", fg="#64748b", font=("Segoe UI", 8))
key_lbl.pack(fill=tk.X, padx=18)
warn_lbl = tk.Label(app, text="⚠️ עדיין לא גיבית את keys.json – אם הקובץ יאבד לא ניתן יהיה להנפיק רישיונות/עדכונים לתוכנות שכבר הותקנו! לחץ '💾 גבה מפתח חתימה'.",
                    bg="#fee2e2", fg="#991b1b", font=("Segoe UI", 9, "bold"), pady=4)
if not admin_cfg.get("backup_done"): warn_lbl.pack(fill=tk.X, padx=15, pady=2)

tree = ttk.Treeview(app, columns=("Symbol", "Name", "Seats", "Used", "Teachers", "Students", "Expiry", "Serial", "Status"), show="headings", height=12)
for c, t, w in [("Symbol","סמל מוסד",85),("Name","שם בית הספר",190),("Seats","מושבים שהונפקו",110),("Used","בשימוש (מסומנים)",120),("Teachers","מורים (נראו / אונליין)",140),("Students","תלמידים (נראו / אונליין)",150),("Expiry","תוקף",100),("Serial","serial",90),("Status","סטטוס",120)]:
    tree.heading(c, text=t); tree.column(c, width=w, anchor="center")
tree.pack(fill=tk.BOTH, expand=True, padx=15, pady=8)

def _sel_sym(sym=None):
    if sym: return sym
    sel = tree.selection()
    return sel[0] if sel else None

def license_dialog(sym=None):
    """יצירת רישיון חדש או עדכון קיים (אותו סמל => מתלבש על הקיים)."""
    cur = schools_db.get(sym or "", {})
    w = tk.Toplevel(app); w.title("🔑 הנפקת רישיון"); w.geometry("460x470"); w.configure(bg="#ffffff"); w.grab_set()
    tk.Label(w, text="🔑 רישיון לבית ספר", bg="#ffffff", fg="#0369a1", font=("Segoe UI", 14, "bold")).pack(pady=(14, 6))
    def row(label, init):
        tk.Label(w, text=label, bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=24)
        e = tk.Entry(w, font=("Segoe UI", 12), justify="center", relief="solid", bd=1); e.insert(0, str(init)); e.pack(fill=tk.X, padx=24, pady=(0, 6)); return e
    CUSTOM_SCHOOLS = os.path.join(DATA_DIR, "custom_schools.json")
    _sch = core.schools_all(CUSTOM_SCHOOLS)
    tk.Label(w, text="שם בית הספר (בחר מהרשימה או הקלד חדש):", bg="#ffffff", fg="#475569", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=24)
    e_name = ttk.Combobox(w, values=[f"{nm} ({sy})" for sy, nm in _sch], font=("Segoe UI", 12), justify="center")
    e_name.set(cur.get("name", "")); e_name.pack(fill=tk.X, padx=24, pady=(0, 6))
    e_sym = row("סמל מוסד:", cur.get("symbol", ""))
    def _pick(ev=None):
        v = e_name.get()
        for sy, nm in _sch:
            if v == f"{nm} ({sy})":
                e_name.set(nm); e_sym.delete(0, tk.END); e_sym.insert(0, sy); break
    e_name.bind("<<ComboboxSelected>>", _pick)
    e_seats = row("מספר רישיונות (מחשבי תלמידים):", cur.get("seats", 60))
    e_exp = row("תוקף עד (YYYY-MM-DD):", cur.get("expiry", DEFAULT_EXPIRY))
    act = tk.BooleanVar(value=cur.get("active", True))
    tk.Checkbutton(w, text="רישיון פעיל (בטל סימון = ביטול מיידי)", variable=act, bg="#ffffff", font=("Segoe UI", 10)).pack(pady=4)
    if cur: tk.Label(w, text="שינוי יונפק כרישיון חדש שמחליף את הקיים אצל כל המורים.", bg="#ffffff", fg="#64748b", font=("Segoe UI", 9)).pack()
    def _go():
        nm, sy = e_name.get().strip(), e_sym.get().strip()
        try: n = int(e_seats.get()); datetime.date.fromisoformat(e_exp.get().strip())
        except Exception: messagebox.showerror("שגיאה", "מספר רישיונות או תאריך לא תקינים", parent=w); return
        if not nm or not sy.isdigit(): messagebox.showerror("שגיאה", "חובה שם בית ספר וסמל מוסד (ספרות)", parent=w); return
        try: core.school_add(CUSTOM_SCHOOLS, sy, nm)
        except Exception: pass
        d = schools_db.setdefault(sy, {"symbol": sy, "reg_teachers": [], "reg_students": [], "serial": 0, "token": ""})
        d.update({"name": nm, "symbol": sy, "seats": n, "expiry": e_exp.get().strip(), "active": bool(act.get())})
        tok = issue_token(sy)
        w.destroy()
        try: app.clipboard_clear(); app.clipboard_append(tok)
        except Exception: pass
        messagebox.showinfo("הרישיון הונפק", f"{nm} ({sy}) · {n} מושבים · עד {d['expiry']}\n\nהקוד הועתק ללוח, ושודר אוטומטית למורים (ענן + רשת + GitHub).\nלשליחה במייל: '💾 קובץ רישיון (למייל)' או '🔤 קוד קצר'.\nהקוד הקצר: " + (core.pretty_compact(d['code']) if d.get('code') else '—'))
    tk.Button(w, text="✅ הנפק רישיון", bg="#10b981", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 12, "bold"), padx=24, pady=6, command=_go).pack(pady=12)

def save_license_file(sym=None):
    """קובץ .icadlic לשליחה במייל – המורה לוחץ 'טען קובץ רישיון' (או מדביק את תוכנו)."""
    sym = _sel_sym(sym)
    inf = schools_db.get(sym or "", {})
    if not inf.get("token"): messagebox.showinfo("רישיון", "לבית הספר הזה עדיין לא הונפק רישיון חתום."); return
    fp = filedialog.asksaveasfilename(defaultextension=".icadlic", initialfile=f"icademia_license_{sym}.icadlic", filetypes=[("iCademiA license", "*.icadlic")])
    if not fp: return
    short = core.pretty_compact(inf["code"]) if inf.get("code") else ""
    txt = ("iCademiA Control - License / רישיון\r\n%s | seats=%s | expires=%s\r\n\r\n%s\r\n\r\nShort code / קוד קצר:\r\n%s\r\n" %
           (inf.get("name", ""), inf.get("seats"), inf.get("expiry"), inf["token"], short))
    open(fp, "w", encoding="utf-8").write(txt)
    messagebox.showinfo("נשמר", "הקובץ נשמר. שלח אותו במייל; המורה: 🔑 רישיון ← 📂 טען קובץ רישיון.\n(אפשר גם להדביק את תוכן הקובץ או להקליד את הקוד הקצר.)")

def copy_short(sym=None):
    sym = _sel_sym(sym)
    inf = schools_db.get(sym or "", {})
    if not inf.get("code"): messagebox.showinfo("רישיון", "אין קוד קצר (נדרש סמל מוסד מספרי והנפקת רישיון)."); return
    app.clipboard_clear(); app.clipboard_append(core.pretty_compact(inf["code"])); messagebox.showinfo("הועתק", "הקוד הקצר הועתק:\n" + core.pretty_compact(inf["code"]))

def copy_code(sym=None):
    sym = _sel_sym(sym)
    if not sym or not schools_db.get(sym, {}).get("token"): messagebox.showinfo("רישיון", "לבית הספר הזה עדיין לא הונפק רישיון חתום."); return
    app.clipboard_clear(); app.clipboard_append(schools_db[sym]["token"]); messagebox.showinfo("הועתק", "קוד הרישיון הועתק ללוח.")

def reissue(sym, **chg):
    inf = schools_db.get(sym)
    if not inf: return
    inf.update(chg); issue_token(sym)

def edit_expiry_dialog(sym=None):
    sym = _sel_sym(sym)
    if not sym: return
    inf = schools_db[sym]
    nd = simpledialog.askstring("שינוי תוקף", f"תאריך תפוגה חדש עבור {inf.get('name')} (YYYY-MM-DD):", initialvalue=inf.get("expiry", DEFAULT_EXPIRY))
    try:
        if nd: datetime.date.fromisoformat(nd.strip()); reissue(sym, expiry=nd.strip())
    except Exception: messagebox.showerror("שגיאה", "תאריך לא תקין")

def edit_seats_dialog(sym=None):
    sym = _sel_sym(sym)
    if not sym: return
    inf = schools_db[sym]
    n = simpledialog.askinteger("מספר רישיונות", f"מספר מושבים עבור {inf.get('name')} (כרגע {inf.get('seats')}):", initialvalue=inf.get("seats", 60), minvalue=0, maxvalue=100000)
    if n is not None: reissue(sym, seats=n)

def toggle_school_license(sym=None):
    sym = _sel_sym(sym)
    if not sym: return
    inf = schools_db[sym]
    reissue(sym, active=not inf.get("active", True))

def export_bundle_dialog():
    d = filedialog.askdirectory(title="תיקיית ה-release (שם יושב manifest.json) – לשמירת licenses.json", initialdir=admin_cfg.get("release_dir", ""))
    if d:
        admin_cfg["release_dir"] = d; save_cfg()
        try: messagebox.showinfo("יוצא", f"נשמר: {export_license_bundle(d)}\nהעלה את הקובץ לאותו מקום שבו הועלה manifest.json.")
        except Exception as e: messagebox.showerror("שגיאה", str(e))

def open_details(sym=None):
    sym = _sel_sym(sym)
    if not sym: return
    inf = schools_db.get(sym, {})
    w = tk.Toplevel(app); w.title(f"פירוט: {inf.get('name')}"); w.geometry("580x450")
    tk.Label(w, text=f"🏫 {inf.get('name')} ({sym}) · מחשבים שנראו", font=("Segoe UI", 11, "bold")).pack(pady=8)
    lb = tk.Listbox(w, font=("Segoe UI", 10)); lb.pack(fill=tk.BOTH, expand=True, padx=15, pady=6)
    on_t = get_active_dict(live_teachers, sym); on_s = get_active_dict(live_students, sym)
    for tc in sorted(inf.get("reg_teachers", [])): lb.insert(tk.END, f"👩‍🏫 מורה: {tc}   [{'🟢 אונליין' if tc in on_t else '⚪ כבוי'}]")
    for sc in sorted(inf.get("reg_students", [])): lb.insert(tk.END, f"👨‍🎓 תלמיד: {sc}   [{'🟢 אונליין' if sc in on_s else '⚪ כבוי'}]")
    ovf = overflow_seats(sym)
    if ovf > 0:
        tk.Label(w, text=f"⚠️ {ovf} מחשב/ים אונליין כרגע ללא מושב פנוי ברישיון - לרשימה המדויקת: אצל המורה, כפתור 🔑 רישיון.", fg="#991b1b", font=("Segoe UI", 9, "bold"), wraplength=540, justify="right").pack(pady=4)
    tk.Label(w, text="ניהול המושבים עצמו נעשה אצל המורה (🔑 רישיון ← שחרר מושב).", fg="#64748b", font=("Segoe UI", 9)).pack(pady=6)

ctx = tk.Menu(app, tearoff=0, font=("Segoe UI", 9, "bold"))
ctx_s = [None]
ctx.add_command(label="✏️ ערוך רישיון (שם / מושבים / תוקף)", command=lambda: license_dialog(ctx_s[0]))
ctx.add_command(label="📋 העתק קוד רישיון (ארוך)", command=lambda: copy_code(ctx_s[0]))
ctx.add_command(label="🔤 העתק קוד קצר להקלדה", command=lambda: copy_short(ctx_s[0]))
ctx.add_command(label="💾 שמור קובץ רישיון (למייל)", command=lambda: save_license_file(ctx_s[0]))
ctx.add_command(label="📅 שנה תוקף", command=lambda: edit_expiry_dialog(ctx_s[0]))
ctx.add_command(label="🔢 שנה מספר רישיונות", command=lambda: edit_seats_dialog(ctx_s[0]))
ctx.add_command(label="🔴/🟢 בטל או הפעל רישיון מיידית", command=lambda: toggle_school_license(ctx_s[0]))
ctx.add_command(label="📡 שדר שוב את הרישיון עכשיו", command=lambda: publish_token(ctx_s[0], stable=True))
ctx.add_command(label="🔍 מחשבים שנראו", command=lambda: open_details(ctx_s[0]))
ctx.add_command(label="🔎 בדוק עדכון במוסד זה", command=lambda: broadcast_update_check("both", ctx_s[0]))
tree.bind("<Button-3>", lambda e: (lambda r: (tree.selection_set(r), ctx_s.__setitem__(0, r), ctx.tk_popup(e.x_root, e.y_root)) if r else None)(tree.identify_row(e.y)))
tree.bind("<Double-1>", lambda e: license_dialog(_sel_sym()))

def refresh():
    try:
        upd_btn.config(text="⬆️ עדכון מוכן (%s) – לחץ" % upd_state["staged"] if upd_state.get("staged") else "🔄 בדוק עדכון לאדמין")
        saved = tree.selection(); ex = set(tree.get_children())
        for sym, inf in sorted(schools_db.items()):
            reg_t, reg_s = len(inf.get("reg_teachers", [])), len(inf.get("reg_students", []))
            on_t, on_s = len(get_active_dict(live_teachers, sym)), len(get_active_dict(live_students, sym))
            used = used_seats(sym); seats = int(inf.get("seats", 0)) if inf.get("token") else 0
            ovf = overflow_seats(sym)
            if not inf.get("token"): status = "🟡 ניסיון בלבד"
            elif is_school_valid(inf): status = "🟢 פעיל"
            elif not inf.get("active", True): status = "🔴 מבוטל"
            else: status = "🔴 פג תוקף"
            used_txt = f"{used}" + (f" / {seats}" if inf.get("token") else "")
            if ovf > 0: used_txt += f"  ⚠️ +{ovf}"
            vals = (sym, inf.get("name", ""), seats if inf.get("token") else "—", used_txt,
                    f"👩‍🏫 {reg_t} (חי: {on_t})", f"👨‍🎓 {reg_s} (חי: {on_s})", inf.get("expiry", "") if inf.get("token") else "—", inf.get("serial", 0) or "—", status)
            tag = ("ovf",) if ovf > 0 else ()
            if sym in ex: tree.item(sym, values=vals, tags=tag)
            else: tree.insert("", tk.END, iid=sym, values=vals, tags=tag)
        tree.tag_configure("ovf", background="#fef2f2")
        for s_ in saved:
            if s_ in schools_db: tree.selection_add(s_)
    except Exception: pass
    app.after(2000, refresh)

bf = tk.Frame(app, bg="#eef2f7"); bf.pack(fill=tk.X, padx=15, pady=8)
tk.Button(bf, text="🔑 רישיון חדש לבית ספר", bg="#10b981", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 10, "bold"), padx=10, pady=5, command=lambda: license_dialog(None)).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="✏️ ערוך נבחר", bg="#0284c7", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: license_dialog(_sel_sym())).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="💾 קובץ רישיון (למייל)", bg="#0d9488", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: save_license_file()).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="🔤 קוד קצר", bg="#7c3aed", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: copy_short()).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="📋 העתק קוד", bg="#6366f1", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: copy_code()).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="📅 תוקף", bg="#f59e0b", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: edit_expiry_dialog()).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="🔴/🟢 בטל/הפעל", bg="#e11d48", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=lambda: toggle_school_license()).pack(side=tk.RIGHT, padx=4)
tk.Button(bf, text="📤 ייצא licenses.json", bg="#334155", fg="white", relief="flat", cursor="hand2", font=("Segoe UI", 9, "bold"), padx=8, pady=5, command=export_bundle_dialog).pack(side=tk.LEFT, padx=4)

def handle_admin_pkt(raw_str):
    try:
        d = json.loads(raw_str)
        if d and d.get("computer"):
            now = time.time()
            sym = str(d.get("school_symbol") or "")
            comp = d.get("computer")
            if not sym: return
            if d.get("role") == "teacher":
                live_teachers.setdefault(sym, {})[comp] = now
                register_computer_seat(sym, comp, "teacher")
                if "lic_used" in d: live_used.setdefault(sym, {})[comp] = (int(d.get("lic_used", 0)), now)
                if "lic_overflow" in d: live_overflow.setdefault(sym, {})[comp] = (int(d.get("lic_overflow", 0)), now)
                for stu_c in d.get("connected_students", []):
                    live_students.setdefault(sym, {})[stu_c] = now
                    register_computer_seat(sym, stu_c, "student")
            elif d.get("role") == "student" or d.get("type") == "telemetry":
                live_students.setdefault(sym, {})[comp] = now
                register_computer_seat(sym, comp, "student")
                mk = d.get("lic_mark")
                if isinstance(mk, dict) and str(mk.get("sym")) == sym: live_marked.setdefault(sym, {})[comp] = now
    except Exception: pass

def admin_https_poll_loop():
    seen_ids = set()
    while True:
        for sym in list(schools_db.keys()):
            for back in (0, 1):
                try:
                    url = f"https://ntfy.sh/{cloud_room(sym, 'telemetry', back)}/json?poll=1&since=25s"
                    req = urllib.request.Request(url, headers=PLAIN_HEADERS)
                    lines = urllib.request.urlopen(req, timeout=4.5, context=_ssl_ctx).read().decode("utf-8", errors="ignore").splitlines()
                    for ln in lines:
                        if not ln.strip(): continue
                        ev = json.loads(ln)
                        eid = ev.get("id")
                        if eid and eid not in seen_ids:
                            seen_ids.add(eid)
                            m = unwrap_cloud_msg(ev.get("message", ""))
                            if m: handle_admin_pkt(m)
                except Exception: pass
        if len(seen_ids) > 4000: seen_ids.clear()
        time.sleep(6.5)

def admin_udp_listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("0.0.0.0", 44555))
        while True:
            data, _ = s.recvfrom(65500); handle_admin_pkt(data.decode("utf-8"))
    except Exception: pass

threading.Thread(target=admin_udp_listener, daemon=True).start()
threading.Thread(target=admin_https_poll_loop, daemon=True).start()
threading.Thread(target=license_sync_loop, daemon=True).start()
threading.Thread(target=admin_update_loop, daemon=True).start()
refresh(); app.mainloop()
