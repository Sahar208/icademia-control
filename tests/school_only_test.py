# -*- coding: utf-8 -*-
"""שליטה רק בבית הספר, ופקודת הפעלה מחדש שלא הולכת לאיבוד. סוכן התלמיד ותוכנת המורה האמיתיים, בלי רשת. ב-Windows נבדק גם ש-Windows מקבל את פקודת הכיבוי."""
import json, os, subprocess, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
import icad_net as N
fails = []
def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:400]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)

def load(name, loop):
    tmp = tempfile.mkdtemp()
    for k in ("PUBLIC", "LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
    src = open(os.path.join(SRC, name), encoding="utf-8").read().rstrip(); assert src.endswith(loop)
    G = {"__name__": "app", "__file__": os.path.join(SRC, name)}
    exec(compile(src[:-len(loop)], name, "exec"), G)
    return G

def rules():
    P = N.same_place
    ck("same school range", P("10.57.136.5", "", "10.57.132.254", ""))
    ck("another range, same internet exit", P("10.27.13.4", "a", "10.57.116.5", "a"))
    ck("home on 192.168.1 like the school", not P("192.168.1.7", "h", "192.168.1.5", "s"))
    ck("home, unknown exit", not P("192.168.1.7", "", "192.168.1.5", "") and not P("10.0.0.8", "", "10.0.0.5", "") and not P("10.100.102.4", "h", "10.100.102.9", ""))
    ck("phone hotspot, even with the same id", not P("172.20.10.4", "a", "10.57.1.1", "a"))
    s = N.SchoolNets(); own = {"10.57"}; w = lambda c, ip, m="", t="": s.where(c, ip, own, m, t)
    s.note("A", "10.57.136.5", True)
    ck("board: at school", w("A", "10.57.137.9") == "" and w("A", "10.27.13.4", "s", "s") == "" and w("A", "127.0.0.1") == "")
    ck("board: phone / moved / home", (w("A", "172.20.10.4"), w("A", "10.185.124.2"), w("B", "192.168.1.137"), w("B", "10.0.0.8")) == ("phone", "other", "home", "home"))
    for c in "CDE": s.note(c, "192.168.1.%d" % ord(c), False)
    ck("three homes on 192.168.1 are not a school", w("C", "192.168.1.67") == "home")
    s2 = N.SchoolNets()
    ck("school on 192.168: home with the same range is told apart by the exit", s2.where("Z", "192.168.1.9", {"192.168.1"}, "s", "h") == "home" and s2.where("Z", "192.168.1.9", {"192.168.1"}, "s", "s") == "")

def student():
    G = load("student_agent.py", "root.mainloop()"); q = G["cmd_queue"]; n = [0]
    G["detect_net_type"] = lambda: "Wi-Fi"; ran = []
    real_power, G["power_now"] = G["power_now"], ran.append
    def goto(ip, nid=""): G["get_my_lan_ip"] = lambda: ip; G["core"].note_net(nid); G["TEACHER_SEEN"][0] = 0.0; G["refresh_net_info"]()
    def send(cmd, ip=None, **k):
        while not q.empty(): q.get()
        n[0] += 1; p = dict({"command": cmd, "cmd_id": f"T{n[0]}-{time.time()}", "ts": time.time(), "teacher_ip": "10.57.132.254", "targets": [G["COMPUTER_NAME"]]}, **k)
        G["handle_incoming"](json.dumps(p), ip); out = []
        while not q.empty(): out.append(q.get()[0])
        return out
    for name, ip, nid in (("home", "192.168.1.137", "h"), ("home 10.0.0", "10.0.0.8", ""), ("phone", "172.20.10.4", "p"), ("android phone", "10.185.124.2", "p")):
        goto(ip, nid); ran.clear()
        got = [c for c in ("LOCK", "TEACHER_MSG", "ASK_NAME", "START_EXAM") if send(c, text="x", url="https://example.org", net="s")]
        send("RESTART", net="s"); send("OPEN_URL", net="s", url="https://example.org"); time.sleep(.1)
        ck(f"{name}: no command from the cloud works", not got and not ran and not G["last_url_opened"], (got, ran))
        ck(f"{name}: unlocking still works", "UNLOCK" in send("UNLOCK", net="s"))
    goto("10.57.139.3"); ck("school range: the cloud lane still controls", "LOCK" in send("LOCK"))
    goto("10.27.13.9", "s"); ck("other school range, same exit: controls", "LOCK" in send("LOCK", net="s"))
    goto("192.168.1.137", "h"); ck("a teacher on the local network always controls", "LOCK" in send("LOCK", ip="192.168.1.5"))
    send("RESTART", ip="192.168.1.5"); time.sleep(.2); ck("restart reaches Windows once", ran == ["/r"], ran)
    # נעילה מבית הספר: מה משחרר אותה ומה לא. השעה והנתב מדומים, כל השאר אמיתי
    real_clock, real_mac = G["core"].cloud_time, N.gateway_mac
    DAY, NIGHT = (time.mktime((2026, 12, 28, h, 0, 0, 0, 0, -1)) for h in (10, 21))
    def at(t, mac=""): G["core"].cloud_time = lambda: t; N.gateway_mac = lambda: mac
    def left(minutes, age=60):
        """מה קורה למחשב הנעול כשעברו כך וכך דקות מאז שהיה בבית הספר, וגם 2 הדקות של הבדיקה החוזרת."""
        while not q.empty(): q.get()
        G["lock_since"] = time.time() - age; G["school_seen"][0] = time.time() - minutes * 60; G["_away"][0] = None; G["release_if_left_school"]()
        if not q.empty(): return "now"
        G["_away"][0] = G["_away"][0] and time.monotonic() - 111; G["release_if_left_school"]()
        return "later" if not q.empty() else ""
    ROUTER, PHONE = "0c8063aabbcc", "7ae1c2aabbcc"
    goto("10.57.139.3"); at(DAY); G["show_lock"](); G["root"].update()
    for name, ip in (("no network", ""), ("phone hotspot", "172.20.10.4"), ("unknown network", "192.168.137.4")):
        goto(ip, "p" if ip else ""); ck(f"{name}: stays locked through a lesson, not for ever", (left(3), left(55), left(61)) == ("", "", "later"))
    goto("10.57.139.3"); ck("still at school: stays locked", left(500) == "" and G["overlay_lock"] is not None)
    goto(""); ck("a lock from another day ends at once", left(3, 86400) == "now")
    # לומדים את הרשת של הבית בערב, וילד חולה לא נשאר נעול בבוקר
    P = G["places"]; at(NIGHT, ROUTER); G["last_school"][0] = -1e9
    goto("172.20.10.4", "p"); left(0); goto("10.57.139.3", "s"); left(0); goto("192.168.1.7", "s"); P["schools"][:] = ["s"]; left(0); at(NIGHT, PHONE); goto("10.1.2.3", "p"); left(0)
    ck("a phone and the school are not learned as a home", P["homes"] == [], P)
    at(NIGHT, ROUTER); goto("192.168.1.137", "h"); left(0); ck("the home router is learned in the evening", P["homes"] == [ROUTER], P)
    at(DAY, ROUTER); ck("known home in the morning: released at once", left(3) == "now")
    at(DAY, "0c8063000000"); ck("another router with the same address range is not the home", left(3) == "")
    def reboot(off=60, days=0):
        """הסוכן נסגר ועולה מחדש. off = כמה שניות היה כבוי."""
        G["hide_lock"](); G["show_lock"](); st = json.load(open(G["LOCK_FILE"], encoding="utf-8")); st["seen"] -= off; st["since"] -= days * 86400
        G["overlay_lock"].destroy(); G["overlay_lock"] = None; json.dump(st, open(G["LOCK_FILE"], "w", encoding="utf-8")); G["resume_lock"]()
        return G["overlay_lock"] is not None
    goto("10.57.139.3"); G["hide_lock"](); G["show_lock"](); goto("")
    if time.localtime().tm_hour + time.localtime().tm_min / 60 > 0.1: ck("restart with no network: locked again", reboot() and reboot(40 * 60))
    ck("off for more than an hour, or a lock from yesterday: opens", not reboot(61 * 60) and not reboot(60, 1))
    goto("192.168.1.137", "h"); at(DAY, ROUTER); ck("restart at home: opens", not reboot())
    E = G["exam_guard"]; G["hide_lock"](); E.active = True; open(E.state_file, "w").write("{}")
    at(DAY); goto("172.20.10.4", "p"); ck("exam: a phone does not end it, only 3 hours away", (left(100), left(181)) == ("", "later"))
    at(DAY, ROUTER); goto("192.168.1.137", "h"); ck("exam taken home: ends at once", left(3) == "now")
    at(DAY); goto(""); os.utime(E.state_file, (time.time() - 86400,) * 2); ck("exam from another day: ends at once", left(3) == "now"); E.active = False; os.remove(E.state_file)
    # תלמיד חולה: הנעילה, המבחן והשידור לא מגיעים, וגם לא אחר כך כשהוא חוזר
    goto("192.168.1.137", "h"); sick = {c: dict(command=c, cmd_id="S-" + c, ts=time.time(), teacher_ip="10.57.132.254", net="s", targets=["ALL"], url="https://example.org", image_b64="x") for c in
        ("LOCK", "START_EXAM", "START_TEACHER_BROADCAST", "TEACHER_SCREEN_FRAME", "EXAM_SITE_ALLOW", "OPEN_URL")}
    while not q.empty(): q.get()
    for p in sick.values(): G["handle_incoming"](json.dumps(p), None)
    ck("sick at home: no lock, no exam, no broadcast", q.empty() and not G["broadcast_active_flag"] and not G["last_url_opened"])
    goto("10.57.139.3"); late = [dict(p, ts=p["ts"] - 400) for p in sick.values() if p["command"] in ("LOCK", "START_EXAM")]
    for p in late: G["handle_incoming"](json.dumps(p), "10.57.132.254")
    ck("back at school: an old lock or exam does not arrive late", q.empty())
    G["core"].cloud_time, N.gateway_mac = real_clock, real_mac
    if sys.platform == "win32": m = N.gateway_mac(); ck("Windows gives the router's address", len(m) == 12, m)
    if sys.platform == "win32":      # Windows אמיתי: הפקודה התקבלה אם יש כיבוי ממתין שאפשר לבטל
        G["POWER_DELAY"] = 500
        for f in ("/r", "/s"):
            real_power(f); rc = subprocess.run(["shutdown", "/a"], capture_output=True).returncode
            ck(f"Windows accepted {f}", rc == 0 and not G["power_err"][0], (rc, G["power_err"])); time.sleep(1)

def teacher():
    G = load("teacher_app.py", "app.mainloop()"); G["SCHOOL_SYMBOL"] = "9"; G["MY_TEACHER_IP"] = "10.57.132.254"; now = time.time(); shown = []
    G["_ntfy_post"] = lambda *a: None; G["messagebox"].showinfo = lambda *a, **k: shown.append(a); G["messagebox"].showwarning = lambda *a, **k: shown.append(a)
    G["core"].note_net("s"); lic = {"new", "old", "home", "phone"}; G["licensed_set"] = lambda: lic; G["is_school_licensed"] = lambda: True
    for c, v, ip, nid, d in (("new", "29.261228.0935", "10.57.136.9", "s", now), ("old", "29.261216.1956", "10.57.136.8", "", now), ("home", "29.261228.0935", "192.168.1.137", "h", 0), ("phone", "29.261228.0935", "172.20.10.4", "p", 0)):
        G["active_students"][c] = {"version": v, "lan_ip": ip, "net": nid, "direct_seen": d, "last_seen": now, "classes": []}
    # מחשב ש-Windows חוסם אצלו פניות נכנסות שומע רק את התשובה לדיווח שלו: ממנה הוא צריך ללמוד שיש מורה, אחרת אין תמונת מסך
    sym0, G["SCHOOL_SYMBOL"] = G["SCHOOL_SYMBOL"], "313783"
    ans = lambda sym: json.loads(G["reply_for_student"](json.dumps({"type": "telemetry", "role": "student", "computer": "NEW", "school_symbol": sym})))
    ck("the answer to a report names the teacher and the school", all((ans(x).get("school_symbol"), ans(x).get("teacher_ip")) == ("313783", G["MY_TEACHER_IP"]) for x in ("", "313783")), ans(""))
    ck("a student of another school does not take us as its teacher", "teacher_ip" not in ans("999999"), ans("999999"))
    G["SCHOOL_SYMBOL"] = sym0
    got = lambda c: [p["command"] for p in [json.loads(G["reply_for_student"](json.dumps({"computer": c})))] + (json.loads(G["reply_for_student"](json.dumps({"computer": c}))).get("more") or []) if p.get("command")]
    G["broadcast_cmd"]({"command": "RESTART", "targets": ["new", "old"]})
    ck("the command is in the very next reply, before the network queue", "RESTART" in got("new") and "RESTART" in got("old"))
    def age(s):
        with G["recent_cmds_lock"]: G["recent_cmds"][:] = [(t - s, dict(p, ts=p["ts"] - s)) for t, p in G["recent_cmds"]]
        G["last_cmd_json"] = json.dumps(dict(json.loads(G["last_cmd_json"]), ts=time.time() - s))
    age(45); ck("a computer that was updating for 45 seconds still restarts", "RESTART" in got("new"), got("new"))
    ck("an old agent does not get an old restart (no loop)", "RESTART" not in got("old"), got("old"))
    age(60); ck("after a minute and a half it is dropped", "RESTART" not in got("new"), got("new"))
    ck("no control of a computer at home or on a phone", G["broadcast_cmd"]({"command": "LOCK", "targets": ["home", "phone"]}) is False and len(shown) == 1, shown)
    p = {"command": "LOCK", "targets": ["home", "new"]}; ck("a mixed choice goes only to those at school", G["broadcast_cmd"](p) and p["targets"] == ["new"], p)
    ck("they can always be unlocked", G["broadcast_cmd"]({"command": "UNLOCK", "targets": ["home"]}))

{"rules": rules, "student": student, "teacher": teacher}[sys.argv[1]]() if len(sys.argv) > 1 else None
if len(sys.argv) == 1:
    for part in ("rules", "student", "teacher"):
        if subprocess.run([sys.executable, os.path.abspath(__file__), part]).returncode != 10: fails.append(part)      # 10 = הגיע עד הסוף. התוכנה יכולה לצאת לבד עם 0
print("failed:", fails, flush=True); sys.stdout.flush(); os._exit(1 if fails else 10 if len(sys.argv) > 1 else 0)
