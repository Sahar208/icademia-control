# -*- coding: utf-8 -*-
"""בדיקת מסך המורה האמיתי עם עכבר אמיתי: הכפתורים, התפריטים, תפריטי המשנה והאייקונים הצבעוניים.
רץ ב-GitHub Actions על Windows (exam-test.yml). הפקודות לתלמידים לא נשלחות, רק נרשמות."""
import ctypes, os, sys, tempfile, time, traceback
import tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
OUT = os.path.join(HERE, "..", "shots"); os.makedirs(OUT, exist_ok=True)
tmp = tempfile.mkdtemp()
for k in ("LOCALAPPDATA", "APPDATA", "HOME"): os.environ[k] = tmp
WIN = sys.platform == "win32"
fails = []

def ck(name, ok, extra=""):
    print(f"::{'notice' if ok else 'error'} title={'PASS' if ok else 'FAIL'}::{name} {'' if ok else str(extra)[:600]}".replace("\n", " "), flush=True)
    if not ok: fails.append(name)

src = open(os.path.join(SRC, "teacher_app.py"), encoding="utf-8").read().rstrip()
assert src.endswith("app.mainloop()")
G = {"__name__": "teacher", "__file__": os.path.join(SRC, "teacher_app.py")}
exec(compile(src[:-len("app.mainloop()")], "teacher_app.py", "exec"), G)
app, sent = G["app"], []

def pump(t=.5):
    end = time.time() + t
    while time.time() < end: app.update(); time.sleep(.01)
def grab():
    from PIL import ImageGrab
    return ImageGrab.grab().convert("RGB")
def shot(name):
    pump(.3)
    try:
        im = grab(); im.save(os.path.join(OUT, name + ".png"))
        if os.environ.get("SHOTS_IN_LOG"):
            import base64, io
            b = io.BytesIO(); im.save(b, "JPEG", quality=60)
            print("SHOT", name, base64.b64encode(b.getvalue()).decode(), flush=True)
    except Exception as e: print("shot", e)
def move(x, y):
    if WIN: ctypes.windll.user32.SetCursorPos(int(x), int(y))
    else: os.system(f"xdotool mousemove {int(x)} {int(y)}")
    pump(.15)
def click(x, y, right=False):
    move(x, y)
    if WIN:
        d, u = (8, 16) if right else (2, 4)
        ctypes.windll.user32.mouse_event(d, 0, 0, 0, 0); pump(.05); ctypes.windll.user32.mouse_event(u, 0, 0, 0, 0)
    else: os.system(f"xdotool click {3 if right else 1}")
    pump(.4)
def mid(w): return w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
def button(text): return next(b for b in walk(app) if isinstance(b, tk.Button) and b.cget("text").strip("\u200f") == text)
def labels(menu): return [i["label"] for i in menu.items if i]
def row(menu, part): return menu.rows[next(n for n, i in enumerate(menu.items) if i and part in i["label"])][2]
def colorful(w):
    """יש בתוך הרכיב פיקסלים צבעוניים (ולא רק שחור/אפור/תכלת בהיר)."""
    x, y = w.winfo_rootx(), w.winfo_rooty()
    im = grab().crop((x, y, x + w.winfo_width(), y + w.winfo_height()))
    return sum(max(p) - min(p) > 90 for p in im.getdata()) > 12

try:
    G["is_school_licensed"] = lambda *a, **k: True
    G["licensed_set"] = lambda *a, **k: set(G["active_students"])
    G["lic_usage"] = lambda *a, **k: (12, {"seats": 40, "expires": "2027-06-30", "valid": True, "reason": ""})
    G["broadcast_cmd"] = lambda p, **k: sent.append((p.get("command"), p.get("targets")))
    G["SCHOOL_NAME"], G["SCHOOL_SYMBOL"] = "בית ספר לדוגמה", "123456"
    G["load_school_classes"] = lambda *a, **k: None
    G["classes_list"][:] = ["ח1", "ח2"]
    G["cloud_state"]["poll_ok"] = time.time() - 50            # נבדק לפני 50 שניות: תקין
    for i in range(1, 13):
        G["active_students"][f"PC-{i:02}"] = dict(version="29", classes=["ח1"], net_type="קווי", lan_ip=f"10.0.0.{i + 10}", student_name=f"תלמיד {i}",
            help_requested=(i == 4), last_seen=time.time() + 9999, battery=100, is_locked=(i == 2), exam_mode=(i == 3), active_window="שולחן עבודה")
    # תלמיד שעלה מחדש מקבל בתשובת המורה את מצב הנעילה שלו
    import json
    ask = lambda c: json.loads(G["reply_for_student"](json.dumps({"computer": c}))).get("lock_state")
    ck("student never locked: no lock state", ask("PC-05") is None, ask("PC-05"))
    G["_remember_cmd"]({"command": "LOCK", "targets": ["PC-05"], "ts": time.time()})
    ck("locked student is told to lock", (ask("PC-05") or {}).get("on") is True and ask("PC-06") is None, ask("PC-05"))
    G["recent_cmds"].clear(); ck("also after the command itself expired", (ask("PC-05") or {}).get("on") is True)
    G["_remember_cmd"]({"command": "UNLOCK", "targets": ["PC-05"], "ts": time.time()})
    ck("released student is told to open", (ask("PC-05") or {}).get("on") is False, ask("PC-05")); G["recent_cmds"].clear()
    for w in app.winfo_children(): w.destroy()
    app.state("normal"); app.geometry("1000x700+0+0" if app.winfo_screenwidth() < 1300 else "1300x700+0+0"); app.deiconify(); app.lift()
    app.attributes("-topmost", True); G["build_dashboard"](); pump(2)
    shot("screen")

    clipped = [b.cget("text") for b in walk(app) if isinstance(b, tk.Button) and b.winfo_ismapped() and b.winfo_width() < b.winfo_reqwidth() - 1]
    ck("no clipped buttons", not clipped, clipped)
    for t in ("החשך", "שחרר", "צא ממבחן"): ck(f"button icon in colour: {t}", colorful(button(t)))
    chips = [w.cget("text") for w in walk(app) if isinstance(w, tk.Label)]
    ck("cloud chip is not red between polls", any("תקין" in t for t in chips), chips)

    def card(name):
        return next(w for w in walk(app) if isinstance(w, tk.Label) and w.winfo_ismapped() and str(w.cget("text")).strip("\u200f").endswith(name) and w.winfo_class() == "Label")
    opened = []
    PM = sys.modules["icad_menu"].PopMenu
    orig = PM.tk_popup
    PM.tk_popup = lambda self, *a, **k: (opened.append(self), orig(self, *a, **k))[1]

    # תפריט הלחצן הימני
    click(*mid(card("תלמיד 1")), right=True); m = opened[-1] if opened else None
    ck("right click opens the menu", m and m.win)
    ck("11 rows, no help row", len(labels(m)) == 11, labels(m))
    move(*mid(row(m, "כיתות"))); pump(.6)
    ck("submenu opens on hover", m.sub and len(labels(m.sub)) == 6, m.sub and labels(m.sub))
    ck("submenu is next to the menu", m.sub and abs(m.win.winfo_rootx() - m.sub.win.winfo_rootx() - m.sub.win.winfo_width()) < 6
       or m.sub and abs(m.sub.win.winfo_rootx() - m.win.winfo_rootx() - m.win.winfo_width()) < 6)
    for t in ("נעל מחשב", "שחרר מחשב", "צא ממבחן"): ck(f"menu icon in colour: {t}", colorful(m.rows[next(n for n, i in enumerate(m.items) if i and t in i["label"])][1]))
    shot("menu")
    move(*mid(row(m.sub, "הסר שיוך מכיתה..."))); pump(.6)
    ck("second level submenu", m.sub and m.sub.sub and labels(m.sub.sub) == ["ח1"], m.sub and m.sub.sub and labels(m.sub.sub))
    sent.clear(); click(*mid(row(m.sub.sub, "ח1")))
    ck("click in second level runs once", sent == [("UNASSIGN_CLASS", ["PC-01"])], sent)
    ck("menu closed after click", not m.win and not m.sub)

    click(*mid(card("תלמיד 4")), right=True)
    ck("help row first when help is requested", labels(m)[0].endswith("סמן שהעזרה טופלה") and len(labels(m)) == 12, labels(m))
    shot("menu_help")
    click(*mid(card("תלמיד 5")), right=True)
    ck("right click elsewhere moves the menu", m.win and len(labels(m)) == 11 and m.win.winfo_ismapped(), labels(m))
    sent.clear(); click(*mid(row(m, "נעל מחשב")))
    ck("lock goes to that student", sent == [("LOCK", ["PC-05"])], sent)

    checked = set(G["checked_computers"])
    click(*mid(card("תלמיד 7")), right=True); click(*mid(card("תלמיד 5")))
    ck("click outside only closes", not m.win and set(G["checked_computers"]) == checked, (bool(m.win), checked, G["checked_computers"]))
    click(*mid(card("תלמיד 5"))); ck("next click works normally", "PC-05" in G["checked_computers"])
    click(*mid(card("תלמיד 7")), right=True); m.win.event_generate("<Key>", keysym="Escape"); pump(.3)
    ck("Escape closes", not m.win)

    # התפריטים שנפתחים מכפתורים
    for text, n in (("כיתות ▾", 5), ("הגדרות ▾", 6), ("⋯ עוד ▾", 2)):
        b = button(text); click(*mid(b)); d = opened[-1]
        ck(f"drop menu {text}", d.win and len(labels(d)) == n, labels(d))
        x, y, w, h = d.win.winfo_rootx(), d.win.winfo_rooty(), d.win.winfo_width(), d.win.winfo_height()
        ck(f"drop menu {text} under its button", abs(y - b.winfo_rooty() - b.winfo_height()) < 8 and x < b.winfo_rootx() + b.winfo_width() and x + w > b.winfo_rootx() and x >= 0, (x, y, w, h))
        shot("drop_%d" % n); click(*mid(b)); ck(f"second click closes {text}", not d.win)
    click(*mid(button("⋯ עוד ▾"))); sent.clear(); click(*mid(row(opened[-1], "שמות")))
    ck("names command", [c for c, _ in sent] == ["ASK_NAME"], sent)
    # בחירת התצוגה: ברירת המחדל היא רק תמונות המחשבים, וכל התצוגות באותו כפתור
    tree = next(w for w in walk(app) if w.winfo_class() == "Treeview")
    def views(): return bool(tree.winfo_viewable()), any(w.winfo_viewable() for w in walk(app) if isinstance(w, tk.Label) and str(w.cget("text")).strip("\u200f").endswith("תלמיד 5"))
    def pick_view(name):
        click(*mid(next(b for b in walk(app) if isinstance(b, tk.Button) and "תצוגה:" in b.cget("text")))); d = opened[-1]
        ck("three views in one button", [x.split(" ", 1)[1] for x in labels(d)] == ["מחשבים", "רשימה", "משולב"], labels(d))
        if name == "רשימה":
            ck("every view has its icon", all(str(r[1].cget("image")) for r in d.rows.values()))
            shot("view_menu")
        click(*mid(row(d, name))); pump(1)
        ck(f"button shows the view: {name}", any("תצוגה: " + name in str(b.cget("text")) for b in walk(app) if isinstance(b, tk.Button)))
    ck("default: only the computers", views() == (False, True), views())
    G["checked_computers"].clear(); G["checked_computers"].add("PC-05"); pump(1)
    pick_view("רשימה"); ck("list only", views() == (True, False), views()); shot("view_list")
    marks = lambda: [str(w.cget("text")) for w in walk(app) if isinstance(w, tk.Label) and w.winfo_viewable() and "מסומנים" in str(w.cget("text"))]
    ck("marked count is shown above the list", marks() == ["מסומנים 1 מתוך 11"], marks())
    ck("the mark stays in the list", "marked_row" in tree.item("PC-05", "tags"), tree.item("PC-05"))
    def tree_row(c): x, y, w, h = tree.bbox(c, "Comp"); return tree.winfo_rootx() + x + w // 2, tree.winfo_rooty() + y + h // 2
    click(*tree_row("PC-06")); ck("click in the list marks", G["checked_computers"] == {"PC-05", "PC-06"}, G["checked_computers"])
    sent.clear(); click(*mid(button("החשך"))); ck("lock from the list goes to the marked", [(c, sorted(t)) for c, t in sent] == [("LOCK", ["PC-05", "PC-06"])], sent)
    click(*tree_row("PC-07"), right=True); sent.clear(); click(*mid(row(m, "נעל מחשב"))); ck("right click menu in the list", sent == [("LOCK", ["PC-07"])], sent)
    click(*mid(next(b for b in walk(app) if isinstance(b, tk.Button) and "נקה סימון" in b.cget("text") and b.winfo_viewable()))); ck("clear marks in the list", not G["checked_computers"], G["checked_computers"])
    pick_view("משולב"); ck("both", views() == (True, True), views()); shot("view_both")
    ck("in both, the table is above the computers", tree.winfo_rooty() < card("תלמיד 5").winfo_rooty())
    ck("only one marked count in both", len(marks()) == 1, marks())
    pick_view("מחשבים"); ck("back to the computers", views() == (False, True), views()); shot("view_screens")
    # קריאות עזרה: רק מהכיתה שנבחרה, ומתלמידים בלי כיתה
    app.update(); G["active_students"].clear(); G["sticky_help_active"].clear(); G["CURRENT_CLASS"][0] = "ח1"
    def tel(c, cls, on=True, tid=None):
        G["handle_incoming"](json.dumps({"type": "telemetry", "role": "student", "computer": c, "student_name": "שם " + c, "version": "29", "classes": cls,
            "help_requested": on, "help_ticket_id": (tid or "T-" + c) if on else "", "ts": time.time()}))
    def call(c):
        G["handle_incoming"](json.dumps({"type": "student_chat", "msg_id": f"HELP-{c}-{time.time()}", "help_ticket_id": "T-" + c, "computer": c, "student_name": "שם " + c, "text": "✋ מבקש/ת עזרה מהמורה!"}))
    def banner():
        t = [w.cget("text") for w in walk(app) if isinstance(w, tk.Label) and "קריאת עזרה מתלמיד" in str(w.cget("text")) and w.winfo_ismapped()]
        return sorted(c for c in ("MINE", "OTHER", "FREE", "NEW") if any(f"({c})" in x for x in t))
    def log(): return " ".join(str(x) for w in walk(app) if isinstance(w, tk.Listbox) for x in w.get(0, "end"))
    tel("MINE", ["כיתה ח'1"], False); tel("OTHER", ["ח2"], False); tel("FREE", [], False)
    call("OTHER"); pump(1.2)
    ck("call from another class: no alert", banner() == [], banner()); ck("call from another class: not in the log", "OTHER" not in log(), log())
    G["handle_incoming"](json.dumps({"type": "student_chat", "msg_id": "HBLOCK-OTHER-1", "computer": "OTHER", "student_name": "x", "text": "blocked-other"}))
    G["handle_incoming"](json.dumps({"type": "student_chat", "msg_id": "HBLOCK-MINE-1", "computer": "MINE", "student_name": "x", "text": "blocked-mine"})); pump(1.2)
    ck("blocked student: a line only to the own class, no alert", "blocked-mine" in log() and "blocked-other" not in log() and banner() == [], log())
    call("MINE"); call("FREE"); tel("MINE", ["ח1"]); tel("FREE", []); tel("OTHER", ["ח2"]); pump(1.2)
    ck("own class and unassigned are shown", banner() == ["FREE", "MINE"], banner()); ck("own call is in the log", "(MINE)" in log(), log())
    shot("help_my_class")
    sent.clear(); click(*mid(next(b for b in walk(app) if isinstance(b, tk.Button) and "סמן טופל" in b.cget("text") and b.winfo_ismapped()))); pump(1)
    ck("handled clears only what was shown", len(sent) == 1 and sent[0][0] == "CLEAR_HELP" and sorted(sent[0][1]) == ["FREE", "MINE"], sent)
    ck("the other class's call is still open", list(G["sticky_help_active"]) == ["OTHER"], G["sticky_help_active"])
    pick = next(w for w in walk(app) if w.winfo_class() == "TCombobox" and w.get() == "ח1")
    pick.set("ח2"); pump(1.2); ck("switching class shows its open call", banner() == ["OTHER"], banner())
    pick.set("ח1"); pump(1.2); ck("switching back hides it", banner() == [], banner())
    tel("OTHER", ["ח2"], False); pump(1.2); pick.set("ח2"); pump(1.2)
    ck("a call handled by its own teacher does not come back", banner() == [], banner())
    call("NEW"); pump(1.2); ck("unknown computer: waits for its class", banner() == [] and "NEW" not in log(), (banner(), log()))
    tel("NEW", ["ח2"]); pump(1.2); ck("then shown to its class", banner() == ["NEW"] and "(NEW)" in log(), (banner(), log()))
    pick.set(""); tel("OTHER", ["ח1"], tid="T2"); pump(1.2); ck("no class chosen: all calls are shown", banner() == ["NEW", "OTHER"], banner())

    # מחשב בגרסה ישנה ששולח קריאות בלי הפסקה, כל אחת עם מזהה אחר
    G["sticky_help_active"].clear(); G["active_students"].clear(); pick.set("ח1"); tel("MINE", ["ח1"], False); tel("FREE", [], False)
    def flood(n, tag):
        for i in range(n):
            t = f"{tag}{i}"
            tel("MINE", ["ח1"], tid=t)
            G["handle_incoming"](json.dumps({"type": "student_chat", "msg_id": "HELP-MINE-" + t, "help_ticket_id": t, "computer": "MINE", "student_name": "x", "text": "flood-line"}))
            tel("MINE", ["ח1"], False)
            G["handle_incoming"](json.dumps({"type": "student_chat", "msg_id": "UNHELP-MINE-" + t, "help_ticket_id": "", "computer": "MINE", "student_name": "x", "text": "flood-off"}))
    flood(300, "a"); tel("MINE", ["ח1"], tid="a-last"); pump(1.2)
    ck("flood: no alert", banner() == [], banner())
    ck("flood: one explanation in the log", log().count("בלי הפסקה") == 1 and log().count("flood-line") <= 6, (log().count("בלי הפסקה"), log().count("flood-line")))
    ck("flood: the computer itself stays on the board", "MINE" in G["active_students"] and not G["active_students"]["MINE"]["help_requested"])
    tel("FREE", [], tid="free-2"); pump(1.2); ck("flood: other students still get through", banner() == ["FREE"], banner())
    G["help_mute_until"]["MINE"] = time.time() + 5; flood(10, "b"); ck("flood goes on: the mute is extended", G["help_mute_until"]["MINE"] > time.time() + 200)
    G["help_mute_until"]["MINE"] = 0; G["help_seen"]["MINE"].clear(); tel("MINE", ["ח1"], tid="real"); pump(1.2)
    ck("after the mute a real call is shown", banner() == ["FREE", "MINE"], banner())

    # תלמידים שיצאו מרשת בית הספר לאינטרנט של טלפון
    app.update(); G["active_students"].clear(); G["sticky_help_active"].clear(); sent.clear(); G["MY_TEACHER_IP"] = "10.57.132.254"; G["net_cfg"]["manual"][:] = []
    G["school_nets"].__init__(); pump(.3)
    def net_tel(c, ip, win="שולחן עבודה", lan=False, cls="ח1", thumb=""):
        G["handle_incoming"](json.dumps({"type": "telemetry", "role": "student", "computer": c, "student_name": {"KID": "דני", "FAR": "יוסי"}.get(c, c), "version": "29", "classes": [cls], "net_type": "Wi-Fi",
            "lan_ip": ip, "active_window": win, "thumb_b64": thumb, "ts": time.time()}), ip if lan else None, lane=not lan)
    def off_text():
        return " ".join(str(w.cget("text")) for w in walk(app) if isinstance(w, tk.Label) and "מרשת בית הספר" in str(w.cget("text")) and w.winfo_ismapped())
    def off_btn(t): return next(b for b in walk(app) if isinstance(b, tk.Button) and t in b.cget("text") and b.winfo_ismapped())
    net_tel("FAR", "10.57.137.5"); net_tel("NEAR", "10.57.132.9", lan=True); net_tel("HOME", "192.168.1.7"); pump(1.2)
    ck("another range of the school network is not an alert", off_text() == "", off_text())
    net_tel("NEAR", "172.20.10.4", "Roblox", lan=True); pump(1.2)
    ck("a student who still reaches the teacher is not an alert", off_text() == "", off_text())
    net_tel("KID", "172.20.10.6", "Roblox"); net_tel("OTHER", "172.20.10.7", "Roblox", cls="ח2"); pump(1.2)
    ck("phone network: alert with the name and the app", "דני (Roblox)" in off_text(), off_text())
    ck("another class's student is not in the alert", "OTHER" not in off_text(), off_text())
    net_tel("FAR", "10.185.124.235", "Roblox"); pump(1.2)
    ck("moved from the school network to an unknown one", "יוסי" in off_text() and "HOME" not in off_text(), off_text())
    shot("off_school")
    ck("the alert has no lock button: no control outside the school", not any(isinstance(b, tk.Button) and "נעל אותם" in b.cget("text") and b.winfo_ismapped() for b in walk(off_btn("הבנתי").master)))
    click(*mid(off_btn("הבנתי"))); net_tel("KID", "172.20.10.6", "Roblox"); pump(1.2)
    ck("dismissed alert stays closed", off_text() == "", off_text())
    net_tel("KID", "10.57.137.6"); pump(1.2); net_tel("KID", "172.20.10.6", "Roblox"); pump(1.2)
    ck("back at school and out again: a new alert", "דני" in off_text() and "יוסי" not in off_text(), off_text())
except Exception:
    traceback.print_exc(); ck("no exception", False, traceback.format_exc()[-500:]); shot("error")
print("failed:", fails)
sys.stdout.flush(); os._exit(1 if fails else 0)
