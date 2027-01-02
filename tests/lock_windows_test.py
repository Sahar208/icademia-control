# -*- coding: utf-8 -*-
"""בדיקת נעילת המסך על Windows אמיתי: הסוכן רץ כתהליך נפרד, נהרג באמצע נעילה (כמו בהפעלה מחדש) ועולה שוב.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: נועל את המסך וסוגר חלונות."""
import ctypes, json, os, re, shutil, socket, subprocess, sys, tempfile, time, winreg
from ctypes import wintypes as wt
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, ".."); sys.path.insert(0, os.path.join(ROOT, "src"))
import icad_exam as X
import icad_core as core
import threading
U = ctypes.windll.user32
PUB = tempfile.mkdtemp(); DATA = os.path.join(PUB, "iCademiaAgent"); STATE = os.path.join(DATA, "lock_state.json")
env = dict(os.environ, PUBLIC=PUB)
fails = []; COMP = socket.gethostname(); agent = [None]; n = [0]

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:500]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)
def wait(fn, t=20):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(.2)
    return None
def windows():
    out = []
    def cb(h, l):
        if U.IsWindowVisible(wt.HWND(h)):
            pid = wt.DWORD(); U.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
            t = ctypes.create_unicode_buffer(200); U.GetWindowTextW(wt.HWND(h), t, 200)
            r = wt.RECT(); U.GetWindowRect(wt.HWND(h), ctypes.byref(r))
            out.append((h, pid.value, t.value, r.right - r.left, r.bottom - r.top))
        return True
    U.EnumWindows(X.WNDENUMPROC(cb), 0); return out
def locked(): return any(p == agent[0].pid and w >= U.GetSystemMetrics(0) and h >= U.GetSystemMetrics(1) for _, p, _, w, h in windows())
def start():
    agent[0] = subprocess.Popen([sys.executable, os.path.join(ROOT, "src", "student_agent.py")], env=env)
def kill(): agent[0].kill(); agent[0].wait(); time.sleep(1)
def teacher(cmd, deliver=True):
    n[0] += 1; book.note({"command": cmd, "targets": [COMP]})
    if not deliver: return                    # המחשב כבוי: המורה לחצה, הפקודה לא הגיעה
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(json.dumps({"command": cmd, "cmd_id": f"L{n[0]}-{time.time()}", "ts": time.time()}).encode(), ("127.0.0.1", 44556)); s.close()
def policies(): return {name: X._reg_get(p, name) for p, name, _ in X.POLICIES}
WANT = {name: v for _, name, v in X.POLICIES}
def dialog(method, title):
    """האם החלון של Windows באמת נפתח? (Shell.Application, אותו קוד כמו Win+R ו-Alt+F4)"""
    before = {w[0] for w in windows()}
    p = subprocess.Popen(["powershell", "-NoProfile", "-Command", f"(New-Object -ComObject Shell.Application).{method}(); Start-Sleep 4"])
    new = wait(lambda: [w for w in windows() if w[0] not in before and re.search(title, w[2])], 12)
    print("dialog", method, new, [w[2] for w in windows() if w[0] not in before], flush=True)
    for w in windows():
        if w[0] not in before and w[2]: U.PostMessageW(wt.HWND(w[0]), 0x0010, 0, 0)
    try: p.wait(15)
    except Exception: p.kill()
    time.sleep(1)
    return bool(new)

U.WindowFromPoint.argtypes = [wt.POINT]; U.WindowFromPoint.restype = wt.HWND
book = core.LockBook()                       # המורה: אותו קוד כמו ב-teacher_app, על הפורט שלה
online = [True]; tel = [{}]
def teacher_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", 44555))
    while True:
        try:
            data, addr = s.recvfrom(65500); t = json.loads(data)
            if not online[0] or t.get("type") != "telemetry": continue
            tel[0] = t; book.seen(t["computer"], t); st = book.state(t["computer"])
            s.sendto(json.dumps({"tnow": time.time(), "teacher_ip": "127.0.0.1", **({"lock_state": st} if st else {})}).encode(), addr)
        except Exception as e: print("teacher", e, flush=True)
threading.Thread(target=teacher_server, daemon=True).start()
W, H = U.GetSystemMetrics(0), U.GetSystemMetrics(1)
def owner(x, y):
    pid = wt.DWORD(); U.GetWindowThreadProcessId(U.WindowFromPoint(wt.POINT(x, y)), ctypes.byref(pid)); return pid.value
def covered(): return all(owner(x, y) == agent[0].pid for x, y in ((W // 2, H // 2), (20, H - 10), (W // 2, H - 10), (W - 30, H - 10)))
def taskbar(): return bool(U.IsWindowVisible(U.FindWindowW("Shell_TrayWnd", None)))
def keys(*vks):
    """מקשים מוזרקים עוברים את חסימת המקשים, כמו החלקת אצבעות במשטח המגע."""
    ext = lambda k: 1 if k in (0x5B, 0x25, 0x27) else 0
    for k in vks: U.keybd_event(k, 0, ext(k), 0); time.sleep(.03)
    for k in reversed(vks): U.keybd_event(k, 0, ext(k) | 2, 0); time.sleep(.03)
def route(name, *vks):
    """פותח דרך עקיפה ודוגם 3 שניות: כמה זמן המסך לא היה מכוסה, והאם סרגל המשימות נראה."""
    end = time.time() + 3; open_ms = longest = 0; bar = False; t0 = None
    keys(*vks)
    while time.time() < end:
        bar = bar or taskbar()
        if covered(): t0 = None
        else:
            t0 = t0 or time.time(); longest = max(longest, time.time() - t0)
        time.sleep(.02)
    print("route", name, "longest open", round(longest, 2), "taskbar seen", bar, flush=True)
    ck(f"locked: {name} closes at once", covered() and longest < 1 and not bar, (longest, bar))

print(subprocess.run(["powershell", "-NoProfile", "-Command", r"(Get-Acl HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies).Access | ft IdentityReference,RegistryRights,AccessControlType -auto | Out-String -w 150"], capture_output=True, text=True).stdout, flush=True)
try:
    X._reg_set(X._EXP, "NoLogoff", 0)                     # ערך שהיה לפני כן – צריך לחזור בדיוק אליו
    orig = policies()
    ck("before: the Run window opens", dialog("FileRun", "^Run$"))
    ck("before: the shut down window opens", dialog("ShutdownWindows", "Shut Down"))
    start(); time.sleep(8)
    ck("starts unlocked", agent[0].poll() is None and not locked() and policies() == orig and taskbar(), policies())
    teacher("LOCK")
    ck("locked", wait(locked)); time.sleep(2)
    ck("restrictions are on", policies() == WANT, policies())
    ck("locked: the Run window does not open", not dialog("FileRun", "^Run$"))
    ck("locked: the shut down window does not open", not dialog("ShutdownWindows", "Shut Down"))
    ck("locked: the taskbar is hidden", not taskbar())
    route("task view", 0x5B, 0x09); route("start menu", 0x5B); route("Win+X menu", 0x5B, 0x58)
    route("new desktop", 0x5B, 0x11, 0x44); route("previous desktop", 0x5B, 0x11, 0x25); route("window switch", 0x12, 0x09)
    kill()
    ck("after a cut: restrictions wait in Windows", policies() == WANT, policies())
    start(); ck("after a restart: locked again", wait(locked)); time.sleep(11)
    ck("still locked", locked())
    teacher("UNLOCK")
    ck("teacher unlocks", wait(lambda: not locked())); time.sleep(2)
    ck("restrictions are off, original values back", policies() == orig, policies())
    ck("unlocked: the taskbar is back", taskbar())
    ck("unlocked: the Run window opens again", dialog("FileRun", "^Run$"))
    ck("unlocked: the shut down window opens again", dialog("ShutdownWindows", "Shut Down"))
    kill(); start(); time.sleep(8)
    ck("restart after unlock stays open", not locked())
    # המורה קובעת, גם אם משהו השתנה בזמן שהמחשב היה כבוי
    teacher("LOCK"); wait(locked); time.sleep(4); kill(); teacher("UNLOCK", deliver=False); start()
    ck("released while restarting: opens when it reconnects", wait(lambda: tel[0].get("is_locked") is False and not locked(), 15)); time.sleep(4); ck("and stays open", not locked())
    kill(); time.sleep(3); teacher("LOCK", deliver=False); start()
    ck("locked while off: locks when it connects", wait(locked, 15)); kill()
    d = json.load(open(STATE)); d["seen"] -= 5 * 3600; d["school"] -= 5 * 3600; d["since"] -= 5 * 3600; json.dump(d, open(STATE, "w")); start()
    ck("past the time limits, teacher still holds it locked: locks", wait(locked, 15))
    book.want.clear(); ck("teacher app reopened: learns the lock from the student", wait(lambda: (book.state(COMP) or {}).get("on"), 15), book.want)
    teacher("UNLOCK"); wait(lambda: not locked()); time.sleep(3); online[0] = False
    teacher("LOCK"); wait(locked); time.sleep(2); kill()
    d = json.load(open(STATE)); d["seen"] -= 61 * 60; d["school"] -= 61 * 60; json.dump(d, open(STATE, "w"))
    start(); time.sleep(8)
    ck("no teacher around: computer that was off for long starts open, without restrictions", not locked() and policies() == orig and taskbar(), policies())
    teacher("LOCK"); wait(locked); time.sleep(2); kill(); shutil.rmtree(DATA)
    start(); time.sleep(8)
    ck("reinstall during a lock clears the restrictions", not locked() and policies() == orig and taskbar(), policies())
    teacher("LOCK"); wait(locked); time.sleep(2); kill()
    enc = re.search(r"-EncodedCommand (\S+)", open(os.path.join(ROOT, "installers", "uninstall.bat"), encoding="utf-8").read()).group(1)
    subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", enc])
    ck("uninstall during a lock clears the restrictions", policies() == orig and wait(taskbar, 30), policies())
finally:
    if agent[0]: agent[0].kill()
print("FAILED:" if fails else "ALL PASSED", fails, flush=True)
sys.exit(1 if fails else 0)
