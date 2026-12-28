# -*- coding: utf-8 -*-
"""הערוץ המהיר מול הממסר האמיתי שרץ מקומית (tests/relay_local.mjs)."""
import json, os, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_lane

B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8799"
W = int(time.time() // 600)
CMD, CMD2, TEL, OTHER = f"ic274_9_commands_{W}", f"ic274_9_commands_{W + 1}", f"ic274_9_telemetry_{W}", f"ic274_8_commands_{W}"

def post(room, text):
    urllib.request.urlopen(urllib.request.Request(f"{B}/{room}", data=text.encode("utf-8"), method="POST"), timeout=5).read()

def until(fn, t=8):
    end = time.time() + t
    while time.time() < end:
        if fn(): return True
        time.sleep(.01)
    return False

def texts(box): return [json.loads(l)["message"] for l in box]

for i in range(50):
    try: urllib.request.urlopen(B + "/v1/health", timeout=2).read(); break
    except Exception: time.sleep(.5)
rooms, opened = [CMD], []
stu, tea = [], []
s = icad_lane.Lane(lambda: B, lambda: list(rooms), stu.extend, on_open=lambda: opened.append(1)).start()
t = icad_lane.Lane(lambda: B, lambda: [TEL], tea.extend).start()
assert until(lambda: s.up and t.up, 12), (s.err, t.err)

t0 = time.time(); post(CMD, "נעילה " + "א" * 1500)
assert until(lambda: stu) and texts(stu)[0].startswith("נעילה"), stu
print("command reached the student in %d ms" % ((time.time() - t0) * 1000))
post(OTHER, "x"); post(TEL, "stored"); assert until(lambda: len(tea) == 1)
assert s.publish(TEL, "חי") and until(lambda: "חי" in texts(tea)), tea
stored = urllib.request.urlopen(f"{B}/{TEL}/json?poll=1&since=1h", timeout=5).read().decode()
assert "stored" in stored and "חי" not in stored, "a live report must not be stored"
s.publish("evil", "x"); s.ws.send("not json"); s.ws.send("[]"); s.ws.send("null")
rooms[:] = [CMD2]; time.sleep(3); post(CMD, "ישן"); post(CMD2, "חדש")            # החדרים מתחלפים כל 10 דקות
assert until(lambda: "חדש" in texts(stu)) and "ישן" not in texts(stu) and len(stu) == 2, texts(stu)
s.ws.close(); assert until(lambda: len(opened) == 2, 15), "no reconnect"
post(CMD2, "אחרי ניתוק"); assert until(lambda: "אחרי ניתוק" in texts(stu))
bad = icad_lane.Lane(lambda: B + "/nothing", lambda: [CMD], stu.extend).start()        # ממסר ישן בלי הערוץ: לא נופל, פשוט אין ערוץ
assert until(lambda: bad.err, 10) and not bad.up and not bad.publish(TEL, "x")
# מזהה הרשת: שני מחשבים מאותו מקום מקבלים אותו מזהה, גם בערוץ וגם בסקר, ולקוח ישן לא מקבל הודעה נוספת
nets = []
a = icad_lane.Lane(lambda: B, lambda: [CMD], stu.extend, on_net=nets.append).start(); b = icad_lane.Lane(lambda: B, lambda: [TEL], tea.extend, on_net=nets.append).start()
hdr = urllib.request.urlopen(f"{B}/{TEL}/json?poll=1&since=1h", timeout=5).headers.get("X-Icad-Net")
assert until(lambda: len(nets) == 2, 12) and nets[0] == nets[1] == hdr and len(hdr) == 16, (nets, hdr)
assert not any('"event":"net"' in l for l in stu + tea)
print("fast lane OK")
