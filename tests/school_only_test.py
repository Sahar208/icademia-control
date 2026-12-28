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
    # ננעל בבית הספר: טלפון באמצע שיעור לא משחרר, הביתה כן
    def left(minutes):
        """מה קורה למחשב הנעול כשעברו כך וכך דקות מאז שהיה בבית הספר, וגם 2 הדקות של הבדיקה החוזרת."""
        while not q.empty(): q.get()
        G["school_seen"][0] = time.time() - minutes * 60; G["_away"][0] = None; G["release_if_left_school"]()
        early = not q.empty(); G["_away"][0] = G["_away"][0] and time.monotonic() - 111; G["release_if_left_school"]()
        return "early" if early else q.get()[0] if not q.empty() else ""
    goto("10.57.139.3"); G["show_lock"](); G["root"].update()
    goto("172.20.10.4", "p"); ck("a phone hotspot in class does not free a locked computer", (left(3), left(80)) == ("", ""))
    goto("192.168.1.137", "h"); ck("a computer locked at school is freed at home after 90 minutes", (left(80), left(91)) == ("", "UNLOCK"))
    goto("10.57.139.3"); ck("a computer that stays at school stays locked", left(500) == "" and G["overlay_lock"] is not None)
    goto("172.20.10.4", "p"); ck("the time starts again after being back at school", left(80) == "" and time.time() - G["school_seen"][0] > 4000)
    G["hide_lock"](); G["resume_lock"](); goto("10.57.139.3"); G["show_lock"](); goto("172.20.10.4", "p")
    since = G["lock_since"]; G["overlay_lock"].destroy(); G["overlay_lock"] = None; G["resume_lock"]()
    ck("a restart on a hotspot keeps the lock and the school network", G["overlay_lock"] is not None and G["lock_since"] == since and G["lock_net"] == "10.57", G["lock_net"])
    G["hide_lock"](); G["exam_guard"].active = True; ck("an exam is not ended by leaving the network", left(500) == ""); G["exam_guard"].active = False
    G["show_lock"]()
    G["hide_lock"]()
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
