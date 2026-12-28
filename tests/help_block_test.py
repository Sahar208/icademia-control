# -*- coding: utf-8 -*-
"""חסימת עזרה ל-5 דקות אחרי לחיצות חוזרות: סוכן התלמיד האמיתי, בלי רשת. רץ ב-Windows וב-Linux עם מסך."""
import os, sys, tempfile, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
OUT = os.path.join(HERE, "..", "shots"); os.makedirs(OUT, exist_ok=True)
tmp = tempfile.mkdtemp()
for k in ("PUBLIC", "LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
fails = []

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:400]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)

src = open(os.path.join(SRC, "student_agent.py"), encoding="utf-8").read().rstrip()
assert src.endswith("root.mainloop()")
G = {"__name__": "student", "__file__": os.path.join(SRC, "student_agent.py")}
exec(compile(src[:-len("root.mainloop()")], "student_agent.py", "exec"), G)
root, sent = G["root"], []
G["is_license_valid"] = lambda: True
G["send_to_teacher"] = lambda p, urgent=True: sent.append(p)

def pump(t=.4):
    end = time.time() + t
    while time.time() < end: root.update(); time.sleep(.01)
def press(): G["help_btn"].invoke(); pump(.2)
def kinds(): return [str(p.get("msg_id", "")).split("-")[0] for p in sent if p["type"] == "student_chat"]
def fits(b): return b.winfo_width() >= b.winfo_reqwidth() and b.master.winfo_width() >= b.master.winfo_reqwidth()
def shot(name):
    try:
        from PIL import ImageGrab
        p = G["pill"]; x, y = p.winfo_rootx(), p.winfo_rooty()
        ImageGrab.grab().crop((x, y, x + p.winfo_width(), y + p.winfo_height())).save(os.path.join(OUT, name + ".png"))
    except Exception as e: print("shot", e)

G["set_pill_collapsed"](False); pump()
# מקש רווח לחוץ על הכפתור: כמו המחשב ששלח אלפי קריאות
G["help_btn"].focus_force(); pump()
for _ in range(60): G["help_btn"].event_generate("<Key-space>"); pump(.03)
ck("a held key is one press", kinds() == ["HELP"] and G["help_seq"] == 1, (kinds(), G["help_seq"]))
pump(1.3); press(); ck("and then it can be cancelled", kinds() == ["HELP", "UNHELP"], kinds())
sent.clear(); G["help_times"].clear(); G["HELP_GAP"] = 0
for _ in range(3): press(); press()                     # שלוש בקשות, כל אחת בוטלה
ck("three calls go through", kinds() == ["HELP", "UNHELP"] * 3, kinds())
sent.clear(); press()
ck("the fourth is blocked and the teacher is told once", kinds() == ["HBLOCK"] and not G["help_requested"], kinds())
ck("the button says how long", "5 דקות" in G["help_btn"].cget("text") and fits(G["help_btn"]), G["help_btn"].cget("text")); shot("help_blocked")
sent.clear(); press(); press()
ck("presses during the block send nothing", not sent and not G["help_requested"], sent)
G["set_pill_collapsed"](True); pump()
ck("also in the small pill", "5 דקות" in G["mini_help"].cget("text") and fits(G["mini_help"]), G["mini_help"].cget("text")); shot("help_blocked_mini")
G["mini_help"].invoke(); pump(.2); ck("the small button is blocked too", not sent, sent)
ck("the locked screen shows it too", "5 דקות" in G["help_look"](True)[0])
G["help_block_until"] = time.monotonic() + 100; pump(); ck("counts down", "2 דקות" in G["mini_help"].cget("text"), G["mini_help"].cget("text"))
G["help_block_until"] = time.monotonic() - 1; pump()
ck("opens by itself", G["mini_help"].cget("text") == "✋ עזרה" and fits(G["mini_help"]), G["mini_help"].cget("text"))
G["set_pill_collapsed"](False); pump(); press()
ck("help works again after the block", kinds() == ["HELP"] and G["help_requested"], kinds())

# שימוש רגיל: בקשות שהתפזרו על פני זמן לא חוסמות, ובקשה פתוחה תמיד אפשר לבטל
press(); G["help_times"][:] = [time.monotonic() - 130] * 3; sent.clear(); press()
ck("calls spread over time do not block", kinds() == ["HELP"], kinds())
G["help_block_until"] = time.monotonic() + 300; press()
ck("an open call can always be cancelled", kinds() == ["HELP", "UNHELP"] and not G["help_requested"], kinds())
print("failed:", fails); sys.stdout.flush(); os._exit(1 if fails else 0)
