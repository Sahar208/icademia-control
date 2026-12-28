# -*- coding: utf-8 -*-
"""ערוץ ענן מהיר: חיבור WebSocket אחד, פתוח, יוצא, לממסר שלנו. מה שמתפרסם בחדר מגיע מיד, בלי לחכות לסקר הבא.
נחוץ כשהרשת לא מעבירה בין המורה לתלמיד (קווי מול אלחוטי). אם הממסר או הרשת לא תומכים, הסקר הרגיל ממשיך כמו קודם.
ספריות פייתון בלבד. האבטחה זהה לסקר: אותם חדרים, אותה הצפנה, אותו טיפול בהודעה."""
import base64, hashlib, json, os, random, socket, struct, threading, time, urllib.parse, urllib.request

MAX_FRAME = 1 << 20
PING_EVERY, DEAD_AFTER = 45, 110
BACKOFF = (5, 15, 60, 180, 600)


class WSClosed(Exception): pass


class WS:
    """לקוח WebSocket קטן (טקסט בלבד)."""
    def __init__(self, url, ctx=None, timeout=8, headers=None):
        u = urllib.parse.urlsplit(url)
        tls = u.scheme in ("https", "wss")
        port = u.port or (443 if tls else 80)
        self.buf, self.lock = b"", threading.Lock()
        s = self._dial(u.hostname, port, tls, timeout)
        try:
            if tls: s = ctx.wrap_socket(s, server_hostname=u.hostname)
            key = base64.b64encode(os.urandom(16)).decode()
            req = [f"GET {u.path or '/'}{'?' + u.query if u.query else ''} HTTP/1.1", f"Host: {u.netloc}", "Upgrade: websocket", "Connection: Upgrade",
                   f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13"] + [f"{k}: {v}" for k, v in (headers or {}).items()]
            s.sendall(("\r\n".join(req) + "\r\n\r\n").encode("ascii"))
            self.s = s
            head = self._head()
            want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            if " 101" not in head.split("\r\n")[0] or want not in head: raise WSClosed("no websocket here")
        except Exception:
            s.close(); raise

    def _dial(self, host, port, tls, timeout):
        """דרך ה-proxy של Windows אם מוגדר, כמו שאר הפניות לענן."""
        px = None
        try:
            if not urllib.request.proxy_bypass(host): px = urllib.request.getproxies().get("https" if tls else "http")
        except Exception: pass
        if not px or not tls: return socket.create_connection((host, port), timeout)
        p = urllib.parse.urlsplit(px if "://" in px else "http://" + px)
        s = socket.create_connection((p.hostname, p.port or 8080), timeout)
        try:
            auth = ""
            if p.username:
                cred = f"{urllib.parse.unquote(p.username)}:{urllib.parse.unquote(p.password or '')}"
                auth = "Proxy-Authorization: Basic " + base64.b64encode(cred.encode()).decode() + "\r\n"
            s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{auth}\r\n".encode())
            self.s = s
            if " 200" not in self._head().split("\r\n")[0]: raise WSClosed("proxy refused")
            return s
        except Exception:
            s.close(); raise

    def _more(self):
        d = self.s.recv(65536)
        if not d: raise WSClosed("closed")
        self.buf += d

    def _head(self):
        while b"\r\n\r\n" not in self.buf:
            if len(self.buf) > 32768: raise WSClosed("bad answer")
            self._more()
        h, self.buf = self.buf.split(b"\r\n\r\n", 1)
        return h.decode("latin-1")

    def _frame(self):
        """מסגרת שלמה אחת מהמאגר, או None אם עוד לא הגיעה כולה."""
        b = self.buf
        if len(b) < 2: return None
        n, i = b[1] & 127, 2
        if n == 126:
            if len(b) < 4: return None
            n, i = struct.unpack(">H", b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10: return None
            n, i = struct.unpack(">Q", b[2:10])[0], 10
        if n > MAX_FRAME or b[1] & 128: raise WSClosed("bad frame")
        if len(b) < i + n: return None
        self.buf = b[i + n:]
        return b[0] & 128, b[0] & 15, b[i:i + n]

    def recv(self, wait):
        """הודעת טקסט, או None אם לא הגיעה תוך wait שניות."""
        end, parts = time.monotonic() + wait, b""
        while True:
            f = self._frame()
            if f:
                fin, op, data = f
                if op == 8: raise WSClosed("closed by relay")
                if op == 9: self._send(10, data); continue
                if op == 10: continue
                parts += data
                if len(parts) > MAX_FRAME: raise WSClosed("too large")
                if fin: return parts.decode("utf-8", errors="ignore")
                end = time.monotonic() + 10             # ההמשך של אותה הודעה
                continue
            left = end - time.monotonic()
            if left <= 0:
                if parts: raise WSClosed("cut")
                return None
            self.s.settimeout(max(0.05, left))
            try: self._more()
            except (socket.timeout, TimeoutError): pass

    def _send(self, op, data):
        n, mask = len(data), os.urandom(4)
        head = bytes([128 | op]) + (bytes([128 | n]) if n < 126 else bytes([254]) + struct.pack(">H", n) if n < 65536 else bytes([255]) + struct.pack(">Q", n))
        body = bytes(c ^ mask[i & 3] for i, c in enumerate(data))
        with self.lock: self.s.sendall(head + mask + body)

    def send(self, text): self._send(1, text.encode("utf-8"))

    def close(self):
        try: self.s.close()
        except Exception: pass


class Lane:
    """מחזיק את החיבור ברקע. rooms() = החדרים להאזנה עכשיו. on_lines([שורה]) = אותה צורה כמו תשובת הסקר.
    want() = האם הערוץ נחוץ כרגע. on_open = אחרי כל התחברות (להשלים מה שהוחמץ)."""
    def __init__(self, base, rooms, on_lines, want=lambda: True, on_open=None, ctx=None, headers=None, on_net=None):
        self.base, self.rooms, self.on_lines, self.want, self.on_open = base, rooms, on_lines, want, on_open
        self.on_net = on_net            # מזהה הרשת שהממסר רואה, לפני כל הודעה אחרת בחיבור
        self.ctx, self.headers, self.ws, self.fails, self.err = ctx, headers or {}, None, 0, ""

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()
        return self

    @property
    def up(self): return self.ws is not None

    def publish(self, room, body):
        """הודעה חיה: מועברת למי שמאזין עכשיו, ולא נשמרת בענן."""
        ws = self.ws
        if ws is None: return False
        try: ws.send(json.dumps({"pub": room, "m": body}, ensure_ascii=False)); return True
        except Exception:
            ws.close(); return False                       # הלולאה תתחבר מחדש

    def _session(self):
        rooms = self.rooms()
        ws = WS(self.base().rstrip("/") + "/ws?rooms=" + urllib.parse.quote(",".join(rooms)) + ("&net=1" if self.on_net else ""), self.ctx, headers=self.headers)
        t0 = heard = pinged = time.monotonic()
        try:
            self.ws = ws
            if self.on_open: self.on_open()
            while self.want():
                now = time.monotonic()
                if now - heard > DEAD_AFTER: raise WSClosed("silent")
                if now - pinged > PING_EVERY: pinged = now; ws.send("ping")
                if now - t0 > 60: self.fails = 0
                r = self.rooms()                            # החדרים מתחלפים כל 10 דקות
                if r != rooms: rooms = r; ws.send(json.dumps({"sub": rooms}))
                m = ws.recv(2.0)
                if m is None: continue
                heard = time.monotonic()
                if m.startswith('{"event":"net"'):
                    if self.on_net: self.on_net(json.loads(m).get("net"))
                elif m != "pong": self.on_lines(m.split("\n"))
        finally:
            self.ws = None; ws.close()

    def _loop(self):
        time.sleep(random.random() * 5)
        while True:
            try:
                if not self.want() or not self.rooms(): time.sleep(5); continue
                self._session(); continue
            except Exception as e: self.err = f"{type(e).__name__}: {e}"[:90]
            d = BACKOFF[min(self.fails, len(BACKOFF) - 1)]; self.fails += 1
            time.sleep(d * (0.7 + random.random() * 0.6))      # לא כל הכיתה באותה שנייה
