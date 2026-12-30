# -*- coding: utf-8 -*-
"""ההגנה מפני הסרה על Windows אמיתי: StudentAgent.exe בנוי, מותקן עם install_silent.bat ומוסר עם uninstall.bat.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: מתקין ומסיר את הסוכן ויוצר משתמש.
שימוש: protect_windows_test.py <תיקייה עם StudentAgent.exe, install_silent.bat ו-uninstall.bat>"""
import os, shutil, subprocess, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_core as core
PKG = os.path.abspath(sys.argv[1]); DIR = os.path.join(os.environ["PUBLIC"], "iCademiaAgent"); EXE = os.path.join(DIR, "StudentAgent.exe")
GUARD = os.path.join(os.environ["ProgramFiles"], "iCademiA"); BAT_OK = "<DisallowStartIfOnBatteries>false"
fails = []

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:600]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)
def sh(cmd, t=120):
    with tempfile.TemporaryFile() as f:      # קובץ ולא צינור: הסוכן יורש את הצינור וההמתנה לא הייתה נגמרת
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=f, shell=isinstance(cmd, str), timeout=t)
        f.seek(0); r.stdout = f.read().replace(b"\0", b"").decode("utf-8", "ignore"); return r
def running(): return "StudentAgent.exe" in sh('tasklist /fi "imagename eq StudentAgent.exe"').stdout
def wait(fn, t=60):
    end = time.time() + t
    while time.time() < end:
        if fn(): return True
        time.sleep(1)
    return False
def kill(): sh("taskkill /f /im StudentAgent.exe"); return wait(lambda: not running(), 15)
def task(tn): return sh(["schtasks", "/query", "/tn", tn, "/xml"])
def guard(): return sh(["schtasks", "/run", "/tn", "iCademiaGuard"])

# --- מחשב שהותקן בעבר: השומר הישן לא רץ על סוללה, והסוכן מתקן את זה בלי התקנה ---
vbs = os.path.join(tempfile.mkdtemp(), "watchdog.vbs"); open(vbs, "w").write("' test\r\n")
sh(["schtasks", "/create", "/tn", "iCademiaWatchdog", "/tr", 'wscript.exe //B //Nologo "' + vbs + '"', "/sc", "minute", "/mo", "2", "/f"])
x = task("iCademiaWatchdog"); ck("השומר הישן לא רץ על סוללה", x.returncode == 0 and BAT_OK not in x.stdout, x.stdout)
tn = core.ensure_watchdog(vbs); x = task(tn or "none")
ck("השומר המתוקן רץ גם על סוללה", tn and BAT_OK in x.stdout and "PT2M" in x.stdout, (tn, x.stdout))
ck("בהפעלה הבאה אין מה לתקן", core.ensure_watchdog(vbs) == tn)

# --- התקנה ---
r = sh(["cmd", "/c", os.path.join(PKG, "install_silent.bat")])
ck("ההתקנה הסתיימה בלי אזהרה", r.returncode == 0 and "WARNING" not in r.stdout, r.stdout[-400:])
x = task("iCademiaGuard"); ck("משימת ההגנה קיימת ורצה גם על סוללה", BAT_OK in x.stdout and "S-1-5-32-545" in x.stdout, x.stdout)
ck("יש עותק מוגן", os.path.exists(os.path.join(GUARD, "StudentAgent.exe")))
ck("הסוכן פועל", wait(running)); time.sleep(8)
ck("אין שומר כפול", task("iCademiaWatchdog").returncode != 0)

# --- מה שתלמיד יכול לנסות ---
kill(); guard(); ck("נסגר – חוזר", wait(running))
kill(); time.sleep(2); shutil.rmtree(DIR, ignore_errors=True); ck("(התיקייה נמחקה)", not os.path.exists(EXE), os.listdir(DIR) if os.path.isdir(DIR) else "")
guard(); ck("התיקייה נמחקה – חוזר", wait(running))
kill(); time.sleep(2); open(EXE, "w").write("x"); guard(); ck("הקובץ הושחת – חוזר", wait(running))
kill(); time.sleep(2); os.remove(EXE); ck("חוזר לבד לפי השעון, בלי שהפעלנו", wait(running, 150))

# --- משתמש רגיל, בלי הרשאת מנהל ---
pw = "Pu1!" + os.urandom(4).hex(); r = sh(["net", "user", "pupil", pw, "/add"], 30); ck("(נוצר משתמש רגיל)", r.returncode == 0, r.stdout); out = os.path.join(os.environ["PUBLIC"], "pupil.txt")
bat = os.path.join(os.environ["PUBLIC"], "pupil.bat")
open(bat, "w").write(f'whoami /groups > "{out}"\nwhoami >> "{out}"\nschtasks /delete /tn iCademiaGuard /f >> "{out}" 2>&1 < nul\nschtasks /change /tn iCademiaGuard /disable >> "{out}" 2>&1 < nul\n'
                     f'del /f /q "{GUARD}\\*.*" >> "{out}" 2>&1\necho x> "{GUARD}\\guard.vbs"\necho done >> "{out}"\n')
# משימה שרצה בתור התלמיד. הקבוצה נותנת רק את הזכות להריץ משימה כזאת, לא הרשאת מנהל
sh(["net", "localgroup", "Performance Log Users", "pupil", "/add"], 30)
r = sh(["schtasks", "/create", "/tn", "pupil_try", "/tr", bat, "/sc", "once", "/st", "00:00", "/ru", "pupil", "/rp", pw, "/f"], 30); r2 = sh(["schtasks", "/run", "/tn", "pupil_try"], 30); r.stdout += r2.stdout
done = lambda: os.path.exists(out) and "done" in open(out, encoding="utf-8", errors="ignore").read()
wait(done, 40)
txt = open(out, encoding="utf-8", errors="ignore").read() if os.path.exists(out) else ""
ck("(הניסיון של התלמיד באמת רץ)", "\\pupil" in txt and "done" in txt and "S-1-5-32-544" not in txt, (txt, r.stdout)); print(txt)
x = task("iCademiaGuard"); ck("תלמיד לא יכול למחוק או לכבות את המשימה", x.returncode == 0 and "<Enabled>false" not in x.stdout, x.stdout)
ck("תלמיד לא יכול לפגוע בעותק המוגן", os.path.exists(os.path.join(GUARD, "StudentAgent.exe")) and "Win32_Process" in open(os.path.join(GUARD, "guard.vbs")).read())
sh("schtasks /delete /tn pupil_try /f"); sh("net user pupil /delete")

# --- התקנה חוזרת והסרה ---
r = sh(["cmd", "/c", os.path.join(PKG, "install_silent.bat")]); ck("התקנה חוזרת מעל קיימת", r.returncode == 0 and "WARNING" not in r.stdout and running(), r.stdout[-400:])
un = os.path.join(PKG, "uninstall.bat")
r = sh(["cmd", "/c", un, "1234"]); ck("קוד שגוי לא מסיר", "Wrong code" in r.stdout and running() and task("iCademiaGuard").returncode == 0, (r.returncode, r.stdout, running(), task("iCademiaGuard").returncode))
r = sh(["cmd", "/c", un, "0000"]); time.sleep(3)
ck("הקוד הנכון מסיר הכול", r.returncode == 0 and not running() and not os.path.exists(EXE) and not os.path.exists(GUARD) and task("iCademiaGuard").returncode != 0, r.stdout)
x = sh(["schtasks", "/query", "/fo", "csv"]).stdout; ck("לא נשארה משימה שתחזיר אותו", "TaskName" in x and "iCademia" not in x, x[:300])
print("FAILED" if fails else "ALL OK", fails, flush=True); sys.exit(1 if fails else 0)
