# -*- coding: utf-8 -*-
"""שני מורים בכיתה: התגובה של התלמיד מוצגת רק אצל המורה ששלח את ההודעה.
סוכן התלמיד ותוכנת המורה האמיתיים, כל אחד בתהליך משלו, בלי רשת. רץ ב-Windows וב-Linux עם מסך."""
import json, os, subprocess, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
SYM = "123456"

def load(name, loop):
    tmp = tempfile.mkdtemp()
    for k in ("PUBLIC", "LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
    src = open(os.path.join(SRC, name), encoding="utf-8").read().rstrip(); assert src.endswith(loop)
    G = {"__name__": "app", "__file__": os.path.join(SRC, name)}
    exec(compile(src[:-len(loop)], name, "exec"), G)
    return G

def teacher(host, name):
    """מקבל בקלט [פעולה, נתון] בכל שורה ומחזיר שורת JSON."""
    out = sys.stdout; sys.stdout = sys.stderr
    G = load("teacher_app.py", "app.mainloop()"); app = G["app"]
    G.update(TEACHER_COMP=host, TEACHER_NAME=name, SCHOOL_SYMBOL=SYM)
    G["is_school_licensed"] = lambda: True; G["licensed_set"] = lambda: {"PC1"}; G["teacher_state"] = lambda: "ok"
    cmds, fwd = [], []
    class Q:
        def put_nowait(self, p): cmds.append(p)
        put = put_nowait
    class S:
        def sendto(self, raw, dst):
            p = json.loads(raw)
            if p.get("type") == "peer_chat": fwd.append(p)
    G["cmd_tx_queue"] = Q(); G["udp_tx"] = S(); G["peer_teachers"]["10.0.0.99"] = time.time() + 9999
    class Rec:                                  # המסך לא מרוקן את ההודעות לפני שהבדיקה קוראת אותן
        items = []
        def put(self, m): self.items.append(m)
        def empty(self): return True
    G["incoming_chats"] = Rec()
    print("READY", file=out, flush=True)
    for ln in sys.stdin:
        act, d = json.loads(ln); Rec.items.clear(); fwd.clear(); cmds.clear()
        if act == "send": G["broadcast_cmd"](dict(d)); res = [p for p in cmds if p["command"] == d["command"]][0]
        elif act == "name": G["TEACHER_NAME"] = d; res = None
        else: G["handle_incoming"](json.dumps(d), "10.0.0.5" if act == "lan" else None); res = {"shown": [m[2] for m in Rec.items], "fwd": list(fwd)}
        print(json.dumps(res), file=out, flush=True)
    os._exit(0)

if len(sys.argv) > 2: teacher(sys.argv[1], sys.argv[2])

fails = []
def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:400]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)

class T:
    def __init__(self, host, name):
        self.p = subprocess.Popen([sys.executable, os.path.abspath(__file__), host, name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        while self.p.stdout.readline().strip() != "READY": assert self.p.poll() is None
    def __call__(self, act, d):
        self.p.stdin.write(json.dumps([act, d]) + "\n"); self.p.stdin.flush(); return json.loads(self.p.stdout.readline())
    def msg(self, text, **kw): return self("send", dict({"command": "TEACHER_MSG", "text": text, "targets": ["PC1"]}, **kw))

tom, sharon = T("TEACHER-A", "תום לוי"), T("TEACHER-B", "שרון כהן")
G = load("student_agent.py", "root.mainloop()"); root, tk, sent = G["root"], G["tk"], []
G.update(COMPUTER_NAME="PC1", SCHOOL_SYMBOL=SYM, is_license_valid=lambda: True, send_to_teacher=lambda p, urgent=True: sent.append(json.loads(json.dumps(p))))

def pump(t=.5):
    end = time.time() + t
    while time.time() < end: root.update(); time.sleep(.01)
def wins(): return {w.title(): w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and "הודעה מהמורה" in w.title()}
def reply(w, text):
    sent.clear(); kids = w.winfo_children()
    next(k for k in kids if isinstance(k, tk.Entry)).insert(0, text)
    next(k for k in kids if isinstance(k, tk.Button) and "שלח תגובה" in k.cget("text")).invoke(); pump(.2)
    return next(p for p in sent if p["type"] == "student_chat")
def got(raw, ip="10.0.0.2"): G["handle_incoming"](json.dumps(raw), ip); pump()

got(tom.msg("שלום מתום")); got(sharon.msg("שלום משרון"))
w = wins()
ck("each teacher has a window with the name", set(w) == {"הודעה מהמורה תום לוי", "הודעה מהמורה שרון כהן"}, set(w))
ck("the windows do not cover each other", len({(x.winfo_x(), x.winfo_y()) for x in w.values()}) == 2)
try:
    from PIL import ImageGrab
    os.makedirs(os.path.join(HERE, "..", "shots"), exist_ok=True); ImageGrab.grab().save(os.path.join(HERE, "..", "shots", "two_teachers.png"))
except Exception as e: print("shot", e)

r = reply(w["הודעה מהמורה תום לוי"], "תשובה לתום")
a, b = tom("lan", r), sharon("lan", r)
ck("the reply to Tom shows at Tom", a["shown"] == ["תשובה לתום"], a)
ck("and not at Sharon", b["shown"] == [], b)
ck("Sharon's window stays open", list(wins()) == ["הודעה מהמורה שרון כהן"], list(wins()))
r2 = reply(wins()["הודעה מהמורה שרון כהן"], "תשובה לשרון")
b, a = sharon("lan", r2), tom("lan", r2)
ck("the reply to Sharon shows only at Sharon", (a["shown"], b["shown"]) == ([], ["תשובה לשרון"]), (a, b))

# המחשב של שרון לא נגיש לתלמיד: תום לא רואה את התגובה, אבל מעביר אותה
got(sharon.msg("עוד אחת")); r3 = reply(wins()["הודעה מהמורה שרון כהן"], "דרך תום")
a = tom("lan", r3); ck("Tom passes Sharon's reply on without showing it", a["shown"] == [] and len(a["fwd"]) == 1, a)
b = sharon("lan", a["fwd"][0]); ck("Sharon gets it through Tom", b["shown"] == ["דרך תום"] and not b["fwd"], b)
b = sharon("lan", r3); ck("and only once", b["shown"] == [], b)

# הודעה של שרון שהגיעה דרך מורה אחר עדיין שייכת לשרון
got({"more": [sharon.msg("בממסר")], "teachers": []}, "10.0.0.1")
ck("a message passed on by another teacher keeps its sender", reply(wins()["הודעה מהמורה שרון כהן"], "כן")["to_teacher"] == "TEACHER-B")

got(tom.msg("ראשונה")); got(tom.msg("שנייה")); ck("a new message replaces only the same teacher's window", len(wins()) == 1, list(wins()))
r4 = reply(list(wins().values())[0], "איחור"); tom("name", "איריס דן"); a = tom("lan", r4)
ck("another teacher on the same computer sees who it was for", a["shown"] == ["(תגובה לתום לוי) איחור"], a)

old = tom.msg("גרסה ישנה"); old.pop("teacher_name"); got(old); r5 = reply(wins()["הודעה מהמורה"], "ישן")
ck("a teacher on an older version still gets the reply alone", (tom("lan", r5)["shown"], sharon("lan", r5)["shown"]) == (["ישן"], []))
got({"command": "TEACHER_MSG", "text": "📢 הודעה מהנהלה: בדיקה", "targets": ["ALL"], "from_admin": True, "cmd_id": "adm_1", "ts": time.time(), "school_symbol": SYM})
r6 = reply(wins()["הודעה מהמורה"], "להנהלה"); ck("a reply to the management still shows at every teacher", (tom("lan", r6)["shown"], sharon("lan", r6)["shown"]) == (["להנהלה"], ["להנהלה"]))
h = {"type": "student_chat", "msg_id": "HELP-PC1-1", "help_ticket_id": "HT-1", "computer": "PC1", "text": "עזרה"}
ck("help calls still reach every teacher", tom("lan", h)["shown"] and sharon("lan", h)["shown"])
print("failed:", fails); sys.stdout.flush()
for t in (tom, sharon): t.p.kill()
os._exit(1 if fails else 0)
