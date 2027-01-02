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
    ck("home ranges and phones never identify a school", not any(N.org_family(x) for x in ("192.168.1.7", "10.0.0.8", "10.100.102.4", "172.20.10.4", "", "127.0.0.1")))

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
    # כלל אחד: 30 דקות (מבחן 60) מאז שהמחשב היה לאחרונה בבית הספר
    S = G["school"]
    def tick():
        while not q.empty(): q.get()
        G["release_if_left_school"](); out = []
        while not q.empty(): out.append(q.get()[0])
        return "UNLOCK" in out
    def left(minutes): S["t"] = time.time() - minutes * 60; return tick()
    goto("10.57.139.3"); G["hide_lock"](); send("LOCK", ip="10.57.132.254"); G["show_lock"](); G["root"].update()
    ck("a teacher's command counts as contact", G["school_ago"]() < 5, S)
    S["t"] = time.time() - 900; send("PING_STUDENT"); ck("so does a teacher's sign of life through the cloud", G["school_ago"]() < 5, S)
    goto("192.168.1.137", "h"); G["TEACHER_SEEN"][0] = 0.0; S["t"] = time.time() - 900; send("PING_STUDENT", net="s"); send("UNLOCK", net="s"); ck("but not at home", G["school_ago"]() > 800, S)
    for name, ip in (("no network", ""), ("phone hotspot", "172.20.10.4"), ("home", "192.168.1.137"), ("home, 10.0.0", "10.0.0.8")):
        goto(ip, "p" if ip else ""); ck(f"{name}: locked for 30 minutes, then opens", (left(3), left(29), left(31)) == (False, False, True))
    goto("10.57.139.3"); ck("at school with no teacher app for 30 minutes: opens", (left(29), left(31)) == (False, True))
    S["t"] = time.time() - 1900; ck("a computer that slept long opens even back at school", tick())
    while not q.empty(): q.get()
    S["t"] = time.time() - 1900; got = send("LOCK", ip="10.57.132.254"); ck("back after a long time, and the teacher locks now: ends locked", got[-1] == "LOCK" and got.index("UNLOCK") < got.index("LOCK"), got)
    G["hide_lock"](); S["t"] = time.time() - 9e5; ck("nothing is released when nothing is locked", not tick())
    def reboot(off):
        """המחשב נכבה נעול, ועולה אחרי off שניות."""
        S["t"] = time.time(); G["hide_lock"](); G["show_lock"](); G["overlay_lock"].destroy(); G["overlay_lock"] = None
        st = json.load(open(G["LOCK_FILE"], encoding="utf-8")); S["t"] = st["school"] - off; G["resume_lock"](); return G["overlay_lock"] is not None
    goto(""); ck("restart with no network: locked again", reboot(60) and reboot(25 * 60))
    ck("off for more than 30 minutes, or a lock from yesterday: opens", not reboot(31 * 60) and not reboot(86400))
    E = G["exam_guard"]; G["hide_lock"](); E.active = True
    goto("172.20.10.4", "p"); ck("exam: leaving does not end it for an hour", (left(31), left(59), left(61)) == (False, False, True))
    G["note_school"](); G["save_lock_state"](); ck("the time is saved for a restart during an exam", time.time() - json.load(open(G["LOCK_FILE"], encoding="utf-8"))["school"] < 5); E.active = False
    # עדכון לא מותקן באמצע שיעור
    f = os.path.join(G["DATA_DIR"], "x.exe"); open(f, "w").close(); ok = G["update_time_ok"]
    G["AGENT_START"] = time.time(); G["TEACHER_SEEN"][0] = time.time(); ck("update: right after the computer starts", ok(f))
    G["AGENT_START"] -= 400; ck("update: not during a lesson", not ok(f))
    G["TEACHER_SEEN"][0] = 0.0; G["lane_here"][0] = time.monotonic(); ck("update: not during a lesson of a teacher in the cloud lane", not ok(f))
    G["lane_here"][0] = -1e9; G["TEACHER_SEEN"][0] = time.time() - 1900; ck("update: after half an hour with no teacher", ok(f))
    G["TEACHER_SEEN"][0] = time.time(); os.utime(f, (time.time() - 90000,) * 2); ck("update: waiting for more than a day", ok(f))
    done = []; real = G["TARGET_EXE"], G["UPD"].best_staged, G["UPD"].may_apply, G["core"].apply_update_and_exit
    os.utime(f); G["TARGET_EXE"] = f; G["UPD"].best_staged = lambda r: ("99", f); G["UPD"].may_apply = lambda v: True; G["core"].apply_update_and_exit = lambda *a: done.append(1)
    G["try_apply_staged"](); a = len(done); G["try_apply_staged"](True); ck("update: 'check now' installs at once, the automatic one waits", (a, len(done)) == (0, 1), done)
    G["TARGET_EXE"], G["UPD"].best_staged, G["UPD"].may_apply, G["core"].apply_update_and_exit = real
    # תלמיד חולה: הנעילה, המבחן והשידור לא מגיעים, וגם לא אחר כך כשהוא חוזר
    goto("192.168.1.137", "h"); sick = {c: dict(command=c, cmd_id="S-" + c, ts=time.time(), teacher_ip="10.57.132.254", net="s", targets=["ALL"], url="https://example.org", image_b64="x") for c in
        ("LOCK", "START_EXAM", "START_TEACHER_BROADCAST", "TEACHER_SCREEN_FRAME", "EXAM_SITE_ALLOW", "OPEN_URL")}
    while not q.empty(): q.get()
    for p in sick.values(): G["handle_incoming"](json.dumps(p), None)
    ck("sick at home: no lock, no exam, no broadcast", q.empty() and not G["broadcast_active_flag"] and not G["last_url_opened"])
    goto("10.57.139.3"); late = [dict(p, ts=p["ts"] - 400) for p in sick.values() if p["command"] in ("LOCK", "START_EXAM")]
    for p in late: G["handle_incoming"](json.dumps(p), "10.57.132.254")
    ck("back at school: an old lock or exam does not arrive late", q.empty())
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
    now12 = now - 7200; off = lambda ip, nid="", **k: G["off_school"]("x", dict({"lan_ip": ip, "net": nid, "last_seen": time.time()}, **k))
    ck("board: at school", [off("10.57.137.9"), off("10.27.13.4", "s"), off("10.27.13.4"), off("172.20.10.4", "p", direct_seen=now), off("172.20.10.4", "p", peer_seen=now), off("")] == [""] * 6)
    ck("board: left today", [off(i, n, here_seen=now12) for i, n in (("172.20.10.4", "p"), ("10.185.124.2", "p"), ("192.168.1.9", "h"), ("172.20.10.4", "s"))] == ["left"] * 4)
    ck("board: not here today", [off("192.168.1.137", "h"), off("10.0.0.8"), off("172.20.10.4", "p"), off("192.168.1.9", "h", here_seen=now - 86400)] == ["away"] * 4)
    G["net_cfg"]["manual"].append("192.168.5.0/24"); ck("a range the teacher added by hand is the school", off("192.168.5.9", "h") == ""); G["net_cfg"]["manual"].clear()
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

    # ישיר קודם, הענן רק גיבוי
    cloud = []; G["cloud_post"] = lambda suf, p, *a, **k: set(p["targets"]) & {"d1", "d2", "peer", "far", "A"} and cloud.append((p["command"], p.get("targets"))); G["CLOUD_WAIT"] = 1.5; A = G["active_students"]
    for c in ("d1", "d2", "peer", "far"): lic.add(c); A[c] = {"version": "29", "lan_ip": "10.57.137.9", "net": "s", "last_seen": time.time(), "classes": []}
    def alive(*cs, key="direct_seen"):
        for c in cs: A[c][key] = time.time()
    def go(cmd, tg, wait=.4, **k): alive("d1", "d2"); alive("peer", key="peer_seen"); cloud.clear(); G["broadcast_cmd"](dict({"command": cmd, "targets": tg}, **k)); time.sleep(wait); return list(cloud)
    ck("direct contact, also through another teacher: nothing goes to the cloud", go("LOCK", ["d1", "d2", "peer"]) == [])
    ck("only the one without direct contact goes through the cloud, at once", go("LOCK", ["d1", "far"]) == [("LOCK", ["far"])], cloud)
    ck("a screen is never asked for through the cloud", go("REQUEST_SCREEN", ["far"]) == [])
    ck("everyone includes computers I don't see", go("DISMISS_PAIRING", "ALL") == [("DISMISS_PAIRING", "ALL")], cloud)
    for _ in range(4): alive("d1", "d2"); alive("peer", key="peer_seen"); time.sleep(.5)
    alive("d1"); A["d2"]["direct_seen"] = time.time() - 3; cloud.clear()
    G["broadcast_cmd"]({"command": "TEACHER_MSG", "text": "x", "targets": ["d1", "d2"]}); time.sleep(.8); alive("d1"); time.sleep(1.1)
    ck("contact lost right when sending: the cloud backs up only that one", cloud == [("TEACHER_MSG", ["d2"])], cloud)
    A["d2"]["direct_seen"] = time.time() - 3; cloud.clear(); G["broadcast_cmd"]({"command": "LOCK", "targets": ["d2"]}); time.sleep(.3)
    A["d2"]["direct_seen"] = time.time() - 60; G["broadcast_cmd"]({"command": "UNLOCK", "targets": ["d2"]}); time.sleep(1.8)
    ck("a lock that was released meanwhile is not sent late", [c for c, _ in cloud] == ["UNLOCK"], cloud)
    A["d1"]["rx"] = []; alive("d1"); cloud.clear(); G["broadcast_cmd"]({"command": "LOCK", "targets": ["d1", "d2"]}); time.sleep(.5); A["d2"]["rx"] = [G["last_sent"]["d2"][0]]; time.sleep(.5); alive("d1"); time.sleep(.9)
    ck("heard directly but did not confirm the command: the cloud backs it up", [x for x in cloud if x[1] == ["d1"]] == [("LOCK", ["d1"])], cloud)
    A["far"].update(exam_mode=True); A["d1"].update(is_locked=True); alive("d1"); A["home"].update(is_locked=True)
    ck("a sign of life is needed only for a held computer that is cloud-only", G["held_without_lane"]() == ["far"], G["held_without_lane"]())
    A["far"]["lane_seen"] = time.time(); ck("not when the fast lane works", G["held_without_lane"]() == [])

{"rules": rules, "student": student, "teacher": teacher}[sys.argv[1]]() if len(sys.argv) > 1 else None
if len(sys.argv) == 1:
    for part in ("rules", "student", "teacher"):
        if subprocess.run([sys.executable, os.path.abspath(__file__), part]).returncode != 10: fails.append(part)      # 10 = הגיע עד הסוף. התוכנה יכולה לצאת לבד עם 0
print("failed:", fails, flush=True); sys.stdout.flush(); os._exit(1 if fails else 10 if len(sys.argv) > 1 else 0)
