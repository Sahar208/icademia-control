# -*- coding: utf-8 -*-
"""ההגנה מפני הסרה על Windows אמיתי: StudentAgent.exe בנוי, מותקן עם install_silent.bat ומוסר עם uninstall.bat.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: מתקין ומסיר את הסוכן ויוצר משתמש.
שימוש: protect_windows_test.py <תיקייה עם StudentAgent.exe, install_silent.bat ו-uninstall.bat>"""
import os, re, shutil, subprocess, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_core as core
PKG = os.path.abspath(sys.argv[1]); DIR = os.path.join(os.environ["PUBLIC"], "iCademiaAgent"); EXE = os.path.join(DIR, "StudentAgent.exe")
GUARD = os.path.join(os.environ["ProgramFiles"], "iCademiaGuard"); LOCAL = os.path.join(os.environ["LOCALAPPDATA"], "iCademiaGuard"); BAT_OK = "<DisallowStartIfOnBatteries>false"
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
def hurt(fn):
    """סוגר ופוגע בקובץ. השעון של השומר יכול להפעיל את הסוכן בדיוק באמצע והקובץ נתפס, ואז מנסים שוב."""
    for i in range(6):
        kill(); time.sleep(1)
        try: fn(); return
        except OSError as e: print("retry", e, flush=True)
    raise SystemExit("could not damage the file")
def task(tn): return sh(["schtasks", "/query", "/tn", tn, "/xml"])
def guard(): return sh(["schtasks", "/run", "/tn", "iCademiaGuard"])

# --- מחשב שהותקן בעבר: השומר הישן לא רץ על סוללה, והסוכן מתקן את זה בלי התקנה ---
vbs = os.path.join(tempfile.mkdtemp(), "watchdog.vbs"); open(vbs, "w").write("' test\r\n")
sh(["schtasks", "/create", "/tn", "iCademiaWatchdog", "/tr", 'wscript.exe //B //Nologo "' + vbs + '"', "/sc", "minute", "/mo", "2", "/f"])
x = task("iCademiaWatchdog"); ck("השומר הישן לא רץ על סוללה", x.returncode == 0 and BAT_OK not in x.stdout, x.stdout)
exe0 = os.path.join(PKG, "StudentAgent.exe")
ck("העדכון יוצר שומר בלי הרשאת מנהל", core.ensure_guard(exe0, admin=False) == "user"); x = task("iCademiaWatchdog")
ck("והוא רץ גם על סוללה", BAT_OK in x.stdout and "PT2M" in x.stdout and "guard.vbs" in x.stdout, x.stdout)
sh(["schtasks", "/run", "/tn", "iCademiaWatchdog"]); ck("מחשב מעודכן: התיקייה נמחקה – חוזר", wait(lambda: running() and os.path.exists(EXE)))
ck("עדכון עם הרשאת מנהל: ההגנה המלאה נוצרת לבד", wait(lambda: os.path.exists(os.path.join(GUARD, "guard.vbs"))) and task("iCademiaGuard").returncode == 0)
kill()

# --- התקנה ---
r = sh(["cmd", "/c", os.path.join(PKG, "install_silent.bat")])
ck("ההתקנה הסתיימה בלי אזהרה", r.returncode == 0 and "WARNING" not in r.stdout, r.stdout[-400:])
x = wait(lambda: task("iCademiaGuard").returncode == 0) and task("iCademiaGuard") or task("iCademiaGuard"); ck("משימת ההגנה קיימת ורצה גם על סוללה", BAT_OK in x.stdout and "S-1-5-32-545" in x.stdout, x.stdout)
ck("יש עותק מוגן", wait(lambda: task("iCademiaGuard").returncode == 0) and os.path.exists(os.path.join(GUARD, "StudentAgent.exe")))
ck("הסוכן פועל", wait(running)); time.sleep(8)
ck("אין שומר כפול", task("iCademiaWatchdog").returncode != 0)

# --- מה שתלמיד יכול לנסות ---
open(os.path.join(DIR, "student_name.txt"), "w", encoding="utf-8").write("נועה"); guard()
ck("השם נשמר בצד", wait(lambda: os.path.exists(os.path.join(LOCAL, "student_name.txt"))))
kill(); guard(); ck("נסגר – חוזר", wait(running))
hurt(lambda: shutil.rmtree(DIR)); ck("(התיקייה נמחקה)", not os.path.exists(EXE), os.listdir(DIR) if os.path.isdir(DIR) else "")
guard(); ck("התיקייה נמחקה – חוזר", wait(running)); nm = os.path.join(DIR, "student_name.txt"); ck("עם השם של התלמיד", os.path.exists(nm) and open(nm, encoding="utf-8").read() == "נועה")
hurt(lambda: open(EXE, "w").write("x")); guard(); ck("הקובץ הושחת – חוזר", wait(running))
hurt(lambda: os.remove(EXE)); ck("חוזר לבד לפי השעון, בלי שהפעלנו", wait(running, 150))

# --- משתמש רגיל, בלי הרשאת מנהל ---
pw = "Pu1!" + os.urandom(4).hex(); r = sh(["net", "user", "pupil", pw, "/add"], 30); ck("(נוצר משתמש רגיל)", r.returncode == 0, r.stdout); out = os.path.join(os.environ["PUBLIC"], "pupil.txt")
bat = os.path.join(os.environ["PUBLIC"], "pupil.bat"); PUP = os.path.join(os.environ["PUBLIC"], "pupil_guard.py")
# במחשב שיש בו הגנה מלאה התלמיד לא צריך שומר משלו; בלעדיה השומר נוצר בלי הרשאת מנהל, גם כשהשם הראשי שייך למנהל
shutil.copy(os.path.join(os.path.dirname(core.__file__), "icad_core.py"), os.environ["PUBLIC"]); shutil.copy(EXE, os.path.join(os.environ["PUBLIC"], "pupil_copy.exe"))
time.sleep(10)      # הסוכן שעלה עכשיו מוחק את השם הישן ברקע
sh(["schtasks", "/create", "/tn", "iCademiaWatchdog", "/tr", "wscript.exe //B old.vbs", "/sc", "minute", "/mo", "2", "/f"])
open(PUP, "w").write("import os, sys\nsys.path.insert(0, os.environ['PUBLIC'])\nimport icad_core as c\ne = os.path.join(os.environ['PUBLIC'], 'pupil_copy.exe')\nos.environ.setdefault('LOCALAPPDATA', os.environ['PUBLIC'])\n"
                     "print('GUARD1', c.ensure_guard(e), c.is_admin())\nos.environ['ProgramFiles'] = 'C:\\\\nowhere'\nprint('GUARD2', c.ensure_guard(e), os.environ.get('USERNAME'), os.environ['LOCALAPPDATA'])\n")
open(bat, "w").write(f'whoami /groups > "{out}"\nwhoami >> "{out}"\nschtasks /delete /tn iCademiaGuard /f >> "{out}" 2>&1 < nul\nschtasks /change /tn iCademiaGuard /disable >> "{out}" 2>&1 < nul\nschtasks /create /tn iCademiaGuard /tr calc.exe /sc minute /f >> "{out}" 2>&1 < nul\n'
                     f'"{sys.executable}" "{PUP}" >> "{out}" 2>&1\n'
                     f'del /f /q "{GUARD}\\*.*" >> "{out}" 2>&1\necho x> "{GUARD}\\guard.vbs"\necho done >> "{out}"\n')
# משימה שרצה בתור התלמיד. הקבוצה נותנת רק את הזכות להריץ משימה כזאת, לא הרשאת מנהל
sh(["net", "localgroup", "Performance Log Users", "pupil", "/add"], 30)
r = sh(["schtasks", "/create", "/tn", "pupil_try", "/tr", bat, "/sc", "once", "/st", "00:00", "/ru", "pupil", "/rp", pw, "/f"], 30); r2 = sh(["schtasks", "/run", "/tn", "pupil_try"], 30); r.stdout += r2.stdout
done = lambda: os.path.exists(out) and "done" in open(out, encoding="utf-8", errors="ignore").read()
wait(done, 40)
txt = open(out, encoding="utf-8", errors="ignore").read() if os.path.exists(out) else ""
ck("(הניסיון של התלמיד באמת רץ)", "\\pupil" in txt and "done" in txt and "S-1-5-32-544" not in txt, (txt, r.stdout)); print(txt)
x = task("iCademiaGuard"); ck("תלמיד לא יכול למחוק או לכבות את המשימה", x.returncode == 0 and "<Enabled>false" not in x.stdout and "guard.vbs" in x.stdout and "calc.exe" not in x.stdout, x.stdout)
ck("תלמיד לא יכול לפגוע בעותק המוגן", os.path.exists(os.path.join(GUARD, "StudentAgent.exe")) and "Win32_Process" in open(os.path.join(GUARD, "guard.vbs")).read())
sh("schtasks /delete /tn pupil_try /f")

ck("יש הגנה מלאה: אין צורך בעוד אחת", "GUARD1 full False" in txt, txt)
print(txt[txt.find("GUARD1"):], flush=True); mine = {}
for tn in re.findall(r'"\\(iCademiaWatchdog[^"]*)"', sh(["schtasks", "/query", "/fo", "csv"]).stdout): mine[tn] = " ".join(re.findall(r"<(?:Author|UserId|Arguments|Command|DisallowStartIfOnBatteries)>[^<]*", task(tn).stdout))
print("tasks", mine, flush=True); ck("תלמיד בלי הרשאת מנהל: השומר נוצר", "GUARD2 user" in txt and any("guard.vbs" in x and BAT_OK in x and "pupil" in x for x in mine.values()), mine)

# --- התקנה חוזרת והסרה ---
r = sh(["cmd", "/c", os.path.join(PKG, "install_silent.bat")]); ck("התקנה חוזרת מעל קיימת", r.returncode == 0 and "WARNING" not in r.stdout and running() and wait(lambda: task("iCademiaGuard").returncode == 0), r.stdout[-400:])
un = os.path.join(PKG, "uninstall.bat")
r = sh(["cmd", "/c", un, "1234"]); ck("קוד שגוי לא מסיר", "Wrong code" in r.stdout and running() and task("iCademiaGuard").returncode == 0, (r.returncode, r.stdout, running(), task("iCademiaGuard").returncode))
r = sh(["cmd", "/c", un, "0000"]); time.sleep(3)
ck("הקוד הנכון מסיר הכול", r.returncode == 0 and not running() and not os.path.exists(EXE) and not os.path.exists(GUARD) and not os.path.exists(LOCAL) and task("iCademiaGuard").returncode != 0, r.stdout)
x = sh(["schtasks", "/query", "/fo", "csv"]).stdout; ck("לא נשארה משימה שתחזיר אותו", "TaskName" in x and "iCademia" not in x, x[:300])
sh("net user pupil /delete")
print("FAILED" if fails else "ALL OK", fails, flush=True); sys.exit(1 if fails else 0)
