# -*- coding: utf-8 -*-
"""מצב הנעילה אצל המורה (icad_core.LockBook): מהיר, רץ בכל מערכת."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import icad_core as core

b = core.LockBook()
assert b.state("A") is None
b.seen("A", {"is_locked": False}); assert b.state("A") is None                      # סוכן ישן
b.note({"command": "LOCK", "targets": ["A", "B"]}); assert b.state("A")["on"] and b.state("C") is None
b.seen("A", {"is_locked": False, "lock_ago": 500}); assert b.state("A")["on"]        # עלה מחדש ופתוח: עדיין אמור להיות נעול
b.want["A"] = (True, time.time() - 60)
b.seen("A", {"is_locked": False, "lock_ago": 2}); assert not b.state("A")["on"]      # שוחרר ב-SOS אחרי הנעילה
b.note({"command": "UNLOCK", "targets": ["B"]})
b.seen("B", {"is_locked": True, "lock_ago": 60}); assert not b.state("B")["on"]      # עלה נעול, אבל המורה כבר שחררה
b.seen("C", {"is_locked": True, "lock_ago": 60}); assert 59 < b.state("C")["age"] < 62   # תוכנת המורה נפתחה מחדש
b.note({"command": "UNLOCK", "targets": ["ALL"]}); assert not b.state("C")["on"] and not b.state("Z")["on"]
b.want["ALL"] = (True, time.time() - 9 * 3600); assert b.state("Z") is None          # נעילה מאתמול
b.note({"command": "OPEN_URL", "targets": ["A"]}); assert b.state("A") is None
print("ok")
