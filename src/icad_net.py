# -*- coding: utf-8 -*-
"""חיבור "סבלני" בשיטה של Veyon, בנוסף לסריקה המהירה: המורה פונה לכל כתובת ונותן לה כמה שניות לענות
(Veyon מחכה 10 שניות, הסריקה המהירה 0.35), גם בפורט שלנו וגם בפורט של Veyon.
בלי tkinter, כדי שאפשר יהיה לבדוק לבד."""
import errno, os, select, socket, subprocess, sys, time

VEYON_PORT = 11100
PATIENT_TIMEOUT = 4.0        # ב-Windows גם סירוב ("אין מי שמאזין") מגיע רק אחרי כ-2 שניות
FW_STUDENT = "iCademia_Student_App"
_NO_WIN = 0x08000000

def probe(pairs, on_open, timeout=PATIENT_TIMEOUT, batch=128, stop=None):
    """מנסה להתחבר לכל (כתובת, פורט), עד batch חיבורים במקביל בלי חוטים. on_open(ip, port, sock) מקבל את החיבור ואחראי לסגור אותו.
    מחזיר את קבוצת הזוגות שסירבו (המחשב דולק והרשת פתוחה, אבל אין שם מי שמאזין)."""
    todo, live, refused = list(reversed(pairs)), {}, set()
    try:
        while (todo or live) and not (stop and stop()):
            while todo and len(live) < batch:
                ip, port = todo.pop()
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.setblocking(False)
                try: err = s.connect_ex((ip, port))
                except OSError as e: err = e.errno
                if err in (0, errno.EINPROGRESS, errno.EWOULDBLOCK, 10035): live[s] = (ip, port, time.time() + timeout)
                else:
                    s.close()
                    if err in (errno.ECONNREFUSED, 10061): refused.add((ip, port))
            if not live: continue
            socks = list(live)
            _, wr, ex = select.select([], socks, socks, 0.25)        # ב-Windows כישלון מדווח ב-ex
            now = time.time()
            for s in set(wr) | set(ex):
                ip, port, _d = live.pop(s)
                err = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if err == 0 and s in wr: on_open(ip, port, s)
                else:
                    s.close()
                    if err in (errno.ECONNREFUSED, 10061): refused.add((ip, port))
            for s in [s for s, v in live.items() if v[2] < now]: live.pop(s); s.close()
    finally:
        for s in live: s.close()
    return refused

def is_phone_net(ip):
    """172.20.10.x הוא הטווח הקבוע של נקודה חמה באייפון."""
    return str(ip or "").startswith("172.20.10.")

def net_family(ip):
    """לאיזו רשת גדולה הכתובת שייכת. בבית ספר יש כמה טווחים קרובים (10.57.132 וגם 10.57.136), ולכן 10.x ו-172.x לפי שני החלקים הראשונים."""
    p = str(ip or "").split(".")
    if len(p) != 4 or not all(x.isdigit() for x in p) or p[0] == "127" or p[:2] == ["169", "254"]: return ""
    return ".".join(p[:2] if p[0] in ("10", "172") else p[:3])

HOME_10 = ("10.0", "10.1", "10.10", "10.100")      # טווחי 10 שנתבים ביתיים בארץ נותנים

def org_family(ip):
    """כמו net_family, אבל רק לטווח שמזהה ארגון (למשל 10.57). ‎192.168 ודומיו נמצאים בכל בית, ולכן לא מזהים כלום."""
    f = net_family(ip)
    return f if f.startswith("10.") and f not in HOME_10 else ""

def same_place(ip1, net1, ip2, net2):
    """האם שני מחשבים באותו בית ספר: יוצאים לאינטרנט מאותו מקום (מזהה מהממסר), או באותו טווח של הארגון."""
    if is_phone_net(ip1) or is_phone_net(ip2): return False
    return bool(net1 and net1 == net2) or bool(org_family(ip1) and org_family(ip1) == org_family(ip2))

def lesson_time(t):
    """שעות הלימודים (מ-Sahar, 28.12.2026): א'-ה' 8:00-13:40, ו' עד 13:00. שבת אין."""
    t = time.localtime(t); m = t.tm_hour * 60 + t.tm_min
    return t.tm_wday != 5 and 8 * 60 <= m < (13 * 60 if t.tm_wday == 4 else 13 * 60 + 40)      # tm_wday: 0 = שני, 4 = שישי, 5 = שבת

def gateway_mac():
    """כתובת החומרה של הנתב שאליו המחשב מחובר, או "" כשאין / לא ידוע. כך מזהים שזו אותה רשת ביתית, גם כשהטווח זהה בכל בית."""
    try:
        import ctypes
        api = ctypes.windll.iphlpapi; row = (ctypes.c_ulong * 14)(); mac = (ctypes.c_ubyte * 8)(); n = ctypes.c_ulong(8)
        if api.GetBestRoute(0x08080808, 0, ctypes.byref(row)) or not row[3]: return ""      # row[3] = dwForwardNextHop
        if api.SendARP(row[3], 0, ctypes.byref(mac), ctypes.byref(n)) or n.value != 6 or not any(mac): return ""
        return bytes(mac[:6]).hex()
    except Exception: return ""

def home_like(ip, mac):
    """האם הרשת יכולה להיות נתב ביתי. נקודה חמה של טלפון לא: אייפון ואנדרואיד בטווחים הקבועים, ולרוב עם כתובת חומרה אקראית (הסיבית השנייה דלוקה)."""
    return bool(mac and net_family(ip)) and not int(mac[:2], 16) & 2 and not org_family(ip) and not is_phone_net(ip) \
        and not str(ip).startswith(("192.168.43.", "192.168.49.", "192.168.137."))

# מותר גם כשהתלמיד לא בבית הספר: רק דברים שמשחררים את המחשב, ורישום לכיתה. כל השאר הוא שליטה, והיא רק בבית הספר
ANYWHERE = ("UNLOCK", "EXIT_EXAM", "STOP_TEACHER_BROADCAST", "CLEAR_HELP", "DISMISS_PAIRING", "ASSIGN_CLASS", "UNASSIGN_CLASS", "CLEAR_CLASSES",
            "SET_NAME", "PING_STUDENT", "OTA_UPDATE", "LICENSE_MARK", "LICENSE_UNMARK")

class SchoolNets:
    """מי מהתלמידים יצא מרשת בית הספר. רשת נחשבת של בית הספר אם תלמיד הגיע ממנה ישירות למורה, או אם נראו בה 3 מחשבים.
    where(): "phone" = נקודה חמה של אייפון, "other" = המחשב היה היום ברשת בית הספר ועבר לרשת אחרת,
    "home" = ברשת שאינה של בית הספר ולא נראה היום בבית הספר, "" = הכל רגיל או שאין לדעת."""
    MANY = 3
    def __init__(self): self.direct, self.comps = set(), {}
    def note(self, comp, ip, direct):
        f = net_family(ip)
        if not f or is_phone_net(ip): return
        self.comps.setdefault(f, set()).add(comp)
        if direct: self.direct.add(f)
    def is_school(self, f, own=()): return f in self.direct or f in own or (f.startswith("10.") and f not in HOME_10 and len(self.comps.get(f, ())) >= self.MANY)
    def where(self, comp, ip, own=(), mine="", theirs=""):
        """mine / theirs: מזהי הרשת מהממסר, של המורה ושל התלמיד."""
        f = net_family(ip)
        if not f: return ""
        if is_phone_net(ip): return "phone"
        if mine and mine == theirs: return ""
        far = bool(mine and theirs) and not org_family(ip)      # 192.168.1 של הבית נראה כמו 192.168.1 של בית הספר: המזהה מכריע
        if self.is_school(f, own) and not far: return ""
        if any(comp in list(c) and self.is_school(k, own) for k, c in list(self.comps.items()) if k != f): return "other"
        return "home" if far or not org_family(ip) else ""

def is_veyon(sock, wait=1.0):
    """Veyon (פרוטוקול VNC) מציג את עצמו ראשון: "RFB ...". הסוכן שלנו שותק עד שפונים אליו."""
    try:
        sock.settimeout(wait)
        return sock.recv(16).startswith(b"RFB")
    except OSError:
        return False

# ---------- צד התלמיד: מתי מותר להאזין גם בפורט של Veyon ----------
def veyon_installed():
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\VeyonService"))
        return True
    except Exception: return False

def _netsh(*a):
    return subprocess.run(["netsh", "advfirewall", "firewall", *a], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, creationflags=_NO_WIN, timeout=20).returncode == 0

def second_port_state(install_dir):
    """"ok" = אפשר להאזין ב-11100. "veyon" = הפורט שייך ל-Veyon שמותקן כאן. "norule" = אין לתוכנה אישור בחומת האש.
    בלי אישור אסור להאזין: אצל משתמש רגיל Windows יוצר אז לבד כלל שחוסם את כל התוכנה, כולל הפורט הרגיל."""
    try:
        if veyon_installed(): return "veyon"
        exe = os.path.join(install_dir, "StudentAgent.exe")
        if not getattr(sys, "frozen", False) or os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(os.path.abspath(exe)): return "norule"
        if _netsh("show", "rule", "name=" + FW_STUDENT): return "ok"
        import ctypes
        if ctypes.windll.shell32.IsUserAnAdmin():
            _netsh("delete", "rule", "name=all", "dir=in", "program=" + exe)       # כללי חסימה ש-Windows יצר לבד גוברים על אישור
            if _netsh("add", "rule", "name=" + FW_STUDENT, "dir=in", "action=allow", "program=" + exe, "enable=yes", "profile=any"): return "ok"
    except Exception: pass
    return "norule"
