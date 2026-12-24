# -*- coding: utf-8 -*-
"""
icad_exam – נעילת מבחן אמיתית (Windows).  שכבות הגנה:
  1. Hook מקלדת ברמה נמוכה: חוסם Win, Alt+Tab, Alt+F4, Ctrl+W/T/N, F11/F12, Ctrl+Shift+Esc ועוד
  2. מדיניות משתמש ברישום: ביטול Task Manager / נעילת תחנה / Logoff (נשחזר בסיום, גם אחרי קריסה/אתחול)
  3. שמירת מצב לדיסק – אם התלמיד מאתחל את המחשב, המבחן ממשיך מיד עם עליית הסוכן
  4. Edge בפרופיל ייעודי + פורט דיבוג מקומי: כל לשונית שמחוץ לדומיינים המותרים נסגרת אוטומטית
     + נעילה על דף המבחן: כל ניווט לדף אחר (קישור, הפניה ב-JS, גם באותו אתר) נעצר לפני שהוא קורה – התלמיד נשאר בדף והתשובות נשמרות
  5. שומר חלונות: כל חלון אחר ממוזער, חלונות דפדפן נוספים נסגרים, חלון המבחן תמיד בחזית ו-TOPMOST
  6. מגבלת זמן (שחרור אוטומטי) – כדי שמבחן לא יישאר תקוע אם נפלה הרשת
"""
import ctypes, json, os, queue, re, shutil, socket, subprocess, threading, time, urllib.parse, urllib.request

try:
    import ctypes.wintypes as wt
except Exception:
    wt = None
try:
    import winreg
except Exception:
    winreg = None

NO_WIN = 0x08000000
IS_WIN = hasattr(ctypes, "WinDLL") and wt is not None

# ---------------------------------------------------------------------
#  רשימת הדומיינים המותרים (לוגיקה טהורה – נבדקת גם מחוץ ל-Windows)
# ---------------------------------------------------------------------
GOOGLE_SUFFIXES = ("google.com", "forms.gle", "gstatic.com", "googleusercontent.com", "googleapis.com",
                   "recaptcha.net", "gvt1.com", "goo.gl")
_SECOND = {"co", "org", "gov", "ac", "net", "muni", "k12", "edu", "com"}

def registrable(host):
    parts = host.split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _SECOND:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host

def build_allow(url, extra=""):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    allow = set()
    if host:
        allow.add(registrable(host))
    if any(host == g or host.endswith("." + g) for g in GOOGLE_SUFFIXES):
        allow.update(GOOGLE_SUFFIXES)
    for e in re.split(r"[,\s;]+", extra or ""):
        e = e.strip().lower()
        if not e:
            continue
        if "//" in e:
            e = urllib.parse.urlparse(e).hostname or ""
        e = e.lstrip("*.").split("/")[0]
        if e:
            allow.add(e)
    return allow

def url_allowed(url, allow):
    u = (url or "").strip().lower()
    if u == "about:blank" or u.startswith("chrome-error://"):
        return True
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("http", "https"):
        return False
    h = p.hostname or ""
    return any(h == s or h.endswith("." + s) for s in allow)

# ---------------------------------------------------------------------
#  נעילה על דף המבחן עצמו (לוגיקה טהורה)
#  במבחן התלמיד נשאר על דף המבחן: קישור לדף אחר – גם באותו אתר – פשוט לא עובד.
#  מותר: דף המבחן (כולל שליחה / עמוד הבא שלו), כניסה לחשבון, והדומיינים הנוספים שהמורה אישר.
# ---------------------------------------------------------------------
LOGIN_GOOGLE = ("accounts.google.com", "accounts.youtube.com")
LOGIN_MS = ("login.microsoftonline.com", "login.microsoft.com", "login.live.com")
MS_SUFFIXES = ("office.com", "microsoft.com", "office365.com", "sharepoint.com", "live.com")
_DOC_ID = re.compile(r"/(?:u/\d+/)?d/(?:e/)?([\w-]{10,})")

def _host(p):
    h = (p.hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def page_key(url):
    """מזהה 'הדף': מארח + נתיב (בלי ?query ו-#). בגוגל דוקס/טפסים – מזהה המסמך,
    כך שמילוי, 'הבא', שליחה וצפייה בציון של אותו טופס נחשבים אותו דף."""
    p = urllib.parse.urlparse((url or "").strip())
    h = _host(p)
    path = p.path or "/"
    if h == "docs.google.com":
        m = _DOC_ID.search(path)
        if m:
            return h, "id:" + m.group(1)
    return h, (path.rstrip("/") or "/")

def unwrap_link(url):
    """קישורים בטפסים ובמסמכים של גוגל עוברים דרך google.com/url?q=<היעד>. מחזיר את היעד עצמו,
    כדי שהאישור יחול עליו ולא על דף ההפניה (שממנו אפשר להגיע לכל אתר)."""
    for _ in range(3):
        p = urllib.parse.urlparse(url or "")
        if not (_host(p) == "google.com" and p.path == "/url"):
            break
        q = urllib.parse.parse_qs(p.query)
        dest = (q.get("q") or q.get("url") or [""])[0]
        if not dest.lower().startswith(("http://", "https://")):
            break
        url = dest
    return url

def extra_domains(extra=""):
    out = set()
    for e in re.split(r"[,\s;]+", extra or ""):
        e = e.strip().lower()
        if not e:
            continue
        if "//" in e:
            e = urllib.parse.urlparse(e).hostname or ""
        e = e.lstrip("*.").split("/")[0]
        if e.startswith("www."):
            e = e[4:]
        if e:
            out.add(e)
    return out

class PageLock:
    def __init__(self, url, extra="", whole_site=False):
        self.anchors = set()
        self.whole_site = whole_site           # כתובת ראשית: True = כל האתר (אתר שהמורה אישר), False = רק הדף הראשי (המבחן עצמו)
        self.extra = extra_domains(extra)
        self.login = set()
        self.on_block = None                   # נקרא עם כתובת הקישור שנחסם; מחזיר True אם הקישור נפתח בלשונית נפרדת
        self.on_ask = None                     # נקרא כשהתלמיד לוחץ "בקש מהמורה" על הקישור האחרון שנחסם
        self.add_anchor(url)

    def add_anchor(self, url):
        p = urllib.parse.urlparse((url or "").strip())
        if p.scheme not in ("http", "https") or not p.hostname:
            return
        self.anchors.add(page_key(url))
        h = _host(p)
        if any(h == g or h.endswith("." + g) for g in GOOGLE_SUFFIXES):
            self.login.update(LOGIN_GOOGLE)
        if any(h == m or h.endswith("." + m) for m in MS_SUFFIXES):
            self.login.update(LOGIN_MS)

    def allowed(self, url):
        u = (url or "").strip()
        if u.lower().startswith("about:blank"):
            return True
        p = urllib.parse.urlparse(u)
        if p.scheme.lower() not in ("http", "https"):
            return False
        h = _host(p)
        if any(h == s or h.endswith("." + s) for s in self.extra):
            return True
        if h in self.login:
            return True
        kh, kp = page_key(u)
        for ah, ap in self.anchors:
            if kh != ah:
                continue
            if kp == ap:
                return True
            if not ap.startswith("id:") and not kp.startswith("id:") and kp.startswith(ap.rstrip("/") + "/") \
                    and (ap != "/" or self.whole_site):
                return True                                   # עמוד-בן של דף המבחן (מבחן בכמה עמודים)
        return False

# ---------------------------------------------------------------------
#  לקוח DevTools מינימלי (WebSocket בספרייה הסטנדרטית בלבד)
# ---------------------------------------------------------------------
class _WS:
    def __init__(self, ws_url, timeout=3.0):
        import base64
        p = urllib.parse.urlparse(ws_url)
        self.sock = socket.create_connection((p.hostname, p.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n") % (p.path or "/", p.hostname, p.port or 80, key)
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(4096)
            if not c:
                raise IOError("ws handshake")
            head += c
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise IOError("ws handshake refused")
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(None)
        self.lock = threading.Lock()

    def _read(self, n):
        while len(self.buf) < n:
            c = self.sock.recv(65536)
            if not c:
                raise IOError("ws closed")
            self.buf += c
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, op, data):
        import struct
        hdr = bytearray([0x80 | op])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126); hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127); hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self.lock:
            self.sock.sendall(bytes(hdr) + body)

    def send(self, obj):
        self._frame(0x1, json.dumps(obj).encode("utf-8"))

    def recv(self):
        import struct
        msg = b""
        while True:
            b1, b2 = self._read(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                raise IOError("ws closed")
            if op == 0x9:
                self._frame(0xA, data)
                continue
            if op in (0x0, 0x1, 0x2):
                msg += data
                if b1 & 0x80:
                    return json.loads(msg.decode("utf-8", "ignore"))

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

_TOAST_JS = r"""(function(){try{var d=document.getElementById('icad-blk');if(!d){d=document.createElement('div');d.id='icad-blk';
d.style.cssText='position:fixed;top:18px;left:50%;transform:translateX(-50%);z-index:2147483647;background:#b91c1c;color:#fff;'+
'font:bold 16px Segoe UI,Arial;padding:10px 22px;border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.3);direction:rtl;pointer-events:none';
(document.body||document.documentElement).appendChild(d);}d.textContent='🔒 מצב מבחן: אי אפשר לצאת מדף המבחן';d.style.display='block';
clearTimeout(window.__icadT);window.__icadT=setTimeout(function(){d.style.display='none';},2500);}catch(e){}})()"""

# חלון בתוך דף המבחן כשהתלמיד לוחץ על קישור חסום: הסבר + כפתור "בקש מהמורה". הלחיצה חוזרת אלינו דרך icadAsk (Runtime.addBinding)
_ASK_JS = r"""(function(link){try{var o=document.getElementById('icad-ask');if(o)o.remove();
o=document.createElement('dialog');o.id='icad-ask';o.onclose=function(){o.remove();};
o.style.cssText='position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;padding:0;border:0;z-index:2147483647;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;direction:rtl;font-family:Segoe UI,Arial';
function el(t,css,txt){var e=document.createElement(t);e.style.cssText=css;if(txt)e.textContent=txt;return e;}
var b=el('div','background:#fff;color:#0f172a;border-radius:14px;padding:24px 28px;width:min(440px,86vw);text-align:center;box-shadow:0 12px 40px rgba(0,0,0,.35)');
var h=el('div','font-size:20px;font-weight:700;margin-bottom:8px','🔒 הקישור הזה לא מותר במבחן');
var m=el('div','font-size:15px;line-height:1.5;color:#334155','אפשר לבקש מהמורה לפתוח אותו. המבחן נשאר פתוח והתשובות לא נמחקות.');
var u=el('div','font-size:13px;color:#0369a1;direction:ltr;margin:10px 0 18px;max-height:3.2em;overflow:hidden;word-break:break-all',link);
var btn='border:0;border-radius:8px;padding:10px 20px;font-size:15px;font-weight:700;cursor:pointer;margin:0 5px;font-family:inherit;';
var a=el('button',btn+'background:#7e22ce;color:#fff','בקש מהמורה');a.id='icad-ask-yes';a.type='button';
var c=el('button',btn+'background:#e2e8f0;color:#334155','ביטול');c.type='button';
var row=el('div','');row.append(a,c);b.append(h,m,u,row);o.append(b);
c.onclick=function(){o.remove();};
a.onclick=function(){try{window.icadAsk('ask');}catch(e){}
h.textContent='✓ הבקשה נשלחה למורה';m.textContent='אפשר להמשיך במבחן. אם המורה יאשר, הקישור ייפתח מעצמו.';a.remove();c.textContent='חזרה למבחן';
setTimeout(function(){o.remove();},4000);};
(document.body||document.documentElement).append(o);try{o.showModal();}catch(e){}a.focus();}catch(e){}})(%s)"""

# תופס לחיצה על קישור לפני שהדף או הדפדפן מגיבים לה: בלי לשונית חדשה, בלי "לעזוב את האתר?" ובלי מעבר פנימי של הדף.
# הקישור נשלח אלינו (icadLink); אם הוא מותר, __icadGo מבצע את אותה לחיצה שוב. בתוך מסגרת – רק קישורים שיוצאים ממנה.
_LINK_JS = r"""(function(){if(window.__icadGo)return;var held=null,pass=false;
window.__icadGo=function(){var a=held;held=null;if(a){pass=true;try{a.click();}finally{pass=false;}}};
function on(e){if(pass||e.button>1||!window.icadLink)return;
var a=e.composedPath().find(function(n){return n.tagName&&/^(a|area)$/i.test(n.tagName)&&n.href;});if(!a)return;
var u;try{u=new URL(a.href.baseVal===undefined?a.href:a.href.baseVal,document.baseURI);}catch(x){return;}
if(!/^https?:$/.test(u.protocol))return;
var out=e.button===1||e.ctrlKey||e.shiftKey||e.metaKey||/^_(blank|top|parent)$/i.test(a.target||'');
if(window!==window.top&&!out)return;
if(window===window.top&&u.href.split('#')[0]===location.href.split('#')[0])return;
e.preventDefault();e.stopImmediatePropagation();held=e.button===1?null:a;window.icadLink(u.href);}
window.addEventListener('click',on,true);window.addEventListener('auxclick',on,true);})()"""

class TabLock:
    """מחובר ללשונית אחת דרך DevTools ועוצר כל ניווט של הדף הראשי שיוצא מדף המבחן.
    הניווט נענה ב-204 (No Content) – הדפדפן נשאר על הדף הנוכחי, והתשובות שהתלמיד כבר מילא לא נמחקות."""

    def __init__(self, ws_url, target_id, lock):
        self.ws_url = ws_url
        self.target_id = target_id
        self.lock = lock
        self.ws = None
        self.ready = threading.Event()
        self.blocked = 0
        self.popup = False                     # לשונית שנפתחה מקישור: לא מציגים בה הודעה, היא נסגרת וההודעה עולה בדף המבחן
        self.opened = ("", 0.0)                # הכתובת האחרונה שהדף הזה פתח בלשונית חדשה (window.open), ומתי
        self.pending = ""                      # הקישור שנחסם בלשונית כזו
        self._ok_net = set()
        self._ok_req = set()
        self._id = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def alive(self):
        return self.thread.is_alive()

    def _send(self, method, params=None):
        self._id += 1
        self.ws.send({"id": self._id, "method": method, "params": params or {}})

    def _run(self):
        try:
            self.ws = _WS(self.ws_url)
            self._send("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]})
            self._send("Page.enable")
            self._send("Runtime.enable")                              # בלי זה icadLink נעלם בטעינת הדף
            self._send("Runtime.addBinding", {"name": "icadLink"})
            self._send("Page.addScriptToEvaluateOnNewDocument", {"source": _LINK_JS})
            self._send("Runtime.evaluate", {"expression": _LINK_JS})
            self.ready.set()
            while True:
                m = self.ws.recv()
                if m.get("method") == "Fetch.requestPaused":
                    self._paused(m.get("params") or {})
                elif m.get("method") == "Page.windowOpen":
                    u = str((m.get("params") or {}).get("url") or "")
                    if u.lower().startswith(("http://", "https://")):
                        self.opened = (u, time.time())
                elif m.get("method") == "Runtime.bindingCalled":
                    b = m.get("params") or {}
                    if b.get("name") == "icadLink":
                        self._clicked(str(b.get("payload") or ""), b.get("executionContextId"))
                    elif self.lock.on_ask:
                        self.lock.on_ask()
        except Exception:
            pass
        finally:
            self.ready.set()
            if self.ws:
                self.ws.close()

    def show_ask(self, url):
        """מציג לתלמיד שהקישור חסום ושאפשר לבקש אותו מהמורה."""
        if self.ws:
            self._send("Runtime.removeBinding", {"name": "icadAsk"})      # החיבור נעלם בכל טעינה של הדף, לכן מתקינים אותו מחדש בכל הצגה
            self._send("Runtime.addBinding", {"name": "icadAsk"})
            self._send("Runtime.evaluate", {"expression": _ASK_JS % json.dumps(url[:500])})

    def navigate(self, url):
        if self.ws:
            self._send("Page.navigate", {"url": url})

    def _clicked(self, url, ctx):
        """התלמיד לחץ על קישור. מותר – הלחיצה מתבצעת; אחרת הדף לא זז ועולה חלון הבקשה."""
        if self.lock.allowed(url):
            self._send("Runtime.evaluate", {"expression": "window.__icadGo&&window.__icadGo()", "contextId": ctx, "userGesture": True})
        elif url.lower().startswith(("http://", "https://")):
            self.blocked += 1
            self._refuse(url)

    def _refuse(self, url):
        if self.popup:
            self.pending = url
        elif self.lock.on_block and self.lock.on_block(url):
            pass                                                      # נפתח בלשונית נפרדת
        elif self.lock.on_ask:
            self.show_ask(unwrap_link(url))
        else:
            self._send("Runtime.evaluate", {"expression": _TOAST_JS})

    def _paused(self, p):
        rid = p.get("requestId")
        url = (p.get("request") or {}).get("url", "")
        net = p.get("networkId")
        main = p.get("frameId") == self.target_id
        ok = (not main) or self.lock.allowed(url)
        if not ok and ((net and net in self._ok_net) or p.get("redirectedRequestId") in self._ok_req):
            ok = True                                  # הפניה (redirect) של ניווט מותר, למשל forms.gle → טופס / כניסה לחשבון
            self.lock.add_anchor(url)
        if ok:
            if main:
                if net:
                    self._ok_net.add(net)
                self._ok_req.add(rid)
                if len(self._ok_req) > 500:
                    self._ok_net.clear(); self._ok_req.clear()
            self._send("Fetch.continueRequest", {"requestId": rid})
        else:
            self.blocked += 1
            self._send("Fetch.fulfillRequest", {"requestId": rid, "responseCode": 204, "responseHeaders": [], "body": ""})
            if (p.get("request") or {}).get("method", "GET") == "GET" and url.lower().startswith(("http://", "https://")):
                self._refuse(url)                                     # רק קישור; שליחת טופס (POST) לא נפתחת מחדש
            else:
                self._send("Runtime.evaluate", {"expression": _TOAST_JS})

    def close(self):
        if self.ws:
            self.ws.close()

# ---------------------------------------------------------------------
#  חסימת מקשים (לוגיקה טהורה)
# ---------------------------------------------------------------------
def key_blocked(vk, alt, ctrl, shift):
    if vk in (0x5B, 0x5C, 0x5D, 0x7A, 0x7B, 0x2C):          # Win, Win, Apps, F11, F12, PrintScreen
        return True
    if alt and vk in (0x09, 0x1B, 0x73, 0x20, 0x24):         # Alt+Tab / Esc / F4 / Space / Home
        return True
    if ctrl and alt and vk == 0x09:                           # Ctrl+Alt+Tab
        return True
    if ctrl and vk in (0x1B, 0x57, 0x73, 0x54, 0x4E, 0x4C, 0x45, 0x4B, 0x4F, 0x55, 0x48, 0x4A, 0x09, 0x21, 0x22, 0x53, 0x50):
        return True                                           # Esc W F4 T N L E K O U H J Tab PgUp PgDn S P
    if ctrl and shift and vk in (0x1B, 0x4E, 0x49, 0x4A, 0x43, 0x2E, 0x54, 0x42, 0x4F, 0x4D, 0x44, 0x57):
        return True                                           # Esc N I J C Del T B O M D W
    return False

# ---------------------------------------------------------------------
#  WinAPI
# ---------------------------------------------------------------------
if IS_WIN:
    U = ctypes.WinDLL("user32", use_last_error=True)
    K = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        DWM = ctypes.WinDLL("dwmapi")
    except Exception:
        DWM = None
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)

    class KBDLL(ctypes.Structure):
        _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    U.GetForegroundWindow.restype = wt.HWND
    U.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    U.FindWindowW.restype = wt.HWND
    U.SetForegroundWindow.argtypes = [wt.HWND]
    U.BringWindowToTop.argtypes = [wt.HWND]
    U.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    U.IsWindow.argtypes = [wt.HWND]
    U.IsWindowVisible.argtypes = [wt.HWND]
    U.IsIconic.argtypes = [wt.HWND]
    U.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    U.GetWindowThreadProcessId.restype = wt.DWORD
    U.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    U.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    U.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    U.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
    U.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    U.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
    U.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
    U.SetWindowsHookExW.restype = wt.HHOOK
    U.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    U.CallNextHookEx.restype = ctypes.c_ssize_t
    U.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
    U.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    U.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
    U.GetAsyncKeyState.argtypes = [ctypes.c_int]
    U.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPCWSTR, wt.UINT, wt.UINT, ctypes.c_void_p]
    U.GetSystemMetrics.argtypes = [ctypes.c_int]
    K.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    K.GetModuleHandleW.restype = wt.HMODULE
    K.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    K.OpenProcess.restype = wt.HANDLE
    K.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    K.CloseHandle.argtypes = [wt.HANDLE]
    K.GetCurrentThreadId.restype = wt.DWORD

SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow"}
BROWSER_EXES = ("msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe")

def lock_key_blocked(vk, alt, ctrl, shift):
    """חסימה קלה למסך 'החשך' (LOCK): רק יציאה/מעבר חלונות – ההקלדה בשדה ה-SOS נשארת תקינה."""
    if vk in (0x5B, 0x5C, 0x5D):
        return True
    if alt and vk in (0x09, 0x1B, 0x73, 0x20):
        return True
    if ctrl and vk == 0x1B:
        return True
    if ctrl and shift and vk == 0x1B:
        return True
    return False

WM_REHOOK = 0x8000 + 7

class KeyHook:
    def __init__(self, is_active, blocker=None):
        self.blocker = blocker or key_blocked
        self.is_active = is_active
        self.thread = None
        self.tid = 0
        self.hook = None
        self._proc = None
        self.ready = threading.Event()

    def alive(self):
        return self.thread is not None and self.thread.is_alive() and self.hook is not None

    def start(self):
        if not IS_WIN or self.alive():
            return
        self.ready.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(3)

    def _run(self):
        self.tid = K.GetCurrentThreadId()

        def proc(nCode, wParam, lParam):
            try:
                if nCode == 0 and self.is_active():
                    k = ctypes.cast(lParam, ctypes.POINTER(KBDLL)).contents
                    if not (k.flags & 0x10):                      # מתעלם מקלט "מוזרק" (שלנו)
                        alt = bool(k.flags & 0x20)
                        ctrl = bool(U.GetAsyncKeyState(0x11) & 0x8000)
                        shift = bool(U.GetAsyncKeyState(0x10) & 0x8000)
                        if self.blocker(k.vkCode, alt, ctrl, shift):
                            return 1
            except Exception:
                pass
            return U.CallNextHookEx(None, nCode, wParam, lParam)

        self._proc = HOOKPROC(proc)
        self.hook = U.SetWindowsHookExW(13, self._proc, K.GetModuleHandleW(None), 0)
        self.ready.set()
        msg = wt.MSG()
        while U.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_REHOOK:                          # קודם החדשה ואז הישנה: אין רגע בלי חסימה
                new = U.SetWindowsHookExW(13, self._proc, K.GetModuleHandleW(None), 0)
                if new:
                    old, self.hook = self.hook, new
                    if old:
                        U.UnhookWindowsHookEx(old)
        if self.hook:
            U.UnhookWindowsHookEx(self.hook)
            self.hook = None

    def refresh(self):
        """Windows מסיר חסימת מקשים בשקט אם המחשב היה עמוס לרגע, ואין דרך לדעת. לכן מתקינים אותה מחדש מדי פעם."""
        if IS_WIN and self.alive() and self.tid:
            U.PostThreadMessageW(self.tid, WM_REHOOK, 0, 0)
        else:
            self.start()

    def stop(self):
        if IS_WIN and self.tid:
            U.PostThreadMessageW(self.tid, 0x12, 0, 0)            # WM_QUIT
            self.tid = 0

# ---------------------------------------------------------------------
#  מדיניות רישום (עם שחזור)
# ---------------------------------------------------------------------
_SYS = r"Software\Microsoft\Windows\CurrentVersion\Policies\System"
_EXP = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
_SER = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize"
# NoClose = בלי כיבוי / הפעלה מחדש בתפריט התחל, ב-Alt+F4 ובמסך Ctrl+Alt+Del. NoRun = בלי חלון "הפעלה" (Win+R).
# StartupDelayInMSec = אחרי הפעלה מחדש באמצע נעילה, Windows מפעיל את הסוכן מיד ולא אחרי השהיה.
POLICIES = [(_SYS, "DisableTaskMgr", 1), (_SYS, "DisableLockWorkstation", 1), (_SYS, "DisableChangePassword", 1),
            (_EXP, "NoLogoff", 1), (_EXP, "NoClose", 1), (_EXP, "NoRun", 1), (_SER, "StartupDelayInMSec", 0)]
_BACKUP = r"Software\iCademiA"                              # הערכים המקוריים. לא בתיקיית הסוכן: התקנה/הסרה מוחקות אותה
_BACKUP_NAME = "PolicyBackup"

def _reg_get(path, name):
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ)
        try:
            return winreg.QueryValueEx(k, name)[0]
        finally:
            winreg.CloseKey(k)
    except Exception:
        return None

def _reg_set(path, name, val):
    k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, int(val))
    finally:
        winreg.CloseKey(k)

def _reg_del(path, name):
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(k, name)
        finally:
            winreg.CloseKey(k)
    except Exception:
        pass

def _find_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(p):
                return p
    return shutil.which("msedge")

BROWSER_PATHS = {
    "edge": (r"Microsoft\Edge\Application\msedge.exe",),
    "chrome": (r"Google\Chrome\Application\chrome.exe",),
    "firefox": (r"Mozilla Firefox\firefox.exe",),
}
BROWSER_CMD = {"edge": "msedge", "chrome": "chrome", "firefox": "firefox"}

def find_browser(name):
    """נתיב לדפדפן שנבחר (edge / chrome / firefox), או None אם לא מותקן."""
    name = (name or "").lower()
    if name == "edge":
        return _find_edge()
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        for rel in BROWSER_PATHS.get(name, ()):
            if base and os.path.exists(os.path.join(base, rel)):
                return os.path.join(base, rel)
    return shutil.which(BROWSER_CMD.get(name, "")) if name in BROWSER_CMD else None

def open_url_in(url, browser=""):
    """פותח קישור בדפדפן שהמורה בחר; בלי בחירה / דפדפן לא מותקן – בדפדפן ברירת המחדל."""
    exe = find_browser(browser) if browser else None
    if exe:
        try:
            subprocess.Popen([exe, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            pass
    import webbrowser
    webbrowser.open(url)
    return False

def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p

# ---------------------------------------------------------------------
#  ExamGuard
# ---------------------------------------------------------------------
def set_taskbar(visible):
    """מסתיר/מציג את סרגל המשימות בכל המסכים."""
    if not IS_WIN:
        return
    def cb(h, l):
        buf = ctypes.create_unicode_buffer(64)
        U.GetClassNameW(h, buf, 64)
        if buf.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd") and bool(U.IsWindowVisible(h)) != visible:
            U.ShowWindow(h, 5 if visible else 0)
        return True
    try:
        U.EnumWindows(WNDENUMPROC(cb), 0)
    except Exception:
        pass

def force_foreground(h):
    try:
        if U.IsIconic(h):
            U.ShowWindow(h, 9)
        fg = U.GetForegroundWindow()
        cur = K.GetCurrentThreadId()
        fg_tid = U.GetWindowThreadProcessId(fg, None) if fg else 0
        attach = bool(fg_tid) and fg_tid != cur
        if attach:
            U.AttachThreadInput(cur, fg_tid, True)
        try:
            U.SetWindowPos(h, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)   # TOPMOST|NOSIZE|NOMOVE|SHOWWINDOW
            U.BringWindowToTop(h)
            U.SetForegroundWindow(h)
        finally:
            if attach:
                U.AttachThreadInput(cur, fg_tid, False)
    except Exception:
        pass

class LockGuard:
    """שומר על מסך 'החשך'. תצוגת המשימות (גם מהחלקה של כמה אצבעות במשטח המגע, שחסימת מקשים לא רואה) ותפריט התחל
    נפתחים מעל כל חלון ומביאים איתם את סרגל המשימות. לכן הסרגל מוסתר, וכל חלון אחר שקיבל את הפוקוס מאבד אותו מיד."""
    def __init__(self):
        self._stop = None

    def start(self, hwnd):
        self.stop()
        if IS_WIN:
            self._stop = threading.Event()
            threading.Thread(target=self._loop, args=(hwnd, self._stop), daemon=True).start()

    def stop(self):
        if self._stop is not None:
            self._stop.set()
            self._stop = None
            set_taskbar(True)

    def _loop(self, hwnd, stop):
        n = lost = 0
        while not stop.is_set():
            try:
                if n % 10 == 0:
                    set_taskbar(False)
                fg = U.GetForegroundWindow()
                pid = wt.DWORD(0)
                if fg:
                    U.GetWindowThreadProcessId(fg, ctypes.byref(pid))
                if fg and pid.value != os.getpid():
                    set_taskbar(False)
                    lost += 1
                    if lost % 3 == 0:                                # לא נסגר מהחלפת פוקוס – גם Esc
                        U.keybd_event(0x1B, 0, 0, 0)
                        U.keybd_event(0x1B, 0, 2, 0)
                    force_foreground(hwnd)
                else:
                    lost = 0
            except Exception:
                pass
            n += 1
            stop.wait(0.08)
        if self._stop is None:                                       # נעצר באמצע סיבוב: לא להשאיר את הסרגל מוסתר
            set_taskbar(True)

class Policies:
    """הגבלות Windows בזמן נעילה או מבחן. משותף לשניהם: מוסרות רק כשאף אחד מהם לא פעיל.
    הערכים המקוריים נשמרים ברישום של אותו משתמש, כך שגם אחרי כיבוי, קריסה או התקנה מחדש אפשר לשחזר."""
    def __init__(self):
        self.holders = set()
        self._lock = threading.Lock()

    def _backup(self):
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BACKUP, 0, winreg.KEY_READ)
            try:
                d = json.loads(winreg.QueryValueEx(k, _BACKUP_NAME)[0])
            finally:
                winreg.CloseKey(k)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def acquire(self, who, legacy=None):
        """legacy = ערכים מקוריים שגרסה ישנה שמרה בקובץ המבחן."""
        if winreg is None:
            return
        with self._lock:
            self.holders.add(who)
            old = self._backup()
            for key, v in (legacy or {}).items():
                old.setdefault(key, v)
            for p, n, _ in POLICIES:                                # רק מה שעוד לא נשמר (לא אחרי קריסה)
                if f"{p}|{n}" not in old:
                    old[f"{p}|{n}"] = _reg_get(p, n)
            try:
                k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _BACKUP, 0, winreg.KEY_SET_VALUE)
                try:
                    winreg.SetValueEx(k, _BACKUP_NAME, 0, winreg.REG_SZ, json.dumps(old))
                finally:
                    winreg.CloseKey(k)
            except Exception:
                return                                              # בלי גיבוי אין איך לשחזר – לא נוגעים
            for p, n, v in POLICIES:
                try:
                    _reg_set(p, n, v)
                except Exception:
                    pass
        self._notify()

    def release(self, who=None):
        """who=None: רק ניקוי של הגבלות שנשארו מהרצה קודמת."""
        if winreg is None:
            return
        with self._lock:
            self.holders.discard(who)
            old = self._backup()
            if self.holders or not old:
                return
            failed = False
            for key, v in old.items():
                p, n = key.rsplit("|", 1)
                try:
                    if v is None:
                        _reg_del(p, n)
                        failed = failed or _reg_get(p, n) is not None
                    else:
                        _reg_set(p, n, v)
                except Exception:
                    failed = True
            if not failed:                                          # נכשל = הגיבוי נשאר, וינוסה שוב בעלייה הבאה
                _reg_del(_BACKUP, _BACKUP_NAME)
        self._notify()

    def _notify(self):
        """Explorer קורא את ההגבלות מחדש. בתהליכון נפרד: חלון תקוע לא יעכב את הנעילה."""
        def run():
            try:
                U.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Policy", 0x0002, 300, None)     # WM_SETTINGCHANGE
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

def save_json(path, obj):
    """כתיבה שלמה או כלום, ועד הדיסק: גם אם מכבים את המחשב מיד אחריה."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

class ExamGuard:
    def __init__(self, data_dir, on_end=None, own_pid=None, policies=None):
        self.policies = policies or Policies()
        self.data_dir = data_dir
        self.state_file = os.path.join(data_dir, "exam_state.json")
        self.profile_dir = os.path.join(data_dir, "exam_profile")
        self.on_end = on_end
        self.own_pid = own_pid or os.getpid()
        self.active = False
        self.url = ""
        self.allow = set()
        self.end = 0.0
        self.port = 0
        self.hwnd = None
        self.prev = {}                         # רק מקובץ מבחן של גרסה ישנה; היום הגיבוי ב-Policies
        self.minimized = []
        self._stop = threading.Event()
        self._thread = None
        self._exe_cache = {}
        self._launch_ts = 0.0
        self._relaunches = 0
        self.page_lock = None
        self.tab_locks = {}
        self.main_tab = None
        self.approved = []                     # כתובות שהמורה אישר באמצע המבחן: [url, ...]
        self.allow_links = False               # המורה בחר לפני השליחה: קישורים שבדף המבחן נפתחים (בלשונית נפרדת)
        self.on_ask = None                     # התלמיד ביקש מהמורה את הקישור שנחסם: on_ask(url)
        self._blank = {}                       # לשוניות ריקות שנשארו אחרי קישור חסום: id -> מתי נראו
        self.on_site = None                    # נקרא כשקישור מדף המבחן נפתח, כדי לעדכן את כפתורי התלמיד
        self._extra_win = {}                   # חלונות דפדפן נוספים: חלון -> מתי נראה
        self._left_site = 0.0                  # מתי התלמיד חזר מהאתר למבחן (0 = לא היה באתר)
        self.site_lock = None                  # נעילה נפרדת ללשונית של האתר שאושר (לשונית המבחן נשארת נעולה על המבחן)
        self.blocked_url = ""                  # הקישור האחרון שנחסם – מוצע לתלמיד בחלון "בקשת אתר"
        self.site_tab = None                   # הלשונית של האתר שאושר
        self._goto = queue.Queue()             # "exam" / כתובת לפתיחה; מבוצע בלולאת השמירה
        self.hook = KeyHook(lambda: self.active)

    # ----- חיי המבחן -----
    def remaining(self):
        return max(0, int(self.end - time.time())) if self.end else 0

    def resume_if_needed(self):
        """לקרוא בעליית הסוכן: ממשיך מבחן שנקטע (אתחול/קריסה) או משחזר מדיניות שנשארה."""
        try:
            st = json.loads(open(self.state_file, "r", encoding="utf-8").read())
        except Exception:
            return False
        self.prev = st.get("prev", {})
        end = float(st.get("end", 0) or 0)
        if end and time.time() > end:
            self.policies.acquire("exam", self.prev)                # מכניס ערכים מגרסה ישנה לגיבוי, ומשחזר
            self.policies.release("exam")
            self.prev = {}
            self._clear_state()
            return False
        self.start(st.get("url", ""), 0, st.get("allow_extra", ""), st.get("browser", ""), _resume_end=end, _approved=st.get("approved") or [], allow_links=bool(st.get("allow_links")))
        return True

    def start(self, url, minutes=0, allow_extra="", browser="", _resume_end=None, _approved=(), allow_links=False):
        if not url:
            return
        if self.active:
            self._teardown(quiet=True)
        self.url = url
        self.allow_extra = allow_extra
        self.browser = "chrome" if (browser or "").lower() == "chrome" else "edge"   # הנעילה עובדת ב-Edge וב-Chrome
        self.allow = build_allow(url, allow_extra)
        self.page_lock = PageLock(url, allow_extra)
        self.page_lock.on_block = self._on_block
        self.page_lock.on_ask = self._ask
        self._blank = {}
        self._extra_win = {}
        self.allow_links = bool(allow_links)
        self._left_site = 0.0
        self.blocked_url = ""
        self.approved = [str(u) for u in _approved]
        self.site_lock = None
        for u in self.approved:
            self._add_site(u)
        self.site_tab = None
        self._goto = queue.Queue()
        self._close_tab_locks()
        self.main_tab = None
        self.end = _resume_end if _resume_end is not None else (time.time() + float(minutes) * 60 if minutes and float(minutes) > 0 else 0.0)
        self._stop.clear()
        self._relaunches = 0
        self.hwnd = None
        self._exe_cache = {}
        if IS_WIN:
            self.policies.acquire("exam", self.prev)
            self.prev = {}
        self._save_state()
        self.active = True
        if IS_WIN:
            set_taskbar(False)
            for exe in ("msedge.exe", "chrome.exe"):
                subprocess.run(["taskkill", "/f", "/im", exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN)
            time.sleep(0.4)
            self._minimize_all()
            self.hook.start()
            self._launch_edge()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self, reason="teacher"):
        self._teardown(quiet=False, reason=reason)

    def _teardown(self, quiet=False, reason=""):
        was = self.active
        self.active = False
        self._stop.set()
        self._close_tab_locks()
        if IS_WIN:
            self.hook.stop()
            self.policies.release("exam")
            set_taskbar(True)
            for exe in (("msedge.exe", "chrome.exe") if getattr(self, "browser", "edge") == "chrome" else ("msedge.exe",)):
                subprocess.run(["taskkill", "/f", "/im", exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN)
            for h in self.minimized:
                try:
                    if U.IsWindow(h):
                        U.ShowWindow(h, 9)
                except Exception:
                    pass
        self.minimized = []
        self._clear_state()
        if was and not quiet and self.on_end:
            try:
                self.on_end(reason)
            except Exception:
                pass

    # ----- מצב ומדיניות -----
    def _save_state(self):
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            save_json(self.state_file,
                {"url": self.url, "end": self.end, "allow_extra": getattr(self, "allow_extra", ""), "browser": getattr(self, "browser", "edge"), "approved": self.approved, "allow_links": self.allow_links})
        except Exception:
            pass

    def _clear_state(self):
        try:
            os.remove(self.state_file)
        except Exception:
            pass

    # ----- חלונות -----
    def _cls(self, h):
        buf = ctypes.create_unicode_buffer(128)
        U.GetClassNameW(h, buf, 128)
        return buf.value

    def _pid(self, h):
        pid = wt.DWORD(0)
        U.GetWindowThreadProcessId(h, ctypes.byref(pid))
        return pid.value

    def _exe(self, pid):
        if pid in self._exe_cache:
            return self._exe_cache[pid]
        name = ""
        hp = K.OpenProcess(0x1000, False, pid)
        if hp:
            buf = ctypes.create_unicode_buffer(520)
            size = wt.DWORD(520)
            if K.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value).lower()
            K.CloseHandle(hp)
        self._exe_cache[pid] = name
        return name

    def _cloaked(self, h):
        if DWM is None:
            return False
        v = ctypes.c_int(0)
        try:
            DWM.DwmGetWindowAttribute(wt.HWND(h), 14, ctypes.byref(v), 4)
        except Exception:
            return False
        return v.value != 0

    def _enum(self):
        out = []

        def cb(h, l):
            if U.IsWindowVisible(h):
                out.append(h)
            return True
        U.EnumWindows(WNDENUMPROC(cb), 0)
        return out

    def _big(self, h):
        r = wt.RECT()
        U.GetWindowRect(h, ctypes.byref(r))
        sw, sh = U.GetSystemMetrics(0), U.GetSystemMetrics(1)
        return (r.right - r.left) >= sw * 0.6 and (r.bottom - r.top) >= sh * 0.6

    def _minimize_all(self):
        self.minimized = []
        for h in self._enum():
            try:
                if self._pid(h) == self.own_pid or self._cls(h) in SHELL_CLASSES or self._cloaked(h):
                    continue
                self.minimized.append(h)
                U.ShowWindow(h, 6)
            except Exception:
                pass

    def _close_tab_locks(self):
        for tl in list(self.tab_locks.values()):
            try:
                tl.close()
            except Exception:
                pass
        self.tab_locks = {}

    def _launch_edge(self):
        self._launch_ts = time.time()
        self._close_tab_locks()
        self.main_tab = None
        self.port = _free_port()
        chrome = find_browser("chrome") if getattr(self, "browser", "edge") == "chrome" else None
        edge = None if chrome else _find_edge()                       # Chrome לא מותקן → Edge
        prof = self.profile_dir + ("_chrome" if chrome else "")
        os.makedirs(prof, exist_ok=True)
        if chrome or edge:
            args = [chrome or edge, "--kiosk", self.url]
            if not chrome:
                args.append("--edge-kiosk-type=fullscreen")
            subprocess.Popen(args + ["--no-first-run", "--no-default-browser-check", "--disable-session-crashed-bubble",
                                     "--user-data-dir=" + prof, "--remote-debugging-port=%d" % self.port],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            self.port = 0
            subprocess.Popen('start msedge --kiosk "%s" --edge-kiosk-type=fullscreen --no-first-run' % self.url, shell=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WIN)

    def _is_browser_big(self, h):
        return self._cls(h) == "Chrome_WidgetWin_1" and self._exe(self._pid(h)) in BROWSER_EXES and self._big(h)

    # ----- אתר נוסף שהמורה אישר באמצע המבחן -----
    def _add_site(self, url):
        if self.site_lock is None:
            self.site_lock = PageLock(url, getattr(self, "allow_extra", ""), whole_site=True)
            self.site_lock.on_block = lambda u: self._on_block(u, from_exam=False)
            self.site_lock.on_ask = self._ask
        else:
            self.site_lock.add_anchor(url)

    def _ask(self):
        if self.active and self.blocked_url and self.on_ask:
            self.on_ask(self.blocked_url)

    def _on_block(self, url, from_exam=True):
        """קישור מדף המבחן שלא נפתח במקום. True = הוא נפתח בלשונית נפרדת, והמבחן נשאר פתוח."""
        url = unwrap_link(url)
        if self.site_lock and self.site_lock.allowed(url):
            self._goto.put(url)
            return True
        if self.allow_links and from_exam and self.approve_site(url):   # רק הדף שהקישור מוביל אליו; קישורים הלאה ממנו חסומים
            if self.on_site:
                self.on_site()
            return True
        self.blocked_url = url
        return False

    def approve_site(self, url, show=True):
        """מתיר את הדף שהמורה אישר (ואת מה שמתחתיו; כתובת ראשית = כל האתר) ופותח אותו בלשונית נפרדת, כדי שהתשובות במבחן יישארו."""
        if not self.active or not self.page_lock or urllib.parse.urlparse(url or "").scheme.lower() not in ("http", "https"):
            return False
        self._add_site(url)
        self.blocked_url = ""
        if url in self.approved:
            self.approved.remove(url)
        self.approved.append(url)
        self._save_state()
        if show:
            self._goto.put(url)
        return True

    def show_site(self):
        if self.active and self.approved:
            self._goto.put(self.approved[-1])

    def show_exam(self):
        if self.active:
            self._goto.put("exam")

    def _http(self, path, method="GET"):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method)
        return urllib.request.urlopen(req, timeout=1.5).read().decode("utf-8", "ignore")

    def _do_goto(self, dest):
        if not self.port:
            return
        ids = {t.get("id") for t in json.loads(self._http("/json/list")) if t.get("type") == "page"}
        if dest == "exam":
            if self.main_tab in ids:
                self._http("/json/activate/" + self.main_tab)
            else:                                                     # לשונית המבחן נסגרה – פותחים אותה שוב
                self.main_tab = self._open_tab(self.url, self.page_lock)
            if self._left_site == float("inf"):
                self._left_site = time.time()
            return
        self._left_site = float("inf")                                # התלמיד נמצא באתר
        if self.site_tab and self.site_tab[0] in ids:
            if self.site_tab[1] == dest:
                self._http("/json/activate/" + self.site_tab[0])
                return
            self._http("/json/close/" + self.site_tab[0])            # אתר חדש אושר – הקודם נסגר
        self.site_tab = (self._open_tab(dest, self.site_lock), dest)

    def _new_blank_tab(self):
        """נפתחת מתוך דף המבחן, כדי שתהיה לשונית באותו חלון קיוסק. ב-Windows, /json/new פותח חלון נפרד, ושומר החלונות סוגר אותו מיד."""
        tl = self.tab_locks.get(self.main_tab)
        if tl and tl.alive() and tl.ws:
            mark = "about:blank#icad-" + os.urandom(6).hex()
            tl._send("Runtime.evaluate", {"expression": "window.open(%s,'_blank','noopener');0" % json.dumps(mark), "userGesture": True})
            for _ in range(20):
                time.sleep(0.1)
                for t in json.loads(self._http("/json/list")):
                    if t.get("type") == "page" and t.get("url") == mark:
                        return t
        return json.loads(self._http("/json/new?about:blank", "PUT"))

    def _open_tab(self, url, lock):
        """לשונית ריקה קודם, ורק אחרי שהנעילה מחוברת – ניווט. כך גם הפניה (redirect) של האתר עוברת דרך הנעילה."""
        t = self._new_blank_tab()
        tl = TabLock(t.get("webSocketDebuggerUrl") or "ws://127.0.0.1:%d/devtools/page/%s" % (self.port, t["id"]), t["id"], lock)
        self.tab_locks[t["id"]] = tl
        tl.ready.wait(3)
        tl.navigate(url)
        self._http("/json/activate/" + t["id"])
        return t["id"]

    # ----- בדיקת לשוניות דרך פורט הדיבוג -----
    def _check_tabs(self):
        if not self.port:
            return
        base = "http://127.0.0.1:%d" % self.port
        try:
            tabs = [t for t in json.loads(urllib.request.urlopen(base + "/json/list", timeout=0.7).read().decode("utf-8", "ignore")) if t.get("type") == "page"]
        except Exception:
            return
        ids = {t.get("id") for t in tabs}
        if self.main_tab not in ids:
            self.main_tab = None
        lock, site_id = self.page_lock, (self.site_tab or ("",))[0]
        for t in tabs:
            tid = t.get("id")
            url = t.get("url", "")
            web = url.lower().startswith(("http://", "https://"))
            opening = time.time() - self._launch_ts < 25
            if self.main_tab is None and tid != site_id and (url_allowed(url, self.allow) or (opening and web and len(tabs) == 1)):
                self.main_tab = tid                                  # לשונית המבחן
            # בשניות הראשונות: הכתובת שאליה המבחן נפתח בפועל (אחרי הפניות, למשל forms.gle → docs.google.com) היא דף המבחן
            # גם לאתר אחר: hourofcode.com → hourofai.org. לחיצות של התלמיד לא מגיעות לכאן, הן נעצרות קודם
            if lock and tid == self.main_tab and opening and web:
                lock.add_anchor(url)
                self.allow |= build_allow(url)
            tl = self.tab_locks.get(tid)
            if lock and (tl is None or not tl.alive()):
                ws = t.get("webSocketDebuggerUrl") or "ws://127.0.0.1:%d/devtools/page/%s" % (self.port, tid)
                site = self.site_lock and tid != self.main_tab and (tid == site_id or (self.site_lock.allowed(url) and not lock.allowed(url)))
                self.tab_locks[tid] = TabLock(ws, tid, self.site_lock if site else lock)
            if tid in self.tab_locks:
                self.tab_locks[tid].popup = tid not in (self.main_tab, site_id)
        for tid in [k for k in self.tab_locks if k not in ids]:
            self.tab_locks.pop(tid).close()

        def ok(t):
            u = t.get("url", "")
            if t.get("id") == self.main_tab:
                # לשונית המבחן: ניווטים כבר נעצרים בזמן אמת; כאן רק רשת ביטחון ברמת האתר
                # (שינוי כתובת פנימי של אפליקציית דף-יחיד לא ייחשב יציאה)
                return url_allowed(u, self.allow) or (lock is not None and lock.allowed(u))
            if not u or u.lower().startswith("chrome-error://"):     # כתובת ריקה: עוד נטענת. מטופלת למטה לפי זמן
                return True
            if self.site_lock:
                if self.site_lock.allowed(u):
                    return True
                if t.get("id") == site_id:                           # כמו בלשונית המבחן: רשת ביטחון ברמת האתר
                    return url_allowed(u, {registrable(h) for h, _ in self.site_lock.anchors} | self.site_lock.extra | self.site_lock.login)
            return lock.allowed(u) if lock else url_allowed(u, self.allow)   # לשונית נוספת – רק לדף המבחן / לאתרים שאושרו
        now = time.time()
        blank = [t["id"] for t in tabs if t.get("id") not in (self.main_tab, site_id) and t.get("url", "").split("#")[0] in ("", "about:blank")]
        # הדף עצמו פתח את הלשונית (window.open): בזמן שהאתר עוד נטען היא ריקה, והכתובת ידועה רק מהדף שפתח אותה
        opened = [tl.opened[0] for tl in (self.tab_locks.get(self.main_tab), self.tab_locks.get(site_id)) if tl and now - tl.opened[1] < 10]
        out = [u for u in opened if not (lock and lock.allowed(u)) and not (self.site_lock and self.site_lock.allowed(u))]

        def refused(t):
            tl = self.tab_locks.get(t.get("id"))
            if tl and tl.popup and tl.pending:
                return tl.pending
            return out[0] if out and t.get("id") in blank else ""
        bad = [t for t in tabs if refused(t) or not ok(t)]
        # לשונית שנשארה ריקה – במצב מבחן אין איך לסגור אותה, לכן סוגרים אותה כאן. אתר מותר מקבל יותר זמן להיטען
        self._blank = {i: self._blank.get(i, now) for i in blank}
        limit = 15 if opened and not out else 6
        bad += [t for t in tabs if t not in bad and now - self._blank.get(t.get("id"), now) > limit]
        if not bad:
            return
        for tl in self.tab_locks.values():
            tl.opened = ("", 0.0)
        ask = ""
        if len(bad) == len(tabs):                                    # אין לשונית תקינה – פותחים את המבחן מחדש לפני שסוגרים
            self.main_tab = None
            try:
                urllib.request.urlopen(urllib.request.Request(base + "/json/new?" + self.url, method="PUT"), timeout=1.5).read()
            except Exception:
                pass
        for t in bad:
            link = refused(t) or t.get("url", "")
            if link.lower().startswith(("http://", "https://")) and t.get("id") != site_id:
                # קישור שנפתח בלשונית חדשה. אם התלמיד באתר (או רק עכשיו חזר ממנו) – הקישור לא מדף המבחן
                if not self._on_block(link, from_exam=time.time() - self._left_site > 2):
                    ask = self.blocked_url
            try:
                urllib.request.urlopen(base + "/json/close/" + str(t.get("id")), timeout=1.0).read()
            except Exception:
                pass
            tl = self.tab_locks.pop(t.get("id"), None)
            if tl:
                tl.close()
        front = site_id if self._left_site == float("inf") and site_id in ids else self.main_tab
        if front and self._goto.empty():                             # חוזרים ללשונית שהתלמיד היה בה, ושם מציעים לבקש
            try:
                self._http("/json/activate/" + front)
            except Exception:
                pass
            if ask and front in self.tab_locks:
                self.tab_locks[front].show_ask(ask)

    # ----- לולאת השמירה -----
    def _tick(self, n):
        if self.end and time.time() > self.end:
            self._teardown(quiet=False, reason="timeout")
            return
        if not self.hook.alive() or n % 70 == 69:                    # כל ~10 שניות
            self.hook.refresh()
        # איתור חלון המבחן
        if not (self.hwnd and U.IsWindow(self.hwnd) and U.IsWindowVisible(self.hwnd)):
            self.hwnd = None
            for h in self._enum():
                if self._is_browser_big(h) and not self._cloaked(h):
                    self.hwnd = h
                    break
            if not self.hwnd and time.time() - self._launch_ts > 10 and self._relaunches < 6:
                self._relaunches += 1
                self._launch_edge()
        for h in self._enum():
            if h == self.hwnd:
                continue
            try:
                if self._pid(h) == self.own_pid or self._cls(h) in SHELL_CLASSES or self._cloaked(h):
                    continue
                if self._cls(h) == "Chrome_WidgetWin_1" and self._exe(self._pid(h)) in BROWSER_EXES:
                    # שנייה וחצי המתנה: _check_tabs קורא קודם את הקישור שפתח את החלון, וכך עולה בקשה למורה
                    if self._big(h) and time.time() - self._extra_win.setdefault(h, time.time()) > 1.5:
                        U.PostMessageW(h, 0x0010, 0, 0)               # WM_CLOSE – חלון דפדפן נוסף
                    continue                                          # חלונות קטנים (תפריטים נפתחים) – לא נוגעים
                if not U.IsIconic(h):
                    U.ShowWindow(h, 6)
                    if h not in self.minimized:
                        self.minimized.append(h)               # כדי שנחזיר אותו בסיום המבחן
            except Exception:
                pass
        if self.hwnd:
            fg = U.GetForegroundWindow()
            if fg != self.hwnd and not (fg and self._pid(fg) == self.own_pid):
                force_foreground(self.hwnd)
        if n % 15 == 0:
            set_taskbar(False)
        while (self.main_tab or self.site_tab) and not self._goto.empty():               # רק אחרי שלשונית המבחן זוהתה
            dest = self._goto.get_nowait()
            for _ in range(3):                                       # הדפדפן עמוס לרגע – מנסים שוב, שלא תלך לאיבוד לחיצה
                try:
                    self._do_goto(dest)
                    break
                except Exception:
                    time.sleep(0.2)
        if n % 3 == 0:
            self._check_tabs()

    def _loop(self):
        n = 0
        while not self._stop.is_set() and self.active:
            try:
                if IS_WIN:
                    self._tick(n)
            except Exception:
                pass
            n += 1
            time.sleep(0.15)
