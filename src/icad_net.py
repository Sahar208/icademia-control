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
