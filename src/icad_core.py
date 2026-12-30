# -*- coding: utf-8 -*-
"""
icad_core – ליבה משותפת למורה / תלמיד / אדמין
  1. Ed25519 (RFC 8032) בפייתון טהור – בלי תלות בספריות חיצוניות
  2. רישיונות חתומים (ICAD1 token) + LicenseManager עם "רישיון ניסיון" מובנה
  3. עדכון אוטומטי: manifest חתום, הורדה עם אימות SHA-256, החלפת exe וחזרה לפעולה
"""
import base64, datetime, email.utils, hashlib, json, os, re, secrets, ssl, struct, subprocess, sys, tempfile, threading, time, urllib.request

# =====================================================================
#  1.  Ed25519
# =====================================================================
_p = 2 ** 255 - 19
_q = 2 ** 252 + 27742317777372353535851937790883648493

def _inv(x):
    return pow(x, -1, _p)

_d = -121665 * _inv(121666) % _p
_I = pow(2, (_p - 1) // 4, _p)

def _xrecover(y):
    xx = (y * y - 1) * _inv(_d * y * y + 1)
    x = pow(xx, (_p + 3) // 8, _p)
    if (x * x - xx) % _p != 0:
        x = (x * _I) % _p
    if x % 2 != 0:
        x = _p - x
    return x

_By = 4 * _inv(5) % _p
_Bx = _xrecover(_By)
_B = (_Bx % _p, _By % _p)

def _edwards(P, Q):
    x1, y1 = P
    x2, y2 = Q
    t = _d * x1 * x2 * y1 * y2
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + t)
    y3 = (y1 * y2 + x1 * x2) * _inv(1 - t)
    return (x3 % _p, y3 % _p)

def _scalarmult(P, e):
    Q = (0, 1)
    while e:
        if e & 1:
            Q = _edwards(Q, P)
        P = _edwards(P, P)
        e >>= 1
    return Q

def _encodepoint(P):
    x, y = P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")

def _isoncurve(P):
    x, y = P
    return (-x * x + y * y - 1 - _d * x * x * y * y) % _p == 0

def _decodepoint(s):
    y = int.from_bytes(s, "little") & ((1 << 255) - 1)
    x = _xrecover(y)
    if (x & 1) != (s[31] >> 7):
        x = _p - x
    P = (x, y)
    if not _isoncurve(P):
        raise ValueError("point not on curve")
    return P

def _H(m):
    return hashlib.sha512(m).digest()

def _clamp(h):
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= (1 << 254)
    return a

def pubkey_from_seed(seed32):
    return _encodepoint(_scalarmult(_B, _clamp(_H(seed32))))

def sign(seed32, msg):
    h = _H(seed32)
    a = _clamp(h)
    A = _encodepoint(_scalarmult(_B, a))
    r = int.from_bytes(_H(h[32:] + msg), "little") % _q
    R = _encodepoint(_scalarmult(_B, r))
    S = (r + int.from_bytes(_H(R + A + msg), "little") * a) % _q
    return R + S.to_bytes(32, "little")

def verify(pub32, msg, sig64):
    try:
        if len(sig64) != 64 or len(pub32) != 32:
            return False
        R = _decodepoint(sig64[:32])
        A = _decodepoint(pub32)
        S = int.from_bytes(sig64[32:], "little")
        if S >= _q:
            return False
        h = int.from_bytes(_H(sig64[:32] + pub32 + msg), "little") % _q
        return _scalarmult(_B, S) == _edwards(R, _scalarmult(A, h))
    except Exception:
        return False

# =====================================================================
#  2.  כלים: base64url, מפתחות, טוקנים חתומים
# =====================================================================
def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")

def b64u_d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

KNOWN_SCHOOLS = [          # (סמל מוסד, שם) – רשימת בתי ספר מובנית; אפשר להוסיף עוד (נשמר מקומית)
    ("313783", "בית ספר יסודי ע\"ש יצחק רבין"),
    ("311225", "בית ספר גלילות"),
    ("311217", "בית ספר בית יהושע"),
    ("384420", "בית ספר כנפי נשרים"),
    ("340091", "תיכון מקיף נשר"),
    ("313676", "רמות יצחק א'"),
    ("344291", "חט\"ב עתידים"),
    ("344333", "חט\"ב שורשים"),
]

def schools_all(custom_path=None):
    """הרשימה המובנית + בתי ספר שנוספו ידנית (custom_path = קובץ JSON {סמל: שם}). מחזיר רשימת (סמל, שם)."""
    out = list(KNOWN_SCHOOLS); seen = {a for a, _ in out}
    try:
        d = json.loads(open(custom_path, "r", encoding="utf-8").read()) if custom_path and os.path.exists(custom_path) else {}
        for sy, nm in d.items():
            if str(sy).isdigit() and str(nm).strip() and sy not in seen:
                out.append((str(sy), str(nm).strip())); seen.add(sy)
    except Exception:
        pass
    return out

def school_add(custom_path, sym, name):
    """מוסיף/מעדכן בית ספר ברשימה האישית. מחזיר True אם נשמר."""
    sym, name = str(sym).strip(), str(name).strip()
    if not sym.isdigit() or not name:
        return False
    try:
        d = json.loads(open(custom_path, "r", encoding="utf-8").read()) if os.path.exists(custom_path) else {}
    except Exception:
        d = {}
    if any(sym == a and name == b for a, b in KNOWN_SCHOOLS) or d.get(sym) == name:
        return False
    if sym in dict(KNOWN_SCHOOLS):
        return False
    d[sym] = name
    try:
        os.makedirs(os.path.dirname(custom_path) or ".", exist_ok=True)
        open(custom_path, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1))
        return True
    except Exception:
        return False

def keys_default_path():
    base = os.environ.get("ICAD_KEYS_DIR") or os.path.join(os.environ.get("ProgramData", os.path.expanduser("~")), "iCademiaKeys")
    return os.path.join(base, "keys.json")

def load_or_create_keys(path=None):
    """המפתח הפרטי נשאר רק אצל המנהל. נוצר פעם אחת – ושומרים גיבוי של הקובץ!"""
    path = path or keys_default_path()
    try:
        d = json.loads(open(path, "r", encoding="utf-8").read())
        if len(bytes.fromhex(d["seed"])) == 32 and pubkey_from_seed(bytes.fromhex(d["seed"])).hex() == d["pub"]:
            return d
    except Exception:
        pass
    seed = secrets.token_bytes(32)
    d = {"seed": seed.hex(), "pub": pubkey_from_seed(seed).hex(), "created": datetime.date.today().isoformat()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write(json.dumps(d, indent=2))
    return d

def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")

def make_token(seed, payload):
    raw = _canon(payload)
    return "ICAD1." + b64u(raw) + "." + b64u(sign(seed, raw))

_tok_cache = {}
def parse_token(token, pub_hex):
    """מחזיר את תוכן הרישיון רק אם החתימה תקינה, אחרת None."""
    try:
        key = (token, pub_hex)
        if key in _tok_cache:
            return _tok_cache[key]
        token = token.strip()
        if token.startswith("ICAD2."):
            res = _parse_compact(token, pub_hex)
            if len(_tok_cache) > 200:
                _tok_cache.clear()
            _tok_cache[key] = res
            return res
        tag, a, b = token.split(".")
        res = None
        if tag == "ICAD1":
            raw, sig = b64u_d(a), b64u_d(b)
            if verify(bytes.fromhex(pub_hex), raw, sig):
                res = json.loads(raw.decode("utf-8"))
        if len(_tok_cache) > 200:
            _tok_cache.clear()
        _tok_cache[key] = res
        return res
    except Exception:
        return None

# ----- קוד קצר להקלדה (ICAD2): אותיות/ספרות Crockford, לא רגיש לאותיות גדולות/קטנות -----
_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_EPOCH = datetime.date(2020, 1, 1)

def _b32e(data):
    bits = "".join(format(b, "08b") for b in data)
    bits += "0" * (-len(bits) % 5)
    return "".join(_B32[int(bits[i:i + 5], 2)] for i in range(0, len(bits), 5))

def _b32d(txt, nbytes):
    bits = "".join(format(_B32.index(c), "05b") for c in txt)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, nbytes * 8, 8))

COMPACT_BYTES = 14 + 64
COMPACT_CHARS = (COMPACT_BYTES * 8 + 4) // 5

def make_compact(seed, payload):
    """אותו רישיון בפורמט קצר. מחזיר None אם הסמל אינו מספרי / ערכים חורגים."""
    try:
        sym = int(str(payload["sym"]))
        exp = (datetime.date.fromisoformat(str(payload["expires"])) - _EPOCH).days
        body = struct.pack(">BBIHHI", 2, 1 if payload.get("revoked") else 0, sym, int(payload["seats"]), exp, int(payload["serial"]))
    except Exception:
        return None
    return "ICAD2." + _b32e(body + sign(seed, body))

def _parse_compact(token, pub_hex):
    try:
        raw = _b32d(token[6:], COMPACT_BYTES)
        body, sig = raw[:14], raw[14:]
        if not verify(bytes.fromhex(pub_hex), body, sig):
            return None
        ver, flags, sym, seats, exp, serial = struct.unpack(">BBIHHI", body)
        if ver != 2:
            return None
        return {"v": 2, "id": "L-%d" % sym, "serial": serial, "sym": str(sym), "school": "", "seats": seats,
                "expires": (_EPOCH + datetime.timedelta(days=exp)).isoformat(), "revoked": bool(flags & 1), "issued": ""}
    except Exception:
        return None

def pretty_compact(tok2):
    body = tok2[6:]
    return "ICAD2-" + "-".join(body[i:i + 5] for i in range(0, len(body), 5))

def normalize_license_text(text):
    """מקבל כל מה שהמורה הדביק/קרא מקובץ/הקליד (שורות שבורות ממייל, רווחים, מקפים, אותיות גדולות/קטנות, O/0, I/L/1)
       ומחזיר טוקן קנוני (ICAD1.… או ICAD2.…) או None."""
    t = str(text or "")
    flat = re.sub(r"\s+", "", t)
    m = re.search(r"ICAD1\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]{86}", flat)     # חתימת Ed25519 = 86 תווים בדיוק
    if m:
        return m.group(0)
    up = re.sub(r"[^A-Za-z0-9]", "", t).upper()
    i = up.find("ICAD2")
    body = up[i + 5:] if i >= 0 else up
    body = body.replace("O", "0").replace("I", "1").replace("L", "1").replace("U", "V")
    if len(body) >= COMPACT_CHARS:
        body = body[:COMPACT_CHARS] if i >= 0 else body[-COMPACT_CHARS:]
        if all(c in _B32 for c in body):
            return "ICAD2." + body
    return None

def sign_blob(seed, obj):
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"payload": text, "sig": b64u(sign(seed, text.encode("utf-8")))}

def open_blob(blob, pub_hex):
    try:
        text = blob["payload"]
        if verify(bytes.fromhex(pub_hex), text.encode("utf-8"), b64u_d(blob["sig"])):
            return json.loads(text)
    except Exception:
        pass
    return None

# =====================================================================
#  3.  רישיונות
# =====================================================================
class LicenseManager:
    """
    רישיון אפקטיבי = הטוקן החתום האחרון (serial הכי גבוה) של בית הספר; אם אין – רישיון ניסיון מובנה.
    טוקן חדש "מתלבש" על הקיים (גם אם הוא מקטין / מבטל). אפשר לשמור טוקנים של כמה בתי ספר.
    """
    def __init__(self, path, pub_hex, symbol_fn, trial_expiry, trial_seats):
        self.path, self.pub, self.symbol_fn = path, pub_hex, symbol_fn
        self.trial_expiry, self.trial_seats = trial_expiry, int(trial_seats)
        self._lock = threading.RLock()
        self._data = {"tokens": {}, "max_seen": ""}
        try:
            d = json.loads(open(path, "r", encoding="utf-8").read())
            if isinstance(d, dict):
                self._data["tokens"] = dict(d.get("tokens", {}))
                self._data["max_seen"] = str(d.get("max_seen", ""))
        except Exception:
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            open(self.path, "w", encoding="utf-8").write(json.dumps(self._data, ensure_ascii=False))
        except Exception:
            pass

    def today(self):
        """תאריך אפקטיבי – מגן מפני החזרת שעון המחשב אחורה."""
        real = datetime.date.today().isoformat()
        with self._lock:
            ms = self._data.get("max_seen", "")
            if real > ms:
                try:
                    jump = (datetime.date.fromisoformat(real) - datetime.date.fromisoformat(ms)).days if ms else 0
                except Exception:
                    jump = 0
                if not ms or jump <= 90:
                    self._data["max_seen"] = real
                    self._save()
                    ms = real
            return max(real, ms)

    def current(self):
        sym = str(self.symbol_fn())
        now = self.today()
        with self._lock:
            tok = self._data["tokens"].get(sym, "")
        p = parse_token(tok, self.pub) if tok else None
        if p and str(p.get("sym")) == sym:
            seats = int(p.get("seats", 0))
            revoked = bool(p.get("revoked", False))
            exp = str(p.get("expires", ""))
            valid = (not revoked) and seats > 0 and exp >= now
            return {"valid": valid, "id": p.get("id", ""), "seats": seats, "expires": exp, "serial": int(p.get("serial", 0)),
                    "school": p.get("school", ""), "source": "signed", "token": tok, "revoked": revoked,
                    "reason": "" if valid else ("בוטל" if revoked else ("פג תוקף" if exp < now else "אין מושבים"))}
        valid = self.trial_expiry >= now
        return {"valid": valid, "id": "TRIAL", "seats": self.trial_seats, "expires": self.trial_expiry, "serial": 0,
                "school": "", "source": "trial", "token": "", "revoked": False, "reason": "" if valid else "פג תוקף ניסיון"}

    def known_symbols(self):
        with self._lock:
            return list(self._data["tokens"].keys())

    def offer(self, token):
        """מקבל טוקן (מהאדמין / מהענן / מהדבקה). מחזיר (הצלחה, הודעה/payload)."""
        token = normalize_license_text(token)
        p = parse_token(token, self.pub) if token else None
        if not p:
            return False, "הקוד לא תקין – העתק את כל הקוד כמו שהוא (או טען את קובץ הרישיון)"
        sym = str(p.get("sym"))
        with self._lock:
            cur = self._data["tokens"].get(sym)
            cp = parse_token(cur, self.pub) if cur else None
            if cp and int(p.get("serial", 0)) <= int(cp.get("serial", 0)):
                return False, "כבר קיים רישיון חדש יותר (או זהה)"
            self._data["tokens"][sym] = token
            self._save()
        return True, p

# =====================================================================
#  4.  עדכון אוטומטי
# =====================================================================
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"}
_ssl = ssl.create_default_context()
_ssl.check_hostname = False          # בתי ספר עם סינון TLS – האימות האמיתי הוא חתימה + SHA-256
_ssl.verify_mode = ssl.CERT_NONE

def vtuple(v):
    nums = re.findall(r"\d+", str(v))[:4]
    return tuple(int(x) for x in nums) or (0,)

def is_url(base):
    return str(base).lower().startswith(("http://", "https://"))

# ----- שעון הענן -----
# שמות חדרי הענן נגזרים מהשעה. במחשב עם שעון שגוי הדיווחים הגיעו לחדר של שעה אחרת, ולכן האדמין לא ראה אותו.
# לומדים את השעה הנכונה מכותרת Date של כל תשובה מהרשת, בלי בקשה נוספת ובלי לגעת בשעון של Windows.
_clock = {"off": 0.0}

def note_server_date(headers):
    try:
        dt = email.utils.parsedate_to_datetime(headers.get("Date"))
        srv = dt.timestamp() + max(0, int(headers.get("Age") or 0))
        if srv < 1767225600: return                     # לפני 2026: כותרת לא הגיונית
        off = srv - time.time()
        _clock["off"] = off if abs(off) > 30 else 0.0   # הפרש קטן הוא רק עיכוב ברשת
    except Exception:
        pass

def cloud_time():
    """השעה הנכונה לחדרי הענן, גם כשהשעון של המחשב שגוי."""
    return time.time() + _clock["off"]

def read_source(base, name, timeout=15, max_bytes=8 * 1024 * 1024):
    if is_url(base):
        url = base.rstrip("/") + "/" + name + "?_=" + str(int(time.time()))
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=_ssl) as r:
            note_server_date(r.headers)
            return r.read(max_bytes)
    return open(os.path.join(base, name), "rb").read(max_bytes)

def read_fresh(base, name, timeout=15, max_bytes=1024 * 1024):
    """כמו read_source, אבל עוקף את המטמון של raw.githubusercontent.com, שמחזיר קובץ ישן עד 5 דקות אחרי פרסום
    (הוא מתעלם מ-?_=). None אם המקור אינו GitHub. מוגבל ל-60 בקשות בשעה לכל כתובת IP, ולכן רק לבדיקה יזומה."""
    m = re.match(r"https://raw\.githubusercontent\.com/([^/]+/[^/]+)/([^/]+)/?$", str(base))
    if not m:
        return None
    url = "https://api.github.com/repos/%s/contents/%s?ref=%s" % (m.group(1), name, m.group(2))
    hd = dict(UA, Accept="application/vnd.github.raw")
    with urllib.request.urlopen(urllib.request.Request(url, headers=hd), timeout=timeout, context=_ssl) as r:
        return r.read(max_bytes)

def fetch_manifest(base, pub_hex):
    try:
        return open_blob(json.loads(read_source(base, "manifest.json").decode("utf-8")), pub_hex)
    except Exception:
        return None

def fetch_license_bundle(base):
    try:
        d = json.loads(read_source(base, "licenses.json").decode("utf-8"))
        return list((d.get("licenses") or {}).values())
    except Exception:
        return []

def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def download_verified(base, fname, dest, sha256, size=0, timeout=30):
    """מוריד (URL או תיקייה) → dest, מאמת SHA-256. מחזיר True/False."""
    part = dest + ".part"
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if is_url(base):
            url = base.rstrip("/") + "/" + fname
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=_ssl) as r, open(part, "wb") as out:
                while True:
                    b = r.read(262144)
                    if not b:
                        break
                    out.write(b)
        else:
            with open(os.path.join(base, fname), "rb") as r, open(part, "wb") as out:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    out.write(b)
        if file_sha256(part) != sha256.lower():
            os.remove(part)
            return False
        if os.path.exists(dest):
            os.remove(dest)
        os.replace(part, dest)
        return True
    except Exception:
        try:
            os.remove(part)
        except Exception:
            pass
        return False

def read_chunk_b64(path, offset, length):
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read(length)
    return base64.b64encode(data).decode("ascii"), os.path.getsize(path)

UPDATER_BAT = """@echo off
chcp 65001 >nul
set "NEW=%~1"
set "TARGET=%~2"
set "LOG=%TEMP%\\icad_update.log"
echo [%date% %time%] update start: %NEW% -^> %TARGET% >> "%LOG%"
rem PyInstaller onefile: the new exe must not inherit the old process' temp-dir variables
set "_MEIPASS2="
set "_PYI_APPLICATION_HOME_DIR="
set "_PYI_ARCHIVE_FILE="
set "_PYI_PARENT_PROCESS_LEVEL="
set "PYINSTALLER_RESET_ENVIRONMENT=1"
set /a TRIES=0
:retry
ping -n 3 127.0.0.1 >nul
copy /y "%NEW%" "%TARGET%" >nul 2>&1
if not errorlevel 1 goto done
set /a TRIES+=1
taskkill /f /im "%~nx2" >nul 2>&1
if %TRIES% lss 45 goto retry
echo [%date% %time%] FAILED to replace target after %TRIES% tries - starting the existing exe again >> "%LOG%"
rem never leave the app dead: the loop above killed it, so bring back whatever exe is there
start "" /d "%~dp2" "%TARGET%"
del /f /q "%~f0" >nul 2>&1
exit /b 1
:done
echo [%date% %time%] replaced OK, waiting for old temp dir cleanup >> "%LOG%"
ping -n 6 127.0.0.1 >nul
start "" /d "%~dp2" "%TARGET%"
echo [%date% %time%] started new exe >> "%LOG%"
ping -n 3 127.0.0.1 >nul
del /f /q "%NEW%" >nul 2>&1
del /f /q "%~f0" >nul 2>&1
"""

# התקנה בסגירה: מחליף את ה-exe ולא פותח את התוכנה שוב. ההחלפה עצמה היא שינוי שם, כך שכיבוי המחשב באמצע
# לא משאיר קובץ חצי כתוב, והתוכנה לא נסגרת בכוח אם המורה כבר פתח אותה שוב (אז היא מתעדכנת בפתיחה).
CLOSE_BAT = """@echo off
chcp 65001 >nul
set "NEW=%~1"
set "TARGET=%~2"
set "LOG=%TEMP%\\icad_update.log"
echo [%date% %time%] update on close: %NEW% -^> %TARGET% >> "%LOG%"
copy /y "%NEW%" "%TARGET%.new" >nul 2>&1
if errorlevel 1 goto end
set /a TRIES=0
:retry
ping -n 3 127.0.0.1 >nul
move /y "%TARGET%.new" "%TARGET%" >nul 2>&1
if not errorlevel 1 goto done
set /a TRIES+=1
if %TRIES% lss 40 goto retry
echo [%date% %time%] on close: target still in use, will update at next start >> "%LOG%"
goto end
:done
echo [%date% %time%] on close: replaced OK >> "%LOG%"
:end
del /f /q "%TARGET%.new" >nul 2>&1
del /f /q "%~f0" >nul 2>&1
"""

def clean_env():
    """סביבה נקייה להפעלת exe חדש מתוך תהליך PyInstaller (אחרת: 'Failed to load Python DLL' / שגיאת _MEI)."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI") or k == "_MEIPASS2":
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env

def apply_update_and_exit(new_exe, target_exe, exit_fn=None, relaunch=True):
    """מפעיל סקריפט שמחליף את ה-exe אחרי שהתהליך הנוכחי נסגר, מפעיל מחדש (אלא אם relaunch=False), ויוצא."""
    bat = os.path.join(tempfile.gettempdir(), "icad_upd_%d.bat" % os.getpid())
    with open(bat, "w", encoding="utf-8", newline="") as f:
        f.write((UPDATER_BAT if relaunch else CLOSE_BAT).replace("\n", "\r\n"))
    args = ["cmd.exe", "/c", bat, new_exe, target_exe]
    flags = 0x08000000 | 0x00000200            # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True, env=clean_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)   # + BREAKAWAY_FROM_JOB
    except Exception:
        subprocess.Popen(args, creationflags=flags, close_fds=True, env=clean_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.4)
    (exit_fn or (lambda: os._exit(0)))()

def dir_writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        t = os.path.join(path, ".w_%d" % os.getpid())
        open(t, "w").write("x")
        os.remove(t)
        return True
    except Exception:
        return False

# =====================================================================
#  5.  לקוח עדכון משותף (מורה + תלמיד)
# =====================================================================
class UpdateClient:
    """
    מנהל קבצי עדכון שהורדו (staging) ומאומתים.  manifest חתום:
      {"v":1,"version":"29.0","files":{"student":{"file":..,"sha256":..,"size":..},"teacher":{...}}}
    """
    def __init__(self, data_dir, pub_hex, version):
        self.dir = os.path.join(data_dir, "update")
        self.pub, self.version = pub_hex, str(version)
        self._lock = threading.Lock()
        self.busy = False
        os.makedirs(self.dir, exist_ok=True)

    def newer(self, man, role):
        try:
            return bool(man) and role in man.get("files", {}) and vtuple(man["version"]) > vtuple(self.version)
        except Exception:
            return False

    def path_for(self, man, role):
        return os.path.join(self.dir, "%s_%s.exe" % (role, man["version"]))

    def staged_ok(self, man, role):
        p = self.path_for(man, role)
        try:
            return os.path.exists(p) and file_sha256(p) == man["files"][role]["sha256"].lower()
        except Exception:
            return False

    def stage_from_base(self, man, role, base):
        if not self.newer(man, role):
            return False
        if self.staged_ok(man, role):
            return True
        f = man["files"][role]
        return download_verified(base, f["file"], self.path_for(man, role), f["sha256"], f.get("size", 0))

    def stage_from_relay(self, man, role, fetch_fn, chunk=1 << 20):
        """fetch_fn(offset, length) -> (b64, total) או None. כותב ל-.part ומאמת SHA-256."""
        if not self.newer(man, role):
            return False
        if self.staged_ok(man, role):
            return True
        dest = self.path_for(man, role)
        part = dest + ".part"
        try:
            off, total = 0, None
            with open(part, "wb") as out:
                while total is None or off < total:
                    r = fetch_fn(off, chunk)
                    if not r:
                        raise IOError("relay")
                    b64, total = r
                    data = base64.b64decode(b64)
                    if not data:
                        raise IOError("empty")
                    out.write(data)
                    off += len(data)
            if file_sha256(part) != man["files"][role]["sha256"].lower():
                raise IOError("sha")
            if os.path.exists(dest):
                os.remove(dest)
            os.replace(part, dest)
            return True
        except Exception:
            try:
                os.remove(part)
            except Exception:
                pass
            return False

    def best_staged(self, role):
        """הקובץ הממתין בגרסה הכי גבוהה שגבוהה מהנוכחית (ללא אימות hash – האימות נעשה בעת ההורדה)."""
        best = None
        try:
            for fn in os.listdir(self.dir):
                if fn.startswith(role + "_") and fn.endswith(".exe"):
                    v = fn[len(role) + 1:-4]
                    if vtuple(v) > vtuple(self.version) and (best is None or vtuple(v) > vtuple(best[0])):
                        best = (v, os.path.join(self.dir, fn))
        except Exception:
            pass
        return best

    def cleanup(self, role=None, keep_roles=()):
        """מוחק קבצי עדכון ישנים / חלקיים."""
        try:
            for fn in os.listdir(self.dir):
                p = os.path.join(self.dir, fn)
                if fn.endswith(".part"):
                    if time.time() - os.path.getmtime(p) > 3600:
                        os.remove(p)
                    continue
                if not fn.endswith(".exe"):
                    continue
                r, _, v = fn[:-4].partition("_")
                if r in keep_roles:
                    continue
                if vtuple(v) <= vtuple(self.version):
                    os.remove(p)
        except Exception:
            pass

    def may_apply(self, ver, limit=3):
        """הגנה מלולאת עדכון: לא מנסים להחליף יותר מ-3 פעמים לאותה גרסה."""
        f = os.path.join(self.dir, "attempts.json")
        try:
            d = json.loads(open(f, "r", encoding="utf-8").read())
        except Exception:
            d = {}
        n = int(d.get(str(ver), 0))
        if n >= limit:
            return False
        d = {str(ver): n + 1}
        try:
            open(f, "w", encoding="utf-8").write(json.dumps(d))
        except Exception:
            pass
        return True

    def try_begin(self):
        with self._lock:
            if self.busy:
                return False
            self.busy = True
            return True

    def end(self):
        with self._lock:
            self.busy = False

# =====================================================================
#  6.  פרסום אוטומטי ל-GitHub (ענף release; קריאה דרך raw.githubusercontent.com)
# =====================================================================
def github_cfg_path():
    return os.path.join(os.path.dirname(keys_default_path()), "github.json")

def load_github_cfg():
    """{"repo": "owner/name", "token": "..."} – נשמר מקומית ליד keys.json, לעולם לא נכנס לאפליקציות."""
    try:
        d = json.loads(open(github_cfg_path(), "r", encoding="utf-8").read())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def save_github_cfg(repo, token):
    p = github_cfg_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(json.dumps({"repo": repo.strip(), "token": token.strip()}))

def github_raw_url(repo, branch="release"):
    return "https://raw.githubusercontent.com/%s/%s" % (repo.strip("/"), branch)

def _find_git():
    import shutil
    g = shutil.which("git")
    if g:
        return g
    for c in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if os.path.exists(c):
            return c
    return None

def github_push_release(repo, folder, token="", branch="release", remote=None):
    """דוחף את תוכן התיקייה כקומיט יחיד (בלי היסטוריה → המאגר לא מתנפח). מחזיר (הצלחה, הודעה)."""
    git = _find_git()
    if not git:
        return False, "git לא מותקן (התקן Git for Windows או הרץ: winget install Git.Git)"
    tmp = tempfile.mkdtemp(prefix="icad_pub_")
    try:
        for fn in os.listdir(folder):
            src = os.path.join(folder, fn)
            if os.path.isfile(src):
                import shutil
                shutil.copy2(src, os.path.join(tmp, fn))
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        auth = []
        if token:
            auth = ["-c", "http.extraheader=AUTHORIZATION: basic " + base64.b64encode(("x-access-token:" + token).encode()).decode()]
        def run(*a, timeout=600):
            return subprocess.run([git] + list(a), cwd=tmp, env=env, capture_output=True, text=True, timeout=timeout)
        for a in (("init", "-q"), ("checkout", "-q", "-b", branch), ("add", "-A"),
                  ("-c", "user.name=iCademiA", "-c", "user.email=build@icademia.local", "commit", "-q", "-m", "release")):
            r = run(*a)
            if r.returncode != 0:
                return False, (r.stderr or r.stdout).strip()[:300]
        r = run(*auth, "push", "--force", remote or "https://github.com/%s.git" % repo.strip("/"), "%s:refs/heads/%s" % (branch, branch))
        if r.returncode != 0:
            return False, (r.stderr or r.stdout).strip()[:400]
        return True, "ok"
    except Exception as e:
        return False, str(e)[:300]
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

def github_put_file(repo, token, path, data, branch="release", message="update"):
    """כותב/מחליף קובץ בודד בענף דרך ה-API (לרישיונות: בלי git). מחזיר (הצלחה, הודעה)."""
    base = "https://api.github.com/repos/%s/contents/%s" % (repo.strip("/"), path)
    hdr = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "User-Agent": "icademia"}
    sha = None
    try:
        r = urllib.request.urlopen(urllib.request.Request(base + "?ref=" + branch, headers=hdr), timeout=15)
        sha = json.loads(r.read().decode("utf-8")).get("sha")
    except Exception:
        pass
    body = {"message": message, "content": base64.b64encode(data).decode("ascii"), "branch": branch}
    if sha:
        body["sha"] = sha
    try:
        req = urllib.request.Request(base, data=json.dumps(body).encode("utf-8"), method="PUT", headers=dict(hdr, **{"Content-Type": "application/json"}))
        urllib.request.urlopen(req, timeout=30).read()
        return True, "ok"
    except Exception as e:
        return False, str(e)[:200]

# =====================================================================
#  7.  התקנה עצמית (הרצה ידנית של ה-exe מכל מקום) + מופע יחיד
# =====================================================================
_mutex_handles = []

def single_instance(name):
    """True אם זה המופע הראשון (Windows). בשאר המערכות תמיד True."""
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = ctypes.c_void_p
        k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        h = k.CreateMutexW(None, False, "Global\\" + name)
        if not h:
            return True
        _mutex_handles.append(h)
        return ctypes.get_last_error() != 183          # ERROR_ALREADY_EXISTS
    except Exception:
        return True

# השומר: עותק של התוכנה מחוץ לתיקייה שלה, ומשימה של Windows שרצה כל 2 דקות בתור המשתמש המחובר (גם על סוללה).
# כשהתוכנה פועלת הוא שומר את השם והכיתה; כשהיא לא פועלת הוא מחזיר מה שנמחק ומפעיל אותה.
GUARD_VBS = r"""On Error Resume Next
Set f = CreateObject("Scripting.FileSystemObject")
Set s = CreateObject("WScript.Shell")
c = f.GetParentFolderName(WScript.ScriptFullName) & "\StudentAgent.exe"
b = s.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\iCademiaGuard"
d = s.ExpandEnvironmentStrings("%PUBLIC%") & "\iCademiaAgent"
t = d & "\StudentAgent.exe"
keep = Array("student_name.txt", "name_locked.txt", "assigned_classes.json", "school_symbol.txt", "school_name.txt", "teacher_ip.txt", "computer_id.txt", "name_split.txt")
Set l = GetObject("winmgmts:\\.\root\cimv2").ExecQuery("select * from Win32_Process where Name='StudentAgent.exe'")
If l.Count > 0 Then
  If Not f.FolderExists(b) Then f.CreateFolder b
  For Each n In keep
    If f.FileExists(d & "\" & n) Then f.CopyFile d & "\" & n, b & "\" & n, True
  Next
Else
  If Not f.FolderExists(d) Then f.CreateFolder d
  For Each n In keep
    If f.FileExists(b & "\" & n) And Not f.FileExists(d & "\" & n) Then f.CopyFile b & "\" & n, d & "\" & n
  Next
  If Not f.FileExists(t) Then f.CopyFile c, t, True
  Err.Clear
  s.Run Chr(34) & t & Chr(34), 0, False
  If Err.Number <> 0 Then
    f.CopyFile c, t, True
    s.Run Chr(34) & t & Chr(34), 0, False
  End If
End If
"""
GUARD_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<Triggers><TimeTrigger><Repetition><Interval>PT2M</Interval></Repetition><StartBoundary>2026-01-01T00:00:00</StartBoundary></TimeTrigger>%s</Triggers>
<Principals><Principal id="A">%s</Principal></Principals>
<Settings><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
<StartWhenAvailable>true</StartWhenAvailable><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy></Settings>
<Actions Context="A"><Exec><Command>wscript.exe</Command><Arguments>//B //Nologo "%s"</Arguments></Exec></Actions>
</Task>"""

def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def ensure_guard(exe, admin=None):
    """מקים את השומר, או משאיר אותו כמו שהוא כשהוא תקין. מחזיר "full" / "user" / "" (לא הצליח).
    עם הרשאת מנהל (מיד אחרי ההתקנה) – ב-Program Files, ותלמיד לא יכול לבטל אותו. בלי הרשאה – אצל המשתמש עצמו."""
    try:
        full = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "iCademiaGuard")
        if admin is None: admin = is_admin()
        if not admin and os.path.exists(os.path.join(full, "guard.vbs")): return "full"
        import filecmp, shutil
        from xml.sax.saxutils import escape
        def st(*a): return subprocess.run(["schtasks"] + list(a), capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000)
        user = os.environ.get("USERNAME", "")
        # משימה שנוצרה פעם עם הרשאת מנהל לא ניתנת לשינוי בלי הרשאה, ולכן יש גם שם שני, של המשתמש עצמו
        own = ["iCademiaWatchdog", "iCademiaWatchdog_" + re.sub(r'[\\/:*?"<>|]', "_", user)]
        d, names = (full, ["iCademiaGuard"]) if admin else (os.path.join(os.environ["LOCALAPPDATA"], "iCademiaGuard"), own)
        os.makedirs(d, exist_ok=True)
        copy, vbs = os.path.join(d, "StudentAgent.exe"), os.path.join(d, "guard.vbs")
        if not (os.path.exists(copy) and filecmp.cmp(exe, copy)):       # משווה גודל ותאריך; קורא את הקובץ רק אם הם שונים
            shutil.copy2(exe, copy + ".new"); os.replace(copy + ".new", copy)
        def good(tn):
            r = st("/query", "/tn", tn, "/xml"); x = r.stdout.replace(b"\0", b"")
            return r.returncode == 0 and b"<DisallowStartIfOnBatteries>false" in x and b"guard.vbs" in x
        if not any(good(tn) for tn in names):
            if admin: who, logon = "<GroupId>S-1-5-32-545</GroupId>", "<LogonTrigger/>"
            else: who, logon = "<UserId>%s</UserId><LogonType>InteractiveToken</LogonType>" % escape(os.environ.get("USERDOMAIN", ".") + "\\" + user), ""
            x = os.path.join(tempfile.gettempdir(), "icad_guard_%d.xml" % os.getpid())
            try:
                with open(x, "w", encoding="utf-16") as f: f.write(GUARD_XML % (logon, who, escape(vbs)))
                if not any(st("/create", "/tn", tn, "/xml", x, "/f").returncode == 0 for tn in names): return ""
            finally:
                try: os.remove(x)
                except Exception: pass
        if _read_small(vbs) != GUARD_VBS.strip():
            with open(vbs, "w", encoding="ascii", newline="\r\n") as f: f.write(GUARD_VBS)
        if admin:
            for tn in own: st("/delete", "/tn", tn, "/f")
        return "full" if admin else "user"
    except Exception:
        return ""

def _read_small(path):
    try:
        return open(path, "r", encoding="utf-8").read().strip()
    except Exception:
        return ""

def self_install(exe_name, install_dir, version):
    """
    הרצה ידנית של ה-exe מ-USB / מהורדות / מכל תיקייה = התקנה: מעתיק ל-install_dir (מחליף גרסה ישנה,
    סוגר מופע ישן שרץ), מפעיל משם ויוצא.  אם כבר רץ מהמקום המותקן – רק מעדכן קובץ גרסה.
    מחזיר את הנתיב שבו הגרסה המותקנת יושבת (גם בהרצה מתוך קוד מקור / כשההעתקה נכשלה: None / sys.executable).
    """
    if not getattr(sys, "frozen", False):
        return None
    me = os.path.abspath(sys.executable)
    target = os.path.join(install_dir, exe_name)
    verf = os.path.join(install_dir, exe_name + ".ver")
    os.makedirs(install_dir, exist_ok=True)
    if me.lower() == os.path.abspath(target).lower():
        try:
            open(verf, "w", encoding="utf-8").write(str(version))
        except Exception:
            pass
        return target
    installed_newer = os.path.exists(target) and vtuple(_read_small(verf)) > vtuple(version)
    ok = installed_newer
    if not installed_newer:
        import shutil
        for _ in range(6):
            try:
                shutil.copy2(me, target)
                open(verf, "w", encoding="utf-8").write(str(version))
                ok = True
                break
            except Exception:
                subprocess.run(["taskkill", "/f", "/im", exe_name, "/fi", "PID ne %d" % os.getpid()],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
                time.sleep(1.0)
    if ok and os.path.exists(target):
        try:
            subprocess.Popen([target], cwd=install_dir, close_fds=True, env=clean_env(), creationflags=0x08000000 | 0x00000008,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(0.5)
            os._exit(0)
        except Exception:
            pass
    return me            # לא הצלחנו להתקין – רצים במקום (עדכונים יחליפו את הקובץ הזה)

# =====================================================================
#  8.  הצפנת הענן: מפתח בית ספר, חדרים סודיים, אישור מורים
#  - האדמין יוצר מפתח K לכל בית ספר, ושולח אותו למורה שאישר: מוצפן למפתח X25519 של המורה,
#    וחתום ב-GitHub Actions (ICAD_SEED) כדי שאיש לא יוכל לשתול מפתח מזויף.
#  - המורה מעביר את K לתלמידים רק ברשת המקומית, יחד עם האישור החתום (התלמיד בודק את החתימה).
#  - עם K: שמות החדרים בענן סודיים, וכל הודעה מוצפנת ומאומתת (HMAC-SHA256). מהיר מאוד: hashlib בלבד.
# =====================================================================
import hmac as _hmac

_X_P = 2 ** 255 - 19

def x25519(k32, u32):
    """RFC 7748."""
    k = bytearray(k32); k[0] &= 248; k[31] &= 127; k[31] |= 64
    k = int.from_bytes(k, "little")
    x1 = int.from_bytes(u32, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in range(254, -1, -1):
        kt = (k >> t) & 1
        swap ^= kt
        if swap: x2, x3, z2, z3 = x3, x2, z3, z2
        swap = kt
        A = (x2 + z2) % _X_P; AA = A * A % _X_P; B = (x2 - z2) % _X_P; BB = B * B % _X_P; E = (AA - BB) % _X_P
        C = (x3 + z3) % _X_P; D = (x3 - z3) % _X_P; DA = D * A % _X_P; CB = C * B % _X_P
        x3 = (DA + CB) ** 2 % _X_P; z3 = x1 * (DA - CB) ** 2 % _X_P
        x2 = AA * BB % _X_P; z2 = E * (AA + 121665 * E) % _X_P
    if swap: x2, x3, z2, z3 = x3, x2, z3, z2
    return (x2 * pow(z2, _X_P - 2, _X_P) % _X_P).to_bytes(32, "little")

_X_BASE = (9).to_bytes(32, "little")

def _hm(k, m):
    return _hmac.new(k, m, hashlib.sha256).digest()

def key_id(K):
    return _hm(K, b"icad-kid").hex()[:16]

def secret_room(K, sym, suffix, window):
    return "ic5_" + _hm(_hm(K, b"icad-room"), ("%s|%s|%d" % (sym, suffix, window)).encode()).hex()[:24]

def _keystream(ke, nonce, n):
    out = bytearray(); c = 0
    while len(out) < n:
        out += _hm(ke, nonce + c.to_bytes(4, "big")); c += 1
    return bytes(out[:n])

def seal(K, data, aad=""):
    """data: bytes. aad = שם החדר, כך שאי אפשר להעביר הודעה לחדר/חלון אחר."""
    ke, km = _hm(K, b"icad-enc"), _hm(K, b"icad-mac")
    nonce = secrets.token_bytes(12)
    n = len(data)
    ct = (int.from_bytes(data, "big") ^ int.from_bytes(_keystream(ke, nonce, n), "big")).to_bytes(n, "big") if n else b""
    tag = _hm(km, aad.encode() + b"|" + nonce + ct)[:16]
    return "ICAD_ENC:" + b64u(nonce + ct + tag)

def open_sealed(K, txt, aad=""):
    """מחזיר (bytes, nonce) או (None, None)."""
    try:
        raw = b64u_d(txt.strip()[9:])
        if len(raw) < 28: return None, None
        nonce, ct, tag = raw[:12], raw[12:-16], raw[-16:]
        km = _hm(K, b"icad-mac")
        if not _hmac.compare_digest(tag, _hm(km, aad.encode() + b"|" + nonce + ct)[:16]): return None, None
        n = len(ct)
        pt = (int.from_bytes(ct, "big") ^ int.from_bytes(_keystream(_hm(K, b"icad-enc"), nonce, n), "big")).to_bytes(n, "big") if n else b""
        return pt, nonce
    except Exception:
        return None, None

def grant_kek(shared, tpub, epub):
    return _hm(shared, b"icad-grant|" + tpub + epub)

def unwrap_grant(p, tsk):
    """המורה פותח את המפתח שנשלח אליו. מחזיר K או None."""
    try:
        tpub, epub = bytes.fromhex(p["tpub"]), bytes.fromhex(p["epub"])
        kek = grant_kek(x25519(tsk, epub), tpub, epub)
        wk = bytes.fromhex(p["wk"])
        if not _hmac.compare_digest(bytes.fromhex(p["wmac"]), _hm(kek, b"mac|" + wk)[:16]): return None
        K = bytes(a ^ b for a, b in zip(wk, _hm(kek, b"wrap")))
        return K if key_id(K) == p.get("kid") else None
    except Exception:
        return None

def load_or_create_xkey(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
        sk = bytes.fromhex(d["sk"])
        if len(sk) == 32: return sk, x25519(sk, _X_BASE).hex()
    except Exception:
        pass
    sk = secrets.token_bytes(32)
    try:
        with open(path, "w", encoding="utf-8") as f: json.dump({"sk": sk.hex()}, f)
    except Exception:
        pass
    return sk, x25519(sk, _X_BASE).hex()

class CloudKey:
    """מפתח הענן לכל סמל מוסד, נשמר עם האישור החתום שממנו הגיע (כדי להעביר אותו לתלמידים)."""
    def __init__(self, path, pub_hex, symbol_fn):
        self.path, self.pub, self.sym = path, pub_hex, symbol_fn
        self.lock = threading.Lock()
        try:
            d = json.load(open(path, encoding="utf-8"))
            self.d = d if isinstance(d, dict) else {}
        except Exception:
            self.d = {}
        self._cache = {}

    def _rec(self):
        return self.d.get(str(self.sym() or ""))

    def key(self):
        r = self._rec()
        if not r: return None
        k = self._cache.get(r["k"])
        if k is None:
            k = self._cache[r["k"]] = bytes.fromhex(r["k"])
        return k

    def kid(self):
        r = self._rec(); return r["kid"] if r else ""

    def grant(self):
        r = self._rec(); return r.get("grant") if r else None

    def _store(self, sym, K, p, blob):
        with self.lock:
            old = self.d.get(sym)
            if old and float(old.get("ts", 0)) >= float(p.get("ts", 0)): return False
            self.d[sym] = {"k": K.hex(), "kid": key_id(K), "ts": float(p.get("ts", 0)), "grant": blob}
            try:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f: json.dump(self.d, f)
                os.replace(tmp, self.path)
            except Exception:
                pass
            return True

    def _check(self, blob):
        p = open_blob(blob, self.pub) if isinstance(blob, dict) else None
        if not isinstance(p, dict) or p.get("kind") != "key_grant": return None
        sym = str(self.sym() or "")
        return p if sym and str(p.get("sym")) == sym else None

    def accept_grant(self, blob, tsk, tpub_hex):
        """מורה: אישור שנשלח אליו מהאדמין."""
        p = self._check(blob)
        if not p or p.get("tpub") != tpub_hex: return False
        K = unwrap_grant(p, tsk)
        return bool(K) and self._store(str(p["sym"]), K, p, blob)

    def accept_key(self, k_hex, blob):
        """תלמיד: מפתח שהמורה העביר ברשת המקומית, עם האישור החתום."""
        p = self._check(blob)
        try: K = bytes.fromhex(str(k_hex))
        except Exception: return False
        if not p or len(K) != 32 or key_id(K) != p.get("kid"): return False
        return self._store(str(p["sym"]), K, p, blob)


# =====================================================================
#  9.  ממסר ענן משלנו (Cloudflare), עם ntfy.sh כגיבוי
#  ntfy.sh הציבורי מגביל כל כתובת אינטרנט ל-250 הודעות ביום, וכל בית הספר יוצא מכתובת אחת.
#  לכן ההודעות עוברות קודם דרך הממסר שלנו (relay/worker.js, אותו API), ורק אם הוא לא זמין – ntfy.sh.
#  כתובת הממסר: CLOUD_RELAYS כאן, או relay.json בענף release (מתעדכן בלי גרסה חדשה).
# =====================================================================
import urllib.error
NTFY = "https://ntfy.sh"
CLOUD_RELAYS = ["https://icad-relay.milim-baderech.workers.dev"]     # הממסר שלנו (גם relay.json בענף release יכול לעדכן)
_relay = {"list": [], "bad": {}, "lock": threading.Lock(), "cache": None}
_RELAY_RE = re.compile(r"^https://[A-Za-z0-9.-]{3,200}(/[A-Za-z0-9._/-]*)?$")

def _set_relays(lst):
    good = []
    for u in (lst or []):
        u = str(u).strip().rstrip("/")
        if _RELAY_RE.match(u) and u != NTFY and u not in good: good.append(u)
    with _relay["lock"]: _relay["list"] = good[:3]
    return good

def relay_bases():
    with _relay["lock"]: lst = list(_relay["list"])
    for u in CLOUD_RELAYS:
        u = u.rstrip("/")
        if u not in lst: lst.append(u)
    return lst

def relay_refresh(base):
    """קורא relay.json ממקור העדכונים (ענף release) ושומר עותק מקומי למקרה שאין רשת."""
    try:
        d = json.loads(read_source(base, "relay.json", timeout=8, max_bytes=4096).decode("utf-8"))
        got = _set_relays(d.get("relays") if isinstance(d, dict) else [])
        if got and _relay["cache"]:
            try: open(_relay["cache"], "w", encoding="utf-8").write(json.dumps({"relays": got}))
            except Exception: pass
        return got
    except Exception:
        return None

def start_relay_updater(get_base, cache_path):
    """רקע: טוען את העותק המקומי מיד, ואז מרענן מהענף release כל שעה. לא מעכב את עליית התוכנה."""
    _relay["cache"] = cache_path
    try: _set_relays(json.loads(open(cache_path, "r", encoding="utf-8").read()).get("relays"))
    except Exception: pass
    def loop():
        while True:
            try:
                b = get_base()
                if b: relay_refresh(b)
            except Exception: pass
            time.sleep(3600)
    threading.Thread(target=loop, daemon=True).start()

# מזהה הרשת שהממסר נתן לנו: מחשבים שיוצאים לאינטרנט מאותו מקום (אותו בית ספר) מקבלים אותו מזהה. ריק = לא ידוע
_net_id = [""]
def net_id(): return _net_id[0]
def note_net(v): _net_id[0] = str(v or "")[:32]

class _Body:
    def __init__(self, b): self._b = b
    def read(self, n=-1): return self._b if n is None or n < 0 else self._b[:n]
    def __enter__(self): return self
    def __exit__(self, *a): return False

def cloud_urlopen(req, timeout=5, context=None):
    """כמו urllib.request.urlopen. בקשה ל-ntfy.sh הולכת קודם לממסר שלנו, ואם הוא נכשל – ל-ntfy.sh.
    כל כתובת אחרת עוברת כרגיל. כתובת שנכשלה נדחית לסוף התור ל-5 דקות, כדי לא להאט."""
    url = req if isinstance(req, str) else req.full_url
    if not url.startswith(NTFY + "/"):
        return urllib.request.urlopen(req, timeout=timeout, context=context)
    path = url[len(NTFY):]
    data = None if isinstance(req, str) else req.data
    method = "GET" if isinstance(req, str) else req.get_method()
    headers = {} if isinstance(req, str) else dict(req.header_items())
    now = time.time()
    bases = relay_bases() + [NTFY]
    bases.sort(key=lambda b: _relay["bad"].get(b, 0) > now)       # sort יציב: התקינים קודם, לפי הסדר
    err = None
    for b in bases:
        try:
            r2 = urllib.request.Request(b + path, data=data, method=method, headers=headers)
            with urllib.request.urlopen(r2, timeout=timeout, context=context or _ssl) as r:
                body, hdrs = r.read(), r.headers
            if body.lstrip()[:1] == b"<":
                raise IOError("blocked by network filter")              # דף חסימה של מסנן תוכן
            note_server_date(hdrs); note_net(hdrs.get("X-Icad-Net"))
            _relay["bad"].pop(b, None)
            return _Body(body)
        except urllib.error.HTTPError as e:
            if e.code in (400, 413): raise                                 # בקשה פגומה – לא יעזור לנסות במקום אחר
            err = e; _relay["bad"][b] = now + 300
        except Exception as e:
            err = e; _relay["bad"][b] = now + 300
    raise err or IOError("cloud unreachable")

def cloud_poll_url(topics, since):
    """בקשה אחת לכמה חדרים (ntfy והממסר תומכים בפסיק)."""
    return "%s/%s/json?poll=1&since=%s" % (NTFY, ",".join(topics), since)


# =====================================================================
#  10.  רשימת בתי הספר מהרישיונות החתומים שהאדמין הוציא
# =====================================================================
def schools_from_licenses(base, pub_hex):
    """[(סמל, שם)] מכל רישיון חתום ותקף בענף release. רק אחרי בדיקת חתימה."""
    out = []
    for tok in fetch_license_bundle(base):
        try:
            p = parse_token(tok, pub_hex)
            if not isinstance(p, dict) or p.get("revoked"): continue
            sy, nm = str(p.get("sym", "")).strip(), str(p.get("school", "")).strip()
            if sy.isdigit() and nm: out.append((sy, nm[:120]))
        except Exception:
            pass
    return out


# =====================================================================
# 11. פקודות מהאדמין (ADMIN_CMD): שחרור נעילה והודעות, לפי בית ספר / שכבה / כיתה / מחשב
# =====================================================================
def norm_cls(n):
    t = str(n or "").strip()
    if t.startswith("כיתה"): t = t[4:]
    return "".join(ch for ch in t if ch not in " \t'\"׳״-_").lower()

def grade_of(n):
    """שכבה = האותיות שלפני המספר: ח1 → ח, י״א2 → יא."""
    t = norm_cls(n); i = 0
    while i < len(t) and not t[i].isdigit(): i += 1
    return t[:i]

def admin_match(scope, comp, classes):
    lvl = (scope or {}).get("level")
    vals = [str(v) for v in ((scope or {}).get("values") or [])]
    if lvl == "school": return True
    if lvl == "computer": return str(comp) in vals
    if lvl == "class":
        nv = {norm_cls(v) for v in vals}
        return any(norm_cls(c) in nv for c in (classes or []))
    if lvl == "grade":
        gv = {norm_cls(v) for v in vals}
        return any(grade_of(c) in gv for c in (classes or []))
    return False

_LINK_RE = re.compile(r"https?://[^\s<>\"]+", re.I)

def split_link(text):
    """קישור בהודעה מהאדמין → (הטקסט להצגה, הקישור או ""). האדמין שולח את הקישור כשורה האחרונה של ההודעה,
    כך שגרסאות ישנות מציגות אותו כטקסט. שורה כזו מוסרת מהטקסט; קישור שנכתב בתוך המשפט נשאר בו."""
    text = str(text or "").strip()
    head, _, last = text.rpartition("\n")
    if _LINK_RE.fullmatch(last.strip()): return head.strip(), last.strip()
    m = _LINK_RE.search(text)
    return text, (m.group(0).rstrip(".,;:!?)]}'") if m else "")

def link_label(url):
    """כיתוב הכפתור, עם שם האתר כדי שיהיה ברור לאן הוא מוביל."""
    host = re.sub(r"^https?://([^/?#]*@)?", "", url, flags=re.I)
    host = re.split(r"[/?#]", host)[0]
    return "🔗 פתיחת הקישור" + (f"\n{host[:45]}" if host else "")

def admin_cmd_ok(p, seen, sym):
    """פקודה טרייה (עד ttl, לכל היותר 30 דקות), של בית הספר הזה, ולא שהתקבלה כבר."""
    i = str(p.get("id") or "")
    if not i or i in seen: return False
    try: age = cloud_time() - float(p.get("ts") or 0)
    except Exception: return False
    try: ttl = min(float(p.get("ttl") or 900), 1800)
    except Exception: ttl = 900
    if age > ttl or age < -300: return False
    if sym and str(p.get("school_symbol") or "") not in ("", str(sym)): return False
    if len(seen) > 2000: seen.clear()
    seen.add(i)
    return True

# =====================================================================
# 12. מצב הנעילה אצל המורה: מחשב שעלה מחדש והתחבר מקבל בתשובה אם הוא אמור להיות נעול או משוחרר
# =====================================================================
LOCK_SLACK = 3.0               # שניות: הפרשי זמן קטנים בין הודעות לא נחשבים שינוי

class LockBook:
    """מחשב -> (נעול?, מתי נקבע). הזמנים לפי השעון של המחשב הזה בלבד; ברשת עובר "לפני כמה שניות",
    כך ששעון לא מכוון אצל תלמיד או מורה אחרת לא משנה."""
    KEEP = 8 * 3600            # יום לימודים: נעילה מאתמול לא חוזרת

    def __init__(self):
        self.want = {}
        self._lock = threading.Lock()

    def note(self, payload):
        """פקודת נעילה/שחרור שנשלחה (ממני, ממורה אחרת ברשת או מהאדמין)."""
        on = {"LOCK": True, "UNLOCK": False}.get(payload.get("command"))
        if on is None: return
        tg, now = payload.get("targets"), time.time()
        with self._lock:
            if not isinstance(tg, list) or "ALL" in tg:
                self.want.clear(); tg = ["ALL"]
            for c in tg: self.want[str(c)] = (on, now)

    def _get(self, comp, now):
        w = max((self.want[k] for k in (comp, "ALL") if k in self.want), key=lambda x: x[1], default=None)
        return w if w and now - w[1] < self.KEEP else None

    def seen(self, comp, tel):
        """דיווח טרי של תלמיד: נעילה שלא הכרתי (התוכנה שלי נפתחה מחדש), או שחרור אצלו (קוד SOS, מורה אחרת)."""
        now = time.time()
        try: ago = float(tel["lock_ago"])
        except Exception: return                       # סוכן ישן
        with self._lock:
            w = self._get(comp, now)
            if tel.get("is_locked") != (w[0] if w else False) and (w is None or now - ago > w[1] + LOCK_SLACK):
                self.want[comp] = (bool(tel.get("is_locked")), now - ago)

    def state(self, comp):
        now = time.time()
        with self._lock: w = self._get(comp, now)
        return {"on": w[0], "age": round(now - w[1], 1)} if w else None

# =====================  שם ייחודי למחשבים ששמם ב-Windows זהה  =====================
# המורה מזהה מחשב לפי שמו. מחשבים שהוכנו מאותו דיסק נקראים כולם PC_User, ולכן דרסו זה את זה על הלוח
# ופקודה לאחד הגיעה לכולם. רק להם מוסיפים סיומת קבועה; לכל שאר המחשבים השם (והמושב ברישיון) לא משתנה.
SHARED_NAMES = ("pc_user",)

def _smbios_uuid():
    """המזהה שצרוב בלוח האם (בלי הרשאת מנהל ובלי להריץ תוכנה). ריק אם אין או שהיצרן לא מילא אותו."""
    try:
        import ctypes
        f = ctypes.windll.kernel32.GetSystemFirmwareTable
        f.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]; f.restype = ctypes.c_uint32
        n = f(0x52534D42, 0, None, 0)                       # 'RSMB'
        if not n: return ""
        buf = ctypes.create_string_buffer(n)
        if f(0x52534D42, 0, buf, n) != n: return ""
        return parse_smbios_uuid(buf.raw[8:])
    except Exception: return ""

def parse_smbios_uuid(d):
    i = 0
    while i + 4 <= len(d):
        t, ln = d[i], d[i + 1]
        if ln < 4 or t == 127: break
        if t == 1 and ln >= 24:
            u = d[i + 8:i + 24]
            return "" if len(u) < 16 or len(set(u)) < 5 else u.hex()      # אפסים / FF = לא מולא
        j = d.find(b"\0\0", i + ln)
        if j < 0: break
        i = j + 2
    return ""

def _machine_guid():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | 0x0100) as k:
            return str(winreg.QueryValueEx(k, "MachineGuid")[0])
    except Exception: return ""

def hardware_id(data_dir):
    """מזהה קצר וקבוע של המחשב עצמו, גם כששני מחשבים נקראים באותו שם ב-Windows."""
    hw = _smbios_uuid()
    if hw: seed = hw + "|" + _machine_guid()
    else:                                                   # אין מזהה חומרה: מזהה אקראי שנשמר בקובץ
        p = os.path.join(data_dir, "computer_id.txt")
        try: seed = open(p, encoding="utf-8").read().strip()
        except Exception: seed = ""
        if not seed:
            seed = secrets.token_hex(16)
            try:
                with open(p, "w", encoding="utf-8") as f: f.write(seed)
            except Exception: pass
    return hashlib.sha256(seed.encode()).hexdigest()[:10].upper()

def unique_computer_name(name, data_dir, hw=None):
    """שם המחשב כמו שהמורה רואה אותו. סיומת מקבלים רק PC_User, ומחשב שתוכנת מורה מצאה לו כפיל (split_name)."""
    try: split = open(os.path.join(data_dir, "name_split.txt"), encoding="utf-8").read().strip() == name
    except Exception: split = False
    if not split and str(name).strip().lower() not in SHARED_NAMES: return name
    return f"{name}-{(hw or hardware_id(data_dir))[:5]}"

def split_name(name, data_dir, hw):
    with open(os.path.join(data_dir, "name_split.txt"), "w", encoding="utf-8") as f: f.write(name)
    return unique_computer_name(name, data_dir, hw)

class TwinNames:
    """אצל המורה: שני מחשבים שונים (hw שונה) שמדווחים באותו שם לסירוגין. בעל המזהה הקטן שומר על השם,
    וכך כל המורות בוחרות באותו מחשב. החלפת מזהה חד-פעמית של מחשב אחד לא נחשבת כפילות."""
    LIVE = 120
    def __init__(self): self.d, self.lock = {}, threading.Lock()
    def extra(self, comp, hw):
        if not comp or not hw: return False
        now = time.monotonic()
        with self.lock:
            m = self.d.setdefault(str(comp), {})
            for k in [k for k, v in m.items() if now - v[1] > self.LIVE]: del m[k]
            m.setdefault(hw, [now, now])[1] = now
            first, last = m[hw]
            return any(k < hw and l > first and last > f for k, (f, l) in m.items() if k != hw)
