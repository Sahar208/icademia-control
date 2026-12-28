# -*- coding: utf-8 -*-
"""בדיקת החיבור הנוסף (הפורט של Veyon) על Windows אמיתי: StudentAgent.exe בנוי, מותקן עם install_silent.bat.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: מתקין את הסוכן ומשנה כללי חומת אש.
שימוש: link_windows_test.py <תיקייה עם StudentAgent.exe ו-install_silent.bat>"""
import json, os, socket, subprocess, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_net as net
PKG = os.path.abspath(sys.argv[1]); EXE = os.path.join(os.environ["PUBLIC"], "iCademiaAgent", "StudentAgent.exe")
fails = []

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:600]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)
def sh(cmd):
    """הפלט לקובץ ולא לצינור: הסוכן שההתקנה מפעילה יורש את הצינור, וההמתנה לא הייתה נגמרת."""
    with tempfile.TemporaryFile() as f:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=f, shell=isinstance(cmd, str), timeout=120)
        f.seek(0); r.stdout = f.read(); return r
def rule(name): return sh(["netsh", "advfirewall", "firewall", "show", "rule", "name=" + name, "verbose"])
def ask(port, t=3):
    try:
        with socket.create_connection((IP, port), timeout=t) as s:
            s.settimeout(6); s.sendall(b'{"type":"probe"}'); s.shutdown(socket.SHUT_WR); d = b""
            while True:
                x = s.recv(65536)
                if not x: break
                d += x
        return json.loads(d)
    except Exception as e: return {"err": repr(e)}
def wait(fn, t=40):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(1)
def stop():
    sh('schtasks /delete /tn iCademiaWatchdog /f'); sh("taskkill /f /im StudentAgent.exe"); time.sleep(2)
def settled(): return wait(lambda: (lambda d: d if d.get("port2") else None)(ask(44557))) or ask(44557)

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); IP = s.getsockname()[0]; s.close()

# --- probe: פתוח / סירוב / Veyon ---
ls = socket.create_server(("127.0.0.1", 0)); got = []
closed = socket.socket(); closed.bind(("127.0.0.1", 0)); cp = closed.getsockname()[1]
ref = net.probe([("127.0.0.1", ls.getsockname()[1]), ("127.0.0.1", cp)], lambda i, p, k: (got.append(p), k.close()))
ck("מזהה פורט פתוח", got == [ls.getsockname()[1]], got)
ck("מזהה סירוב", ref == {("127.0.0.1", cp)}, ref)

# --- התקנה, כשיש כבר כלל חסימה ש-Windows יצר ---
sh(["netsh", "advfirewall", "firewall", "add", "rule", "name=studentagent.exe", "dir=in", "action=block", "program=" + EXE.lower(), "enable=yes", "profile=any"])
ck("כלל החסימה קיים לפני ההתקנה", rule("studentagent.exe").returncode == 0)
r = sh(["cmd", "/c", os.path.join(PKG, "install_silent.bat")])
ck("ההתקנה הסתיימה", r.returncode == 0, r.stdout.decode("utf-8", "ignore")[-400:])
ck("כלל החסימה נמחק", rule("studentagent.exe").returncode != 0)
ck("יש אישור לתוכנה", EXE.lower() in rule(net.FW_STUDENT).stdout.decode("utf-8", "ignore").lower(), rule(net.FW_STUDENT).stdout)
d = settled()
ck("הפורט הרגיל עונה", d.get("computer") == socket.gethostname(), d)
ck("הסוכן מדווח שהפורט הנוסף פתוח", d.get("port2") == "ok", d.get("port2"))
d = ask(net.VEYON_PORT); ck("הפורט של Veyon עונה", d.get("computer") == socket.gethostname(), d)
with socket.create_connection((IP, net.VEYON_PORT), timeout=3) as k: ck("הסוכן לא מזוהה כ-Veyon", not net.is_veyon(k))

# --- Veyon מותקן: לא נוגעים בפורט שלו ---
stop(); sh('sc create VeyonService binPath= "C:\\Windows\\System32\\notepad.exe" start= demand')
subprocess.Popen([EXE]); d = settled()
ck("עם Veyon: הפורט הרגיל עונה", d.get("port2") == "veyon", d)
ck("עם Veyon: 11100 נשאר פנוי", "err" in ask(net.VEYON_PORT), "taken")
sh("sc delete VeyonService")

# --- משתמש רגיל בלי אישור בחומת האש: לא מאזין, ולא נוצר כלל חסימה ---
stop(); sh(["netsh", "advfirewall", "firewall", "delete", "rule", "name=" + net.FW_STUDENT])
sh(["runas", "/trustlevel:0x20000", EXE]); d = settled()
ck("בלי אישור: הפורט הרגיל עונה", d.get("port2") == "norule", d)
ck("בלי אישור: לא מאזין ב-11100", "err" in ask(net.VEYON_PORT), "listening")
ck("בלי אישור: לא נוצר כלל חסימה", rule("studentagent.exe").returncode != 0)
stop()
print("FAILED" if fails else "ALL OK", fails, flush=True); sys.exit(1 if fails else 0)
