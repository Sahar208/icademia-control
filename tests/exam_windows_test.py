# -*- coding: utf-8 -*-
"""בדיקת מצב מבחן על Windows אמיתי: סוכן התלמיד האמיתי, Edge בקיוסק, ולחיצות עכבר ומקלדת אמיתיות.
רץ ב-GitHub Actions (exam-test.yml). לא להריץ על מחשב עבודה: סוגר דפדפנים ונועל את המסך."""
import ctypes, http.server, json, os, sys, tempfile, threading, time, traceback
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "src"); sys.path.insert(0, SRC)
OUT = os.path.join(HERE, "..", "shots"); os.makedirs(OUT, exist_ok=True)
tmp = tempfile.mkdtemp()
for k in ("LOCALAPPDATA", "APPDATA"): os.environ[k] = tmp
import icad_exam as X
U = ctypes.windll.user32
U.SetProcessDPIAware()
fails = []

def log(kind, name, extra=""):
    print(f"::{'notice' if kind == 'PASS' else 'error'} title={kind}::{name} {extra}".replace("\n", " "), flush=True)
def ck(name, ok, extra=""):
    log("PASS" if ok else "FAIL", name, "" if ok else str(extra)[:600])
    if not ok: fails.append(name)
def shot(name):
    try:
        from PIL import ImageGrab
        im = ImageGrab.grab(); im.save(os.path.join(OUT, name + ".png"))
        if os.environ.get("SHOTS_IN_LOG"):
            import base64, io
            b = io.BytesIO(); im.convert("RGB").resize((im.width * 3 // 4, im.height * 3 // 4)).save(b, "JPEG", quality=45)
            print("SHOT", name, base64.b64encode(b.getvalue()).decode(), flush=True)
    except Exception as e: print("shot", e)
def click(x, y):
    U.SetCursorPos(int(x), int(y)); time.sleep(.15); U.mouse_event(2, 0, 0, 0, 0); time.sleep(.05); U.mouse_event(4, 0, 0, 0, 0)
def wait(fn, t=12):
    end = time.time() + t
    while time.time() < end:
        try:
            v = fn()
            if v: return v
        except Exception: pass
        time.sleep(.2)
    return None

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        host = s.headers["Host"].split(":")[0]
        if s.path == "/go":                                    # כמו hourofcode.com שמפנה ל-hourofai.org
            s.send_response(302); s.send_header("Location", "http://127.0.0.3:8099/exam"); s.end_headers(); return
        if s.path == "/slow": time.sleep(3)
        b = f"""<!doctype html><meta charset=utf-8><title>{host}{s.path}</title><body style="font:22px Arial"><p>{host}{s.path}</p><input id=a>
<p><a id=same href="http://127.0.0.2:8099/word">link</a></p><p><a id=blank target=_blank href="http://127.0.0.2:8099/other">new tab</a></p>
<p><button id=pop onclick="window.open('http://127.0.0.2:8099/slow')">open</button> <button id=win onclick="window.open('http://127.0.0.2:8099/slow?w','','width=1000,height=740')">window</button>
<a id=spa href="/list" onclick="event.preventDefault();history.pushState(0,'','/list')">inner</a></p>""".encode()
        s.send_response(200); s.send_header("Content-Type", "text/html"); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", 8099), H).serve_forever, daemon=True).start()

src = open(os.path.join(SRC, "student_agent.py"), encoding="utf-8").read()
assert src.rstrip().endswith("root.mainloop()")
G = {"__name__": "student", "__file__": os.path.join(SRC, "student_agent.py")}
exec(compile(src.rstrip()[:-len("root.mainloop()")], "student_agent.py", "exec"), G)
root, g = G["root"], G["exam_guard"]
G["is_license_valid"] = lambda: True

def gui(fn, t=10):
    """מריץ בתהליכון של Tk ומחזיר תוצאה."""
    box, ev = [], threading.Event()
    def run():
        try: box.append(fn())
        except Exception as e: box.append(e)
        ev.set()
    root.after(0, run); ev.wait(t)
    return box[0] if box else None
n = [0]
def teacher(**c):
    n[0] += 1; G["handle_incoming"](json.dumps({**c, "cmd_id": f"t{n[0]}", "ts": time.time()}), "127.0.0.9")
def tabs(): return [t for t in json.loads(g._http("/json/list")) if t["type"] == "page"]
def ev(tid, js):
    try: return ev1(tid, js)
    except TimeoutError: print("no answer from the page in 10 s, asking again:", js[:80], flush=True); return ev1(tid, js)      # הדף הוחלף באמצע השאלה
def ev1(tid, js):
    w = X._WS([t for t in tabs() if t["id"] == tid][0]["webSocketDebuggerUrl"])
    try:
        w.sock.settimeout(10)                    # בלי זה דף שהוחלף באמצע תקע את כל הבדיקה עד סוף הזמן
        w.send({"id": 1, "method": "Runtime.evaluate", "params": {"expression": js}})
        while True:
            m = w.recv()
            if m.get("id") == 1: return m["result"]["result"].get("value")
    finally: w.close()
def click_el(tid, sel):
    """לחיצת עכבר אמיתית על רכיב בדף (חלון קיוסק ממלא את המסך)."""
    x, y, r = json.loads(ev(tid, f"(function(){{var b=document.querySelector('{sel}').getBoundingClientRect();return JSON.stringify([screenX+b.x+b.width/2,screenY+b.y+b.height/2,devicePixelRatio])}})()"))
    click(x * r, y * r)
    print("click", sel, x, y, r, "cursor hit:", ev(tid, f"(document.elementFromPoint({x}-screenX,{y}-screenY)||{{}}).id"), flush=True)
def btns(w): return [b for c in w.winfo_children() for b in ([c] if c.winfo_class() == "Button" else btns(c))]
def pill_btn(text):
    def f():
        if G["pill"] is None: return None
        for b in btns(G["pill"]):
            if text in b["text"] and b.winfo_viewable(): return b.winfo_rootx() + b.winfo_width() // 2, b.winfo_rooty() + b.winfo_height() // 2
    return gui(f)
def visible(tid): return ev(tid, "document.visibilityState") == "visible"
def dbg(name):
    """החלונות והלשוניות כרגע – לאבחון."""
    ws = [(h, g._cls(h), g._exe(g._pid(h)), g._big(h), bool(U.IsIconic(h))) for h in g._enum() if g._cls(h) == "Chrome_WidgetWin_1"]
    print("DBG", name, "hwnd", g.hwnd, "windows", ws, "tabs", [(t["id"][:4], t["url"]) for t in tabs()], "main", str(g.main_tab)[:4], "site", g.site_tab, "relaunch", g._relaunches, flush=True)
def req(): return G["build_status_dict"](False)["exam_req"]

def scenario():
    # תגית רגילה: הכפתור מופיע בה, והסתרה באמצע המבחן משאירה תגית קטנה
    teacher(command="START_EXAM", url="http://127.0.0.1:8099/exam", minutes=10)
    ck("full bar shows the request button", wait(lambda: g.main_tab and g.hwnd and pill_btn("בקש אתר"), 40)); time.sleep(3); shot("0-full-bar")
    p = pill_btn("הסתר"); click(*p); time.sleep(1.5)
    ck("hiding the bar during the exam keeps the button", pill_btn("בקש אתר") and not pill_btn("הסתר"))
    teacher(command="EXIT_EXAM"); wait(lambda: not g.active); time.sleep(2)
    # התגית הוסתרה לפני המבחן – המצב שבו התלמיד לא ראה את האפשרות
    ck("bar is hidden before the exam", gui(lambda: G["pill"] is None))
    teacher(command="START_EXAM", url="http://127.0.0.1:8099/exam", minutes=10)
    ck("exam window opened", wait(lambda: g.main_tab and g.hwnd and any("/exam" in t["url"] for t in tabs()), 40), (g.main_tab, g.hwnd))
    time.sleep(3); M = g.main_tab
    ck("only one tab", len(tabs()) == 1, [t["url"] for t in tabs()])
    ck("request button is shown although the bar was hidden", pill_btn("בקש אתר")); shot("1-exam")
    ev(M, "document.getElementById('a').value='ANSWER'")
    click_el(M, "#same")
    ck("blocked link shows a message with a request button", wait(lambda: ev(M, "!!document.querySelector('#icad-ask-yes')"), 5)); time.sleep(.4); shot("2-blocked-link")
    ck("nothing was sent before the student asked", not req())
    click_el(M, "#icad-ask-yes")
    time.sleep(1); print("dialog:", ev(M, "(document.getElementById('icad-ask')||{}).innerText"), "| blocked_url", g.blocked_url, "| binding", ev(M, "typeof window.icadAsk"), "| tab lock alive", g.tab_locks[M].alive(), "| on_ask", bool(g.on_ask), flush=True)
    ck("request reached the student report", wait(lambda: req().get("url") == "http://127.0.0.2:8099/word", 5), req()); shot("3-asked")
    teacher(command="EXAM_SITE_OK", req_ids=[req().get("id"), "other"])
    ck("approved link opened in its own tab", wait(lambda: g.site_tab and visible(g.site_tab[0]) and len(tabs()) == 2, 8), [t["url"] for t in tabs()]); dbg("site just opened"); time.sleep(1); shot("4-site"); dbg("site after 1s")
    p = pill_btn("למבחן"); ck("back button is shown", p)
    if p: click(*p)
    for i in range(5): time.sleep(.3); print("DBG back", p, "left_site", g._left_site, "queue", g._goto.qsize(), "exam", ev(M, "document.visibilityState+' '+document.hasFocus()"), "site", ev(g.site_tab[0], "document.visibilityState+' '+document.hasFocus()"), flush=True)
    shot("4b-after-back")
    ck("real click on the back button returns to the exam", wait(lambda: visible(M), 5))
    ck("answers kept", ev(M, "document.getElementById('a').value") == "ANSWER")
    dbg("back in exam"); time.sleep(3); dbg("3s later")
    click_el(M, "#blank")
    for i in range(6): dbg("after new-tab click"); time.sleep(.25)
    ck("new-tab link: message in the exam page", wait(lambda: visible(M) and len(tabs()) == 2 and ev(M, "!!document.querySelector('#icad-ask-yes')"), 8), [t["url"] for t in tabs()]); shot("5-new-tab-link")
    click_el(M, "#icad-ask-yes"); wait(lambda: req(), 5)
    teacher(command="EXAM_SITE_DENY", req_id=req().get("id"))
    ck("declined: student is told, nothing opens", wait(lambda: not req() and gui(lambda: any(w.winfo_exists() for w in G["msg_wins"].values())) is True, 5) and len(tabs()) == 2); time.sleep(.5); shot("6-declined")
    gui(lambda: [w.destroy() for w in G["msg_wins"].values()]); time.sleep(5)
    teacher(command="EXAM_SITE_ALLOW", url="http://127.0.0.2:8099/other"); time.sleep(1.5)
    ck("allowed for everyone: nothing jumps", visible(M))
    click_el(M, "#blank")
    ck("allowed for everyone: the link now works", wait(lambda: any(t["url"].endswith("/other") and visible(t["id"]) for t in tabs()), 8), [t["url"] for t in tabs()])
    teacher(command="EXIT_EXAM"); wait(lambda: not g.active); time.sleep(2)
    # כתובת שמפנה לאתר אחר, וכל הדרכים שבהן דף פותח קישור
    teacher(command="START_EXAM", url="http://127.0.0.1:8099/go", minutes=10)
    ck("redirected exam opened", wait(lambda: g.main_tab and g.hwnd and any(t["url"].startswith("http://127.0.0.3") for t in tabs()), 40)); time.sleep(3); M = g.main_tab
    time.sleep(2); ck("redirected exam stays in one tab", M and g.main_tab == M and len(tabs()) == 1, [t["url"] for t in tabs()])
    ev(M, "document.getElementById('a').value='ANSWER';window.onbeforeunload=function(e){e.preventDefault();return 'x'}")
    for sel, want in (("#same", "2:8099/word"), ("#blank", "2:8099/other"), ("#spa", "3:8099/list"), ("#pop", "2:8099/slow"), ("#win", "2:8099/slow?w")):
        click_el(M, sel)
        ck(f"{sel}: ask window appears", wait(lambda: visible(M) and ev(M, "!!document.querySelector('#icad-ask-yes')"), 8), [t["url"] for t in tabs()]); time.sleep(1.5); shot("8-" + sel[1:])
        if ev(M, "!!document.querySelector('#icad-ask-yes')"): click_el(M, "#icad-ask-yes")
        ck(f"{sel}: teacher gets this link", wait(lambda: req().get("url", "").endswith(want), 5), req())
        ck(f"{sel}: only the exam tab, answers kept", wait(lambda: len(tabs()) == 1, 4) and ev(M, "document.getElementById('a').value") == "ANSWER", [t["url"] for t in tabs()]); time.sleep(4)
    teacher(command="EXAM_SITE_OK", req_id=req().get("id"))
    ck("approval moves the student to the link", wait(lambda: g.site_tab and visible(g.site_tab[0]) and "/slow" in ev(g.site_tab[0], "location.href"), 12), [t["url"] for t in tabs()]); shot("9-approved")
    teacher(command="EXIT_EXAM")
    ck("exam ended and the bar is hidden again", wait(lambda: not g.active and gui(lambda: G["pill"] is None), 10)); shot("7-after")

def hebrew_paste():
    import tkinter as tk
    box = {}
    def mk():
        w = tk.Toplevel(root); w.geometry("400x80+200+200"); w.attributes("-topmost", True)
        e = tk.Entry(w, width=40); e.pack(pady=20); e.insert(0, "https://forms.gle/"); e.select_range(0, "end"); w.update(); box.update(w=w, e=e)
        root.clipboard_clear(); root.clipboard_append("https://forms.gle/AbC123"); root.update()
        return e.winfo_rootx() + 60, e.winfo_rooty() + 8
    x, y = gui(mk); time.sleep(.5); click(x, y); time.sleep(.3)
    hkl = gui(lambda: U.LoadKeyboardLayoutW("0000040d", 1)); time.sleep(.5)
    gui(lambda: (box["e"].focus_force(), box["e"].select_range(0, "end"))); time.sleep(.3)
    keys = []; gui(lambda: box["e"].bind("<KeyPress>", lambda ev_: keys.append((ev_.keysym, ev_.keycode)), add="+"))
    for vk, up in ((0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2)): U.keybd_event(vk, 0, up, 0); time.sleep(.05)
    time.sleep(.6); v = gui(lambda: box["e"].get())
    print("layout", hkl, "keys", keys)
    ck("Ctrl+V with a Hebrew keyboard replaces the address", v == "https://forms.gle/AbC123", (v, keys)); gui(lambda: box["w"].destroy())

def drive():
    try:
        time.sleep(2); hebrew_paste(); scenario()
    except Exception:
        ck("scenario finished", False, traceback.format_exc()); shot("error")
    finally:
        try: g.stop("test")
        except Exception: pass
        print("FAILED:" if fails else "ALL PASSED", fails, flush=True)
        os._exit(1 if fails else 0)

threading.Thread(target=drive, daemon=True).start()
root.mainloop()
