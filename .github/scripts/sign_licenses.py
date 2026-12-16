# -*- coding: utf-8 -*-
"""חתימת רישיונות בענן (GitHub Actions) עבור אדמין הרשת.
   sign_licenses.py sign <release_dir>      חותם לפי REQ ומעדכן licenses.json + license_codes.json
   sign_licenses.py broadcast <release_dir> משדר למורים (ntfy) את הרישיונות שנחתמו בבקשה הזו
   בקשה יכולה לכלול גם releases: [{sym, comps:[...]}] – שחרור מושבים חתום (רק האדמין משחרר מושבים).
   השחרור נכתב ל-seat_releases.json, והמורה מוחק כל מושב שנתפס לפני זמן השחרור.
   המפתח הפרטי מגיע רק מהסוד ICAD_SEED ולא נכתב לשום קובץ."""
import datetime, json, os, re, sys, time, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
import icad_core as core

mode, rel = sys.argv[1], sys.argv[2]
LIC, CODES = os.path.join(rel, "licenses.json"), os.path.join(rel, "license_codes.json")
REL = os.path.join(rel, "seat_releases.json")
GRANTS = os.path.join(rel, "key_grants.json")
req = json.loads(os.environ["REQ"])
rid = str(req.get("id", ""))[:40]
if not re.fullmatch(r"[A-Za-z0-9_-]{6,40}", rid):
    sys.exit("bad request id")
ops = req.get("ops") or []
releases = req.get("releases") or []
grants = req.get("grants") or []
if not isinstance(ops, list) or not isinstance(releases, list) or not isinstance(grants, list) or not 1 <= len(ops) + len(releases) + len(grants) <= 60:
    sys.exit("bad ops")
COMP_RE = re.compile(r"(T:)?[^\x00-\x1f]{1,80}")

def load(p):
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

if mode == "sign":
    seed_hex = (os.environ.get("ICAD_SEED") or "").strip()
    if len(seed_hex) != 64:
        sys.exit("Missing secret ICAD_SEED")
    seed = bytes.fromhex(seed_hex)
    pub = core.pubkey_from_seed(seed).hex()
    if pub != os.environ["EXPECTED_PUB"]:
        sys.exit("ICAD_SEED does not match the public key built into the installed apps - refusing to sign")
    lic = load(LIC).get("licenses") or {}
    codes = load(CODES)
    today = datetime.date.today().isoformat()
    for op in ops:
        sym = str(op["sym"]).strip()
        if not re.fullmatch(r"\d{1,9}", sym):
            sys.exit("bad symbol %r" % sym)
        seats = int(op["seats"])
        if not 0 <= seats <= 65535:
            sys.exit("bad seats for %s" % sym)
        exp = datetime.date.fromisoformat(str(op["expires"])).isoformat()
        prev = core.parse_token(lic.get(sym, ""), pub) if lic.get(sym) else None
        serial = max(int(time.time()), (int(prev.get("serial", 0)) + 1) if prev else 0,
                     int((codes.get(sym) or {}).get("serial", 0)) + 1)
        payload = {"v": 1, "id": "L-" + sym, "serial": serial, "sym": sym, "school": str(op.get("school", ""))[:120],
                   "seats": seats, "expires": exp, "revoked": bool(op.get("revoked", False)), "issued": today}
        tok = core.make_token(seed, payload)
        code = core.make_compact(seed, payload) or ""
        chk = core.parse_token(tok, pub)
        if not chk or chk["serial"] != serial or (code and core.parse_token(code, pub)["serial"] != serial):
            sys.exit("self-check failed for %s" % sym)
        lic[sym] = tok
        codes[sym] = {"req": rid, "serial": serial, "code": code}
        print("signed %s seats=%d expires=%s revoked=%s serial=%d" % (sym, seats, exp, payload["revoked"], serial))
    json.dump({"v": 1, "licenses": lic, "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")},
              open(LIC, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(codes, open(CODES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rels = load(REL)
    for r in releases:
        sym = str(r["sym"]).strip()
        comps = [str(c) for c in (r.get("comps") or [])]
        if not re.fullmatch(r"\d{1,9}", sym) or not 1 <= len(comps) <= 200 or not all(COMP_RE.fullmatch(c) for c in comps):
            sys.exit("bad release for %r" % sym)
        blob = core.sign_blob(seed, {"v": 1, "kind": "seat_release", "sym": sym, "comps": comps, "ts": int(time.time()), "req": rid})
        if (core.open_blob(blob, pub) or {}).get("comps") != comps:
            sys.exit("self-check failed for release %s" % sym)
        lst = rels.get(sym) if isinstance(rels.get(sym), list) else []
        rels[sym] = (lst + [blob])[-40:]
        print("released %d seats at %s: %s" % (len(comps), sym, ", ".join(comps)))
    json.dump(rels, open(REL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # אישור מורה: המפתח כבר מוצפן בדפדפן של האדמין למפתח של המורה. כאן רק חותמים, כדי שאי אפשר לשתול מפתח מזויף.
    gr = load(GRANTS)
    HEX = lambda v, n: isinstance(v, str) and re.fullmatch("[0-9a-f]{%d}" % n, v)
    for g in grants:
        sym = str(g.get("sym", "")).strip()
        if not re.fullmatch(r"\d{1,9}", sym) or not (HEX(g.get("tpub"), 64) and HEX(g.get("epub"), 64) and HEX(g.get("wk"), 64) and HEX(g.get("wmac"), 32) and HEX(g.get("kid"), 16)):
            sys.exit("bad grant for %r" % sym)
        payload = {"v": 1, "kind": "key_grant", "sym": sym, "tpub": g["tpub"], "epub": g["epub"], "wk": g["wk"], "wmac": g["wmac"],
                   "kid": g["kid"], "ts": time.time(), "req": rid}
        blob = core.sign_blob(seed, payload)
        if (core.open_blob(blob, pub) or {}).get("tpub") != g["tpub"]:
            sys.exit("self-check failed for grant %s" % sym)
        lst = gr.get(sym) if isinstance(gr.get(sym), list) else []
        gr[sym] = (lst + [blob])[-60:]
        print("granted cloud key %s to teacher %s... at %s" % (g["kid"], g["tpub"][:12], sym))
    json.dump(gr, open(GRANTS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

elif mode == "broadcast":
    lic = load(LIC).get("licenses") or {}
    hdr = {"User-Agent": "Mozilla/5.0", "Content-Type": "text/plain; charset=utf-8"}
    # שולחים גם לממסר שלנו (relay.json) וגם ל-ntfy.sh, כדי שכל מחשב יקבל בכל ערוץ שזמין לו
    relays = [u.rstrip("/") for u in (load(os.path.join(rel, "relay.json")).get("relays") or []) if str(u).startswith("https://")]
    def post(topic, body):
        ok, last = False, None
        for base in relays + ["https://ntfy.sh"]:
            try:
                urllib.request.urlopen(urllib.request.Request(base + "/" + topic, data=body.encode("utf-8"), method="POST", headers=hdr), timeout=15).read(); ok = True
            except Exception as e:
                last = e; print("post warning", base, e)
        if not ok: raise last
    rels = load(REL)
    for r in releases:
        sym = str(r["sym"])
        blob = next((b for b in reversed(rels.get(sym) or []) if '"req":"%s"' % rid in b.get("payload", "")), None)
        if not blob:
            continue
        room = "ic274_%s_commands_%d" % (sym, int(time.time() // 600))
        pkt = "ICAD_PKT:" + json.dumps({"command": "SEAT_RELEASE", "school_symbol": sym, "blob": blob, "ts": time.time()}, ensure_ascii=False)
        try:
            post(room, pkt)
        except Exception as e:
            print("broadcast warning", sym, e)
        print("broadcast release", sym)
    gr = load(GRANTS)
    for sym in sorted({str(g["sym"]) for g in grants}):
        blobs = [b for b in (gr.get(sym) or []) if '"req":"%s"' % rid in b.get("payload", "")]
        room = "ic274_%s_commands_%d" % (sym, int(time.time() // 600))
        for blob in blobs:
            pkt = "ICAD_PKT:" + json.dumps({"command": "KEY_GRANT", "school_symbol": sym, "blob": blob, "ts": time.time()}, ensure_ascii=False)
            try:
                post(room, pkt)
            except Exception as e:
                print("broadcast warning", sym, e)
        print("broadcast grants", sym, len(blobs))
    for sym in sorted({str(o["sym"]) for o in ops}):
        tok = lic.get(sym)
        if not tok:
            continue
        room = "ic274_%s_commands_%d" % (sym, int(time.time() // 600))
        pkt = "ICAD_PKT:" + json.dumps({"command": "LICENSE_TOKEN", "school_symbol": sym, "token": tok, "ts": time.time()}, ensure_ascii=False)
        for topic, body in ((room, pkt), ("ic280_lic_" + sym, tok)):
            try:
                post(topic, body)
            except Exception as e:
                print("broadcast warning", sym, e)
        print("broadcast", sym)
