# -*- coding: utf-8 -*-
"""הודעות תלמיד ושידור מסך בלי עיכובים: סוכן התלמיד ותוכנת המורה האמיתיים, השליחה עצמה מוחלפת. רץ ב-Windows וב-Linux עם מסך."""
import json, os, socket, subprocess, sys, tempfile, threading, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
fails = []

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:400]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)

def wait(fn, t=5):
    end = time.time() + t
    while time.time() < end:
        if fn(): return True
        time.sleep(.02)
    return False

def load(name, loop, files=()):
    tmp = tempfile.mkdtemp()
    for k in ("PUBLIC", "LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
    for f, v in files:
        os.makedirs(os.path.dirname(os.path.join(tmp, f)), exist_ok=True); open(os.path.join(tmp, f), "w", encoding="utf-8").write(v)
    src = open(os.path.join(SRC, name), encoding="utf-8").read().rstrip(); assert src.endswith(loop)
    G = {"__name__": "app", "__file__": os.path.join(SRC, name)}
    exec(compile(src[:-len(loop)], name, "exec"), G)
    return G

def student():
    G = load("student_agent.py", "root.mainloop()", [("iCademiaAgent/teacher_hosts.json", json.dumps(["OLD-TEACHER", "10.0.0.1", "10.0.0.9"]))])
    # מעבר לנקודה חמה של טלפון: הערוץ המהיר נפתח מיד, ולא אחרי 3 דקות
    G["detect_net_type"] = lambda: "Wi-Fi"
    def goto(ip): G["get_my_lan_ip"] = lambda: ip; G["TEACHER_SEEN"][0] = time.time(); G["refresh_net_info"](); return G["teacher_near"]()
    goto("10.57.136.5"); ck("same network: the teacher is still near", goto("10.57.137.9"))
    ck("moved to a phone network: the lane is wanted at once", not goto("172.20.10.4")); G["TEACHER_SEEN"][0] = 0.0
    udp, tcp, up = [], [], {"10.0.0.1"}
    class U:
        def sendto(self, raw, dst): udp.append((dst[0], json.loads(raw)))
        def recvfrom(self, n): time.sleep(60)
    def exch(host, raw, *a):
        tcp.append((host, json.loads(raw), time.monotonic()))
        if host in up: return "{}"
        time.sleep(1)                                      # מחשב כבוי: ממתינים עד שהחיבור נכשל
    G["udp_tx"] = U(); G["tcp_exchange"] = exch; G["core"].cloud_urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError())
    chats = lambda h: [(p, t) for x, p, t in list(tcp) if x == h and p.get("type") == "student_chat"]
    msg = lambda i, **k: G["send_to_teacher"](dict({"type": "student_chat", "msg_id": i, "text": "x"}, **k))
    ping = lambda ip, host: G["handle_incoming"](json.dumps({"command": "PING_STUDENT", "teacher_ip": ip, "teacher_host": host, "ts": time.time()}), ip)
    ck("computer names are not kept as teacher addresses", G["known_teachers"] == {"10.0.0.1", "10.0.0.9"}, G["known_teachers"])
    ping("10.0.0.1", "TEACHER-A"); ck("a teacher's name is not learned as an address", "TEACHER-A" not in G["known_teachers"])
    time.sleep(.6); udp.clear()
    stop = time.time() + 3; t0 = time.monotonic()
    while time.time() < stop:                              # הצפת בקשות מצב מכמה מורים
        ping("10.0.0.1", "TEACHER-A"); time.sleep(.01)
        if len(udp) and "M1" not in G["chats_out"] and not chats("10.0.0.1"): t0 = time.monotonic(); msg("M1")
    n = sum(1 for d, p in udp if d == "10.0.0.1" and p.get("type") == "telemetry")
    ck("hundreds of requests become a few reports", 5 <= n <= 16, n)
    ck("a message goes out at once in the middle of the flood", chats("10.0.0.1") and chats("10.0.0.1")[0][1] - t0 < .6, [t - t0 for _, t in chats("10.0.0.1")])
    ck("a received message is not sent again", wait(lambda: "M1" not in G["chats_out"], 2) and len(chats("10.0.0.1")) == 1, len(chats("10.0.0.1")))
    dead = [t for h, p, t in tcp if h == "10.0.0.9"]
    ck("a teacher that is off is tried less and less", 1 <= len(dead) <= 4, len(dead))
    up.clear(); tcp.clear(); msg("M2"); time.sleep(2.5); ck("a message with no answer is tried again", len(chats("10.0.0.1")) >= 2, len(chats("10.0.0.1")))
    G["handle_incoming"](json.dumps({"type": "chat_ack", "msg_id": "M2", "teacher_host": "TEACHER-A"}), "10.0.0.1")
    ck("a receipt stops it", wait(lambda: "M2" not in G["chats_out"], 2))
    up.add("10.0.0.1"); G["teacher_names"]["10.0.0.2"] = "TEACHER-B"; msg("M3", to_teacher="TEACHER-B"); time.sleep(2)
    ck("a reply to another teacher waits for that teacher", "M3" in G["chats_out"], list(G["chats_out"]))
    G["handle_incoming"](json.dumps({"type": "chat_ack", "msg_id": "M3", "teacher_host": "TEACHER-B"}), "10.0.0.2"); ck("and ends with it", wait(lambda: "M3" not in G["chats_out"], 2))
    up.clear(); msg("HELP-1"); msg("UNHELP-1"); ck("a cancelled help call is not sent again", list(G["chats_out"]) == ["UNHELP-1"], list(G["chats_out"]))
    msg("M4"); msg("M4"); ck("two messages in the same millisecond are both kept", len([m for m in G["chats_out"] if m.startswith("M4")]) == 2)

def teacher():
    G = load("teacher_app.py", "app.mainloop()"); G.update(TEACHER_COMP="TEACHER-A", TEACHER_NAME="א", SCHOOL_SYMBOL="123456")
    got, order, slow = {}, [], threading.Event()
    def exch(h, raw, *a):
        p = json.loads(raw)
        if p.get("command") == "TEACHER_SCREEN_FRAME":
            if h == "10.0.0.1": time.sleep(.6)
            got.setdefault(h, []).append(p["image_b64"])
        else: order.append((h, p.get("command"), time.monotonic()))
        return "{}"
    G["tcp_exchange"] = exch; G["teacher_broadcasting"] = True
    peers = []
    class U:
        def sendto(self, raw, dst): peers.append((dst, json.loads(raw)))
    G["udp_tx"] = U(); G["cloud_post"] = lambda *a, **k: True
    tel = lambda c, ip, **k: dict({"type": "telemetry", "role": "student", "computer": c, "school_symbol": "123456", "lan_ip": ip, "classes": ["א1"], "ts": time.time()}, **k)
    inc = lambda p, ip="10.0.0.5": G["handle_incoming"](json.dumps(p), ip)
    for i in (1, 2, 3): inc(tel(f"PC{i}", f"10.0.0.{i}"), f"10.0.0.{i}")
    put = G["cmd_tx_queue"].put_nowait; fr = lambda b, tg: put({"command": "TEACHER_SCREEN_FRAME", "image_b64": b, "targets": tg})
    for i in range(10): fr(f"f{i}", ["PC1", "PC2"]); time.sleep(.05)
    t0 = time.monotonic(); put({"command": "UNLOCK", "targets": ["PC1"], "cmd_id": "c1", "ts": time.time()})
    ck("a command does not wait for the pictures", wait(lambda: any(h == "10.0.0.1" for h, c, t in order), 1), order)
    time.sleep(1.5)
    ck("only the chosen computers get the picture", set(got) == {"10.0.0.1", "10.0.0.2"}, set(got))
    ck("a slow computer jumps to the last picture", got["10.0.0.1"][-1] == "f9" and len(got["10.0.0.1"]) <= 3, got["10.0.0.1"])
    k = len(got["10.0.0.2"]); fr("f9", ["PC1", "PC2"]); fr("f9", ["PC1", "PC2"]); time.sleep(.3); ck("a picture that did not change is not sent again", len(got["10.0.0.2"]) == k, got["10.0.0.2"])

    pt = lambda t: {"type": "peer_tel", "role": "teacher", "computer": "TEACHER-B", "school_symbol": "123456", "tel": t}
    S, H, B = G["active_students"], G["sticky_help_active"], "10.0.0.50"
    inc(pt(tel("PC9", "10.0.9.9", help_requested=True, help_ticket_id="T9")), B)
    ck("a student that only the other teacher hears is shown here", "PC9" in S and S["PC9"]["classes"] == ["א1"], list(S))
    ck("with the help call", "PC9" in H); inc(pt(tel("PC9", "10.0.9.9")), B); ck("and it ends when it is cancelled", "PC9" not in H)
    ck("no licence seat is taken because of it", "PC9" not in G["seats"], list(G["seats"]))
    inc(tel("PC1", "10.0.0.1", student_name="new"), "10.0.0.1"); inc(pt(tel("PC1", "10.0.0.1", student_name="old")), B)
    ck("a direct report wins over a passed-on one", S["PC1"]["student_name"] == "new", S["PC1"])
    ck("passed-on reports are not passed on again", not any(p.get("type") == "peer_tel" and p["tel"]["computer"] == "PC9" for _, p in peers), peers)
    c = {"type": "student_chat", "msg_id": "m1", "computer": "PC1", "text": "x"}
    ck("a message gets a receipt", G["chat_ack"](json.dumps(c)) == {"type": "chat_ack", "msg_id": "m1", "teacher_host": "TEACHER-A"})
    b = G["capture_teacher_screen_b64"]()
    if b: ck("tkinter shows the picture without PIL", G["tk"].PhotoImage(data=b).width() == 760); print("picture KB:", len(b) // 1000)

if len(sys.argv) > 1:
    globals()[sys.argv[1]](); print("failed:", fails); sys.stdout.flush(); os._exit(1 if fails else 0)
t = time.time()                                            # למידע בלבד: כמה זמן לוקח ל-Windows לחפש מחשב שלא קיים
try: socket.getaddrinfo("ICAD-NO-SUCH-PC", 1)
except OSError: pass
print(f"::notice title=INFO::looking up a missing computer name took {time.time() - t:.2f}s", flush=True)
sys.exit(max(subprocess.call([sys.executable, os.path.abspath(__file__), r]) for r in ("student", "teacher")))
