# -*- coding: utf-8 -*-
"""בדיקת נעילת המסך על Windows אמיתי: הסוכן רץ כתהליך נפרד, נהרג באמצע נעילה (כמו בהפעלה מחדש) ועולה שוב.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: נועל את המסך וסוגר חלונות."""
import ctypes, json, os, re, shutil, socket, subprocess, sys, tempfile, time, winreg
from ctypes import wintypes as wt
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, ".."); sys.path.insert(0, os.path.join(ROOT, "src"))
import icad_exam as X
U = ctypes.windll.user32
PUB = tempfile.mkdtemp(); DATA = os.path.join(PUB, "iCademiaAgent"); STATE = os.path.join(DATA, "lock_state.json")
env = dict(os.environ, PUBLIC=PUB)
fails = []; agent = [None]; n = [0]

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
def teacher(cmd):
    n[0] += 1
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

print(subprocess.run(["powershell", "-NoProfile", "-Command", r"(Get-Acl HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies).Access | ft IdentityReference,RegistryRights,AccessControlType -auto | Out-String -w 150"], capture_output=True, text=True).stdout, flush=True)
try:
    X._reg_set(X._EXP, "NoLogoff", 0)                     # ערך שהיה לפני כן – צריך לחזור בדיוק אליו
    orig = policies()
    ck("before: the Run window opens", dialog("FileRun", "^Run$"))
    ck("before: the shut down window opens", dialog("ShutdownWindows", "Shut Down"))
    start(); time.sleep(8)
    ck("starts unlocked", agent[0].poll() is None and not locked() and policies() == orig, policies())
    teacher("LOCK")
    ck("locked", wait(locked)); time.sleep(2)
    ck("restrictions are on", policies() == WANT, policies())
    ck("locked: the Run window does not open", not dialog("FileRun", "^Run$"))
    ck("locked: the shut down window does not open", not dialog("ShutdownWindows", "Shut Down"))
    kill()
    ck("after a cut: restrictions wait in Windows", policies() == WANT, policies())
    start(); ck("after a restart: locked again", wait(locked)); time.sleep(11)
    ck("still locked", locked())
    teacher("UNLOCK")
    ck("teacher unlocks", wait(lambda: not locked())); time.sleep(2)
    ck("restrictions are off, original values back", policies() == orig, policies())
    ck("unlocked: the Run window opens again", dialog("FileRun", "^Run$"))
    ck("unlocked: the shut down window opens again", dialog("ShutdownWindows", "Shut Down"))
    kill(); start(); time.sleep(8)
    ck("restart after unlock stays open", not locked())
    teacher("LOCK"); wait(locked); time.sleep(2); kill()
    d = json.load(open(STATE)); d["seen"] -= 31 * 60; json.dump(d, open(STATE, "w"))
    start(); time.sleep(8)
    ck("computer that was off for long starts open, without restrictions", not locked() and policies() == orig, policies())
    teacher("LOCK"); wait(locked); time.sleep(2); kill(); shutil.rmtree(DATA)
    start(); time.sleep(8)
    ck("reinstall during a lock clears the restrictions", not locked() and policies() == orig, policies())
    teacher("LOCK"); wait(locked); time.sleep(2); kill()
    enc = re.search(r"-EncodedCommand (\S+)", open(os.path.join(ROOT, "installers", "uninstall.bat"), encoding="utf-8").read()).group(1)
    subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", enc])
    ck("uninstall during a lock clears the restrictions", policies() == orig, policies())
finally:
    if agent[0]: agent[0].kill()
print("FAILED:" if fails else "ALL PASSED", fails, flush=True)
sys.exit(1 if fails else 0)
