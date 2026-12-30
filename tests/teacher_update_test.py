# -*- coding: utf-8 -*-
"""עדכון תוכנת המורה: התקנה בסגירה, ההודעה למורה, והפקודה "עדכן מורים עכשיו" מהאדמין.
על Windows נבדקת גם החלפת קובץ אמיתי שרץ. רץ ב-exam-test.yml; שום דבר לא מותקן במחשב."""
import json, os, shutil, subprocess, sys, tempfile, time, traceback
import tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
OUT = os.path.join(HERE, "..", "shots"); os.makedirs(OUT, exist_ok=True)
tmp = tempfile.mkdtemp()
for k in ("LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
fails = []
def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:600]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)
read = lambda p: open(p, "rb").read()

import icad_core as core
if sys.platform == "win32":
    # התוכנה רצה ונסגרת אחרי כמה שניות: הקובץ מוחלף רק אז, היא לא נסגרת בכוח ולא נפתחת שוב
    sys32 = os.path.join(os.environ["SystemRoot"], "System32")
    d = os.path.join(tmp, "תיקייה עם רווח"); os.makedirs(d)
    target, new = os.path.join(d, "IcadCloseTest.exe"), os.path.join(d, "teacher_99.0.exe")
    shutil.copy(os.path.join(sys32, "PING.EXE"), target); shutil.copy(os.path.join(sys32, "where.exe"), new)
    old, want = read(target), read(new)
    p = subprocess.Popen([target, "-n", "11", "127.0.0.1"], stdout=subprocess.DEVNULL); t0 = time.time()
    core.apply_update_and_exit(new, target, exit_fn=lambda: None, relaunch=False)
    time.sleep(5); ck("still running: not replaced and not killed", p.poll() is None and read(target) == old)
    ck("the program ended by itself", p.wait(30) == 0 and time.time() - t0 > 8, (p.returncode, time.time() - t0))
    for _ in range(20):
        time.sleep(1)
        if read(target) == want and not os.path.exists(target + ".new"): break
    ck("replaced after it closed", read(target) == want)
    ck("no leftovers, the download is kept", sorted(os.listdir(d)) == ["IcadCloseTest.exe", "teacher_99.0.exe"], os.listdir(d))
    time.sleep(4); ck("not opened again", "IcadCloseTest" not in subprocess.run(["tasklist"], capture_output=True, text=True, errors="ignore").stdout)

src = open(os.path.join(SRC, "teacher_app.py"), encoding="utf-8").read().rstrip()
assert src.endswith("app.mainloop()")
G = {"__name__": "teacher", "__file__": os.path.join(SRC, "teacher_app.py")}
exec(compile(src[:-len("app.mainloop()")], "teacher_app.py", "exec"), G)
app, applied = G["app"], []
def pump(t=.5): app.after(int(t * 1000), app.quit); app.mainloop()      # לולאה אמיתית: הפקודה מהאדמין מגיעה מתהליכון אחר
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
def shown(text): return any(text in str(w.cget("text")) for w in walk(app) if isinstance(w, (tk.Label, tk.Button)) and w.winfo_viewable())
def press(text): next(b for b in walk(app) if isinstance(b, tk.Button) and b.winfo_viewable() and text in b.cget("text")).invoke(); pump(.3)
def shot(name):
    pump(.4)
    try:
        from PIL import ImageGrab
        im = ImageGrab.grab().convert("RGB"); im.save(os.path.join(OUT, name + ".png"))
        if os.environ.get("SHOTS_IN_LOG"):
            import base64, io
            b = io.BytesIO(); im.save(b, "JPEG", quality=60); print("SHOT", name, base64.b64encode(b.getvalue()).decode(), flush=True)
    except Exception as e: print("shot", e)

BANNER, WINDOW = "יש עדכון לתוכנה", "התוכנה מתעדכנת"
try:
    G["is_school_licensed"] = lambda *a, **k: True
    G["licensed_set"] = lambda *a, **k: set(G["active_students"])
    G["lic_usage"] = lambda *a, **k: (1, {"seats": 40, "expires": "2027-06-30", "valid": True, "reason": ""})
    G["broadcast_cmd"] = lambda p, **k: True
    G["SCHOOL_NAME"], G["SCHOOL_SYMBOL"] = "בית ספר לדוגמה", "123456"
    G["load_school_classes"] = lambda *a, **k: None
    G["classes_list"][:] = ["ח1"]
    G["T_TARGET_EXE"] = os.path.join(tmp, "TeacherApp.exe")
    checks = []; G["check_updates"] = lambda *a, **k: checks.append(k)
    core.apply_update_and_exit = lambda new, target, exit_fn=None, relaunch=True: applied.append((os.path.basename(new), relaunch))
    student = G["active_students"]["PC-01"] = dict(version="29", classes=["ח1"], net_type="קווי", lan_ip="10.0.0.11", student_name="תלמיד 1",
        help_requested=False, last_seen=time.time() + 9999, battery=100, is_locked=False, exam_mode=False, active_window="")
    for w in app.winfo_children(): w.destroy()
    app.state("normal"); app.geometry("1000x700+0+0"); app.deiconify(); app.lift(); G["build_dashboard"](); pump(1.5)
    ck("no update: no message", not shown(BANNER))

    G["upd_state"]["staged_teacher"] = "99.0"; pump(1.2)
    ck("update ready: the teacher sees the message", shown(BANNER)); shot("update_banner")
    press("אחר כך"); pump(1.2); ck("'later' hides it", not shown(BANNER))
    G["upd_state"]["staged_teacher"] = "99.1"; pump(1.2); ck("a newer version shows it again", shown(BANNER))

    open(G["UPD"].path_for({"version": "99.1"}, "teacher"), "w").close()
    n = [0]
    def admin(values=None, **k):
        n[0] += 1
        G["handle_admin_cmd"](dict({"command": "ADMIN_CMD", "id": f"u{n[0]}", "ts": core.cloud_time(), "ttl": 1800, "school_symbol": "123456", "role": "teachers",
            "action": "UPDATE", "scope": {"level": "computer", "values": values} if values else {"level": "school"}}, **k)); pump(.8)
    clock = [time.mktime(time.localtime()[:3] + (10, 0, 0, 0, 0, -1))]                    # השעה בבדיקה: 10:00
    G["core"].cloud_time = core.cloud_time = lambda: clock[0]
    day = lambda h, m=0: time.mktime(time.localtime(clock[0])[:3] + (h, m, 0, 0, 0, -1))
    S, due = G["upd_state"], G["update_due"]
    def tick():                                                                          # כמו update_loop, פעם ב-20 שניות
        if due(): G["show_update_countdown"]()
        pump(.5)
    G["UPDATE_COUNTDOWN"] = 60; S["staged_teacher"] = "99.1"
    tick(); ck("morning: nothing happens by itself", not shown(WINDOW))
    admin(["OTHER-PC"]); admin(school_symbol="999"); tick(); ck("another computer or school: nothing", not shown(WINDOW) and not checks)
    S["later"] = "99.1"
    admin(); tick(); ck("admin 'now': checks and warns first", shown(WINDOW) and checks == [{"fresh": True}] and not applied, (checks, applied)); shot("update_countdown")
    press("לא עכשיו"); tick(); pump(1); ck("postponed to the end of the day, the message stays", not shown(WINDOW) and not applied and shown(BANNER) and S["at"] == ("99.1", day(16)), S["at"])
    for key in ("is_locked", "exam_mode"):
        student[key] = True; admin(); tick(); ck(f"{key}: waits", not shown(WINDOW) and shown(BANNER) and due())
        student[key] = False; tick(); ck(f"{key} ended: now it warns", shown(WINDOW)); press("לא עכשיו")
    G["teacher_broadcasting"] = True; admin(); tick(); ck("broadcasting: waits", not shown(WINDOW)); G["teacher_broadcasting"] = False
    admin(action="UPDATE_AT", at=day(14)); tick(); ck("admin 14:00: not at 10:00", not shown(WINDOW))
    clock[0] = day(14, 1); ck("admin 14:00: due at 14:01", due())
    S["staged_teacher"] = "99.2"; ck("a version that came later does not use that hour", not due()); S["staged_teacher"] = "99.1"
    admin(action="UPDATE_AT", at=day(18)); clock[0] = day(17); ck("admin 18:00: not at 17:00", not due()); clock[0] = day(18, 1); ck("due at 18:01", due())
    clock[0] += 14 * 3600; ck("next morning: not due", not due())
    S["at"] = None; clock[0] = day(15, 59); ck("no request: not at 15:59", not due())
    clock[0] = day(16, 1); tick(); ck("no request: warns after 16:00", shown(WINDOW))
    press("לא עכשיו"); ck("postponed in the evening: an hour", not due() and S["at"][1] == clock[0] + 3600, S["at"])
    G["UPDATE_COUNTDOWN"] = 2; S["at"] = None
    tick(); student["is_locked"] = True; pump(3); ck("a lock during the countdown stops it", not shown(WINDOW) and not applied); student["is_locked"] = False
    ck("and it comes back later", due())
    G["CURRENT_CLASS"][0] = "ח2"
    tick(); pump(3); ck("no answer: installs and opens again", applied == [("teacher_99.1.exe", True)], applied)
    ck("saves where the teacher was", json.load(open(G["RESUME_FILE"], encoding="utf-8")).get("cls") == "ח2")
    G["UPD"].may_apply = lambda *a: False; tick(); pump(3); ck("three failed tries: no more warnings", len(applied) == 1 and not due() and not shown(WINDOW), applied)

    applied.clear(); real = app.destroy; closed = []; app.destroy = lambda: closed.append(1)
    G["on_app_close"](); ck("closing installs, without opening again", applied == [("teacher_99.1.exe", False)], applied)
    os.remove(G["UPD"].path_for({"version": "99.1"}, "teacher")); applied.clear(); closed.clear()
    G["on_app_close"](); ck("closing with no update just closes", not applied and closed == [1], applied)
    ck("the X button is connected", "on_app_close" in str(app.protocol("WM_DELETE_WINDOW")), app.protocol("WM_DELETE_WINDOW"))
    app.destroy = real

    # פתיחה מחדש אחרי העדכון: נכנסת לבד, פעם אחת בלבד, לאותה כיתה
    def boot(resume, teacher="ישראלה ישראלי"):
        json.dump({"name": "בית ספר לדוגמה", "symbol": "123456", "teacher": teacher}, open(os.path.join(G["TDATA_DIR"], "last_school.json"), "w", encoding="utf-8"), ensure_ascii=False)
        if resume is not None: json.dump(resume, open(G["RESUME_FILE"], "w", encoding="utf-8"), ensure_ascii=False)
        code = """import sys, runpy, threading, json, os
sys.path.insert(0, sys.argv[1])
src = open(os.path.join(sys.argv[1], "teacher_app.py"), encoding="utf-8").read().rstrip()[:-len("app.mainloop()")]
G = {"__name__": "teacher", "__file__": os.path.join(sys.argv[1], "teacher_app.py")}
exec(compile(src, "teacher_app.py", "exec"), G)
G["save_classes"] = lambda *a, **k: None
G["classes_list"][:] = ["ח1", "ח2"]
G["app"].after(2500, G["app"].quit); G["app"].mainloop()
print("IN" if not G["login_f"].winfo_exists() else "LOGIN", G["CURRENT_CLASS"][0].encode("unicode_escape").decode(), os.path.exists(G["RESUME_FILE"]), flush=True)
os._exit(0)"""
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, SRC], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40)
        return (r.stdout.strip().splitlines() or [r.stderr[-400:]])[-1]
    het2 = "ח2".encode("unicode_escape").decode()
    now = time.time()
    for name, resume, want in (("after an update: straight to the same class", {"ts": now, "cls": "ח2"}, f"IN {het2} False"),
                               ("a normal start asks to log in", None, "LOGIN  False"), ("an old file does not log in", {"ts": now - 3600, "cls": "ח2"}, "LOGIN  False")):
        if resume and resume["ts"] == now: resume["ts"] = time.time()
        got = boot(resume); ck(name, got == want, got)
except Exception:
    traceback.print_exc(); ck("no exception", False, traceback.format_exc()[-500:]); shot("error")
print("failed:", fails)
sys.stdout.flush(); os._exit(1 if fails else 0)
