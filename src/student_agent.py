# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, messagebox
import socket, json, threading, time, os, sys, queue, webbrowser, ctypes, subprocess, base64, io, shutil, datetime, ssl, re, urllib.request
import math, random
from concurrent.futures import ThreadPoolExecutor
import icad_core as core
import icad_net as net
import icad_lane
import icad_ui as ui
from icad_exam import ExamGuard, KeyHook, LockGuard, Policies, save_json, set_taskbar, lock_key_blocked, open_url_in, page_key

def _cfg(v, d):
    return d if str(v).startswith("__ICAD_") else v

# ---- מוחלפים אוטומטית ע"י prep.py בזמן הבנייה ----
APP_VERSION = _cfg("__ICAD_VERSION__", "28.0")
PUBKEY = _cfg("__ICAD_PUBKEY__", "")
UPDATE_URL = _cfg("__ICAD_UPDATE_URL__", "")
TRIAL_EXPIRY = _cfg("__ICAD_TRIAL_EXPIRY__", "2027-06-30")
TRIAL_SEATS = int(_cfg("__ICAD_TRIAL_SEATS__", "40"))
NO_WIN = 0x08000000  # CREATE_NO_WINDOW – בלי הבהוב חלוני CMD

def run_hidden(cmd, capture=False, wait=False):
    try:
        if capture:
            return subprocess.check_output(cmd, shell=True, stderr=subprocess.DEVNULL, creationflags=NO_WIN).decode("utf-8", errors="ignore")
        if wait:
            subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN)
        else:
            subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN)
    except Exception:
        pass
    return ""

try:
    run_hidden(f'taskkill /f /fi "PID ne {os.getpid()}" /im StudentAgent.exe', wait=True)
except Exception:
    pass

_single_instance_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
_bound = False
for _i in range(6):
    try:
        _single_instance_sock.bind(("127.0.0.1", 44591)); _bound = True; break
    except Exception:
        time.sleep(0.5)
if not _bound:
    sys.exit(0)

try:
    from PIL import ImageGrab, Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False

# פורט ייעודי. בכוונה לא 11100 – זה הפורט של Veyon והאזנה עליו גורמת להתנגשות.
CTRL_PORT = 44557
UDP_STUDENT_PORT, UDP_TEACHER_PORT = 44556, 44555
DATA_DIR = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "iCademiaAgent")
os.makedirs(DATA_DIR, exist_ok=True)
COMPUTER_NAME = core.unique_computer_name(socket.gethostname(), DATA_DIR)

CLASSES_FILE = os.path.join(DATA_DIR, "assigned_classes.json")
NAME_FILE = os.path.join(DATA_DIR, "student_name.txt")
NAME_LOCK_FILE = os.path.join(DATA_DIR, "name_locked.txt")
POWER_IDS_FILE = os.path.join(DATA_DIR, "power_cmd_ids.json")   # פקודות כיבוי/הפעלה מחדש שכבר בוצעו
PLACES_FILE = os.path.join(DATA_DIR, "places.json")            # באילו רשתות המחשב היה: בית ובית ספר
LOCK_FILE = os.path.join(DATA_DIR, "lock_state.json")           # המסך נעול כרגע – כדי שהנעילה תחזור אחרי הפעלה מחדש
PILL_HIDE_FILE = os.path.join(DATA_DIR, "pill_hidden.txt")
SCHOOL_NAME_FILE = os.path.join(DATA_DIR, "school_name.txt")
SCHOOL_SYMBOL_FILE = os.path.join(DATA_DIR, "school_symbol.txt")
LICENSE_FILE = os.path.join(DATA_DIR, "license_state.json")
OTA_VER_FILE = os.path.join(DATA_DIR, "ota_live_version.txt")
TEACHER_HOSTS_FILE = os.path.join(DATA_DIR, "teacher_hosts.json")
TEACHER_IP_FILE = os.path.join(DATA_DIR, "teacher_ip.txt")   # אופציונלי: כתובות מורה ידניות, אחת בכל שורה

TARGET_EXE = None
try:
    if getattr(sys, 'frozen', False):
        # הרצה ידנית מכל מקום = התקנה: מעתיק ל-DATA_DIR, סוגר מופע ישן, מפעיל משם ויוצא
        TARGET_EXE = core.self_install("StudentAgent.exe", DATA_DIR, APP_VERSION)
        if not core.single_instance("iCademiaStudentAgent"):
            os._exit(0)                                   # כבר רץ מופע אחד
        import winreg
        _k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
        winreg.SetValueEx(_k, "iCademiaStudentAgent", 0, winreg.REG_SZ, '"' + TARGET_EXE + '"')
        winreg.CloseKey(_k)
        # שומר-ראש: אם הסוכן נסגר (למשל ע"י תלמיד במנהל המשימות) – חוזר תוך ~2 דקות. בדיקה זולה ב-WMI, בלי חלון.
        try:
            _vbs = os.path.join(DATA_DIR, "watchdog.vbs")
            open(_vbs, "w", encoding="utf-8").write(
                'Set w = GetObject("winmgmts:\\\\.\\root\\cimv2")\r\n'
                'Set l = w.ExecQuery("select * from Win32_Process where Name=\'StudentAgent.exe\'")\r\n'
                'If l.Count = 0 Then CreateObject("WScript.Shell").Run """" & "' + TARGET_EXE + '" & """", 0, False\r\n')
            _q = subprocess.run(["schtasks", "/query", "/tn", "iCademiaWatchdog"], capture_output=True, creationflags=0x08000000)
            if _q.returncode != 0:
                subprocess.run(["schtasks", "/create", "/tn", "iCademiaWatchdog", "/tr", 'wscript.exe //B //Nologo "' + _vbs + '"', "/sc", "minute", "/mo", "2", "/f"],
                               capture_output=True, creationflags=0x08000000)
        except Exception:
            pass
except Exception:
    pass

def _read(path, default=""):
    try: return open(path, "r", encoding="utf-8").read().strip()
    except Exception: return default

AGENT_VERSION = APP_VERSION          # הגרסה האמיתית של ה-exe (בלי תוויות OTA מזויפות)
# אין סמל מוסד ברירת-מחדל: ריק = מקבל פקודות מכל מורה; הסמל נלמד רק מהמורה שהזין אותו
SCHOOL_NAME = _read(SCHOOL_NAME_FILE, "")
SCHOOL_SYMBOL = _read(SCHOOL_SYMBOL_FILE, "")
try: assigned_classes = json.loads(open(CLASSES_FILE, "r", encoding="utf-8").read())
except Exception: assigned_classes = []   # תלמיד חדש לא משויך לאף כיתה עד שהמורה משייך אותו
student_name = _read(NAME_FILE, "")
name_locked = _read(NAME_LOCK_FILE, "0") == "1"
pill_hidden = _read(PILL_HIDE_FILE, "0") == "1"
PILL_COLLAPSE_FILE = os.path.join(DATA_DIR, "pill_collapsed.txt")
pill_collapsed = _read(PILL_COLLAPSE_FILE, "0") == "1"
LIC = core.LicenseManager(os.path.join(DATA_DIR, "license_v2.json"), PUBKEY, lambda: SCHOOL_SYMBOL, TRIAL_EXPIRY, TRIAL_SEATS)
# מפתח הענן של בית הספר: מגיע מהמורה רק ברשת המקומית, עם אישור חתום מהאדמין. איתו הענן מוצפן,
# ופקודה מהחדר הפתוח מתקבלת רק אם היא חתומה בעצמה (רישיון) או לא מזיקה (בדיקת עדכון).
CK = core.CloudKey(os.path.join(DATA_DIR, "cloud_keys.json"), PUBKEY, lambda: SCHOOL_SYMBOL)
ADMIN_SEEN = set()
PUBLIC_OK_WITH_KEY = ("LICENSE_TOKEN", "OTA_UPDATE", "PING_STUDENT")
MARK_FILE = os.path.join(DATA_DIR, "license_mark.json")
try: lic_mark = json.loads(open(MARK_FILE, "r", encoding="utf-8").read())
except Exception: lic_mark = None
def is_ip(h): return isinstance(h, str) and bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", h))
# רק כתובות IP, לא שמות מחשב: חיפוש שם של מחשב כבוי עוצר את השליחה ב-Windows לכמה שניות בכל פעם
try: known_teachers = {h for h in json.loads(open(TEACHER_HOSTS_FILE, "r", encoding="utf-8").read()) if is_ip(h)}
except Exception: known_teachers = set()
manual_names = []         # שם מחשב (לא כתובת) שנכתב ביד ב-teacher_ip.txt: מתורגם לכתובת ברקע
for _ln in _read(TEACHER_IP_FILE, "").splitlines():
    _ln = _ln.strip()
    if _ln and not _ln.startswith("#"): known_teachers.add(_ln) if is_ip(_ln) else manual_names.append(_ln)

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

MY_LAN_IP = get_my_lan_ip()

def broadcast_targets():
    s = {"255.255.255.255", "127.0.0.1"}
    p = MY_LAN_IP.split(".")
    if len(p) == 4: s.add(".".join(p[:3] + ["255"]))
    return s

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE
PLAIN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
    "Content-Type": "text/plain; charset=utf-8"
}

def cloud_room(suffix, back=0):
    return f"ic274_{SCHOOL_SYMBOL}_{suffix}_{int(core.cloud_time() // 600) - back}"

def cloud_rooms(suffix):
    # חלון נוכחי + קודם, כדי שהודעות לא יאבדו בגבול 10 הדקות
    return [cloud_room(suffix, 0), cloud_room(suffix, 1)]

def wrap_cloud_msg(payload_dict):
    return ("ICAD_PKT:" + json.dumps(payload_dict, ensure_ascii=False)).encode("utf-8")

def unwrap_cloud_msg(txt):
    if not txt: return None
    s = txt.strip()
    if s.startswith("ICAD_PKT:"): s = s[9:].strip()
    if s.startswith("{"): return s
    return None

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
    try:
        cs = socket.create_connection((host, CTRL_PORT), timeout=connect_timeout)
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

def is_license_valid():
    return LIC.current()["valid"]

def save_mark():
    try: open(MARK_FILE, "w", encoding="utf-8").write(json.dumps(lic_mark, ensure_ascii=False))
    except Exception: pass

def detect_net_type():
    out = run_hidden("netsh wlan show interfaces", capture=True)
    # "disconnected" מכיל "connected" – לכן בודקים שורת מצב מדויקת
    if re.search(r"^\s*(State|מצב)\s*:\s*(connected|מחובר)\s*$", out, re.I | re.M): return "Wi-Fi"
    return "קווי"

NET_TYPE = detect_net_type()
help_requested = False
help_ticket_id = ""
help_seq = 0
# חסימת הצקות: אחרי 3 בקשות עזרה ב-2 דקות, הלחיצה הבאה חוסמת את הכפתור ל-5 דקות. ביטול בקשה תמיד אפשרי.
HELP_MAX, HELP_WINDOW, HELP_BLOCK = 3, 120, 300
help_times, help_block_until, help_wait_shown = [], 0.0, 0
HELP_GAP = 1.2            # מקש לחוץ (רווח חוזר כ-30 פעם בשנייה) או רצף לחיצות מהיר = לחיצה אחת
help_last_press = -99.0
broadcast_active_flag = False
sos_challenge = str(int(time.time()) % 8999 + 1000)
used_sos, seen_cmd_ids = set(), set()
teacher_clk = {}          # כתובת מורה -> הפרש השעון שלו מהשעון שלנו (שעון שגוי במחשב התלמיד לא יחסום יותר פקודות)
rx_cids = []              # מזהי הפקודות האחרונות שהגיעו אלינו – המורה רואה מזה אם הפקודות שלו מגיעות
cmd_lock = threading.Lock()
last_msgs = {}       # שולח -> (טקסט, זמן) של ההודעה האחרונה שלו
last_url_opened = ""
last_url_time = 0.0

class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte), ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte), ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

def get_battery_pct():
    try:
        st = SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            p = int(st.BatteryLifePercent)
            if 0 <= p <= 100: return p
    except Exception: pass
    return 100

def compute_sos_pin(ch):
    h = 0
    for c in f"{ch}-ICAD-SOS": h = (h * 31 + ord(c)) % 900000
    return str(100000 + h)

def get_active_window_title():
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        # InternalGetWindowText קורא את הכותרת בלי לפנות לחלון עצמו. GetWindowText ממתין לחלון שלנו כשהוא עסוק, ואז גם השליחה למורה נעצרת
        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.user32.InternalGetWindowText(hwnd, buf, 512)
        return buf.value.strip() or "שולחן עבודה"
    except Exception: return "שולחן עבודה"

def capture_screen_b64(w=128, h=72):
    if not HAS_PIL: return ""
    try:
        img = ImageGrab.grab().resize((w, h), Image.Resampling.BILINEAR)
        buf = io.BytesIO(); img.save(buf, format="PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception: return ""

CLOUD_MAX = 2800   # (מוצפן גדל בשליש) הענן (ntfy) הופך הודעה מעל 4096 בתים לקובץ מצורף, ואז האדמין והמורה לא קוראים אותה

def cloud_body(pkt):
    """דיווח לענן: קטן ומהיר, בלי תמונת מסך (התמונות עוברות רק ברשת המקומית למורה)."""
    d = dict(pkt)
    d["thumb_b64"] = ""
    body = wrap_cloud_msg(d)
    if len(body) > CLOUD_MAX:
        d["active_window"] = str(d.get("active_window", ""))[:60]; body = wrap_cloud_msg(d)
    return body

_thumb_lock = threading.Lock()
_thumb_cache = {"t": 0.0, "v": ""}
def cached_thumb():
    # תמונה אחת לכל 1.5 שניות גם אם המורה שואל הרבה פעמים
    with _thumb_lock:
        if time.time() - _thumb_cache["t"] > 1.5:
            _thumb_cache["v"] = capture_screen_b64(128, 72); _thumb_cache["t"] = time.time()
        return _thumb_cache["v"]

def show_taskbar(visible=True):
    try:
        u32 = ctypes.windll.user32
        for c in ["Shell_TrayWnd", "Shell_SecondaryTrayWnd"]:
            h = u32.FindWindowW(c, None)
            if h: u32.ShowWindow(h, 5 if visible else 0)
    except Exception: pass

cmd_queue = queue.Queue()
tx_queue = queue.Queue()
tcp_pool = ThreadPoolExecutor(max_workers=8)
chat_pool = ThreadPoolExecutor(max_workers=8)      # הודעות התלמיד לא מחכות לדיווחי המצב
overlay_lock = None
broadcast_win = None
broadcast_lbl = None
pairing_badge_win = None
msg_wins = {}        # שם המחשב של המורה ("" = הנהלה / לא ידוע) -> חלון ההודעה שלו
active_name_win = None
minimized_hwnds = []

exam_req = {}             # בקשה פתוחה של התלמיד לאתר נוסף במבחן: {"id", "url", "note"}. נשלחת בכל דיווח עד שהמורה עונה

def _exam_ended(reason):
    exam_req.clear()
    cmd_queue.put(("CLOSE_SITE_DIALOG", None)); cmd_queue.put(("UPDATE_PILL", None))
    send_instant_status_ping()

policies = Policies()
lock_guard = LockGuard()
exam_guard = ExamGuard(DATA_DIR, on_end=_exam_ended, policies=policies)
exam_guard.on_ask = lambda u: cmd_queue.put(("ASK_SITE", u))        # "בקש מהמורה" בתוך דף המבחן
exam_guard.on_site = lambda: cmd_queue.put(("UPDATE_PILL", None))

udp_tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try: udp_tx.bind(("0.0.0.0", 0))       # פורט קבוע לחבילה הזו – המורה עונה אליו, וחומת האש מעבירה תשובה לחבילה שיצאה מאיתנו
except Exception: pass
try: udp_tx.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
except Exception: pass

def build_status_dict(include_thumb=True):
    return {
        "type": "telemetry", "role": "student", "version": AGENT_VERSION,
        "school_symbol": SCHOOL_SYMBOL, "school_name": SCHOOL_NAME,
        "computer": COMPUTER_NAME, "lan_ip": MY_LAN_IP, "net_type": NET_TYPE,
        "student_name": student_name, "name_locked": name_locked,
        "help_requested": help_requested, "help_ticket_id": help_ticket_id, "help_seq": help_seq,
        "battery": get_battery_pct(), "classes": assigned_classes,
        "active_window": get_active_window_title(),
        "is_locked": overlay_lock is not None, "exam_mode": exam_guard.active, "exam_req": dict(exam_req),
        "lock_ago": round(time.time() - (lock_since if overlay_lock is not None else lock_released), 1),
        "lic_mark": lic_mark, "lic_valid": is_license_valid(), "kid": CK.kid(),
        "thumb_b64": cached_thumb() if include_thumb else "",
        "port2": port2_state[0], "net": core.net_id(), "power_err": power_err[0], "ts": time.time(), "rx": rx_cids[-8:]
    }

port2_state = [""]        # הפורט הנוסף (של Veyon): ok / veyon / norule, מוצג למורה באבחון

def start_second_port():
    """בנוסף לפורט שלנו: האזנה גם בפורט של Veyon, שיש רשתות שמעבירות רק אותו מהרשת הקווית לאלחוטית."""
    st = net.second_port_state(DATA_DIR)
    if st == "ok" and not start_student_tcp_server(net.VEYON_PORT): st = "busy"
    port2_state[0] = st

def start_student_tcp_server(port=CTRL_PORT):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # בכוונה בלי SO_REUSEADDR: ב-Windows הוא מאפשר לגנוב פורט מתוכנה אחרת
        s.bind(("0.0.0.0", port))
        s.listen(20)
    except Exception:
        s.close(); return False
    def _handle_client(c_sock, c_ip):
        try:
            c_sock.settimeout(3.5)
            data = recv_all(c_sock).decode("utf-8", errors="ignore")
            polled_at[c_ip] = time.monotonic()
            if data: handle_incoming(data, c_ip)
            frame = data[:200].find('"TEACHER_SCREEN_FRAME"') >= 0          # על כל תמונה בשידור עונים קצר
            c_sock.sendall(json.dumps(build_status_dict(include_thumb=not frame), ensure_ascii=False).encode("utf-8"))
        except Exception: pass
        finally:
            try: c_sock.close()
            except Exception: pass
    def _accept_loop():
        while True:
            try:
                conn, addr = s.accept()
                threading.Thread(target=_handle_client, args=(conn, addr[0]), daemon=True).start()
            except Exception:
                time.sleep(0.2)
    threading.Thread(target=_accept_loop, daemon=True).start()
    return True

# ---------- שליחה למורה ----------
# דיווח מצב: תמיד רק האחרון. עשרות בקשות מצב מכמה מורים הופכות לדיווח אחד, ולא לתור שהולך וגדל.
# הודעת תלמיד: נשלחת לפני הכל, ושוב עד שהמורה מאשרת שקיבלה.
STATUS_GAP = 0.25
status_pending = threading.Event()
frame_pending = threading.Event()
frame_slot = [None]
teacher_seen_at = {}      # כתובת מורה -> מתי פנתה אלינו לאחרונה
teacher_names = {}        # כתובת מורה -> שם המחשב שלה
polled_at = {}            # כתובת -> מתי התחברה אלינו ישירות (ואז היא כבר קיבלה גם תמונת מסך)
_t_fail = {}              # כתובת -> (כישלונות ברצף, מתי לנסות שוב)
_t_busy = set()
_t_lock = threading.Lock()
chats_lock = threading.Lock()
chats_out = {}            # msg_id -> הודעה שעוד לא אושרה
CHAT_RETRY = (1.5, 3, 5, 8, 12, 20)
CHAT_KEEP = 600

def teacher_due(ip): return time.monotonic() >= _t_fail.get(ip, (0, 0))[1]

def _teacher_result(ip, ok):
    """מחשב מורה כבוי לא תופס את השליחה: מנסים אותו שוב אחרי 2, 4, 8... ולכל היותר 30 שניות."""
    if ok: _t_fail.pop(ip, None); return
    n = min(_t_fail.get(ip, (0, 0))[0] + 1, 5)
    _t_fail[ip] = (n, time.monotonic() + min(30, 2 ** n))

def _push_to_teacher(host, raw_bytes, kind):
    try:
        resp = tcp_exchange(host, raw_bytes, 1.0)
        _teacher_result(host, resp is not None)
    finally:
        with _t_lock: _t_busy.discard((host, kind))
    if resp: handle_incoming(resp, host)

def _push_all(raw_bytes, kind):
    for h in list(known_teachers):
        if h == "127.0.0.1" or not teacher_due(h): continue
        with _t_lock:
            if (h, kind) in _t_busy: continue             # הקודם עוד בדרך: הבא יישלח עם המצב העדכני
            _t_busy.add((h, kind))
        tcp_pool.submit(_push_to_teacher, h, raw_bytes, kind)

def _udp_send(raw_bytes, broadcast=True):
    if len(raw_bytes) >= 60000: return
    for dst in ((broadcast_targets() if broadcast else set()) | set(known_teachers)):
        try: udp_tx.sendto(raw_bytes, (dst, UDP_TEACHER_PORT))
        except Exception: pass

def note_chat_ack(mid, ip="", host=""):
    with chats_lock:
        r = chats_out.get(mid)
        if r is None: return
        if ip: r["ips"].add(ip)
        host = host or teacher_names.get(ip, "")
        if host: r["hosts"].add(host)

def _chat_done(r, now):
    """תגובה למורה מסוימת: עד שהיא עצמה קיבלה. קריאת עזרה: עד שכל המורות שנמצאות עכשיו ברשת קיבלו."""
    if now - r["t0"] > CHAT_KEEP: return True
    to = r["pkt"].get("to_teacher")
    if to: return to in r["hosts"]
    if not r["ips"]: return False
    near = {ip for ip, t in list(teacher_seen_at.items()) if time.monotonic() - t < 60}
    return near <= r["ips"] or now - r["t0"] > 60

def _push_chat(host, raw_bytes, mid):
    resp = tcp_exchange(host, raw_bytes, 1.0)
    _teacher_result(host, resp is not None)
    if not resp: return
    try: p = json.loads(resp)
    except Exception: return
    if not isinstance(p, dict) or p.get("role") == "student": return      # כתובת ישנה של מורה שעברה למחשב של תלמיד
    note_chat_ack(mid, host, str(p.get("ack_host") or ""))                # תשובה למשלוח = המורה קיבלה (גם בגרסה ישנה)
    handle_incoming(resp, host)

def _send_chat(r):
    pkt, mid = r["pkt"], r["pkt"]["msg_id"]
    pkt["lan_ip"] = MY_LAN_IP
    raw = json.dumps(pkt, ensure_ascii=False).encode("utf-8")
    _udp_send(raw)
    first, r["n"] = r["n"] == 0, r["n"] + 1
    r["next"] = time.monotonic() + CHAT_RETRY[min(r["n"], len(CHAT_RETRY)) - 1]
    for h in list(known_teachers):
        near = r["next"] - teacher_seen_at.get(h, -999) < 90              # נשמעה עכשיו ברשת: מנסים אותה בכל סיבוב
        if h != "127.0.0.1" and h not in r["ips"] and (first or near or teacher_due(h)): chat_pool.submit(_push_chat, h, raw, mid)

def chat_retry_loop():
    while True:
        time.sleep(0.5)
        try:
            now = time.monotonic()
            with chats_lock:
                for mid, r in list(chats_out.items()):
                    if _chat_done(r, now): chats_out.pop(mid, None)
                due = [r for r in chats_out.values() if now >= r["next"]]
                for r in due: r["next"] = now + 5
            for r in due: tx_queue.put(("CHAT", r))
        except Exception: pass

def drop_help_chats():
    """קריאת עזרה שבוטלה או טופלה לא נשלחת שוב."""
    with chats_lock:
        for mid in [m for m in chats_out if m.startswith(("HELP-", "UNHELP-"))]: chats_out.pop(mid, None)

def refresh_net_info():
    global MY_LAN_IP, NET_TYPE
    old, MY_LAN_IP = MY_LAN_IP, get_my_lan_ip()
    if net.net_family(old) != net.net_family(MY_LAN_IP): TEACHER_SEEN[0] = 0.0; lane_here[0] = -1e9      # עברנו רשת: הערוץ המהיר נפתח מיד. מורה שעדיין מגיעה אלינו תירשם שוב תוך שניות
    NET_TYPE = detect_net_type()

# ---------- שליטה רק בבית הספר ----------
lane_here = [-1e9]         # מתי שמענו בענן מורה שנמצאת באותו בית ספר
last_school = [-1e9]       # מתי היינו לאחרונה בבית הספר (מאז שהמחשב נדלק)
RECENT_SCHOOL = 2 * 3600   # מי שיצא מהרשת באמצע היום ממשיך לדווח, כדי שהמורה תקבל התרעה. מי שבבית לא מדווח בערוץ המהיר

def at_school(payload):
    """האם פקודה שהגיעה מהענן נשלחה ממורה שנמצאת איתנו בבית הספר. מורה שפנתה אלינו ברשת המקומית תמיד נחשבת."""
    ip = get_my_lan_ip()
    if net.net_family(ip) != net.net_family(MY_LAN_IP): refresh_net_info()
    ok = teacher_near() or net.same_place(ip, core.net_id(), payload.get("teacher_ip"), str(payload.get("net") or ""))
    if ok: last_school[0] = time.monotonic()
    return ok

# מתי נעילה, שידור או מבחן נגמרים לבד. לפי מה שהמחשב רואה, בלי מערכת שעות: ברשת של בית מיד, ובכל מקום אחר (בלי אינטרנט,
# מצב טיסה, טלפון) אחרי זמן מוגבל מאז שהיה בבית הספר. ארוך משיעור, כדי שניתוק האינטרנט לא יעזור לברוח
LEFT_SCHOOL_FREE = 60 * 60
LEFT_EXAM_FREE = 3 * 3600      # מבחן ארוך משיעור
school_seen = [time.time()]    # מתי היינו לאחרונה בבית הספר, לפי השעון: גם הזמן שבו המחשב ישן נספר
places = {"homes": [], "schools": []}      # נתבים ביתיים (כתובת חומרה) ומזהי הרשת של בית הספר. נשמר רק במחשב הזה
try: places.update({k: [str(x) for x in v][-20:] for k, v in json.loads(open(PLACES_FILE, encoding="utf-8").read()).items() if k in places})
except Exception: pass
_away = [None]

def _note_place(kind, v):
    if v and v not in places[kind]:
        places[kind] = (places[kind] + [v])[-20:]
        try: save_json(PLACES_FILE, places)
        except Exception: pass

def at_home(mac=None):
    """רשת ביתית שהמחשב הזה כבר היה בה מחוץ לשעות הלימודים."""
    mac = net.gateway_mac() if mac is None else mac
    return mac in places["homes"] and net.home_like(MY_LAN_IP, mac) and not (core.net_id() and core.net_id() in places["schools"])

def other_day(ts):
    return time.localtime(ts)[:3] != time.localtime()[:3]

def exam_day_over():
    try: return other_day(os.path.getmtime(exam_guard.state_file))
    except OSError: return False

def release_if_left_school():
    """מחשב שננעל בבית הספר ונלקח הביתה משתחרר לבד."""
    here, now = net.net_family(MY_LAN_IP), time.monotonic()
    near = teacher_near() or now - lane_here[0] < 100
    if near: _note_place("schools", core.net_id())
    mac, hour = net.gateway_mac(), time.localtime(core.cloud_time()).tm_hour
    if not near and (hour >= 19 or hour < 6) and core.net_id() and core.net_id() not in places["schools"] and now - last_school[0] > RECENT_SCHOOL and net.home_like(MY_LAN_IP, mac):
        _note_place("homes", mac)                # איפה שהמחשב נמצא בלילה. core.net_id: הממסר ענה, ולכן גם השעה נכונה
    home = not near and at_home(mac)
    if near or (here and here == lock_net and not home): school_seen[0] = time.time()
    held, exam = overlay_lock is not None or broadcast_active_flag or broadcast_win is not None, exam_guard.active
    if not held and not exam: _away[0] = None; return
    if not (home or (overlay_lock is not None and other_day(lock_since)) or (exam and exam_day_over())):
        if time.time() - school_seen[0] < (LEFT_EXAM_FREE if exam else LEFT_SCHOOL_FREE): _away[0] = None; return
        if _away[0] is None: _away[0] = now      # עוד 2 דקות: מחשב שהתעורר בבית הספר צריך רגע להתחבר לרשת
        if now - _away[0] < 110: return
    _away[0] = None
    cmd_queue.put(("UNLOCK", None)); cmd_queue.put(("STOP_BROADCAST", None))

def net_info_loop():
    """כתובת, סוג הרשת ושמות מורה ידניים: פעולות איטיות, מחוץ למסלול השליחה."""
    while True:
        for nm in manual_names:
            try: _remember_teacher(socket.gethostbyname(nm))
            except Exception: pass
        time.sleep(30)
        try: refresh_net_info(); release_if_left_school()
        except Exception: pass

def _next_tx(last_status):
    """הדבר הבא לשליחה: (סוג, תוכן). אם שקט 2.2 שניות – דיווח מצב."""
    try: kind, item = tx_queue.get(timeout=2.2)
    except queue.Empty: return "IDLE", None
    if kind == "STATUS":
        time.sleep(max(0.0, last_status + STATUS_GAP - time.monotonic()))
        status_pending.clear()                            # לפני בניית הדיווח: שינוי שקורה מעכשיו יקבל דיווח משלו
    return kind, item

def tx_worker_loop():
    last_status = last_thumb = 0.0
    while True:
        try:
            kind, item = _next_tx(last_status)
            if kind == "CHAT":
                if item["pkt"]["msg_id"] in chats_out:
                    _send_chat(item)
                    if not teacher_near(): _lane_send(item["pkt"])
                    if item["n"] == 1: _cloud_offer(item["pkt"], True)
                continue
            if kind == "FRAME":
                frame_pending.clear()
                raw = json.dumps(frame_slot[0], ensure_ascii=False).encode("utf-8")
                _udp_send(raw, broadcast=False); _push_all(raw, "frame")
                continue
            last_status = now = time.monotonic()
            pkt = build_status_dict(include_thumb=kind == "IDLE" and teacher_near())
            raw = raw_tcp = json.dumps(pkt, ensure_ascii=False).encode("utf-8")
            if kind == "STATUS" and now - last_thumb > 4 and any(now - t < 60 and now - polled_at.get(ip, -99) > 10 for ip, t in list(teacher_seen_at.items())):
                last_thumb = now                          # מורה שלא מצליחה להתחבר אלינו (חומת אש) מקבלת את תמונת המסך מאיתנו
                raw_tcp = json.dumps(dict(pkt, thumb_b64=cached_thumb()), ensure_ascii=False).encode("utf-8")
            _udp_send(raw); _push_all(raw_tcp, "status")
            _cloud_offer(pkt, kind == "STATUS")
            _lane_status(pkt, kind == "STATUS")
        except Exception: time.sleep(0.2)

# הענן נשלח ברקע: אינטרנט איטי לא עוצר את הרשת המקומית
_cloud_slot = {"pkt": None, "urgent": False, "chats": []}
_cloud_ev = threading.Event()

def _cloud_offer(pkt, urgent):
    if pkt.get("type") == "student_chat":
        if not teacher_near() and pkt not in _cloud_slot["chats"]: _cloud_slot["chats"] = (_cloud_slot["chats"] + [pkt])[-5:]
    else:
        _cloud_slot["pkt"] = pkt; _cloud_slot["urgent"] = urgent
    _cloud_ev.set()

def cloud_report_loop():
    last_cloud_ts = 0.0
    while True:
        _cloud_ev.wait(); _cloud_ev.clear()
        try:
            _cloud_slot["chats"] = [c for c in _cloud_slot["chats"] if c["msg_id"] in chats_out]      # מה שכבר אושר לא צריך ענן
            chats, urgent = _cloud_slot["chats"], _cloud_slot["urgent"]
            pkt = chats[0] if chats else _cloud_slot["pkt"]
            now = time.time()
            if pkt is None or now - last_cloud_ts < (1800 if teacher_near() else (60 if urgent or chats else 600)): continue     # ענן: כשהמורה ברשת הוא מדווח עלינו, אז רק פעם בחצי שעה; בלי מורה – כל 10 דקות. ברשת המקומית – מיד
            last_cloud_ts = now
            if chats: _cloud_slot["chats"] = chats[1:]
            K = CK.key()
            if K:
                room = core.secret_room(K, SCHOOL_SYMBOL, "telemetry", int(core.cloud_time() // 600))
                body = core.seal(K, cloud_body(pkt)[9:], room).encode("ascii")     # cloud_body = "ICAD_PKT:" + JSON, קטן מ-3,900
            else:
                room, body = cloud_room("telemetry"), cloud_body(pkt)
            req = urllib.request.Request(f"https://ntfy.sh/{room}", data=body, method="POST", headers=PLAIN_HEADERS)
            core.cloud_urlopen(req, timeout=3.5, context=_ssl_ctx).read()
        except Exception: pass

def _poll_cmd_rooms(rooms):
    url = core.cloud_poll_url(rooms, "960s")          # בקשה אחת לכל החדרים
    return core.cloud_urlopen(urllib.request.Request(url, headers=PLAIN_HEADERS), timeout=4.5, context=_ssl_ctx).read().decode("utf-8", errors="ignore").splitlines()

_cloud_seen, _cloud_nonces, _cloud_rx_lock = set(), set(), threading.Lock()

def _cmd_rooms():
    """(מפתח, חדרים סודיים, כל החדרים) של הפקודות, עכשיו."""
    K, w = CK.key(), int(core.cloud_time() // 600)
    sec = [core.secret_room(K, SCHOOL_SYMBOL, "commands", w - b) for b in (0, 1)] if K else []
    return K, sec, sec + cloud_rooms("commands")

def _cloud_line(ln, K, sec):
    """הודעה אחת מחדר הפקודות, מהסקר או מהערוץ המהיר. מחזיר את התוכן אם היא חדשה ומותרת."""
    if not ln.strip(): return None
    ev = json.loads(ln)
    eid = ev.get("id")
    msg, room = ev.get("message", "") or "", ev.get("topic", "")
    with _cloud_rx_lock:
        if not eid or eid in _cloud_seen: return None
        _cloud_seen.add(eid)
        if len(_cloud_seen) > 4000: _cloud_seen.clear(); _cloud_seen.add(eid)
        if room in sec:
            if not msg.startswith("ICAD_ENC:"): return None
            pt, nonce = core.open_sealed(K, msg, room)
            if not pt or nonce in _cloud_nonces: return None         # הודעה מזויפת או שידור חוזר
            if len(_cloud_nonces) > 4000: _cloud_nonces.clear()
            _cloud_nonces.add(nonce)
            return pt.decode("utf-8", errors="ignore")
    m = unwrap_cloud_msg(msg)
    if m and K:
        try:
            if json.loads(m).get("command") not in PUBLIC_OK_WITH_KEY: return None      # יש מפתח: פקודה לא מוצפנת לא מתקבלת
        except Exception: return None
    return m

# ---------- הערוץ המהיר: כשאין מורה שמגיע אלינו ברשת המקומית ----------
lane = None
lane_teacher = [-1e9]      # מתי מורה פנתה אלינו לאחרונה בערוץ
_lane_st = {"last": -1e9, "dirty": False, "sig": None}
_poll_now = threading.Event()

def _lane_send(pkt):
    """דיווח או הודעה חיים למורה, בלי תמונת מסך ובלי שמירה בענן. מוצפן בדיוק כמו הדיווח הרגיל."""
    if lane is None or not lane.up or not SCHOOL_SYMBOL: return False
    try:
        K = CK.key()
        if K:
            room = core.secret_room(K, SCHOOL_SYMBOL, "telemetry", int(core.cloud_time() // 600))
            return lane.publish(room, core.seal(K, cloud_body(pkt)[9:], room))
        return lane.publish(cloud_room("telemetry"), cloud_body(pkt).decode("utf-8"))
    except Exception: return False

def _lane_status(pkt, changed):
    """שינוי נשלח מיד (לכל היותר פעם ב-2 שניות), אחרת פעם ב-25 שניות, ורק כשמורה מקשיבה."""
    now, sig = time.monotonic(), [pkt.get(k) for k in ("is_locked", "exam_mode", "classes", "student_name", "help_requested", "rx")]
    if changed or sig != _lane_st["sig"]: _lane_st["dirty"] = True
    if teacher_near() or now - lane_teacher[0] > 100: return
    if now - _lane_st["last"] < (1.8 if _lane_st["dirty"] else 25): return
    if _lane_send(pkt): _lane_st.update(last=now, dirty=False, sig=sig)

def _lane_lines(lines):
    K, sec, _ = _cmd_rooms()
    for ln in lines:
        try:
            m = _cloud_line(ln, K, sec)
            if not m: continue
            p = json.loads(m)
            if p.get("type") == "chat_ack":
                if COMPUTER_NAME in (p.get("targets") or []): note_chat_ack(str(p.get("msg_id")), "lane", str(p.get("teacher_host") or ""))
                continue
            if p.get("teacher_ip"):
                now = time.monotonic()
                if at_school(p): lane_here[0] = lane_teacher[0] = now
                elif now - last_school[0] < RECENT_SCHOOL: lane_teacher[0] = now
            if p.get("command") == "PING_STUDENT" and p.get("lane"):
                teacher_clk[str(p.get("teacher_ip"))] = float(p["ts"]) - time.time()       # הודעה חיה: כך שעון לא מכוון לא פוסל פקודות
                continue      # רק "אני מקשיבה": הדיווח הבא יוצא לפי _lane_status
            handle_incoming(m)
            if p.get("command"): threading.Timer(0.4, send_instant_status_ping).start()       # המורה רואה מיד שהפקודה בוצעה
        except Exception: pass

def start_lane():
    global lane
    lane = icad_lane.Lane(lambda: core.relay_bases()[0], lambda: _cmd_rooms()[2] if SCHOOL_SYMBOL else [], _lane_lines,
                          want=lambda: bool(SCHOOL_SYMBOL) and not teacher_near(), on_open=_poll_now.set, ctx=_ssl_ctx, headers=PLAIN_HEADERS, on_net=core.note_net).start()

def cloud_command_poll_loop():
    time.sleep(random.random() * 30)       # פיזור: לא כל הכיתה פונה לענן באותה שנייה
    while True:
        _poll_now.clear()
        try:
            K, sec, rooms = _cmd_rooms()
            for ln in _poll_cmd_rooms(rooms):
                m = _cloud_line(ln, K, sec)
                if m: handle_incoming(m)
        except Exception: pass
        _poll_now.wait(900 if teacher_near() else 300)       # פקודות מהענן (רישיון, עדכון): כל 15 דקות כשיש מורה, כל 5 בלי. פקודות המורה בכיתה מגיעות ברשת המקומית מיד

def send_to_teacher(payload, urgent=True):
    payload["lan_ip"] = MY_LAN_IP
    payload["computer"] = COMPUTER_NAME
    if payload.get("type") == "screen_frame":
        frame_slot[0] = payload
        if not frame_pending.is_set(): frame_pending.set(); tx_queue.put(("FRAME", None))
        return
    mid = str(payload.setdefault("msg_id", f"{COMPUTER_NAME}-{int(time.time()*1000)}"))
    while mid in chats_out: mid += "x"                     # שתי הודעות באותה אלפית שנייה הן שתי הודעות
    payload["msg_id"] = mid
    if mid.startswith(("HELP-", "UNHELP-")): drop_help_chats()
    r = {"pkt": payload, "t0": time.monotonic(), "next": time.monotonic() + 5, "n": 0, "ips": set(), "hosts": set()}
    with chats_lock: chats_out[mid] = r
    tx_queue.put(("CHAT", r))

def send_instant_status_ping():
    if not status_pending.is_set(): status_pending.set(); tx_queue.put(("STATUS", None))

def start_strict_exam(url, minutes=90, allow_extra="", browser="", allow_links=False):
    if not is_license_valid(): return
    exam_req.clear()
    exam_guard.start(url, minutes, allow_extra, browser, allow_links=allow_links)
    update_pill()

def stop_strict_exam():
    if exam_guard.active:
        exam_guard.stop("teacher")

def update_teacher_broadcast_frame(img_b64):
    global broadcast_win, broadcast_lbl
    if not broadcast_active_flag or not is_license_valid(): return
    if broadcast_win is None:
        broadcast_win = tk.Toplevel(root)
        broadcast_win.overrideredirect(True); broadcast_win.attributes("-topmost", True)
        sw, sh = broadcast_win.winfo_screenwidth(), broadcast_win.winfo_screenheight()
        broadcast_win.geometry(f"{sw}x{sh}+0+0"); broadcast_win.configure(bg="#0f172a")
        tk.Label(broadcast_win, text="📺 שידור חי ממסך המורה (iCademiA)", fg="white", bg="#0284c7", font=("Arial", 14, "bold"), pady=6).pack(fill=tk.X)
        broadcast_lbl = tk.Label(broadcast_win, bg="#0f172a"); broadcast_lbl.pack(fill=tk.BOTH, expand=True)
    if img_b64 and broadcast_lbl is not None:
        try: p = tk.PhotoImage(data=img_b64); broadcast_lbl.config(image=p); broadcast_lbl.image = p
        except Exception: pass

def stop_teacher_broadcast_view():
    global broadcast_win, broadcast_lbl, broadcast_active_flag
    broadcast_active_flag = False
    if broadcast_win is not None:
        try: broadcast_win.destroy()
        except Exception: pass
        broadcast_win = None; broadcast_lbl = None

LOCK_OFF_MAX = 60 * 60         # מחשב שהיה כבוי יותר מזה (שיעור) לא ננעל בעצמו, רק אם המורה אומרת. וגם נעילה מיום אחר לא חוזרת
AGENT_START = time.time()
lock_since = 0.0
lock_net = ""                  # באיזו רשת המחשב היה כשננעל
lock_released = 0.0            # השחרור האחרון (מורה, SOS, אדמין) – נעילה שקדמה לו לא חוזרת
try: lock_released = float(json.loads(open(LOCK_FILE, encoding="utf-8").read()).get("released", 0))
except Exception: pass

def save_lock_state():
    try: save_json(LOCK_FILE, {"on": overlay_lock is not None, "net": lock_net, "since": lock_since, "seen": time.time(), "school": school_seen[0], "released": lock_released})
    except Exception: pass

def apply_lock_state(on, ts):
    """המצב אצל המורה, ומתי נקבע. קובע רק אם הוא חדש יותר ממה שקרה כאן."""
    if on and overlay_lock is None and ts > lock_released + core.LOCK_SLACK: show_lock(ts)
    elif not on and overlay_lock is not None and ts > lock_since + core.LOCK_SLACK: hide_lock()

def replayed_lock(payload):
    """מיד אחרי העלייה המורה מוסרת שוב את פקודות 2 הדקות האחרונות: נעילה שכבר שוחררה כאן (למשל ב-SOS) לא חוזרת."""
    if time.time() - AGENT_START > 180: return False
    try: return float(payload["ts"]) - teacher_clk.get(payload.get("teacher_ip") or "", 0.0) < lock_released - core.LOCK_SLACK
    except Exception: return False

def resume_lock():
    """בעליית הסוכן: מחזיר נעילה שנקטעה בהפעלה מחדש או בסגירת התוכנה."""
    try:
        st = json.loads(open(LOCK_FILE, encoding="utf-8").read())
        since, seen = float(st["since"]), float(st["seen"])
    except Exception: return
    now = time.time()
    if st.get("on") and now - seen <= LOCK_OFF_MAX and not other_day(since) and not at_home():
        school_seen[0] = float(st.get("school") or seen)
        show_lock(since, str(st.get("net") or ""))
    # אחרת עולה פתוח, ואם המורה עדיין מחזיקה אותו נעול – הנעילה חוזרת כשהוא מתחבר אליה

def show_lock(since=None, at=""):
    global overlay_lock, sos_challenge, lock_since, lock_net
    if not is_license_valid() or overlay_lock is not None: return
    lock_since = since or time.time()
    lock_net = at or net.net_family(MY_LAN_IP) or lock_net       # at: נעילה שחזרה אחרי הדלקה שומרת את הרשת המקורית
    sos_challenge = str(int(time.time()) % 8999 + 1000)
    overlay_lock = tk.Toplevel(root)
    save_lock_state()                      # מיד: גם כיבוי באותו רגע לא מבטל את הנעילה
    overlay_lock.overrideredirect(True); overlay_lock.attributes("-topmost", True)
    sw, sh = overlay_lock.winfo_screenwidth(), overlay_lock.winfo_screenheight()
    vx, vy = 0, 0
    try:                                   # כל המסכים (גם מסך שני / מקרן), לא רק הראשי
        u = ctypes.windll.user32
        vx, vy, vw, vh = u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)
        if vw > 0 and vh > 0: sw, sh = vw, vh
    except Exception: pass
    overlay_lock.geometry(f"{sw}x{sh}+{vx}+{vy}"); overlay_lock.configure(bg="#0f172a")
    try: overlay_lock.focus_force()
    except Exception: pass
    f = tk.Frame(overlay_lock, bg="#0f172a"); f.place(relx=0.5, rely=0.5, anchor="center")
    tk.Label(f, text=f"iCademiA – {SCHOOL_NAME}", fg="#38bdf8", bg="#0f172a", font=("Arial", 22, "bold")).pack(pady=8)
    tk.Label(f, text="עיניים למורה\nהמסך נעול כעת", fg="white", bg="#0f172a", font=("Arial", 42, "bold")).pack(pady=12)
    sf = tk.Frame(f, bg="#1e293b", padx=16, pady=12); sf.pack(pady=18)
    tk.Label(sf, text=f"קוד אתגר SOS: {sos_challenge}", fg="#fbbf24", bg="#1e293b", font=("Arial", 12, "bold")).pack(pady=4)
    ent = tk.Entry(sf, font=("Arial", 13), justify="center", width=16); ent.pack(pady=4)
    def try_sos():
        c = ent.get().strip()
        if c == compute_sos_pin(sos_challenge) and c not in used_sos:
            used_sos.add(c); hide_lock()
    tk.Button(sf, text="🆘 שחרר בקוד SOS", bg="#ea580c", fg="white", font=("Arial", 10, "bold"), command=try_sos).pack(pady=4)
    global lock_help_btn
    lock_help_btn = tk.Button(f, text="", font=("Arial", 16, "bold"), fg="white", bd=0, padx=24, pady=8, cursor="hand2", command=lambda: toggle_help_btn())
    lock_help_btn.pack(pady=10)
    refresh_lock_help()
    policies.acquire("lock")               # אחרי שהמסך כבר מכוסה
    try:
        overlay_lock.update_idletasks()
        lock_guard.start(int(overlay_lock.wm_frame(), 16))
    except Exception: pass

def hide_lock():
    global overlay_lock, lock_released
    policies.release("lock")
    lock_guard.stop()
    if overlay_lock is not None:
        try: overlay_lock.destroy()
        except Exception: pass
        overlay_lock = None
    lock_released = time.time()
    save_lock_state()

def show_pairing_badge(num):
    global pairing_badge_win
    hide_pairing_badge()
    w = tk.Toplevel(root); pairing_badge_win = w
    w.overrideredirect(True); w.attributes("-topmost", True)
    w.geometry("210x210+50+50"); w.configure(bg="#0f172a", highlightbackground="#fbbf24", highlightthickness=3)
    tk.Label(w, text="עמדת תלמיד מס'", fg="#e2e8f0", bg="#0f172a", font=("Arial", 12, "bold")).pack(pady=8)
    tk.Label(w, text=str(num), fg="#fbbf24", bg="#0f172a", font=("Arial", 54, "bold")).pack()
    tk.Label(w, text=COMPUTER_NAME, fg="#94a3b8", bg="#0f172a", font=("Arial", 9)).pack(pady=4)
    tk.Button(w, text="✕ סגור", bg="#334155", fg="white", font=("Arial", 9, "bold"), bd=0, command=hide_pairing_badge).pack(pady=4)

def hide_pairing_badge():
    global pairing_badge_win
    if pairing_badge_win is not None:
        try: pairing_badge_win.destroy()
        except Exception: pass
        pairing_badge_win = None

def _norm_cls(n):
    t = str(n or "").strip()
    if t.startswith("כיתה"): t = t[4:]
    return "".join(ch for ch in t if ch not in " \t'\"׳״-_").lower()

_cls_cmd_ts = {}     # (מורה, כיתה) -> זמן הפקודה האחרונה שבוצעה. פקודה ישנה מאותו מורה שמגיעה באיחור (מהענן) לא דורסת חדשה

def _cls_cmd_fresh(payload):
    try: t = float(payload.get("ts") or 0)
    except Exception: t = 0.0
    if not t: return True
    th = str(payload.get("teacher_host") or payload.get("teacher_ip") or "")
    mine = {k: v for k, v in _cls_cmd_ts.items() if k[0] == th}
    if payload.get("command") == "CLEAR_CLASSES":
        if mine and t < max(mine.values()): return False
        for k in mine: _cls_cmd_ts.pop(k, None)
        _cls_cmd_ts[(th, "*")] = t; return True
    k = (th, _norm_cls(payload.get("class_name")))
    if t < max(mine.get(k, 0.0), mine.get((th, "*"), 0.0)): return False
    _cls_cmd_ts[k] = t
    if len(_cls_cmd_ts) > 500: _cls_cmd_ts.clear()
    return True

def _remove_classes(name=None):
    """name=None מסיר את כל השיוכים. השוואה סלחנית (רווחים, 'כיתה', גרשיים)."""
    if name is None: keep = []
    else:
        k = _norm_cls(name)
        keep = [c for c in assigned_classes if _norm_cls(c) != k]
    if keep != assigned_classes:
        assigned_classes[:] = keep
        try: open(CLASSES_FILE, "w", encoding="utf-8").write(json.dumps(assigned_classes, ensure_ascii=False))
        except Exception: pass
    cmd_queue.put(("UPDATE_PILL", None))
    send_instant_status_ping()

def open_name_input_dialog(force=False):
    global active_name_win
    if name_locked and not force:
        messagebox.showinfo("שם נעול", f"השם שלך ({student_name}) ננעל לעריכה ע\"י המורה.")
        return
    if active_name_win is not None:
        try:
            if active_name_win.winfo_exists(): active_name_win.lift(); return
        except Exception: pass
    w = tk.Toplevel(root); active_name_win = w
    w.title("פרטי תלמיד ושיוך לכיתה"); w.attributes("-topmost", True); w.geometry("380x280+350+210"); w.configure(bg="#ffffff")
    tk.Label(w, text=f"{SCHOOL_NAME} ({SCHOOL_SYMBOL})", fg="#0369a1", bg="#f0f9ff", font=("Arial", 10, "bold")).pack(fill=tk.X, pady=4)
    tk.Label(w, text="שם מלא של התלמיד:", fg="#475569", bg="#ffffff", font=("Arial", 10, "bold")).pack(pady=4)
    e = tk.Entry(w, font=("Arial", 12), justify="center", width=24); e.insert(0, student_name); e.pack(pady=2)
    cf = tk.Frame(w, bg="#ffffff"); cf.pack(pady=6)
    g_var, n_var = tk.StringVar(value=""), tk.StringVar(value="")   # בלי כיתה ברירת-מחדל
    ttk.Combobox(cf, textvariable=n_var, values=[""] + [str(i) for i in range(1,15)], width=5, state="readonly").pack(side=tk.LEFT, padx=4)
    ttk.Combobox(cf, textvariable=g_var, values=["", "ה","ו","ז","ח","ט","י","יא","יב"], width=5, state="readonly").pack(side=tk.LEFT, padx=4)
    def sv():
        global student_name, active_name_win
        val = e.get().strip()
        if val:
            student_name = val
            c_ch = f"כיתה {g_var.get()}{n_var.get()}" if g_var.get() and n_var.get() else ""
            if c_ch and c_ch not in assigned_classes:
                assigned_classes.append(c_ch)
                open(CLASSES_FILE, "w", encoding="utf-8").write(json.dumps(assigned_classes, ensure_ascii=False))
            open(NAME_FILE, "w", encoding="utf-8").write(student_name)
        update_pill(); active_name_win = None; w.destroy()
        send_instant_status_ping()
    tk.Button(w, text="✅ שמור פרטים", bg="#0284c7", fg="white", font=("Arial", 11, "bold"), width=20, command=sv).pack(pady=10)

def msg_sender(payload):
    """מי המורה ששלח את הפקודה: (שם המחשב שלו, השם שלו). גרסת מורה ישנה לא שולחת שם."""
    return str(payload.get("teacher_host") or ""), " ".join(str(payload.get("teacher_name") or "").split())[:30]

def open_teacher_message_popup(text, from_admin=False, sender=("", "")):
    """חלון נפרד לכל מורה: הודעה של מורה אחד לא סוגרת הודעה של מורה אחר, והתגובה חוזרת רק למי ששלח."""
    host, who = sender
    if not is_license_valid(): return
    now = time.time()
    last = last_msgs.get(host)
    if last and text == last[0] and (now - last[1]) < 4.0:
        return
    last_msgs[host] = (text, now)
    old = msg_wins.pop(host, None)
    if old is not None:
        try: old.destroy()
        except Exception: pass
    for h, o in list(msg_wins.items()):          # חלונות שהתלמיד סגר ב-X
        if not o.winfo_exists(): msg_wins.pop(h, None)
    used = {getattr(o, "slot", 0) for o in msg_wins.values()}
    w = tk.Toplevel(root); msg_wins[host] = w
    w.slot = next(i for i in range(len(used) + 1) if i not in used)
    x = 350 + 40 * (w.slot % 6); y = 240 + 50 * (w.slot % 6)
    w.title(f"הודעה מהמורה {who}".strip()); w.attributes("-topmost", True); w.geometry(f"420x240+{x}+{y}"); w.configure(bg="#ffffff")
    tk.Label(w, text=f"📩 הודעה מהמורה {who}".strip() + ":", fg="#0284c7", bg="#ffffff", font=("Arial", 13, "bold")).pack(pady=8)
    body, link = core.split_link(text) if from_admin else (text, "")      # קישור לחיץ רק בהודעות מהאדמין
    tk.Label(w, text=body, fg="#0f172a", bg="#f1f5f9", font=("Arial", 12), wraplength=380, padx=12, pady=10).pack(pady=4, fill=tk.X, padx=15)
    if link:
        def open_link():
            if exam_guard.active:                # הקישור לא יכול לשמש יציאה מהמבחן
                lb.config(text="אפשר לפתוח את הקישור אחרי המבחן", bg="#64748b"); return
            lb.config(text=core.link_label(link), bg="#0284c7")
            open_url_in(link)
        lb = tk.Button(w, text=core.link_label(link), bg="#0284c7", fg="white", activebackground="#0369a1", activeforeground="white",
                       font=("Arial", 12, "bold"), bd=0, padx=20, pady=6, cursor="hand2", command=open_link)
        lb.pack(pady=6)
    rep = tk.Entry(w, font=("Arial", 11), justify="right"); rep.pack(fill=tk.X, padx=20, pady=6)
    def send_rep():
        if rep.get().strip():
            pkt = {"type": "student_chat", "msg_id": f"{COMPUTER_NAME}-{int(time.time()*1000)}", "computer": COMPUTER_NAME, "student_name": student_name or COMPUTER_NAME, "text": rep.get().strip()}
            if host: pkt.update(to_teacher=host, to_name=who)      # רק המורה הזה מציג את התגובה
            send_to_teacher(pkt, urgent=True)
        if msg_wins.get(host) is w: msg_wins.pop(host, None)
        w.destroy()
    tk.Button(w, text=f"שלח תגובה למורה {who}".strip(), bg="#10b981", fg="white", font=("Arial", 10, "bold"), command=send_rep).pack(pady=6)
    if from_admin:                               # הודעה ארוכה + קישור: החלון גדל כדי שהכפתורים לא ייחתכו
        w.update_idletasks()
        h = max(240, w.winfo_reqheight())
        w.geometry(f"420x{h}+{x}+{max(0, min(y, w.winfo_screenheight() - h - 80))}")

# ---------- בקשה לאתר נוסף במבחן ----------
site_win = None

def close_site_dialog():
    global site_win
    if site_win is not None:
        try: site_win.destroy()
        except Exception: pass
        site_win = None

def submit_site_request(u, note=""):
    if not exam_guard.active or not ui.valid_url(u): return
    if exam_req.get("url") == u[:500] and not note: return          # אותה בקשה כבר מחכה למורה
    exam_req.clear()
    exam_req.update({"id": f"SR-{COMPUTER_NAME}-{int(time.time()*1000)}", "url": u[:500], "note": str(note).strip()[:120]})
    update_pill(); send_instant_status_ping()

def exam_site_allow(u):
    """המורה אישר אתר לכל הנבחנים. מי שביקש אותו – נפתח לו עכשיו; אצל השאר הקישור פשוט יעבוד."""
    if not exam_guard.active or not ui.valid_url(u): return
    mine = bool(exam_req) and page_key(exam_req.get("url", "")) == page_key(u)
    if mine: exam_req.clear()
    exam_guard.approve_site(u, show=mine)
    update_pill(); send_instant_status_ping()

def open_site_request_dialog():
    global site_win
    if not exam_guard.active: return
    close_site_dialog()
    w = tk.Toplevel(root); site_win = w
    w.title("בקשה לאתר נוסף"); w.attributes("-topmost", True); w.configure(bg="#ffffff")
    w.geometry(f"460x270+{max(0, (sw_init - 460) // 2)}+{max(0, (sh_init - 270) // 3)}")
    tk.Label(w, text="🌐 בקשה מהמורה לפתוח אתר נוסף", fg="#7e22ce", bg="#ffffff", font=("Segoe UI", 13, "bold")).pack(pady=(12, 6))
    tk.Label(w, text="כתובת האתר:", fg="#475569", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20)
    uf = tk.Frame(w, bg="#ffffff"); uf.pack(fill=tk.X, padx=20, pady=3)
    ue = tk.Entry(uf, font=("Segoe UI", 11), relief="solid", bd=1, justify="left")
    tk.Button(uf, text="📋 הדבק", bg="#e0e7ff", fg="#3730a3", font=("Segoe UI", 9, "bold"), bd=0, padx=8, command=lambda: ui.paste_into(ue)).pack(side=tk.LEFT, padx=(0, 6))
    ue.pack(side=tk.LEFT, fill=tk.X, expand=True); ue.insert(0, exam_guard.blocked_url[:500])
    tk.Label(w, text="למה צריך אותו? (לא חובה)", fg="#475569", bg="#ffffff", font=("Segoe UI", 10, "bold")).pack(anchor="e", padx=20, pady=(6, 0))
    ne = tk.Entry(w, font=("Segoe UI", 11), relief="solid", bd=1, justify="right"); ne.pack(fill=tk.X, padx=20, pady=3)
    err = tk.Label(w, text="המבחן נשאר פתוח, והתשובות לא נמחקות.", fg="#64748b", bg="#ffffff", font=("Segoe UI", 9)); err.pack()
    def _send(*_):
        u = ui.clean_url(ue.get())
        if not ui.valid_url(u) or len(u) > 500:
            err.config(text="הכתובת לא תקינה. לדוגמה: he.wikipedia.org", fg="#dc2626"); return
        submit_site_request(u, ne.get()); close_site_dialog()
    bf = tk.Frame(w, bg="#ffffff"); bf.pack(pady=8)
    tk.Button(bf, text="שלח למורה", bg="#7e22ce", fg="white", font=("Segoe UI", 11, "bold"), bd=0, padx=20, pady=4, command=_send).pack(side=tk.RIGHT, padx=4)
    tk.Button(bf, text="ביטול", bg="#e2e8f0", fg="#334155", font=("Segoe UI", 11, "bold"), bd=0, padx=14, pady=4, command=close_site_dialog).pack(side=tk.RIGHT, padx=4)
    ue.bind("<Return>", _send); ne.bind("<Return>", _send)
    w.lift(); w.focus_force(); ue.focus_set(); ue.select_range(0, tk.END)

def site_btn_click():
    if exam_req:                                   # לחיצה נוספת בזמן המתנה = ביטול הבקשה
        exam_req.clear(); update_pill(); send_instant_status_ping()
    else: open_site_request_dialog()

def exam_site_answer(rid, ok, sender=("", "")):
    """תשובת המורה. מתקבלת רק לבקשה שעדיין פתוחה; נפתחת הכתובת שהתלמיד ביקש, לא כתובת מההודעה."""
    if not exam_req or exam_req.get("id") not in rid: return
    u = exam_req.get("url", ""); exam_req.clear()
    if not (ok and exam_guard.approve_site(u)):
        open_teacher_message_popup("הבקשה לפתוח אתר נוסף לא אושרה. ממשיכים במבחן.", sender=sender)
    update_pill(); send_instant_status_ping()

TEACHER_SEEN = [0.0]      # מתי המורה פנה אלינו לאחרונה ברשת המקומית
def teacher_near():
    """יש מורה ברשת המקומית: הוא מדווח עלינו לאדמין ומעביר פקודות, אז כמעט לא פונים לענן (חוסך את המכסה החינמית)."""
    return time.time() - TEACHER_SEEN[0] < 180

def _remember_teacher(ip):
    if is_ip(ip) and ip not in ("127.0.0.1", "0.0.0.0", "255.255.255.255") and ip not in known_teachers:
        known_teachers.add(ip)
        try: open(TEACHER_HOSTS_FILE, "w", encoding="utf-8").write(json.dumps(list(known_teachers)))
        except Exception: pass

def _power_cmd_once(cid):
    """True רק בפעם הראשונה שפקודת כיבוי/הפעלה מחדש מגיעה. נשמר בדיסק לפני הביצוע:
    אחרי העלייה seen_cmd_ids ריק, והמורה או הענן עלולים למסור שוב את אותה פקודה – בלי זה המחשב היה נכנס ללולאת הפעלות מחדש."""
    if not cid: return True
    with cmd_lock:
        try: ids = [str(x) for x in json.load(open(POWER_IDS_FILE, encoding="utf-8"))]
        except Exception: ids = []
        if str(cid) in ids: return False
        try:
            tmp = POWER_IDS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump((ids + [str(cid)])[-30:], f); f.flush(); os.fsync(f.fileno())
            os.replace(tmp, POWER_IDS_FILE)
        except Exception: return False      # לא נשמר = אי אפשר למנוע לולאה, עדיף לא לבצע
    return True

POWER_DELAY = 3
power_err = [""]           # Windows סירב לכבות או להפעיל מחדש: המורה רואה את זה בלוח

def power_now(flag):
    """כיבוי (/s) או הפעלה מחדש (/r). אם Windows מסרב, ניסיון שני בדרך אחרת, ואם גם הוא נכשל המורה יודעת."""
    power_err[0], rc = "", -1
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "shutdown.exe")
    try: rc = subprocess.run([exe, flag, "/f", "/t", str(POWER_DELAY)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN, timeout=20).returncode
    except Exception: pass
    if rc in (0, 1115, 1190): return               # 1115 / 1190 = כיבוי כבר בדרך
    try:
        rc2 = subprocess.run(["powershell", "-NoProfile", "-Command", ("Restart" if flag == "/r" else "Stop") + "-Computer -Force -ErrorAction Stop"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN, timeout=40).returncode
    except Exception: rc2 = -1
    if rc2 != 0: power_err[0] = str(rc); send_instant_status_ping()

def handle_incoming(raw_str, sender_ip=None):
    global SCHOOL_NAME, SCHOOL_SYMBOL, student_name, name_locked, pill_hidden, help_requested, help_ticket_id, help_seq, broadcast_active_flag, lic_mark, last_url_opened, last_url_time
    try: payload = json.loads(raw_str)
    except Exception: return
    if not isinstance(payload, dict): return
    if payload.get("type") == "chat_ack":
        note_chat_ack(str(payload.get("msg_id")), sender_ip or "", str(payload.get("teacher_host") or "")); return

    # תשובת המורה יכולה להכיל כמה פקודות (more = הפקודות שלפני האחרונה) – מבצעים לפי הסדר, כפילויות מסוננות לפי cmd_id
    # השעון של המורה ברגע התשובה / הסריקה – לחישוב הפרש שעונים
    tnow = payload.pop("tnow", None)
    if sender_ip:
        try:
            if tnow: teacher_clk[sender_ip] = float(tnow) - time.time()
            elif payload.get("command") == "PING_STUDENT" and payload.get("ts"): teacher_clk[payload.get("teacher_ip") or sender_ip] = float(payload["ts"]) - time.time()
        except Exception: pass
    # המורה אומרת אם המחשב הזה אמור להיות נעול (למשל אחרי הפעלה מחדש)
    ls = payload.pop("lock_state", None)
    if isinstance(ls, dict) and sender_ip and (not SCHOOL_SYMBOL or not ls.get("sym") or str(ls["sym"]) == str(SCHOOL_SYMBOL)):
        try: cmd_queue.put(("LOCK_STATE", (ls.get("on") is True, time.time() - float(ls["age"]))))
        except Exception: pass
    # רשימת המורות באותה רשת (מתשובת מורה) – מדווחים לכולן, כדי שכל מורה בכיתה תוכל לשלוט
    tl = payload.pop("teachers", None)
    if isinstance(tl, list) and sender_ip:
        for ip in tl[:8]:
            if isinstance(ip, str) and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip): _remember_teacher(ip)
    more = payload.pop("more", None)
    if isinstance(more, list):
        for it in more[:40]:
            if isinstance(it, dict) and it.get("command"):
                it.pop("more", None)
                try: handle_incoming(json.dumps(it, ensure_ascii=False), sender_ip)
                except Exception: pass

    # מורים נלמדים רק מהודעות שנראות כמו הודעת מורה (לא מכל מי שנוקש על הפורט)
    if payload.get("teacher_ip") or payload.get("command"):
        _remember_teacher(sender_ip)
        if sender_ip: TEACHER_SEEN[0] = time.time(); teacher_seen_at[sender_ip] = last_school[0] = time.monotonic()
    if payload.get("teacher_ip") and payload.get("teacher_host"): teacher_names[str(payload["teacher_ip"])] = str(payload["teacher_host"])
    for k_host in (payload.get("teacher_ip"), payload.get("teacher_host")):
        _remember_teacher(k_host)

    # סמל מוסד: אם לא הוגדר אצל התלמיד – מאמצים את הסמל שהמורה הזין (ונשמר). בלי ברירת מחדל קבועה.
    _psym = str(payload.get("school_symbol") or "")
    if not SCHOOL_SYMBOL and _psym and payload.get("role") != "student" and (payload.get("teacher_ip") or payload.get("command")):
        SCHOOL_SYMBOL = _psym
        try: open(SCHOOL_SYMBOL_FILE, "w", encoding="utf-8").write(SCHOOL_SYMBOL)
        except Exception: pass

    if payload.get("role") == "teacher" and payload.get("type") == "telemetry":
        return
    if payload.get("command") == "PING_STUDENT":
        send_instant_status_ping()
        return

    c0 = payload.get("command")
    if c0 == "LICENSE_STATE":      # פרוטוקול ישן – מתעלמים (הרישוי עבר לטוקנים חתומים)
        return

    if c0 == "SCHOOL_KEY":         # מפתח הענן – רק מהרשת המקומית (לא מהענן), ורק עם אישור חתום מהאדמין
        tgt = payload.get("targets")
        if sender_ip and (not isinstance(tgt, list) or COMPUTER_NAME in tgt):
            if CK.accept_key(payload.get("key", ""), payload.get("grant")): send_instant_status_ping()
        return

    if c0 == "LICENSE_TOKEN":      # רישיון חתום מהאדמין (דרך המורה/ענן) – מתלבש על הקיים אם serial גבוה יותר
        ok, _ = LIC.offer(payload.get("token", ""))
        if ok:
            if not is_license_valid(): cmd_queue.put(("UNLOCK", None))
            cmd_queue.put(("UPDATE_PILL", None)); send_instant_status_ping()
        return

    if c0 == "LICENSE_MARK":       # "סימון" מושב: המורה מודיע שהמחשב הזה נספר ברישיון שלו
        tgt = payload.get("targets")
        if isinstance(tgt, list) and COMPUTER_NAME not in tgt and "ALL" not in tgt: return
        tok = payload.get("token", "")
        if tok: LIC.offer(tok)
        m = {"id": str(payload.get("id", "")), "sym": str(payload.get("sym", "")), "ts": float(payload.get("ts", time.time())), "teacher": sender_ip or ""}
        if m["sym"] and m["sym"] == str(SCHOOL_SYMBOL):
            lic_mark = m; save_mark()
            cmd_queue.put(("UPDATE_PILL", None)); send_instant_status_ping()
        return

    if c0 == "LICENSE_UNMARK":
        tgt = payload.get("targets")
        if isinstance(tgt, list) and COMPUTER_NAME in tgt:
            lic_mark = None; save_mark(); send_instant_status_ping()
        return

    if c0 == "ADMIN_CMD":          # מהאדמין, רק דרך הענן (לא מהרשת המקומית). המורה מעביר את אותה פקודה גם ברשת
        if sender_ip or not core.admin_cmd_ok(payload, ADMIN_SEEN, SCHOOL_SYMBOL): return
        if payload.get("role") != "students" or not core.admin_match(payload.get("scope") or {}, COMPUTER_NAME, assigned_classes): return
        cid = "adm_" + str(payload.get("id"))
        with cmd_lock:
            if cid in seen_cmd_ids: return
            seen_cmd_ids.add(cid)
        if payload.get("action") == "UNLOCK": cmd_queue.put(("UNLOCK", None))
        elif payload.get("action") == "MSG" and payload.get("text"): cmd_queue.put(("ADMIN_MSG", "📢 הודעה מהנהלה: " + str(payload.get("text"))[:500]))
        return

    if c0 == "UPDATE_AVAILABLE":   # הודעת עדכון חתומה; האימות נעשה מול המפתח הציבורי המוטבע
        threading.Thread(target=student_update_worker, args=(payload.get("manifest"), payload.get("relay") or sender_ip), daemon=True).start()
        return

    if c0 == "OTA_UPDATE":         # "בדוק עדכון עכשיו"
        if payload.get("target_role") in ("student", "both", None):
            sym = payload.get("school_symbol")
            if not sym or not SCHOOL_SYMBOL or str(sym) == str(SCHOOL_SYMBOL):
                threading.Thread(target=student_update_worker, args=(None, None), daemon=True).start()
        return

    if payload.get("target_role") == "teacher": return
    if payload.get("school_symbol") and SCHOOL_SYMBOL and str(payload.get("school_symbol")) != str(SCHOOL_SYMBOL):
        return
    if payload.get("school_name"):
        SCHOOL_NAME = payload.get("school_name")
        try: open(SCHOOL_NAME_FILE, "w", encoding="utf-8").write(SCHOOL_NAME)
        except Exception: pass

    if not sender_ip and c0 not in net.ANYWHERE and not at_school(payload): return      # מהענן, והמחשב לא בבית הספר: אין שליטה

    cid = payload.get("cmd_id")
    # מניעת "הפעלה חוזרת" של פקודה ישנה (למשל LOCK שנשארה בתשובת המורה)
    # שיוך/הסרה מכיתה בטוחים גם באיחור (מגיעים מהענן אחרי עד 15 דקות) – מקבלים עד שעה
    max_age = 3600 if payload.get("command") in ("ASSIGN_CLASS", "UNASSIGN_CLASS", "CLEAR_CLASSES") else 300
    if cid and payload.get("ts"):
        off = teacher_clk.get(payload.get("teacher_ip") or "", teacher_clk.get(sender_ip or "", 0.0))
        if abs(time.time() + off - float(payload.get("ts"))) > max_age: return
    if cid and payload.get("command") != "TEACHER_SCREEN_FRAME":
        with cmd_lock:
            if cid in seen_cmd_ids:
                return
            seen_cmd_ids.add(cid)

    cmd = payload.get("command")
    targets = payload.get("targets")
    if isinstance(targets, list) and COMPUTER_NAME not in targets and "ALL" not in targets: return
    if cid and cmd not in ("TEACHER_SCREEN_FRAME", "PING_STUDENT"):
        rx_cids.append(str(cid)[-14:])
        del rx_cids[:-8]

    # הסרת שיוך לכיתה לא דורשת רישיון/מושב – כדי שתמיד אפשר יהיה לנקות כיתות ישנות או של מורים אחרים
    if cmd in ("UNASSIGN_CLASS", "CLEAR_CLASSES"):
        if _cls_cmd_fresh(payload): _remove_classes(None if cmd == "CLEAR_CLASSES" else payload.get("class_name"))
        else: send_instant_status_ping()
        return

    if not is_license_valid():
        if cmd in ("UNLOCK", "EXIT_EXAM", "STOP_TEACHER_BROADCAST", "CLEAR_HELP"): cmd_queue.put(("UNLOCK", None))
        elif cmd == "TEACHER_MSG" and payload.get("from_admin") and payload.get("text"): cmd_queue.put(("ADMIN_MSG", str(payload.get("text"))[:520]))
        return

    if cmd == "LOCK":
        if not replayed_lock(payload): cmd_queue.put(("LOCK", None))
    elif cmd == "UNLOCK": cmd_queue.put(("UNLOCK", None))
    elif cmd == "START_TEACHER_BROADCAST": broadcast_active_flag = True
    elif cmd == "TEACHER_SCREEN_FRAME":
        if broadcast_active_flag: cmd_queue.put(("BROADCAST_FRAME", payload.get("image_b64", "")))
    elif cmd == "STOP_TEACHER_BROADCAST":
        broadcast_active_flag = False
        cmd_queue.put(("STOP_BROADCAST", None))
    elif cmd == "HIDE_PILL":
        pill_hidden = True
        try: open(PILL_HIDE_FILE, "w", encoding="utf-8").write("1")
        except Exception: pass
        cmd_queue.put(("UPDATE_PILL", None))
    elif cmd == "SHOW_PILL":
        pill_hidden = False
        try: open(PILL_HIDE_FILE, "w", encoding="utf-8").write("0")
        except Exception: pass
        cmd_queue.put(("UPDATE_PILL", None))
    elif cmd == "CLEAR_HELP":
        help_requested = False
        help_ticket_id = ""
        help_seq += 1
        drop_help_chats()
        cmd_queue.put(("UPDATE_PILL", None))
        send_instant_status_ping()
    elif cmd == "SHOW_PAIRING":
        num = payload.get("station_numbers", {}).get(COMPUTER_NAME)
        if num is not None: cmd_queue.put(("SHOW_PAIRING", num))
    elif cmd == "DISMISS_PAIRING": cmd_queue.put(("DISMISS_PAIRING", None))
    elif cmd == "ASSIGN_CLASS":
        nc = payload.get("class_name")
        if not _cls_cmd_fresh(payload): nc = None
        if nc and nc not in assigned_classes:
            assigned_classes.append(nc)
            open(CLASSES_FILE, "w", encoding="utf-8").write(json.dumps(assigned_classes, ensure_ascii=False))
        cmd_queue.put(("DISMISS_PAIRING", None)); cmd_queue.put(("UPDATE_PILL", None))
        send_instant_status_ping()
    elif cmd == "ASK_NAME": cmd_queue.put(("ASK_NAME", False))
    elif cmd == "SET_NAME":
        if "student_name" in payload and payload.get("student_name").strip():
            student_name = payload.get("student_name").strip()
            open(NAME_FILE, "w", encoding="utf-8").write(student_name)
        if "name_locked" in payload:
            name_locked = bool(payload.get("name_locked"))
            open(NAME_LOCK_FILE, "w", encoding="utf-8").write("1" if name_locked else "0")
        cmd_queue.put(("UPDATE_PILL", None))
        send_instant_status_ping()
    elif cmd == "OPEN_URL" and payload.get("url"):
        u = payload.get("url")
        now_u = time.time()
        with cmd_lock:
            if u == last_url_opened and (now_u - last_url_time) < 4.0:
                return
            last_url_opened = u
            last_url_time = now_u
        open_url_in(u, str(payload.get("browser", "")))
    elif cmd == "START_EXAM" and payload.get("url"):
        try: mins = int(payload.get("minutes", 90))
        except Exception: mins = 90
        cmd_queue.put(("START_EXAM", (payload.get("url"), mins, str(payload.get("allow", "")), str(payload.get("browser", "")), payload.get("links") is True)))
    elif cmd == "EXIT_EXAM": cmd_queue.put(("EXIT_EXAM", None))
    elif cmd in ("EXAM_SITE_OK", "EXAM_SITE_DENY"): cmd_queue.put((cmd, ([str(x) for x in (payload.get("req_ids") or [payload.get("req_id", "")])], msg_sender(payload))))
    elif cmd == "EXAM_SITE_ALLOW": cmd_queue.put((cmd, str(payload.get("url", ""))))
    elif cmd == "TEACHER_MSG" and payload.get("text"): cmd_queue.put(("ADMIN_MSG", str(payload.get("text"))[:520]) if payload.get("from_admin") else ("TEACHER_MSG", (payload.get("text"), msg_sender(payload))))
    elif cmd == "REQUEST_SCREEN":
        b64 = capture_screen_b64(480, 270)
        if b64: send_to_teacher({"type": "screen_frame", "computer": COMPUTER_NAME, "image_b64": b64}, urgent=True)
    elif cmd == "SHUTDOWN":
        if _power_cmd_once(cid): threading.Thread(target=power_now, args=("/s",), daemon=True).start()
    elif cmd == "RESTART":
        if _power_cmd_once(cid): threading.Thread(target=power_now, args=("/r",), daemon=True).start()

# ---------------------------------------------------------------------
#  עדכון אוטומטי של סוכן התלמיד
#   1. מורה (או URL) מודיע על גרסה חדשה → manifest חתום ב-Ed25519 מאומת מול המפתח המוטבע
#   2. הקובץ יורד מהמורה (TCP 44557, בלי אינטרנט) ואם נכשל – מה-URL; מאומת SHA-256
#   3. מוחלף רק כשהמחשב לא נעול / במבחן / בשידור, ע"י סקריפט נפרד שמפעיל מחדש
# ---------------------------------------------------------------------
UPD = core.UpdateClient(DATA_DIR, PUBKEY, APP_VERSION)
UPDATE_URL_FILE = os.path.join(DATA_DIR, "update_url.txt")

def _update_base():
    return _read(UPDATE_URL_FILE, "") or UPDATE_URL

def _relay_fetch(host, ver, role="student"):
    def f(off, ln):
        raw = json.dumps({"command": "FETCH_UPDATE", "role": role, "version": ver, "offset": off, "length": ln, "ts": time.time()}).encode("utf-8")
        try:
            cs = socket.create_connection((host, CTRL_PORT), timeout=3.0)
            try:
                cs.settimeout(25.0); cs.sendall(raw)
                try: cs.shutdown(socket.SHUT_WR)
                except Exception: pass
                resp = recv_all(cs, 6 * 1024 * 1024).decode("utf-8", errors="ignore")
            finally: cs.close()
            d = json.loads(resp)
            if d.get("ok"): return d["b64"], int(d["total"])
        except Exception: pass
        return None
    def f_retry(off, ln):
        for i in range(6):                      # המורה עמוס (הרבה תלמידים במקביל) – מנסים שוב עם השהיה אקראית
            r = f(off, ln)
            if r: return r
            time.sleep(1.0 + random.random() * 3.0)
        return None
    return f_retry

def _update_log(msg):
    try:
        with open(os.path.join(DATA_DIR, "update_error.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception: pass

def student_update_worker(blob, relay_host):
    """blob = manifest חתום מהמורה; None = בדיקה מול ה-URL."""
    if not PUBKEY or TARGET_EXE is None or not UPD.try_begin(): return
    try:
        man = core.open_blob(blob, PUBKEY) if blob else None
        base = _update_base()
        if man is None and base: man = core.fetch_manifest(base, PUBKEY)
        if not man or not UPD.newer(man, "student"): return
        ok = UPD.staged_ok(man, "student")
        if not ok and relay_host:
            time.sleep(random.random() * 20)    # פיזור עומס: לא כל הכיתה מושכת באותה שנייה
            ok = UPD.stage_from_relay(man, "student", _relay_fetch(relay_host, man["version"]), chunk=512 * 1024)
        if not ok and base:
            ok = UPD.stage_from_base(man, "student", base)
        if not ok:
            _update_log("staging failed (relay/url) for version %s" % man.get("version"))
            return
        try_apply_staged()
    except Exception as e: _update_log("update error: %r" % (e,))
    finally: UPD.end()

def system_idle_for_update():
    return overlay_lock is None and not exam_guard.active and broadcast_win is None and not broadcast_active_flag

def try_apply_staged():
    st = UPD.best_staged("student")
    if not st or TARGET_EXE is None or not system_idle_for_update(): return False
    if not UPD.may_apply(st[0]): return False
    core.apply_update_and_exit(st[1], TARGET_EXE)   # לא חוזר
    return True

def update_poll_loop():
    time.sleep(45)
    UPD.cleanup(keep_roles=())
    last_poll = 0.0
    while True:
        try:
            if time.time() - last_poll > 3 * 3600 and _update_base():
                last_poll = time.time()
                student_update_worker(None, None)
            else:
                try_apply_staged()          # אם משהו ממתין (נדחה בגלל נעילה/מבחן)
        except Exception: pass
        time.sleep(30)

def help_wait_min():
    """כמה דקות נשארו לחסימת העזרה (0 = לא חסום). שעון פנימי, כדי ששינוי השעון במחשב לא יבטל את החסימה."""
    return max(0, math.ceil((help_block_until - time.monotonic()) / 60))

def help_look(on_lock=False):
    """הטקסט והצבע של כפתור העזרה, בתגית ובמסך הנעול."""
    m = 0 if help_requested else help_wait_min()
    if m: return "⏳ עזרה שוב בעוד " + ("דקה" if m == 1 else f"{m} דקות"), "#64748b"
    if help_requested: return ("✋ ביטול בקשת העזרה (המורה קיבל)" if on_lock else "✋ בטל עזרה"), "#dc2626"
    return ("✋ בקש עזרה מהמורה" if on_lock else "✋ עזרה"), "#f59e0b"

def help_block_tick():
    global help_wait_shown
    m = help_wait_min()
    if m != help_wait_shown: help_wait_shown = m; update_pill()

lock_help_btn = None
def refresh_lock_help():
    b = lock_help_btn
    if b is None or overlay_lock is None: return
    try:
        t, bg = help_look(True); b.config(text=t, bg=bg)
    except Exception: pass

_lock_tick = [0]
def keep_pill_on_top():
    """בזמן מבחן/שידור – התגית (כולל כפתור העזרה) נשארת מעל חלון המבחן."""
    if pill is None or (not exam_guard.active and broadcast_win is None): return
    try:
        pill.attributes("-topmost", True); pill.lift()
        if site_win is not None: site_win.lift()
    except Exception: pass

def keep_lock_on_top():
    """מסך נעול חייב להישאר מעל הכל: מרים אותו מחדש כל ~0.5 שנ' (אם משהו קפץ מעליו)."""
    _lock_tick[0] += 1
    if overlay_lock is None: return
    if _lock_tick[0] % 70 == 0: lock_hook.refresh()          # ~10 שניות
    if _lock_tick[0] % 400 == 0: save_lock_state()           # ~דקה
    if _lock_tick[0] % 3: return
    try:
        overlay_lock.attributes("-topmost", True); overlay_lock.lift()
        if _lock_tick[0] % 12 == 0: overlay_lock.focus_force()
    except Exception: pass

def process_gui():
    keep_lock_on_top(); help_block_tick()
    if _lock_tick[0] % 4 == 0: keep_pill_on_top()
    if not is_license_valid() and (overlay_lock is not None or exam_guard.active or broadcast_win is not None):
        hide_lock(); stop_strict_exam(); stop_teacher_broadcast_view(); update_pill()
    while not cmd_queue.empty():
        act, d = cmd_queue.get()
        try:
            if act == "TOGGLE_HELP": toggle_help_btn()
            elif act == "LOCK": show_lock()
            elif act == "LOCK_STATE": apply_lock_state(*d)
            elif act == "UNLOCK": hide_lock(); stop_strict_exam(); stop_teacher_broadcast_view()
            elif act == "BROADCAST_FRAME": update_teacher_broadcast_frame(d)
            elif act == "STOP_BROADCAST": stop_teacher_broadcast_view()
            elif act == "SHOW_PAIRING": show_pairing_badge(d)
            elif act == "DISMISS_PAIRING": hide_pairing_badge()
            elif act == "ASK_NAME": open_name_input_dialog(d)
            elif act == "UPDATE_PILL": update_pill()
            elif act == "START_EXAM": start_strict_exam(*d)
            elif act == "EXIT_EXAM": stop_strict_exam()
            elif act in ("EXAM_SITE_OK", "EXAM_SITE_DENY"): exam_site_answer(d[0], act == "EXAM_SITE_OK", d[1])
            elif act == "EXAM_SITE_ALLOW": exam_site_allow(d)
            elif act == "ASK_SITE": submit_site_request(d)
            elif act == "CLOSE_SITE_DIALOG": close_site_dialog()
            elif act == "TEACHER_MSG": open_teacher_message_popup(d[0], sender=d[1])
            elif act == "ADMIN_MSG": open_teacher_message_popup(d, True)
        except Exception: pass
    root.after(150, process_gui)

def udp_listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("0.0.0.0", UDP_STUDENT_PORT))
        while True:
            data, addr = s.recvfrom(65500)
            try: handle_incoming(data.decode("utf-8"), addr[0])
            except Exception: pass
    except Exception: pass

def udp_reply_listener():
    """תשובות המורה לדיווח ה-UDP שלנו. עובר גם כשחומת האש חוסמת פניות נכנסות (זו תשובה לחבילה שיצאה מאיתנו),
    וכך גם מחשב שעוד לא מכיר אף מורה לומד את כתובתה ומקבל את הפקודות שלה."""
    while True:
        try:
            data, addr = udp_tx.recvfrom(65500)
            handle_incoming(data.decode("utf-8", errors="ignore"), addr[0])
        except Exception:
            time.sleep(0.5)

def toggle_help_btn():
    global help_requested, help_ticket_id, help_seq, pill_hidden, help_block_until, help_last_press
    prev, help_last_press = help_last_press, time.monotonic()
    if help_last_press - prev < HELP_GAP: return
    if not help_requested:
        now = time.monotonic()
        if now < help_block_until: return
        help_times[:] = [t for t in help_times if now - t < HELP_WINDOW]
        if len(help_times) >= HELP_MAX:
            help_times.clear(); help_block_until = now + HELP_BLOCK
            help_block_tick()
            send_to_teacher({"type": "student_chat", "msg_id": f"HBLOCK-{COMPUTER_NAME}-{int(time.time()*1000)}", "computer": COMPUTER_NAME, "student_name": student_name or COMPUTER_NAME, "text": "⏳ ביקש/ה עזרה שוב ושוב, ונחסם/ה לבקשות עזרה ל-5 דקות"}, urgent=True)
            return
        help_times.append(now)
    help_seq += 1
    help_requested = not help_requested
    if help_requested:
        help_ticket_id = f"HT-{COMPUTER_NAME}-{int(time.time()*1000)}"
        pill_hidden = False                      # מי שביקש עזרה – התגית חייבת להיראות (גם אם הוסתרה קודם)
    else:
        help_ticket_id = ""
    update_pill()
    try: refresh_lock_help()
    except Exception: pass
    send_instant_status_ping()
    if help_requested:
        send_to_teacher({"type": "student_chat", "msg_id": f"HELP-{COMPUTER_NAME}-{int(time.time()*1000)}", "help_ticket_id": help_ticket_id, "help_seq": help_seq, "computer": COMPUTER_NAME, "student_name": student_name or COMPUTER_NAME, "text": "✋ מבקש/ת עזרה מהמורה!"}, urgent=True)
    else:
        send_to_teacher({"type": "student_chat", "msg_id": f"UNHELP-{COMPUTER_NAME}-{int(time.time()*1000)}", "help_ticket_id": "", "help_seq": help_seq, "computer": COMPUTER_NAME, "student_name": student_name or COMPUTER_NAME, "text": "ביטל/ה את בקשת העזרה"}, urgent=True)

def set_pill_collapsed(v):
    """מזעור התגית לנקודה קטנה בפינה (לחיצה עליה מרחיבה חזרה)."""
    global pill_collapsed
    pill_collapsed = bool(v)
    try: open(PILL_COLLAPSE_FILE, "w", encoding="utf-8").write("1" if pill_collapsed else "0")
    except Exception: pass
    destroy_pill_window(); update_pill()

def hide_pill_manually():
    global pill_hidden
    pill_hidden = True
    try: open(PILL_HIDE_FILE, "w", encoding="utf-8").write("1")
    except Exception: pass
    root.after(15, lambda: (destroy_pill_window(), update_pill()))

def hotkey_watcher():
    global pill_hidden
    u32 = ctypes.windll.user32
    while True:
        try:
            if (u32.GetAsyncKeyState(0x11) & 0x8000) and (u32.GetAsyncKeyState(0x12) & 0x8000) and (u32.GetAsyncKeyState(0x51) & 0x8000):
                cmd_queue.put(("TOGGLE_HELP", None))          # Ctrl+Alt+Q = הרם יד / בטל (עובד גם כשהתגית מוסתרת, ובמבחן)
                time.sleep(0.8)
            if (u32.GetAsyncKeyState(0x11) & 0x8000) and (u32.GetAsyncKeyState(0x12) & 0x8000) and (u32.GetAsyncKeyState(0x49) & 0x8000):
                pill_hidden = not pill_hidden
                try: open(PILL_HIDE_FILE, "w", encoding="utf-8").write("1" if pill_hidden else "0")
                except Exception: pass
                cmd_queue.put(("UPDATE_PILL", None))
                time.sleep(0.8)
        except Exception: pass
        time.sleep(0.18)

root = tk.Tk(); root.withdraw()
ui.enable_clipboard(root)
sw_init, sh_init = root.winfo_screenwidth(), root.winfo_screenheight()
PILL_W, PILL_H = 510, 32
PILL_X, PILL_Y = max(10, sw_init - 525), max(10, sh_init - 82)
pill = None
pill_lbl = None
help_btn = None
mini_btn = None
exam_btns = []
pill_mode = None
MINI_W, MINI_H = 112, 28

def destroy_pill_window():
    global pill, pill_lbl, help_btn, mini_btn
    if pill is not None:
        w_ref = pill
        pill = None; pill_lbl = None; help_btn = None; mini_btn = None
        try:
            for ch in w_ref.winfo_children(): ch.destroy()
        except Exception: pass
        try:
            w_ref.attributes("-topmost", False)
            w_ref.attributes("-alpha", 0.0)
            w_ref.geometry("1x1+-9999+-9999")
            w_ref.withdraw()
            w_ref.update_idletasks()
            w_ref.destroy()
        except Exception: pass

def pill_forced():
    """התגית הוסתרה, אבל במבחן התלמיד חייב את הכפתורים (בקשת אתר, חזרה מהאתר למבחן) – מוצגת תגית קטנה עד סוף המבחן."""
    return pill_hidden and exam_guard.active

def pill_mini():
    return pill_collapsed or pill_forced()

def create_pill_window():
    global pill, pill_lbl, help_btn, mini_btn, pill_mode
    if pill is not None and pill_mode != (pill_mini(), pill_forced()): destroy_pill_window()
    pill_mode = (pill_mini(), pill_forced())
    if pill is not None:
        try:
            if pill.winfo_exists():
                pill.deiconify()
                pill.attributes("-alpha", 0.96)
                pill.attributes("-topmost", True)
                if not pill_mini(): fit_pill()
                return
        except Exception: pass
    if pill_mini():
        pill = tk.Toplevel(root)
        pill.overrideredirect(True); pill.attributes("-topmost", True); pill.attributes("-alpha", 0.96)
        pill.configure(bg="#ffffff", highlightbackground="#0284c7", highlightthickness=2)
        mini_help = tk.Button(pill, text="✋ עזרה", bg="#f59e0b", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=3, cursor="hand2", command=toggle_help_btn)
        mini_help.pack(side=tk.LEFT)
        mini_btn = tk.Button(pill, text="🟢 iC ⬆", bg="#ffffff", fg="#0f172a", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=3, cursor="hand2", command=lambda: set_pill_collapsed(False))
        if not pill_forced(): mini_btn.pack(side=tk.LEFT)
        globals()["mini_help"] = mini_help
        pill.update_idletasks()
        w_ = pill.winfo_reqwidth(); h_ = pill.winfo_reqheight()          # גודל לפי התוכן (גם במסכי DPI גבוה) – שני הכפתורים תמיד נראים
        pill.geometry(f"{w_}x{h_}+{max(0, sw_init - w_ - 14)}+{PILL_Y}")
        return
    pill = tk.Toplevel(root)
    pill.overrideredirect(True)
    pill.attributes("-topmost", True)
    pill.attributes("-alpha", 0.96)
    pill.configure(bg="#ffffff", highlightbackground="#0284c7", highlightthickness=2)
    # הכפתורים נארזים קודם (שמאל) כדי שהטקסט הארוך לא ידחוק אותם החוצה
    tk.Button(pill, text="✕ הסתר", bg="#f1f5f9", fg="#475569", font=("Segoe UI", 8, "bold"), bd=0, padx=5, command=hide_pill_manually).pack(side=tk.LEFT, padx=3, pady=3)
    tk.Button(pill, text="— מזער", bg="#e2e8f0", fg="#334155", font=("Segoe UI", 8, "bold"), bd=0, padx=5, command=lambda: set_pill_collapsed(True)).pack(side=tk.LEFT, padx=2, pady=3)
    help_btn = tk.Button(pill, text="✋ עזרה", bg="#f59e0b", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=8, command=toggle_help_btn)
    help_btn.pack(side=tk.LEFT, padx=2, pady=3)
    tk.Button(pill, text="פרטים", bg="#e0f2fe", fg="#0369a1", font=("Segoe UI", 8, "bold"), bd=0, padx=6, command=lambda: open_name_input_dialog(False)).pack(side=tk.LEFT, padx=2, pady=3)
    pill_lbl = tk.Label(pill, text="", fg="#0f172a", bg="#ffffff", font=("Segoe UI", 8, "bold"))
    pill_lbl.pack(side=tk.RIGHT, padx=6)
    fit_pill()

def exam_buttons():
    """בזמן מבחן נוספים לתגית: בקשת אתר, ואחרי אישור – מעבר בין המבחן לאתר."""
    items = []
    if pill is not None and exam_guard.active:
        items.append(("⏳ בטל בקשת אתר", "#dc2626", site_btn_click) if exam_req else ("🌐 בקש אתר", "#7e22ce", site_btn_click))
        if exam_guard.approved:
            items += [("↩ למבחן", "#059669", exam_guard.show_exam), ("לאתר", "#0369a1", exam_guard.show_site)]
    try: same = bool(items) and [b["text"] for b in exam_btns] == [t for t, _, _ in items]
    except Exception: same = False                       # התגית נבנתה מחדש
    if same: return                                      # לא בונים מחדש בלי צורך: לחיצה באמצע הבנייה הולכת לאיבוד
    for b in list(exam_btns):
        try: b.destroy()
        except Exception: pass
    exam_btns.clear()
    if not items: return
    for t, bg, fn in items:
        b = tk.Button(pill, text=t, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=8, pady=3, cursor="hand2", command=fn)
        b.pack(side=tk.LEFT, padx=2); exam_btns.append(b)
    if pill_mini():
        pill.update_idletasks()
        pill.geometry(f"{pill.winfo_reqwidth()}x{pill.winfo_reqheight()}+{max(0, sw_init - pill.winfo_reqwidth() - 14)}+{PILL_Y}")

def fit_pill():
    """גודל התגית נקבע לפי התוכן ונצמד לפינה הימנית-תחתונה; אף כפתור לא נחתך."""
    if pill is None or pill_mini(): return
    try:
        pill.update_idletasks()
        w_ = min(pill.winfo_reqwidth(), sw_init - 20); h_ = max(pill.winfo_reqheight(), PILL_H)
        pill.geometry(f"{w_}x{h_}+{max(0, sw_init - w_ - 14)}+{PILL_Y}")
    except Exception: pass

def update_pill():
    try: refresh_lock_help()
    except Exception: pass
    if pill_hidden and not pill_forced():
        destroy_pill_window()
        return
    create_pill_window()
    had_exam_btns = bool(exam_btns)
    exam_buttons()
    if pill_mini() and had_exam_btns and not exam_btns:       # המבחן נגמר – התגית הקטנה חוזרת לגודלה
        destroy_pill_window(); create_pill_window()
    disp = student_name if student_name else COMPUTER_NAME
    lk = " 🔒" if name_locked else ""
    dot = "🟢" if is_license_valid() else "🔴"
    if mini_btn is not None:
        mini_btn.config(text=("✋ ביקשת ⬆" if help_requested else f"{dot} iC ⬆"), bg="#fde68a" if help_requested else "#ffffff")
        try:
            t, bg = help_look(); globals()["mini_help"].config(text=t, bg=bg)
            pill.update_idletasks()                        # הטקסט של החסימה ארוך יותר
            pill.geometry(f"{pill.winfo_reqwidth()}x{pill.winfo_reqheight()}+{max(0, sw_init - pill.winfo_reqwidth() - 14)}+{PILL_Y}")
        except Exception: pass
    if help_btn is not None:
        t, bg = help_look(); help_btn.config(text=t, bg=bg)
    if pill_lbl is not None:
        pill_lbl.config(text=f"{dot} iCademiA v{AGENT_VERSION} | {str(disp)[:22]}{lk} | { ','.join(assigned_classes)[:30] }")
        fit_pill()

update_pill()
start_student_tcp_server()
threading.Thread(target=start_second_port, daemon=True).start()
threading.Thread(target=udp_listener, daemon=True).start()
threading.Thread(target=udp_reply_listener, daemon=True).start()
for _fn in (tx_worker_loop, chat_retry_loop, net_info_loop, cloud_report_loop): threading.Thread(target=_fn, daemon=True).start()
core.start_relay_updater(_update_base, os.path.join(DATA_DIR, "relay.json"))
threading.Thread(target=cloud_command_poll_loop, daemon=True).start()
start_lane()
threading.Thread(target=hotkey_watcher, daemon=True).start()
threading.Thread(target=update_poll_loop, daemon=True).start()
lock_hook = KeyHook(lambda: overlay_lock is not None, blocker=lock_key_blocked)
try: lock_hook.start()
except Exception: pass
try:
    if at_home() or exam_day_over(): exam_guard._clear_state()      # מבחן שהתחיל בבית הספר לא נפתח שוב בבית או למחרת
    if exam_guard.resume_if_needed(): update_pill()
except Exception: pass
try: resume_lock()
except Exception: pass
if overlay_lock is None and not exam_guard.active:
    try: policies.release(); set_taskbar(True)     # הגבלות שנשארו מכיבוי או מהתקנה באמצע נעילה / מבחן
    except Exception: pass
root.after(150, process_gui)
root.mainloop()
