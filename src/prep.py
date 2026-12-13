# -*- coding: utf-8 -*-
"""prep.py – רץ בבנייה לפני הקומפילציה.
   * יוצר (פעם אחת) את מפתח החתימה הפרטי אם אינו קיים; לעולם לא מטביע אותו באפליקציות
   * מטביע בקוד המקור: גרסה, מפתח ציבורי, כתובת עדכונים, תוקף וכמות רישיון הניסיון
"""
import json, os, shutil, sys
import icad_core as core

HERE = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(HERE, "build_config.json"), encoding="utf-8"))

keys_path = os.environ.get("ICAD_KEYS_FILE") or core.keys_default_path()
bdir = os.environ.get("BUILDER_DIR", "")
if not os.path.exists(keys_path) and bdir and os.path.exists(os.path.join(bdir, "keys.json")):
    os.makedirs(os.path.dirname(keys_path), exist_ok=True)
    shutil.copy2(os.path.join(bdir, "keys.json"), keys_path)       # שחזור מגיבוי שהונח ליד builder.bat
    print("[KEYS] restored from backup next to builder:", keys_path)
existed = os.path.exists(keys_path)
keys = core.load_or_create_keys(keys_path)
print("[KEYS]", "using existing" if existed else "CREATED NEW", keys_path)
if not existed:
    print("[KEYS] !!! BACK UP THIS FILE NOW - without it you cannot issue licenses or updates !!!")

subst = {
    "__ICAD_VERSION__": str(cfg["version"]),
    "__ICAD_PUBKEY__": keys["pub"],
    "__ICAD_UPDATE_URL__": str(cfg.get("update_url", "")).strip(),
    "__ICAD_TRIAL_EXPIRY__": str(cfg["trial_expiry"]),
    "__ICAD_TRIAL_SEATS__": str(int(cfg["trial_seats"])),
}
for fn in ("student_agent.py", "teacher_app.py", "admin_panel.py"):
    p = os.path.join(HERE, fn)
    s = open(p, encoding="utf-8").read()
    for k, v in subst.items():
        s = s.replace(k, v.replace("\\", "\\\\").replace('"', '\\"'))
    open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[PREP] version=%s expiry=%s seats=%s update_url=%s" % (subst["__ICAD_VERSION__"], subst["__ICAD_TRIAL_EXPIRY__"], subst["__ICAD_TRIAL_SEATS__"], subst["__ICAD_UPDATE_URL__"] or "(none)"))
